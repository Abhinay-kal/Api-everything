# Api-everything

A daemon that serves a website's own internal JSON as an API by driving a real browser and reading the responses the page already receives.

## Language

**Recipe**:
A declarative YAML description of one site endpoint: where to go, what to do on the page, and which response to capture.
_Avoid_: Script, scraper, config, route

**Capture**:
Reading a response the page itself requested and received, without altering or forging any request.
_Avoid_: Intercept, hijack, scrape, replay

**Action**:
One step a recipe performs on the page before or while capturing (`goto`, `scroll`, `click`, `type`, `wait`, or the opt-in `eval`).
_Avoid_: Step, command, instruction

**Run**:
One execution of a recipe, requested through the daemon's endpoint, ending in a result or an error.
_Avoid_: Job, request, task

**Deadline**:
The single end-to-end time limit on a run, covering waiting and execution.
_Avoid_: Timeout, TTL

**Matcher**:
The rule in a recipe that decides which of the page's responses count as the capture.
_Avoid_: Filter, selector, interceptor

**Driver**:
A pluggable source of browsers: your installed Chrome, Playwright's managed Chromium, or a Chrome the user started with `api-everything chrome` and the daemon attaches to (an *attached profile*). The `browser` setting picks the one for the shared lane.
_Avoid_: Backend, engine, browser type

**MCP bridge**:
The `api-everything mcp` program an AI agent launches over stdio. It offers each exposed recipe as a tool and forwards calls to a running daemon; it owns no browser.
_Avoid_: MCP server (it serves tools, but the daemon is the server that does the work)

**Repair**:
`api-everything repair NAME`: draft a fix for a recipe the site broke, verify it live, and save it as a proposal for you to apply. It never applies anything and never works around a block.
_Avoid_: Auto-fix, self-healing

**Proposal**:
A verified repair waiting in `repairs_dir` for `repair apply` or `repair discard`.

**Source**:
A git repository `recipes pull` fetches shared recipes from (`recipe_sources`). It holds `recipes/<site>/<endpoint>.yaml`.
_Avoid_: Registry, store

**Applied recipe**:
A recipe installed from a source by `recipes apply`, kept in `community_dir`. Your own recipes override it by name.
_Avoid_: Installed recipe, plugin

**Record**:
`api-everything record`: browse a page once and generate a verified recipe for one JSON response. It captures network responses only, never clicks or typing.
_Avoid_: Recorder, scraper builder

**Pool**:
The bounded set of leases the daemon keeps ready, backed by warm browsers, and hands out to runs.
_Avoid_: Cluster, farm

**Lease**:
The unit a run holds from the pool while it executes: an isolated context in `none` mode, or a tab in `profile` mode. Acquired when the run starts and released when it ends.
_Avoid_: Browser session, slot, worker

**Session mode**:
A recipe's declaration of whose identity it runs under: `none` (a fresh isolated context with no saved identity) or `profile:<name>` (a named persistent profile the user logged in to manually).
_Avoid_: Auth mode, login type

**Profile**:
A named, persistent browser user-data directory holding a manual login. It belongs to exactly one Chrome instance at a time.
_Avoid_: Account, user, cookie jar
