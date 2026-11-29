"""The shared-lane driver: one non-persistent browser, a fresh isolated context per run.

Two flavours share this class and differ only in which browser they launch:

- `ChromeDriver` launches the user's installed Google Chrome (Playwright `channel="chrome"`),
  in Chrome's new headless mode. It needs no extra download when Chrome is installed.
- `ChromiumDriver` launches Playwright's own managed Chromium (the headless shell). It needs
  one download (`playwright install --only-shell chromium`) but not Google Chrome, which is
  what a Linux server or CI machine usually has.

Every run gets its own isolated context (separate cookies and storage) from one shared
browser process. Neither flavour hides that it is automated.
"""

from __future__ import annotations

import contextlib
import re
import shlex
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from playwright.async_api import (
    Browser,
    BrowserContext,
    Playwright,
    async_playwright,
)
from playwright.async_api import Error as PlaywrightError

from api_everything.driver.base import BrowserDriver, Lease

# The Playwright of the environment that is running, so the commands work the same from a
# clone, `uvx` or `pip`, and download the browser version this install expects.
_PLAYWRIGHT = f"{shlex.quote(sys.executable)} -m playwright"
CHROMIUM_INSTALL_COMMAND = f"{_PLAYWRIGHT} install --only-shell chromium"

# Playwright reports a missing browser as a plain Error. These phrases are how it words it:
# "Executable doesn't exist at ..." for its own downloads, "Chromium distribution 'chrome' is
# not found at ..." for an installed channel such as Google Chrome.
_MISSING_MARKERS = ("Executable doesn't exist", "is not found at")
# A browser that is there but cannot load on this machine (usual on a fresh Linux server). The
# first is the Linux loader's own words, in the browser's log; the second is Playwright's.
_LIBRARY_MARKERS = ("error while loading shared libraries", "Host system is missing dependencies")


class BrowserNotInstalled(Exception):
    """The browser cannot be used until something is installed. `hint` says exactly how.

    Retrying cannot help, so callers fail fast instead of backing off and trying again.
    """

    def __init__(self, browser: str, hint: str, *, problem: str = "is not installed") -> None:
        super().__init__(f"{browser} {problem}. {hint}")
        self.browser = browser
        self.hint = hint


def is_missing_browser(exc: BaseException) -> bool:
    """True when a Playwright launch error means the browser binary is not there."""
    return isinstance(exc, PlaywrightError) and any(m in str(exc) for m in _MISSING_MARKERS)


def missing_libraries(browser: str, channel: str | None, exc: BaseException):
    """The error to raise if a launch failed for want of system libraries, else None."""
    text = str(exc)
    if not isinstance(exc, PlaywrightError) or not any(m in text for m in _LIBRARY_MARKERS):
        return None
    first = re.search(r"error while loading shared libraries: ([^\s:]+)", text)
    named = f" (the first one missing is {first[1]})" if first else ""
    return BrowserNotInstalled(
        browser,
        "Install them once, as administrator: "
        f"`sudo {_PLAYWRIGHT} install-deps {channel or 'chromium'}`, then start again.",
        problem=f"cannot start because system libraries are missing{named}",
    )


class ChromeDriver(BrowserDriver):
    # `None` means Playwright's own Chromium; a name such as "chrome" means an installed browser.
    channel: str | None = "chrome"
    browser_name = "Google Chrome"
    install_hint = (
        "Install Google Chrome, or use the managed Chromium instead: run "
        f"`{CHROMIUM_INSTALL_COMMAND}` once, then start with API_EVERYTHING__BROWSER=chromium "
        "(or `browser: chromium` in a config file passed with --config)."
    )

    def __init__(self, *, headless: bool = True) -> None:
        self._headless = headless
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None

    async def start(self) -> None:
        self._playwright = await async_playwright().start()
        try:
            self._browser = await self._playwright.chromium.launch(
                channel=self.channel, headless=self._headless
            )
        except Exception as exc:
            await self._playwright.stop()
            self._playwright = None
            if is_missing_browser(exc):
                raise BrowserNotInstalled(self.browser_name, self.install_hint) from exc
            if unloadable := missing_libraries(self.browser_name, self.channel, exc):
                raise unloadable from exc
            raise

    async def stop(self) -> None:
        browser, playwright = self._browser, self._playwright
        self._browser = self._playwright = None
        try:
            if browser is not None:
                await browser.close()
        finally:
            if playwright is not None:
                await playwright.stop()

    def is_alive(self) -> bool:
        return self._browser is not None and self._browser.is_connected()

    @asynccontextmanager
    async def lease_context(self) -> AsyncIterator[BrowserContext]:
        if self._browser is None:
            raise RuntimeError("driver is not started: call start() or use 'async with'")
        context = await self._browser.new_context()
        try:
            yield context
        finally:
            await context.close()

    async def open_lease(self) -> Lease:
        if self._browser is None:
            raise RuntimeError("driver is not started: call start() or use 'async with'")
        context = await self._browser.new_context()
        try:
            return Lease(context, await context.new_page())
        except BaseException:
            with contextlib.suppress(PlaywrightError):
                await context.close()
            raise

    async def close_lease(self, lease: Lease) -> None:
        with contextlib.suppress(PlaywrightError):  # the browser may already be gone
            await lease.context.close()


class ChromiumDriver(ChromeDriver):
    """Playwright's managed Chromium (headless shell) instead of installed Google Chrome."""

    channel = None
    browser_name = "Playwright's managed Chromium"
    install_hint = f"Run `{CHROMIUM_INSTALL_COMMAND}` once, then start again."
