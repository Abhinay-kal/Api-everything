# An MCP bridge to the daemon, one tool per recipe, safe by default

Agents such as Claude call tools over the Model Context Protocol (MCP). `api-everything mcp` is an
MCP server on stdio that offers recipes as tools. It is a thin bridge to a running daemon: a tool
call becomes `POST /v1/run/{recipe}`, so the warm Chrome pool, per-domain rate limits, API token
and logged-in profiles are the daemon's and are shared, not duplicated. Each exposed recipe is one
tool (`reddit.search` becomes `reddit_search`) whose parameter schema and description come from
`GET /v1/recipes`, so new recipes appear without code changes or a restart.

Decisions:

- **Bridge, not a second pool.** A profile's Chrome can be opened by one process only, so a
  second pool next to `serve` would clash on logged-in profiles, and two pools mean two rate
  limiters for the same site. The bridge needs the daemon running and says so when it is not.
- **Never starts a daemon.** Spawning Chrome and a server as a side effect of an agent app
  opening would hide a process and its lifecycle. With no daemon the bridge still starts (agent
  apps often show only a generic failure for a server that exits) and offers one tool,
  `api_everything_not_running`, whose description and every call explain how to start it. Every
  tool-list request re-reads the daemon, so tools appear when it does. Many agent apps list
  tools only once per connection, so when a call finds the daemon up after all, the bridge also
  announces a list change (a `subscriptions/listen` event for new-era clients, the older
  list-changed notification for others) and the call tells the agent to refresh. Whether a given
  app acts on that is not verified; refreshing or reconnecting always works.
- **Safe by default.** Only `status: stable` recipes with `session: none` are offered.
  Experimental recipes and logged-in `profile:` recipes (which would act as the user on an
  account) need `--include-experimental` and `--include-profiles`. A call is checked against the
  same filter, so guessing a hidden tool's name does not run it.
- **Narrowing by site (added in 0.8.0).** Offering every stable recipe gave an agent 243 tools
  (about 97,000 characters of tool list, measured on 0.7.0). `--sites` offers only the named
  sites. It is part of the same filter as the safety rules, so it applies to listing and calling
  and can only narrow. A bare `mcp` still offers everything, so a user's own recipes keep
  appearing without a flag; the registry entry, `smithery.yaml` and the examples pass a starter
  list of the five reference sites. A name that matches nothing is reported, not silently empty.
  Rejected: a small default (it would hide the user's own recipes, and the daemon's recipe list
  does not say which recipes are bundled) and picking single recipes (more rules for little gain).
- **The daemon stays the authority.** The bridge builds only a basic JSON Schema (types,
  required, defaults). Patterns, lengths, rate limits and deadlines are enforced by the daemon,
  and its errors (`invalid_params`, `queue_full`, `rate_limited`, `login_required`) reach the agent
  with their code and wait time.
- **Results** are the recipe's JSON as text plus a separate `meta` line, which every client can
  read. Tools are annotated open-world, and read-only only for recipes with no login and no
  `eval`: a logged-in or custom-JavaScript recipe can click and type as the user, and some
  clients relax confirmation for read-only tools.

Considered and rejected: a bridge that owns its own pool (clashes above); auto-starting the
daemon (hidden processes, ports, profile lock); an MCP endpoint inside the daemon (a new network
surface on the daemon, and most agent apps launch stdio servers anyway); two generic tools
`list_recipes` and `run_recipe` (the agent gets no typed schema per recipe, so wrong calls are
likelier); exposing every recipe by default (an agent could run a logged-in recipe as the user
without that being a deliberate choice on the MCP side).

Consequences, stated plainly: the `mcp` SDK is a heavy dependency: it added 18 packages to the
lock (among them `cryptography`, `cffi`, `jsonschema`, `pyjwt`, `sse-starlette` and a second HTTP
client), not the few shared ones first expected, and it adds about 150 ms to importing the CLI,
so the command imports it only when `mcp` runs. Recipe output is third-party site content that
enters an agent's context, and results can be large (the daemon's 5 MB cap, pretty-printed). The
token is sent in cleartext to whatever `--url` names, so keep that on this machine. The bridge forwards whatever values an agent sends, so a hostile or
confused agent can use any exposed recipe up to the daemon's limits; that is why logged-in recipes
are opt-in. A token given to the bridge travels in the agent app's environment, so prefer
`API_EVERYTHING_TOKEN_FILE`. The SDK is the official `mcp` package (version 2.x, a newer major than
much existing documentation); it was used through its public `Server`, `stdio_server` and
`Client` classes and verified against a real stdio subprocess. Linux and CI are not verified.
