# Recipe delivery: pull from git, diff, apply per recipe, into a managed layer

Recipes should be updatable without a new release of the program. `api-everything recipes pull |
diff | apply | remove` fetches shared recipes from git repositories (`recipe_sources`, default
`https://github.com/Abhinay-kal/api-everything-recipes.git`), shows what would change, and applies
only what the user approves. This is a delivery step the user performs; nothing runs on a schedule.

Why this needs care: a recipe decides which pages the user's browser opens, and a logged-in recipe
does that as the user. Pulling recipes from the internet is therefore a trust decision, and the
design makes each decision visible.

Decisions:

- **A managed layer, not your folder.** Applied recipes live in `community_dir`, loaded between
  the bundled recipes and the user's own. A user recipe of the same name always wins, and `apply`
  never edits `recipes_dir`. Machine-written files do not mix with hand-written ones, and `remove`
  is one deletion that brings the previous version back.
- **Approval per recipe, with risk flags.** `diff` shows a real diff for each changed recipe and
  the full file for a new one, and `apply` always prints every line it will write (a preview could
  hide padding). A routine update needs a yes. These need the recipe's name typed: a new recipe, a
  new or changed origin (scheme, host or port), **any change to a logged-in `profile:` recipe**
  (an update that only edits the path or matcher of a recipe that runs as the user's account is
  still a change to what runs as them), new or changed `actions`, and replacing a copy the user
  edited by hand. `apply --yes` applies only routine
  updates and skips the rest, so it can be scripted without ever approving something risky.
- **Never applied: `eval`; refused: hooks.** A recipe using `eval` runs custom JavaScript in the
  page, so `apply` never installs one (the user can copy it by hand). A recipe naming a hook is
  refused: hooks are local Python and cannot ship in a shared recipe.
- **Validate the bytes that will be written.** Each incoming file is checked in a scratch folder
  with the real loader (the same one the daemon uses at startup), within size and count limits,
  with symbolic links never followed. Files with control or text-direction characters are refused
  before parsing, and text from a repository is cleaned before it is printed. A URL whose host part
  is not a plain ASCII `scheme://host[:port]` is refused: `https://evil.example\@shop.example.com/`
  is read by Chrome as `evil.example` and by Python's parser as `shop.example.com`, so comparing
  parsed hostnames would have let a recipe change its site while looking routine. (The recipe
  schema itself still accepts such URLs for hand-written recipes; tightening it is a separate
  change.) Refused files are listed with the reason.
- **Read-only fetch.** `pull` uses the system `git` (the user's own credentials and helpers
  apply) into a shallow clone per source, with no hooks, no submodules and no prompts (so a
  scheduled run fails instead of hanging; ssh is run in batch mode for the same reason). Addresses are limited to https, ssh, `git@host:path`,
  `file://` and absolute paths; `ext::` and option-like values are refused at config time, and
  git's own `protocol.ext.allow=never` is set as a second layer (git already defaults to it). Any
  `user:password@` in an address is never printed.
- **A lock file** records each applied recipe's hash, source and commit, which is how a
  hand-edited copy is noticed before it is replaced. It is written after each recipe, so an
  interrupt never leaves an applied file unrecorded.

Considered and rejected: writing into `recipes_dir` (mixes managed and hand-written files, can
overwrite edits); one confirmation for everything (a single yes would cover a changed host the user
never read); no automatic path at all (it could never be scripted); automatic apply (needs a trust
model, such as signatures or an allow-list, that does not exist yet and is a later decision).

Limits, stated plainly: the `matcher` regex is not checked for a changed site (it cannot be
parsed for one); **nothing verifies who wrote a recipe**; the protection is that the user
chose the source and approved the diff, and a recipe whose change looks routine but is malicious
within the same site is not detectable. There is no signature checking. A running daemon (and MCP
bridge) needs a restart to see applied recipes. A recipe that was valid when applied can become
invalid after an upgrade and stop `serve` from starting; the error names the file and `recipes
remove NAME` fixes it. The default source is a private repository until it is made public, so
others cannot pull from it yet. Linux and CI are not verified.
