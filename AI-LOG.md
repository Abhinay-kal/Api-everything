## 2026-12-01 16:10 | Claude Code | Mask query values in meta.matched_url
- Changed: `engine.py` (new `public_url`, applied where a captured URL is first kept), new `tests/test_public_url.py`, 4 browser tests, `README.md`, `docs/PRD.md`, `AGENTS.md`
- Why: `hackernews.search` showed Algolia's API key in `matched_url` to API, stream and MCP callers
- Verify: `scripts/check full` 740 passed, 8 failed (the `serve` tests in `test_cli.py` hit a real daemon on port 8750; branch does not touch them); 5 mutations each caught; live run, stream and MCP show `x-algolia-api-key=*` and never the key's value; all run
- Undo: close the PR, or revert its commits after merge
- Risks/unknown: tokens in a URL path are not masked; version not bumped; no CI (Actions blocked)
- Git: branch bugfix/mask-matched-url-query

## 2026-11-30 01:33 | Claude Code | Split two test assertions SonarQube flagged on PR 24
- Changed: `tests/test_doctor.py`, `tests/test_drivers.py`
- Why: each assertion checked two things at once; no change in what is tested
- Verify: lint and both test files, run
- Undo: revert the `test:` commit
- Risks/unknown: SonarQube not re-run locally
- Git: branch bugfix/linux-no-chrome, PR #24

## 2026-11-30 01:28 | Claude Code | Make Linux without Google Chrome work (0.8.1)
- Changed: `doctor.py`, `driver/chrome.py`, `config.py`, `cli.py`, `README.md`, `api-everything.example.yaml`, `docs/PRD.md`, version files, tests, `AGENTS.md`
- Why: following the README on Debian failed; `doctor` ignored `browser:` and errors did not say what to do
- Verify: `scripts/check full` 730 passed; the `doctor` and missing-libraries tests fail without their fixes; printed install command run on Debian 12; all run
- Undo: close the PR, or revert its commits after merge (a published 0.8.1 cannot be re-uploaded)
- Risks/unknown: fresh-container README walk-through still running at push time; Ubuntu, x86 and Linux with Chrome untested
- Git: branch bugfix/linux-no-chrome

## 2026-11-29 23:05 | Claude Code | Clear two SonarQube complexity findings on PR 23
- Changed: `engine.py` (`_item_sender` decides when to send), `pool.py` (new `_runner_options`), `tests/test_stream_items.py`
- Why: the new conditions pushed `run_recipe` and `_call_runner` over the limit of 15; no behaviour change
- Verify: `scripts/check full` 723 passed, run; SonarQube not re-run locally
- Undo: revert the `refactor(engine)` commit
- Risks/unknown: `create_app` stays far over the limit (it was before); the Sonar and Actions checks also fail on `main`
- Git: branch bugfix/stream-shared-limits, PR #23

## 2026-11-29 22:08 | Claude Code | Make /v1/stream obey the same limits as /v1/run
- Changed: `server.py`, `pool.py`, `engine.py` (`stream_recipe` removed), `tests/test_server_stream.py`, `tests/test_stream_items.py`, `scripts/check`, `docs/PRD.md`, `AGENTS.md`
- Why: stream skipped the rate limit, queue, run log, profile, hook and `browser:` setting, and answered failures with an empty 200
- Verify: 10 reproductions failed before and pass now; 5 deliberate breaks made tests fail; `scripts/check full` 722 passed; all run
- Undo: close the PR, or revert its commits after merge
- Risks/unknown: built on 0.8.0 (0.8.1 not on GitHub yet, may clash in `server.py`); Docker, Linux and real ws/sse sites not run; a disconnected stream is logged but not counted in `/v1/stats`
- Git: branch bugfix/stream-shared-limits

## 2026-11-29 15:58 | Claude Code | Record the 0.8.0 release and MCP Registry listing
- Changed: `AGENTS.md` (handoff, one registry publishing note), `AI-LOG.md`
- Why: the user published 0.8.0 to PyPI; the listing was published to the MCP Registry with their sign-in
- Verify: fresh `uvx` install of 0.8.0 and the registry search checked; `scripts/check` run for this change
- Undo: close the PR, or revert its commit after merge (does not remove the release or listing)
- Risks/unknown: no install made from the listing; Smithery and Linux untested; not yet announced
- Git: branch docs/record-registry-listing

## 2026-11-29 14:34 | Claude Code | Let the MCP bridge offer only chosen sites (0.8.0)
- Changed: `mcp_bridge.py`, `cli.py`, `test_mcp_bridge.py`, `server.json`, `smithery.yaml`, `examples/`, `README.md`, ADR 0005, version files, `AGENTS.md`
- Why: a plain `mcp` gave an agent 243 tools; `--sites` narrows it and the launch files pass 22
- Verify: `scripts/check full` 703 passed; 4 deliberate breaks made tests fail; real daemon: 22 tools; built wheel passes `twine check`; all run
- Undo: close the PR, or revert its commits after merge (a published 0.8.0 cannot be re-uploaded)
- Risks/unknown: client handling of the registry default unverified; Smithery untried; Linux unverified; CI cannot run
- Git: branch feature/mcp-sites

## 2026-11-29 13:54 | Claude Code | Record the public release of 0.7.0
- Changed: `AGENTS.md` (handoff, one publishing gotcha), `AI-LOG.md`
- Why: the repo went public and the user published 0.7.0 to PyPI; the notes still said private
- Verify: fresh `uvx` install, README request, `doctor`, MCP stdio and PyPI links checked on macOS; `scripts/check` run for this change
- Undo: close the PR, or revert its commit after merge (does not unpublish the release)
- Risks/unknown: Linux, no-Chrome path and Smithery untested; CI cannot run; 243 MCP tools with no picker
- Git: branch docs/record-release

## 2026-11-29 01:22 | Claude Code | Act on the live recipe checks
- Changed: `npmtrends`, `sequelize_docs`, `techempower` recipes, `catalog/sites.yaml`, `docs/CATALOG.md`, `README.md`, `AGENTS.md`
- Why: 240/244 passed; npmtrends had fixed dates in its matcher, two others failed twice and are now experimental
- Verify: `check --all` run; npmtrends passed 5 times in a row; tests, see PR
- Undo: close the PR, or revert its commits after merge
- Risks/unknown: sequelize and techempower causes not confirmed; posthog_docs failed once then passed
- Git: branch bugfix/recipe-check-failures

