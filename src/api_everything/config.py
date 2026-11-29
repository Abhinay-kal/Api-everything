"""Daemon configuration: defaults, a YAML file, environment overrides and the API token.

Precedence, highest first: environment variables, then the YAML file, then the built-in
defaults. A first run works with no config at all.

The API token is deliberately different: it is read only from the environment
(`API_EVERYTHING_TOKEN`, or a file named by `API_EVERYTHING_TOKEN_FILE`) and is rejected if
it appears in the YAML file, so it cannot be committed by accident.

Any single value can be overridden with `API_EVERYTHING__<SECTION>__<KEY>`, for example
`API_EVERYTHING__POOL__NONE_SIZE=20`. Per-domain rate limits contain dots in their keys, so
they are set in the YAML file only.
"""

from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, model_validator

ENV_PREFIX = "API_EVERYTHING__"
TOKEN_ENV = "API_EVERYTHING_TOKEN"
TOKEN_FILE_ENV = "API_EVERYTHING_TOKEN_FILE"

# Profile names become directory names, so they must not be able to escape the profiles dir.
_PROFILE_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class ConfigError(Exception):
    """The configuration is invalid. The message says what to fix."""


class _Section(BaseModel):
    # Unknown keys are errors, so a typo like `queue_dept` fails loudly instead of being ignored.
    model_config = ConfigDict(extra="forbid")


class ServerConfig(_Section):
    host: str = "127.0.0.1"
    port: int = Field(default=8750, ge=1, le=65535)


DEFAULT_RECIPE_SOURCE = "https://github.com/Abhinay-kal/api-everything-recipes.git"

# `git clone` URL forms we accept. Anything else (notably `ext::` and `fd::`, which make git run
# a command) is refused, and a leading `-` could be read as an option.
_GIT_URL = re.compile(
    r"^(https://[^\s]+|ssh://[^\s]+|git@[A-Za-z0-9._-]+:[^\s]+|file:///[^\s]+|/[^\s]+|~/[^\s]+)$"
)
_GIT_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,100}$")


class RecipeSource(_Section):
    """A git repository `api-everything recipes pull` fetches shared recipes from.

    The repository holds `recipes/<site>/<endpoint>.yaml`. `ref` is a branch or tag.
    """

    git: str
    ref: str = "main"

    @model_validator(mode="after")
    def _safe(self) -> RecipeSource:
        if not _GIT_URL.match(self.git) or self.git.startswith("-"):
            raise ValueError(
                f"git must be an https://, ssh://, git@host:path, file:// or absolute path "
                f"address, got {self.git!r}"
            )
        if not _GIT_REF.match(self.ref) or ".." in self.ref:
            raise ValueError(f"ref must be a branch or tag name, got {self.ref!r}")
        return self


class AttachProfile(_Section):
    """A profile served by a Chrome you started yourself (`api-everything chrome <name>`).

    The daemon attaches to it over the Chrome DevTools Protocol instead of launching Chrome.
    Anything that can reach that port can control the browser, so only this machine is allowed.
    """

    attach: str

    @model_validator(mode="after")
    def _loopback_http_with_port(self) -> AttachProfile:
        parts = urlsplit(self.attach)
        try:
            port = parts.port
        except ValueError:
            port = None
        ok = (
            parts.scheme == "http"
            and parts.hostname is not None
            and _is_loopback(parts.hostname)
            and port is not None
            and parts.path in ("", "/")
            and not parts.query
            and not parts.fragment
        )
        if not ok:
            raise ValueError(
                f"attach must look like http://127.0.0.1:9222 (this machine only, with a "
                f"port), got {self.attach!r}"
            )
        return self

    @property
    def port(self) -> int:
        return urlsplit(self.attach).port or 0

    @property
    def url(self) -> str:
        return self.attach.rstrip("/")


