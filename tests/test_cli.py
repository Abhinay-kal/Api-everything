import pytest

from api_everything import __version__
from api_everything.cli import main

RECIPE = """\
schema_version: 1
name: {name}
url: "https://example.com/x"
matcher:
  url_regex: '/api'
check:
  expect:
    - path: "$.x"
"""


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """The user's own API_EVERYTHING_* variables must not leak into these tests."""
    import os

    for key in list(os.environ):
        if key.startswith("API_EVERYTHING"):
            monkeypatch.delenv(key)


def write_recipe(root, site, endpoint, text=RECIPE, **fmt):
    path = root / site / f"{endpoint}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.format(name=fmt.get("name", f"{site}.{endpoint}")))


def test_version_flag_prints_the_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_arguments_prints_help_and_succeeds(capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "api-everything" in out and "validate" in out


def test_validate_accepts_the_bundled_recipes(capsys):
    assert main(["validate"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("OK: ") and "mock.items" in out


def test_validate_includes_your_own_recipes_directory(tmp_path, capsys):
    write_recipe(tmp_path, "shop", "search")
    assert main(["validate", "--recipes-dir", str(tmp_path)]) == 0
    assert "shop.search" in capsys.readouterr().out


def test_validate_fails_with_every_problem_listed(tmp_path, capsys):
    write_recipe(tmp_path, "shop", "search", name="shop.wrong")
    write_recipe(tmp_path, "shop", "broken", text="schema_version: 1\nname: shop.broken\n")
    assert main(["validate", "--recipes-dir", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "problem(s) found" in err and "shop/search.yaml" in err and "shop/broken.yaml" in err


def test_validate_reports_a_bad_config_with_exit_code_2(tmp_path, capsys):
    config = tmp_path / "config.yaml"
    config.write_text("pool:\n  none_sise: 3\n")
    assert main(["validate", "--config", str(config)]) == 2
    assert "configuration error" in capsys.readouterr().err


def test_validate_follows_allow_eval_from_the_config(tmp_path, capsys):
    risky = RECIPE + "actions:\n  - action: eval\n    script: '1'\n"
    write_recipe(tmp_path / "recipes", "shop", "risky", text=risky)
    assert main(["validate", "--recipes-dir", str(tmp_path / "recipes")]) == 1
    assert "allow_eval" in capsys.readouterr().err

    config = tmp_path / "config.yaml"
    config.write_text("allow_eval: true\n")
    args = ["validate", "--config", str(config), "--recipes-dir", str(tmp_path / "recipes")]
    assert main(args) == 0
    assert "shop.risky [eval]" in capsys.readouterr().out


# --- serve, check, login ----------------------------------------------------------------


class FakePool:
    """Stands in for the real pool so `serve` can be tested without any browser."""

    fail_with = None
    stopped = False

    def __init__(self, config):
        FakePool.stopped = False

    async def start(self):
        if FakePool.fail_with:
            raise FakePool.fail_with

    async def stop(self):
        FakePool.stopped = True


def fake_serving(monkeypatch, seen=None):
    """Replace the pool and the uvicorn server; `seen` collects what serving was asked to do."""
    import api_everything.cli as cli

    FakePool.fail_with = None

    async def serve(app, config):
        if seen is not None:
            seen["host"], seen["port"] = config.server.host, config.server.port

    monkeypatch.setattr(cli, "Pool", FakePool)
    monkeypatch.setattr(cli, "serve_until_stopped", serve)


def test_serve_starts_the_pool_then_serves_on_the_configured_address(monkeypatch, capsys):
    seen = {}
    fake_serving(monkeypatch, seen)
    assert main(["serve"]) == 0
    assert seen == {"host": "127.0.0.1", "port": 8750}
    assert "listening on http://127.0.0.1:8750" in capsys.readouterr().out
    assert FakePool.stopped  # the browser is shut down when the server exits


def test_serve_docs_flag_enables_api_docs(monkeypatch, capsys):
    import api_everything.cli as cli

    seen = {}

    async def serve(app, config):
        seen["docs_url"] = app.docs_url
        seen["openapi_url"] = app.openapi_url

    monkeypatch.setattr(cli, "Pool", FakePool)
    monkeypatch.setattr(cli, "serve_until_stopped", serve)
    assert main(["serve", "--docs"]) == 0
    assert seen == {"docs_url": "/docs", "openapi_url": "/openapi.json"}
    assert "http://127.0.0.1:8750/docs" in capsys.readouterr().out


def test_serve_ui_flag_enables_playground_ui(monkeypatch, capsys):
    import api_everything.cli as cli

    seen = {}

    async def serve(app, config):
        seen["routes"] = [getattr(r, "path", None) for r in app.routes]

    monkeypatch.setattr(cli, "Pool", FakePool)
    monkeypatch.setattr(cli, "serve_until_stopped", serve)
    assert main(["serve", "--ui"]) == 0
    assert "/ui" in seen["routes"]
    assert "http://127.0.0.1:8750/ui" in capsys.readouterr().out


def test_the_uvicorn_server_is_built_with_the_access_log_off(monkeypatch):
    import asyncio

    import api_everything.cli as cli
    from api_everything.config import Config

    built = {}

    class FakeServer:
        def __init__(self, conf):
            built.update(host=conf.host, port=conf.port, access_log=conf.access_log,
                         log_level=conf.log_level)

        async def serve(self):
            pass

    monkeypatch.setattr(cli.uvicorn, "Server", FakeServer)
    asyncio.run(cli.serve_until_stopped(object(), Config()))
    # Uvicorn's access log prints query strings, which can hold personal search terms.
    assert built == {
        "host": "127.0.0.1", "port": 8750, "access_log": False, "log_level": "warning",
    }


def test_serve_warns_when_logged_in_recipes_will_be_refused(monkeypatch, tmp_path, capsys):

    fake_serving(monkeypatch)
    profile_recipe = RECIPE.replace("name: {name}\n", "name: {name}\nsession: profile:quora\n")
    write_recipe(tmp_path, "shop", "private", text=profile_recipe)
    assert main(["serve", "--recipes-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "no API token is set" in out and "shop.private" in out


def test_serve_reports_bad_recipes_and_a_chrome_that_will_not_start(monkeypatch, tmp_path, capsys):
    from api_everything.errors import RunError

    write_recipe(tmp_path, "shop", "search", name="shop.wrong")
    assert main(["serve", "--recipes-dir", str(tmp_path)]) == 1
    capsys.readouterr()

    served = []
    fake_serving(monkeypatch, served)
    FakePool.fail_with = RunError(
        "browser_unavailable", "Chrome could not be started", http_status=503
    )
    assert main(["serve"]) == 3
    captured = capsys.readouterr()
    assert "cannot start: Chrome could not be started" in captured.err
    assert "listening" not in captured.out  # a daemon that cannot serve must not say it does
    assert served == []


def test_serve_names_the_install_command_when_the_browser_is_missing(monkeypatch, capsys):
    from api_everything.driver import CHROMIUM_INSTALL_COMMAND
    from api_everything.errors import RunError

    fake_serving(monkeypatch)
    FakePool.fail_with = RunError(
        "browser_not_installed", f"missing. Run `{CHROMIUM_INSTALL_COMMAND}`", http_status=503
    )
    assert main(["serve"]) == 3
    assert CHROMIUM_INSTALL_COMMAND in capsys.readouterr().err


def test_check_needs_names_or_all_and_rejects_unknown_recipes(capsys):
    assert main(["check"]) == 2
    assert "name the recipes" in capsys.readouterr().err
    assert main(["check", "no.such"]) == 2
    assert "unknown recipe" in capsys.readouterr().err
    assert main(["check", "mock.items", "--all"]) == 2


def test_validate_flags_experimental_recipes(capsys):
    assert main(["validate"]) == 0
    out = capsys.readouterr().out
    assert "reddit.search [experimental]" in out and "quora.answers [experimental]" in out
    assert "mock.items  (" in out  # the stable demo carries no flag


def test_check_all_includes_experimental_recipes_only_when_asked(monkeypatch, capsys):
    import api_everything.cli as cli
    from api_everything.check import CheckResult, is_local
    from api_everything.recipe.loader import bundled_recipes_dir, load_recipes

    seen = []

    async def fake_check(config, loaded, recipes):
        seen.append([r.name for r in recipes])
        return [CheckResult(r.name, True, "ok", 1) for r in recipes]

    monkeypatch.setattr(cli, "_check", fake_check)
    bundled = load_recipes(bundled_recipes_dir()).recipes
    expected_stable = sorted(
        n for n, r in bundled.items() if r.status == "stable" and not is_local(r)
    )
    expected_all = sorted(n for n, r in bundled.items() if not is_local(r))
    assert main(["check", "--all"]) == 0
    assert seen == [expected_stable]
    assert {
        "github.explore",
        "hackernews.search",
        "mastodon.explore",
        "substack.search",
        "wikipedia.summary",
    } <= set(seen[0])
    assert "reddit.search" not in seen[0] and "quora.answers" not in seen[0]
    assert main(["check", "--all", "--include-experimental"]) == 0
    assert seen[1] == expected_all
    assert {"reddit.search", "quora.answers"} <= set(seen[1])


def test_check_all_skips_recipes_for_this_machine_unless_asked(monkeypatch, tmp_path, capsys):
    import api_everything.cli as cli

    local_only = RECIPE.replace("https://example.com/x", "http://127.0.0.1:8799/page")
    write_recipe(tmp_path, "mock", "items", text=local_only)
    monkeypatch.setattr(cli, "bundled_recipes_dir", lambda: tmp_path)
    assert main(["check", "--all"]) == 0
    assert "nothing to check" in capsys.readouterr().out


def test_check_prints_each_result_and_exits_1_when_any_fail(monkeypatch, tmp_path, capsys):
    import api_everything.cli as cli
    from api_everything.check import CheckResult

    async def fake_check(config, loaded, recipes):
        return [
            CheckResult("mock.items", True, "ok", 12),
            CheckResult("shop.search", False, "$.items: nothing found", 340),
        ]

    monkeypatch.setattr(cli, "_check", fake_check)
    write_recipe(tmp_path, "shop", "search")
    assert main(["check", "mock.items", "shop.search", "--recipes-dir", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "PASS  mock.items  (12ms)  ok" in out
    assert "FAIL  shop.search  (340ms)  $.items: nothing found" in out
    assert "1 passed, 1 failed" in out


def test_check_runs_the_notify_command_only_on_failure(monkeypatch, tmp_path, capsys):
    import api_everything.cli as cli
    from api_everything.check import CheckResult

    marker = tmp_path / "notified.txt"
    config = tmp_path / "config.yaml"
    config.write_text(f'notify_command: \'echo "$API_EVERYTHING_FAILED_RECIPES" > "{marker}"\'\n')
    outcome = {"ok": True}

    async def fake_check(cfg, loaded, recipes):
        return [CheckResult("mock.items", outcome["ok"], "x", 1)]

    monkeypatch.setattr(cli, "_check", fake_check)
    assert main(["check", "mock.items", "--config", str(config)]) == 0
    assert not marker.exists()  # everything passed, nobody is told
    outcome["ok"] = False
    assert main(["check", "mock.items", "--config", str(config)]) == 1
    assert marker.read_text().strip() == "mock.items"


def test_login_passes_the_profile_and_reports_problems(monkeypatch, capsys):
    import api_everything.cli as cli
    from api_everything.login import LoginError

    seen = {}

    async def fake_login(config, name, *, url=None, **kwargs):
        seen.update(name=name, url=url)

    monkeypatch.setattr(cli, "run_login", fake_login)
    assert main(["login", "quora", "--url", "https://example.com/login"]) == 0
    assert seen == {"name": "quora", "url": "https://example.com/login"}
    assert "Done." in capsys.readouterr().out

    async def refuse(config, name, **kwargs):
        raise LoginError("profile 'quora' is in use by a running Chrome")

    monkeypatch.setattr(cli, "run_login", refuse)
    assert main(["login", "quora"]) == 3
    assert "in use by a running Chrome" in capsys.readouterr().err


def test_serve_refuses_a_port_something_else_is_using_before_claiming_to_listen(
    monkeypatch, capsys
):
    import socket


    called = []
    fake_serving(monkeypatch, called)
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        busy = holder.getsockname()[1]
        monkeypatch.setenv("API_EVERYTHING__SERVER__PORT", str(busy))
        assert main(["serve"]) == 3
    captured = capsys.readouterr()
    assert f"port {busy}" in captured.err and "already in use" in captured.err
    assert "listening" not in captured.out  # it must not claim to be listening
    assert called == []


def test_port_in_use_tells_busy_from_free():
    import socket

    from api_everything.cli import _port_in_use

    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        assert _port_in_use("127.0.0.1", holder.getsockname()[1]) is True
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free = probe.getsockname()[1]
    assert _port_in_use("127.0.0.1", free) is False


def test_mcp_passes_the_flags_the_daemon_address_and_the_token_to_the_bridge(monkeypatch, capsys):

    seen = {}

    async def fake_serve(bridge):
        seen["base"], seen["exposure"] = bridge._base, bridge._exposure
        seen["auth"] = bridge._headers

    monkeypatch.setattr("api_everything.mcp_bridge.serve_stdio", fake_serve)
    monkeypatch.setenv("API_EVERYTHING_TOKEN", "t0ken")
    monkeypatch.setenv("API_EVERYTHING__SERVER__PORT", "9911")
    assert main(["mcp", "--include-experimental"]) == 0
    assert seen["base"] == "http://127.0.0.1:9911"
    exposure = seen["exposure"]
    assert (exposure.include_experimental, exposure.include_profiles) == (True, False)
    assert seen["auth"] == {"Authorization": "Bearer t0ken"}
    captured = capsys.readouterr()
    assert captured.out == ""  # stdout belongs to the MCP protocol
    assert "bridging to the daemon at http://127.0.0.1:9911" in captured.err

    assert main(["mcp", "--url", "http://127.0.0.1:1234", "--include-profiles"]) == 0
    assert seen["base"] == "http://127.0.0.1:1234" and seen["exposure"].include_profiles


def test_mcp_reports_a_bad_config_instead_of_starting(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("pool:\n  queue_dept: 3\n")
    assert main(["mcp", "--config", str(bad)]) == 2
    assert "configuration error" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("file_here", "extra", "warned"),
    [
        (True, [], True),
        (True, ["--config", "api-everything.yaml"], False),
        (False, [], False),
    ],
)
def test_serve_warns_about_a_config_file_it_is_not_reading(
    monkeypatch, tmp_path, capsys, file_here, extra, warned
):
    monkeypatch.chdir(tmp_path)
    if file_here:
        (tmp_path / "api-everything.yaml").write_text("server:\n  port: 8761\n")
    seen: dict = {}
    fake_serving(monkeypatch, seen)
    assert main(["serve", *extra]) == 0
    assert ("is not being read" in capsys.readouterr().err) is warned
    # The warning never means the file was read after all.
    assert seen["port"] == (8761 if extra else 8750)