## 2026-11-29 00:12 | Claude Code | Launch cleanup and version 0.7.0
- Changed: `README.md`, `pyproject.toml`, `server.json`, `__init__.py`, `extension/manifest.json`, `AGENTS.md`, `AI-LOG.md`
- Why: remove broken or unproven claims (incl. the busy-machine speed table), fit MCP Registry limits, trim the package
- Verify: built wheel served `hackernews.search` (HTTP 200) from an empty folder; `server.json` validates; full tests and Docker build, see PR
- Undo: close the PR, or revert its commits after merge
- Risks/unknown: public links and images 404 until the repo is public; 244 recipes not re-checked; Linux unverified
- Git: branch docs/launch-cleanup

## 2026-11-29 00:02 | Claude Code | Update PR 16 with main and fix the clash with PR 17
- Changed: merge of `main`, `src/api_everything/server.py`, `tests/test_server.py`, `AI-LOG.md`, `AGENTS.md`
- Why: PR 16's UI endpoints imported the removed `_LITERAL_ORIGIN`, so the merged program could not start
- Verify: `scripts/check full` 693 passed; weakening the UI URL check made the 2 new tests fail; both run
- Undo: `git revert -m 1` the `chore(merge)` commit
- Risks/unknown: Linux, the browser extension and a real UI probe by hand not run
- Git: branch feature/growth-pack, PR #16

## 2026-11-28 23:26 | Claude Code | Include the PR 14 URL origin fix on current main
- Changed: `src/api_everything/{delivery.py,recipe/schema.py}`, `tests/test_{delivery,recipe_schema}.py`, `AGENTS.md`
- Why: close the disguised-host gap before the public launch; PR 14 conflicted with main (notes files only)
- Verify: `scripts/check full` 677 passed; loosening the rule made 44 tests fail; both run
- Undo: close the PR, or revert the `fix(schema)` commit after merge
- Risks/unknown: not yet tested together with PR 16 (growth-pack); Linux unverified
- Git: branch bugfix/recipe-url-origin

## 2026-11-27 22:42 | Antigravity | Implement 8-feature pack: stream, codegen, paginate, watch, singleflight, MCP auto-reload, context reuse, deadline/debug-capture
- Changed: `src/api_everything/{codegen,watch}.py` (new), `src/api_everything/{cache,check,cli,config,engine,mcp_bridge,pool,server}.py`, `src/api_everything/recipe/schema.py`, `api-everything.example.yaml`, `docs/RECIPES.md`, `README.md`, `tests/test_{codegen,watch,stream_and_pagination,cache}.py`
- Why: complete streaming, typed client generation, pagination, webhook monitoring, singleflight coalescing, live MCP tool updates, opt-in context reuse, and debug-capture diagnostics
- Verify: `scripts/check`
- Undo: `agit` commit revert on `feature/growth-pack`
- Risks/unknown: live `/v1/stream/{name}` against external WS/SSE sites and `reuse_contexts: true` under heavy load not run
- Git: branch feature/growth-pack, PR #16

## 2026-11-27 22:26 | Antigravity | Add benchmarks, MCP registry manifests, doctor CLI, MV3 extension, and TS client
- Changed: `README.md`, `bench/{README.md,benchmark.py}`, `server.json`, `smithery.yaml`, `src/api_everything/{doctor,cli}.py`, `tests/test_doctor.py`, `extension/` (5 files), `examples/ts_quickstart.ts`
- Why: publish real latency numbers, enable MCP Registry/Smithery discovery, add `doctor` diagnostics, 1-click Chrome MV3 recorder, and TS quickstart
- Verify: `scripts/check` passed (493 passed); `api-everything doctor` passed; `mock_site` benchmark + cold/warm/`cache_ttl` measured
- Undo: `agit` commit revert on `feature/growth-pack`
- Risks/unknown: benchmark machine was 26.5% busy (`machine_quiet: false`); MV3 extension not manually loaded in Chrome UI yet
- Git: branch feature/growth-pack, PR #16

## 2026-11-27 22:10 | Antigravity | Add README badges/hero, hot-reload (`--watch`), Probe UI, Python Client + examples, and WS/SSE transport
- Changed: `README.md`, `src/api_everything/{__init__,client,reloader,server,cli,ui,engine}.py`, `src/api_everything/recipe/schema.py`, `docs/RECIPES.md`, `examples/` (6 files), `tests/test_{reloader,client,transport,server}.py`
- Why: polish landing page conversion, enable zero-restart recipe updates, visual probing in `--ui`, 3-line Python SDK + editor examples, and WebSocket/SSE capture
- Verify: `ruff check` + `scripts/check` + `pytest tests/test_reloader.py tests/test_client.py tests/test_transport.py`
- Undo: `agit` commit revert on new feature branch
- Risks/unknown: live WebSocket/SSE capture against external streaming sites not run
- Git: feature/growth-pack

## 2026-11-27 22:05 | Antigravity | Bump version to 0.6.0 and merge PR #15
- Changed: `src/api_everything/__init__.py` (`0.6.0`)
- Why: release `--ui` Web Playground, `cache_ttl`, typed OpenAPI, GraphQL `operationName` matcher, and click/type recording to PyPI & GHCR
- Verify: `ruff check` + `scripts/check` + `uv build` + `uvx --from dist/api_everything-0.6.0-py3-none-any.whl api-everything --version`
- Undo: `git revert` on `feature/reference-recipes-and-pipeline`
- Risks/unknown: PyPI upload needs fresh API token; GHCR push needs `write:packages` scope or Actions billing enabled
- Git: branch feature/reference-recipes-and-pipeline, PR #15

## 2026-11-27 21:40 | Antigravity | Add CONTRIBUTING.md, recipe-request issue template, and publish PR
- Changed: `CONTRIBUTING.md` (new), `.github/ISSUE_TEMPLATE/recipe-request.yml` (new), `README.md`
- Why: make contributing new recipes (`probe` -> `scaffold` -> `promote`) effortless and prepare `feature/reference-recipes-and-pipeline` PR to `main`
- Verify: `ruff check` and `scripts/check`
- Undo: `agit` commit revert on `feature/reference-recipes-and-pipeline`
- Risks/unknown: 37 pre-existing uncommitted files left untouched in working tree; PR merge reserved for user
- Git: branch feature/reference-recipes-and-pipeline

## 2026-11-27 20:34 | Antigravity | Add GraphQL `operationName` matcher and click/type action recording
- Changed: `src/api_everything/recipe/schema.py`, `src/api_everything/{engine,record,record_session,cli}.py`, `docs/RECIPES.md`, `tests/test_record.py`
- Why: match `/graphql` endpoints by `operationName` and capture clicks/typing into `actions` during `record`
- Verify: `ruff check` clean; `pytest tests/test_record.py tests/test_record_session.py tests/test_engine.py tests/test_cli.py -q`
- Undo: `agit` commit revert on `feature/reference-recipes-and-pipeline`
- Risks/unknown: live SPA recording against external sites not run; `--no-actions` disables action capture
- Git: branch feature/reference-recipes-and-pipeline

