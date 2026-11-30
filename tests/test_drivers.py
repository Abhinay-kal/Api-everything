"""The two real-Chrome drivers: isolated contexts versus one persistent profile."""

from __future__ import annotations

import os
import sys
import time

import psutil
import pytest

from api_everything.config import LimitsConfig
from api_everything.driver import (
    CHROMIUM_INSTALL_COMMAND,
    BrowserNotInstalled,
    ChromeDriver,
    ChromeProfileDriver,
    ChromiumDriver,
)
from api_everything.driver.chrome import is_missing_browser
from api_everything.engine import run_recipe
from api_everything.mock_site.app import ITEMS
from api_everything.recipe import Recipe


def mock_recipe(base: str) -> Recipe:
    return Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "mock.items",
            "url": f"{base}/page#/api/items",
            "matcher": {"url_regex": r"/api/items"},
            "check": {"expect": [{"path": "$.items"}]},
        }
    )


async def start_or_skip(driver):
    try:
        await driver.start()
    except Exception as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"real Chrome is not available: {exc}")


async def test_chrome_driver_reports_when_its_browser_dies(driver):
    own = ChromeDriver()
    await start_or_skip(own)
    try:
        assert own.is_alive()
        await own._browser.close()  # what a crash looks like from the outside
        assert not own.is_alive()
    finally:
        await own.stop()
    assert not own.is_alive()


async def test_chrome_driver_hands_each_lease_its_own_context(driver, mock_site):
    async with driver.lease_context() as first:
        await first.add_cookies([{"name": "k", "value": "v", "url": mock_site}])
    async with driver.lease_context() as second:
        assert await second.cookies() == []


async def test_a_profile_driver_runs_recipes_and_closes_its_tab(tmp_path, mock_site):
    profile = ChromeProfileDriver(tmp_path / "profile")
    await start_or_skip(profile)
    try:
        async with profile.lease_context() as context:
            tabs_before = len(context.pages)
        result = await run_recipe(
            profile, mock_recipe(mock_site), limits=LimitsConfig(), deadline_seconds=20
        )
        assert result.data == {"items": ITEMS}
        async with profile.lease_context() as context:
            assert len(context.pages) == tabs_before  # the run's tab was closed
    finally:
        await profile.stop()


async def test_a_profile_shares_its_session_between_runs(tmp_path, mock_site):
    profile = ChromeProfileDriver(tmp_path / "profile")
    await start_or_skip(profile)
    try:
        async with profile.lease_context() as first:
            await first.add_cookies([{"name": "login", "value": "abc", "url": mock_site}])
        async with profile.lease_context() as second:
            assert [c["name"] for c in await second.cookies()] == ["login"]
    finally:
        await profile.stop()


async def test_a_profile_login_survives_a_restart(tmp_path, mock_site):
    directory = tmp_path / "profile"
    cookie = {"name": "login", "value": "abc", "url": mock_site, "expires": time.time() + 3600}

    first = ChromeProfileDriver(directory)
    await start_or_skip(first)
    try:
        async with first.lease_context() as context:
            await context.add_cookies([cookie])
    finally:
        await first.stop()

    second = ChromeProfileDriver(directory)  # a new Chrome on the same profile directory
    await start_or_skip(second)
    try:
        async with second.lease_context() as context:
            assert [c["name"] for c in await context.cookies()] == ["login"]
    finally:
        await second.stop()


async def test_a_profile_driver_reports_when_its_browser_dies(tmp_path):
    profile = ChromeProfileDriver(tmp_path / "profile")
    await start_or_skip(profile)
    try:
        assert profile.is_alive()
        await profile._context.close()  # the context closing is how Playwright reports a crash
        assert not profile.is_alive()
    finally:
        await profile.stop()
    assert not profile.is_alive()


async def test_leasing_from_a_driver_that_was_never_started_is_a_clear_error(tmp_path):
    for driver in (ChromeDriver(), ChromeProfileDriver(tmp_path / "p")):
        with pytest.raises(RuntimeError, match="not started"):
            async with driver.lease_context():
                pass


# --- leases -----------------------------------------------------------------------------


async def test_a_chrome_lease_is_a_fresh_context_with_a_blank_page_and_is_isolated(
    driver, mock_site
):
    first = await driver.open_lease()
    second = await driver.open_lease()
    try:
        assert first.page.url == "about:blank"
        assert first.context is not second.context
        await first.context.add_cookies([{"name": "k", "value": "v", "url": mock_site}])
        assert await second.context.cookies() == []  # no state shared between leases
    finally:
        await driver.close_lease(first)
        await driver.close_lease(second)


