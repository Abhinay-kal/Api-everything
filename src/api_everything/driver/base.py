"""The driver interface: a source of browsers.

A driver owns a browser process and hands out Playwright contexts. The real-Chrome drivers
ship in v0.1; stealth Chromium and CDP-attach drivers arrive in v0.2 behind this same
interface, so the pool and engine never care which one is in use.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from types import TracebackType

from playwright.async_api import BrowserContext, Page


@dataclass
class Lease:
    """What one run uses: a browser context and a page (tab) already open in it.

    Opening a page costs far more than navigating one (hundreds of milliseconds against tens),
    so the pool opens leases ahead of time and hands them out ready to use.
    """

    context: BrowserContext
    page: Page


class BrowserDriver(ABC):
    @abstractmethod
    async def start(self) -> None:
        """Launch the browser. Call once before handing out contexts."""

    @abstractmethod
    async def stop(self) -> None:
        """Close the browser and release everything it holds."""

    @abstractmethod
    def lease_context(self) -> AbstractAsyncContextManager[BrowserContext]:
        """The context one run uses, released when the block ends.

        A driver that gives each run its own isolated context closes it afterwards. A driver
        built on one persistent profile hands out its single shared context and leaves it
        open, so the run only owns the tab it opens in it.
        """

    @abstractmethod
    async def open_lease(self) -> Lease:
        """Open a lease now: a context and a blank page, ready for one run."""

    @abstractmethod
    async def close_lease(self, lease: Lease) -> None:
        """Release a lease. Never raises: a browser that is already gone is fine."""

    @asynccontextmanager
    async def lease(self) -> AsyncIterator[Lease]:
        """Open a lease for one run and release it afterwards."""
        lease = await self.open_lease()
        try:
            yield lease
        finally:
            await self.close_lease(lease)

    def is_alive(self) -> bool:
        """False once the browser has died (crashed, killed or closed under us)."""
        return True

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