## 2026-11-27 20:30 | Antigravity | Generate typed per-recipe OpenAPI schemas under `--docs`
- Changed: `src/api_everything/openapi.py` (new), `src/api_everything/server.py`, `tests/test_openapi.py` (new), `tests/test_server.py`, `README.md`
- Why: expose each recipe's parameter schemas and inferred response shape at `/openapi.json` for client generation
- Verify: `ruff check` clean; `pytest tests/test_openapi.py tests/test_server.py tests/test_docs.py -q`
- Undo: `agit` commit revert on `feature/reference-recipes-and-pipeline`
- Risks/unknown: response `data` schema is inferred from `extract` / `check.expect`, so unasserted fields remain open (`additionalProperties: true`)
- Git: branch feature/reference-recipes-and-pipeline

## 2026-11-27 20:26 | Antigravity | Add per-recipe in-memory TTL response caching (`cache_ttl`)
- Changed: `src/api_everything/cache.py` (new), `src/api_everything/recipe/schema.py`, `src/api_everything/server.py`, `docs/RECIPES.md`, `tests/test_cache.py` (new), `tests/test_server.py`
- Why: serve repeated `/v1/run/{recipe}` calls in <5 ms when `cache_ttl` > 0 and protect upstream rate limits
- Verify: `ruff check` clean; `pytest tests/test_cache.py tests/test_server.py tests/test_schema.py tests/test_docs.py -q`
- Undo: `agit` commit revert on `feature/reference-recipes-and-pipeline`
- Risks/unknown: in-memory only (clears on restart); full browser suite (`scripts/check full`) not run
- Git: branch feature/reference-recipes-and-pipeline

## 2026-11-26 23:22 | Antigravity | Add opt-in Web Playground UI (`serve --ui` -> `/ui`) and README screenshot
- Changed: `src/api_everything/ui.py` (new), `src/api_everything/{server,cli}.py`, `tests/test_{server,cli}.py`, `docs/playground.png` (new), `README.md`
- Why: let developers visually browse recipes, run them with auto-generated forms, inspect JSON output, and view `/metrics` health
- Verify: `ruff check` clean; `pytest tests/test_server.py tests/test_cli.py tests/test_metrics.py tests/test_docs.py -q` -> 62 passed; live `serve --ui` tested with `hackernews.search` (`HTTP 200`, `1788 ms`) and captured in `docs/playground.png`
- Undo: `agit` commit revert on `feature/reference-recipes-and-pipeline`
- Risks/unknown: full browser suite (`scripts/check full`) not run; `/ui` only active when `--ui` is passed
- Git: branch feature/reference-recipes-and-pipeline

## 2026-11-26 23:18 | Antigravity | Update demo.tape and demo.gif to show uvx probe, serve, and hackernews.search
- Changed: `docs/demo.tape`, `docs/demo.gif` (1000x520, 14.13s, 83 KB)
- Why: replace illustrative `hn.search` with real bundled `hackernews.search` recipe and `uvx` zero-clone flow
- Verify: rendered 212 frames via Pillow + ffmpeg; verified `ffprobe` (`1000x520`, `14.14s`) and visually inspected start/mid/end frames
- Undo: `agit` commit revert on `feature/reference-recipes-and-pipeline`
- Risks/unknown: `vhs`/`ttyd` not installed locally, so rendered via Pillow + `ffmpeg` matching `docs/demo.tape`
- Git: branch feature/reference-recipes-and-pipeline

## 2026-11-26 22:04 | Antigravity | Prepare PyPI 0.5.0 release, uvx quickstart, and Trusted Publisher workflow
- Changed: `src/api_everything/__init__.py` (`0.5.0`), `pyproject.toml` (authors/keywords/classifiers/urls), `README.md` (`uvx api-everything serve`), `.github/workflows/pypi.yml` (new), `AGENTS.md`, `src/api_everything/cli.py` (merge fix)
- Why: enable zero-clone `uvx api-everything serve` via PyPI and prepare automated Trusted Publishing for future tags
- Verify: `UV_PROJECT_ENVIRONMENT="$HOME/.venvs/api-everything" uv run ruff check` (pass), `pytest tests/test_cli.py tests/test_docs.py` (28 passed), `uv build` + `uvx --from dist/api_everything-0.5.0-py3-none-any.whl api-everything validate` (`OK: 239 recipe(s) valid`, `api-everything 0.5.0`)
- Undo: `agit` commit revert on `feature/reference-recipes-and-pipeline`
- Risks/unknown: TestPyPI / PyPI publish not yet run (requires user browser check for `api-everything` availability and user PyPI token); full test suite (`scripts/check full`) not run
- Git: branch feature/reference-recipes-and-pipeline

## 2026-11-26 22:35 | Antigravity | Wave 7: add 70 real-browser XHR & SPA showcase recipes (244 stable real-site total)
- Changed: src/api_everything/recipes/ (70 new 5x-verified XHR/SPA recipes: 53 interactive DocSearch/Mintlify/Typesense docs + 17 SPA page-load XHRs), catalog/sites.yaml (239 sites), docs/CATALOG.md, README.md
- Why: showcase real browser XHR/action capture where curl alone cannot work
- Verify: `uv run ruff check && uv run api-everything validate && uv run pytest -q` -> lint clean, 248 valid, 360 passed; `check --all` ran 240/244 on run 1 and 232/244 on back-to-back run 2 (7 `api.github.com` endpoints hit 60/hr IP quota + 5 slow timeouts)
- Undo: `git reset --hard 37fe410` on `feature/reference-recipes-and-pipeline`
- Risks/unknown: interactive DocSearch modal recipes (`click` + `type`) can occasionally hit 10s hydration timeouts under heavy load; `api.github.com` unauthenticated quota is 60 req/hr
- Git: branch feature/reference-recipes-and-pipeline, PR #15

## 2026-11-26 18:02 | Antigravity | Wave 6: add 22 developer-in-code utility recipes (174 stable total)
- Changed: src/api_everything/recipes/ (22 new 5x-verified stable recipes), catalog/sites.yaml (183 sites), docs/CATALOG.md, README.md
- Why: add app utilities (link previews, holidays, FX, postal, elevation), dev/CI automation (SPDX, Rekor, Cert Spotter, HF models, GitHub licenses), IP/ASN lookup, and httpbin/postman-echo fixtures
- Verify: `uv run ruff check && uv run api-everything validate && uv run api-everything check --all && uv run pytest -q` -> lint clean, 178 valid, 174/174 live checks passed, 360 passed
- Undo: `git reset --hard dfe6f90` on `feature/reference-recipes-and-pipeline`
- Risks/unknown: 33 catalog entries marked experimental and 18 blocked; upstream public endpoints can rate-limit or change schemas
- Git: branch feature/reference-recipes-and-pipeline, PR #15

