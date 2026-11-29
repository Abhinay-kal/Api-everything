"""`api-everything doctor`: diagnose environment, browser, port, config, and recipes."""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import socket
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import httpx

from api_everything import __version__
from api_everything.config import (
    CONFIG_FILE_NAME,
    Config,
    ConfigError,
    load_config,
    unused_config_warning,
)
from api_everything.driver import BrowserNotInstalled, shared_driver_class
from api_everything.recipe.loader import RecipeLoadError, bundled_recipes_dir, load_recipes

CheckStatus = Literal["ok", "warn", "fail"]


@dataclass(frozen=True)
class DoctorCheck:
    name: str
    status: CheckStatus
    detail: str
    fix: str = ""


def _check_python() -> DoctorCheck:
    ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    return DoctorCheck("python", "ok", f"Python {ver} (api-everything {__version__})")


def _check_playwright() -> DoctorCheck:
    try:
        pw_ver = importlib.metadata.version("playwright")
    except importlib.metadata.PackageNotFoundError:
        return DoctorCheck("playwright", "fail", "playwright package not found", "Run `uv sync`")
    return DoctorCheck("playwright", "ok", f"playwright {pw_ver}")


async def _probe_browser(config: Config) -> DoctorCheck:
    driver_cls = shared_driver_class(config.browser)
    driver = driver_cls()
    try:
        await driver.start()
        await driver.stop()
        return DoctorCheck("browser", "ok", f"{driver_cls.browser_name} launches cleanly")
    except BrowserNotInstalled as exc:
        return DoctorCheck("browser", "fail", str(exc), exc.hint)
    except Exception as exc:
        return DoctorCheck("browser", "fail", f"{driver_cls.browser_name} error: {exc}")


def _check_port(config: Config) -> DoctorCheck:
    host, port = config.server.host, config.server.port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        in_use = sock.connect_ex((host, port)) == 0
    if not in_use:
        return DoctorCheck("port", "ok", f"{host}:{port} is free")
    try:
        res = httpx.get(f"http://{host}:{port}/healthz", timeout=1.0)
        if res.status_code == 200 and res.json().get("status") == "ok":
            return DoctorCheck(
                "port",
                "warn",
                f"api-everything daemon is already running on {host}:{port}",
                "Stop the running daemon before starting a second `serve` instance.",
            )
    except Exception:
        pass
    return DoctorCheck(
        "port",
        "fail",
        f"{host}:{port} is in use by another process",
        "Set `server.port` in api-everything.yaml or `API_EVERYTHING__SERVER__PORT`.",
    )


def _check_recipes(config: Config, recipes_dir: Path | None) -> list[DoctorCheck]:
    checks: list[DoctorCheck] = []
    target_dir = recipes_dir or config.recipes_dir
    if target_dir is not None and not target_dir.exists():
        checks.append(
            DoctorCheck(
                "recipes_dir",
                "warn",
                f"{target_dir} does not exist yet (only bundled recipes will load)",
                f"mkdir -p {target_dir}",
            )
        )
    try:
        comm_dir = (
            config.community_dir
            if (config.community_dir and config.community_dir.exists())
            else None
        )
        dirs = [
            bundled_recipes_dir(),
            comm_dir,
            target_dir if (target_dir and target_dir.exists()) else None,
        ]
        loaded = load_recipes(
            *dirs,
            allow_eval=config.allow_eval,
            eval_in_profiles=config.allow_eval_in_profiles,
            hooks_dir=config.hooks_dir,
        )
        checks.append(
            DoctorCheck("recipes", "ok", f"{len(loaded.recipes)} recipe(s) valid")
        )
        profile_recipes = [n for n, r in loaded.recipes.items() if r.profile_name]
        if profile_recipes and config.token is None:
            checks.append(
                DoctorCheck(
                    "token",
                    "warn",
                    f"no API_EVERYTHING_TOKEN set ({len(profile_recipes)} profile recipe(s) off)",
                    "Export API_EVERYTHING_TOKEN before using logged-in profile recipes.",
                )
            )
        else:
            detail = (
                "API_EVERYTHING_TOKEN configured" if config.token else "loopback-only (no token)"
            )
            checks.append(DoctorCheck("token", "ok", detail))
    except RecipeLoadError as exc:
        checks.append(
            DoctorCheck(
                "recipes",
                "fail",
                f"{len(exc.problems)} recipe problem(s): {exc.problems[0]}",
                "Run `api-everything validate` to see all recipe errors.",
            )
        )
    return checks


def run_doctor(
    config_path: Path | None = None,
    *,
    recipes_dir: Path | None = None,
    check_browser: bool = True,
) -> tuple[list[DoctorCheck], int]:
    """Run environment diagnostics and return `(checks, exit_code)`."""
    checks: list[DoctorCheck] = [_check_python(), _check_playwright()]
    try:
        config = load_config(config_path)
        checks.append(DoctorCheck("config", "ok", f"browser={config.browser}"))
    except ConfigError as exc:
        checks.append(DoctorCheck("config", "fail", str(exc), "Fix api-everything.yaml"))
        return checks, 1
    if warning := unused_config_warning(config_path):
        fix = f"Run `api-everything doctor --config {CONFIG_FILE_NAME}`"
        checks.append(DoctorCheck("config_file", "warn", warning, fix))

    if check_browser:
        checks.append(asyncio.run(_probe_browser(config)))
    checks.append(_check_port(config))
    checks.extend(_check_recipes(config, recipes_dir))
    exit_code = 1 if any(c.status == "fail" for c in checks) else 0
    return checks, exit_code


def format_doctor_text(checks: list[DoctorCheck]) -> str:
    lines = []
    for c in checks:
        tag = {"ok": "[OK]  ", "warn": "[WARN]", "fail": "[FAIL]"}[c.status]
        lines.append(f"{tag} {c.name}: {c.detail}")
        if c.fix and c.status != "ok":
            lines.append(f"       fix: {c.fix}")
    return "\n".join(lines)


def format_doctor_json(checks: list[DoctorCheck]) -> str:
    return json.dumps({"checks": [asdict(c) for c in checks]}, indent=2)
