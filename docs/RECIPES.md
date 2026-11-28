# Writing a recipe

A recipe tells Api-everything how to get one piece of data from one site: open this page, do
these steps, and capture the JSON response that matches. The daemon returns the JSON the
site's own page already received. It only reads; it never forges or alters a request.

## Your first recipe in about ten minutes

1. **Find the call.** Open the page in Chrome, open DevTools, go to the Network tab, filter by
   Fetch/XHR, and reload. Find the request that carries the data you want and note its URL path.
2. **Create the file** `<site>/<endpoint>.yaml` in your recipes directory (`recipes_dir` in the
   config), for example `shop/search.yaml`. The name is `shop.search`, and the file must say so.
3. **Write the recipe** (see the example below).
4. **Validate it:** `api-everything validate`. It checks every recipe and names the file and
   field of every problem.
5. **Run its check:** `api-everything check shop.search`. It runs the recipe with your sample
   parameters and tests the result against your assertions.
6. **Call it:** `curl 'http://127.0.0.1:8750/v1/run/shop.search?q=shoes'` (with `serve` running).

## The quick way: record it

Instead of steps 1 to 3 you can let `api-everything record` do the finding and the writing:

```bash
uv run api-everything record "https://shop.example.com/search?q=shoes" --param q
```

A visible browser opens on the page. Let it load (browse if you need to), then press Enter in the
terminal. It lists the JSON responses the page received, showing only key names, types and list
lengths (not values), and asks which one you want. It then builds the recipe, **replays it once
in a fresh browser** (with `--profile`: a new tab of the same Chrome, since the login lives there)
and checks that the replay produced the response you picked, then writes `<site>/<endpoint>.yaml` into
your recipes folder (`recipes_dir`, or `--recipes-dir`). Run `validate` and `check` on it as usual.

What it does and does not do:

- It captures the network only. It does not record your clicks or typing, so a page that makes
  its call only after you type or click fails the replay and **nothing is written**. Write those
  `actions` by hand, or add `--keep-unverified` to save the recipe as `status: experimental` with
  a `# NOT VERIFIED` note.
- `--param KEY` turns that query value of the page URL into a `{{KEY}}` parameter (repeatable); the
  value you typed becomes the sample in `check.params`. Path segments are not parameterised: edit
  those by hand.
- The matcher is the picked response's host, port and path, anchored, with numeric, hex and UUID
  segments generalised. The `check` block asserts structure only (keys, types, non-empty lists).
- No response values, headers or cookies are written or printed. Key names and URL paths are kept
  and can themselves contain data (an object keyed by user name, `/users/<name>/`), so read the
  file before sharing it; keys that look like ids are left out of the check. The same input always
  produces byte-identical text. It refuses to overwrite an existing recipe without `--force`.
- A page that calls one path several times with different results (GraphQL, one `/api`
  endpoint) shows each structure as its own row. A recipe matches by URL path, so it captures the
  first such response; if that is not the one you picked, the replay fails and says so. Such
  recipes need a hand-written matcher.
- `--param` names must be lowercase letters, digits and `_` (so `sortBy` is refused); the sample
  value you typed goes into `check.params`.
- Unattended: `--match TEXT` (the one response whose URL contains TEXT) or `--pick N` chooses
  without asking, and `--seconds S` records for S seconds instead of waiting for Enter.
- Logged-in pages: start `api-everything chrome NAME`, sign in there, then
  `api-everything record URL --profile NAME`. It records in a new tab of that Chrome and writes
  `session: profile:NAME`.

## A complete example

```yaml
schema_version: 1
name: shop.search
description: Search the shop for products.

params:
  q:
    type: string
    description: What to search for.
    max_length: 100

url: "https://shop.example.com/search?q={{q}}"

matcher:
  url_regex: 'shop\.example\.com/api/search(\?|$)'

check:
  params:
    q: shoes
  expect:
    - path: "$.products"
      non_empty: true
      type: list
```

## Fields