class PoolConfig(_Section):
    # `none` session mode: isolated contexts in one non-persistent Chrome.
    none_size: int = Field(default=10, ge=1)
    queue_depth: int = Field(default=20, ge=0)
    # `profile:<name>` session mode: tabs in one persistent-profile Chrome, one at a time.
    profile_concurrency: int = Field(default=1, ge=1)
    # Isolated contexts, each with a blank page already open, kept ready so a run does not pay
    # to create one (about 200 to 700 ms). Each is used once and discarded, so isolation is
    # unchanged. Each costs memory (roughly a browser tab); 0 turns pre-warming off. They are
    # opened only while a Chrome is idle, never while its runs are in flight.
    warm_leases: int = Field(default=2, ge=0)
    # Each Chrome is replaced after this many runs or minutes (drained first).
    recycle_after_runs: int = Field(default=200, ge=1)
    recycle_after_minutes: int = Field(default=60, ge=1)
    # Opt-in lease reuse on the shared `session: none` lane (resets cookies + storage).
    reuse_contexts: bool = False
    reuse_max_runs: int = Field(default=20, ge=1)


class DeadlineConfig(_Section):
    default_seconds: float = Field(default=30.0, gt=0)
    max_seconds: float = Field(default=60.0, gt=0)


class LimitsConfig(_Section):
    max_body_bytes: int = Field(default=5 * 1024 * 1024, ge=1)
    max_collect_count: int = Field(default=50, ge=1)


class RateLimitConfig(_Section):
    """Token bucket: `rate_per_second` refills it, `burst` is its size."""

    rate_per_second: float = Field(default=1.0, gt=0)
    burst: int = Field(default=2, ge=1)
    # A run waits for a slot at most this long, then is rejected with 429.
    max_wait_seconds: float = Field(default=5.0, ge=0)


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server: ServerConfig = Field(default_factory=ServerConfig)
    pool: PoolConfig = Field(default_factory=PoolConfig)
    deadline: DeadlineConfig = Field(default_factory=DeadlineConfig)
    limits: LimitsConfig = Field(default_factory=LimitsConfig)
    rate_limit: RateLimitConfig = Field(default_factory=RateLimitConfig)
    # Per-domain overrides of `rate_limit`, keyed by host name, e.g. "www.reddit.com".
    rate_limits: dict[str, RateLimitConfig] = Field(default_factory=dict)

    # Which browser the shared (`session: none`) lane launches: your installed Google Chrome,
    # or Playwright's managed Chromium (needs `playwright install --only-shell chromium`).
    # Logged-in `profile:<name>` recipes always use real Chrome: Chrome and Chromium keep
    # their cookies in incompatible ways, so one profile cannot be shared between them.
    browser: Literal["chrome", "chromium"] = "chrome"

    recipes_dir: Path | None = None
    # Local Python hooks (`<name>.py` with `transform(data, params)`). Code you wrote and keep.
    hooks_dir: Path | None = None
    profiles_dir: Path = Path("~/.api-everything/profiles")
    # Per profile name: a directory (Chrome launched by the daemon on it), or
    # `{attach: "http://127.0.0.1:9222"}` (a Chrome you started with `api-everything chrome`).
    profiles: dict[str, Path | AttachProfile] = Field(default_factory=dict)

    # Where `api-everything recipes pull` fetches shared recipes from, and where applied ones
    # live. Applied recipes sit between the bundled ones and yours: yours always win by name.
    # Set `recipe_sources: []` to turn delivery off.
    recipe_sources: list[RecipeSource] = Field(
        default_factory=lambda: [RecipeSource(git=DEFAULT_RECIPE_SOURCE)]
    )
    community_dir: Path = Path("~/.api-everything/community")
    sources_dir: Path = Path("~/.api-everything/sources")
    # Where `api-everything repair` keeps drafted fixes until you apply or discard them.
    repairs_dir: Path = Path("~/.api-everything/repairs")

    # Recipes using the `eval` action are refused unless this is true.
    allow_eval: bool = False
    # Extra safety for logged-in sessions: a `profile:<name>` recipe that uses `eval` also
    # needs its own name listed here, since it would run custom JavaScript as you.
    allow_eval_in_profiles: list[str] = Field(default_factory=list)
    # Optional shell command run by `check --all` when a check fails.
    notify_command: str | None = None

    # Set from the environment only; see module docstring.
    token: SecretStr | None = None

    @model_validator(mode="after")
    def _check_consistency(self) -> Config:
        if self.deadline.default_seconds > self.deadline.max_seconds:
            raise ValueError("deadline.default_seconds must not exceed deadline.max_seconds")
        if not _is_loopback(self.server.host) and self.token is None:
            raise ValueError(
                f"refusing to bind {self.server.host!r} without an API token: set "
                f"{TOKEN_ENV} or {TOKEN_FILE_ENV}, or bind to 127.0.0.1"
            )
        return self

    def rate_limit_for(self, domain: str) -> RateLimitConfig:
        """The rate limit for a domain: its override if present, else the default."""
        return self.rate_limits.get(domain, self.rate_limit)

    def profile_dir(self, name: str) -> Path:
        """Where a named profile lives: its explicit mapping, else under `profiles_dir`."""
        if not _PROFILE_NAME.match(name):
            raise ConfigError(
                f"invalid profile name {name!r}: use lowercase letters, digits, '-' and '_'"
            )
        entry = self.profiles.get(name)
        if isinstance(entry, Path):
            return entry.expanduser()
        # An attached profile still has a folder: where `api-everything chrome` keeps it.
        return (self.profiles_dir / name).expanduser()

    def profile_attach(self, name: str) -> AttachProfile | None:
        """The attach setting of a profile, or None when the daemon launches its own Chrome."""
        if not _PROFILE_NAME.match(name):
            raise ConfigError(
                f"invalid profile name {name!r}: use lowercase letters, digits, '-' and '_'"
            )
        entry = self.profiles.get(name)
        return entry if isinstance(entry, AttachProfile) else None


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:  # a host name we cannot prove is loopback
        return False


