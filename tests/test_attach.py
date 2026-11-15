"""Attaching to a Chrome the user started: the `chrome` command and the attach driver."""

from __future__ import annotations

import os
import socket

import httpx
import psutil
import pytest

import api_everything.chrome_cmd as chrome_cmd
from api_everything.chrome_cmd import (
    ChromeCommandError,
    cdp_answering,
    chrome_args,
    find_chrome,
    start_chrome,
)
from api_everything.config import Config, RateLimitConfig
from api_everything.errors import RunError
from api_everything.login import LoginError, profile_lock_pid, run_login
from api_everything.mock_site.app import ITEMS
from api_everything.pool import Pool
from api_everything.recipe import Recipe

pytestmark = pytest.mark.timeout(120)

FAST = RateLimitConfig(rate_per_second=100_000, burst=100_000, max_wait_seconds=0)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def attached_config(tmp_path, port: int) -> Config:
    return Config(
        profiles_dir=tmp_path / "profiles",
        rate_limit=FAST,
        profiles={"demo": {"attach": f"http://127.0.0.1:{port}"}},
    )


def recipe_for(base: str, page: str = "page#/api/items", **extra) -> Recipe:
    return Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "mock.items",
            "session": "profile:demo",
            "url": f"{base}/{page}",
            "matcher": {"url_regex": r"/api/items"},
            "check": {"expect": [{"path": "$.items"}]},
            **extra,
        }
    )


# --- no browser needed -------------------------------------------------------------------


def test_chrome_is_started_listening_on_this_machine_only_with_its_own_folder(tmp_path):
    args = chrome_args("/x/chrome", tmp_path / "p", 9333)
    assert args[0] == "/x/chrome"
    assert "--remote-debugging-port=9333" in args
    assert "--remote-debugging-address=127.0.0.1" in args  # never the network
    assert f"--user-data-dir={tmp_path / 'p'}" in args  # Chrome 136+ needs a non-default folder
    assert "--headless=new" not in args  # visible by default: you sign in by hand
    assert "--headless=new" in chrome_args("/x/chrome", tmp_path, 1, headless=True)


async def test_chrome_command_refuses_a_profile_that_is_not_attached(tmp_path):
    config = Config(profiles_dir=tmp_path)
    with pytest.raises(ChromeCommandError, match="attach: http://127.0.0.1:9222"):
        await start_chrome(config, "demo")


async def test_chrome_command_refuses_a_port_another_program_uses(tmp_path):
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        config = attached_config(tmp_path, holder.getsockname()[1])
        with pytest.raises(ChromeCommandError, match="already in use by another program"):
            await start_chrome(config, "demo", chrome_path="/nonexistent")


async def test_chrome_command_refuses_a_profile_open_in_a_chrome_without_debugging(tmp_path):
    config = attached_config(tmp_path, free_port())
    folder = config.profile_dir("demo")
    folder.mkdir(parents=True)
    os.symlink(f"somehost-{os.getpid()}", folder / "SingletonLock")  # a live holder
    with pytest.raises(ChromeCommandError, match="not started with remote debugging"):
        await start_chrome(config, "demo", chrome_path="/nonexistent")


async def test_chrome_command_says_so_when_chrome_is_not_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(chrome_cmd, "find_chrome", lambda: None)
    with pytest.raises(ChromeCommandError, match="Google Chrome was not found"):
        await start_chrome(attached_config(tmp_path, free_port()), "demo")


async def test_login_points_an_attached_profile_at_the_chrome_command(tmp_path):
    config = attached_config(tmp_path, free_port())
    with pytest.raises(LoginError, match="api-everything chrome demo"):
        await run_login(config, "demo")


async def test_nothing_answering_is_not_a_chrome():
    assert not await cdp_answering(f"http://127.0.0.1:{free_port()}")


async def test_a_run_without_the_chrome_running_says_how_to_start_it(mock_site, tmp_path):
    pool = Pool(attached_config(tmp_path, free_port()))
    try:
        with pytest.raises(RunError) as err:
            await pool.run(recipe_for(mock_site), deadline_seconds=30)
    finally:
        await pool.stop()
    assert (err.value.code, err.value.http_status) == ("browser_unavailable", 503)
    assert "api-everything chrome demo" in err.value.message


# --- a real Chrome -----------------------------------------------------------------------


async def started_or_skip(config: Config):
    if find_chrome() is None and not os.environ.get("CI"):
        pytest.skip("real Chrome is not available")
    return await start_chrome(config, "demo", headless=True, say=lambda *_: None)


def stop_chrome(folder) -> None:
    pid = profile_lock_pid(folder)
    if pid is not None:
        proc = psutil.Process(pid)
        for child in proc.children(recursive=True):
            child.kill()
        proc.kill()


async def page_count(url: str) -> int:
    async with httpx.AsyncClient() as client:
        targets = (await client.get(f"{url}/json/list", timeout=5)).json()
    return len([t for t in targets if t["type"] == "page"])


async def test_the_daemon_attaches_runs_a_recipe_and_leaves_your_chrome_open(mock_site, tmp_path):
    port = free_port()
    config = attached_config(tmp_path, port)
    url = f"http://127.0.0.1:{port}"
    folder = await started_or_skip(config)
    pool = Pool(config)
    try:
        assert await cdp_answering(url)
        pages_before = await page_count(url)

        result = await pool.run(recipe_for(mock_site), deadline_seconds=60)
        assert result.data == {"items": ITEMS}
        assert pool.stats()["lanes"]["profile:demo"]["concurrency"] == 1

        await pool.stop()  # the daemon goes away ...
        assert await cdp_answering(url)  # ... and your Chrome is still there
        assert await page_count(url) == pages_before  # with the tabs it had; the run's closed
    finally:
        await pool.stop()
        stop_chrome(folder)


async def test_a_logged_out_page_in_an_attached_chrome_names_the_chrome_command(
    mock_site, tmp_path
):
    port = free_port()
    config = attached_config(tmp_path, port)
    folder = await started_or_skip(config)
    pool = Pool(config)
    try:
        gated = recipe_for(mock_site, page="page-gated", logged_out_url_regex=r"/login$")
        with pytest.raises(RunError) as err:
            await pool.run(gated, deadline_seconds=60)
        assert err.value.code == "login_required" and err.value.http_status == 401
        assert "api-everything chrome demo" in err.value.message
    finally:
        await pool.stop()
        stop_chrome(folder)


async def test_the_daemon_reconnects_after_you_restart_the_chrome(mock_site, tmp_path):
    port = free_port()
    config = attached_config(tmp_path, port)
    folder = await started_or_skip(config)
    pool = Pool(config)
    try:
        assert (await pool.run(recipe_for(mock_site), deadline_seconds=60)).data == {"items": ITEMS}
        stop_chrome(folder)  # you closed it
        for _ in range(50):
            if not await cdp_answering(f"http://127.0.0.1:{port}"):
                break
        with pytest.raises(RunError) as err:
            await pool.run(recipe_for(mock_site), deadline_seconds=30)
        assert err.value.code in {"browser_crashed", "browser_unavailable"}

        await started_or_skip(config)  # you started it again
        pool._lanes["profile:demo"].holder._retry_at = 0.0  # skip the short wait between tries
        assert (await pool.run(recipe_for(mock_site), deadline_seconds=60)).data == {"items": ITEMS}
    finally:
        await pool.stop()
        stop_chrome(folder)
