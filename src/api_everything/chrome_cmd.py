"""`api-everything chrome <name>`: start the Chrome that an attached profile connects to.

It opens a normal visible Chrome on the profile's own folder, listening for the DevTools
protocol on this machine only, at the port in the profile's `attach` address. You sign in by
hand and leave it open; the daemon attaches to it. The daemon never sees your credentials.

Chrome 136 and later ignores remote debugging on the default profile, so this Chrome always
uses a dedicated folder. That is also why it cannot be your everyday Chrome.
"""

from __future__ import annotations

import asyncio
import socket
import subprocess
from pathlib import Path

import httpx

from api_everything.config import Config, ConfigError
from api_everything.login import profile_lock_pid

CHROME_PATHS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
]
START_TIMEOUT_SECONDS = 20.0


class ChromeCommandError(Exception):
    """Chrome cannot be started for this profile. The message says what to do."""


def find_chrome() -> str | None:
    for path in CHROME_PATHS:
        if Path(path).exists():
            return path
    return None


def chrome_args(chrome: str, directory: Path, port: int, *, headless: bool = False) -> list[str]:
    args = [
        chrome,
        f"--remote-debugging-port={port}",
        "--remote-debugging-address=127.0.0.1",  # this machine only, never the network
        f"--user-data-dir={directory}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if headless:
        args.append("--headless=new")
    return args


async def cdp_answering(url: str) -> bool:
    """True when a Chrome is answering the DevTools protocol at this address."""
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{url}/json/version", timeout=1.5)
        return resp.status_code == 200 and "webSocketDebuggerUrl" in resp.json()
    except (httpx.HTTPError, ValueError):
        return False


def _port_taken(port: int) -> bool:
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) == 0


async def start_chrome(
    config: Config,
    name: str,
    *,
    headless: bool = False,
    chrome_path: str | None = None,
    say=print,
) -> Path:
    """Start Chrome for an attached profile and return once it answers. Leaves it running."""
    try:
        attach = config.profile_attach(name)
        directory = config.profile_dir(name)
    except ConfigError as exc:
        raise ChromeCommandError(str(exc)) from exc
    if attach is None:
        raise ChromeCommandError(
            f"profile {name!r} is not set up to attach. Add it to your config file:\n"
            f"  profiles:\n    {name}:\n      attach: http://127.0.0.1:9222"
        )
    if await cdp_answering(attach.url):
        say(f"Chrome for profile {name!r} is already running at {attach.url}.")
        return directory

    holder = profile_lock_pid(directory)
    if holder is not None:
        raise ChromeCommandError(
            f"profile {name!r} ({directory}) is open in a Chrome (pid {holder}) that was not "
            "started with remote debugging. Close that window, then run this again."
        )
    if _port_taken(attach.port):
        raise ChromeCommandError(
            f"port {attach.port} is already in use by another program. Choose another port "
            f"in the attach address of profile {name!r}."
        )
    chrome = chrome_path or find_chrome()
    if chrome is None:
        raise ChromeCommandError(
            "Google Chrome was not found. Install it, then run this again."
        )

    directory.mkdir(parents=True, exist_ok=True)
    process = subprocess.Popen(  # noqa: S603 - a fixed argument list, no shell
        chrome_args(chrome, directory, attach.port, headless=headless),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,  # outlives this command, so you can close the terminal
    )
    loop = asyncio.get_running_loop()
    deadline = loop.time() + START_TIMEOUT_SECONDS
    while loop.time() < deadline:
        if process.poll() is not None:
            raise ChromeCommandError(
                f"Chrome exited straight away (code {process.returncode}). Is another Chrome "
                "using this profile?"
            )
        if await cdp_answering(attach.url):
            say(f"Chrome is running for profile {name!r} at {attach.url} ({directory}).")
            return directory
        await asyncio.sleep(0.3)
    process.terminate()
    raise ChromeCommandError(f"Chrome did not start answering at {attach.url} in time.")
