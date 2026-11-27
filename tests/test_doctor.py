"""Tests for `api-everything doctor` diagnostics."""

from __future__ import annotations

import json

from api_everything.cli import main
from api_everything.doctor import DoctorCheck, format_doctor_text, run_doctor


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
