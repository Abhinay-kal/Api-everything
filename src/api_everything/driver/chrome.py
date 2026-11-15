"""The real-Chrome driver: the user's installed Google Chrome, in Chrome's new headless mode.

Real Chrome is blocked by bot detection far less often than bundled Chromium, and it needs
no extra browser download when Chrome is already installed. Every run gets its own isolated
context (separate cookies and storage) from one shared browser process.
"""

from __future__ import annotations

import contextlib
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


class ChromeDriver(BrowserDriver):
    def __init__(self, *, headless: bool = True) -> None:
        self._headless = headless
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None

    async def start(self) -> None:
        self._playwright = await async_playwright().start()
        try:
            self._browser = await self._playwright.chromium.launch(
                channel="chrome", headless=self._headless
            )
        except Exception:
            await self._playwright.stop()
            self._playwright = None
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
