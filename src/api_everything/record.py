"""Record mode, the pure part: turn what a browsing session saw into a recipe.

`api-everything record <url>` opens a visible browser, collects the JSON responses the page
receives, lets you pick one, and writes an ordinary recipe for it. This module holds every
step that needs no browser, so it is deterministic and easy to test: the same page URL and the
same picked response always produce the same recipe text.

Privacy rule: only structure is ever shown or stored (paths, key names, types, counts). Response
values, headers and cookies never reach the screen, the recipe or a log. The one exception is
the sample values of the parameters you chose, which come from the page URL you typed yourself.
"""

from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import yaml
from pydantic import ValidationError

from api_everything.recipe import Recipe

HEADER = (
    "# Recorded with `api-everything record`. No response values, headers or cookies are stored:\n"
    "# only key names and types. Key names and URL paths can themselves contain data, and\n"
    "# `check.params` holds the sample values from the page URL you recorded on, so read this\n"
    "# file before sharing it.\n"
)
SIGNATURE_DEPTH = 3
SHAPE_KEYS_SHOWN = 8
CHECK_KEYS_USED = 6

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_ID_SEGMENT = re.compile(r"^(?:\d+|[0-9a-fA-F]{16,})$")
_NAME_CHARS = re.compile(r"[^a-z0-9_-]+")
_PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
# A key like `user_8841` or a long hex id is data, not structure: it would also make a check
# that passes today and fails tomorrow.
_ID_LIKE_KEY = re.compile(r"\d{3,}|[0-9a-fA-F]{16,}")
_PUBLIC_SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu"}


class RecordError(Exception):
    """Recording cannot continue. The message says what to do."""


def signature(data: Any, depth: int = SIGNATURE_DEPTH) -> Any:
    """The nested key-and-type structure of a response, `depth` levels down. No values.

    A list is described by its first element (or empty); lengths are left out because they vary
    from one load to the next. Two responses with the same signature have the same shape.
    """
    if isinstance(data, dict):
        if depth <= 0:
            return "object"
        return {key: signature(value, depth - 1) for key, value in sorted(data.items())}
    if isinstance(data, list):
        if not data:
            return []
        return [signature(data[0], depth - 1)] if depth > 0 else "list"
    return type_name(data)


