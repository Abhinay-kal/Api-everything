"""Tests for the 100-site catalog and probe/scaffold/promote pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from api_everything.check import is_local
from api_everything.cli import main
from api_everything.config import Config
from api_everything.engine import RunResult
from api_everything.errors import RunError
from api_everything.pipeline import (
    PipelineError,
    ProbeHit,
    ProbeReport,
    _hit_sort_key,
    infer_expectations,
    load_catalog,
    parse_kv_params,
    probe_target,
    promote_recipe,
    render_catalog_markdown,
    resolve_probe_url,
    scaffold_recipe,
    suggest_url_regex,
)
from api_everything.recipe.loader import bundled_recipes_dir, load_recipes
from api_everything.recipe.schema import Expectation

REPO = Path(__file__).resolve().parent.parent


# --- 100-site catalog & docs consistency -------------------------------------------------


def test_the_site_catalog_has_100_unique_sites_and_matches_bundled_recipes():
    catalog = load_catalog(REPO / "catalog" / "sites.yaml")
    assert len(catalog.sites) >= 100
    ids = [s.id for s in catalog.sites]
    assert len(set(ids)) == len(catalog.sites)

    bundled = load_recipes(bundled_recipes_dir()).recipes
    stable_in_catalog = [s for s in catalog.sites if s.status == "stable"]
    assert len(stable_in_catalog) >= 5
    for entry in stable_in_catalog:
        assert entry.recipe in bundled
        assert bundled[entry.recipe].status == "stable"
    catalog_stable_recipes = {s.recipe for s in stable_in_catalog}
    bundled_non_local_stable = {
        name for name, r in bundled.items() if r.status == "stable" and not is_local(r)
    }
    assert catalog_stable_recipes <= bundled_non_local_stable
    assert {n.split(".", 1)[0] for n in bundled_non_local_stable} <= {
        s.id for s in stable_in_catalog
    }

    experimental_in_catalog = [s for s in catalog.sites if s.status == "experimental"]
    assert {"reddit.search", "quora.answers"} <= {e.recipe for e in experimental_in_catalog}
    for entry in experimental_in_catalog:
        if entry.recipe is not None:
            assert entry.recipe in bundled
            assert bundled[entry.recipe].status == "experimental"


def test_catalog_markdown_matches_sites_yaml():
    catalog = load_catalog(REPO / "catalog" / "sites.yaml")
    rendered = render_catalog_markdown(catalog)
    doc = (REPO / "docs" / "CATALOG.md").read_text()
    assert doc == rendered


def test_load_catalog_rejects_missing_invalid_and_duplicate_ids(tmp_path):
    with pytest.raises(PipelineError, match="not found"):
        load_catalog(tmp_path / "missing.yaml")

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("- not a mapping\n")
    with pytest.raises(PipelineError, match="mapping"):
        load_catalog(bad_yaml)

    dup_yaml = tmp_path / "dup.yaml"
    dup_yaml.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "sites": [
                    {
                        "id": "pypi",
                        "name": "PyPI",
                        "category": "package-registries",
                        "url": "https://pypi.org/pypi/{{pkg}}/json",
                    },
                    {
                        "id": "pypi",
                        "name": "PyPI 2",
                        "category": "package-registries",
                        "url": "https://pypi.org/pypi/{{pkg}}/json",
                    },
                ],
            }
        )
    )
    with pytest.raises(PipelineError, match="duplicate site id"):
        load_catalog(dup_yaml)


# --- regex suggestion, expectation inference, url resolution -----------------------------


def test_suggest_url_regex_handles_concrete_and_parameterized_paths():
    assert suggest_url_regex("https://hn.algolia.com/api/v1/search?query=ai") == (
        r"hn\.algolia\.com/api/v1/search(\?|$)"
    )
    assert suggest_url_regex("https://pypi.org/pypi/{{pkg}}/json") == (
        r"pypi\.org/pypi/[^/?#]+/json(\?|$)"
    )
    assert (
        suggest_url_regex(
            "https://pypi.org/pypi/fastapi/json",
            path_param_values=["fastapi"],
        )
        == r"pypi\.org/pypi/[^/?#]+/json(\?|$)"
    )
    assert (
        suggest_url_regex(
            "https://formulae.brew.sh/api/formula/ripgrep.json",
            path_param_values=["ripgrep"],
        )
        == r"formulae\.brew\.sh/api/formula/[^/?#]+\.json(\?|$)"
    )


def test_infer_expectations_handles_dicts_lists_and_empty_values():
    assert infer_expectations({"hits": [{"objectID": "1", "title": "x"}]}) == [
        {"path": "$.hits", "non_empty": True, "type": "list"},
        {"path": "$.hits[*].objectID", "non_empty": True, "type": "string"},
    ]
    assert infer_expectations([{"id": "42", "name": "demo"}]) == [
        {"path": "$", "non_empty": True, "type": "list"},
        {"path": "$[*].id", "non_empty": True, "type": "string"},
    ]
    assert infer_expectations({"title": "Amazon"}) == [
        {"path": "$.title", "non_empty": True, "type": "string"}
    ]
    assert infer_expectations({}) == [{"path": "$"}]


def test_resolve_probe_url_uses_catalog_sample_params_and_overrides():
    catalog = load_catalog(REPO / "catalog" / "sites.yaml")
    url, entry = resolve_probe_url("pypi", catalog=catalog)
    assert entry is not None and entry.id == "pypi"
    assert url == "https://pypi.org/pypi/fastapi/json"

    overridden, _ = resolve_probe_url("pypi", catalog=catalog, params={"pkg": "httpx"})
    assert overridden == "https://pypi.org/pypi/httpx/json"

    direct, none_entry = resolve_probe_url("https://example.com/search?q={{q}}")
    assert none_entry is None and direct == "https://example.com/search?q=ai"

    with pytest.raises(PipelineError, match="unknown site id"):
        resolve_probe_url("no-such-site", catalog=catalog)


def test_parse_kv_params_validates_format_and_names():
    assert parse_kv_params(["q=python", "topic=fast=api"]) == {
        "q": "python",
        "topic": "fast=api",
    }
    with pytest.raises(PipelineError, match="KEY=VALUE"):
        parse_kv_params(["nope"])
    with pytest.raises(PipelineError, match="invalid parameter name"):
        parse_kv_params(["BadName=1"])


# --- live probe against local mock site --------------------------------------------------


async def test_probe_target_captures_mock_site_xhr(mock_site, driver):
    report = await probe_target(f"{mock_site}/page#/api/items?q=Item", wait_ms=1000, driver=driver)
    assert report.document_status == 200
    assert report.blocked is False
    assert any("/api/items" in hit.url for hit in report.candidates)
    best = report.candidates[0]
    assert best.status == 200
    assert best.suggested_expect[0]["path"] == "$.items"


# --- scaffold & promote ------------------------------------------------------------------


def test_scaffold_recipe_from_catalog_and_probe_report_validates(tmp_path):
    catalog = load_catalog(REPO / "catalog" / "sites.yaml")
    fake_report = ProbeReport(
        target_url="https://crates.io/search?q=tokio",
        final_url="https://crates.io/search?q=tokio",
        document_status=200,
        blocked=False,
        hits=[
            ProbeHit(
                url="https://www.google-analytics.com/g/collect",
                status=200,
                resource_type="fetch",
                content_type="application/json",
                shape="object(1 keys)",
                is_noise=True,
                suggested_regex=r"google-analytics\.com/g/collect(\?|$)",
            ),
            ProbeHit(
                url="https://crates.io/api/v1/crates?q=tokio",
                status=200,
                resource_type="fetch",
                content_type="application/json",
                shape="object(2 keys)",
                keys=["crates", "meta"],
                is_noise=False,
                suggested_regex=r"crates\.io/api/v1/crates(\?|$)",
                suggested_expect=[{"path": "$.crates", "non_empty": True, "type": "list"}],
            ),
        ],
    )
    path, recipe = scaffold_recipe(
        "crates",
        out_dir=tmp_path,
        catalog=catalog,
        probe_report=fake_report,
    )
    assert path == tmp_path / "crates" / "search.yaml"
    assert recipe.status == "experimental"
    assert recipe.matcher.url_regex == r"crates\.io/api/v1/crates(\?|$)"
    assert recipe.check.params == {"q": "tokio"}
    assert "crates.search" in load_recipes(tmp_path).recipes

    with pytest.raises(PipelineError, match="already exists"):
        scaffold_recipe("crates", out_dir=tmp_path, catalog=catalog)


def test_scaffold_recipe_rejects_bad_targets_and_missing_url(tmp_path):
    with pytest.raises(PipelineError, match="no catalog"):
        scaffold_recipe("crates", out_dir=tmp_path)
    with pytest.raises(PipelineError, match="no URL"):
        scaffold_recipe("custom.feed", out_dir=tmp_path)
    with pytest.raises(PipelineError, match="invalid target"):
        scaffold_recipe("Bad.Name!", out_dir=tmp_path)


async def test_promote_recipe_requires_n_consecutive_passes_and_updates_catalog(tmp_path):
    staging = tmp_path / "staging"
    dest = tmp_path / "bundle"
    catalog_path = tmp_path / "catalog" / "sites.yaml"
    doc_path = tmp_path / "docs" / "CATALOG.md"
    doc_path.parent.mkdir(parents=True)

    catalog = load_catalog(REPO / "catalog" / "sites.yaml")
    catalog_path.parent.mkdir(parents=True)
    catalog_path.write_text(yaml.safe_dump(catalog.model_dump(mode="json"), sort_keys=False))

    scaffold_recipe("pypi", out_dir=staging, catalog=catalog)

    # Fail on run 3 of 5 -> must NOT promote
    calls = 0

    async def flaky_runner(_recipe):
        nonlocal calls
        calls += 1
        if calls == 3:
            raise RunError("upstream_error", "503", http_status=502)
        return RunResult(data={"info": {"name": "fastapi"}}, meta={})

    _, fail_results = await promote_recipe(
        "pypi.package",
        config=Config(),
        recipes_dir=staging,
        dest_dir=dest,
        runs=5,
        runner=flaky_runner,
        catalog_path=catalog_path,
    )
    assert len(fail_results) == 3 and not fail_results[-1].ok
    assert not (dest / "pypi" / "package.yaml").exists()
    assert load_recipes(staging).recipes["pypi.package"].status == "experimental"

    # Pass 5 of 5 -> promotes to stable, writes dest, updates catalog & docs
    async def ok_runner(_recipe):
        return RunResult(data={"info": {"name": "fastapi"}}, meta={})

    promoted_path, pass_results = await promote_recipe(
        "pypi.package",
        config=Config(),
        recipes_dir=staging,
        dest_dir=dest,
        runs=5,
        runner=ok_runner,
        catalog_path=catalog_path,
    )
    assert len(pass_results) == 5 and all(r.ok for r in pass_results)
    assert promoted_path == dest / "pypi" / "package.yaml"
    assert load_recipes(dest).recipes["pypi.package"].status == "stable"
    updated_cat = load_catalog(catalog_path)
    assert updated_cat.by_id("pypi").status == "stable"
    assert updated_cat.by_id("pypi").recipe == "pypi.package"
    assert "`pypi`" in doc_path.read_text() and "`stable`" in doc_path.read_text()


# --- CLI commands ------------------------------------------------------------------------


def test_cli_probe_scaffold_and_promote(monkeypatch, tmp_path, capsys):
    import api_everything.cli as cli

    fake_report = ProbeReport(
        target_url="https://pypi.org/pypi/fastapi/json",
        final_url="https://pypi.org/pypi/fastapi/json",
        document_status=200,
        blocked=False,
        hits=[
            ProbeHit(
                url="https://pypi.org/pypi/fastapi/json",
                status=200,
                resource_type="document",
                content_type="application/json",
                shape="object(4 keys)",
                keys=["info", "releases"],
                suggested_regex=r"pypi\.org/pypi/fastapi/json(\?|$)",
                suggested_expect=[{"path": "$.info", "non_empty": True, "type": "object"}],
            )
        ],
    )

    async def fake_probe(url, *, wait_ms=2500):
        return fake_report

    monkeypatch.setattr(cli, "probe_target", fake_probe)

    out_json = tmp_path / "probe.json"
    assert main(["probe", "pypi", "--json", "--out", str(out_json)]) == 0
    assert json.loads(out_json.read_text())["document_status"] == 200
    assert "pypi.org/pypi/fastapi/json" in capsys.readouterr().out

    staging = tmp_path / "staging"
    assert main(["scaffold", "pypi", "--probe", "--out-dir", str(staging)]) == 0
    scaffolded = staging / "pypi" / "package.yaml"
    assert scaffolded.is_file()
    assert r"pypi\.org/pypi/[^/?#]+/json" in scaffolded.read_text()

    dest = tmp_path / "dest"

    async def fake_promote(
        name, *, config, recipes_dir=None, dest_dir=None, runs=5, catalog_path=None
    ):
        from api_everything.check import CheckResult

        return (dest / "pypi" / "package.yaml"), [
            CheckResult(name, True, "ok", 10) for _ in range(runs)
        ]

    monkeypatch.setattr(cli, "promote_recipe", fake_promote)
    code = main(
        ["promote", "pypi.package", "--recipes-dir", str(staging), "--dest-dir", str(dest)]
    )
    assert code == 0
    assert "Promoted pypi.package -> status: stable" in capsys.readouterr().out


def test_suggest_url_regex_generalizes_encoded_and_multi_segment_path_params():
    assert (
        suggest_url_regex(
            "https://en.wikipedia.org/api/rest_v1/page/summary/Playwright_%28software%29",
            path_param_values=["Playwright_(software)"],
        )
        == r"en\.wikipedia\.org/api/rest_v1/page/summary/[^/?#]+(\?|$)"
    )
    assert (
        suggest_url_regex(
            "https://api.deps.dev/v3/systems/go/packages/github.com%2Fgin-gonic%2Fgin",
            path_param_values=["github.com/gin-gonic/gin"],
        )
        == r"api\.deps\.dev/v3/systems/go/packages/[^/?#]+(\?|$)"
    )
    assert (
        suggest_url_regex(
            "https://proxy.golang.org/github.com/gin-gonic/gin/@v/list",
            path_param_values=["github.com/gin-gonic/gin"],
        )
        == r"proxy\.golang\.org/[^?#]+/@v/list(\?|$)"
    )


def test_infer_expectations_skips_nullable_or_inconsistent_item_fields():
    data = {"items": [{"title": "Alpha", "extra": 1}, {"title": None, "extra": 2}]}
    exps = infer_expectations(data)
    assert exps == [{"path": "$.items", "non_empty": True, "type": "list"}]
    assert [f for e in exps for f in Expectation(**e).failures(data)] == []

    list_data = [{"title": "Alpha"}, {"title": ""}]
    list_exps = infer_expectations(list_data)
    assert list_exps == [{"path": "$", "non_empty": True, "type": "list"}]
    assert [f for e in list_exps for f in Expectation(**e).failures(list_data)] == []


def test_resolve_probe_url_supports_recipe_names_and_url_overrides():
    catalog = load_catalog(REPO / "catalog" / "sites.yaml")
    url, entry = resolve_probe_url("crates.search", catalog=catalog)
    assert entry is not None and entry.id == "crates"
    assert url == "https://crates.io/search?q=tokio"

    override_url, override_entry = resolve_probe_url(
        "hackernews",
        catalog=catalog,
        url_override="https://hn.algolia.com/?q={{q}}",
    )
    assert override_entry is not None and override_entry.id == "hackernews"
    assert override_url == "https://hn.algolia.com/?q=playwright"


def test_hit_sort_key_deprioritizes_app_config_and_health_endpoints():
    config_hit = ProbeHit(
        url="https://public.api.bsky.app/xrpc/app.bsky.ageassurance.getConfig",
        status=200,
        resource_type="fetch",
        content_type="application/json",
        shape="object(2 keys)",
        sample_data={"regions": [{"country": "US"}]},
    )
    trends_hit = ProbeHit(
        url="https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrends?limit=20",
        status=200,
        resource_type="fetch",
        content_type="application/json",
        shape="object(2 keys)",
        sample_data={"trends": [{"topic": "rust"}]},
    )
    hits = [config_hit, trends_hit]
    hits.sort(key=lambda h: _hit_sort_key(h, target_host="bsky.app"))
    assert hits[0] is trends_hit


def test_cli_scaffold_dotted_name_with_probe_and_negative_wait_ms(monkeypatch, tmp_path, capsys):
    import api_everything.cli as cli

    seen_urls: list[str] = []

    async def fake_probe(url, *, wait_ms=2500):
        seen_urls.append(url)
        return ProbeReport(
            target_url=url,
            final_url=url,
            document_status=200,
            blocked=False,
            hits=[
                ProbeHit(
                    url="https://crates.io/api/v1/crates?q=tokio",
                    status=200,
                    resource_type="fetch",
                    content_type="application/json",
                    shape="object(2 keys)",
                    suggested_regex=r"crates\.io/api/v1/crates(\?|$)",
                    suggested_expect=[{"path": "$.crates", "non_empty": True, "type": "list"}],
                )
            ],
        )

    monkeypatch.setattr(cli, "probe_target", fake_probe)
    staging = tmp_path / "staging"
    assert main(["scaffold", "crates.search", "--probe", "--out-dir", str(staging)]) == 0
    assert seen_urls == ["https://crates.io/search?q=tokio"]
    assert (staging / "crates" / "search.yaml").is_file()

    assert main(["probe", "crates", "--wait-ms", "-1"]) == 2
    assert "--wait-ms" in capsys.readouterr().err


async def test_promote_recipe_skips_daemon_when_recipes_dir_is_given(monkeypatch, tmp_path):
    import api_everything.pipeline as pipeline

    staging = tmp_path / "staging"
    catalog = load_catalog(REPO / "catalog" / "sites.yaml")
    scaffold_recipe("pypi", out_dir=staging, catalog=catalog)

    async def boom_daemon(*_args, **_kwargs):
        raise AssertionError("promote with --recipes-dir must not query the running daemon")

    class FakePool:
        def __init__(self, _config):
            pass

        async def start(self):
            pass

        async def stop(self):
            pass

        async def run(self, recipe, _params, hook=None):
            return RunResult(data={"info": {"name": "fastapi"}}, meta={})

    monkeypatch.setattr(pipeline, "daemon_is_running", boom_daemon)
    monkeypatch.setattr(pipeline, "Pool", FakePool)

    promoted_path, results = await promote_recipe(
        "pypi.package",
        config=Config(),
        recipes_dir=staging,
        runs=2,
    )
    assert promoted_path == staging / "pypi" / "package.yaml"
    assert len(results) == 2 and all(r.ok for r in results)
    assert load_recipes(staging).recipes["pypi.package"].status == "stable"


def test_load_catalog_rejects_duplicate_yaml_mapping_keys(tmp_path):
    dup_key = tmp_path / "dup_keys.yaml"
    dup_key.write_text(
        "schema_version: 1\nsites:\n"
        "  - id: demo\n"
        "    name: Demo\n"
        "    category: code-hosting\n"
        "    url: https://example.com/a\n"
        "    url: https://example.com/b\n"
    )
    with pytest.raises(PipelineError, match="duplicate key"):
        load_catalog(dup_key)


def test_infer_expectations_for_empty_list_omits_non_empty():
    assert infer_expectations([]) == [{"path": "$", "type": "list"}]


def test_scaffold_uses_target_recipe_name_explicit_matcher_sample_and_oserror(tmp_path):
    from api_everything.pipeline import SiteCatalog, SiteEntry

    catalog = SiteCatalog(
        sites=[
            SiteEntry(
                id="demo",
                name="Demo",
                category="ai-ml",
                url="https://example.com/search?q={{q}}",
                endpoint="search",
                recipe="demo.models",
            )
        ]
    )
    report = ProbeReport(
        target_url="https://example.com/search?q=ai",
        final_url="https://example.com/search?q=ai",
        document_status=200,
        blocked=False,
        hits=[
            ProbeHit(
                url="https://example.com/api/a",
                status=200,
                resource_type="fetch",
                content_type="application/json",
                shape="object(1 keys)",
                suggested_regex=r"example\.com/api/a(\?|$)",
                suggested_expect=[{"path": "$.items", "non_empty": True, "type": "list"}],
            ),
            ProbeHit(
                url="https://example.com/api/b",
                status=200,
                resource_type="fetch",
                content_type="application/json",
                shape="object(1 keys)",
                suggested_regex=r"example\.com/api/b(\?|$)",
                suggested_expect=[{"path": "$.results", "non_empty": True, "type": "list"}],
            ),
        ],
    )
    path, recipe = scaffold_recipe(
        "demo",
        out_dir=tmp_path / "out",
        catalog=catalog,
        url_regex=r"example\.com/api/b",
        probe_report=report,
    )
    assert path == tmp_path / "out" / "demo" / "models.yaml"
    assert recipe.name == "demo.models"
    assert recipe.check.expect[0].path == "$.results"

    blocker = tmp_path / "not_a_dir"
    blocker.write_text("file")
    with pytest.raises(PipelineError, match="cannot write recipe"):
        scaffold_recipe("demo", out_dir=blocker, catalog=catalog)


async def test_promote_handles_folded_status_bad_catalog_and_midrun_edit(tmp_path):
    staging = tmp_path / "staging"
    dest = tmp_path / "dest"
    recipe_dir = staging / "pypi"
    recipe_dir.mkdir(parents=True)
    recipe_file = recipe_dir / "package.yaml"
    recipe_file.write_text(
        "schema_version: 1\n"
        "name: pypi.package\n"
        "status: >-\n"
        "  experimental\n"
        "url: https://pypi.org/pypi/{{pkg}}/json\n"
        "matcher:\n"
        "  url_regex: pypi\\.org/pypi/[^/?#]+/json\n"
        "params:\n"
        "  pkg:\n"
        "    type: string\n"
        "check:\n"
        "  params:\n"
        "    pkg: fastapi\n"
        "  expect:\n"
        "    - path: $.info.name\n"
        "      type: string\n"
    )

    async def ok_runner(_recipe):
        return RunResult(data={"info": {"name": "fastapi"}}, meta={})

    with pytest.raises(PipelineError, match="not found"):
        await promote_recipe(
            "pypi.package",
            config=Config(),
            recipes_dir=staging,
            dest_dir=dest,
            runs=1,
            runner=ok_runner,
            catalog_path=tmp_path / "missing_catalog.yaml",
        )
    assert not (dest / "pypi" / "package.yaml").exists()

    async def mutating_runner(_recipe):
        recipe_file.write_text(recipe_file.read_text().replace("fastapi", "httpx"))
        return RunResult(data={"info": {"name": "fastapi"}}, meta={})

    with pytest.raises(PipelineError, match="changed while checks were running"):
        await promote_recipe(
            "pypi.package",
            config=Config(),
            recipes_dir=staging,
            dest_dir=dest,
            runs=1,
            runner=mutating_runner,
        )

    # Restore and promote folded status cleanly
    recipe_file.write_text(recipe_file.read_text().replace("httpx", "fastapi"))
    promoted_path, _ = await promote_recipe(
        "pypi.package",
        config=Config(),
        recipes_dir=staging,
        dest_dir=dest,
        runs=1,
        runner=ok_runner,
    )
    assert load_recipes(dest).recipes["pypi.package"].status == "stable"
    assert "experimental" not in promoted_path.read_text()


def test_cli_probe_blocked_json_exits_1_and_out_error_and_quoted_hint(
    monkeypatch, tmp_path, capsys
):
    import api_everything.cli as cli

    async def blocked_probe(url, *, wait_ms=2500):
        return ProbeReport(
            target_url=url,
            final_url=url,
            document_status=403,
            blocked=True,
            hits=[],
        )

    monkeypatch.setattr(cli, "probe_target", blocked_probe)
    assert main(["probe", "https://example.com", "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["blocked"] is True

    out_dir = tmp_path / "already_dir"
    out_dir.mkdir()
    assert main(["probe", "https://example.com", "--out", str(out_dir)]) == 2
    assert "cannot write" in capsys.readouterr().err

    spaced = tmp_path / "my drafts"
    assert (
        main(
            [
                "scaffold",
                "custom.feed",
                "--url",
                "https://example.com/api",
                "--out-dir",
                str(spaced),
            ]
        )
        == 0
    )
    assert f"--recipes-dir '{spaced}'" in capsys.readouterr().out
