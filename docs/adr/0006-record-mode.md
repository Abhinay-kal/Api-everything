# Record mode: capture the network, pick a response, verify by replay

Writing a recipe by hand means finding the call in DevTools, copying its URL, writing a matcher
regex and a check block. `api-everything record <url>` does those steps. It opens a visible browser
on the page, collects the JSON responses the page receives, lists them, lets the person pick one,
builds an ordinary recipe, replays it once in a fresh headless browser, and writes it only if the
replay reproduced the capture. The output is the same format as a hand-written recipe and is
validated with the same code.

Decisions:

- **Network only.** It records responses, not clicks or typing. Recording actions would need
  selectors that survive a replay on dynamic pages, and the output would be much harder to keep
  deterministic. A page that needs an action before it calls the API fails the replay and needs
  hand-written `actions` for now; recorded actions are a possible later PR.
- **Verify by replay, and refuse otherwise.** Without it a recording is a guess that fails later
  at `check` time. The replay must pass the recipe's own check AND produce a response with the same
  structure (key names and types, three levels deep, ignoring list lengths and nulls) as the one
  picked. The second condition matters: a matcher is made from the URL path, so a page that calls
  one path several times is captured as its first response, which can differ from the one picked
  while a top-level check still passes. Such responses are listed as separate rows. A failed replay
  writes nothing and says why; `--keep-unverified` writes the file
  as `status: experimental` with a `# NOT VERIFIED` note, so a recipe on disk is always either
  verified or visibly marked. The replay waits at most 15 seconds.
- **Structure, not values.** The list the person sees, the recipe, and the check block contain key
  names, types and list lengths, not response values, headers or cookies. Key names and URL paths
  are kept and can themselves be data, so keys that look like ids are left out of the check and the
  file header tells the reader to look before sharing. The recording happens
  in the person's own browser, possibly logged in, so what it prints and stores is deliberately
  limited. The one thing written from the person's input is the sample value of each chosen
  parameter, taken from the page URL they typed.
- **Deterministic.** Fixed key order, no timestamps, sorted check keys: the same page URL and the
  same picked response give byte-identical text, so a re-record shows only real changes. An
  existing file is never replaced without `--force`.
- **One command, interactive, with flags.** Answers can be given as `--match`, `--pick`,
  `--param` and `--seconds` so it can run unattended (v0.5 repair will need that).
- **Sessions.** Fresh and logged out by default; `--profile NAME` records in a new tab of the
  Chrome started with `api-everything chrome NAME` and writes `session: profile:NAME`.
- **The matcher** is the picked response's host, port and path with numeric, hex and UUID
  segments generalised, anchored at the end of the path. The query string is not part of it.

Considered and rejected: recording clicks and typing now (above); a two-command flow with a
capture file (one more place data could leak, and a second step for a person); an overlay inside
the page (injects UI into pages, cannot run unattended); always writing a failed recipe as
experimental (half-working files pile up).

Limits, stated plainly: a recording can still pick a response that is only reachable with a login
or a click and so fails verification; a single-endpoint API (GraphQL) whose calls differ only by
request body cannot be told apart by a path matcher and fails verification; query values in the
page URL can be parameterised but path segments cannot, and `--param` names must be lowercase
with `_` (no camelCase or hyphens); `.co.uk`-style host names are handled for common second
levels only; with `--profile` the replay runs in a new tab of the same attached Chrome (the
login lives there), not a fresh one; real-site recording was tested only against the local mock
site, not live sites, and a visible `--profile` recording has not been run.
A bug found while building it: a matcher made from the host alone never matched a URL with a port,
so the matcher now includes the port. Linux and CI are not verified.
