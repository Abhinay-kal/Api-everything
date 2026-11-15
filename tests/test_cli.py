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
