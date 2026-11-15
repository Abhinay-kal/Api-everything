"""Recipe parameters: declaration, validation of caller input, and `{{name}}` templating.

A recipe declares its parameters (name, type, required, default). A caller passes values as
a query string or JSON body; they are checked against the declaration before anything runs.
A parameter may appear in the URL path, query or fragment and in action fields, but never
in the scheme or host, so a caller can never point the browser at a different site.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Literal
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field, field_validator

from api_everything.errors import RunError

PLACEHOLDER = re.compile(r"\{\{\s*([a-z][a-z0-9_]*)\s*\}\}")
PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off"}


class Param(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["string", "integer", "number", "boolean"] = "string"
    required: bool = True
    default: str | int | float | bool | None = None
    description: str = ""
    # Strings only: longest accepted value, and an optional full-match pattern.
    max_length: int = Field(default=200, ge=1, le=2000)
    pattern: str | None = None

    @field_validator("pattern")
    @classmethod
    def _compiles(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                re.compile(value)
            except re.error as exc:
                raise ValueError(f"not a valid regular expression: {exc}") from exc
        return value


def placeholders(text: str) -> set[str]:
    """Names used as `{{name}}` in a string."""
    return set(PLACEHOLDER.findall(text))


def _invalid(message: str, name: str) -> RunError:
    return RunError("invalid_params", message, http_status=400, meta={"param": name})


def _coerce(name: str, spec: Param, raw: Any) -> str:
    """Check one value against its declaration and return it as text for templating."""
    if spec.type == "boolean":
        if isinstance(raw, bool):
            return "true" if raw else "false"
        text = str(raw).strip().lower()
        if text in _TRUE:
            return "true"
        if text in _FALSE:
            return "false"
        raise _invalid(f"parameter {name!r} must be a boolean", name)
    if spec.type == "integer":
        if isinstance(raw, bool):
            raise _invalid(f"parameter {name!r} must be an integer", name)
        try:
            return str(int(str(raw).strip()))
        except ValueError:
            raise _invalid(f"parameter {name!r} must be an integer", name) from None
    if spec.type == "number":
        if isinstance(raw, bool):
            raise _invalid(f"parameter {name!r} must be a number", name)
        try:
            number = float(str(raw).strip())
        except ValueError:
            raise _invalid(f"parameter {name!r} must be a number", name) from None
        if number != number or number in (float("inf"), float("-inf")):
            raise _invalid(f"parameter {name!r} must be a finite number", name)
        return str(raw).strip()
    text = str(raw)
    if len(text) > spec.max_length:
        raise _invalid(f"parameter {name!r} is longer than {spec.max_length} characters", name)
    if spec.pattern is not None and not re.fullmatch(spec.pattern, text):
        raise _invalid(f"parameter {name!r} does not match the allowed pattern", name)
    return text


def bind_params(declared: Mapping[str, Param], given: Mapping[str, Any]) -> dict[str, str]:
    """Validate caller input against a recipe's declaration; return values as text.

    Unknown names are errors (a typo fails loudly), missing required ones are errors, and
    defaults fill the rest.
    """
    unknown = sorted(set(given) - set(declared))
    if unknown:
        raise _invalid(f"unknown parameter(s): {', '.join(unknown)}", unknown[0])
    bound: dict[str, str] = {}
    for name, spec in declared.items():
        if name in given:
            bound[name] = _coerce(name, spec, given[name])
        elif spec.default is not None:
            bound[name] = _coerce(name, spec, spec.default)
        elif spec.required:
            raise _invalid(f"missing required parameter {name!r}", name)
    return bound


def render(template: str, values: Mapping[str, str], *, url_encode: bool = False) -> str:
    """Replace `{{name}}` with its value; URL-encode it when filling a URL."""

    def fill(match: re.Match[str]) -> str:
        value = values.get(match.group(1), "")
        return quote(value, safe="") if url_encode else value

    return PLACEHOLDER.sub(fill, template)
