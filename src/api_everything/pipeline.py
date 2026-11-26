"""Recipe pipeline: probe sites, scaffold YAML drafts, promote verified recipes, render catalog.

    api-everything probe <url_or_site_id>       inspect live XHR/fetch JSON calls in Chrome
    api-everything scaffold <name_or_site_id>   generate a draft YAML recipe (optional --probe)
    api-everything promote <recipe_name>        run N consecutive live checks; mark stable

The 100-site developer registry lives in `catalog/sites.yaml` and renders `docs/CATALOG.md`.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote, urlsplit

import yaml
from playwright.async_api import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from api_everything.check import (
    CheckResult,
    check_recipes,
    daemon_base_url,
    daemon_is_running,
)
from api_everything.check import (
    daemon_runner as make_daemon_runner,
)
from api_everything.config import Config
from api_everything.driver import BrowserDriver, ChromeDriver
from api_everything.engine import RunResult
from api_everything.errors import RunError
from api_everything.hooks import load_hooks
from api_everything.pool import Pool
from api_everything.recipe import Recipe, render
from api_everything.recipe.loader import (
    LoadedRecipes,
    RecipeLoadError,
    bundled_recipes_dir,
    load_recipes,
)
from api_everything.recipe.params import PARAM_NAME, PLACEHOLDER, placeholders
from api_everything.recipe.schema import RECIPE_NAME, SESSION_PROFILE, Expectation

CatalogStatus = Literal["stable", "experimental", "candidate", "blocked"]
CaptureMode = Literal["xhr", "json_endpoint", "unknown"]

_SITE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_ENDPOINT = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

_NOISE_HOST_PARTS = (
    "google-analytics.com",
    "googletagmanager.com",
    "doubleclick.net",
    "googleadservices.com",
    "cloudflareinsights.com",
    "sentry.io",
    "segment.io",
    "segment.com",
    "mixpanel.com",
    "amplitude.com",
    "hotjar.com",
    "clarity.ms",
    "telemetry.",
    "plausible.io",
    "intercom.io",
    "awswaf.com",
)

_NOISE_PATH_PARTS = (
    "/cdn-cgi/",
    "/i18n/",
    "/translations",
    "/packs/assets/",
    "/telemetry",
    "/analytics",
    "/metrics",
)

_LOW_SIGNAL_PATH_PARTS = (
    "site_metadata",
    "feature_flags",
    "feature-flags",
    "experiments",
    "config.json",
    "manifest.json",
    "getconfig",
    "/config",
    "/geolocation",
    "/_health",
    "/features/",
)

_PREFERRED_LIST_KEYS = ("hits", "items", "results", "data", "records", "entries", "stories")
_PREFERRED_ITEM_KEYS = ("id", "objectID", "title", "name", "full_name", "slug", "url")


class PipelineError(Exception):
    """A pipeline input, catalog, or file operation failed."""


class SiteEntry(BaseModel):
    """One site in the developer target catalog (`catalog/sites.yaml`)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    category: str
    url: str
    endpoint: str = "search"
    session: str = "none"
    capture_mode: CaptureMode = "unknown"
    status: CatalogStatus = "candidate"
    recipe: str | None = None
    sample_params: dict[str, str | int | float | bool] = Field(default_factory=dict)
    notes: str = ""

    @field_validator("id")
    @classmethod
    def _valid_id(cls, value: str) -> str:
        if not _SITE_ID.match(value):
            raise ValueError("site id must be lowercase letters, digits, '-' or '_'")
        return value

    @field_validator("endpoint")
    @classmethod
    def _valid_endpoint(cls, value: str) -> str:
        if not _ENDPOINT.match(value):
            raise ValueError("endpoint must be lowercase letters, digits, '-' or '_'")
        return value

    @field_validator("session")
    @classmethod
    def _valid_session(cls, value: str) -> str:
        if value != "none" and not SESSION_PROFILE.match(value):
            raise ValueError("session must be 'none' or 'profile:<name>'")
        return value

    @field_validator("url")
    @classmethod
    def _valid_url(cls, value: str) -> str:
        if not re.match(r"^https?://[^/?#{}\s]+(?:[/?#]|$)", value):
            raise ValueError("url must start with a literal http(s) scheme and host")
        return value

    @field_validator("recipe")
    @classmethod
    def _valid_recipe(cls, value: str | None) -> str | None:
        if value is not None and not RECIPE_NAME.match(value):
            raise ValueError("recipe must look like '<site>.<endpoint>'")
        return value

    @property
    def target_recipe_name(self) -> str:
        return self.recipe or f"{self.id}.{self.endpoint}"