def _set_nested(target: dict[str, Any], path: list[str], value: str, source: str) -> None:
    node = target
    for part in path[:-1]:
        child = node.setdefault(part, {})
        if not isinstance(child, dict):
            raise ConfigError(f"{source}: {part!r} is a value in the config, not a section")
        node = child
    if isinstance(node.get(path[-1]), dict):
        raise ConfigError(f"{source}: {path[-1]!r} is a section, not a single value")
    node[path[-1]] = value


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text()
    except OSError as exc:
        raise ConfigError(f"cannot read config file {path}: {exc.strerror}") from exc
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"config file {path} is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"config file {path} must contain a mapping at the top level")
    if "token" in data:
        raise ConfigError(
            f"config file {path} contains 'token'. The token is read only from "
            f"{TOKEN_ENV} or {TOKEN_FILE_ENV}, never from YAML, so it cannot be committed"
        )
    return data


def _read_token(env: Mapping[str, str]) -> str | None:
    direct, file_path = env.get(TOKEN_ENV), env.get(TOKEN_FILE_ENV)
    if direct and file_path:
        raise ConfigError(f"set only one of {TOKEN_ENV} and {TOKEN_FILE_ENV}, not both")
    if file_path:
        try:
            token = Path(file_path).expanduser().read_text().strip()
        except OSError as exc:
            raise ConfigError(
                f"cannot read {TOKEN_FILE_ENV} file {file_path}: {exc.strerror}"
            ) from exc
    else:
        token = (direct or "").strip()
    if (direct is not None or file_path) and not token:
        raise ConfigError("the API token is set but empty")
    return token or None


CONFIG_FILE_NAME = "api-everything.yaml"


def unused_config_warning(given: Path | None) -> str | None:
    """A warning when this folder holds a config file that nothing will read.

    The file is only read when named with `--config`, on purpose: a downloaded folder must not
    be able to point the daemon at code to run, or loosen its safety settings. Only the file's
    presence is looked at, never its content.
    """
    if given is not None or not Path(CONFIG_FILE_NAME).is_file():
        return None
    return (
        f"{CONFIG_FILE_NAME} in this folder is not being read; "
        f"add `--config {CONFIG_FILE_NAME}` to use it"
    )


def load_config(path: Path | None = None, env: Mapping[str, str] | None = None) -> Config:
    """Build the configuration from an optional YAML file plus the environment."""
    env = os.environ if env is None else env
    data: dict[str, Any] = _read_yaml(path) if path else {}

    for key, value in env.items():
        if key.startswith(ENV_PREFIX):
            parts = [p.lower() for p in key[len(ENV_PREFIX) :].split("__") if p]
            if parts:
                _set_nested(data, parts, value, source=key)

    token = _read_token(env)
    if token:
        data["token"] = token

    try:
        return Config.model_validate(data)
    except ValidationError as exc:
        lines = []
        for err in exc.errors():
            where = ".".join(str(p) for p in err["loc"]) or "config"
            lines.append(f"  {where}: {err['msg']}")
        raise ConfigError("invalid configuration:\n" + "\n".join(lines)) from exc