def signatures_match(a: Any, b: Any) -> bool:
    """Same structure. A `null` on either side matches anything: optional fields come and go."""
    if a == "null" or b == "null":
        return True
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(signatures_match(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return not a or not b or signatures_match(a[0], b[0])
    return a == b


@dataclass(frozen=True)
class Candidate:
    """One JSON response the page received. `data` stays in memory only; it is never written."""

    url: str
    status: int
    size: int
    shape: str
    data: Any
    seen: int = 1  # how many responses had this path and structure (the largest is kept)
    graphql_operation: str | None = None

    @property
    def structure(self) -> Any:
        return signature(self.data)


def extract_graphql_operations(url: str, post_data: str | bytes | None) -> list[str]:
    """Return GraphQL `operationName` values from a request URL query or JSON POST body."""
    names: list[str] = []
    for key, val in parse_qsl(urlsplit(url).query):
        if key == "operationName" and val:
            names.append(val)
    if post_data:
        try:
            raw = post_data.decode("utf-8") if isinstance(post_data, bytes) else post_data
            payload = json.loads(raw)
        except (UnicodeDecodeError, ValueError):
            payload = None
        if isinstance(payload, list):
            items = payload
        elif isinstance(payload, dict):
            items = [payload]
        else:
            items = []
        for item in items:
            if isinstance(item, dict):
                op = item.get("operationName")
                if isinstance(op, str) and op:
                    names.append(op)
    return names


def coalesce_actions(events: list[dict[str, str]]) -> list[dict[str, str]]:
    """Compact raw click/type events into clean, bounded recipe actions."""
    out: list[dict[str, str]] = []
    for ev in events:
        kind = ev.get("action")
        selector = (ev.get("selector") or "").strip()
        if not selector or kind not in ("click", "type"):
            continue
        if kind == "type":
            text = ev.get("text", "")
            # Replace an immediately preceding click or type on the same selector.
            same_target = (
                out
                and out[-1].get("selector") == selector
                and out[-1]["action"] in ("click", "type")
            )
            if same_target:
                out[-1] = {"action": "type", "selector": selector, "text": text}
            else:
                out.append({"action": "type", "selector": selector, "text": text})
        else:
            if out and out[-1] == {"action": "click", "selector": selector}:
                continue
            out.append({"action": "click", "selector": selector})
    return out[:50]


# --- describing a response, without its values ---------------------------------------------


def type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "list"
    return "object"


def describe_shape(data: Any) -> str:
    """Key names, types and list lengths of a response. Never any of its values."""
    if isinstance(data, list):
        return f"list({len(data)})"
    if not isinstance(data, dict):
        return type_name(data)
    parts = []
    for key in list(data)[:SHAPE_KEYS_SHOWN]:
        value = data[key]
        kind = f"list({len(value)})" if isinstance(value, list) else type_name(value)
        parts.append(f"{key}: {kind}")
    extra = len(data) - SHAPE_KEYS_SHOWN
    if extra > 0:
        parts.append(f"+{extra} more")
    return "{" + ", ".join(parts) + "}"


# --- URLs ------------------------------------------------------------------------------------


def _general_segment(segment: str) -> bool:
    return bool(_UUID.match(segment) or _ID_SEGMENT.match(segment))


def matcher_for(api_url: str) -> str:
    """An anchored regex for the picked response's host and path.

    Numeric, hex and UUID path segments become `[^/]+` so the same call with another id still
    matches. The query string is not part of it: the pattern ends where the path ends.
    """
    parts = urlsplit(api_url)
    segments = [
        "[^/]+" if _general_segment(seg) else re.escape(seg) for seg in parts.path.split("/")
    ]
    host = parts.hostname or ""
    origin = f"{host}:{parts.port}" if parts.port else host  # the port is part of the URL
    return f"{re.escape(origin)}{'/'.join(segments)}(\\?|$)"


def path_key(api_url: str) -> str:
    """What makes two responses 'the same call': host and generalised path, no query."""
    return matcher_for(api_url)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _slug(text: str) -> str:
    return _NAME_CHARS.sub("-", text.lower()).strip("-") or "data"


def name_for(page_url: str, api_url: str) -> str:
    """A `site.endpoint` name: the page's main domain label and the call's last path piece."""
    host = (urlsplit(page_url).hostname or "site").lower()
    labels = [label for label in host.split(".") if label != "www"]
    if _is_ip(host):
        site = "local"  # an address has no site name worth using
    else:
        # `shop.example.co.uk`: the site is `example`, not `co`
        if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _PUBLIC_SECOND_LEVEL:
            labels = labels[:-1]
        site = labels[-2] if len(labels) >= 2 else labels[0]
    pieces = [p for p in urlsplit(api_url).path.split("/") if p and not _general_segment(p)]
    endpoint = pieces[-1].rsplit(".", 1)[0] if pieces else "data"
    return f"{_slug(site)}.{_slug(endpoint)}"


def template_url(page_url: str, param_keys: list[str]) -> tuple[str, dict[str, str]]:
    """Replace the chosen query values of the page URL with `{{key}}`; return sample values."""
    parts = urlsplit(page_url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise RecordError(f"the page URL must start with http:// or https://, got {page_url!r}")
    present = dict(parse_qsl(parts.query, keep_blank_values=True))
    samples: dict[str, str] = {}
    for key in param_keys:
        if not _PARAM_NAME.match(key):
            raise RecordError(
                f"parameter name {key!r} must be lowercase letters, digits and '_', "
                "starting with a letter"
            )
        if key not in present:
            raise RecordError(
                f"the page URL has no query value named {key!r}; "
                f"it has: {', '.join(present) or 'none'}"
            )
        samples[key] = present[key]
    if not param_keys:
        return page_url, samples
    pieces = []
    for pair in parts.query.split("&"):
        name = pair.split("=", 1)[0]
        pieces.append(f"{name}={{{{{name}}}}}" if name in samples else pair)
    return parts._replace(query="&".join(pieces)).geturl(), samples


# --- choosing and building -------------------------------------------------------------------


def dedupe(found: list[Candidate]) -> list[Candidate]:
    """One candidate per call: the same path AND structure keeps its largest response.

    Responses on one path with different structures stay separate rows, because a recipe's
    matcher cannot tell them apart by URL and the person must see that they exist.
    """
    best: dict[str, Candidate] = {}
    order: list[str] = []
    for candidate in found:
        key = f"{path_key(candidate.url)}|{json.dumps(candidate.structure, sort_keys=True)}"
        if key not in best:
            order.append(key)
            best[key] = candidate
        else:
            kept = best[key]
            winner = candidate if candidate.size > kept.size else kept
            best[key] = Candidate(
                winner.url, winner.status, winner.size, winner.shape, winner.data, kept.seen + 1
            )
    return [best[key] for key in order]


def pick_by_text(candidates: list[Candidate], text: str) -> Candidate:
    hits = [c for c in candidates if text in c.url]
    if not hits:
        raise RecordError(f"no recorded response has {text!r} in its URL")
    if len(hits) > 1:
        raise RecordError(f"{len(hits)} recorded responses have {text!r} in their URL; be specific")
    return hits[0]


def expectations_for(data: Any) -> list[dict[str, Any]]:
    """Structure-only assertions: which keys exist and of what type, never their values."""
    if isinstance(data, list):
        return [{"path": "$", "type": "list", **({"non_empty": True} if data else {})}]
    if not isinstance(data, dict):
        return []
    out: list[dict[str, Any]] = []
    for key in sorted(data)[:CHECK_KEYS_USED]:
        value = data[key]
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) or _ID_LIKE_KEY.search(key):
            continue  # needs JSONPath quoting, or is data (an id): leave it out
        entry: dict[str, Any] = {"path": f"$.{key}"}
        kind = type_name(value)
        if kind != "null":
            entry["type"] = kind
        if isinstance(value, list) and value:
            entry["non_empty"] = True
        out.append(entry)
    return out


def build_recipe(
    page_url: str,
    candidate: Candidate,
    *,
    name: str | None = None,
    param_keys: list[str] | None = None,
    profile: str | None = None,
    actions: list[dict[str, Any]] | None = None,
    experimental_note: str | None = None,
) -> tuple[Recipe, dict[str, Any]]:
    """The recipe for one picked response, validated, plus the ordered dict it was made from."""
    keys = param_keys or []
    url, samples = template_url(page_url, keys)
    expect = expectations_for(candidate.data)
    if not expect:
        raise RecordError("that response has no named keys or items to check; pick another")
    params: dict[str, Any] = {}
    check_params: dict[str, Any] = {}
    for key, sample in samples.items():
        integer = sample.lstrip("-").isdigit()
        params[key] = {"type": "integer" if integer else "string"}
        check_params[key] = int(sample) if integer else sample
    recipe_name = name or name_for(page_url, candidate.url)
    matcher = matcher_for(candidate.url)
    if re.search(matcher, candidate.url) is None:  # cannot happen; guards a future edit
        raise RecordError("internal error: the generated matcher does not match its own URL")

    doc: dict[str, Any] = {"schema_version": 1, "name": recipe_name}
    doc["description"] = f"Recorded from {urlsplit(page_url).hostname}."
    if experimental_note:
        doc["status"] = "experimental"
    doc["session"] = f"profile:{profile}" if profile else "none"
    if params:
        doc["params"] = params
    doc["url"] = url
    if actions:
        doc["actions"] = actions
    matcher_doc: dict[str, Any] = {"url_regex": matcher}
    if candidate.graphql_operation:
        matcher_doc["graphql_operation"] = candidate.graphql_operation
    doc["matcher"] = matcher_doc
    doc["check"] = {**({"params": check_params} if check_params else {}), "expect": expect}
    try:
        return Recipe.model_validate(doc), doc
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        raise RecordError(f"the generated recipe is not valid ({problems})") from exc


def render_yaml(doc: dict[str, Any], *, note: str | None = None) -> str:
    """Deterministic text: fixed key order, no timestamps, so a re-record diffs cleanly."""
    head = HEADER
    if note:
        one_line = " ".join(note.split())
        head += f"# NOT VERIFIED: {one_line}\n"
    body = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100)
    return head + body


def recipe_path(recipes_dir: Path, recipe_name: str) -> Path:
    site, endpoint = recipe_name.split(".", 1)
    return recipes_dir / site / f"{endpoint}.yaml"