class SiteCatalog(BaseModel):
    """The machine-readable target catalog (`catalog/sites.yaml`)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    sites: list[SiteEntry] = Field(default_factory=list)

    def by_id(self, site_id: str) -> SiteEntry | None:
        for entry in self.sites:
            if entry.id == site_id:
                return entry
        return None


@dataclass
class ProbeHit:
    url: str
    status: int
    resource_type: str
    content_type: str
    shape: str
    keys: list[str] = field(default_factory=list)
    is_noise: bool = False
    suggested_regex: str = ""
    suggested_expect: list[dict[str, Any]] = field(default_factory=list)
    sample_data: Any = None


@dataclass
class ProbeReport:
    target_url: str
    final_url: str
    document_status: int | None
    blocked: bool
    hits: list[ProbeHit] = field(default_factory=list)

    @property
    def candidates(self) -> list[ProbeHit]:
        return [h for h in self.hits if not h.is_noise and 200 <= h.status < 300]

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_url": self.target_url,
            "final_url": self.final_url,
            "document_status": self.document_status,
            "blocked": self.blocked,
            "hits": [
                {
                    "url": h.url,
                    "status": h.status,
                    "resource_type": h.resource_type,
                    "content_type": h.content_type,
                    "shape": h.shape,
                    "keys": h.keys,
                    "is_noise": h.is_noise,
                    "suggested_regex": h.suggested_regex,
                    "suggested_expect": h.suggested_expect,
                }
                for h in self.hits
            ],
        }


def default_catalog_path() -> Path:
    cwd_path = Path.cwd() / "catalog" / "sites.yaml"
    if cwd_path.is_file():
        return cwd_path
    repo_path = Path(__file__).resolve().parents[2] / "catalog" / "sites.yaml"
    if repo_path.is_file():
        return repo_path
    return cwd_path


def default_catalog_doc_path(catalog_path: Path) -> Path:
    return catalog_path.resolve().parent.parent / "docs" / "CATALOG.md"


def _no_dup_yaml_load(text: str) -> Any:
    """Parse YAML while rejecting duplicate mapping keys at every nesting level."""

    class _NoDupSafeLoader(yaml.SafeLoader):
        pass

    def _construct_mapping(
        loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False
    ) -> dict[Any, Any]:
        mapping: dict[Any, Any] = {}
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node, deep=deep)
            if key in mapping:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found duplicate key {key!r}",
                    key_node.start_mark,
                )
            mapping[key] = loader.construct_object(value_node, deep=deep)
        return mapping

    _NoDupSafeLoader.add_constructor(
        yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
    )
    return yaml.load(text, Loader=_NoDupSafeLoader)


def load_catalog(path: Path | None = None) -> SiteCatalog:
    catalog_path = path or default_catalog_path()
    if not catalog_path.is_file():
        raise PipelineError(f"catalog file not found: {catalog_path}")
    try:
        raw = _no_dup_yaml_load(catalog_path.read_text())
    except (OSError, yaml.YAMLError) as exc:
        raise PipelineError(f"cannot read catalog {catalog_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise PipelineError(f"catalog {catalog_path} must contain a mapping at the top level")
    try:
        catalog = SiteCatalog.model_validate(raw)
    except ValidationError as exc:
        problems = [
            f"{'.'.join(str(p) for p in err['loc']) or 'catalog'}: {err['msg']}"
            for err in exc.errors()
        ]
        raise PipelineError("invalid catalog:\n  " + "\n  ".join(problems)) from exc
    seen: set[str] = set()
    dups: list[str] = []
    for entry in catalog.sites:
        if entry.id in seen:
            dups.append(entry.id)
        seen.add(entry.id)
    if dups:
        raise PipelineError(f"duplicate site id(s) in catalog: {', '.join(sorted(set(dups)))}")
    return catalog


def save_catalog(catalog: SiteCatalog, path: Path) -> None:
    payload = catalog.model_dump(mode="json", exclude_none=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True))


def render_catalog_markdown(catalog: SiteCatalog) -> str:
    """Render `docs/CATALOG.md` from `catalog/sites.yaml`."""
    counts: dict[str, int] = {"stable": 0, "experimental": 0, "candidate": 0, "blocked": 0}
    for site in catalog.sites:
        counts[site.status] = counts.get(site.status, 0) + 1

    lines = [
        f"# Developer Target Catalog ({len(catalog.sites)} Sites)",
        "",
        "Generated from [`catalog/sites.yaml`](../catalog/sites.yaml). "
        f"Total sites: **{len(catalog.sites)}** "
        f"(`stable`: {counts['stable']}, `experimental`: {counts['experimental']}, "
        f"`candidate`: {counts['candidate']}, `blocked`: {counts['blocked']}).",
        "",
        "Use the built-in pipeline to turn any site into a verified recipe:",
        "",
        "```bash",
        "uv run api-everything probe <site-id>",
        "uv run api-everything scaffold <site-id> --probe --out-dir recipes_staging",
        "uv run api-everything promote <site>.<endpoint> --recipes-dir recipes_staging",
        "```",
        "",
        "| # | ID | Site | Category | Status | Mode | Recipe | Notes |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for idx, site in enumerate(catalog.sites, start=1):
        recipe_col = f"`{site.recipe}`" if site.recipe else f"`{site.id}.{site.endpoint}` (planned)"
        notes = site.notes.replace("|", "\\|").replace("\n", " ").strip()
        lines.append(
            f"| {idx} | `{site.id}` | {site.name} | {site.category} | "
            f"`{site.status}` | `{site.capture_mode}` | {recipe_col} | {notes} |"
        )
    lines.append("")
    return "\n".join(lines)


def _is_noise_url(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    path = parts.path.lower()
    return any(part in host for part in _NOISE_HOST_PARTS) or any(
        part in path for part in _NOISE_PATH_PARTS
    )


def suggest_url_regex(url: str, *, path_param_values: list[str] | None = None) -> str:
    """Build an anchored `matcher.url_regex` from a concrete or templated URL."""
    parts = urlsplit(url)
    host = re.escape(parts.netloc)
    raw_path = parts.path or "/"
    pieces: list[str] = []
    pos = 0
    for match in PLACEHOLDER.finditer(raw_path):
        pieces.append(re.escape(raw_path[pos : match.start()]))
        pieces.append(r"[^/?#]+")
        pos = match.end()
    tail = raw_path[pos:]
    if path_param_values and not pieces:
        seg_parts = raw_path.split("/")
        non_empty = [v for v in path_param_values if v]
        values_set = set(non_empty) | {quote(v, safe="") for v in non_empty}
        rebuilt: list[str] = []
        i = 0
        while i < len(seg_parts):
            matched_multi = False
            for val in non_empty:
                if "/" in val:
                    val_segs = val.split("/")
                    if seg_parts[i : i + len(val_segs)] == val_segs:
                        rebuilt.append(r"[^?#]+")
                        i += len(val_segs)
                        matched_multi = True
                        break
            if matched_multi:
                continue
            seg = seg_parts[i]
            if seg and (seg in values_set or unquote(seg) in values_set):
                rebuilt.append(r"[^/?#]+")
            elif seg and any(v in seg for v in values_set):
                val_pat = re.compile(
                    "|".join(re.escape(v) for v in sorted(values_set, key=len, reverse=True))
                )
                seg_pieces: list[str] = []
                seg_pos = 0
                for m in val_pat.finditer(seg):
                    seg_pieces.append(re.escape(seg[seg_pos : m.start()]))
                    seg_pieces.append(r"[^/?#]+")
                    seg_pos = m.end()
                seg_pieces.append(re.escape(seg[seg_pos:]))
                rebuilt.append("".join(seg_pieces))
            else:
                rebuilt.append(re.escape(seg))
            i += 1
        return rf"{host}{'/'.join(rebuilt)}(\?|$)"
    pieces.append(re.escape(tail))
    return rf"{host}{''.join(pieces)}(\?|$)"


def _infer_item_expectation(
    data: Any, items: list[Any], prefix: str
) -> dict[str, Any] | None:
    if not items or not isinstance(items[0], dict):
        return None
    for key in _PREFERRED_ITEM_KEYS:
        val = items[0].get(key)
        candidate: dict[str, Any] | None = None
        if isinstance(val, str) and val:
            candidate = {"path": f"{prefix}.{key}", "non_empty": True, "type": "string"}
        elif isinstance(val, int) and not isinstance(val, bool):
            candidate = {"path": f"{prefix}.{key}", "type": "integer"}
        if candidate is None:
            continue
        if all(isinstance(item, dict) and key in item for item in items) and not (
            Expectation(**candidate).failures(data)
        ):
            return candidate
    return None


def infer_expectations(data: Any) -> list[dict[str, Any]]:
    """Infer sensible `check.expect` assertions from captured JSON data."""
    if isinstance(data, list):
        if not data:
            return [{"path": "$", "type": "list"}]
        expects: list[dict[str, Any]] = [{"path": "$", "non_empty": True, "type": "list"}]
        item_exp = _infer_item_expectation(data, data, "$[*]")
        if item_exp is not None:
            expects.append(item_exp)
        return expects

    if isinstance(data, dict):
        for key in _PREFERRED_LIST_KEYS:
            val = data.get(key)
            if isinstance(val, list) and val:
                expects = [{"path": f"$.{key}", "non_empty": True, "type": "list"}]
                item_exp = _infer_item_expectation(data, val, f"$.{key}[*]")
                if item_exp is not None:
                    expects.append(item_exp)
                return expects
        for key, val in data.items():
            if isinstance(val, list) and val and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
                return [{"path": f"$.{key}", "non_empty": True, "type": "list"}]
        for key, val in data.items():
            if isinstance(val, str) and val and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
                return [{"path": f"$.{key}", "non_empty": True, "type": "string"}]
        if data:
            return [{"path": "$", "non_empty": True, "type": "object"}]

    return [{"path": "$"}]


def _describe_json(data: Any) -> tuple[str, list[str]]:
    if isinstance(data, dict):
        keys = [str(k) for k in list(data.keys())[:10]]
        return f"object({len(data)} keys)", keys
    if isinstance(data, list):
        keys = (
            [str(k) for k in list(data[0].keys())[:10]]
            if data and isinstance(data[0], dict)
            else []
        )
        return f"list[{len(data)}]", keys
    return type(data).__name__, []


def _same_site(hit_host: str, target_host: str) -> bool:
    if not target_host or not hit_host:
        return False
    return (
        hit_host == target_host
        or hit_host.endswith("." + target_host)
        or target_host.endswith("." + hit_host)
    )


def _hit_sort_key(hit: ProbeHit, *, target_host: str = "") -> tuple[int, int, int, int, int, int]:
    is_api = 0 if not hit.is_noise else 1
    is_2xx = 0 if 200 <= hit.status < 300 else 1
    is_xhr = 0 if hit.resource_type in ("xhr", "fetch") else 1
    hit_parts = urlsplit(hit.url)
    hit_host = (hit_parts.hostname or "").lower()
    same_domain = 0 if _same_site(hit_host, target_host) else 1
    is_low_signal = 1 if any(p in hit_parts.path.lower() for p in _LOW_SIGNAL_PATH_PARTS) else 0
    has_list = (
        0
        if (
            isinstance(hit.sample_data, list)
            or (
                isinstance(hit.sample_data, dict)
                and any(isinstance(v, list) and v for v in hit.sample_data.values())
            )
        )
        else 1
    )
    return (is_api, is_2xx, is_xhr, is_low_signal, same_domain, has_list)


def resolve_probe_url(
    target: str,
    *,
    catalog: SiteCatalog | None = None,
    params: dict[str, str] | None = None,
    url_override: str | None = None,
) -> tuple[str, SiteEntry | None]:
    """Turn a URL, `<site>.<endpoint>`, or catalog site ID into a concrete URL ready for Chrome."""
    entry: SiteEntry | None = None
    url = url_override or target
    if not target.startswith(("http://", "https://")):
        site_id = target.split(".", 1)[0] if "." in target and RECIPE_NAME.match(target) else target
        if catalog is None:
            if url_override is None:
                raise PipelineError(
                    f"target {target!r} is not a URL and no catalog is available to look it up"
                )
        else:
            entry = catalog.by_id(site_id)
            if entry is None and url_override is None:
                raise PipelineError(f"unknown site id {target!r} in catalog")
            if url_override is None and entry is not None:
                url = entry.url

    merged: dict[str, str] = {}
    if entry is not None:
        merged.update({k: str(v) for k, v in entry.sample_params.items()})
    if params:
        merged.update(params)

    needed = placeholders(url)
    missing = sorted(needed - set(merged))
    if missing:
        for key in missing:
            merged[key] = "ai"
    return render(url, merged, url_encode=True), entry


async def probe_target(
    url: str,
    *,
    wait_ms: int = 2500,
    driver: BrowserDriver | None = None,
) -> ProbeReport:
    """Open `url` in Chrome and record every JSON response the page receives."""
    if wait_ms < 0:
        raise PipelineError("--wait-ms must be at least 0")
    own_driver = driver is None
    active_driver = driver or ChromeDriver(headless=True)
    if own_driver:
        try:
            await active_driver.start()
        except Exception as exc:
            raise PipelineError(f"Chrome could not be started: {exc}") from exc

    raw_tasks: list[asyncio.Task[ProbeHit | None]] = []
    doc_status: int | None = None
    final_url = url

    async def read_response(resp: Response) -> ProbeHit | None:
        ct = resp.headers.get("content-type", "")
        rtype = resp.request.resource_type
        if "json" not in ct.lower() and rtype not in ("xhr", "fetch"):
            return None
        try:
            body = await asyncio.wait_for(resp.body(), timeout=5.0)
        except Exception:
            return None
        try:
            data = json.loads(body)
        except ValueError:
            return None
        shape, keys = _describe_json(data)
        noise = _is_noise_url(resp.url)
        return ProbeHit(
            url=resp.url,
            status=resp.status,
            resource_type=rtype,
            content_type=ct.split(";")[0].strip(),
            shape=shape,
            keys=keys,
            is_noise=noise,
            suggested_regex=suggest_url_regex(resp.url),
            suggested_expect=infer_expectations(data),
            sample_data=data,
        )

    def on_response(resp: Response) -> None:
        raw_tasks.append(asyncio.create_task(read_response(resp)))

    try:
        async with active_driver.lease() as lease:
            page = lease.page
            page.set_default_timeout(15_000)
            page.on("response", on_response)
            try:
                nav_resp = await page.goto(url, wait_until="domcontentloaded")
                if nav_resp is not None:
                    doc_status = nav_resp.status
                await page.wait_for_timeout(wait_ms)
                final_url = page.url
                page.remove_listener("response", on_response)
                pending = list(raw_tasks)
                results = await asyncio.gather(*pending, return_exceptions=True)
            except BaseException:
                page.remove_listener("response", on_response)
                pending = list(raw_tasks)
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                raise
    except Exception as exc:
        raise PipelineError(f"probe failed for {url}: {exc}") from exc
    finally:
        if own_driver:
            await active_driver.stop()

    target_host = (urlsplit(url).hostname or "").lower()
    hits = [item for item in results if isinstance(item, ProbeHit)]
    hits.sort(key=lambda h: _hit_sort_key(h, target_host=target_host))
    blocked = doc_status in (401, 403, 429, 503) and not any(
        not h.is_noise and 200 <= h.status < 300 for h in hits
    )
    return ProbeReport(
        target_url=url,
        final_url=final_url,
        document_status=doc_status,
        blocked=blocked,
        hits=hits,
    )


def parse_kv_params(items: list[str]) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise PipelineError(f"invalid --param {item!r}: expected KEY=VALUE")
        key, value = item.split("=", 1)
        if not PARAM_NAME.match(key):
            raise PipelineError(
                f"invalid parameter name {key!r}: use lowercase letters, digits, '_'"
            )
        parsed[key] = value
    return parsed


def scaffold_recipe(
    target: str,
    *,
    out_dir: Path,
    catalog: SiteCatalog | None = None,
    url: str | None = None,
    url_regex: str | None = None,
    session: str | None = None,
    params: dict[str, str] | None = None,
    probe_report: ProbeReport | None = None,
    overwrite: bool = False,
) -> tuple[Path, Recipe]:
    """Generate a validated draft YAML recipe (`status: experimental` until promoted)."""
    entry: SiteEntry | None = None
    if "." in target and RECIPE_NAME.match(target):
        site_id, endpoint = target.split(".", 1)
        if catalog is not None:
            entry = catalog.by_id(site_id)
    elif _SITE_ID.match(target):
        if catalog is None:
            raise PipelineError(
                f"target {target!r} looks like a site id, but no catalog was loaded; "
                "pass '<site>.<endpoint>' or --catalog"
            )
        entry = catalog.by_id(target)
        if entry is None:
            raise PipelineError(f"unknown site id {target!r} in catalog")
        site_id, endpoint = entry.target_recipe_name.split(".", 1)
    else:
        raise PipelineError(
            f"invalid target {target!r}: pass '<site>.<endpoint>' or a catalog site id"
        )

    recipe_name = f"{site_id}.{endpoint}"
    recipe_url = url or (entry.url if entry else None)
    if not recipe_url:
        raise PipelineError(f"no URL available for {recipe_name}; pass --url")

    recipe_session = session or (entry.session if entry else "none")
    param_names = sorted(placeholders(recipe_url))
    sample_values: dict[str, str | int | float | bool] = {}
    if entry is not None:
        sample_values.update(entry.sample_params)
    if params:
        sample_values.update(params)

    declared_params: dict[str, dict[str, Any]] = {}
    check_params: dict[str, str | int | float | bool] = {}
    for pname in param_names:
        declared_params[pname] = {
            "type": "string",
            "max_length": 200,
            "description": f"Parameter {pname} for {recipe_name}.",
        }
        check_params[pname] = sample_values.get(pname, "ai")

    path_param_names = placeholders(urlsplit(recipe_url).path)
    path_param_values = [str(check_params[p]) for p in path_param_names if p in check_params]

    chosen_regex = url_regex
    chosen_expect: list[dict[str, Any]] = [{"path": "$", "non_empty": True}]
    if probe_report is not None and probe_report.candidates:
        selected: ProbeHit | None = None
        if url_regex is not None:
            try:
                explicit_pat = re.compile(url_regex)
            except re.error as exc:
                raise PipelineError(f"invalid --matcher regex {url_regex!r}: {exc}") from exc
            for cand in probe_report.candidates:
                if explicit_pat.search(cand.url) is not None:
                    selected = cand
                    break
        else:
            selected = probe_report.candidates[0]
            chosen_regex = suggest_url_regex(
                selected.url, path_param_values=path_param_values
            )
        if selected is not None and selected.suggested_expect:
            chosen_expect = selected.suggested_expect
    if not chosen_regex:
        chosen_regex = suggest_url_regex(recipe_url)

    payload: dict[str, Any] = {
        "schema_version": 1,
        "name": recipe_name,
        "recipe_version": "1",
        "status": "experimental",
        "description": (
            entry.notes
            if entry and entry.notes
            else f"Draft recipe for {recipe_name}; run `api-everything promote {recipe_name}`."
        ),
        "session": recipe_session,
        "url": recipe_url,
        "matcher": {"url_regex": chosen_regex},
        "collect": "first",
        "check": {"expect": chosen_expect},
    }
    if declared_params:
        payload["params"] = declared_params
    if check_params:
        payload["check"]["params"] = check_params

    try:
        recipe = Recipe.model_validate(payload)
    except ValidationError as exc:
        raise PipelineError(f"scaffolded recipe failed validation: {exc}") from exc

    dest = out_dir / site_id / f"{endpoint}.yaml"
    if dest.exists() and not overwrite:
        raise PipelineError(f"recipe already exists at {dest} (pass --overwrite to replace)")
    header = (
        f"# Draft recipe for {recipe_name} (status: experimental until promoted).\n"
        f"# Verify and promote: api-everything promote {recipe_name}\n"
    )
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(header + yaml.safe_dump(payload, sort_keys=False, allow_unicode=True))
    except OSError as exc:
        raise PipelineError(f"cannot write recipe {dest}: {exc}") from exc
    return dest, recipe


def _set_yaml_status_stable(text: str) -> str:
    status_block = re.compile(
        r"^status:[ \t]*(?:[>|][+-]?[ \t]*(?:\n[ \t]+[^\n]*)*|[^\n]*)",
        flags=re.MULTILINE,
    )
    if status_block.search(text):
        updated = status_block.sub("status: stable", text, count=1)
    elif re.search(r"^name:\s*.*$", text, flags=re.MULTILINE):
        updated = re.sub(
            r"^(name:\s*.*)$", r"\1\nstatus: stable", text, count=1, flags=re.MULTILINE
        )
    else:
        data = yaml.safe_load(text)
        data["status"] = "stable"
        updated = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    raw = yaml.safe_load(updated)
    Recipe.model_validate(raw)
    return updated


async def promote_recipe(
    name: str,
    *,
    config: Config,
    recipes_dir: Path | None = None,
    dest_dir: Path | None = None,
    runs: int = 5,
    runner: Callable[[Recipe], Awaitable[RunResult]] | None = None,
    catalog_path: Path | None = None,
) -> tuple[Path, list[CheckResult]]:
    """Run a recipe's live check `runs` consecutive times; if all pass, promote to `stable`."""
    if runs < 1:
        raise PipelineError("--runs must be at least 1")

    catalog: SiteCatalog | None = None
    if catalog_path is not None:
        catalog = load_catalog(catalog_path)

    source_dirs = (bundled_recipes_dir(), recipes_dir or config.recipes_dir)
    try:
        loaded: LoadedRecipes = load_recipes(
            *source_dirs,
            allow_eval=config.allow_eval,
            eval_in_profiles=config.allow_eval_in_profiles,
            hooks_dir=config.hooks_dir,
        )
    except RecipeLoadError as exc:
        raise PipelineError("\n".join(exc.problems)) from exc
    recipe = loaded.recipes.get(name)
    if recipe is None:
        raise PipelineError(f"unknown recipe {name!r}")
    src_path = loaded.sources[name]
    try:
        src_text = src_path.read_text()
    except OSError as exc:
        raise PipelineError(f"cannot read recipe {src_path}: {exc}") from exc

    results: list[CheckResult] = []
    if runner is not None:
        for _ in range(runs):
            (res,) = await check_recipes([recipe], runner)
            results.append(res)
            if not res.ok:
                return src_path, results
    else:
        import httpx

        base_url = daemon_base_url(config)
        use_daemon = False
        can_use_daemon = (
            recipes_dir is None
            and config.recipes_dir is None
            and src_path.is_relative_to(bundled_recipes_dir())
        )
        if can_use_daemon:
            async with httpx.AsyncClient() as client:
                if await daemon_is_running(client, base_url):
                    use_daemon = True
                    token = config.token.get_secret_value() if config.token else None
                    d_runner = make_daemon_runner(client, base_url, token)
                    for _ in range(runs):
                        (res,) = await check_recipes([recipe], d_runner)
                        results.append(res)
                        if not res.ok:
                            return src_path, results
        if not use_daemon:
            pool = Pool(config)
            hooks = load_hooks(config.hooks_dir, loaded.recipes.values())
            await pool.start()
            try:

                async def pool_run(target_recipe: Recipe) -> RunResult:
                    return await pool.run(
                        target_recipe,
                        target_recipe.check.params,
                        hook=hooks.get(target_recipe.name),
                    )

                for _ in range(runs):
                    (res,) = await check_recipes([recipe], pool_run)
                    results.append(res)
                    if not res.ok:
                        return src_path, results
            finally:
                await pool.stop()

    try:
        current_text = src_path.read_text()
    except OSError as exc:
        raise PipelineError(f"cannot read recipe {src_path}: {exc}") from exc
    if current_text != src_text:
        raise PipelineError(
            f"recipe {src_path} changed while checks were running; rerun promote {name}"
        )

    updated_text = _set_yaml_status_stable(src_text)
    site, endpoint = name.split(".", 1)
    if dest_dir is not None:
        target_path = dest_dir / site / f"{endpoint}.yaml"
    else:
        target_path = src_path
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(updated_text)
    except OSError as exc:
        raise PipelineError(f"cannot write promoted recipe {target_path}: {exc}") from exc

    if catalog is not None and catalog_path is not None:
        entry = catalog.by_id(site)
        if entry is not None:
            entry.status = "stable"
            entry.recipe = name
            try:
                save_catalog(catalog, catalog_path)
                doc_path = default_catalog_doc_path(catalog_path)
                if doc_path.parent.is_dir():
                    doc_path.write_text(render_catalog_markdown(catalog))
            except OSError as exc:
                raise PipelineError(f"cannot update catalog {catalog_path}: {exc}") from exc

    return target_path, results


__all__ = [
    "PipelineError",
    "ProbeHit",
    "ProbeReport",
    "RunError",
    "SiteCatalog",
    "SiteEntry",
    "default_catalog_doc_path",
    "default_catalog_path",
    "infer_expectations",
    "load_catalog",
    "parse_kv_params",
    "probe_target",
    "promote_recipe",
    "render_catalog_markdown",
    "resolve_probe_url",
    "save_catalog",
    "scaffold_recipe",
    "suggest_url_regex",
]