| Field | Required | What it does |
|---|---|---|
| `schema_version` | yes | The recipe format. Must be `1`. A newer format than this version knows is rejected. |
| `name` | yes | `<site>.<endpoint>`, lowercase. Must match the file path `<site>/<endpoint>.yaml`. |
| `recipe_version` | no | Your own revision label; free text. |
| `description` | no | Shown by `GET /v1/recipes`. |
| `status` | no | `stable` (default) or `experimental`: known not to work reliably, for example because the site blocks automated access. `check --all` skips experimental recipes unless you pass `--include-experimental`. |
| `session` | no | `none` (default: a fresh isolated browser context) or `profile:<name>` (a persistent profile you signed in to by hand). |
| `params` | no | The inputs a caller may pass. See below. |
| `url` | yes | The page to open. Must start with a literal `http://` or `https://` and host. |
| `actions` | no | Steps to perform on the page after it opens. See below. |
| `matcher` | yes | Which response to capture. See below. |
| `collect` | no | `first` (default) returns the first match and stops; `all` returns every match as a list. |
| `max_count` | no | With `collect: all`, the most matches to return (default 20). |
| `settle_ms` | no | With `collect: all`, how long the page must stay quiet after the actions before the run ends (default 500). |
| `cache_ttl` | no | In-memory response cache TTL in seconds (`0`–`86400`, default `0` = off). Send `Cache-Control: no-cache` to bypass. |
| `deadline_seconds` | no | Optional per-recipe timeout cap in seconds (`<= deadline.max_seconds`). |
| `paginate` | no | Optional multi-page loop (`next_selector` or `param`, `max_pages`, `pause_ms`, `dedupe_by`). |
| `extract` | no | Pick fields from the JSON with JSONPath. See below. |
| `hook` | no | The name of a local post-processing function. See below. |
| `logged_out_url_regex` | no | If the page lands on a URL matching this and nothing matched, the run fails with `login_required`. |
| `check` | yes | Sample parameters and assertions for the live check. A recipe without one is rejected. |

Unknown fields are errors, so a typo fails loudly instead of being ignored.

## Parameters

```yaml
params:
  q: {type: string, max_length: 100}
  page: {type: integer, required: false, default: 1}
url: "https://shop.example.com/search?q={{q}}&page={{page}}"
```

- Types: `string`, `integer`, `number`, `boolean`. Strings can set `max_length` and a
  full-match `pattern`.
- A parameter may appear in the URL **path, query or fragment** and in action fields, but
  **never in the scheme or host**, so a caller can never point the browser at another site.
  Values are URL-encoded when they fill a URL.
- Every `{{name}}` must be declared and every declared parameter must be used.
- Callers pass values as a query string, or as a JSON body on POST. Unknown, missing or
  badly typed parameters are rejected with HTTP 400 before anything runs.

## The matcher

```yaml
matcher:
  url_regex: 'api\.shop\.example\.com/v2/search(\?|$)'
  accept_status: [200]        # optional; the default is any 2xx
  graphql_operation: SearchItems  # optional; match GraphQL operationName in POST JSON or query
  transport: http             # optional; http (default), ws (WebSocket JSON), or sse (Server-Sent Events)
```

`url_regex` is searched against the **full** response URL, query string included. A loose
pattern can match the page's own HTML before the API call, so anchor it to the API path.
If the only matching responses are not an accepted status, the run fails with
`upstream_error` and reports the site's status. Captured bodies must be valid JSON and no
bigger than the configured cap (5 MB by default); they are never truncated.

## Actions

Actions run in order after the page opens. The list is fixed:

| Action | Fields | Notes |
|---|---|---|
| `goto` | `url` | Load another page. Same literal-host rule as `url`. |
| `scroll` | `times` (1 to 50), `until_end`, `pause_ms` | Scroll to the bottom; with `until_end`, stop when the page stops growing. |
| `click` | `selector` | A CSS selector. |
| `type` | `selector`, `text` | Fill a field. `text` may contain `{{params}}`. |
| `wait` | `ms` (0 to 10000) | A fixed pause. |
| `eval` | `script` | Custom JavaScript. **Off by default** (`allow_eval: true` in the config), may not contain `{{params}}`, and in a `profile:` recipe it also needs the recipe listed under `allow_eval_in_profiles`. |

## Collecting several responses

