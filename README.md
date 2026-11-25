# Api-everything

Serve a website's own internal JSON as an API. A warm pool of real Chrome browsers runs a
small YAML recipe (open this page, do these steps, capture the response that matches), and
the daemon returns the JSON the site's own page already received. It only reads
responses; it never forges or alters requests, so the browser itself produces any
tokens the site needs.

**Status: alpha.** The core works end to end (the daemon, warm browser pool with backpressure,
recipes, checks, logins, and the recipe-scaffolding pipeline), and **50 real-site recipes ship
`stable` out of the box** (starting with the 5 flagship reference recipes below, plus 45 more from
the [100-site developer catalog](docs/CATALOG.md)), each verified with 5 consecutive passing live
checks. `reddit.search` and `quora.answers` remain `experimental` at the bottom of the recipe table
because those sites return HTTP 403 to automated Chrome. The mock-site latency targets have not
been validly measured on a quiet machine yet; see [bench/README.md](bench/README.md) for every
run, honestly reported.

- Design: [docs/PRD.md](docs/PRD.md)
- Writing recipes: [docs/RECIPES.md](docs/RECIPES.md)
- 100-site developer catalog: [docs/CATALOG.md](docs/CATALOG.md) ([catalog/sites.yaml](catalog/sites.yaml))
- Vocabulary: [GLOSSARY.md](GLOSSARY.md)
- What is planned and when: [ROADMAP.md](ROADMAP.md)

## Try it

