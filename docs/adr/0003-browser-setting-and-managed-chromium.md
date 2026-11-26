# A `browser` setting for the shared lane, with managed Chromium as the second choice

The shared (`session: none`) lane launched Google Chrome and nothing else, which made the daemon
unusable on a machine without Chrome (a typical Linux server). We added a top-level config
setting, `browser: chrome | chromium`, default `chrome`. `chromium` launches Playwright's managed
Chromium (the headless shell), which needs one download: `uv run playwright install --only-shell
chromium` (about 106 MB). It is the operator's choice in the config file, never the recipe's, so
the same recipes run unchanged on either.

Both drivers are one class with a different launch channel. A browser that is not installed is
detected from Playwright's own launch error (not by checking a path, because the paths differ per
platform) and reported as `browser_not_installed` (503) with the exact install command. It is
not retried with a growing backoff the way a crashing browser is, since waiting cannot install a
browser; `serve` starts the browser before the HTTP server, so it exits with that one line and
never claims to be listening.

Considered and rejected:

- **A "stealth" Chromium** that patches the browser to hide automation. It is an arms race, it
  would make the project a bot-evasion tool, and the project's promise is that it only reads the
  responses a page already received. The managed Chromium is a plain automated browser.
- **Making Chromium the default.** Real Chrome is the more conventional browser for sites and
  needs no download; nothing measured says Chromium is better or faster, so the default stays.
- **Using Chromium for logged-in `profile:<name>` lanes too.** A profile made in Chrome and one
  made in Chromium cannot share cookies, so `login` and the profile lanes stay on real Chrome.
  That keeps the setting's scope to the one lane that has no state to lose.
- **A per-recipe `browser:` field.** It would split one recipe into two behaviours and push an
  operator decision into shared files.

Consequences, stated plainly: the `chromium` path is tested against the mock site on the
author's macOS machine (including a check that the launched process is the headless shell, not
Chrome). The Linux and CI case is **not verified**: the CI workflow installs Chromium, but GitHub
Actions could not start at the time of writing. No speed claim is made for Chromium; the
benchmarks accept `--browser chromium` so it can be measured on a quiet machine.