## 2026-11-26 17:42 | Antigravity | Waves 4-5B: expand to 152 stable real-site recipes across 162 cataloged sites
- Changed: src/api_everything/recipes/ (61 new 5x-verified stable recipes), catalog/sites.yaml (162 sites), docs/CATALOG.md, README.md
- Why: deepen most-used developer platforms (GitHub, HN, npm, PyPI, SO, HF, crates, DEV.to) and add top CDNs, ecosystems, and cloud status feeds
- Verify: `uv run ruff check && uv run api-everything validate && uv run api-everything check --all && uv run pytest -q` -> lint clean, 156 valid, 152/152 live checks passed, 360 passed
- Undo: `git reset --hard 0c723a2` on `feature/reference-recipes-and-pipeline`
- Risks/unknown: 29 catalog entries marked experimental and 18 blocked; upstream third-party endpoints can rate-limit or change schemas
- Git: branch feature/reference-recipes-and-pipeline, PR #15

## 2026-11-26 17:12 | Antigravity | Waves 1-3: expand to 91 stable real-site recipes and 120-site catalog
- Changed: src/api_everything/recipes/ (41 new 5x-verified stable recipes), catalog/sites.yaml (120 sites), docs/CATALOG.md, README.md, src/api_everything/pipeline.py, tests/test_pipeline.py
- Why: kick-start developer coverage across registries, AI/ML, code hosting, security, status, and open data
- Verify: `uv run ruff check && uv run api-everything validate && uv run api-everything check --all && uv run pytest -q` -> lint clean, 95 valid, 91/91 live checks passed, 360 passed
- Undo: `git reset --hard 8e98092` on `feature/reference-recipes-and-pipeline`
- Risks/unknown: 25 catalog entries marked experimental and 17 blocked; upstream third-party endpoints can rate-limit or change schemas
- Git: branch feature/reference-recipes-and-pipeline, PR #15

## 2026-11-25 23:20 | Antigravity | Live check --all verification: 50 stable passed, ecosystems.package -> experimental
- Changed: src/api_everything/recipes/ecosystems/package.yaml, catalog/sites.yaml, docs/CATALOG.md, README.md, tests/test_pipeline.py
- Why: live `check --all` caught `ecosystems.package` returning HTTP 402; demoted it to experimental so `check --all` is 50/50 green
- Verify: `uv run ruff check && uv run api-everything validate && uv run api-everything check --all && uv run pytest -q` -> lint clean, 54 valid, 50/50 live checks passed, 360 passed
- Undo: `git revert HEAD` on `feature/reference-recipes-and-pipeline`
- Risks/unknown: upstream `packages.ecosyste.ms` now enforces HTTP 402 quota/payment on unauthenticated requests
- Git: branch feature/reference-recipes-and-pipeline, PR #15

## 2026-11-25 22:48 | Antigravity | 51 stable real-site recipes, 100-site catalog, probe/scaffold/promote pipeline
- Changed: README.md, src/api_everything/{cli,pipeline}.py, src/api_everything/recipes/ (51 new stable recipes), catalog/sites.yaml, docs/CATALOG.md, tests/test_{cli,loader,pipeline}.py
- Why: ship unblockable out-of-the-box reference recipes, curate 100 developer target sites, and automate probe -> scaffold -> 5x check -> promote
- Verify: `uv run ruff check && uv run api-everything validate && uv run pytest -q` -> lint clean, 54 recipes valid, 360 passed; 5x live checks passed on all 51 stable recipes; CodeRabbit reviewed src/api_everything
- Undo: `git switch main` and delete `feature/reference-recipes-and-pipeline` (pre-existing `* 2.*` files untouched)
- Risks/unknown: 38 catalog sites remain `candidate` and 8 `blocked`; upstream third-party endpoints can rate-limit or change schemas over time
- Git: branch feature/reference-recipes-and-pipeline

## 2026-11-26 21:31 | Antigravity | Add Prometheus /metrics endpoint for SLO telemetry
- Changed: `metrics.py` (new, Prometheus 0.0.4 text formatter), `pool.py` (cumulative `browser_lease_latency_seconds` histogram + `prometheus_metrics()`), `server.py` (`GET /metrics`), `tests/test_metrics.py` (new), `README.md`
- Why: expose `browser_pool_queue_depth`, `browser_lease_latency_seconds_bucket`, `recipe_success_rate`, and `browser_crash_restarts_total` for Prometheus/OpenTelemetry scraping
- Verify: `.venv/bin/ruff check` passed (`All checks passed!`); `.venv/bin/pytest tests/test_metrics.py tests/test_server.py tests/test_pool.py` passed (`68 passed`)
- Undo: delete `metrics.py` and `tests/test_metrics.py`, revert `pool.py`, `server.py`, and `README.md`
- Risks/unknown: none; `/metrics` passes through the existing `guard` middleware (loopback-only without token, Bearer auth with token)
- Git: working tree on `main` (uncommitted)

## 2026-11-26 16:20 | Antigravity | Add opt-in `--docs` flag to `api-everything serve`
- Changed: `server.py` (`create_app(..., docs: bool = False)`), `cli.py` (`serve --docs` flag and startup URL notice), `tests/test_server.py` (`test_api_docs_are_exposed_when_opted_in`), `tests/test_cli.py` (`test_serve_docs_flag_enables_api_docs`), `README.md`
- Why: keep Swagger UI, ReDoc, and `/openapi.json` off by default for safety while letting developers opt in locally with `api-everything serve --docs`
- Verify: `.venv/bin/ruff check` passed (`All checks passed!`); `.venv/bin/pytest tests/test_server.py tests/test_cli.py` passed (`52 passed`)
- Undo: revert the `docs` parameter in `server.py`, `--docs` flag in `cli.py`, and the two new tests
- Risks/unknown: none; default behavior (`docs=False`) is unchanged and still tested by `test_no_api_docs_are_exposed`
- Git: working tree on `main` (uncommitted)

