"""The driver interface: a source of browsers.

A driver owns browser processes and hands out Playwright contexts. The real-Chrome driver
ships in v0.1; stealth Chromium and CDP-attach drivers arrive in v0.2 behind this same
interface, so the pool and engine never care which one is in use.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import AbstractAsyncContextManager
from types import TracebackType

from playwright.async_api import BrowserContext


class BrowserDriver(ABC):
    @abstractmethod
    async def start(self) -> None:
        """Launch the browser. Call once before handing out contexts."""

    @abstractmethod
    async def stop(self) -> None:
        """Close the browser and release everything it holds."""

    @abstractmethod
    def isolated_context(self) -> AbstractAsyncContextManager[BrowserContext]:
        """A fresh context with its own cookies and storage, closed when the block ends."""

    async def __aenter__(self) -> BrowserDriver:
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.stop()
