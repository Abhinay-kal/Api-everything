"""The real-Chrome driver: the user's installed Google Chrome, in Chrome's new headless mode.

Real Chrome is blocked by bot detection far less often than bundled Chromium, and it needs
no extra browser download when Chrome is already installed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from playwright.async_api import Browser, BrowserContext, Playwright, async_playwright

from api_everything.driver.base import BrowserDriver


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
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None

    @asynccontextmanager
    async def isolated_context(self) -> AsyncIterator[BrowserContext]:
        if self._browser is None:
            raise RuntimeError("driver is not started: call start() or use 'async with'")
        context = await self._browser.new_context()
        try:
            yield context
        finally:
            await context.close()
