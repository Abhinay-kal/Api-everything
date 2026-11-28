"""The recipe format, validated with pydantic.

A recipe says: open this URL, optionally do some actions, capture the response that matches
this rule, optionally reshape it. Everything that can be checked without a browser is
checked here, at load time, so a bad recipe fails at startup with the file and field named.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from api_everything.errors import RunError
from api_everything.recipe.actions import Action, Eval, Goto
from api_everything.recipe.jsonpath import compile_path, find_all
from api_everything.recipe.params import PARAM_NAME, Param, bind_params, placeholders

# `<site>.<endpoint>`, lowercase, for example `reddit.search`.
RECIPE_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*\.[a-z0-9][a-z0-9_-]*$")
HOOK_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
# Same shape as the profile names the config accepts, so a recipe can never name a profile the
# config would refuse (or one that escapes the profiles directory).
SESSION_PROFILE = re.compile(r"^profile:[a-z0-9][a-z0-9_-]{0,63}$")
_HOST_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
# WHATWG URL parses any host whose final label is decimal, octal or hex (even bare `0x`) as IPv4.
_IPV4_ENDS_IN_NUMBER = re.compile(r"^(?:[0-9]+|0[xX][0-9A-Fa-f]*)\Z")
# A plain ASCII `scheme://host[:port]` or IPv6 literal. Browsers read `\` as `/` and
# `user@host` as a login, so `https://evil.example\@shop.example.com/x` goes to evil.example in
# Chrome while Python's URL parser reports shop.example.com. Parameters may fill the path, query
# or fragment, never the scheme or host.
PLAIN_ORIGIN = re.compile(
    rf"^(https?)://({_HOST_LABEL}(?:\.{_HOST_LABEL})*|\[[0-9A-Fa-f:.]+\])"
    r"(?::([1-9][0-9]{0,4}))?(?:[/?#]|\Z)"
)


def plain_origin(url: str) -> str | None:
    """`scheme://host[:port]` for a plain URL, or None when the authority is invalid or unusual."""
    match = PLAIN_ORIGIN.match(url)
    if match is None:
        return None
    scheme, host, port = match.groups()
    if port is not None and int(port) > 65535:
        return None
    if host.startswith("["):
        try:
            normalized = f"[{ipaddress.IPv6Address(host[1:-1])}]"
        except ValueError:
            return None
    else:
        if len(host) > 253:
            return None
        if _IPV4_ENDS_IN_NUMBER.match(host.rsplit(".", 1)[-1]):
            try:
                normalized = str(ipaddress.IPv4Address(host))
            except ValueError:
                return None
        else:
            normalized = host.lower()
    return f"{scheme}://{normalized}" + (f":{port}" if port else "")

JsonType = Literal["string", "integer", "number", "boolean", "list", "object"]
_TYPE_CHECKS: dict[str, Any] = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "list": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}


class Matcher(BaseModel):
    """Which of the page's responses count as the capture."""

    model_config = ConfigDict(extra="forbid")

    # Searched against the FULL response URL, query string included. Anchor it to the API
    # path: a loose pattern can match the page's own document before the API call.
    url_regex: str
    # Statuses that count as a match. None means "any 2xx".
    accept_status: list[int] | None = None
    # Optional GraphQL operationName to match (checked in JSON POST body or query string).
    graphql_operation: str | None = Field(default=None, min_length=1)
    # Network transport to capture: standard HTTP JSON, WebSocket frames, or Server-Sent Events.
    transport: Literal["http", "ws", "sse"] = "http"

    @field_validator("url_regex")
    @classmethod
    def _compiles(cls, value: str) -> str:
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"not a valid regular expression: {exc}") from exc
        return value

    def accepts_status(self, status: int) -> bool:
        if self.accept_status is None:
            return 200 <= status < 300
        return status in self.accept_status


class Expectation(BaseModel):
    """One assertion about a live check's result."""

    model_config = ConfigDict(extra="forbid")

    path: str
    non_empty: bool = False
    type: JsonType | None = None

    @field_validator("path")
    @classmethod
    def _valid_path(cls, value: str) -> str:
        compile_path(value)
        return value

    def failures(self, data: Any) -> list[str]:
        """Why `data` does not satisfy this expectation (empty list means it does)."""
        found = find_all(self.path, data)
        if not found:
            return [f"{self.path}: nothing found"]
        problems: list[str] = []
        if self.non_empty:
            for value in found:
                if value in (None, "", [], {}):
                    problems.append(f"{self.path}: found an empty value")
                    break
        if self.type is not None and not all(_TYPE_CHECKS[self.type](v) for v in found):
            problems.append(f"{self.path}: not all values are of type {self.type}")
        return problems


class Check(BaseModel):
    """What a passing live check is: sample params plus assertions about the result."""

    model_config = ConfigDict(extra="forbid")

    params: dict[str, str | int | float | bool] = Field(default_factory=dict)
    expect: list[Expectation] = Field(min_length=1)


class PaginateConfig(BaseModel):
    """Declarative multi-page capture via a next-page selector or incrementing URL param."""

    model_config = ConfigDict(extra="forbid")

    next_selector: str | None = Field(default=None, min_length=1)
    param: str | None = Field(default=None, min_length=1)
    start: int = Field(default=1, ge=0)
    max_pages: int = Field(default=5, ge=1, le=20)
    pause_ms: int = Field(default=300, ge=0, le=5000)
    dedupe_by: str | None = None

    @field_validator("dedupe_by")
    @classmethod
    def _valid_dedupe_path(cls, value: str | None) -> str | None:
        if value is not None:
            compile_path(value)
        return value

    @model_validator(mode="after")
    def _one_strategy(self) -> PaginateConfig:
        if bool(self.next_selector) == bool(self.param):
            raise ValueError("paginate must set exactly one of `next_selector` or `param`")
        return self


