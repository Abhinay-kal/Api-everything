# Api-everything

Serve a website's own internal JSON as an API. A warm pool of real Chrome browsers runs a
small YAML recipe (open this page, do these steps, capture the response that matches), and
the daemon returns the JSON the site's own page already received. It only reads
responses; it never forges or alters requests, so the browser itself produces any
tokens the site needs.

**Status: pre-alpha, under construction.** Nothing below the design docs works yet.

- Design: [docs/PRD.md](docs/PRD.md)
- Vocabulary: [GLOSSARY.md](GLOSSARY.md)
- What is planned and when: [ROADMAP.md](ROADMAP.md)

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
