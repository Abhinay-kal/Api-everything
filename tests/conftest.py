"""Shared fixtures: a running mock site and one real-Chrome driver for the whole run."""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
import pytest_asyncio
import uvicorn

from api_everything.driver import ChromeDriver
from api_everything.mock_site import create_app


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def mock_site() -> Iterator[str]:
    """Base URL of the token-gated mock site, served from a background thread."""
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{base}/healthz", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        raise RuntimeError("mock site did not start")
    yield base
    server.should_exit = True
    thread.join(timeout=5)


@pytest_asyncio.fixture(scope="session")
async def driver() -> AsyncIterator[ChromeDriver]:
    """One real Chrome for the whole run. Skipped locally if Chrome is missing, failed in CI."""
    chrome = ChromeDriver()
    try:
        await chrome.start()
    except Exception as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"real Chrome is not available: {exc}")
    yield chrome
    await chrome.stop()