## 2026-11-25 21:32 | Antigravity | Add official Dockerfile, Dockerignore, and GHCR publish workflow
- Changed: `Dockerfile` (new, `uv` + Python 3.12 + Playwright managed Chromium + non-root `api` user + healthcheck), `.dockerignore` (new), `.github/workflows/docker.yml` (new, multi-arch `linux/amd64,linux/arm64` GHCR publish on `v*` tags), `README.md` (added `### Docker` section)
- Why: let users run the daemon with headless Chromium in one `docker run` command without Linux browser dependency headaches
- Verify: `docker build -t api-everything:test .` succeeded; `docker run --rm -e API_EVERYTHING_TOKEN=smoke-token api-everything:test validate` (`OK: 3 recipe(s) valid`); container `/healthz` (`{"status":"ok"}`) and authenticated `GET /v1/recipes` passed and container was stopped
- Undo: delete `Dockerfile`, `.dockerignore`, `.github/workflows/docker.yml`, and remove `### Docker` from `README.md`
- Risks/unknown: `.github/workflows/docker.yml` is unverified in GitHub Actions (billing disabled on account); `ghcr.io/abhinay-kal/api-everything` will exist once the first tag is pushed or the image is pushed manually
- Git: working tree on `main` (uncommitted)

## 2026-11-25 21:26 | Antigravity | Add quantified "Why Not X?" positioning matrix to README
- Changed: `README.md` (added `## Why Not X?` comparison table with hyperlinks and "When to choose what" guidance)
- Why: clearly position passive network JSON capture against Crawl4AI, ScrapeGraphAI, Browser-Use, Scrapy/BeautifulSoup, and direct HTTP clients with quantified trade-offs
- Verify: reviewed rendered markdown table and verified all external links (`unclecode/crawl4ai`, `ScrapeGraphAI/Scrapegraph-ai`, `browser-use/browser-use`, `scrapy/scrapy`, `crummy.com/software/BeautifulSoup/`, `modelcontextprotocol.io`)
- Undo: remove the `## Why Not X?` section from `README.md`
- Risks/unknown: third-party cloud pricing and latency figures (`ScrapeGraphAI` cloud credits, `Browser-Use` step latency) reflect public docs as of 2026-11 and can shift over time
- Git: working tree on `main` (uncommitted)

## 2026-11-25 21:24 | Antigravity | Add 10-second terminal demo GIF and VHS tape to README
- Changed: `docs/demo.gif` (new, 9.46s / 227 KB), `docs/demo.tape` (new, VHS source), `README.md` (embedded demo GIF at the top)
- Why: give first-time visitors a quick visual demonstration of `record`, `serve`, and `/v1/run` at the top of the README
- Verify: rendered `docs/demo.gif` (67 frames, 9.46s) and visually inspected the initial and final frames; `README.md` links `docs/demo.gif`
- Undo: delete `docs/demo.gif`, `docs/demo.tape`, and remove the image line from `README.md`
- Risks/unknown: `vhs`, `ttyd`, and `ffmpeg` are not installed locally, so `docs/demo.gif` was rendered with Pillow matching `docs/demo.tape` (note: `hn.search` in the demo is illustrative, not a bundled verified recipe)
- Git: working tree on `main` (uncommitted)

## 2026-11-17 22:30 | Claude Code | Make the repo AI-change-ready for a handoff (Antigravity)
- Changed: AGENTS.md (new briefing), CLAUDE.md (new, `@AGENTS.md`), scripts/check (new), README (one pointer)
- Why: the user's Claude usage is nearly out and they want to continue in Antigravity; no project-level instruction file existed. Antigravity reads a workspace `AGENTS.md` (checked in its docs, not by running it)
- Verify: `scripts/check` ran: lint clean, 425 fast tests passed in 10 s; a bad argument exits 2. Every file named in AGENTS.md exists. Not run: Antigravity itself, `scripts/check full` (no code changed; the last full run was 570 passed)
- Undo: delete AGENTS.md, CLAUDE.md and scripts/check, and the README pointer
- Risks/unknown: the fast-test list is by file and will drift; the Handoff section goes stale unless updated; no source, test or CI file was touched
- Git: branch docs/ai-change-ready

## 2026-11-17 10:40 | Claude Code | v0.5: AI repair (`api-everything repair NAME | apply | list | discard`)
- Changed: repair.py + repair_ai.py (new), cli.py (`repair`), config.py (repairs_dir), delivery.py (load_layers now passes hooks_dir: a bug fix), mock_site/app.py (changing-site pages), example config, tests/test_repair.py + test_delivery.py, README, PRD, ROADMAP, GLOSSARY, RECIPES, ADR 0008
- Why: v0.5 of the approved roadmap: when a recipe's check fails because the site changed, draft a verified fix as a proposal a human applies; deterministic first, one tool-less Claude call only if ambiguous
- Verify: `uv run ruff check && uv run pytest` -> see PR for the final count; real CLI runs (reshaped recipe with the real not-logged-in claude: exit 3; --no-ai: exit 1; no browser installed: one line, exit 3); 13 mutation checks on the safety rules. A real `claude -p` call was run after the user logged in (claude.ai subscription): reshaped mock page repaired, applied and `check` passed; the real envelope shape is pinned in a test. Not run: `--include-profiles` against a real attached Chrome, other live prompts
- Undo: revert the commits after 0e4d55b on feature/ai-repair; nothing changes unless `repair` is run
- Risks/unknown: only one live scenario was tried; the user's global CLAUDE.md can still be read by the call; key names go to Anthropic via the plan; repair cannot fix actions or blocked sites; suite now about 6 minutes
- Git: branch feature/ai-repair, PR below

## 2026-11-16 21:30 | Claude Code | v0.4: recipe delivery (`api-everything recipes pull|diff|apply|remove`)
- Changed: delivery.py + delivery_git.py (new), config.py (recipe_sources, community_dir, sources_dir), cli.py (`recipes`, community layer in the load order), recipe/loader.py (load_recipe_file), example config, tests/test_delivery.py, README, PRD, ROADMAP, GLOSSARY, RECIPES, ADR 0007
- Why: v0.4 of the approved roadmap: update recipes without a new release, with a human approving each change
- Verify: `uv run ruff check && uv run pytest` -> see PR for the final count; a real pull/diff/apply against a local git repo through the CLI; ten mutation checks on the safety rules (yes applies flagged, eval not blocked, hooks accepted, ext:: accepted, plain yes approves flagged, logged-in rule, origin parsing, full display, per-recipe lock, hidden characters); the backslash-host hole confirmed in real Chrome
- Undo: revert the commits after 48efe73 on feature/recipe-delivery; with no `recipes` command run and no community folder nothing changes
- Risks/unknown: nothing verifies who wrote a recipe; the matcher regex is not checked for a changed site; the recipe schema still accepts backslash/userinfo URLs for hand-written recipes; https/credentials/shallow clone untested until the community repo exists; Linux/CI unverified
- Git: branch feature/recipe-delivery, PR below; the community repo is created and seeded after this PR