```yaml
actions:
  - {action: scroll, times: 10, until_end: true}
collect: all
max_count: 50
```

With `collect: all` the result is a list of every match in arrival order, up to `max_count`
and the server cap. The total size of all matches counts against the body cap.

## Reshaping the result

`extract` always returns, for each name, a list of everything the JSONPath selects:

```yaml
extract:
  titles: "$.products[*].name"
  first_price: "$.products[0].price"     # a list with one value
```

For anything JSONPath cannot do, name a hook: `hook: tidy` runs `transform(data, params)` from
`<hooks_dir>/tidy.py`. A hook is a plain Python file in a directory *you* control; it gets the
captured data and the parameters and nothing else, and a recipe can name a hook but never ship
one.

## Logged-in recipes

```yaml
session: profile:shop
logged_out_url_regex: '/login'
```

1. Stop the daemon (`serve`), then run `api-everything login shop` and sign in by hand in the
   Chrome window that opens. Close it when done. The daemon never sees your credentials.
2. Start the daemon with an API token (`API_EVERYTHING_TOKEN`). Logged-in recipes are refused
   without one, even on localhost.

A profile runs one request at a time. If the session expires, the run fails with
`login_required` and the message names the exact `login` command. (A profile set up with
`attach:` in the config uses `api-everything chrome <name>` instead, and the daemon can keep
running: see the README.)

## The check block

```yaml
check:
  params: {q: shoes}
  expect:
    - path: "$.products"
      non_empty: true
      type: list
```

A check passes only if the run succeeds **and** every assertion holds, so a site that still
answers 200 but changed its data shape is caught. Assertions can require that a path exists
(the default), that no selected value is empty (`non_empty`), and that all selected values
have a type (`string`, `integer`, `number`, `boolean`, `list`, `object`).

Run checks with `api-everything check NAME... | --all`, by hand or from a scheduler such as
cron or launchd. They run on your own machine, never in hosted CI.

## When a recipe breaks: repair it

When `check` fails because the site changed (the API moved, a field was renamed), let
`repair` draft the fix:

```bash
uv run api-everything repair shop.search         # draft + verify; applies nothing
uv run api-everything repair list                # proposals waiting
uv run api-everything repair apply shop.search   # shows the diff; installs on your approval
uv run api-everything repair discard shop.search
```

How it works, in order, stopping at the first step that cannot go on:

1. **Diagnose.** It runs the recipe's own check. It only repairs "the site changed" failures
   (nothing matched, or the data has a different shape). A site that **blocks** you (HTTP 403 and
   the like), an **expired login**, a **broken action** (selector), a hook failure or a browser
   problem are reported and left alone: repair never tries to get around a block.
2. **Re-record.** It loads the page again, headless, runs the recipe's actions, and collects every
   JSON response (structure only).
3. **Draft.** If exactly one response satisfies the recipe's old assertions, that is the fix and
   **no AI is used** (the common "API path moved" case). Otherwise it makes **one** `claude -p` call
   with **no tools** that sees only the recipe (sample values hidden), the failure message, and
   each response's address (no query string, ids generalised) and structure (key names and types;
   id-like and odd-looking keys are left out). It gets one retry if its answer is unusable.
   `--no-ai` never calls Claude. The call runs with no built-in tools, no MCP servers, no skills
   and no settings files, in an empty scratch folder with a minimal environment (host-app
   `CLAUDE_*` variables are not passed on).
4. **Guard.** Deterministic code decides what a draft may change: only the matcher and the check's
   assertions. The matcher is built from a response the page really sent, never typed by the model;
   the page the recipe opens, its session, actions, hook and `eval` cannot change.
5. **Verify.** The proposal is replayed live and must pass its own check **and** produce the
   structure of the response it targets. Otherwise nothing is saved.

A verified proposal waits in `repairs_dir` (default `~/.api-everything/repairs`). `repair apply`
installs it as a copy in your `recipes_dir`, which wins over bundled and applied recipes (a recipe
already there is replaced, the old file kept as `.yaml.bak`; the file is rewritten from its data,
so **comments in the original are not kept**, and `apply` says so). A routine repair needs a `y`; a
logged-in recipe needs its name typed. After a proposal **or a failed attempt**, repairing the same
recipe again within 24 hours needs `--force`, so a persistent failure is not re-drafted (and does
not spend another Claude call) on every scheduled run. Setup problems (Claude not logged in, no
browser) are not remembered. Restart `serve` after applying.

