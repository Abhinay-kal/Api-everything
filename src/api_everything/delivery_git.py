"""The git side of recipe delivery: keep a shallow clone of each source up to date.

Only `git` is used, so a source can be any repository the user's own git can reach (their
credentials, SSH keys and credential helpers apply). Nothing from the repository is executed:
no hooks, no submodules, no `ext::` transport, and prompts for passwords are off so a scheduled
run fails instead of hanging.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from api_everything.config import RecipeSource

GIT_TIMEOUT_SECONDS = 120
_SAFE = [
    "-c", "protocol.ext.allow=never",
    "-c", "core.hooksPath=/dev/null",
    "-c", "core.fsmonitor=false",
]


class DeliveryError(Exception):
    """Delivery cannot continue. The message says what to do."""


def display_url(url: str) -> str:
    """The address with any `user:password@` removed, safe to print."""
    parts = urlsplit(url)
    if parts.username or parts.password:
        host = parts.hostname or ""
        host = f"{host}:{parts.port}" if parts.port else host
        return parts._replace(netloc=host).geturl()
    return url


def checkout_dir(source: RecipeSource, sources_dir: Path) -> Path:
    key = hashlib.sha256(f"{source.git}\n{source.ref}".encode()).hexdigest()[:16]
    return sources_dir.expanduser() / key


def _git(args: list[str], *, cwd: Path | None = None) -> str:
    if shutil.which("git") is None:
        raise DeliveryError("git is required for recipe delivery but was not found on PATH")
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    # ssh would otherwise stop to ask for a passphrase or host-key confirmation: fail instead.
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    try:
        done = subprocess.run(  # noqa: S603 - a fixed argument list, no shell
            ["git", *_SAFE, *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DeliveryError(f"git took longer than {GIT_TIMEOUT_SECONDS}s and was stopped") from exc
    if done.returncode != 0:
        lines = [ln for ln in done.stderr.strip().splitlines() if ln.strip()]
        reason = lines[-1] if lines else f"exit code {done.returncode}"
        raise DeliveryError(reason)
    return done.stdout.strip()


def head_commit(checkout: Path) -> str:
    return _git(["rev-parse", "HEAD"], cwd=checkout)


def sync(source: RecipeSource, sources_dir: Path) -> tuple[Path, str]:
    """Clone or update the source and return (its folder, the commit now checked out)."""
    target = checkout_dir(source, sources_dir)
    where = display_url(source.git)
    try:
        if (target / ".git").is_dir():
            fetch = ["fetch", "--depth", "1", "--no-tags", "--no-recurse-submodules"]
            _git([*fetch, "origin", source.ref], cwd=target)
            _git(["checkout", "--detach", "--force", "FETCH_HEAD"], cwd=target)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                shutil.rmtree(target)
            clone = ["clone", "--depth", "1", "--no-tags", "--single-branch"]
            _git([*clone, "--no-recurse-submodules", "--branch", source.ref, "--", source.git,
                  str(target)])
        return target, head_commit(target)
    except DeliveryError as exc:
        raise DeliveryError(f"could not fetch {where} ({source.ref}): {exc}") from exc
