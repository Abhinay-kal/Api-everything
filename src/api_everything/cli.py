"""Command-line entry point.

    api-everything validate            check every recipe, then exit
    api-everything serve               run the daemon
    api-everything check NAME... | --all   run recipes' live checks
    api-everything login PROFILE       sign in by hand once, for `profile:<name>` recipes

Exit codes: 0 success, 1 invalid recipes or failed checks, 2 bad usage or configuration,
3 Chrome could not be started or the login could not proceed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import shlex
import socket
import sys
from pathlib import Path

import httpx
import uvicorn

from api_everything import __version__
from api_everything.check import (
    CheckSelectionError,
    check_recipes,
    daemon_base_url,
    daemon_is_running,
    daemon_runner,
    notify,
    run_locally,
    select_recipes,
)
from api_everything.config import Config, ConfigError, load_config
from api_everything.errors import RunError
from api_everything.login import LoginError, run_login
from api_everything.pipeline import (
    PipelineError,
    default_catalog_path,
    load_catalog,
    parse_kv_params,
    probe_target,
    promote_recipe,
    resolve_probe_url,
    scaffold_recipe,
)
from api_everything.recipe.loader import (
    LoadedRecipes,
    RecipeLoadError,
    bundled_recipes_dir,
    load_recipes,
)
from api_everything.server import create_app


def _add_common(parser: argparse.ArgumentParser, *, recipes: bool = True) -> None:
    parser.add_argument("--config", type=Path, help="path to api-everything.yaml")
    if recipes:
        parser.add_argument(
            "--recipes-dir", type=Path, help="your recipes directory (overrides the config file)"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="api-everything",
        description="Serve a website's own internal JSON as an API using a real browser.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command")

    validate = commands.add_parser(
        "validate",
        help="check every recipe without starting anything",
        description="Load and validate the bundled recipes plus your own, then exit. "
        "Uses the same checks the daemon runs at startup.",
    )
    _add_common(validate)

    serve = commands.add_parser(
        "serve",
        help="run the daemon",
        description="Start the HTTP daemon: a warm pool of real Chrome browsers serving "
        "recipes on /v1. The address and every limit come from the config file.",
    )
    _add_common(serve)

    check = commands.add_parser(
        "check",
        help="run recipes' live checks",
        description="Run each recipe with its sample parameters and test the result against "
        "its assertions. Goes through a running daemon if there is one. Exits 1 if any fail.",
    )
    check.add_argument("names", nargs="*", metavar="RECIPE", help="recipes to check")
    check.add_argument("--all", action="store_true", help="check every recipe")
    check.add_argument(
        "--include-local",
        action="store_true",
        help="with --all, also check recipes that point at this machine (the mock-site demo)",
    )
    check.add_argument(
        "--include-experimental",
        action="store_true",
        help="with --all, also check experimental recipes (they may hit sites that block bots)",
    )
    _add_common(check)

    login = commands.add_parser(
        "login",
        help="sign in by hand once, for a profile",
        description="Open a visible Chrome on a profile so you can sign in yourself. The "
        "daemon never sees your credentials. Stop `serve` first: a profile has one Chrome.",
    )
    login.add_argument("profile", help="profile name (lowercase letters, digits, - and _)")
    login.add_argument("--url", help="a page to open, for example the site's login page")
    _add_common(login, recipes=False)

    probe = commands.add_parser(
        "probe",
        help="inspect live XHR/fetch JSON calls from a URL or catalog site",
        description="Open a URL (or catalog site ID) in real Chrome and list JSON responses "
        "along with suggested matchers and check assertions.",
    )
    probe.add_argument("target", help="URL or site id from catalog/sites.yaml")
    probe.add_argument("--catalog", type=Path, help="path to sites.yaml")
    probe.add_argument("--wait-ms", type=int, default=2500, help="ms to wait after load")
    probe.add_argument("--param", action="append", default=[], help="KEY=VALUE sample param")
    probe.add_argument("--json", action="store_true", dest="as_json", help="print JSON output")
    probe.add_argument("--out", type=Path, help="write JSON probe report to this file")

    scaffold = commands.add_parser(
        "scaffold",
        help="generate a draft YAML recipe",
        description="Create a validated draft YAML recipe (status: experimental) from a "
        "catalog site ID or <site>.<endpoint> name, optionally probing live Chrome first.",
    )
    scaffold.add_argument("target", help="<site>.<endpoint> or catalog site id")
    scaffold.add_argument("--catalog", type=Path, help="path to sites.yaml")
    scaffold.add_argument("--url", help="page or JSON endpoint URL")
    scaffold.add_argument("--matcher", help="override matcher.url_regex")
    scaffold.add_argument("--session", help="session mode ('none' or 'profile:<name>')")
    scaffold.add_argument("--param", action="append", default=[], help="KEY=VALUE sample param")
    scaffold.add_argument(
        "--probe", action="store_true", help="probe the URL in Chrome first to infer matcher/expect"
    )
    scaffold.add_argument("--wait-ms", type=int, default=2500, help="probe wait time in ms")
    scaffold.add_argument(
        "--out-dir",
        type=Path,
        default=Path("recipes_staging"),
        help="output recipes directory (default: recipes_staging)",
    )
    scaffold.add_argument("--overwrite", action="store_true", help="overwrite an existing file")

    promote = commands.add_parser(
        "promote",
        help="run N consecutive live checks and promote a recipe to stable",
        description="Verify a recipe by running its live check N times in a row (default 5); "
        "only if every run passes, mark status: stable (and optionally bundle it).",
    )
    promote.add_argument("name", help="recipe name (<site>.<endpoint>)")
    promote.add_argument(
        "--runs", type=int, default=5, help="consecutive passes required (default 5)"
    )
    promote.add_argument("--dest-dir", type=Path, help="destination recipes directory")
    promote.add_argument(
        "--bundle",
        action="store_true",
        help="install the promoted recipe into the bundled recipes directory",
    )
    promote.add_argument("--catalog", type=Path, help="path to sites.yaml to update status")
    _add_common(promote)
    return parser


def _load(args: argparse.Namespace) -> tuple[Config, LoadedRecipes] | int:
    """Load the config and every recipe, or print the problems and return an exit code."""
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    try:
        loaded = load_recipes(
            bundled_recipes_dir(),
            getattr(args, "recipes_dir", None) or config.recipes_dir,
            allow_eval=config.allow_eval,
            eval_in_profiles=config.allow_eval_in_profiles,
            hooks_dir=config.hooks_dir,
        )
    except RecipeLoadError as exc:
        print(f"{len(exc.problems)} problem(s) found:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    return config, loaded


def _validate(args: argparse.Namespace) -> int:
    loaded_or_code = _load(args)
    if isinstance(loaded_or_code, int):
        return loaded_or_code
    _, loaded = loaded_or_code
    print(f"OK: {len(loaded.recipes)} recipe(s) valid")
    for name in sorted(loaded.recipes):
        recipe = loaded.recipes[name]
        flags = (" [eval]" if recipe.uses_eval else "") + (
            " [experimental]" if recipe.status == "experimental" else ""
        )
        print(f"  {name}{flags}  ({loaded.sources[name]})")
    return 0


def _port_in_use(host: str, port: int) -> bool:
    """True if something is already listening where the daemon wants to be."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return True
    return False


