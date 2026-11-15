"""The fixed list of recipe actions. Every one is a bounded step on the page.

`eval` runs custom JavaScript and is the only action that can change what the page sends,
so it is refused unless the operator sets `allow_eval: true`.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_SCROLLS = 50
MAX_WAIT_MS = 10_000


class _Action(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Goto(_Action):
    action: Literal["goto"]
    url: str


class Scroll(_Action):
    action: Literal["scroll"]
    # Scroll to the bottom this many times (capped). With `until_end`, stop early once the
    # page stops growing.
    times: int = Field(default=1, ge=1, le=MAX_SCROLLS)
    until_end: bool = False
    pause_ms: int = Field(default=300, ge=0, le=5000)


class Click(_Action):
    action: Literal["click"]
    selector: str


class Type(_Action):
    action: Literal["type"]
    selector: str
    text: str


class Wait(_Action):
    action: Literal["wait"]
    ms: int = Field(ge=0, le=MAX_WAIT_MS)


class Eval(_Action):
    action: Literal["eval"]
    script: str


Action = Annotated[Goto | Scroll | Click | Type | Wait | Eval, Field(discriminator="action")]