class Recipe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The recipe format version. A newer format than this code knows is rejected.
    schema_version: Literal[1]
    name: str = Field(description="`<site>.<endpoint>`, matching the file path")
    # The author's own revision label; free-form.
    recipe_version: str = "1"
    description: str = ""
    # `experimental` recipes are known not to work reliably (a site blocks automated access,
    # or the recipe is unverified). `check --all` skips them unless asked.
    status: Literal["stable", "experimental"] = "stable"
    # Whose identity the run uses: `none` (a fresh isolated context, no saved login) or
    # `profile:<name>` (a named persistent profile the operator signed in to by hand).
    session: str = "none"
    params: dict[str, Param] = Field(default_factory=dict)
    url: str
    actions: list[Action] = Field(default_factory=list, max_length=50)
    matcher: Matcher
    # `first`: return the first match and stop early. `all`: keep matching until the actions
    # finish and the page goes quiet, return every match in arrival order, up to `max_count`.
    collect: Literal["first", "all"] = "first"
    max_count: int = Field(default=20, ge=1, le=1000)
    # After the actions finish, how long the page must stay quiet before the run ends.
    settle_ms: int = Field(default=500, ge=0, le=5000)
    # Optional in-memory response cache TTL in seconds (0 = disabled).
    cache_ttl: int = Field(default=0, ge=0, le=86400)
    # Optional per-recipe deadline cap in seconds (cannot exceed server deadline.max_seconds).
    deadline_seconds: float | None = Field(default=None, gt=0, le=60)
    # Optional declarative pagination loop.
    paginate: PaginateConfig | None = None
    # If the page navigates to a URL matching this, and nothing matched, the run fails with
    # `login_required` (a logged-out session) instead of a vague timeout.
    logged_out_url_regex: str | None = None
    # Optional JSONPath extraction. Each value is always a list of everything the path selects.
    extract: dict[str, str] = Field(default_factory=dict)
    # Name of a local post-processing hook (a file in the operator's hooks directory).
    hook: str | None = None
    check: Check

    @field_validator("name")
    @classmethod
    def _name_shape(cls, value: str) -> str:
        if not RECIPE_NAME.match(value):
            raise ValueError("must look like '<site>.<endpoint>', lowercase (e.g. reddit.search)")
        return value

    @field_validator("session")
    @classmethod
    def _session_mode(cls, value: str) -> str:
        if value != "none" and not SESSION_PROFILE.match(value):
            raise ValueError(
                "must be 'none' or 'profile:<name>' (name: lowercase letters, digits, '-', '_')"
            )
        return value

    @field_validator("params")
    @classmethod
    def _param_names(cls, value: dict[str, Param]) -> dict[str, Param]:
        for name in value:
            if not PARAM_NAME.match(name):
                raise ValueError(f"parameter name {name!r} must be lowercase letters, digits, '_'")
        return value

    @field_validator("hook")
    @classmethod
    def _hook_name(cls, value: str | None) -> str | None:
        if value is not None and not HOOK_NAME.match(value):
            raise ValueError("hook must be a plain name: lowercase letters, digits and '_'")
        return value

    @field_validator("logged_out_url_regex")
    @classmethod
    def _logged_out_regex_compiles(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                re.compile(value)
            except re.error as exc:
                raise ValueError(f"not a valid regular expression: {exc}") from exc
        return value

    @field_validator("extract")
    @classmethod
    def _extract_paths(cls, value: dict[str, str]) -> dict[str, str]:
        for path in value.values():
            compile_path(path)
        return value

    @model_validator(mode="after")
    def _cross_checks(self) -> Recipe:
        urls = [self.url] + [a.url for a in self.actions if isinstance(a, Goto)]
        for url in urls:
            if plain_origin(url) is None:
                raise ValueError(
                    f"url {url!r} must start with a literal http(s) scheme and plain host[:port] "
                    "(no credentials, backslashes or parameters in the host)"
                )
        used: set[str] = set()
        for url in urls:
            used |= placeholders(url)
        for action in self.actions:
            if isinstance(action, Eval) and placeholders(action.script):
                # A caller-supplied value pasted into JavaScript would be code injection.
                raise ValueError("an eval script must not contain {{parameters}}")
            for text in _action_strings(action):
                used |= placeholders(text)
        undeclared = sorted(used - set(self.params))
        if undeclared:
            raise ValueError(f"uses undeclared parameter(s): {', '.join(undeclared)}")
        unused = sorted(set(self.params) - used)
        if unused:
            raise ValueError(f"declares parameter(s) that are never used: {', '.join(unused)}")
        if self.paginate and self.paginate.param and self.paginate.param not in self.params:
            raise ValueError(
                f"paginate.param {self.paginate.param!r} must be declared in params"
            )
        try:
            bind_params(self.params, self.check.params)
        except RunError as exc:
            raise ValueError(f"check.params: {exc.message}") from None
        return self

    @property
    def uses_eval(self) -> bool:
        return any(isinstance(action, Eval) for action in self.actions)

    @property
    def profile_name(self) -> str | None:
        """The profile this recipe runs in, or None for `session: none`."""
        return self.session.removeprefix("profile:") if self.session != "none" else None


def _action_strings(action: Any) -> list[str]:
    """Every free-text field of an action, where `{{name}}` may appear."""
    return [
        value
        for key, value in action.model_dump().items()
        if key != "action" and isinstance(value, str)
    ]