def _serve(args: argparse.Namespace) -> int:
    loaded_or_code = _load(args)
    if isinstance(loaded_or_code, int):
        return loaded_or_code
    config, loaded = loaded_or_code
    if _port_in_use(config.server.host, config.server.port):
        print(
            f"error: port {config.server.port} on {config.server.host} is already in use by "
            "another program. Set a different server.port in your config file, or "
            "API_EVERYTHING__SERVER__PORT.",
            file=sys.stderr,
        )
        return 3

    # One JSON line per run goes to stdout. Uvicorn's own access log is off: it prints the
    # full request line, including query strings, which can hold personal search terms.
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    runs = logging.getLogger("api_everything.runs")
    runs.addHandler(handler)
    runs.setLevel(logging.INFO)

    profile_recipes = [n for n, r in loaded.recipes.items() if r.profile_name]
    print(
        f"api-everything {__version__}: {len(loaded.recipes)} recipe(s), listening on "
        f"http://{config.server.host}:{config.server.port}",
        flush=True,
    )
    if profile_recipes and config.token is None:
        print(
            f"note: no API token is set, so these logged-in recipes will be refused: "
            f"{', '.join(sorted(profile_recipes))}. Set API_EVERYTHING_TOKEN to enable them.",
            flush=True,
        )
    try:
        uvicorn.run(
            create_app(config, loaded),
            host=config.server.host,
            port=config.server.port,
            access_log=False,
            log_level="warning",
        )
    except RunError as exc:  # Chrome would not start during startup
        print(f"cannot start: {exc.message}", file=sys.stderr)
        return 3
    return 0


async def _check(config: Config, loaded: LoadedRecipes, recipes) -> list:
    base_url = daemon_base_url(config)
    async with httpx.AsyncClient() as client:
        if await daemon_is_running(client, base_url):
            print(f"running through the daemon at {base_url}", flush=True)
            token = config.token.get_secret_value() if config.token else None
            return await check_recipes(recipes, daemon_runner(client, base_url, token))
    print("no daemon is running; starting Chrome just for these checks", flush=True)
    return await run_locally(config, loaded, recipes)


def _check_command(args: argparse.Namespace) -> int:
    loaded_or_code = _load(args)
    if isinstance(loaded_or_code, int):
        return loaded_or_code
    config, loaded = loaded_or_code
    try:
        recipes = select_recipes(
            loaded,
            args.names,
            everything=args.all,
            include_local=args.include_local,
            include_experimental=args.include_experimental,
        )
    except CheckSelectionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not recipes:
        print(
            "nothing to check (--include-local adds recipes for this machine, "
            "--include-experimental adds experimental ones)"
        )
        return 0
    try:
        results = asyncio.run(_check(config, loaded, recipes))
    except RunError as exc:
        print(f"cannot run checks: {exc.message}", file=sys.stderr)
        return 3

    for result in results:
        mark = "PASS" if result.ok else "FAIL"
        print(f"{mark}  {result.recipe}  ({result.duration_ms}ms)  {result.detail}")
    failed = [r.recipe for r in results if not r.ok]
    print(f"{len(results) - len(failed)} passed, {len(failed)} failed")
    if failed and config.notify_command:
        code = notify(config.notify_command, failed)
        if code != 0:
            print(f"warning: notify_command exited with {code}", file=sys.stderr)
    return 1 if failed else 0