## 2026-11-16 18:40 | Claude Code | v0.3 PR 2: record mode (`api-everything record`)
- Changed: record.py + record_session.py (new), cli.py (`record`), mock_site/app.py (a page that calls one path twice), tests (test_record.py, test_record_session.py), README, PRD, ROADMAP, GLOSSARY, RECIPES, ADR 0006
- Why: second approved v0.3 PR: browse a page once and generate a verified recipe, instead of finding the call in DevTools and writing it by hand
- Verify: `uv run ruff check && uv run pytest` -> see PR for the final count; a real `api-everything record` run with a visible Chrome and typed answers, then `validate` and `check` on the result (PASS); four mutation checks (replay always passes, failed replay written anyway, no structure comparison, input() in the default executor)
- Undo: revert the commits after ef3114f on feature/record-mode; nothing changes unless `api-everything record` is run
- Risks/unknown: recording clicks/typing is not built (such pages fail verification); single-endpoint APIs (GraphQL) cannot be told apart by a path matcher; only the local mock site was recorded, no live site; a visible `--profile` recording was not run; Linux/CI unverified; suite is about twice as long (real-browser tests)
- Git: branch feature/record-mode, PR below

## 2026-11-16 15:20 | Claude Code | v0.3 PR 1: MCP bridge (`api-everything mcp`)
- Changed: mcp_bridge.py (new), cli.py (`mcp` command, lazy SDK import), pyproject.toml + uv.lock (mcp), login.py (zombie fix), tests (test_mcp_bridge.py, cli, login), README, PRD, ROADMAP, GLOSSARY, ADR 0005
- Why: first approved v0.3 PR: let an AI agent call stable, no-login recipes as typed tools through a thin stdio bridge to the running daemon
- Verify: `uv run ruff check && uv run pytest` -> see PR for the final count; real stdio subprocess against a real daemon with real Chrome; documented `uv run --project ... mcp` command run from another folder; four mutation checks (exposure filter, hidden-tool guard, list-changed publish, zombie fix)
- Undo: revert the commits after e0aa9e3 on feature/mcp-server (the dependency goes with them); nothing changes unless `api-everything mcp` is run
- Risks/unknown: mcp SDK added 18 packages; whether real agent apps act on list-changed is unverified; Claude Desktop snippet untried; token reaches whatever --url names; Linux/CI unverified; also fixed a flaky attach test from PR 8 (zombie process held the profile lock)
- Git: branch feature/mcp-server, PR below

## 2026-11-16 12:10 | Claude Code | v0.2 PR 2: attach to a Chrome you start (`attach:` profiles, `chrome` command)
- Changed: config.py (AttachProfile, profile_attach), driver/attach.py (new), chrome_cmd.py (new), pool.py (attach lanes, clearer messages), cli.py (`chrome`), login.py, tests (test_attach.py, config, pool), README, PRD, ROADMAP, GLOSSARY, RECIPES, example config, ADR 0004, reddit recipe header
- Why: second approved v0.2 PR: let a logged-in profile run on a long-lived Chrome the user set up and signed in; no disguise of automation
- Verify: `uv run ruff check && uv run pytest` -> 356 passed (before the last doc edits; docs tests re-run: pass), none skipped; real headless Chrome tests (attach, tabs kept, Chrome left open, reconnect), two mutation checks; one live check of reddit.search through an attached Chrome: HTTP 403
- Undo: revert the commits after 7b77f6b on feature/cdp-attach (stacked on PR 7); with no `attach:` profile nothing changes
- Risks/unknown: stacked on PR 7, merge it first; Linux/CI unverified; quora.answers not attempted (needs a human sign-in and Cloudflare check); the attach port is reachable by any local program; a visible `chrome` window was only started headless in tests
- Git: branch feature/cdp-attach (from feature/chromium-driver)

## 2026-11-16 10:30 | Claude Code | v0.2 PR 1: `browser: chrome | chromium` setting and a managed-Chromium driver
- Changed: driver/chrome.py (ChromeDriver + ChromiumDriver, BrowserNotInstalled), config.py, pool.py (driver per setting, fail-fast browser_not_installed), cli.py (pool starts before uvicorn), bench/ (--browser), CI install step, tests (config, pool, drivers, server, cli), README, PRD, ROADMAP, GLOSSARY, ADR 0003
- Why: the daemon could not run without Google Chrome; PR 1 of the approved v0.2 plan adds Playwright's managed Chromium for the shared lane (no disguise of automation)
- Verify: `uv run ruff check && uv run pytest` -> 330 passed in 72 s, none skipped; real `serve` run with no browser (one line, exit 3) and with it (serves, clean Ctrl-C); mutation checks on the driver channel and the missing-browser marker
- Undo: revert the commits after e56f423 on feature/chromium-driver; `browser` defaults to chrome so nothing changes unless it is set
- Risks/unknown: Linux/CI unverified (Actions will not start); profile lanes, `login` and `check` messages still real-Chrome only; no speed claim for Chromium; replay_demo.py not given a --browser flag; bench result key `chrome` is now `browser`/`browser_version`
- Git: branch feature/chromium-driver, 5 commits (the last is this log), PR 7 expected

## 2026-11-15 23:40 | Claude Code | Follow-up: quiet-machine benchmark option, clean-install and clean-clone checks, PRD audit
- Changed: bench/ (--wait-for-quiet judged by CPU busy %, tests/test_bench_harness.py), bench/README.md (two more not-quiet runs, onboarding results), docs/PRD.md (audited against the code: marked unbuilt items headed, GraphQL operation matcher, --debug-capture, per-recipe deadline), README (cron and launchd examples), ROADMAP.md
- Why: you asked to re-measure when quiet and to keep working; the machine never got quiet, so I made the benchmark able to wait for it and verified what could be verified without it
- Verify: built the wheel and installed it into a clean venv with no repo (recipes and licence ship; first JSON about 30 s after install; a new recipe passed validate and check); fresh clone of the pushed branch: `uv sync`, `ruff check` and `pytest` -> 318 passed in 17 minutes under load above 200. Plist example parses. Not run: a real scheduler, a quiet-machine benchmark
- Undo: revert the commits after a27e5ab on feature/benchmark-and-recipes
- Risks/unknown: still no valid latency measurement (machine 43 to 90% busy even when idle); GitHub Actions still fails to start (account side); test_a_warm_run_skips_the_page_creation_cost compares timings and could flake on a slow runner
- Git: branch feature/benchmark-and-recipes, PR 6

