"""The one-time manual login: open a visible Chrome on a profile so you can sign in by hand.

The daemon never sees your credentials. You type them into a normal Chrome window; Chrome
keeps the session in the profile directory, and `profile:<name>` recipes reuse it later.

Chrome allows only one process per profile directory, so a running daemon that holds the
profile blocks this command. It checks for that and tells you to stop `serve` first, instead
of hanging or corrupting the profile.
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

import psutil

from api_everything.config import Config, ConfigError
from api_everything.driver import ChromeProfileDriver


class LoginError(Exception):
    """The login cannot proceed. The message says what to do."""


def profile_lock_pid(directory: Path) -> int | None:
    """The pid of a live Chrome holding this profile directory, or None.

    Chrome marks a profile in use with a `SingletonLock` symlink whose target is
    `<hostname>-<pid>`. A leftover lock from a crash points at a dead pid and is ignored.
    """
    lock = directory / "SingletonLock"
    try:
        target = os.readlink(lock)
    except OSError:
        return None
    pid_text = target.rsplit("-", 1)[-1]
    if not pid_text.isdigit():
        return None
    pid = int(pid_text)
    try:
        # A killed Chrome stays a zombie until its parent collects it. It holds no lock, so it
        # must not count as a live holder (it would refuse a restart for no reason).
        if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
            return None
    except psutil.NoSuchProcess:
        return None
    return pid


async def run_login(
    config: Config,
    name: str,
    *,
    url: str | None = None,
    headless: bool = False,
    wait: bool = True,
    say=print,
) -> Path:
    """Open Chrome on the profile and (if `wait`) keep it open until you close the window."""
    try:
        directory = config.profile_dir(name)
    except ConfigError as exc:
        raise LoginError(str(exc)) from exc
    if config.profile_attach(name) is not None:
        raise LoginError(
            f"profile {name!r} attaches to a Chrome you start yourself. Run "
            f"`api-everything chrome {name}`, sign in in that window and leave it open."
        )
    holder = profile_lock_pid(directory)
    if holder is not None:
        raise LoginError(
            f"profile {name!r} is in use by a running Chrome (pid {holder}), probably the "
            "daemon. Stop `api-everything serve` first, then run this again."
        )

    driver = ChromeProfileDriver(directory, headless=headless)
    try:
        await driver.start()
    except Exception as exc:
        raise LoginError(f"Chrome could not be started: {type(exc).__name__}: {exc}") from exc
    try:
        async with driver.lease_context() as context:
            page = context.pages[0] if context.pages else await context.new_page()
            if url:
                with contextlib.suppress(Exception):  # the user can navigate by hand anyway
                    await page.goto(url)
        say(f"Chrome is open on profile {name!r} ({directory}).")
        if wait:
            say("Sign in to the site, then close the Chrome window (or press Ctrl-C) to finish.")
            await driver.wait_closed()
    finally:
        await driver.stop()
    return directory