def _login_command(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    try:
        asyncio.run(run_login(config, args.profile, url=args.url))
    except LoginError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        pass
    print(f"Done. Profile {args.profile!r} keeps your login for recipes that use it.")
    return 0


def _load_optional_catalog(path: Path | None):
    if path is not None:
        return load_catalog(path)
    default_path = default_catalog_path()
    return load_catalog(default_path) if default_path.is_file() else None


def _probe_command(args: argparse.Namespace) -> int:
    try:
        if args.wait_ms < 0:
            raise PipelineError("--wait-ms must be at least 0")
        catalog = _load_optional_catalog(args.catalog)
        params = parse_kv_params(args.param)
        target_url, _ = resolve_probe_url(args.target, catalog=catalog, params=params)
        report = asyncio.run(probe_target(target_url, wait_ms=args.wait_ms))
    except PipelineError as exc:
        code = 3 if "Chrome could not be started" in str(exc) else 2
        print(f"error: {exc}", file=sys.stderr)
        return code

    payload = report.to_dict()
    if args.out is not None:
        try:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(payload, indent=2) + "\n")
        except OSError as exc:
            print(f"error: cannot write {args.out}: {exc}", file=sys.stderr)
            return 2
    if args.as_json:
        print(json.dumps(payload, indent=2))
        return 1 if report.blocked else 0

    print(
        f"Probed {report.target_url} "
        f"(document_status={report.document_status}, blocked={report.blocked})"
    )
    if not report.candidates:
        print("No non-noise 2xx JSON responses captured.")
    else:
        print(f"Found {len(report.candidates)} candidate JSON response(s):")
        for idx, hit in enumerate(report.candidates, start=1):
            keys = ", ".join(hit.keys[:6]) if hit.keys else "-"
            print(
                f"  {idx}. [{hit.status} {hit.resource_type}] {hit.url}\n"
                f"     shape={hit.shape} keys=[{keys}]\n"
                f"     suggested url_regex: {hit.suggested_regex}"
            )
    return 1 if report.blocked else 0


def _scaffold_command(args: argparse.Namespace) -> int:
    try:
        if args.wait_ms < 0:
            raise PipelineError("--wait-ms must be at least 0")
        catalog = _load_optional_catalog(args.catalog)
        params = parse_kv_params(args.param)
        report = None
        if args.probe:
            probe_url, _ = resolve_probe_url(
                args.target,
                catalog=catalog,
                params=params,
                url_override=args.url,
            )
            report = asyncio.run(probe_target(probe_url, wait_ms=args.wait_ms))
        path, recipe = scaffold_recipe(
            args.target,
            out_dir=args.out_dir,
            catalog=catalog,
            url=args.url,
            url_regex=args.matcher,
            session=args.session,
            params=params,
            probe_report=report,
            overwrite=args.overwrite,
        )
    except PipelineError as exc:
        code = 3 if "Chrome could not be started" in str(exc) else 2
        print(f"error: {exc}", file=sys.stderr)
        return code

    print(f"Scaffolded {recipe.name} ({recipe.status}) -> {path}")
    print(f"  matcher: {recipe.matcher.url_regex}")
    print(
        f"  next: uv run api-everything promote {recipe.name} "
        f"--recipes-dir {shlex.quote(str(args.out_dir))}"
    )
    return 0


def _promote_command(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    dest_dir = bundled_recipes_dir() if args.bundle else args.dest_dir
    default_cat = default_catalog_path()
    catalog_path = args.catalog or (
        default_cat if args.bundle and default_cat.is_file() else None
    )
    try:
        target_path, results = asyncio.run(
            promote_recipe(
                args.name,
                config=config,
                recipes_dir=args.recipes_dir,
                dest_dir=dest_dir,
                runs=args.runs,
                catalog_path=catalog_path,
            )
        )
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except RunError as exc:
        print(f"cannot run checks: {exc.message}", file=sys.stderr)
        return 3

    for idx, res in enumerate(results, start=1):
        mark = "PASS" if res.ok else "FAIL"
        print(f"[{idx}/{args.runs}] {mark}  {res.recipe}  ({res.duration_ms}ms)  {res.detail}")
    if len(results) < args.runs or any(not r.ok for r in results):
        print(f"Promotion refused for {args.name}: did not pass {args.runs}/{args.runs} runs.")
        return 1
    print(f"Promoted {args.name} -> status: stable ({target_path})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "validate": _validate,
        "serve": _serve,
        "check": _check_command,
        "login": _login_command,
        "probe": _probe_command,
        "scaffold": _scaffold_command,
        "promote": _promote_command,
    }
    if args.command in handlers:
        return handlers[args.command](args)
    parser.print_help()
    return 0
