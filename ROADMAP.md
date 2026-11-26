# Roadmap

Anything cut from a release lands here so it is not lost. See docs/PRD.md for v0.1.

## v0.1 (3 weeks part-time): thin core
- BrowserDriver interface + real-Chrome driver (persistent profile)
- Context pool with semaphore and bounded queue (429 when full)
- Per-domain rate limiter and politeness delay
- YAML recipe schema + engine, Python hooks
- FastAPI `/v1/run/{recipe}`, `/v1/recipes`, `/v1/stats`, `/healthz`
- Reddit and Quora reference recipes
- Local mock site + benchmark (p50/p99, throughput, success rate)
- Monitoring: `check --all` with a notification hook, a documented launchd/cron example,
  and hosted GitHub Actions running recipe validation and mock-site tests on each PR
- README with disclaimer, Apache-2.0 license

## v0.2: more browser backends
- Managed Chromium driver for the shared lane, chosen with `browser: chromium` (built; see
  docs/adr/0003-browser-setting-and-managed-chromium.md). It is not a "stealth" browser: it does
  not hide that it is automated
- CDP-attach driver (built): attach to a Chrome the user started with
  `api-everything chrome <profile>` (not their everyday Chrome: Chrome 136+ ignores remote
  debugging on the default profile); see docs/adr/0004-attach-to-a-user-started-chrome.md
- Driver selection via config; document trade-offs (built for Chrome and Chromium)

## v0.3: adoption features
- Record mode (built: `api-everything record`, network responses only, verified by replay; see
  docs/adr/0006-record-mode.md). Recording clicks and typing into `actions` is not built
- MCP server so agents (Claude etc.) can call recipes as tools (built: `api-everything mcp`,
  see docs/adr/0005-mcp-bridge-to-the-daemon.md)

## v0.4: recipe delivery
- `api-everything recipes pull | diff | apply | remove` (built; see
  docs/adr/0007-recipe-delivery.md): fetch updates from the community recipe repo (git), show
  what changed, apply only after approval; recipes using `eval` are never applied. Not built:
  automatic or scheduled apply, signature checking, reloading a running daemon without a restart

## v0.5: AI repair
- `api-everything repair NAME` (built; see docs/adr/0008-ai-repair.md): re-record, draft (no AI
  when one response satisfies the old assertions, otherwise one no-tools `claude -p` call), verify
  live, and save a proposal that `repair apply` installs on approval. Not built: a scheduled
  `check --all --repair`, opening a pull request upstream, repairing `actions`

## Autonomous recipes (requirement)
Both delivery and repair, staged (v0.4 and v0.5 above), with a human approving each step:
- Delivery: the daemon pulls recipe updates from a community recipe repo, shows what
  changed, and applies only after approval. Recipes using `eval` are never auto-run.
- Repair: when a live check fails, the daemon re-records the flow and proposes a fixed
  recipe; the user can approve it and send it upstream as a pull request.

### Where the autonomous loop runs (decided; budget about $0, hard cap $5/month)
- GitHub Actions (hosted runners, free on public repos and covered by the Education
  plan): only recipe validation and mock-site tests on every pull request. Never live
  checks (datacenter IPs get blocked and it may breach GitHub's Acceptable Use terms).
- A scheduled job on the author's own Mac (residential IP, real Chrome, logged-in
  profiles): runs live checks on a schedule; on a failure it records the flow, has
  Claude Code headless (`claude -p`, the author's Claude plan, no API billing) draft a
  fix, and opens a pull request for a human to approve.
- Not used: self-hosted GitHub runners on a public repo (a fork's pull request could run
  code on the author's machine), and Antigravity (no verified headless route).
- Facts checked 2026-11-14 from vendor docs: the Claude Code GitHub Action accepts
  `CLAUDE_CODE_OAUTH_TOKEN` so runs use the subscription; GitHub Education gives
  3K Actions minutes per month.

## Later ideas (not committed)
- Things the PRD planned that v0.1 did not build: per-recipe `headed: true` (revisit with the v0.2 drivers), a per-recipe deadline field, matching a response by GraphQL operation name, a `--debug-capture` flag, and a tested higher default concurrency for logged-in profiles
- An open-loop benchmark mode (a fixed arrival rate, such as 5 runs a second) next to the closed-loop 20-caller test, since closed-loop saturation measures capacity, not everyday latency
- A body-size check that does not need the whole body in memory first (a huge chunked response is currently buffered before it is rejected)
- A proactive background Chrome recycle, if a quiet-machine benchmark shows the restart cost matters
- Opt-in lease reuse with a state reset (clear cookies and storage between runs, recycle after N runs): about 10x faster than opening a page per run in a test, at the price of weaker isolation (see ADR 0002)
- Hooks with page access (pre-navigation or mid-run logic); needs a trust and sandboxing model first, since v0.1 hooks are data-in, data-out only
- Daemon-mediated re-login: `login` calls the running daemon (token required), which drains that profile's queue, relaunches its Chrome visibly, then returns it to headless (v0.1 requires stopping `serve` first)
- Docker image with headless real Chrome included (the manual-login profile flow needs care inside a container)
- Prometheus-style metrics endpoint (queue depth, p99, block rate)
- Recipe versioning and health checks that detect a site change and flag the recipe
- Community recipe library and a contribution guide
- Optional hybrid fast path: harvest tokens in the browser, then replay over plain HTTP where it works
- WebSocket and SSE capture
- Response caching with TTL
- OpenAPI spec generated from recipes
- Multi-machine pool / job queue

## Never (by design)
- CAPTCHA solving
- Credential handling or automated login
