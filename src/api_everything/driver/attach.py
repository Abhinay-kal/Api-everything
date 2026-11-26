"""A driver that attaches to a Chrome you started yourself, over the DevTools protocol.

You start that Chrome with `api-everything chrome <name>` (a normal, visible Chrome on its own
profile folder, listening on this machine only), sign in by hand, and leave it open. The daemon
connects to it, gives each run its own tab in the profile's single shared context, and when it
stops it only disconnects: your Chrome and its tabs stay open.

This is not a way to drive your everyday Chrome: Chrome 136 and later ignores remote debugging
on its default profile, so the Chrome you attach to is always a separate, dedicated one.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from playwright.async_api import Browser, BrowserContext, Playwright, async_playwright
from playwright.async_api import Error as PlaywrightError

from api_everything.driver.base import BrowserDriver, Lease


class BrowserNotRunning(Exception):
    """No Chrome is answering at the attach address. `str(exc)` says how to start one."""


class ChromeAttachDriver(BrowserDriver):
    def __init__(self, url: str, profile: str) -> None:
        self._url = url
        self._profile = profile
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None

    async def start(self) -> None:
        self._playwright = await async_playwright().start()
        try:
            self._browser = await self._playwright.chromium.connect_over_cdp(
                self._url, timeout=5_000
            )
            # The profile's own context: its cookies are the login the user made by hand.
            if not self._browser.contexts:
                raise BrowserNotRunning(self._not_running("it has no browser context"))
            self._context = self._browser.contexts[0]
        except BrowserNotRunning:
            await self._abandon()
            raise
        except Exception as exc:
            await self._abandon()
            if isinstance(exc, PlaywrightError):
                raise BrowserNotRunning(self._not_running("nothing answered there")) from exc
            raise

    def _not_running(self, why: str) -> str:
        return (
            f"no Chrome is attached for profile {self._profile!r} at {self._url} ({why}). "
            f"Start it with `api-everything chrome {self._profile}` and leave it open"
        )

    async def _abandon(self) -> None:
        playwright, self._playwright = self._playwright, None
        self._browser = self._context = None
        if playwright is not None:
            await playwright.stop()

    async def stop(self) -> None:
        """Disconnect. Never closes the user's Chrome or the tabs it already had."""
        browser, playwright = self._browser, self._playwright
        self._browser = self._playwright = self._context = None
        try:
            if browser is not None:
                with contextlib.suppress(PlaywrightError):
                    await browser.close()  # for an attached browser this only disconnects
        finally:
            if playwright is not None:
                await playwright.stop()

    def is_alive(self) -> bool:
        return self._browser is not None and self._browser.is_connected()

    @asynccontextmanager
    async def lease_context(self) -> AsyncIterator[BrowserContext]:
        if self._context is None:
            raise RuntimeError("driver is not started: call start() or use 'async with'")
        yield self._context  # shared on purpose; never closed per run

    async def open_lease(self) -> Lease:
        if self._context is None:
            raise RuntimeError("driver is not started: call start() or use 'async with'")
        return Lease(self._context, await self._context.new_page())

    async def close_lease(self, lease: Lease) -> None:
        with contextlib.suppress(PlaywrightError):  # only the run's own tab, never the user's
            await lease.page.close()
