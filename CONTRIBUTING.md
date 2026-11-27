# Contributing to Api-everything

Thank you for helping grow the recipe catalog! Adding a working, verified recipe takes about **2 minutes**.

## Ground rules (must hold for every recipe)

- **Read-only:** Recipes only capture responses the site's own page already received. Never forge, replay, or alter requests.
- **No evasion:** Never bypass CAPTCHAs, Cloudflare challenges, or bot checks. If a site blocks automated Chrome, mark it `blocked` in [catalog/sites.yaml](catalog/sites.yaml) or `status: experimental` and move on.
- **5x live verification:** Every `stable` recipe must pass `check` **5 times in a row** (`api-everything promote` enforces this).
- **No secrets or user data:** Never commit cookies, tokens, or personal parameters in `check.params`.

---

## Add a recipe in 2 minutes (`probe` → `scaffold` → `promote`)

1. **Probe the site** to see which JSON XHR/fetch responses it loads:
   ```bash
   uv run api-everything probe "https://example.com/search?q=test"
   ```
   *(Or pass a site ID from [catalog/sites.yaml](catalog/sites.yaml).)*

2. **Scaffold a draft recipe** (or use `api-everything record <url>` for interactive SPAs):
   ```bash
   uv run api-everything scaffold example.search --url "https://example.com/search?q={{q}}" --param q=test --probe
   ```
   This writes a validated `status: experimental` draft under `recipes_staging/`.

3. **Promote to `stable`** (runs 5 consecutive live checks, then bundles it):
   ```bash
   uv run api-everything promote example.search --recipes-dir recipes_staging --bundle
   ```

4. **Run local checks before opening a PR:**
   ```bash
   uv run ruff check
   uv run api-everything validate
   uv run pytest -q
   ```

---

## Want to contribute code?

1. Read [AGENTS.md](AGENTS.md) for the module map, safety invariants, and testing habits.
2. Run `scripts/check` (lint + fast tests, ~15s) or `scripts/check full` (full Chrome suite) before opening your PR.
3. Keep PRs focused and include what you ran locally (GitHub Actions billing may be paused on forks/mirrors).