async def test_releasing_a_lease_closes_its_context_and_never_raises(driver):
    lease = await driver.open_lease()
    await driver.close_lease(lease)
    assert lease.page.is_closed()
    await driver.close_lease(lease)  # releasing twice is harmless


async def test_the_lease_helper_releases_when_the_block_ends(driver):
    async with driver.lease() as lease:
        assert not lease.page.is_closed()
    assert lease.page.is_closed()


async def test_a_profile_lease_shares_the_context_and_closes_only_its_tab(tmp_path):
    profile = ChromeProfileDriver(tmp_path / "profile")
    await start_or_skip(profile)
    try:
        first, second = await profile.open_lease(), await profile.open_lease()
        assert first.context is second.context  # the profile's single shared context
        await profile.close_lease(first)
        assert first.page.is_closed() and not second.page.is_closed()
        await profile.close_lease(second)
    finally:
        await profile.stop()


# --- managed Chromium -------------------------------------------------------------------


async def test_managed_chromium_runs_a_recipe_with_an_isolated_context_per_lease(mock_site):
    chromium = ChromiumDriver()
    await start_or_skip(chromium)
    try:
        assert chromium.is_alive()
        # It really is Playwright's headless shell, not an installed Google Chrome.
        launched = {p.name() for p in psutil.Process().children(recursive=True)}
        assert "chrome-headless-shell" in launched, launched
        async with chromium.lease_context() as first:
            await first.add_cookies([{"name": "k", "value": "v", "url": mock_site}])
        async with chromium.lease_context() as second:
            assert await second.cookies() == []  # a new lease sees none of the last one's cookies

        async with chromium.lease() as lease:
            result = await run_recipe(
                chromium, mock_recipe(mock_site), lease=lease,
                limits=LimitsConfig(), deadline_seconds=30,
            )
        assert result.data == {"items": ITEMS}
    finally:
        await chromium.stop()
    assert not chromium.is_alive()


async def test_a_missing_managed_chromium_says_how_to_install_it(monkeypatch, tmp_path):
    """Real Playwright, pointed at an empty browsers folder: no browser needs to be absent."""
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    with pytest.raises(BrowserNotInstalled) as err:
        await ChromiumDriver().start()
    assert CHROMIUM_INSTALL_COMMAND in str(err.value)
    assert "--only-shell" in err.value.hint
    assert sys.executable in err.value.hint  # not `uv run`, which only works in a clone


def test_only_a_missing_binary_counts_as_a_missing_browser():
    from playwright.async_api import Error as PlaywrightError

    assert is_missing_browser(PlaywrightError("BrowserType.launch: Executable doesn't exist at /x"))
    assert is_missing_browser(PlaywrightError("Chromium distribution 'chrome' is not found at /x"))
    assert not is_missing_browser(PlaywrightError("Target page or browser has been closed"))
    assert not is_missing_browser(OSError("Executable doesn't exist"))  # not a Playwright error


# The words of a real launch on Debian 12 without the libraries, shortened.
_UNLOADABLE = (
    "BrowserType.launch: Target page, context or browser has been closed\n"
    "Browser logs:\n"
    "[pid=469][err] /home/u/chrome-headless-shell: error while loading shared libraries: "
    "libglib-2.0.so.0: cannot open shared object file: No such file or directory"
)


async def test_missing_system_libraries_say_how_to_install_them(monkeypatch):
    from playwright.async_api import BrowserType
    from playwright.async_api import Error as PlaywrightError

    async def launch(self, **kwargs):
        raise PlaywrightError(_UNLOADABLE)

    monkeypatch.setattr(BrowserType, "launch", launch)
    with pytest.raises(BrowserNotInstalled) as err:
        await ChromiumDriver().start()
    message = str(err.value)
    assert "system libraries are missing" in message
    assert "libglib-2.0.so.0" in message
    assert f"{sys.executable} -m playwright install-deps chromium" in message


async def test_a_missing_installed_browser_channel_is_reported_the_same_way():
    """Real Playwright asked for a channel that is not installed (Chrome Canary here).

    This is what a machine without Google Chrome sees for `browser: chrome`: it must be a
    `BrowserNotInstalled`, not a vague start failure that would be retried with a backoff.
    """

    class Canary(ChromeDriver):
        channel = "chrome-canary"
        browser_name = "Chrome Canary"

    canary = Canary()
    try:
        await canary.start()
    except BrowserNotInstalled as err:
        assert "Chrome Canary is not installed" in str(err)
    else:
        await canary.stop()
        pytest.skip("Chrome Canary happens to be installed here")
