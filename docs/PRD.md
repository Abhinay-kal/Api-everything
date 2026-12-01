# PRD: Api-everything (v0.1)

Status: v0.1 is built and tested (see ROADMAP.md for what comes next). Approved in discussion
2026-11-14; this document was brought in line with the code on 2026-11-15. Where something
described here is not implemented, it is marked as such, and the Open items list collects them.

## Problem

Many sites have no public API, and their real data flows through the site's own
internal JSON calls. Tools that replay those calls (HAR replay, cached routes) fail
on sites that mint fresh per-request tokens or sit behind bot detection (for example
Quora's `qu-formkey` and Turnstile). Tools that boot a browser and parse the DOM are
slow, fragile, and costly when an LLM is in the loop. Developers cannot get a
reliable, fast, structured feed from such sites without writing a one-off script per site.

## Solution (bounded)

A Python daemon that keeps a warm pool of real Chrome contexts open. A YAML recipe
says: open this URL, perform these actions, capture the response that matches this
pattern. The daemon returns the site's own JSON over HTTP.

It only reads responses. It never forges or alters requests, so the real browser
produces valid tokens itself.

## Users

1. Backend developers who want a clean JSON feed from a site with no API.
2. Reviewers (hiring) who judge the repo's engineering quality.

## Success metrics (v0.1)

| Metric | Target |
|---|---|
| Latency on mock site, 20 concurrent (pool 10, queue 20, `none` mode) | p50 < 1s, p99 < 3s |
| Success rate on mock site, same run | >= 99% |
| Memory under load | Bounded: fixed pool size, plus recycling keeps RSS flat in a soak run |
| Overload behavior (100 concurrent, same pool and queue) | Excess runs get 429; accepted runs keep bounded latency; nothing hangs |
| Time to first JSON result from a fresh clone | < 5 minutes |
| Time to write a new recipe | < 10 minutes |

**Status of these targets (2026-11-15):** not met and not yet validly measured. The only
runs so far were on a busy machine (load 5 to 255 on 10 cores). Best result: p50 4.6 s and
p99 8.9 s at 20 concurrent callers (target 1 s and 3 s); success rate, backpressure (429),
no hangs and a healthy daemon afterwards all held. Single-use isolated leases cap sustained
throughput near 10 runs per second on this hardware, so the 20-caller closed-loop targets
may need relaxing or redefining (for example as an open-loop arrival rate). See
`bench/README.md` for every run, and `docs/adr/0002-warm-single-use-leases.md`.
The onboarding targets were checked from a built wheel in a clean environment: first JSON
about 30 s after install (target 5 minutes, met); a new recipe was written, validated and
checked successfully by following the guide (target 10 minutes, workflow verified, a
newcomer not yet timed).

These metrics are the filter for later feature requests: if a request does not
move one of them, it goes to ROADMAP.md.

### Adoption goals (after going public)

Leading indicators only; there is deliberately no star or download target, since stars
depend on promotion, not on the code.

- The README demo reproduces a result on a fresh machine (checked by following it).
- At least 3 recipes contributed by someone other than the author within 2 months of
  going public.
- The 5-minute first-run and 10-minute new-recipe targets above hold for a newcomer.

## Scope (v0.1)

- `BrowserDriver` interface plus a real-Chrome driver (`channel="chrome"`), running
  Chrome's new headless mode (no windows, works on a server). A per-recipe `headed: true`
  was planned for sites that detect headless but is **not implemented**: a visible window
  was tested against Reddit on 2026-11-15 and was blocked exactly like headless, so it has
  no demonstrated use yet. It is revisited with the other drivers in v0.2.
- A `browser: chrome | chromium` config setting (added after v0.1; ADR 0003) picks the shared
  `none` lane's browser: installed Chrome (default) or Playwright's managed Chromium headless
  shell, which needs `playwright install --only-shell chromium`. It does not apply to
  `profile:<name>` lanes, which stay on real Chrome.
- Attached profiles (added after v0.1; ADR 0004): `profiles: {name: {attach: "http://127.0.0.1:PORT"}}`
  makes the profile's lane connect over the DevTools protocol to a Chrome the user started with
  `api-everything chrome <name>` (visible, on the profile's own folder, loopback only, never the
  everyday Chrome). The daemon only disconnects when it stops. A Chrome that is not running is
  `503 browser_unavailable` naming the command, retried with the usual capped backoff.
- AI repair (added after v0.1; ADR 0008): `api-everything repair NAME` re-runs the recipe's check
  and repairs only "the site changed" failures; a block, an expired login, a broken action or a
  browser fault is reported, never worked around. It re-records the page headless, drafts a fix
  (deterministically when exactly one response satisfies the old assertions, otherwise one `claude
  -p` call with no tools and structure-only input), guards it (only the matcher and the check's
  assertions may change; the matcher is built from a real response; the origin, session, actions,
  hook and `eval` cannot change), replays it live (it must pass its own check and produce the
  targeted structure) and saves a proposal in `repairs_dir`. `repair apply` shows a diff and installs
  a copy in `recipes_dir` on approval. Logged-in recipes need `--include-profiles` and an attached
  Chrome. Nothing is ever applied automatically.
- Recipe delivery (added after v0.1; ADR 0007): `api-everything recipes pull | diff | apply |
  remove` fetches shared recipes from the git repositories in `recipe_sources` (default
  `https://github.com/Abhinay-kal/api-everything-recipes.git`, a branch or tag as `ref`), shows what
  would change, and applies only what the user approves into `community_dir`, a managed folder
  loaded between the bundled recipes and the user's own (so a user recipe of the same name always
  wins and `recipes_dir` is never edited). `pull` is read-only for everything in use. Every incoming
  file is validated with the real loader. Recipes naming a hook are refused (hooks are local code);
  recipes using `eval` are never applied; a new recipe, a new origin, any change to a logged-in recipe,
  new `actions`, or replacing a hand-edited copy need the recipe's name typed, and `apply --yes`
  skips those. A lock file records each applied recipe's hash and commit. Nothing verifies who
  wrote a recipe: the protection is the chosen source and the approved diff. A running daemon
  needs a restart to see applied recipes.
