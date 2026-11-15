"""The login command's safety checks, plus one real (headless) Chrome run."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from api_everything.config import Config
from api_everything.login import LoginError, profile_lock_pid, run_login

pytestmark = pytest.mark.timeout(120)


def lock(directory: Path, target: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    os.symlink(target, directory / "SingletonLock")


def test_no_lock_means_the_profile_is_free(tmp_path):
    assert profile_lock_pid(tmp_path) is None
    assert profile_lock_pid(tmp_path / "does-not-exist") is None


def test_a_lock_held_by_a_live_process_is_reported(tmp_path):
    lock(tmp_path, f"somehost-{os.getpid()}")  # this very test process is alive
    assert profile_lock_pid(tmp_path) == os.getpid()


def test_a_stale_lock_from_a_crash_is_ignored(tmp_path):
    lock(tmp_path, "somehost-999999999")  # no such process
    assert profile_lock_pid(tmp_path) is None


def test_a_killed_chrome_that_is_still_a_zombie_does_not_hold_the_profile(tmp_path):
    import subprocess
    import sys

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        lock(tmp_path, f"somehost-{child.pid}")
        assert profile_lock_pid(tmp_path) == child.pid  # alive: it holds the profile
        child.kill()  # killed but not yet collected by its parent: a zombie
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            import psutil

            if psutil.Process(child.pid).status() == psutil.STATUS_ZOMBIE:
                break
            time.sleep(0.02)
        assert profile_lock_pid(tmp_path) is None
    finally:
        child.wait()


def test_a_malformed_lock_is_ignored(tmp_path):
    lock(tmp_path, "not-a-pid-at-all")
    assert profile_lock_pid(tmp_path) is None


async def test_login_refuses_a_profile_a_running_chrome_holds(tmp_path):
    config = Config(profiles_dir=tmp_path)
    lock(tmp_path / "demo", f"host-{os.getpid()}")
    with pytest.raises(LoginError, match="Stop `api-everything serve` first"):
        await run_login(config, "demo", headless=True, wait=False, say=lambda _m: None)


async def test_login_rejects_a_profile_name_that_could_escape_the_directory(tmp_path):
    config = Config(profiles_dir=tmp_path)
    for name in ("../etc", "a/b", "UPPER", ""):
        with pytest.raises(LoginError, match="invalid profile name"):
            await run_login(config, name, headless=True, wait=False, say=lambda _m: None)


async def test_login_opens_chrome_on_the_profile_and_leaves_it_ready(tmp_path):
    config = Config(profiles_dir=tmp_path / "profiles")
    messages = []
    try:
        directory = await run_login(
            config, "demo", headless=True, wait=False, say=messages.append
        )
    except LoginError as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"real Chrome is not available: {exc}")
    assert directory == tmp_path / "profiles" / "demo"
    assert directory.is_dir()  # Chrome created the profile there
    assert any("demo" in m for m in messages)
    assert profile_lock_pid(directory) is None  # and released it again