What it cannot do: fix `actions` (it never sees the page, only structure); repair a recipe that
reshapes its result with `extract` or `collect: all` (its assertions are about the reshaped
output, not the raw response repair compares); repair a site that blocks you; or promise the fix
lasts (the replay proves it works now). A pick is only as strong as the old assertions: weak ones
can make an unrelated response "the only one that satisfies" them, which is why you read the diff.
A repair loads the page three times (check, re-record, replay) with no rate limiting of its own.
Logged-in (`profile:`) recipes are skipped unless you pass `--include-profiles`, because even key
names can describe a private account; they also need the Chrome from `api-everything chrome NAME`.
Claude needs a one-time `claude /login` in a terminal. It uses whatever login `claude` uses: your
Claude login (and its usage), or `ANTHROPIC_API_KEY` if you have set one (then API billing). Your
own global `~/.claude/CLAUDE.md` can still be read by the call (only `claude --bare` prevents that,
and it cannot use a Claude login); that is acceptable because the answer is only ever checked as
data.

## Getting shared recipes

```bash
uv run api-everything recipes pull      # fetch the sources; changes nothing you use
uv run api-everything recipes diff      # what applying would change, as a real diff
uv run api-everything recipes apply     # install the ones you approve, one at a time
uv run api-everything recipes remove shop.search   # undo one
```

Sources are git repositories listed in `recipe_sources` in your config (the default is
`https://github.com/Abhinay-kal/api-everything-recipes.git`; `recipe_sources: []` turns this off).
A source holds `recipes/<site>/<endpoint>.yaml`. Applied recipes go into `community_dir`, below
your own: **a recipe of yours with the same name always wins**, and `apply` never edits your
`recipes_dir`.

A pulled recipe decides which pages your browser opens, and a logged-in one does so as you, so:

- Nothing is applied without your approval. A plain `y` is enough for a routine update. These need
  you to **type the recipe's name**: a new recipe, a recipe that now opens a different site (a
  different scheme, host or port), **any change to a logged-in `profile:` recipe**, new or changed
  `actions`, or replacing a copy you edited by hand. `apply --yes` applies routine updates and skips everything else, so it is safe to
  script.
- Recipes that use **`eval`** are never applied by this command (copy one by hand if you trust
  it). Recipes that name a **hook** are refused, since a hook is local code.
- Every file is validated before you see it; refused files are listed with the reason. There is
  a size limit, symbolic links are never followed, files with control or text-direction
  characters are refused, and so is any URL whose host part is not a plain `scheme://host[:port]`
  (browsers read `https://evil.example\@shop.example.com/` as `evil.example`, other programs as
  `shop.example.com`). `apply` prints every line of what it writes; `diff` may show a preview.
- The `matcher` is not checked for a changed site (a regex cannot be parsed for one); changes to
  a logged-in recipe's matcher are covered by the rule above.
- Nothing checks who wrote a recipe. The protection is that you chose the source and read the diff.
- Restart `serve` (and any MCP bridge) after applying; run `check NAME` to try a new recipe.

## Contributing a recipe

Open a pull request adding `src/api_everything/recipes/<site>/<endpoint>.yaml` to this project, or
`recipes/<site>/<endpoint>.yaml` to a shared recipe source such as `api-everything-recipes`. A recipe is
accepted if it:

- validates (`api-everything validate`) and has a `check` block that passes for you;
- only **reads** data. Recipes that post, delete or submit forms are not accepted;
- needs no credentials in the file, no `eval` unless it truly cannot work without it, and no
  hook (a hook is local code, so it cannot ship in a shared recipe);
- targets a page whose terms allow automated reading, or is clearly labelled `experimental`
  with the reason.

## Be a good guest

Many sites forbid automated access in their terms. The rate limiter is on by default, and the
tool does no CAPTCHA solving and no credential handling. Use your own account and public data,
read the site's terms, and keep request volume low. You are responsible for how you use it.
