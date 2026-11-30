"""Command-line entry point.

    api-everything validate            check every recipe, then exit
    api-everything serve               run the daemon
    api-everything check NAME... | --all   run recipes' live checks
    api-everything login PROFILE       sign in by hand once, for `profile:<name>` recipes
    api-everything chrome PROFILE      start the Chrome an attached profile connects to
    api-everything mcp                 expose recipes to an AI agent over MCP (stdio)
    api-everything record URL          browse once and generate a recipe
    api-everything recipes pull|diff|apply|remove   fetch shared recipes, apply what you approve
    api-everything repair NAME         draft a verified fix for a recipe the site broke

Exit codes: 0 success, 1 invalid recipes or failed checks, 2 bad usage or configuration,
3 the browser could not be started or the login could not proceed.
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
from api_everything.chrome_cmd import ChromeCommandError, start_chrome
from api_everything.config import Config, ConfigError, load_config, unused_config_warning
from api_everything.delivery_git import DeliveryError
from api_everything.driver import BrowserNotInstalled, BrowserNotRunning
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
from api_everything.pool import Pool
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

    doctor = commands.add_parser(
        "doctor",
        help="diagnose browser, Playwright, port, config, and recipes",
        description="Check Python, Playwright, Chrome/Chromium, port 8750, token config, and "
        "loaded recipes, printing actionable fixes for any problems.",
    )
    doctor.add_argument("--json", action="store_true", dest="as_json", help="print JSON output")
    _add_common(doctor)

    serve = commands.add_parser(
        "serve",
        help="run the daemon",
        description="Start the HTTP daemon: a warm pool of browsers serving "
        "recipes on /v1. The address and every limit come from the config file.",
    )
    serve.add_argument(
        "--docs",
        action="store_true",
        help="expose interactive Swagger UI (/docs), ReDoc (/redoc), and /openapi.json",
    )
    serve.add_argument(
        "--ui",
        action="store_true",
        help="expose the built-in Web Playground UI at /ui",
    )
    serve.add_argument(
        "--watch",
        action="store_true",
        help="automatically reload recipes and hooks when files change on disk",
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
    check.add_argument(
        "--debug-capture",
        action="store_true",
        help="print captured response paths and statuses (never bodies) for each check",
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

    chrome = commands.add_parser(
        "chrome",
        help="start the Chrome an attached profile connects to",
        description="Start a visible Chrome on an attached profile's own folder, listening on "
        "this machine only at the port in its `attach` address. Sign in by hand and leave it "
        "open: `serve` attaches to it. Your everyday Chrome cannot be used for this.",
    )
    chrome.add_argument("profile", help="profile name, set up with `attach:` in your config")
    chrome.add_argument("--url", help="a page to open, for example the site's login page")
    _add_common(chrome, recipes=False)

    mcp = commands.add_parser(
        "mcp",
        help="expose recipes as tools to an AI agent over MCP (stdio)",
        description="Run an MCP server on stdio for agent apps such as Claude. It is a bridge "
        "to a running daemon (`serve`): tool calls go to its /v1 API, so its browsers, rate "
        "limits and token are shared. It never starts a daemon. By default it offers only "
        "stable recipes that need no login.",
    )
    mcp.add_argument(
        "--sites",
        action="append",
        metavar="NAMES",
        help="offer only these sites' recipes, comma-separated (for example hackernews,github)",
    )
    mcp.add_argument("--url", help="the daemon's address (default: from the config file)")
    mcp.add_argument(
        "--include-experimental", action="store_true", help="also offer experimental recipes"
    )
    mcp.add_argument(
        "--include-profiles",
        action="store_true",
        help="also offer logged-in (profile:) recipes, which run as your account",
    )
    _add_common(mcp, recipes=False)

    recipes = commands.add_parser(
        "recipes",
        help="fetch shared recipes from git and apply the ones you approve",
        description="Recipe delivery. `pull` fetches the configured sources (read-only), `diff` "
        "shows what would change, `apply` installs what you approve into a managed folder "
        "below your own recipes, `remove` undoes one. Risky changes need you to type the recipe's "
        "name; recipes using eval are never applied.",
    )
    actions = recipes.add_subparsers(dest="action", required=True)
    for name, text in (
        ("pull", "fetch the sources; changes nothing you use"),
        ("diff", "show what applying would change"),
        ("apply", "install the recipes you approve"),
        ("remove", "remove one applied recipe"),
    ):
        sub = actions.add_parser(name, help=text, description=text)
        _add_common(sub, recipes=False)
        if name in ("diff", "apply"):
            sub.add_argument("names", nargs="*", metavar="NAME", help="only these recipes")
        if name == "apply":
            sub.add_argument(
                "--yes",
                action="store_true",
                help="apply routine changes without asking; risky ones are skipped",
            )
        if name == "remove":
            sub.add_argument("name", help="the recipe to remove, site.endpoint")

    repair = commands.add_parser(
        "repair",
        help="draft a verified fix for a recipe whose live check failed because the site changed",
        description="`repair NAME` re-checks the recipe, loads its page again, and drafts a fix: "
        "the one response that satisfies the old assertions (no AI), or one Claude call with no "
        "tools that sees only structure, never values. The draft is replayed live and saved as a "
        "proposal; nothing is applied. `repair apply NAME` shows the diff and installs it as a "
        "copy in your recipes folder if you approve. Also: `repair list`, `repair discard NAME`. "
        "It never tries to get around a site that blocks you.",
    )
    repair.add_argument(
        "words", nargs="+", metavar="NAME | apply NAME | list | discard NAME",
        help="a recipe name to draft a fix for, or a subcommand",
    )
    repair.add_argument(
        "--include-profiles", action="store_true",
        help="also repair logged-in (profile:) recipes; key names from your account go to Claude",
    )
    repair.add_argument(
        "--no-ai", action="store_true", help="never call Claude (deterministic drafts only)"
    )
    repair.add_argument("--model", help="model for the Claude call (default: your Claude default)")
    repair.add_argument(
        "--force", action="store_true", help="draft again despite a recent proposal"
    )
    repair.add_argument(
        "--yes", action="store_true", help="with apply: approve a routine repair"
    )
    _add_common(repair)

    record = commands.add_parser(
        "record",
        help="browse a page once and generate a recipe for one of its JSON responses",
        description="Open a visible browser on a page, collect the JSON responses it receives, "
        "pick one, and write a recipe for it. The recipe is replayed once in a fresh browser "
        "and written only if that reproduces the capture. Only structure (key names, types) "
        "is shown or stored, never response values. Clicks and typing are recorded into "
        "actions unless --no-actions is passed.",
    )
    record.add_argument("url", help="the page to open, starting with http:// or https://")
    record.add_argument("--name", help="recipe name, site.endpoint (default: derived)")
    record.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="KEY",
        help="a query value in the page URL that callers may change (repeatable)",
    )
    record.add_argument(
        "--profile",
        help="record in the Chrome you started with `api-everything chrome NAME` "
        "(for logged-in pages); writes session: profile:NAME",
    )
    record.add_argument("--pick", type=int, help="choose response number N without asking")
    record.add_argument(
        "--match", help="choose the one response whose URL contains this text, without asking"
    )
    record.add_argument(
        "--seconds", type=float, help="record for this long instead of waiting for Enter"
    )
    record.add_argument(
        "--keep-unverified",
        action="store_true",
        help="if the replay fails, still write the recipe, marked experimental",
    )
    record.add_argument("--force", action="store_true", help="replace an existing recipe file")
    record.add_argument(
        "--no-actions",
        action="store_true",
        help="do not record clicks or typing into recipe actions",
    )
    _add_common(record)

    codegen = commands.add_parser(
        "codegen",
        help="generate a typed TypeScript or Python client from loaded recipes",
        description="Emit standalone typed client code from all loaded recipes.",
    )
    codegen.add_argument("--lang", choices=["ts", "python"], default="ts", help="target language")
    codegen.add_argument("--out", type=Path, help="write output to file instead of stdout")
    _add_common(codegen)

    watch = commands.add_parser(
        "watch",
        help="poll a recipe and emit JSON diffs or webhook alerts when data changes",
        description="Poll /v1/run/NAME on an interval and print or POST JSON diffs on change.",
    )
    watch.add_argument("name", help="recipe name (<site>.<endpoint>)")
    watch.add_argument("--param", action="append", default=[], help="KEY=VALUE param")
    watch.add_argument("--interval", type=float, default=60.0, help="poll interval in seconds")
    watch.add_argument("--webhook", help="POST JSON diff payloads to this URL")
    watch.add_argument("--key", help="optional JSONPath to diff items by (e.g. $.hits[*].objectID)")
    watch.add_argument("--max-runs", type=int, help="stop after N polls")
    watch.add_argument("--url", help="daemon base URL (default from config)")
    _add_common(watch, recipes=False)
    return parser


def _load(args: argparse.Namespace) -> tuple[Config, LoadedRecipes] | int:
    """Load the config and every recipe, or print the problems and return an exit code."""
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    try:
        community = config.community_dir.expanduser()
        loaded = load_recipes(
            bundled_recipes_dir(),
            community if community.is_dir() else None,  # applied with `recipes apply`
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


def _doctor_command(args: argparse.Namespace) -> int:
    from api_everything.doctor import format_doctor_json, format_doctor_text, run_doctor

    checks, code = run_doctor(args.config, recipes_dir=args.recipes_dir)
    if args.as_json:
        print(format_doctor_json(checks))
    else:
        print(format_doctor_text(checks))
    return code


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
    if warning := unused_config_warning(args.config):
        print(f"warning: {warning}", file=sys.stderr)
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

    return asyncio.run(_serve_async(config, loaded, docs=args.docs, ui=args.ui, watch=args.watch))


async def _serve_async(
    config: Config,
    loaded: LoadedRecipes,
    *,
    docs: bool = False,
    ui: bool = False,
    watch: bool = False,
) -> int:
    """Start the browser first, then the HTTP server, so a missing browser is one clear line.

    Starting the pool before uvicorn means a browser that cannot launch (for example Chromium
    that was never downloaded) is reported here and the daemon never claims to be listening.
    """
    pool = Pool(config)
    try:
        await pool.start()
    except RunError as exc:
        print(f"cannot start: {exc.message}", file=sys.stderr)
        return 3
    try:
        profile_recipes = [n for n, r in loaded.recipes.items() if r.profile_name]
        print(
            f"api-everything {__version__}: {len(loaded.recipes)} recipe(s), listening on "
            f"http://{config.server.host}:{config.server.port}",
            flush=True,
        )
        if docs:
            print(
                f"note: interactive API docs enabled at "
                f"http://{config.server.host}:{config.server.port}/docs",
                flush=True,
            )
        if ui:
            print(
                f"note: web playground UI enabled at "
                f"http://{config.server.host}:{config.server.port}/ui",
                flush=True,
            )
        if watch:
            print("note: recipe hot-reload enabled (--watch)", flush=True)
        if profile_recipes and config.token is None:
            print(
                f"note: no API token is set, so these logged-in recipes will be refused: "
                f"{', '.join(sorted(profile_recipes))}. Set API_EVERYTHING_TOKEN to enable them.",
                flush=True,
            )
        await serve_until_stopped(
            create_app(config, loaded, pool=pool, docs=docs, ui=ui, watch=watch), config
        )
    finally:
        await pool.stop()
    return 0


async def serve_until_stopped(app, config: Config) -> None:
    """Run uvicorn until Ctrl-C or a termination signal. Its access log is always off."""
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=config.server.host,
            port=config.server.port,
            access_log=False,
            log_level="warning",
        )
    )
    await server.serve()


async def _check(
    config: Config, loaded: LoadedRecipes, recipes, *, debug_capture: bool = False
) -> list:
    base_url = daemon_base_url(config)
    if not debug_capture:
        async with httpx.AsyncClient() as client:
            if await daemon_is_running(client, base_url):
                print(f"running through the daemon at {base_url}", flush=True)
                token = config.token.get_secret_value() if config.token else None
                return await check_recipes(recipes, daemon_runner(client, base_url, token))
    print("no daemon is running; starting a browser just for these checks", flush=True)
    return await run_locally(config, loaded, recipes, debug_capture=debug_capture)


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
        if getattr(args, "debug_capture", False):
            results = asyncio.run(_check(config, loaded, recipes, debug_capture=True))
        else:
            results = asyncio.run(_check(config, loaded, recipes))
    except RunError as exc:
        print(f"cannot run checks: {exc.message}", file=sys.stderr)
        return 3

    for result in results:
        mark = "PASS" if result.ok else "FAIL"
        print(f"{mark}  {result.recipe}  ({result.duration_ms}ms)  {result.detail}")
        if getattr(args, "debug_capture", False) and result.debug_events:
            for ev in result.debug_events:
                print(
                    f"      debug: {ev['method']} {ev['status']} "
                    f"{ev['path']} ({ev['content_type']})"
                )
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


def _chrome_command(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    try:
        asyncio.run(start_chrome(config, args.profile))
    except ChromeCommandError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    print(
        "Sign in to the site in that window and leave it open. `api-everything serve` "
        "attaches to it; close the window to detach."
    )
    return 0


def _recipes_command(args: argparse.Namespace) -> int:
    from api_everything import delivery
    from api_everything.delivery_git import DeliveryError

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    try:
        if args.action == "pull":
            return delivery.pull(config, print)
        if args.action == "diff":
            return delivery.diff(config, args.names, print)
        if args.action == "apply":
            return delivery.apply(config, args.names, yes=args.yes, ask=input, say=print)
        return delivery.remove(config, args.name, print)
    except DeliveryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except (KeyboardInterrupt, EOFError):
        print("\ncancelled; nothing further was applied.", file=sys.stderr)
        return 2


def _repair_command(args: argparse.Namespace) -> int:
    from api_everything import repair as repair_mod

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    if args.recipes_dir:
        config = config.model_copy(update={"recipes_dir": args.recipes_dir})
    words = args.words
    try:
        if words[0] == "list" and len(words) == 1:
            return repair_mod.show_list(config, print)
        if words[0] in ("apply", "discard") and len(words) == 2:
            if words[0] == "discard":
                return repair_mod.discard(config, words[1], print)
            return repair_mod.apply_proposal(config, words[1], yes=args.yes, ask=input, say=print)
        if len(words) != 1:
            print("usage: repair NAME | repair apply NAME | repair list | repair discard NAME",
                  file=sys.stderr)
            return 2
        options = repair_mod.DraftOptions(
            include_profiles=args.include_profiles, force=args.force,
            use_ai=not args.no_ai, model=args.model,
        )
        return asyncio.run(repair_mod.draft_repair(config, words[0], options, say=print))
    except repair_mod.RepairError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except RecipeLoadError as exc:
        print("a recipe is invalid:\n  " + "\n  ".join(exc.problems), file=sys.stderr)
        return 1
    except DeliveryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except (BrowserNotInstalled, BrowserNotRunning) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except (KeyboardInterrupt, EOFError):
        print("\ncancelled; nothing further was changed.", file=sys.stderr)
        return 2


def _record_command(args: argparse.Namespace) -> int:
    from api_everything.record_session import RecordOptions, ask_stdin, run_record

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    options = RecordOptions(
        url=args.url,
        recipes_dir=args.recipes_dir or config.recipes_dir,
        name=args.name,
        params=args.param,
        profile=args.profile,
        pick=args.pick,
        match=args.match,
        seconds=args.seconds,
        keep_unverified=args.keep_unverified,
        force=args.force,
        record_actions=not args.no_actions,
    )

    try:
        result = asyncio.run(run_record(config, options, ask=ask_stdin, say=print))
    except (KeyboardInterrupt, EOFError):
        print("\nrecording cancelled; nothing was written.", file=sys.stderr)
        return 2
    return result.code


def _mcp_command(args: argparse.Namespace) -> int:
    # Imported here: the MCP SDK is slow to import and no other command needs it.
    from api_everything.mcp_bridge import Bridge, Exposure, serve_stdio

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    sites = None
    if args.sites is not None:
        names = (name.strip().lower() for value in args.sites for name in value.split(","))
        sites = frozenset(name for name in names if name)
        if not sites:  # never fall back to "everything" for a list that was asked for
            print("--sites needs at least one site name", file=sys.stderr)
            return 2
    base_url = args.url or daemon_base_url(config)
    bridge = Bridge(
        base_url,
        token=config.token.get_secret_value() if config.token else None,
        exposure=Exposure(args.include_experimental, args.include_profiles, sites),
    )
    # stdout belongs to the MCP protocol, so anything said to a person goes to stderr.
    print(f"api-everything mcp: bridging to the daemon at {base_url}", file=sys.stderr, flush=True)
    try:
        asyncio.run(serve_stdio(bridge))
    except KeyboardInterrupt:
        pass
    return 0


def _codegen_command(args: argparse.Namespace) -> int:
    from api_everything.codegen import generate_python, generate_typescript

    loaded_or_code = _load(args)
    if isinstance(loaded_or_code, int):
        return loaded_or_code
    _, loaded = loaded_or_code
    code = (
        generate_typescript(loaded.recipes.values())
        if args.lang == "ts"
        else generate_python(loaded.recipes.values())
    )
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(code)
        print(f"Wrote {args.lang} client -> {args.out}")
    else:
        print(code)
    return 0


def _watch_command(args: argparse.Namespace) -> int:
    from api_everything.pipeline import PipelineError, parse_kv_params
    from api_everything.watch import watch_recipe

    try:
        config = load_config(args.config)
        params = parse_kv_params(args.param)
    except (ConfigError, PipelineError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    base_url = args.url or daemon_base_url(config)
    token = config.token.get_secret_value() if config.token else None
    try:
        return asyncio.run(
            watch_recipe(
                args.name,
                base_url=base_url,
                params=params,
                token=token,
                interval_seconds=args.interval,
                webhook_url=args.webhook,
                key_path=args.key,
                max_runs=args.max_runs,
            )
        )
    except KeyboardInterrupt:
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "validate": _validate,
        "doctor": _doctor_command,
        "serve": _serve,
        "check": _check_command,
        "login": _login_command,
        "probe": _probe_command,
        "scaffold": _scaffold_command,
        "promote": _promote_command,
        "chrome": _chrome_command,
        "mcp": _mcp_command,
        "record": _record_command,
        "recipes": _recipes_command,
        "repair": _repair_command,
        "codegen": _codegen_command,
        "watch": _watch_command,
    }
    if args.command in handlers:
        return handlers[args.command](args)
    parser.print_help()
    return 0
