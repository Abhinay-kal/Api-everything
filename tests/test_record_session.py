"""Record mode end to end: a real browser records the mock site and the recipe works."""

from __future__ import annotations

import asyncio
import os
import socket

import pytest

from api_everything.check import check_recipes
from api_everything.chrome_cmd import cdp_answering, find_chrome, start_chrome
from api_everything.config import Config, RateLimitConfig
from api_everything.driver import ChromeDriver
from api_everything.engine import run_recipe
from api_everything.login import profile_lock_pid
from api_everything.mock_site.app import ITEMS
from api_everything.recipe.loader import load_recipes
from api_everything.record_session import RecordOptions, run_record

pytestmark = pytest.mark.timeout(180)

FAST = RateLimitConfig(rate_per_second=100_000, burst=100_000, max_wait_seconds=0)


class Script:
    """Stands in for the person: scripted answers, and everything the tool said."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []
        self.said: list[str] = []

    async def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.answers.pop(0) if self.answers else ""

    def say(self, text: str) -> None:
        self.said.append(text)

    @property
    def output(self) -> str:
        return "\n".join(self.said)


async def wait_a_moment(page) -> None:
    await asyncio.sleep(1.0)  # the page makes its API call on load


def headless():
    return ChromeDriver(headless=True)


async def record(config, options, script, **kwargs):
    result = await run_record(
        config, options, ask=script.ask, say=script.say,
        watch_driver=kwargs.pop("watch_driver", headless),
        verify_driver=kwargs.pop("verify_driver", headless), **kwargs,
    )
    if result.code == 3 and not os.environ.get("CI"):  # the browser is missing: a skip locally
        pytest.skip(f"real Chrome is not available: {script.output}")
    return result  # any other failure, including a crash, is a real failure


def options(tmp_path, url, **kwargs) -> RecordOptions:
    return RecordOptions(url=url, recipes_dir=tmp_path / "recipes", **kwargs)


async def test_a_recording_becomes_a_verified_recipe_that_then_passes_its_own_check(
    mock_site, tmp_path
):
    config = Config(rate_limit=FAST)
    script = Script()
    result = await record(
        config, options(tmp_path, f"{mock_site}/page#/api/items?q=Item", match="/api/items"),
        script, browse=wait_a_moment,
    )
    assert result.code == 0, script.output
    assert result.path == tmp_path / "recipes" / "local" / "items.yaml"

    # The tool listed structure only: key names and types, never an item's text.
    assert "/api/items" in script.output and "items: list" in script.output
    written = result.path.read_text()
    for item in ITEMS:
        for value in (str(v) for v in item.values() if len(str(v)) > 3):
            assert value not in script.output and value not in written

    # The file is an ordinary recipe: the real loader accepts it, and `check` passes.
    loaded = load_recipes(tmp_path / "recipes")
    (recipe,) = loaded.recipes.values()
    assert recipe.status == "stable" and recipe.session == "none"
    async with ChromeDriver(headless=True) as driver:
        async def run(r):
            return await run_recipe(driver, r, r.check.params, limits=config.limits,
                                    deadline_seconds=30)
        (checked,) = await check_recipes([recipe], run)
    assert checked.ok, checked.detail


async def test_parameters_from_the_page_url_are_templated_and_still_replay(mock_site, tmp_path):
    config = Config(rate_limit=FAST)
    script = Script()
    page = f"{mock_site}/page?topic=item#/api/items?q=Item"
    result = await record(
        config, options(tmp_path, page, match="/api/items", params=["topic"], name="mock.found"),
        script, browse=wait_a_moment,
    )
    assert result.code == 0, script.output
    text = result.path.read_text()
    assert "topic={{topic}}" in text and "topic: item" in text
    assert result.path == tmp_path / "recipes" / "mock" / "found.yaml"
    (recipe,) = load_recipes(tmp_path / "recipes").recipes.values()
    assert set(recipe.params) == {"topic"} and recipe.check.params == {"topic": "item"}


async def test_the_person_can_choose_the_response_and_the_parameters_by_answering(
    mock_site, tmp_path
):
    script = Script("1", "topic")
    page = f"{mock_site}/page?topic=item#/api/items?q=Item"
    result = await record(Config(rate_limit=FAST), options(tmp_path, page, name="mock.asked"),
                          script, browse=wait_a_moment)
    assert result.code == 0, script.output
    assert any("data you want" in p for p in script.prompts)
    assert any("callers be able to change" in p and "topic" in p for p in script.prompts)
    assert "topic={{topic}}" in result.path.read_text()


async def test_a_page_that_needs_a_click_fails_the_replay_and_nothing_is_written(
    mock_site, tmp_path
):
    async def click_search(page) -> None:
        await page.fill("#q", "item")
        await page.click("#search")
        await asyncio.sleep(1.0)

    script = Script()
    result = await record(
        Config(rate_limit=FAST),
        options(
            tmp_path,
            f"{mock_site}/page-interactive",
            match="/api/items",
            name="mock.clicky",
            record_actions=False,
        ),
        script, browse=click_search,
    )
    assert result.code == 1
    assert "did not reproduce the capture" in script.output
    assert "Nothing was written" in script.output
    assert not (tmp_path / "recipes").exists()


async def test_a_page_that_needs_a_click_and_type_records_actions_and_passes_replay(
    mock_site, tmp_path
):
    async def click_search(page) -> None:
        await page.fill("#q", "item")
        await page.click("#search")
        await asyncio.sleep(1.0)

    script = Script()
    result = await record(
        Config(rate_limit=FAST),
        options(tmp_path, f"{mock_site}/page-interactive", match="/api/items", name="mock.clicky"),
        script, browse=click_search,
    )
    assert result.code == 0, script.output
    (recipe,) = load_recipes(tmp_path / "recipes").recipes.values()
    assert [a.action for a in recipe.actions] == ["type", "click"]


async def test_keep_unverified_saves_it_as_experimental_with_the_reason(mock_site, tmp_path):
    async def click_search(page) -> None:
        await page.click("#search")
        await asyncio.sleep(1.0)

    script = Script()
    result = await record(
        Config(rate_limit=FAST),
        options(
            tmp_path,
            f"{mock_site}/page-interactive",
            match="/api/items",
            name="mock.clicky",
            keep_unverified=True,
            record_actions=False,
        ),
        script, browse=click_search,
    )
    assert result.code == 0, script.output
    text = result.path.read_text()
    assert "# NOT VERIFIED:" in text and "status: experimental" in text
    (recipe,) = load_recipes(tmp_path / "recipes").recipes.values()
    assert recipe.status == "experimental"
    assert "experimental (not verified)" in script.output


async def test_a_page_with_no_json_says_what_to_try(mock_site, tmp_path):
    script = Script()
    result = await record(
        Config(rate_limit=FAST), options(tmp_path, f"{mock_site}/page-empty"),
        script, browse=wait_a_moment,
    )
    assert result.code == 2
    assert "no JSON responses were seen" in script.output and "click or typing" in script.output


async def test_an_existing_recipe_is_not_overwritten_without_force(mock_site, tmp_path):
    config = Config(rate_limit=FAST)
    page = f"{mock_site}/page#/api/items?q=Item"
    first = await record(config, options(tmp_path, page, match="/api/items", name="mock.same"),
                         Script(), browse=wait_a_moment)
    assert first.code == 0
    before = first.path.read_text()
    script = Script()
    again = await record(config, options(tmp_path, page, match="/api/items", name="mock.same"),
                         script, browse=wait_a_moment)
    assert again.code == 2 and "already exists" in script.output and "--force" in script.output
    forced = await record(
        config, options(tmp_path, page, match="/api/items", name="mock.same", force=True),
        Script(), browse=wait_a_moment,
    )
    assert forced.code == 0 and forced.path.read_text() == before  # deterministic re-record


async def test_the_same_recording_twice_gives_byte_identical_files(mock_site, tmp_path):
    texts = []
    for run in ("a", "b"):
        result = await record(
            Config(rate_limit=FAST),
            options(tmp_path / run, f"{mock_site}/page#/api/items?q=Item",
                    match="/api/items", name="mock.same"),
            Script(), browse=wait_a_moment,
        )
        assert result.code == 0
        texts.append(result.path.read_text())
    assert texts[0] == texts[1]


async def test_bad_choices_and_missing_folders_are_explained_not_crashes(mock_site, tmp_path):
    config = Config(rate_limit=FAST)
    page = f"{mock_site}/page#/api/items?q=Item"
    script = Script()
    out_of_range = await record(config, options(tmp_path, page, pick=9), script,
                                browse=wait_a_moment)
    assert out_of_range.code == 2 and "--pick must be between 1 and" in script.output

    script = Script()
    no_folder = await record(config, RecordOptions(url=page, recipes_dir=None), script)
    assert no_folder.code == 2 and "no recipes folder" in script.output

    script = Script()
    bad_param = await record(config, options(tmp_path, page, match="/api/items", params=["zz"]),
                             script, browse=wait_a_moment)
    assert bad_param.code == 2 and "no query value named 'zz'" in script.output
    assert not (tmp_path / "recipes").exists()


async def test_profile_recording_needs_an_attach_profile_and_says_how(tmp_path):
    script = Script()
    result = await run_record(
        Config(), options(tmp_path, "https://example.com/", profile="acct"),
        ask=script.ask, say=script.say,
    )
    assert result.code == 2
    assert "api-everything chrome acct" in script.output and "attach:" in script.output


async def test_a_chrome_that_is_not_running_is_a_clear_browser_error(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = Config(profiles={"acct": {"attach": f"http://127.0.0.1:{port}"}})
    script = Script()
    result = await run_record(
        config, options(tmp_path, "https://example.com/", profile="acct"),
        ask=script.ask, say=script.say,
    )
    assert result.code == 3 and "api-everything chrome acct" in script.output


async def test_recording_in_an_attached_chrome_writes_a_profile_recipe(mock_site, tmp_path):
    if find_chrome() is None and not os.environ.get("CI"):
        pytest.skip("real Chrome is not available")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = Config(
        profiles_dir=tmp_path / "profiles", rate_limit=FAST,
        profiles={"demo": {"attach": f"http://127.0.0.1:{port}"}},
    )
    folder = await start_chrome(config, "demo", headless=True, say=lambda *_: None)
    try:
        assert await cdp_answering(f"http://127.0.0.1:{port}")
        script = Script()
        result = await run_record(
            config,
            options(tmp_path, f"{mock_site}/page#/api/items?q=Item", profile="demo",
                    match="/api/items", name="mock.mine"),
            ask=script.ask, say=script.say, browse=wait_a_moment,
        )
        assert result.code == 0, script.output
        (recipe,) = load_recipes(tmp_path / "recipes").recipes.values()
        assert recipe.session == "profile:demo"
        assert await cdp_answering(f"http://127.0.0.1:{port}")  # your Chrome is left running
    finally:
        import psutil

        pid = profile_lock_pid(folder)
        if pid is not None:
            proc = psutil.Process(pid)
            for child in proc.children(recursive=True):
                child.kill()
            proc.kill()


# --- a page that calls one path twice: "verified" must not be a false pass -------------------


async def wait_for_both_calls(page) -> None:
    await asyncio.sleep(1.0)


async def test_two_calls_to_one_path_are_two_rows_and_the_unreachable_one_is_not_verified(
    mock_site, tmp_path
):
    config = Config(rate_limit=FAST)
    page = f"{mock_site}/page-dual"

    # Picking the FIRST call: the recipe captures exactly that response, so it is verified.
    script = Script()
    good = await record(config, options(tmp_path, page, match="n=1", name="mock.first"),
                        script, browse=wait_for_both_calls)
    assert good.code == 0, script.output
    assert script.output.count("127.0.0.1/api/dual") == 2  # both calls were offered as rows
    assert "first: object" in script.output or "{data: object" in script.output

    # Picking the SECOND: a recipe cannot tell the calls apart by URL path, the replay captures
    # the first one, and that must be reported instead of labelled verified.
    script = Script()
    bad = await record(config, options(tmp_path, page, match="n=2", name="mock.second"),
                       script, browse=wait_for_both_calls)
    assert bad.code == 1, script.output
    assert "different response from the one you picked" in script.output
    assert not (tmp_path / "recipes" / "mock" / "second.yaml").exists()

    # --keep-unverified still writes it, visibly marked, with the reason.
    script = Script()
    kept = await record(
        config, options(tmp_path, page, match="n=2", name="mock.second", keep_unverified=True),
        script, browse=wait_for_both_calls,
    )
    assert kept.code == 0
    text = kept.path.read_text()
    assert "status: experimental" in text
    assert "# NOT VERIFIED: the replay captured a different" in text


# --- the prompt must not outlive Ctrl-C ------------------------------------------------------


def test_ctrl_c_at_a_prompt_ends_the_program_instead_of_waiting_for_enter():
    import signal
    import subprocess
    import sys
    import time

    code = (
        "import asyncio, sys\n"
        "from api_everything.record_session import ask_stdin\n"
        "print('ready', flush=True)\n"
        "asyncio.run(ask_stdin('press Enter: '))\n"
    )
    # A parent started as a background job passes "ignore SIGINT" to its children, and Python
    # then never installs its Ctrl-C handler: reset it so the test does not depend on how it ran.
    proc = subprocess.Popen(
        [sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True,
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    assert proc.stdout.readline().strip() == "ready"  # now blocked reading stdin
    time.sleep(0.5)
    proc.send_signal(signal.SIGINT)
    started = time.monotonic()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        pytest.fail("the program hung after Ctrl-C until Enter was pressed")
    assert proc.returncode != 0 and time.monotonic() - started < 5