- Record mode (added after v0.1; ADR 0006): `api-everything record <url>` opens a visible browser
  (or a new tab in an attached profile's Chrome with `--profile`), collects the page's JSON
  responses, lists them with key names and types only, lets the user pick one and the query
  parameters, builds an ordinary recipe, replays it once in a fresh browser (a new tab of the same
  Chrome with `--profile`), and writes it only if the replay produced a response of the same
  structure as the one picked (`--keep-unverified` writes it as experimental). Output is deterministic
  and holds no response values, headers or cookies. It does not record clicks or typing.
- MCP bridge (added after v0.1; ADR 0005): `api-everything mcp` runs an MCP server on stdio that
  calls a running daemon's `/v1` API. One tool per recipe, with a typed parameter schema built
  from `GET /v1/recipes`. By default it offers only `status: stable`, `session: none` recipes;
  `--include-experimental` and `--include-profiles` opt in. It never starts a daemon: with none
  running it still starts and offers one tool, `api_everything_not_running`, whose description
  and every call say how to start it. When a call shows the daemon is up after all, the bridge
  tells clients the tool list changed (clients that listen), and the call says to refresh. Tool results are the recipe's JSON plus a `meta` line;
  failures carry the daemon's error code and any wait time.
- `api-everything login <profile>` command: opens a visible Chrome on that profile so
  the user signs in manually once, then closes it. The daemon never sees credentials.
  A running daemon holds its profile directory (a second Chrome cannot open it), so
  `login` fails fast with a clear message if the daemon holds that profile: stop
  `serve` first. A run that lands on a logged-out page returns a `login_required` error
  that names the exact `login` command to run.
- Pool of leases (see GLOSSARY.md) with two session modes, declared per recipe (`session: none` or
  `session: profile:<name>`):
  - `none`: one non-persistent Chrome, N isolated contexts, semaphore, bounded queue
    (backpressure). This is what the mock-site benchmark measures.
  - `profile:<name>`: one persistent-profile Chrome per profile, N tabs in its single
    context, with its own queue. Concurrency defaults to 1 per profile (configurable):
    runs on one profile go one at a time, avoiding shared-state interference and
    possible background-tab throttling. Whether a higher default (such as 3) is safe has
    **not been tested**; it stays at 1. The session is shared across tabs (acceptable for
    the user's own account).
  - Health (both modes): each Chrome is recycled after a configurable number of runs or
    minutes, drained first so no run is cut off (a profile's login survives because it
    lives on disk). If Chrome dies, its in-flight runs return 502 and the pool relaunches
    it, with a restart backoff cap.
  - Pre-warmed leases (`none` mode, `pool.warm_leases`, default 2): a few isolated contexts,
    each with a blank page already open, are kept ready; each run takes one and it is
    discarded afterwards, so isolation is unchanged. This hides the 200 to 700 ms cost of
    opening a page (see ADR 0002). They are opened only while a Chrome is idle, never while
    its runs are in flight (doing so slowed bursts down). Each ready lease costs memory;
    0 turns it off.
- Per-domain rate limiter (token bucket) on by default. A run waits for its slot up to a
  configurable max wait; past that it is rejected with 429 and `Retry-After`. Limits are
  configurable per domain and set high for the mock site, so benchmarks measure the
  pool, not the politeness delay. A full pool queue also returns 429.
- Pydantic-validated YAML recipes: a fixed list of actions (`goto`, `scroll` with a count
  or until-end and a cap, `click` by selector, `type` selector plus text from a param,
  `wait` with a capped fixed time, and `eval` for custom page JavaScript), a response
  matcher (a URL regex; **matching on a GraphQL operation name is not implemented**, the
  regex searches the URL only), JSON-path extraction; optional Python hooks. The URL regex
  is searched against the full response URL, query string included, so a loose pattern can
  match the page's own document before the API call; recipe authors should anchor it to
  the API path (found while building the engine).
  `eval` is off by default: config has `allow_eval: false`, the daemon refuses to load a
  recipe that uses `eval` unless it is set, and recipes using it are flagged in listings
  and logs. In `profile:<name>` mode a recipe using `eval` also needs a per-recipe allow.
  A hook is a pure post-processing function: it receives the captured JSON and the run's
  params and returns reshaped data, with no page, browser or network access, so
  read-only capture holds by construction. Hooks live in a local directory the user
  controls, never inside shared YAML recipes; recipes stay declarative.
  Recipes declare typed params (name, type, required, default), used as `{{name}}` in
  the URL path, query or fragment and in actions; callers pass them as query string or
  JSON body, validated with pydantic. A param may never fill the scheme or host.
  Each recipe declares `collect: first | all` (default `first`: return the first match
  and stop early; `all`: return every match as an ordered list, capped at a max count).
  If nothing matches before the run deadline, return 504 with a summary of what was
  seen, never an empty 200.
  Every run has one end-to-end deadline, starting when the request arrives and covering
  queue wait, rate-limit wait and page execution. The default is configurable (about
  30s); a recipe or caller may lower it but never exceed the server max. What the run
  was doing when the deadline expired decides the error: 429 if still queued or
  rate-limited, 504 if executing. (Implemented: the caller can lower the deadline; a
  per-recipe deadline field is not implemented yet.)
- Error codes (implemented in the engine and pool; every error carries `meta`, and
  429/503 errors carry `meta.retry_after` in seconds):

  | Code | HTTP | Meaning |
  |---|---|---|
  | `invalid_params` | 400 | Unknown, missing or badly typed parameter (`meta.param` names it) |
  | `eval_not_allowed` | 403 | The recipe uses `eval` and the operator has not allowed it |
  | `not_streamable` | 400 | `/v1/stream` of a `collect: all` recipe with a hook, which needs the whole list (server) |
  | `queue_full` | 429 | The lane's running slots and waiting line are both full: backpressure |
  | `queue_timeout` | 429 | The deadline ran out while waiting in line |
  | `rate_limited` | 429 | The per-domain limiter would make the run wait too long |
  | `internal_error` | 500 | Unexpected failure with a healthy Chrome (type only, no details) |
  | `hook_failed` | 500 | The recipe's hook raised (type only, no details) |
  | `upstream_error` | 502 | Only non-accepted statuses matched; `meta.status` is the site's |
  | `not_json` | 502 | The matched body is not valid JSON |
  | `response_too_large` | 502 | The matched body (or total, for `all`) exceeds the cap |
  | `action_failed` | 502 | The page or an action failed; `meta.step` names it |
  | `browser_crashed` | 502 | Chrome died mid-run; it is restarted automatically |
  | `browser_unavailable` | 503 | The browser will not start; retried with a capped backoff |
  | `browser_not_installed` | 503 | The configured browser is not installed, or lacks system libraries; the message names the install command; not retried with a backoff |
  | `deadline_exceeded` | 504 | The deadline ran out while executing; `meta.seen` lists response paths |
  | `login_required` | 401 | The run landed on a logged-out page (the recipe sets `logged_out_url_regex`); the message names the exact `login` command |
  | `unauthorized` | 401 | Missing or wrong API token (server) |
  | `token_required` | 403 | A logged-in profile recipe or `/v1/stats` was requested but no token is set (server) |
  | `bad_host` | 403 | No token set and the request was addressed to a non-loopback host name (server) |
  | `recipe_not_found` | 404 | No recipe with that name (server) |
  | `body_too_large` | 413 | The JSON request body exceeds 64 KB (server) |
  | `unsupported_media_type` | 415 | A POST that is not `application/json` (server) |
- Streaming: `GET /v1/stream/{recipe}` is the same run delivered item by item, as SSE
  (default) or NDJSON (`?format=ndjson`, unless the recipe has its own `format` parameter).
  It goes through the same queue, rate limit, warm browser or profile, deadline, token
  rules and run log as `/v1/run`, and does not use the response cache. With `collect: all`
  each line is one item, sent as it is captured; with `collect: first` there is one line.
  A failure before the first item is the same HTTP status and error envelope as `/v1/run`;
  a failure after it ends the stream with a line holding that envelope. A client that
  disconnects once items are flowing cancels its run; one that leaves before the first item
  does not (the run ends by itself, as with `/v1/run`).
- Recipe sources: the package bundles the reference recipes (`reddit.search`,
  `quora.answers`) plus a demo recipe for the mock site, so first run works with zero
  setup. Users add their own in a configured `recipes_dir`; a user recipe with the same
  name overrides the bundled one. Shared recipes come through `api-everything recipes`
  (below).
- Recipe naming and layout: recipes are named `<site>.<endpoint>`, stored one folder per
  site (`recipes/reddit/search.yaml` is `reddit.search`, called as
  `/v1/run/reddit.search`). Validation enforces that the name matches the path. Revisions
  go in `recipe_version`, never in the filename.
- Live check definition: every recipe has a required `check:` block with sample param
  values and `expect:` JSON-path assertions (a path exists, a list is non-empty, a field
  has a given type). A check passes only if the run succeeds and every assertion holds,
  so a 200 with the wrong shape fails. A recipe without a `check:` block is rejected at
  validation, so nothing ships unmonitorable.
- Recipe lifecycle: each recipe has a `schema_version` (the recipe format) and a
  free-form `recipe_version` (the author's own revision). The daemon validates every
  recipe at startup and refuses to start on a bad one, naming the file and field.
  `api-everything validate` runs the same check without starting. A recipe with an
  unknown future `schema_version` is rejected with a clear message.
- Response shape: `{"data": <captured JSON or extracted fields>, "meta": {"recipe",
  "matched_url", "status", "duration_ms", "count"}}`. `matched_url` keeps only scheme, host,
  port, path and query parameter names: each query value is shown as `*`, a query piece with
  no `=` becomes `*`, and any `user:password@` part and fragment are dropped, because a site
  can carry a key in its URLs (Algolia's search key, for one). The same form is used in
  stream items and in error responses; a token in the path is not hidden. The site's JSON
  stays untouched inside `data` (an ordered list with `collect: all`). Errors use the same envelope
  with a stable `error` code (the full list is the error-code table above). A matcher
  requires a 2xx response by default (a recipe may set `accept_status` to allow others). If the only matches are
  non-2xx, the run returns HTTP 502 with `error: upstream_error` and `meta.status` set to
  what the site sent (plus `Retry-After` when the site gave one for a 429).
  v0.1 captures JSON only: a matched response that is not valid JSON returns
  `error: not_json`. Captured bodies are capped (default 5 MB, configurable); a larger one
  returns `error: response_too_large` rather than being truncated, so callers never get
  silently partial data. With `collect: all`, the total is also capped.
  A run counts as successful only if it returns HTTP 200 with at least one matched
  response; this is what the success-rate metric measures.
- FastAPI HTTP surface, versioned under `/v1`: `POST|GET /v1/run/{recipe}` (params as
  query string or JSON body), `GET /v1/recipes` (names, params, session mode, status and
  eval flags), `GET /v1/recipes/{name}` (one recipe's definition, no secrets), and
  `GET /v1/stats`; plus an unversioned `GET /healthz`. A future breaking change ships
  as `/v2`. The server binds to 127.0.0.1 by default and refuses any
  other bind address unless an API token is configured (then every request needs it).
  `profile:<name>` recipes require the token even on loopback, because any web page
  or local process could otherwise trigger runs as the logged-in user.
  Implemented extras: without a token, only requests addressed to `localhost`,
  `127.0.0.1` or `::1` are served (a DNS-rebinding defence); a POST must be
  `application/json` (so cross-origin callers need a CORS preflight, which is never
  approved; no CORS headers are ever sent); the request body is capped at 64 KB; a caller
  may lower the deadline with an `X-Deadline-Seconds` header; and no auto-generated API
  docs are exposed. The default port is 8750 (8787 collided with another local service on
  the author's machine), and `serve` checks the port is free before it claims to listen.
- Logged-out detection: a recipe may set `logged_out_url_regex`. If the page navigates to a
  matching URL and nothing matched, the run fails with `login_required` (401) naming the
  exact `api-everything login <profile>` command, instead of a vague timeout. For an attached
  profile it names `api-everything chrome <profile>` instead.
- Parameters are checked before a run waits for anything: bad or unknown parameters and a
  forbidden `eval` return 400 or 403 at once, using no queue place, rate-limit token or
  Chrome lease.
- Configuration: one `api-everything.yaml` with documented defaults (pool size, queue
  depth, per-domain rate limits, deadline default and max, recycle limits, profile
  locations), so first run works with zero config. Environment variables override single
  values. The API token is read only from an environment variable or secret file, never
  from the YAML. User recipes live in a separate configured `recipes_dir`.
- Observability: `GET /healthz`; a token-protected `GET /v1/stats` (queue depth, leases in
  use, run counts by outcome, p50/p99 over a rolling window, Chrome restarts, memory of the
  daemon and its child processes); and one structured JSON log line per run with its
  outcome and timings. Logs and `/stats` contain metadata only: recipe name, session mode,
  outcome and error code, HTTP and site status, duration, matched count and a hash of the
  params. Never response bodies, cookies, tokens or raw param values. (A `--debug-capture`
  flag to write bodies to a local file for troubleshooting was planned and is **not
  implemented**.) The benchmark and soak run read `/stats`. Prometheus format is on the
  roadmap.
- Two reference recipes, one read endpoint per site (public pages, or a profile the
  user signed in to manually once):
  - `reddit.search`: search a subreddit for a query (params: `subreddit`, `q`).
  - `quora.answers`: get the answers on one question page (param: the question slug or
    URL path).
  More endpoints are added later as recipes, not code.
  **Result (2026-11-15): neither passed; both ship `experimental`.** Reddit answered HTTP 403
  to automated Chrome (headless and headed); Quora answered 403 with a Cloudflare
  verification page, so its matcher is an unverified placeholder. The recipes carry a
  `status: experimental` field, and `check --all` skips them unless asked.
  Definition of done: at release time each recipe passes `api-everything check` 5 times
  in a row on the author's machine. A recipe that cannot is shipped labeled
  `experimental`, with a README status table (date last verified, result), and v0.1
  still ships, so the benchmarked core is not held hostage to third-party bot defenses.
- Local mock site and benchmark harness (p50/p99 latency, throughput, success rate).
  The mock page's JavaScript mints a fresh single-use token on each page load, and its
  JSON endpoint rejects requests without a valid one. The repo includes a demo and a
  test showing that replaying the captured request returns 403 while an Api-everything
  run succeeds, so the core claim is proven locally without any third-party site. The
  same mock endpoints feed the benchmark. No fake bot challenge is simulated, since that
  would prove nothing about real ones.
- Testing: all recipe features (matchers, params, collect modes, 504s, rate limits)
  are tested against the mock site in CI, which is deterministic. An opt-in
  `api-everything check <recipe>` live smoke command is run manually or by a local
  scheduler, never in hosted CI.
- `check` and the running daemon: `check` first looks for a running daemon on the
  configured address. If one is up, it calls `/v1/run` with the API token, reusing the
  daemon's warm Chrome and profile (no profile-lock clash) and going through the same
  queue and rate limiter. If none is running, `check` launches its own Chrome.
- Monitoring: `api-everything check --all` runs every recipe's live check and exits
  non-zero on any failure, with an optional notification command in the config. The
  README includes a cron and a launchd example. Hosted GitHub Actions runs only lint and
  the tests on each pull request. Recipes are shared by pull requests that add a file
  under `src/api_everything/recipes/<site>/`. `check --all` skips experimental recipes and
  ones that point at this machine unless asked (`--include-experimental`,
  `--include-local`).
- Platforms: macOS and Linux are supported and tested (CI on Linux, the author's own
  runs on macOS). Windows is best-effort: not tested or promised, and the README says so.
- Packaging: Python 3.11+, managed with `uv` (`uv sync`, then `api-everything serve`; it
  drives your installed Google Chrome, so no browser download is needed); published as a PyPI package for `uvx api-everything` once
  public. Docker is deferred (see ROADMAP.md).
- README with disclaimer, ROADMAP.md, Apache-2.0 license

## Non-goals (v0.1)

- A browser that hides automation (never planned: the managed Chromium and attached Chrome are
  plain automated browsers)
- Recording clicks, typing and scrolls into `actions` (record mode captures network responses
  only)
- Scheduled or automatic apply of pulled recipes or of repairs. Both are required eventually
  (human-approved at each step); see ROADMAP.md for where the loop runs and the budget.
- CAPTCHA solving of any kind
- Automated login or any credential handling
- Recipes that change state on a site (posting, deleting, submitting forms). This is
  stated in the README and recipe guide but not technically enforced, because blocking
  non-GET requests would break sites that read through POST GraphQL calls (such as
  Quora). Users should review a recipe before using it in a `profile:` session.
- Response caching
- Hosted service, dashboard, multi-machine scaling

## Key decisions

| Decision | Choice | Why |
|---|---|---|
| Core design | Browser-in-the-loop daemon | Works where replay gets 403s; pooling and backpressure are the backend showcase |
| Stack | Python, FastAPI, async Playwright | Strongest backend stack for the author; clean asyncio concurrency |
| Pool unit | Two session modes per recipe: `none` = one browser with N isolated contexts; `profile:<name>` = one persistent Chrome with N tabs | A persistent profile gives exactly one context and a profile dir cannot be shared by two Chrome instances, so logged-in recipes cannot also get isolated contexts |
| Capture method | Read-only `page.on("response")` / `expect_response` | Never alters traffic, so no new fingerprints |
| Benchmark target | Local mock site | Reproducible by anyone; live sites are ToS-sensitive and vary |
| Browser source | Pluggable driver interface; real Chrome first, managed Chromium as an operator choice | Real Chrome is blocked least; Chromium works where Chrome is not installed. Neither hides automation |
| Recipes | YAML + Python hooks; record mode as fallback (v0.3) | Shareable and reviewable; recording emits the same YAML, so it stays deterministic |
| Login | Manual one-time login in persistent profile | Daemon never sees credentials, so it is safe to publish |
| Legal posture | Conservative defaults and disclaimer | Rate limits on, no CAPTCHA solving, own account and public data only |
| Visibility | Private repo until v0.1 is benchmarked | Avoids a half-built public first impression |

## Principles

- Read-only capture: the daemon itself never forges or alters requests. `eval` is an
  explicit opt-in that the user owns, since page JavaScript could change what the page
  sends.
- Conservative defaults. Users are responsible for each site's terms of service.
- Benchmarks run on the mock site; live sites are demos only.

## Risks

- Bot detection may still block real Chrome on some sites.
- `eval` weakens the read-only and share-safely guarantees; it is opt-in, flagged, and
  needs a per-recipe allow in `profile:` mode.
- Site changes break recipes, so recipes need versioning and tests.
- A site's ToS may forbid use; the disclaimer and default rate limits address this.
- Existing tools (Unbrowse, network-to-openapi) overlap; our difference is
  browser-in-the-loop reliability plus engineering quality (pool, backpressure, benchmarks).

## Timebox

About 3 weeks part-time. Anything unfinished moves to ROADMAP.md.

## Open items

- Done: Api-everything is its own private git repo (Abhinay-kal/Api-everything), outside
  the backup repo's allowlist.
- License: Apache-2.0 (confirmed).
- PyPI name: `api-everything` returned a 404 on PyPI on 2026-11-14 (looks unclaimed), and
  GitHub search showed no project with that exact name. It is claimed at the first public
  release, after re-checking availability; if it is taken, the fallback is a different
  distribution name (for example `api-everything-cli`).
- Known gaps (things this document or the roadmap promised that v0.1 does not do):
  - The latency targets are unmet and were never validly measured (see Status of these
    targets). A valid run needs a quiet machine: `bench/benchmark.py --wait-for-quiet`.
  - The soak test passed its flatness check over 3 minutes, but memory swung widely, so
    "bounded" is shown and "flat over hours" is not; run `bench/soak.py --seconds 3600`.
  - Not implemented: per-recipe `headed: true`, a per-recipe deadline field, matching on a
    GraphQL operation name, the `--debug-capture` flag, and a safe default above 1 for a
    profile's concurrency.
  - Recycling is lazy: a due Chrome is replaced when the next run asks for one, so that
    run pays for the start. A proactive background recycle is possible if a quiet-machine
    benchmark shows the cost.
  - A response body is read fully into memory before its size is checked unless the site
    declares a `Content-Length`; a huge chunked response could use a lot of memory before
    being rejected as `response_too_large`. Playwright cannot stream a body, so a real fix
    needs another approach.
  - `login` was tested with a headless Chrome only; a real headed sign-in needs a person.
  - Both reference recipes are blocked by their sites (see their status above).
- GitHub Actions shows `startup_failure` on every run (including GitHub's own job), likely
  an account or billing setting; CI is unverified until that is fixed.
