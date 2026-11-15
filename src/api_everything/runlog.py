"""One structured log line per run, with metadata only.

A run's log line says what happened and how long it took. It never contains a response body,
a cookie, a token, or a raw parameter value: search terms and question slugs can reveal what
someone is interested in, and logs get pasted into bug reports. Parameters appear only as a
short hash, enough to tell "the same request again" from "a different one".
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Mapping
from typing import Any

logger = logging.getLogger("api_everything.runs")


def param_digest(params: Mapping[str, Any] | None) -> str | None:
    """A short, stable fingerprint of the parameters, or None when there are none."""
    if not params:
        return None
    canonical = json.dumps(sorted((str(k), str(v)) for k, v in params.items()))
    return hashlib.sha256(canonical.encode()).hexdigest()[:12]


def run_line(
    *,
    recipe: str,
    session: str,
    outcome: str,
    http_status: int,
    duration_ms: int,
    site_status: int | None = None,
    count: int | None = None,
    params: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The fields of one run's log line. Every value is metadata."""
    line: dict[str, Any] = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "event": "run",
        "recipe": recipe,
        "session": session,
        "outcome": outcome,
        "http_status": http_status,
        "duration_ms": duration_ms,
    }
    if site_status is not None:
        line["site_status"] = site_status
    if count is not None:
        line["count"] = count
    digest = param_digest(params)
    if digest is not None:
        line["params_hash"] = digest
    return line


def log_run(**fields: Any) -> None:
    logger.info(json.dumps(run_line(**fields), separators=(",", ":")))
