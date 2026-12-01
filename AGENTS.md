# AGENTS.md: read this first

For any AI coding agent (Antigravity, Claude Code, others). Humans: this is also the shortest map
of the project. Keep it short and true; update the Handoff section when you change the state.

## What this is

**Api-everything** serves a website's own internal JSON as an API. A Python daemon keeps warm real
browsers; a YAML *recipe* says "open this page, do these actions, capture the response that matches
this pattern"; the daemon returns the JSON the page itself received over HTTP. It only *reads*
responses, never forges or alters a request. Goals: a portfolio piece for a backend role and a real
open-source tool. Python 3.11+, FastAPI, async Playwright, `uv`. v0.1 to v0.5 are built.

Read next, in this order: `ROADMAP.md` (what exists and what does not), `GLOSSARY.md` (the words),
`docs/adr/` (why each decision was made; 0001 to 0008), `docs/PRD.md` (the full spec),
`docs/RECIPES.md` (the recipe format), and the newest entries of `AI-LOG.md` (what changed lately).

## Start

```bash
cd ~/dev/api-everything   # NOT the iCloud Desktop copy: synced folders break the virtualenv
uv sync
scripts/check             # lint + fast tests, about 15 s
scripts/check full        # everything, about 6 min, needs Google Chrome (run before handing back
                          # work that touches the engine, pool, drivers, server, record, repair)
uv run api-everything validate        # load every recipe
```

Commands: `validate`, `serve`, `check`, `login`, `chrome`, `record`, `recipes pull|diff|apply|remove`,
`repair`, `mcp`. Default port 8750. Config: `api-everything.example.yaml` documents every setting
and a test pins it equal to the defaults, so change both together.

## Map of `src/api_everything/`

| Module | Role |
|---|---|
| `recipe/` | the recipe format: `schema.py` (validation), `params.py`, `actions.py`, `loader.py`, `jsonpath.py` |
| `engine.py` | runs one recipe on one browser lease and captures the matching response |
| `pool.py`, `ratelimit.py` | warm browsers, lanes, queue, deadlines, per-site rate limits, recycling |
| `driver/` | browser sources: `chrome.py` (Chrome, managed Chromium), `profile.py`, `attach.py` |
| `server.py`, `config.py`, `runlog.py`, `errors.py` | the HTTP API (`/v1`), settings, metadata-only run log, error codes |
| `cli.py`, `check.py`, `login.py`, `chrome_cmd.py` | the commands, live checks, manual login, the attachable Chrome |
| `record.py`, `record_session.py` | record mode: browse once, get a verified recipe (ADR 0006) |
| `delivery.py`, `delivery_git.py` | `recipes pull/apply`: shared recipes from git (ADR 0007) |
| `repair.py`, `repair_ai.py` | `repair`: verified fix for a recipe the site broke (ADR 0008) |
| `mcp_bridge.py` | `mcp`: recipes as tools for AI agents, over stdio (ADR 0005) |
| `mock_site/` | a local, token-gated demo site used by tests and benchmarks |
| `recipes/` | the bundled reference recipes (`reddit`, `quora` are experimental) |

Other folders: `tests/`, `bench/` (benchmark and soak scripts; results are in `bench/README.md`),
`docs/`, `scripts/`.

## Rules you must not weaken

These are the project's promises. A change that loosens one needs the user's explicit yes first.

- **Read-only.** Never forge, replay or alter a request. Capture what the page itself received.
- **No evasion.** No CAPTCHA solving, no bot-detection bypass, no disguising automation. A site
  that blocks the browser is *reported* (record, repair and checks all stop and say so).
- **Safe by default.** The server binds loopback; a non-loopback bind or a logged-in (`profile:`)
  recipe needs an API token; a Host-header check protects the no-token case; no CORS; no docs
  routes; the run log holds metadata only (parameters appear only as a hash). A URL parameter can
  never fill a recipe's scheme or host. `eval` is off unless the operator opts in.
- **Structure, not values.** Record and repair show, store and send (to Claude) only key names,
  types and list lengths, never response values, headers or cookies. Keep it that way.
- **Hooks are local code.** They are never delivered, never repaired, never shared.
- **Delivery (ADR 0007).** Pulled recipes install only into the managed `community_dir`, below the
  user's own; nothing is applied without approval; risky changes (new recipe, different origin, any
  change to a logged-in recipe, new `actions`, replacing a hand-edited copy) need the recipe's name
  typed; `apply --yes` skips them; `eval` recipes are never applied; URLs must be plain
  `scheme://host[:port]`.
- **Repair (ADR 0008).** The model sees structure only, gets no tools, and never writes the matcher
  or YAML. A deterministic guard limits what a draft may change, a live replay must verify it, and
  nothing is ever applied automatically.
- **Verified or marked.** A recipe written by record or repair has been replayed, or is visibly
  `status: experimental`. Output is deterministic (same input, same bytes).

## Working agreements

The user's global rules (`~/.ai-rules/PROTOCOL.md`, already loaded into your global instructions)
apply here and win over this file: a short plan to approve before non-trivial code, small steps, a
plain-English "What I changed" summary, an `AI-LOG.md` entry at the top for each task (before the
final commit), and git only through `agit` (never raw `git commit`/`push`/PR; commit with
`--trailer "AI-Assisted-By: <your tool>"`). The user merges PRs; merge one only if they tell you to
in that conversation. Never push the default branch, force-push or delete branches.

## Testing habits

