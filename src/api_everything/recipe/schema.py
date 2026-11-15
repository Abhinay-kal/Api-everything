"""The recipe format, validated with pydantic.

A recipe says: open this URL, capture the response that matches this rule. This first slice
has the minimum needed to run end to end; actions, params, `collect: all`, hooks and the
`check:` block are added in the following commits.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# `<site>.<endpoint>`, lowercase, for example `reddit.search`.
RECIPE_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*\.[a-z0-9][a-z0-9_-]*$")


class Matcher(BaseModel):
    """Which of the page's responses count as the capture."""

    model_config = ConfigDict(extra="forbid")

    url_regex: str
    # Statuses that count as a match. None means "any 2xx". A recipe may widen this, for
    # example to capture a 404 body deliberately.
    accept_status: list[int] | None = None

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


class Recipe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The recipe format version. A newer format than this code knows is rejected.
    schema_version: Literal[1]
    name: str = Field(description="`<site>.<endpoint>`, matching the file path")
    # The author's own revision label; free-form.
    recipe_version: str = "1"
    session: Literal["none"] = "none"
    url: str
    matcher: Matcher
    collect: Literal["first"] = "first"

    @field_validator("name")
    @classmethod
    def _name_shape(cls, value: str) -> str:
        if not RECIPE_NAME.match(value):
            raise ValueError("must look like '<site>.<endpoint>', lowercase (e.g. reddit.search)")
        return value
