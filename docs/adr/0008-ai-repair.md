# AI repair: deterministic first, one powerless Claude call if needed, always verified, never automatic

When a site changes, a recipe's live check fails. `api-everything repair NAME` drafts a fix as a
proposal the person can review. It is built so that the model is the least trusted part.

Decisions:

- **A local proposal, applied by the person.** `repair` writes a proposal (the fixed recipe, a
  semantic diff, the failure, the method) to `repairs_dir`; `repair apply` shows the diff and
  installs it on approval, as a copy in `recipes_dir` (which wins over bundled and applied
  recipes), replacing a file already there and keeping the old one as `.bak`. The file is rewritten
  from its data, so comments in the original are dropped (and `apply` says so). Nothing is ever
  applied automatically. Opening a pull request in a repository is a later step: it adds git and
  GitHub handling and an outward-facing action.
- **Only "the site changed" is repaired.** Diagnosis runs the recipe's own check. Repaired:
  nothing matched, or the data has a different shape. Reported and left alone: a site that blocks
  the browser (the project never tries to get around a block), an expired login, a failing action
  (repair sees only structure, so it cannot fix selectors), a hook failure, browser and rate-limit
  problems.
- **Deterministic first.** Re-recording collects every JSON response the page now sends. If exactly
  one satisfies all of the recipe's old assertions, that is the repair, with no AI call (the
  common "the API path moved" case). Only when that is ambiguous, or the data changed shape, is
  Claude asked. This keeps most repairs free, fast and reproducible.
- **One powerless call.** `claude -p` runs with `--tools ""` (no built-in tools, which is all
  `--tools` covers), `--strict-mcp-config` (no MCP servers), `--disable-slash-commands` (no
  skills), `--setting-sources ""` (no settings files, so no hooks or permissions from them),
  `--no-session-persistence`, a JSON-schema answer and a system prompt that marks everything inside
  `<data>` as untrusted. It runs in an empty scratch folder with a minimal environment: host-app
  `CLAUDE_*` variables, `ANTHROPIC_BASE_URL` and the rest are not passed on; `ANTHROPIC_API_KEY` is,
  only because the person set it (then it is API billing). `--bare` is **not** used: the full help
  says it never reads OAuth or the keychain, so it would stop `claude` using the person's own login.
  The cost is that the person's own global `~/.claude/CLAUDE.md` can still be read, which could
  derail an answer; that yields a rejected answer, not an action. The model picks a
  response by number and writes assertions; it never writes a matcher, a URL or YAML. Its answer is
  parsed as data and one retry is allowed for an unusable answer.
- **Structure only goes out.** The prompt contains the recipe (sample parameter values hidden), the
  failure message, and for each response its address (query string dropped, ids generalised) and
  key names and types. Key names that look like ids, or that are not plain identifiers, are left
  out, since a key name is attacker-controlled text. No values, headers or cookies. Logged-in
  recipes are skipped unless `--include-profiles`, because key names can describe a private
  account; they also need the attached Chrome.
- **A deterministic guard, not trust in the model.** A draft may change only `matcher.url_regex` and
  `check.expect`. The matcher is built from the address of a response the page really sent. The
  page the recipe opens, its session, actions, hook, `eval`, sample parameters and the matcher's
  other settings cannot change, and the guard runs again at `apply` in case the proposal file was
  edited. Even a fully manipulated model can therefore only choose which real response to read and
  what to assert about it, and the person reads the diff.
- **Verified live.** The proposal is replayed in a fresh browser and must pass its own check **and**
  produce the structure of the response it targets. Without the second condition a path matcher
  could capture an earlier call on the same path and still pass (the same false-pass hole record
  mode had). A draft that fails either is not saved.
- **Guardrails on cost and noise.** At most two Claude calls per repair, a timeout, and a 24-hour
  cool-down per recipe (`--force` overrides) after a proposal **or a failed attempt**, so a
  persistent failure is not re-drafted. Setup problems (not logged in, no browser) are not
  remembered, so a retry after fixing them works at once. Recipes with `extract` or `collect: all`
  are refused up front: their assertions describe the reshaped output, not the raw response that
  repair compares, so repair would spend a call and then fail verification. A scheduled
  `check --all --repair` is deliberately not built yet; repair also loads the page three times per
  run with no rate limiting of its own.

Considered and rejected: letting Claude edit files (tools and file access make a prompt-injection
or hallucination far more costly); asking Claude for the matcher regex or full YAML (it could name
another site or widen what is read); always calling Claude (spends plan usage on easy cases); a
pull request now (see above); sending sample values for accuracy (breaks the "never values" rule).

Limits and findings, stated plainly:

- **Live check.** During development the headless `claude -p` first answered "Not logged in ·
  Please run /login" (`is_error: true` with exit code 0, so the wrapper reads the JSON, not the exit
  code), even from a clean environment: the CLI login is separate from a host app's. After a
  one-time `claude /login` (a Claude subscription), the real command ran end to end on 2026-11-17:
  on the reshaped mock page it chose the right response, wrote correct assertions, the replay
  verified, `repair apply` installed it, and `check` passed. The real envelope has the answer in
  `structured_output` and repeated as JSON text in `result` (two turns, no permission denials); the
  parser reads `structured_output` first and falls back to the text, and a test pins that shape.
  Only one scenario (and one small prompt) was tried live: other prompts, larger candidate lists and
  other models are covered by the fake-`claude` tests, not by real calls.
- A deterministic pick is only as strong as the recipe's old assertions: weak ones can make an
  unrelated response "the only one that satisfies" them. `--include-profiles` was never run
  against a real attached Chrome.
- Repair cannot fix `actions` or selectors, cannot beat a site that blocks the browser, and the
  replay proves the fix works now, not later. A draft can still pick a wrong-but-valid response; the
  diff and the replay are the checks, and the person decides.
- Key names reach Anthropic through the person's Claude plan; the plan's usage is consumed.
- Found while building it: `recipes diff` (delivery) failed with "an installed recipe is invalid"
  for anyone who had a recipe using a hook, because the comparison loaded recipes without the
  configured hooks folder. Fixed here, with a regression test.
- Linux and CI are not verified.