- Tests drive a **real headless Chrome** against `mock_site`. Locally they skip if Chrome is missing;
  with `CI` set they fail instead.
- Delivery tests use real local git repos; repair tests use a fake `claude` executable
  (`API_EVERYTHING_CLAUDE`) plus a scripted stand-in, and one live call was made by hand.
- **Mutation habit.** After adding a safety rule, temporarily break it and watch a test fail, then
  restore it. Several real bugs were found this way. Ruff: line length 100.
- `scripts/check` skips 8 browser test files; the list is in the script. A new browser test file is
  not skipped (just slower), so re-check that list when you add one.

## Gotchas

- GitHub Actions cannot start on this account (billing), so **no CI has ever run**. A PR showing
  "UNSTABLE" is not a test failure. Your local runs are the only check; say so in PRs.
- macOS: `sed -i` needs a suffix argument (use Python for multi-line edits); there is no `timeout`
  command; zsh does not word-split unquoted variables.
- A background job (`cmd &`) in a non-interactive shell starts with SIGINT ignored, and children
  inherit that. Tests that send Ctrl-C reset it explicitly.
- `claude -p` uses its own login (`claude /login` in a terminal), separate from a desktop app's.
  Do not use `--bare` (it never reads that login). Repair's child process gets a minimal
  environment on purpose.
- Browsers: `uv run playwright install --only-shell chromium` for the managed Chromium. Old
  Playwright caches linger in `~/Library/Caches/ms-playwright`; the right one is the revision in
  Playwright's `browsers.json`.
- `serve` and the MCP bridge load recipes at startup: restart them after `recipes apply` or
  `repair apply`.
- Stop what you start: mock-site and Chrome processes from experiments, scratch folders.
- Publishing by hand: run `uv publish` with no flags from a fresh clone after `uv build`, then answer
  `__token__` and paste the token (the user does this, never an agent). With `--username` it does not
  ask for a password and PyPI answers 403.
- MCP Registry: publish the version to PyPI first, then run `mcp-publisher validate`, `login github`
  (the user approves the device code), `publish` and `logout`, from a folder outside the repo.

## Handoff (state on 2026-12-01)

**0.8.0 is public:** on GitHub (full history kept), on PyPI and in the official MCP Registry as
`io.github.Abhinay-kal/api-everything`. It was published by hand because Actions is blocked. No `v*`
tag exists; pushing one would start the Docker and PyPI workflows. Not yet announced. The community
recipe repo `Abhinay-kal/api-everything-recipes` is still private. Update this section and its date
when you change the state.

Checked on macOS from an empty folder with an empty uv cache after publishing 0.8.0: `uvx
api-everything serve` and the README's `hackernews.search` request (HTTP 200); `mcp --sites` with the
starter list (22 tools, 9,186 characters, one call) and plain `mcp` (243 tools, 97,318 characters);
the PyPI files match the local build and the page's links load. The first start took about 16 minutes,
mostly downloading on a slow connection. `doctor` was run on 0.7.0. The registry's search shows the
listing as active. Not checked: an install made from the registry listing (so also whether a client
applies the `--sites` default), Linux, the no-Chrome `playwright install` path, Smithery.

**0.8.1 is on PyPI** (published by hand; the MCP Registry listing is still 0.8.0). It fixes Linux without Google Chrome (`doctor` ignored the `browser:` setting; missing
system libraries read as `TargetClosedError; try again`; install commands assumed a clone; the
README omitted `--config` and `install-deps`) and puts `/v1/stream` behind the pool (0.8.0's skips
the rate limit and queue and answers failures with an empty 200; `stream_recipe` was removed).
`api-everything.yaml` is still read only with `--config`, on purpose; `serve` and `doctor` warn.
Linux was tried in Debian 12 arm64 containers only, not Ubuntu or x86.

**After 0.8.1, unreleased:** `meta.matched_url` (API, stream, MCP, error responses) now masks
every query value (`?x-algolia-api-key=*&q=*`) and drops `user:password@`, via `engine.public_url`,
so a site's key never reaches a caller or agent. Tokens in the path are not masked. Matching still
sees the full URL. It needs a version bump and a release by the user.

Live checks on 2026-11-29: 240 of 244 passed. `npmtrends.compare` is fixed (it still only works when
`react` is one of the compared packages); `sequelize_docs.search` and `techempower.results` are now
`experimental`, cause not confirmed; `posthog_docs.search` failed once and passed on retry.

Open items, none started:

1. **Launch, in order (the user does the publishing):** have 3 to 5 developers try the install and say
   where they got stuck (users also need `serve` running); only then announce. The user writes any
   Hacker News text themselves (HN bans generated text). No published Docker image and the recipe repo
   is private, so the README says so.
2. **Fix GitHub Actions billing** (the user's account), then confirm CI is green and restore the CI
   badge; the Linux path is unverified for everything.
3. **PR 14** is still open although PR 17 superseded it.
4. **Measure latency** on a quiet machine: `uv run python bench/benchmark.py --wait-for-quiet`
   (targets are in the PRD; no valid measurement exists yet; do not claim speed without one).
5. **`quora.answers`** is untested (needs the user to sign in by hand and pass Cloudflare).
6. Not built: a scheduled `check --all --repair`, opening a PR from `repair`, recording clicks and
   typing into `actions`, a daemon that reloads recipes without restart.

Ask the user before choosing among these; they like decisions settled one question at a time, each
with a recommended answer.
