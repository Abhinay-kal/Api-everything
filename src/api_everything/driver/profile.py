"""A real-Chrome driver on one persistent profile, for `session: profile:<name>` recipes.

The profile directory holds a login the operator made by hand. Chrome allows only one
process per profile directory, and a persistent profile has exactly one browser context, so
every run shares that context and just opens its own tab. The pool therefore keeps a profile's
concurrency low (one at a time by default) and gives each profile its own queue.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from playwright.async_api import BrowserContext, Playwright, async_playwright
from playwright.async_api import Error as PlaywrightError

from api_everything.driver.base import BrowserDriver, Lease


class ChromeProfileDriver(BrowserDriver):
    def __init__(self, user_data_dir: Path, *, headless: bool = True) -> None:
        self._dir = user_data_dir
        self._headless = headless
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._alive = False
        self._closed = asyncio.Event()

    async def start(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._playwright = await async_playwright().start()
        try:
            self._context = await self._playwright.chromium.launch_persistent_context(
                str(self._dir), channel="chrome", headless=self._headless
            )
        except Exception:
            await self._playwright.stop()
            self._playwright = None
            raise
        self._alive = True
        # Playwright closes a persistent context when its browser exits for any reason.
        self._context.on("close", lambda _context: self._mark_dead())

    def _mark_dead(self) -> None:
        self._alive = False
        self._closed.set()

    async def wait_closed(self) -> None:
        """Return once the browser has closed (the user closed the window, or it crashed)."""
        await self._closed.wait()

    async def stop(self) -> None:
        context, playwright = self._context, self._playwright
        self._context = self._playwright = None
        self._alive = False
        try:
            if context is not None:
                with contextlib.suppress(Exception):  # it may already be gone
                    await context.close()
        finally:
            if playwright is not None:
                await playwright.stop()

    def is_alive(self) -> bool:
        return self._alive

    @asynccontextmanager
    async def lease_context(self) -> AsyncIterator[BrowserContext]:
        if self._context is None:
            raise RuntimeError("driver is not started: call start() or use 'async with'")
        yield self._context  # shared on purpose; never closed per run

    async def open_lease(self) -> Lease:
        if self._context is None:
            raise RuntimeError("driver is not started: call start() or use 'async with'")
        # The context is the profile's single shared one; the run owns only its tab.
        return Lease(self._context, await self._context.new_page())

    async def close_lease(self, lease: Lease) -> None:
        with contextlib.suppress(PlaywrightError):
            await lease.page.close()
