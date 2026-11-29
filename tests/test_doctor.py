"""Tests for `api-everything doctor` diagnostics."""

from __future__ import annotations

import json

import pytest

from api_everything.cli import main
from api_everything.doctor import DoctorCheck, format_doctor_text, run_doctor
from api_everything.driver import ChromeDriver


def test_run_doctor_passes_without_browser_probe(tmp_path):
    recipes_dir = tmp_path / "recipes"
    recipes_dir.mkdir()
    checks, code = run_doctor(recipes_dir=recipes_dir, check_browser=False)
    assert code == 0
    names = {c.name for c in checks}
    assert {"python", "playwright", "config", "port", "recipes", "token"} <= names


def test_doctor_cli_json_output(monkeypatch, capsys):
    import api_everything.doctor as doctor_mod

    fake = [
        DoctorCheck("python", "ok", "Python 3.12"),
        DoctorCheck("browser", "fail", "missing Chrome", "Install Chrome"),
    ]
    monkeypatch.setattr(doctor_mod, "run_doctor", lambda *a, **kw: (fake, 1))
    assert main(["doctor", "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert [c["name"] for c in out["checks"]] == ["python", "browser"]
    assert "[FAIL] browser: missing Chrome" in format_doctor_text(fake)


@pytest.mark.parametrize(
    ("setting", "driver"), [("chrome", "ChromeDriver"), ("chromium", "ChromiumDriver")]
)
def test_doctor_probes_the_configured_browser(tmp_path, monkeypatch, setting, driver):
    started: list[str] = []

    async def record_start(self):
        started.append(type(self).__name__)

    monkeypatch.setattr(ChromeDriver, "start", record_start)  # nothing is launched
    config = tmp_path / "api-everything.yaml"
    config.write_text(f"browser: {setting}\n")
    run_doctor(config)
    assert started == [driver]


def test_doctor_warns_about_a_config_file_it_is_not_reading(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "api-everything.yaml"
    config.write_text("browser: chromium\n")

    checks, code = run_doctor(check_browser=False)
    by_name = {c.name: c for c in checks}
    assert by_name["config_file"].status == "warn"
    assert code == 0  # a warning does not fail the diagnosis
    assert by_name["config"].detail == "browser=chrome"  # still the defaults

    checks, _ = run_doctor(config, check_browser=False)
    assert "config_file" not in {c.name for c in checks}
