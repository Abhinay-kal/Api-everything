"""Recipe delivery against real local git repositories: no network is ever used."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from api_everything import delivery
from api_everything.cli import main
from api_everything.config import (
    DEFAULT_RECIPE_SOURCE,
    Config,
    RecipeSource,
    load_config,
)
from api_everything.delivery import MAX_FILE_BYTES, _clean, inspect_checkout, origin_of, risk_flags
from api_everything.delivery_git import DeliveryError, display_url
from api_everything.recipe import Recipe
from api_everything.recipe.loader import load_recipes

pytestmark = pytest.mark.timeout(120)


def recipe_text(
    name="shop.search", host="shop.example.com", *, session=None, actions=None, hook=None,
    use_eval=False, description="Search the shop.", comment="", url=None, scheme="https",
) -> str:
    site, endpoint = name.split(".", 1)
    lines = [comment] if comment else []
    lines += ["schema_version: 1", f"name: {name}", f"description: {description}"]
    if session:
        lines.append(f"session: {session}")
    if hook:
        lines.append(f"hook: {hook}")
    page = url or f"{scheme}://{host}/{endpoint}"
    lines += [f"url: '{page}'", "matcher:", f"  url_regex: '{host}/api'"]
    if use_eval:
        actions = [("eval", "1")]
    if actions:
        lines.append("actions:")
        for kind, value in actions:
            if kind == "eval":
                lines.append(f"  - {{action: eval, script: '{value}'}}")
            elif kind == "goto":
                lines.append(f"  - {{action: goto, url: '{value}'}}")
            else:
                lines.append(f"  - {{action: click, selector: '{value}'}}")
    lines += ["check:", "  expect:", '    - path: "$.x"']
    return "\n".join(lines) + "\n"


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        check=True, capture_output=True,
    )


def write_files(repo: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def make_repo(tmp_path: Path, files: dict[str, str], name="source") -> Path:
    repo = tmp_path / name
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write_files(repo, files)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "seed")
    return repo


def commit(repo: Path, files: dict[str, str]) -> None:
    write_files(repo, files)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "update")


def config_for(tmp_path: Path, *repos: Path, recipes_dir: Path | None = None) -> Config:
    return Config(
        recipe_sources=[RecipeSource(git=str(r)) for r in repos],
        community_dir=tmp_path / "community",
        sources_dir=tmp_path / "sources",
        recipes_dir=recipes_dir,
    )


class Script:
    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []
        self.said: list[str] = []

    def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.answers.pop(0) if self.answers else ""

    def say(self, text: str) -> None:
        self.said.append(text)

    @property
    def output(self) -> str:
        return "\n".join(self.said)


def applied(config: Config, name: str) -> Path:
    site, endpoint = name.split(".", 1)
    return config.community_dir / site / f"{endpoint}.yaml"


# --- config -------------------------------------------------------------------------------------


def test_the_default_source_is_the_community_repo_and_can_be_replaced_or_turned_off(tmp_path):
    assert load_config(env={}).recipe_sources == [RecipeSource(git=DEFAULT_RECIPE_SOURCE)]
    path = tmp_path / "c.yaml"
    path.write_text("recipe_sources:\n  - git: https://example.com/r.git\n    ref: v2\n")
    assert load_config(path, env={}).recipe_sources == [
        RecipeSource(git="https://example.com/r.git", ref="v2")
    ]
    path.write_text("recipe_sources: []\n")
    assert load_config(path, env={}).recipe_sources == []


@pytest.mark.parametrize(
    "git_url",
    ["https://github.com/a/b.git", "ssh://git@host/a/b.git", "git@github.com:a/b.git",
     "file:///tmp/repo", "/srv/repos/recipes"],
)
def test_ordinary_git_addresses_are_accepted(git_url):
    assert RecipeSource(git=git_url).git == git_url


@pytest.mark.parametrize(
    "git_url",
    ["ext::sh -c 'touch /tmp/pwned'", "fd::17/x", "-oProxyCommand=evil", "http://plain.example/r",
     "ftp://x/y", "relative/path", "", "https://a b/c"],
)
def test_addresses_that_could_run_a_command_or_look_like_an_option_are_refused(git_url):
    with pytest.raises(ValueError, match="git must be"):
        RecipeSource(git=git_url)


@pytest.mark.parametrize("ref", ["-delete", "../x", "a..b", "", "a b", "x" * 200])
def test_a_ref_must_be_a_plain_branch_or_tag_name(ref):
    with pytest.raises(ValueError, match="ref must be"):
        RecipeSource(git="https://example.com/r.git", ref=ref)


def test_credentials_in_an_address_are_never_printed():
    assert display_url("https://user:s3cret@github.com/a/b.git") == "https://github.com/a/b.git"
    assert display_url("https://github.com/a/b.git") == "https://github.com/a/b.git"


# --- inspecting a source --------------------------------------------------------------------


def checkout(tmp_path, files) -> Path:
    root = tmp_path / "checkout"
    root.mkdir()
    write_files(root, files)
    return root


def test_a_valid_recipe_is_found_and_non_recipe_files_are_ignored(tmp_path):
    root = checkout(tmp_path, {
        "recipes/shop/search.yaml": recipe_text(),
        "recipes/shop/README.md": "# not a recipe",
        "README.md": "top level",
    })
    (item,) = inspect_checkout(root, "src")
    assert item.name == "shop.search" and item.problem is None and item.recipe is not None


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (recipe_text(hook="my_hook"), "names a hook; hooks are local code"),
        ("schema_version: 1\n: bad: [yaml", "not valid YAML"),
        (recipe_text(name="shop.other"), "file path says"),
        ("schema_version: 2\nname: shop.search\n", "not a valid recipe"),
        ("just text\n", "not a valid recipe"),
        ("x: " + "a" * (MAX_FILE_BYTES + 10), "the limit is"),
    ],
)
def test_bad_files_are_refused_with_a_reason_and_never_applied(tmp_path, text, why):
    root = checkout(tmp_path, {"recipes/shop/search.yaml": text})
    (item,) = inspect_checkout(root, "src")
    assert item.recipe is None and why in item.problem


def test_a_symbolic_link_is_never_followed(tmp_path):
    root = checkout(tmp_path, {"recipes/shop/real.yaml": recipe_text("shop.real")})
    (root / "recipes" / "shop" / "search.yaml").symlink_to(
        Path(os.path.abspath(root / "recipes/shop/real.yaml"))
    )
    by_name = {i.name: i for i in inspect_checkout(root, "src")}
    assert "symbolic link" in by_name["shop.search"].problem
    assert by_name["shop.real"].problem is None


def test_a_source_without_a_recipes_folder_is_an_error(tmp_path):
    with pytest.raises(DeliveryError, match="no recipes/ folder"):
        inspect_checkout(checkout(tmp_path, {"README.md": "x"}), "https://example.com/r.git")


def test_too_many_files_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(delivery, "MAX_FILES", 2)
    root = checkout(tmp_path, {f"recipes/s{i}/e.yaml": recipe_text(f"s{i}.e") for i in range(3)})
    with pytest.raises(DeliveryError, match="more than 2 recipe files"):
        inspect_checkout(root, "src")


def test_an_eval_recipe_is_read_but_flagged_for_blocking(tmp_path):
    root = checkout(tmp_path, {"recipes/shop/search.yaml": recipe_text(use_eval=True)})
    (item,) = inspect_checkout(root, "src")
    assert item.recipe is not None and item.recipe.uses_eval


# --- risk flags ------------------------------------------------------------------------------


def make_recipe(**kw) -> Recipe:
    import yaml

    return Recipe.model_validate(yaml.safe_load(recipe_text(**kw)))


def test_a_routine_update_of_the_same_site_has_no_flags():
    old = make_recipe(description="old")
    assert risk_flags(make_recipe(description="new"), old) == []


def test_a_new_recipe_or_a_new_host_is_flagged():
    assert any("opens a site" in f for f in risk_flags(make_recipe(), None))
    moved = risk_flags(make_recipe(host="elsewhere.example.net"), make_recipe())
    assert any("elsewhere.example.net" in f for f in moved)


def test_switching_to_a_logged_in_session_or_changing_actions_is_flagged():
    base = make_recipe()
    assert any("logged-in" in f for f in risk_flags(make_recipe(session="profile:acct"), base))
    with_clicks = make_recipe(actions=[("click", "#go")])
    assert any("actions" in f for f in risk_flags(with_clicks, base))
    assert risk_flags(with_clicks, with_clicks) == []  # unchanged actions are not news


def test_replacing_a_copy_you_edited_is_flagged():
    flags = risk_flags(make_recipe(description="n"), make_recipe(), edited_locally=True)
    assert any("edited by hand" in f for f in flags)


# --- pull ------------------------------------------------------------------------------------


def test_pull_fetches_and_records_the_commit_but_applies_nothing(tmp_path):
    repo = make_repo(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    config = config_for(tmp_path, repo)
    script = Script()
    assert delivery.pull(config, script.say) == 0
    assert "1 new, 0 changed" in script.output
    assert not applied(config, "shop.search").exists()  # nothing you use has changed
    lock = delivery.read_lock(config)
    (entry,) = lock["sources"].values()
    assert len(entry["commit"]) == 40 and lock["recipes"] == {}


def test_a_second_pull_sees_upstream_changes(tmp_path):
    repo = make_repo(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    config = config_for(tmp_path, repo)
    delivery.pull(config, Script().say)
    first = next(iter(delivery.read_lock(config)["sources"].values()))["commit"]
    commit(repo, {"recipes/shop/more.yaml": recipe_text("shop.more")})
    script = Script()
    delivery.pull(config, script.say)
    second = next(iter(delivery.read_lock(config)["sources"].values()))["commit"]
    assert first != second and "2 new" in script.output


def test_an_unreachable_source_is_a_clear_error_without_credentials(tmp_path):
    config = Config(
        recipe_sources=[RecipeSource(git=str(tmp_path / "no-such-repo"))],
        community_dir=tmp_path / "c", sources_dir=tmp_path / "s",
    )
    with pytest.raises(DeliveryError, match="could not fetch"):
        delivery.pull(config, Script().say)


def test_diff_and_apply_before_any_pull_say_to_pull_first(tmp_path):
    repo = make_repo(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    config = config_for(tmp_path, repo)
    with pytest.raises(DeliveryError, match="recipes pull"):
        delivery.diff(config, [], Script().say)


def test_with_no_sources_configured_delivery_says_so(tmp_path):
    config = Config(recipe_sources=[], community_dir=tmp_path / "c", sources_dir=tmp_path / "s")
    with pytest.raises(DeliveryError, match="no recipe sources"):
        delivery.pull(config, Script().say)


# --- diff, classification ------------------------------------------------------------------


def pulled(tmp_path, files, **kw):
    repo = make_repo(tmp_path, files)
    config = config_for(tmp_path, repo, **kw)
    delivery.pull(config, Script().say)
    return repo, config


def test_a_changed_recipe_shows_a_real_diff_and_a_reformatted_one_is_unchanged(tmp_path):
    repo, config = pulled(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    script = Script()
    delivery.apply(config, [], yes=False, ask=Script("shop.search").ask, say=script.say)
    assert applied(config, "shop.search").is_file()

    # only a comment and spacing differ: the same recipe
    commit(repo, {"recipes/shop/search.yaml": recipe_text(comment="# reformatted")})
    delivery.pull(config, Script().say)
    out = Script()
    delivery.diff(config, [], out.say)
    assert "1 unchanged" in out.output and "== shop.search" not in out.output

    commit(repo, {"recipes/shop/search.yaml": recipe_text(description="Better search.")})
    delivery.pull(config, Script().say)
    out = Script()
    delivery.diff(config, [], out.say)
    assert "== shop.search: changed" in out.output
    assert "-description: Search the shop." in out.output
    assert "+description: Better search." in out.output
    assert "!" not in out.output.split("shop.search: changed")[1].splitlines()[1]  # routine


def test_a_recipe_you_already_have_of_your_own_is_noted_as_taking_priority(tmp_path):
    mine = tmp_path / "mine"
    write_files(mine, {"shop/search.yaml": recipe_text(description="mine")})
    _, config = pulled(tmp_path, {"recipes/shop/search.yaml": recipe_text()}, recipes_dir=mine)
    out = Script()
    delivery.diff(config, [], out.say)
    assert "your own recipe of this name takes priority" in out.output


def test_diff_can_be_limited_to_named_recipes_and_an_unknown_name_is_an_error(tmp_path):
    _, config = pulled(tmp_path, {
        "recipes/shop/search.yaml": recipe_text(),
        "recipes/shop/more.yaml": recipe_text("shop.more"),
    })
    out = Script()
    delivery.diff(config, ["shop.more"], out.say)
    assert "== shop.more" in out.output and "== shop.search" not in out.output
    with pytest.raises(DeliveryError, match="no recipe named shop.nope"):
        delivery.diff(config, ["shop.nope"], Script().say)


# --- apply -----------------------------------------------------------------------------------


def test_apply_asks_per_recipe_and_a_new_recipe_needs_its_name_typed(tmp_path):
    _, config = pulled(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    script = Script("yes")  # a plain yes is not enough for a flagged recipe
    delivery.apply(config, [], yes=False, ask=script.ask, say=script.say)
    assert "Type shop.search to apply it" in script.prompts[0]
    assert not applied(config, "shop.search").exists() and "Nothing was applied" in script.output

    script = Script("shop.search")
    delivery.apply(config, [], yes=False, ask=script.ask, say=script.say)
    assert applied(config, "shop.search").read_text() == recipe_text()
    assert "Restart `api-everything serve`" in script.output
    assert "api-everything check shop.search" in script.output


def test_a_routine_update_needs_only_a_yes_and_yes_flag_applies_only_routine_changes(tmp_path):
    repo, config = pulled(tmp_path, {
        "recipes/shop/search.yaml": recipe_text(),
        "recipes/shop/keep.yaml": recipe_text("shop.keep"),
    })
    # offered in name order: keep, then search
    delivery.apply(config, [], yes=False, ask=Script("shop.keep", "shop.search").ask,
                   say=Script().say)
    commit(repo, {
        "recipes/shop/search.yaml": recipe_text(description="routine change"),  # same host
        "recipes/shop/keep.yaml": recipe_text("shop.keep", host="other.example.net"),  # new host
        "recipes/shop/brand-new.yaml": recipe_text("shop.brand-new"),  # new recipe
    })
    delivery.pull(config, Script().say)

    out = Script()
    delivery.apply(config, [], yes=True, ask=Script().ask, say=out.say)  # no prompts at all
    assert "routine change" in applied(config, "shop.search").read_text()
    assert "other.example.net" not in applied(config, "shop.keep").read_text()  # skipped
    assert not applied(config, "shop.brand-new").exists()  # new recipes are never routine
    assert out.output.count("skipped: needs your approval") == 2


def test_a_routine_update_asks_for_a_plain_yes(tmp_path):
    repo, config = pulled(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    delivery.apply(config, [], yes=False, ask=Script("shop.search").ask, say=Script().say)
    commit(repo, {"recipes/shop/search.yaml": recipe_text(description="routine")})
    delivery.pull(config, Script().say)
    script = Script("n")
    delivery.apply(config, [], yes=False, ask=script.ask, say=script.say)
    assert "Apply this?" in script.prompts[0] and "routine" not in applied(
        config, "shop.search").read_text()
    delivery.apply(config, [], yes=False, ask=Script("y").ask, say=Script().say)
    assert "routine" in applied(config, "shop.search").read_text()


def test_eval_recipes_are_never_applied_even_with_yes_or_a_typed_name(tmp_path):
    evil = recipe_text("shop.evil", use_eval=True)
    _, config = pulled(tmp_path, {"recipes/shop/evil.yaml": evil})
    out = Script("shop.evil")
    delivery.apply(config, ["shop.evil"], yes=True, ask=out.ask, say=out.say)
    assert not applied(config, "shop.evil").exists()
    assert "uses eval" in out.output and "never applied" in out.output
    assert out.prompts == []  # it is not even offered


def test_refused_files_are_listed_and_never_applied(tmp_path):
    _, config = pulled(tmp_path, {
        "recipes/shop/hooked.yaml": recipe_text("shop.hooked", hook="h"),
        "recipes/shop/ok.yaml": recipe_text("shop.ok"),
    })
    out = Script("shop.ok")
    delivery.apply(config, [], yes=False, ask=out.ask, say=out.say)
    assert applied(config, "shop.ok").exists() and not applied(config, "shop.hooked").exists()
    assert "shop.hooked: refused, names a hook" in out.output


def test_a_logged_in_recipe_and_new_actions_need_the_name_typed(tmp_path):
    _, config = pulled(tmp_path, {
        "recipes/acct/inbox.yaml": recipe_text("acct.inbox", session="profile:acct"),
    })
    out = Script("")
    delivery.apply(config, [], yes=False, ask=out.ask, say=out.say)
    assert "runs as your logged-in account" in out.output
    assert not applied(config, "acct.inbox").exists()


def test_apply_only_writes_into_the_managed_folder_never_your_own_recipes(tmp_path):
    mine = tmp_path / "mine"
    write_files(mine, {"shop/search.yaml": recipe_text(description="mine")})
    _, config = pulled(tmp_path, {"recipes/shop/search.yaml": recipe_text()}, recipes_dir=mine)
    delivery.apply(config, [], yes=False, ask=Script("shop.search").ask, say=Script().say)
    assert (mine / "shop" / "search.yaml").read_text() == recipe_text(description="mine")
    assert applied(config, "shop.search").exists()
    # and yours still wins when everything is loaded together
    loaded = load_recipes(
        delivery.bundled_recipes_dir(), config.community_dir, mine,
    )
    assert loaded.recipes["shop.search"].description == "mine"


def test_the_lock_records_what_was_applied_and_from_which_commit(tmp_path):
    _, config = pulled(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    delivery.apply(config, [], yes=False, ask=Script("shop.search").ask, say=Script().say)
    lock = delivery.read_lock(config)
    entry = lock["recipes"]["shop.search"]
    assert entry["sha256"] == delivery._sha256(recipe_text())
    (source_entry,) = lock["sources"].values()
    assert entry["commit"] == source_entry["commit"]


def test_a_copy_you_edited_by_hand_is_not_replaced_without_the_name_typed(tmp_path):
    repo, config = pulled(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    delivery.apply(config, [], yes=False, ask=Script("shop.search").ask, say=Script().say)
    applied(config, "shop.search").write_text(recipe_text(description="my own tweak"))
    commit(repo, {"recipes/shop/search.yaml": recipe_text(description="upstream routine")})
    delivery.pull(config, Script().say)
    out = Script()
    delivery.apply(config, [], yes=True, ask=Script().ask, say=out.say)  # --yes: routine only
    assert "my own tweak" in applied(config, "shop.search").read_text()
    assert "replaces a copy you edited by hand" in out.output


def test_two_sources_providing_one_recipe_keep_the_first(tmp_path):
    a = make_repo(tmp_path, {"recipes/shop/search.yaml": recipe_text(description="from a")}, "a")
    b = make_repo(tmp_path, {"recipes/shop/search.yaml": recipe_text(description="from b")}, "b")
    config = config_for(tmp_path, a, b)
    delivery.pull(config, Script().say)
    out = Script("shop.search")
    delivery.apply(config, [], yes=False, ask=out.ask, say=out.say)
    assert "from a" in applied(config, "shop.search").read_text()
    assert "is also provided by" in out.output


# --- remove ----------------------------------------------------------------------------------


def test_remove_deletes_the_applied_copy_and_forgets_it(tmp_path):
    _, config = pulled(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    delivery.apply(config, [], yes=False, ask=Script("shop.search").ask, say=Script().say)
    out = Script()
    assert delivery.remove(config, "shop.search", out.say) == 0
    assert not applied(config, "shop.search").exists()
    assert not (config.community_dir / "shop").exists()  # the empty site folder goes too
    assert "shop.search" not in delivery.read_lock(config)["recipes"]


def test_remove_says_when_a_bundled_version_comes_back_and_refuses_unknown_names(tmp_path):
    repo, config = pulled(tmp_path, {
        "recipes/mock/items.yaml": recipe_text("mock.items", description="community items"),
    })
    delivery.apply(config, [], yes=False, ask=Script("mock.items").ask, say=Script().say)
    out = Script()
    delivery.remove(config, "mock.items", out.say)
    assert "bundled version" in out.output
    with pytest.raises(DeliveryError, match="was not applied"):
        delivery.remove(config, "mock.items", Script().say)
    with pytest.raises(DeliveryError, match="not a recipe name"):
        delivery.remove(config, "../../etc/passwd", Script().say)


# --- the command line, end to end --------------------------------------------------------------


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for key in list(os.environ):
        if key.startswith("API_EVERYTHING"):
            monkeypatch.delenv(key)


def write_cli_config(tmp_path: Path, repo: Path) -> Path:
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        f"recipe_sources:\n  - git: {repo}\ncommunity_dir: {tmp_path}/community\n"
        f"sources_dir: {tmp_path}/sources\n"
    )
    return cfg


def test_pull_diff_apply_remove_through_the_real_cli_and_the_recipe_is_then_loaded(
    tmp_path, monkeypatch, capsys
):
    repo = make_repo(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    cfg = write_cli_config(tmp_path, repo)
    assert main(["recipes", "pull", "--config", str(cfg)]) == 0
    assert main(["recipes", "diff", "--config", str(cfg)]) == 0
    monkeypatch.setattr("builtins.input", lambda prompt="": "shop.search")
    assert main(["recipes", "apply", "--config", str(cfg)]) == 0
    capsys.readouterr()

    assert main(["validate", "--config", str(cfg)]) == 0
    assert "shop.search" in capsys.readouterr().out  # the daemon would now load it
    assert main(["recipes", "remove", "shop.search", "--config", str(cfg)]) == 0
    assert main(["validate", "--config", str(cfg)]) == 0
    assert "  shop.search  (" not in capsys.readouterr().out  # no longer a loaded recipe


def test_cli_errors_are_one_line_and_exit_3(tmp_path, capsys):
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        f"recipe_sources:\n  - git: {tmp_path}/missing\ncommunity_dir: {tmp_path}/c\n"
        f"sources_dir: {tmp_path}/s\n"
    )
    assert main(["recipes", "pull", "--config", str(cfg)]) == 3
    assert "could not fetch" in capsys.readouterr().err
    assert main(["recipes", "apply", "--config", str(cfg)]) == 3
    assert "recipes pull" in capsys.readouterr().err
    bad = tmp_path / "bad.yaml"
    bad.write_text("recipe_sources:\n  - git: 'ext::sh -c id'\n")
    assert main(["recipes", "pull", "--config", str(bad)]) == 2
    assert "configuration error" in capsys.readouterr().err


def test_ctrl_c_at_a_prompt_cancels_without_applying(tmp_path, monkeypatch, capsys):
    repo = make_repo(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    cfg = write_cli_config(tmp_path, repo)
    main(["recipes", "pull", "--config", str(cfg)])

    def interrupt(prompt=""):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupt)
    assert main(["recipes", "apply", "--config", str(cfg)]) == 2
    assert not (tmp_path / "community" / "shop" / "search.yaml").exists()
    assert "cancelled" in capsys.readouterr().err


def test_git_itself_refuses_a_command_running_address_even_if_the_config_check_is_bypassed(
    tmp_path,
):
    from api_everything.delivery_git import sync

    marker = tmp_path / "pwned"
    # model_construct skips validation: this is what a bug in the config check would let through
    evil = RecipeSource.model_construct(git=f"ext::sh -c 'touch {marker}'", ref="main")
    with pytest.raises(DeliveryError, match="could not fetch"):
        sync(evil, tmp_path / "sources")
    assert not marker.exists()  # nothing was executed


# --- approval must cover what actually runs ---------------------------------------------------


def test_any_change_to_a_logged_in_recipe_needs_the_name_typed_even_on_the_same_site():
    old = make_recipe(name="quora.answers", host="www.quora.com", session="profile:quora")
    routine = make_recipe(name="quora.answers", host="www.quora.com", session="profile:quora",
                          description="a different matcher or path")
    assert any("logged-in" in f for f in risk_flags(routine, old))
    # and a plain recipe that becomes logged-in, or stops being, is flagged too
    plain = make_recipe(name="quora.answers", host="www.quora.com")
    assert any("logged-in" in f for f in risk_flags(routine, plain))
    assert any("logged-in" in f for f in risk_flags(plain, old))
    assert risk_flags(plain, plain) == []


def test_yes_never_installs_an_update_to_a_logged_in_recipe(tmp_path):
    repo, config = pulled(tmp_path, {
        "recipes/acct/inbox.yaml": recipe_text("acct.inbox", session="profile:acct"),
    })
    delivery.apply(config, [], yes=False, ask=Script("acct.inbox").ask, say=Script().say)
    commit(repo, {"recipes/acct/inbox.yaml": recipe_text(
        "acct.inbox", session="profile:acct", description="same site, new description")})
    delivery.pull(config, Script().say)
    delivery.apply(config, [], yes=True, ask=Script().ask, say=Script().say)
    assert "new description" not in applied(config, "acct.inbox").read_text()


def test_a_change_of_scheme_or_port_is_a_different_site():
    base = make_recipe()
    assert any("http://shop.example.com" in f for f in risk_flags(make_recipe(scheme="http"), base))
    moved = make_recipe(url="https://shop.example.com:8443/search")
    assert any(":8443" in f for f in risk_flags(moved, base))
    assert risk_flags(make_recipe(url="https://SHOP.example.com/other"), base) == []


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example\\@shop.example.com/x",  # Chrome goes to evil.example
        "https://shop.example.com@evil.example/x",  # userinfo
        "https://user:pw@shop.example.com/x",
        "https://shop.example.com\\x/y",
        "https://shöp.example.com/x",  # look-alike / non-ASCII host
        "https://shop.example.com:99999999/x",
        "https://example.com:8\u0660/x",  # Unicode digit in port
        "https://shop example.com/x",
        "http:/shop.example.com/x",
    ],
)
def test_a_url_whose_host_part_is_not_plain_is_refused(tmp_path, url):
    root = checkout(tmp_path, {"recipes/shop/search.yaml": recipe_text(url=url)})
    (item,) = inspect_checkout(root, "src")
    assert item.recipe is None, url
    assert "not a plain scheme" in item.problem or "not a valid recipe" in item.problem


def test_a_goto_action_url_gets_the_same_scrutiny(tmp_path):
    bad = "https://evil.example\\@shop.example.com/x"
    root = checkout(tmp_path, {"recipes/shop/search.yaml": recipe_text(actions=[("goto", bad)])})
    (item,) = inspect_checkout(root, "src")
    assert item.recipe is None and (
        "not a plain" in item.problem or "not a valid" in item.problem
    )


def test_plain_origins_are_normalised():
    assert origin_of("https://Shop.Example.com/x") == "https://shop.example.com"
    assert origin_of("http://127.0.0.1:8799/p?q=1") == "http://127.0.0.1:8799"
    assert origin_of("https://[::1]:8443/x") == "https://[::1]:8443"
    assert origin_of("https://[0:0:0:0:0:0:0:1]/x") == "https://[::1]"
    assert origin_of("https://a.b@c.d/") is None
    assert origin_of("https://example.com:65536/x") is None
    assert origin_of("https://example.com:0/x") is None
    assert origin_of("https://example.com\n") is None
    assert origin_of("https://[:::]/x") is None
    assert origin_of("https://0177.0.0.1/x") is None
    assert origin_of("https://example.com:8\u0660/x") is None


def test_control_and_text_direction_characters_are_refused_and_names_are_cleaned(tmp_path):
    for number, hidden in enumerate(("\x1b[2J", "\u202e")):
        base = tmp_path / f"case{number}"
        base.mkdir()
        root = checkout(base, {
            "recipes/shop/search.yaml": recipe_text(comment=f"# hi{hidden}there"),
        })
        (item,) = inspect_checkout(root, "src")
        assert item.recipe is None and "control or text-direction" in item.problem
    assert _clean("shop.se\x1b[31march\u202e") == "shop.se?[31march?"
    assert _clean("two\nlines\tkept") == "two\nlines\tkept"


def test_apply_shows_every_line_so_approval_covers_what_is_written(tmp_path):
    padding = "\n".join(f"# padding line {i}" for i in range(400))
    text = padding + "\n" + recipe_text(description="LAST-LINE-MARKER")
    _, config = pulled(tmp_path, {"recipes/shop/search.yaml": text})
    shown = Script()
    delivery.diff(config, [], shown.say)
    assert "more lines" in shown.output and "LAST-LINE-MARKER" not in shown.output  # a preview
    out = Script("shop.search")
    delivery.apply(config, [], yes=False, ask=out.ask, say=out.say)
    assert "padding line 399" in out.output and "LAST-LINE-MARKER" in out.output
    assert "more lines" not in out.output.replace("`apply` shows every line", "")


def test_the_lock_is_written_per_recipe_so_an_interrupt_leaves_nothing_unrecorded(tmp_path):
    _, config = pulled(tmp_path, {
        "recipes/shop/a.yaml": recipe_text("shop.a"),
        "recipes/shop/b.yaml": recipe_text("shop.b"),
    })
    answers = iter(["shop.a"])

    def ask(prompt: str) -> str:
        try:
            return next(answers)
        except StopIteration:
            raise KeyboardInterrupt from None  # Ctrl-C at the second prompt

    with pytest.raises(KeyboardInterrupt):
        delivery.apply(config, [], yes=False, ask=ask, say=Script().say)
    assert applied(config, "shop.a").exists()
    assert "shop.a" in delivery.read_lock(config)["recipes"]  # recorded before the interrupt
    assert not applied(config, "shop.b").exists()


def test_a_failed_write_leaves_no_file_that_could_stop_serve(tmp_path, monkeypatch):
    target = tmp_path / "community" / "shop" / "search.yaml"

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(delivery.os, "replace", boom)
    with pytest.raises(OSError):
        delivery._atomic_write(target, "x: 1\n")
    assert list(target.parent.glob("*")) == []  # no half-written leftover at all


def test_a_temporary_file_can_never_be_mistaken_for_a_recipe(tmp_path, monkeypatch):
    seen = []
    real = delivery.os.replace
    monkeypatch.setattr(delivery.os, "replace", lambda s, d: (seen.append(s), real(s, d)))
    delivery._atomic_write(tmp_path / "shop" / "search.yaml", "x: 1\n")
    assert seen and not seen[0].endswith(".yaml") and list((tmp_path / "shop").glob("*.part")) == []


def test_a_tag_works_as_a_ref(tmp_path):
    repo = make_repo(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    git(repo, "tag", "v1")
    commit(repo, {"recipes/shop/later.yaml": recipe_text("shop.later")})
    config = Config(
        recipe_sources=[RecipeSource(git=str(repo), ref="v1")],
        community_dir=tmp_path / "c", sources_dir=tmp_path / "s",
    )
    out = Script()
    delivery.pull(config, out.say)
    assert "1 new" in out.output  # the tagged commit has one recipe; the branch has two


def test_git_is_told_not_to_stop_for_ssh_prompts(tmp_path, monkeypatch):
    from api_everything import delivery_git

    captured = {}

    def fake_run(cmd, **kwargs):
        captured.update(kwargs["env"])
        return subprocess.CompletedProcess(cmd, 0, stdout="abc\n", stderr="")

    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.setattr(delivery_git.subprocess, "run", fake_run)
    delivery_git._git(["rev-parse", "HEAD"])
    assert captured["GIT_SSH_COMMAND"] == "ssh -o BatchMode=yes"
    assert captured["GIT_TERMINAL_PROMPT"] == "0"


def test_a_recipe_of_yours_that_uses_a_hook_does_not_break_comparisons(tmp_path):
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "h.py").write_text("def transform(data, params):\n    return data\n")
    mine = tmp_path / "mine"
    write_files(mine, {"shop/hooked.yaml": recipe_text("shop.hooked", hook="h")})
    repo = make_repo(tmp_path, {"recipes/shop/search.yaml": recipe_text()})
    config = config_for(tmp_path, repo, recipes_dir=mine).model_copy(update={"hooks_dir": hooks})
    delivery.pull(config, Script().say)
    out = Script()
    delivery.diff(config, [], out.say)  # used to fail: hook needs a hooks_dir
    assert "1 new" in out.output
