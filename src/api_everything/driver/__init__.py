"""Browser drivers: sources of Playwright browsers behind one interface."""

from __future__ import annotations

from typing import Literal

from api_everything.driver.attach import BrowserNotRunning, ChromeAttachDriver
from api_everything.driver.base import BrowserDriver, Lease
from api_everything.driver.chrome import (
    CHROMIUM_INSTALL_COMMAND,
    BrowserNotInstalled,
    ChromeDriver,
    ChromiumDriver,
)
from api_everything.driver.profile import ChromeProfileDriver

BrowserChoice = Literal["chrome", "chromium"]


def shared_driver_class(browser: BrowserChoice) -> type[ChromeDriver]:
    """The driver class for the shared (`session: none`) lane, from the `browser` setting."""
    return ChromiumDriver if browser == "chromium" else ChromeDriver


__all__ = [
    "CHROMIUM_INSTALL_COMMAND",
    "BrowserChoice",
    "BrowserDriver",
    "BrowserNotInstalled",
    "BrowserNotRunning",
    "ChromeAttachDriver",
    "ChromeDriver",
    "ChromeProfileDriver",
    "ChromiumDriver",
    "Lease",
    "shared_driver_class",
]
