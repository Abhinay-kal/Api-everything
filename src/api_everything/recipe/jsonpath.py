"""JSONPath helpers shared by `extract:` and the live `check:` assertions."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from jsonpath_ng.ext import parse


@lru_cache(maxsize=256)
def compile_path(path: str):
    """Parse a JSONPath expression, raising ValueError with a readable message."""
    try:
        return parse(path)
    except Exception as exc:  # the parser raises several unrelated error types
        raise ValueError(f"not a valid JSONPath: {path!r} ({type(exc).__name__})") from exc


def find_all(path: str, data: Any) -> list[Any]:
    """Every value the path selects, in document order. An absent path gives an empty list."""
    return [match.value for match in compile_path(path).find(data)]
