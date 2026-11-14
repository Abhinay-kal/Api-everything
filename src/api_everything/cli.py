"""Command-line entry point. Subcommands (serve, validate, check, login) arrive in later steps."""

from __future__ import annotations

import argparse

from api_everything import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="api-everything",
        description="Serve a website's own internal JSON as an API using a real browser.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0
