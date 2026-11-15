"""The error type every failed run raises, with a stable machine-readable code."""

from __future__ import annotations

from typing import Any


class RunError(Exception):
    """A run failed. `code` is stable and meant for programs; `message` is for people."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        http_status: int = 502,
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.meta = meta or {}