Needs Python 3.11+, [uv](https://docs.astral.sh/uv/) and Google Chrome.

```bash
uv sync
uv run api-everything serve                   # the daemon on 127.0.0.1:8750
```

```bash
curl 'http://127.0.0.1:8750/v1/run/hackernews.search?q=playwright'
```

Or try the bundled token-gated local demo site (`127.0.0.1:8799`):

```bash
uv run python -m api_everything.mock_site &   # a demo target on 127.0.0.1:8799
curl 'http://127.0.0.1:8750/v1/run/mock.items?q=Item%203'
```

```json
{"data":{"items":[{"id":3,"title":"Item 3"}]},"meta":{"recipe":"mock.items","status":200,"count":1}}
```

The demo page mints a single-use token on every load, so replaying a captured request gets a
403 (the tests prove this). Loading the page in a real browser and reading its own response
works every time. Watch it happen with `uv run python bench/replay_demo.py`.

| Command | What it does |
|---|---|
| `api-everything serve` | Run the daemon: a warm pool of Chrome browsers serving `/v1` |
| `api-everything validate` | Check every recipe without starting anything |
| `api-everything check NAME... \| --all` | Run recipes' live checks; goes through a running daemon |
| `api-everything login PROFILE` | Sign in by hand once for recipes that use a logged-in profile |
| `api-everything probe TARGET` | Inspect live XHR/fetch JSON calls from a URL or catalog site ID |
| `api-everything scaffold TARGET` | Generate a draft YAML recipe (with optional `--probe` auto-detection) |
| `api-everything promote NAME` | Run N consecutive live checks (default 5) and promote to `stable` |

Endpoints: `GET|POST /v1/run/{recipe}`, `GET /v1/recipes`, `GET /v1/recipes/{name}`,
`GET /v1/stats` (token only) and `GET /healthz`. Settings live in an optional
`api-everything.yaml` (see `api-everything.example.yaml`).

## Reference recipes and their status

| Recipe | Status | Last checked | Result |
|---|---|---|---|
| `hackernews.search` | stable | 2026-11-25 | Passes 5/5 live checks (captures `hn.algolia.com` Algolia XHR JSON) |
| `github.explore` | stable | 2026-11-25 | Passes 5/5 live checks (public `api.github.com/search/repositories` JSON) |
| `wikipedia.summary` | stable | 2026-11-25 | Passes 5/5 live checks (Wikimedia REST summary JSON) |
| `mastodon.explore` | stable | 2026-11-25 | Passes 5/5 live checks (captures `mastodon.social/explore` trends XHR JSON) |
| `substack.search` | stable | 2026-11-25 | Passes 5/5 live checks (captures `substack.com/search` fetch JSON) |
| `mock.items` | stable | 2026-11-15 | Passes (the local demo site) |
| `reddit.search` | experimental | 2026-11-15 | HTTP 403 block page for automated Chrome, headless and with a visible window |
| `quora.answers` | experimental, unverified | 2026-11-15 | HTTP 403 with a Cloudflare "security verification" page; its matcher is a placeholder |

The agreed rule is: a reference recipe must pass its live check five times in a row, or ship
labelled experimental with its status written down. All five flagship recipes above (plus 45
more `stable` developer recipes in [docs/CATALOG.md](docs/CATALOG.md)) passed five consecutive
live checks; `reddit.search` and `quora.answers` did not pass and stay `experimental`. This project
deliberately does not solve CAPTCHAs or evade bot detection, so it does not try to get past those
blocks. `check --all` skips experimental recipes unless you pass `--include-experimental`. To write
a recipe that works, see [docs/RECIPES.md](docs/RECIPES.md), or use the
[100-site catalog](docs/CATALOG.md) with `probe`, `scaffold`, and `promote`.

## Scheduling live checks

`api-everything check --all` runs every stable recipe's live check and exits 1 if any fail, so a
scheduler can run it and a `notify_command` in your config can tell you. Run it on your own
machine, never from hosted CI: your home IP and your Chrome are what the sites accept. If a
daemon is running, the checks go through it.

With cron (every morning at 09:00; use the full path to `uvx` from `which uvx`):

```bash
0 9 * * * /opt/homebrew/bin/uvx api-everything check --all >> "$HOME/api-everything-checks.log" 2>&1
```

With launchd on macOS, save this as `~/Library/LaunchAgents/local.api-everything.check.plist`
and load it with `launchctl load`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>local.api-everything.check</string>
  <key>ProgramArguments</key>
  <array><string>/opt/homebrew/bin/uvx</string><string>api-everything</string>
         <string>check</string><string>--all</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>9</integer>
         <key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>/tmp/api-everything-checks.log</string>
  <key>StandardErrorPath</key><string>/tmp/api-everything-checks.log</string>
</dict></plist>
```

Both examples follow the standard formats but have not been run under a real scheduler by the
author. A recipe that is blocked by its site (the experimental ones) is skipped unless you add
`--include-experimental`.

## Safe by default

- Listens on `127.0.0.1` only. Any other address needs an API token (`API_EVERYTHING_TOKEN`),
  and then every request must send `Authorization: Bearer <token>`.
- Without a token, requests addressed to any host name other than localhost are refused, so a
  web page cannot reach it through DNS rebinding. No CORS headers are ever sent.
- A recipe that uses a logged-in profile is refused unless a token is set, even on localhost.
- A busy daemon says so (HTTP 429 with `Retry-After`) instead of queueing without limit, and
  every run has one deadline covering the wait and the work.
- Logs hold metadata only: never response bodies, cookies, tokens or raw parameter values.

## Responsible use

This tool is for reading data from your own accounts and from public pages. You are
responsible for following each site's terms of service and robots.txt. Many sites forbid
automated access. Conservative defaults (per-domain rate limiting, no CAPTCHA solving,
no credential handling) ship on by default, and recipes must not change state on a site
(posting, deleting, submitting forms). Review any recipe before running it, especially
in a logged-in profile.

## Development

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest
uv run ruff check
uv run api-everything validate   # load and check every recipe, then exit
```

The browser tests use your installed Google Chrome (or `uv run playwright install chrome`).

If your project folder is synced by iCloud Drive (macOS "Desktop & Documents"), keep the
virtualenv outside it, for example `export UV_PROJECT_ENVIRONMENT=~/.venvs/api-everything`.
Synced files can be marked `hidden` (Python then silently skips the editable install) or
`dataless` (reading them blocks while macOS downloads them), which looks like missing
imports or tests that hang.

## License

Apache-2.0. See [LICENSE](LICENSE).
