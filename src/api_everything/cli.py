"""Command-line entry point.

Implemented so far: `validate`. The `serve`, `check` and `login` commands arrive in later steps.

Exit codes: 0 success, 1 invalid recipes, 2 invalid configuration.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from api_everything import __version__
from api_everything.config import ConfigError, load_config
from api_everything.recipe.loader import RecipeLoadError, bundled_recipes_dir, load_recipes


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
    validate.add_argument("--config", type=Path, help="path to api-everything.yaml")
    validate.add_argument(
        "--recipes-dir", type=Path, help="your recipes directory (overrides the config file)"
    )
    return parser


def _validate(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    user_dir = args.recipes_dir or config.recipes_dir
    try:
        loaded = load_recipes(
            bundled_recipes_dir(),
            user_dir,
            allow_eval=config.allow_eval,
            eval_in_profiles=config.allow_eval_in_profiles,
            hooks_dir=config.hooks_dir,
        )
    except RecipeLoadError as exc:
        print(f"{len(exc.problems)} problem(s) found:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    print(f"OK: {len(loaded.recipes)} recipe(s) valid")
    for name in sorted(loaded.recipes):
        flags = " [eval]" if loaded.recipes[name].uses_eval else ""
        print(f"  {name}{flags}  ({loaded.sources[name]})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "validate":
        return _validate(args)
    parser.print_help()
    return 0