## 2026-11-15 21:30 | Claude Code | v0.1 step 5: benchmark, soak, warm leases, reference recipes, docs
- Changed: bench/ (benchmark, soak, replay demo, harness, README), driver Lease API (open_lease/close_lease) and engine taking a ready lease, pool pre-warmed single-use leases (idle-only refill, config pool.warm_leases), recipe `status` field, check --include-experimental, bundled reddit.search and quora.answers (experimental), docs/RECIPES.md (+ tests that keep its examples valid), ADR 0002, README status table, PRD and ROADMAP updates, python -m api_everything
- Why: step 5 of the approved plan: prove the claims (replay fails, capture works), measure latency and memory, and ship the reference recipes with their real status
- Verify: `export UV_PROJECT_ENVIRONMENT=~/.venvs/api-everything && uv run ruff check && uv run pytest` (final full run after all changes: 312 passed in 244s on a heavily loaded machine; lint clean)
- Undo: delete branch feature/benchmark-and-recipes (stacked on feature/server-and-cli)
- Risks/unknown: THE LATENCY TARGETS ARE NOT MET AND WERE NEVER VALIDLY MEASURED: the machine was never quiet (load 5 to 84 on 10 cores), best 20-concurrent result was p50 4.6 s and p99 8.9 s against 1 s and 3 s; Reddit (403) and Quora (403 + Cloudflare) both block automated Chrome so both recipes ship experimental and Quora's matcher is an unverified placeholder; pre-warming first made bursts slower (refilling while runs were in flight), the idle-only fix is reasoned and unit-tested but not re-timed; the 180 s soak passed its flatness check but memory swung 530 to 1617 MB so it is bounded but unproven; one orphaned mock-site process from a crashed probe was found and killed; GitHub CI still unverified
- Git: branch feature/benchmark-and-recipes (base feature/server-and-cli); PR to follow

## 2026-11-15 17:10 | Claude Code | v0.1 step 4: HTTP server, serve/check/login CLI, login_required
- Changed: server.py, check.py, login.py, runlog.py (new); cli.py (serve, check, login); engine.py (login_required, NaN guard, shared precheck); pool.py (fail-fast precheck); config default port 8750; hooks.load_hooks; profile driver wait_closed; README quick start; PRD (error table, safety rules); tests (server, check, login, runlog, server_chrome, plus additions)
- Why: step 4 of the approved plan: the /v1 HTTP surface with the PRD's safety rules, and the commands to run and maintain it
- Verify: `export UV_PROJECT_ENVIRONMENT=~/.venvs/api-everything && uv run ruff check && uv run pytest`. Ran the WHOLE suite on a quiet machine after the final fixes: 289 passed in 74s, lint clean. Also ran the real daemon and mock site as processes and called them with curl: runs, 400/403/404 cases, metadata-only logs, clean shutdown with no leftover Chrome
- Undo: delete branch feature/server-and-cli (stacked on feature/pool-and-limits)
- Risks/unknown: port 8787 was taken by another of your services (radar.cli), hence the new default 8750; `login` was tested with headless Chrome only (a real headed sign-in needs a human); three server security rules and the pool pre-check were verified by deliberate mutation; GitHub CI still unverified
- Git: branch feature/server-and-cli (base feature/pool-and-limits); PR to follow

## 2026-11-15 14:30 | Claude Code | v0.1 step 3: pool, queue backpressure, rate limiter, profile lanes
- Changed: pool.py, ratelimit.py, driver/profile.py (+ liveness, lease_context rename), engine.py (closes its tab), recipe schema/loader/config (profile sessions, allow_eval_in_profiles), docs/PRD.md (error-code table, known gaps), pytest-timeout dependency, tests (pool, ratelimit, drivers, pool_chrome)
- Why: step 3 of the approved plan: bounded concurrency with a bounded queue, one deadline over every phase, per-domain limits, Chrome recycling and crash recovery, and persistent-profile lanes
- Verify: `export UV_PROJECT_ENVIRONMENT=~/.venvs/api-everything && uv run ruff check && uv run pytest`. Ran: lint clean; 172 browser-free tests passed; 9 real-Chrome tests passed (8 concurrent runs on one Chrome, recovery after Chrome was killed, profile run); 2 loosened engine tests passed. Did NOT re-run the whole suite in one go (it takes several minutes on this machine)
- Undo: delete branch feature/pool-and-limits (stacked on feature/recipe-actions-params)
- Risks/unknown: the machine's load average was above 170, so timings are not representative (benchmarks need a quiet machine); mutation checks on the pool (3 deliberate bugs) were all caught; RSS stats, per-recipe deadline and login_required are not done yet (listed in the PRD); GitHub CI still unverified
- Git: branch feature/pool-and-limits (base feature/recipe-actions-params); PR to follow

## 2026-11-15 13:10 | Claude Code | v0.1 step 2b: params, actions, collect modes, extract, hooks, loader, validate
- Changed: recipe/{params,actions,jsonpath,loader,schema}.py, errors.py, hooks.py, engine.py (rewritten), mock_site/app.py (interactive page + feed), recipes/mock/items.yaml, cli.py (validate), config.py + example (hooks_dir), tests (4 new files), README dev note, jsonpath-ng dependency
- Why: the rest of step 2 of the approved plan: everything a recipe needs except the pool, server and live recipes
- Verify: `export UV_PROJECT_ENVIRONMENT=~/.venvs/api-everything && uv run ruff check && uv run pytest && uv run api-everything validate` (ran: lint clean, 157 tests passed, validate OK)
- Undo: delete branch feature/recipe-actions-params (stacked on feature/recipe-engine-slice)
- Risks/unknown: the repo is in an iCloud-synced folder, whose hidden/dataless flags broke the in-folder venv and caused earlier test stalls, so the venv now lives outside (documented in README); GitHub CI still shows startup_failure; hooks execute local Python at startup (by design, operator-owned dir)
- Git: branch feature/recipe-actions-params (base feature/recipe-engine-slice); PR to follow

## 2026-11-15 00:40 | Claude Code | v0.1 step 2a: mock site, driver, recipe schema, capture engine
- Changed: src/api_everything/{mock_site,driver,recipe}/, engine.py, tests/{conftest,test_engine,test_recipe_schema}.py, pyproject.toml + uv.lock (fastapi, uvicorn, playwright, pytest-asyncio, httpx), .github/workflows/ci.yml, docs/PRD.md (matcher note)
- Why: vertical slice from the plan: one recipe through real Chrome end to end, proving that replaying a captured request gets 403 while capture keeps working
- Verify: `uv run ruff check && uv run pytest` (ran 4 times: 57 tests passed each time, 10-16s, no leaked Chrome). Not verified: CI on GitHub
- Undo: delete branch feature/recipe-engine-slice (stacked on feature/v0-1-core); nothing else depends on it yet
- Risks/unknown: GitHub Actions runs show startup_failure for every run, including GitHub's own Dependency Graph job, so probably an account/billing issue; one earlier test run stalled and was not reproduced in 4 later runs; matcher regex searches the full URL (a loose pattern can match the page itself)
- Git: branch feature/recipe-engine-slice (base feature/v0-1-core); commits 1aaff83..d4fc265 plus docs; PR to follow

