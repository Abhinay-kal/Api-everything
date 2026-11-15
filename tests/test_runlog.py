import json
import logging

from api_everything.runlog import log_run, param_digest, run_line


def test_params_appear_only_as_a_short_stable_hash():
    first = param_digest({"q": "my secret search", "n": 3})
    assert first == param_digest({"n": 3, "q": "my secret search"})  # order does not matter
    assert first != param_digest({"q": "a different search", "n": 3})
    assert len(first) == 12
    assert "secret" not in first


def test_no_params_means_no_hash():
    assert param_digest({}) is None
    assert param_digest(None) is None


def test_the_log_line_is_metadata_only():
    line = run_line(
        recipe="reddit.search",
        session="none",
        outcome="ok",
        http_status=200,
        duration_ms=420,
        site_status=200,
        count=1,
        params={"q": "very private query"},
    )
    text = json.dumps(line)
    assert "very private query" not in text
    assert line["params_hash"] == param_digest({"q": "very private query"})
    assert set(line) == {
        "ts", "event", "recipe", "session", "outcome", "http_status", "duration_ms",
        "site_status", "count", "params_hash",
    }


def test_optional_fields_are_left_out_when_unknown():
    line = run_line(
        recipe="a.b", session="none", outcome="queue_full", http_status=429, duration_ms=1
    )
    assert "site_status" not in line and "count" not in line and "params_hash" not in line


def test_log_run_writes_one_compact_json_line(caplog):
    with caplog.at_level(logging.INFO, logger="api_everything.runs"):
        log_run(recipe="a.b", session="none", outcome="ok", http_status=200, duration_ms=5)
    assert len(caplog.records) == 1
    message = caplog.records[0].getMessage()
    parsed = json.loads(message)
    assert parsed["event"] == "run" and parsed["outcome"] == "ok"
    assert "\n" not in message and ", " not in message  # compact, one line
