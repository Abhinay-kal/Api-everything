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