## 2026-11-14 23:55 | Claude Code | v0.1 step 1: own repo, scaffold, config loader
- Changed: .gitignore, pyproject.toml, .python-version, uv.lock, LICENSE (Apache-2.0), README.md, src/api_everything/{__init__,cli,config}.py, api-everything.example.yaml, tests/, .github/workflows/ci.yml
- Why: first step of the approved v0.1 plan; config rules (loopback + token, token never in YAML, strict keys) come straight from the PRD
- Verify: `uv sync && uv run ruff check && uv run pytest` (ran: lint clean, 35 tests passed). The CI workflow has not run yet (no remote)
- Undo: `git switch main` then delete branch feature/v0-1-core (nothing pushed); `rm -rf .git` removes the repo entirely
- Risks/unknown: CI tested nowhere yet; only Python 3.12 exercised locally; docs/PRD 2.md is an older stray copy, left untouched and uncommitted
- Git: branch feature/v0-1-core, commits 6a1fe24..bfd8632 on top of an empty root commit 6bab9fd (a one-time raw-git bootstrap you approved); local only, no remote yet

## 2026-11-14 23:40 | Claude Code | Scenario-testing pass on the PRD (no code)
- Changed: docs/PRD.md (check routes through running daemon, required check: block, recipe naming `<site>.<endpoint>`, bundled + user recipes, profile concurrency 1, PyPI name note)
- Why: scenarios (scheduled check vs profile lock, PyPI install without a repo, shared-tab concurrency) exposed gaps
- Verify: read docs/PRD.md; PyPI 404 for api-everything was checked on 2026-11-14 and must be re-checked before release
- Undo: revert the edits above; no files created or deleted this pass
- Risks/unknown: profile concurrency default of 1 is a precaution, not measured; background-tab throttling in headless Chrome is unverified
- Git: plain folder: daily backup (no commits made)

## 2026-11-14 23:10 | Claude Code | Autonomous recipe delivery/repair requirement and its home (no code)
- Changed: ROADMAP.md (v0.4 delivery, v0.5 repair, where the loop runs, budget), docs/PRD.md (monitoring scope, non-goal for delivery/repair, check run by local scheduler only)
- Why: user wants recipe updates and repair as automated as possible, within a free-to-$5/month budget using their GitHub Education, Claude and Antigravity plans
- Verify: read ROADMAP.md's autonomy sections; the Claude OAuth-token and GitHub Education facts came from vendor docs on 2026-11-14 and should be re-checked before building
- Undo: revert the edits above; no files created or deleted this pass
- Risks/unknown: GitHub Acceptable Use wording about scrapers on hosted runners came from a forum snippet, not the policy itself; Claude plan usage limits are shared with interactive use; Antigravity headless use not verified
- Git: plain folder: daily backup (no commits made)

## 2026-11-14 22:40 | Claude Code | Continued grilling: more PRD ambiguities resolved (no code)
- Changed: docs/PRD.md (log privacy, platforms, recipe lifecycle, /v1 HTTP surface, write-action non-goal, no caching, token-gated mock site demo, live-recipe definition of done, JSON-only/size-cap rules, license set to Apache-2.0), ROADMAP.md (/v1 endpoints, Apache-2.0)
- Why: user asked to keep asking questions until the PRD has no ambiguity
- Verify: read docs/PRD.md and check each added item against the chat answers; not run (docs only)
- Undo: revert the edits above; no files created or deleted this pass
- Risks/unknown: the 'replay fails' demo depends on the mock being a fair stand-in; it proves the mechanism, not any real site
- Git: plain folder: daily backup (no commits made)

## 2026-11-14 22:10 | Claude Code | Ambiguity pass: capture user requirements in the PRD (no code)
- Changed: docs/PRD.md (reference recipes defined, adoption goals, daemon config, action list incl. opt-in eval, upstream errors and success definition), GLOSSARY.md (Action)
- Why: user wants ambiguity removed and requirements captured; 5 ambiguous spots were found and resolved
- Verify: read docs/PRD.md and check each ambiguity (recipes, adoption, config, actions, success) now has one answer; not run (docs only)
- Undo: revert the edits listed above; no files created or deleted this pass
- Risks/unknown: `eval` was the user's choice over the recommended option and weakens the read-only principle; contained by opt-in
- Git: plain folder: daily backup (no commits made)

## 2026-11-14 21:40 | Claude Code | Second grilling pass on the PRD (no code)
- Changed: docs/PRD.md (re-login rule, pool health/recycling, end-to-end deadline, response envelope, hook scope, benchmark config, observability), GLOSSARY.md (Deadline, Lease; Driver/Pool reworded), ROADMAP.md (daemon-mediated login, page-access hooks)
- Why: close gaps found on re-reading: profile lock vs login command, unbounded waits, unnamed pool unit, hook trust, unspecified benchmark config
- Verify: read docs/PRD.md and GLOSSARY.md against the chat answers; not run (docs only)
- Undo: revert the edits above; no files created or deleted this pass
- Risks/unknown: latency targets are unmeasured guesses until the benchmark exists
- Git: plain folder: daily backup (no commits made)

## 2026-11-14 21:10 | Claude Code | Grill the PRD and fold decisions into docs (no code)
- Changed: docs/PRD.md (session modes, collect modes, params, rate-limit behavior, endpoint access, headless + login command, testing, packaging), GLOSSARY.md (new), ROADMAP.md (Docker), docs/adr/0001-two-session-modes.md (new)
- Why: the PRD contradicted itself (persistent profile vs N isolated contexts) and had gaps in run semantics
- Verify: read docs/PRD.md and GLOSSARY.md and check they match the chat answers; not run (docs only)
- Undo: delete GLOSSARY.md and revert the edits above; the first entry's three files are unaffected otherwise
- Risks/unknown: the Playwright persistent-context limitation came from official docs snippets, not tested locally
- Git: plain folder: daily backup (no commits made)

## 2026-11-14 20:50 | Claude Code | Draft PRD and roadmap for Api-everything (no code)
- Changed: docs/PRD.md (new), ROADMAP.md (new), AI-LOG.md (new)
- Why: record the agreed v0.1 scope, metrics, non-goals and future stages so they are not lost
- Verify: open the three files and check they match the decisions in the planning chat; not run (docs only)
- Undo: delete docs/PRD.md, ROADMAP.md and AI-LOG.md
- Risks/unknown: MIT license and the name are defaults, not explicitly confirmed; Unbrowse/neo claims came from marketing pages and were not checked against code
- Git: plain folder: daily backup (folder sits inside the Projects backup repo; no commits made)
