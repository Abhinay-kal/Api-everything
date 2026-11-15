from pathlib import Path

import pytest

from api_everything.config import AttachProfile, ConfigError, load_config

EXAMPLE = Path(__file__).parent.parent / "api-everything.example.yaml"


def write(tmp_path: Path, text: str, name: str = "config.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


def test_defaults_work_with_no_file_and_no_env():
    cfg = load_config(env={})
    assert cfg.server.host == "127.0.0.1"
    assert cfg.pool.none_size == 10
    assert cfg.pool.queue_depth == 20
    assert cfg.pool.profile_concurrency == 1
    assert cfg.deadline.default_seconds == 30
    assert cfg.limits.max_body_bytes == 5 * 1024 * 1024
    assert cfg.allow_eval is False
    assert cfg.token is None


def test_browser_defaults_to_chrome_and_may_be_chromium_by_file_or_environment(tmp_path):
    assert load_config(env={}).browser == "chrome"
    path = write(tmp_path, "browser: chromium\n")
    assert load_config(path, env={}).browser == "chromium"
    # the environment wins over the file, like every other setting
    assert load_config(path, env={"API_EVERYTHING__BROWSER": "chrome"}).browser == "chrome"


def test_an_unknown_browser_is_rejected_with_the_setting_named(tmp_path):
    path = write(tmp_path, "browser: firefox\n")
    with pytest.raises(ConfigError, match="browser"):
        load_config(path, env={})


def test_eval_is_off_everywhere_by_default_and_profile_allows_are_named_recipes(tmp_path):
    cfg = load_config(env={})
    assert cfg.allow_eval is False and cfg.allow_eval_in_profiles == []
    path = write(tmp_path, "allow_eval_in_profiles: [quora.answers, shop.x]\n")
    assert load_config(path, env={}).allow_eval_in_profiles == ["quora.answers", "shop.x"]


def test_hooks_dir_is_off_by_default_and_settable(tmp_path):
    assert load_config(env={}).hooks_dir is None
    path = write(tmp_path, f"hooks_dir: {tmp_path}/hooks\n")
    assert load_config(path, env={}).hooks_dir == tmp_path / "hooks"


def test_example_file_parses_and_matches_defaults():
    """The documented example must stay valid and in sync with the real defaults."""
    assert load_config(EXAMPLE, env={}) == load_config(env={})


def test_yaml_overrides_defaults(tmp_path):
    path = write(tmp_path, "pool:\n  none_size: 4\nserver:\n  port: 9000\n")
    cfg = load_config(path, env={})
    assert cfg.pool.none_size == 4
    assert cfg.pool.queue_depth == 20  # untouched keys keep their defaults
    assert cfg.server.port == 9000


def test_environment_overrides_yaml_and_coerces_types(tmp_path):
    path = write(tmp_path, "pool:\n  none_size: 4\n")
    env = {"API_EVERYTHING__POOL__NONE_SIZE": "20", "API_EVERYTHING__ALLOW_EVAL": "true"}
    cfg = load_config(path, env=env)
    assert cfg.pool.none_size == 20
    assert cfg.allow_eval is True


def test_unknown_key_is_an_error_not_silently_ignored(tmp_path):
    path = write(tmp_path, "pool:\n  queue_dept: 5\n")  # typo
    with pytest.raises(ConfigError, match="queue_dept"):
        load_config(path, env={})


def test_token_from_environment():
    cfg = load_config(env={"API_EVERYTHING_TOKEN": "s3cret"})
    assert cfg.token is not None
    assert cfg.token.get_secret_value() == "s3cret"


def test_token_from_file(tmp_path):
    token_file = write(tmp_path, "from-file\n", name="token.txt")
    cfg = load_config(env={"API_EVERYTHING_TOKEN_FILE": str(token_file)})
    assert cfg.token is not None
    assert cfg.token.get_secret_value() == "from-file"


def test_token_in_yaml_is_rejected(tmp_path):
    path = write(tmp_path, "token: oops\n")
    with pytest.raises(ConfigError, match="never from YAML"):
        load_config(path, env={})


def test_token_is_hidden_when_printed():
    cfg = load_config(env={"API_EVERYTHING_TOKEN": "s3cret"})
    assert "s3cret" not in repr(cfg)


def test_empty_token_is_an_error():
    with pytest.raises(ConfigError, match="empty"):
        load_config(env={"API_EVERYTHING_TOKEN": ""})


def test_both_token_sources_is_an_error(tmp_path):
    token_file = write(tmp_path, "x", name="token.txt")
    env = {"API_EVERYTHING_TOKEN": "a", "API_EVERYTHING_TOKEN_FILE": str(token_file)}
    with pytest.raises(ConfigError, match="only one"):
        load_config(env=env)


def test_missing_token_file_is_an_error(tmp_path):
    env = {"API_EVERYTHING_TOKEN_FILE": str(tmp_path / "nope")}
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(env=env)


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "myserver.local"])
def test_non_loopback_host_requires_a_token(host):
    with pytest.raises(ConfigError, match="without an API token"):
        load_config(env={"API_EVERYTHING__SERVER__HOST": host})


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "::1", "localhost"])
def test_loopback_hosts_need_no_token(host):
    assert load_config(env={"API_EVERYTHING__SERVER__HOST": host}).server.host == host


def test_non_loopback_host_with_a_token_is_allowed():
    env = {"API_EVERYTHING__SERVER__HOST": "0.0.0.0", "API_EVERYTHING_TOKEN": "t"}
    assert load_config(env=env).server.host == "0.0.0.0"


def test_default_deadline_cannot_exceed_the_maximum():
    env = {"API_EVERYTHING__DEADLINE__DEFAULT_SECONDS": "90"}  # default max is 60
    with pytest.raises(ConfigError, match="must not exceed"):
        load_config(env=env)


def test_invalid_values_report_where(tmp_path):
    path = write(tmp_path, "pool:\n  none_size: 0\n")
    with pytest.raises(ConfigError, match="pool.none_size"):
        load_config(path, env={})


def test_bad_yaml_and_non_mapping_are_errors(tmp_path):
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_config(write(tmp_path, "pool: [unclosed"), env={})
    with pytest.raises(ConfigError, match="mapping"):
        load_config(write(tmp_path, "- a\n- b\n", name="list.yaml"), env={})


def test_missing_config_file_is_an_error(tmp_path):
    with pytest.raises(ConfigError, match="cannot read config file"):
        load_config(tmp_path / "missing.yaml", env={})


def test_rate_limit_override_for_a_domain(tmp_path):
    path = write(
        tmp_path,
        'rate_limits:\n  "127.0.0.1":\n    rate_per_second: 1000\n    burst: 1000\n'
        "    max_wait_seconds: 0\n",
    )
    cfg = load_config(path, env={})
    assert cfg.rate_limit_for("127.0.0.1").rate_per_second == 1000
    assert cfg.rate_limit_for("www.reddit.com").rate_per_second == 1.0  # falls back to default


def test_profile_dir_default_and_explicit_mapping(tmp_path):
    path = write(tmp_path, f"profiles:\n  quora: {tmp_path}/quora-profile\n")
    cfg = load_config(path, env={})
    assert cfg.profile_dir("quora") == tmp_path / "quora-profile"
    assert cfg.profile_dir("reddit") == Path("~/.api-everything/profiles/reddit").expanduser()


@pytest.mark.parametrize("name", ["../etc", "a/b", "", "UPPER", ".hidden", "x" * 65])
def test_profile_names_cannot_escape_the_profiles_directory(name):
    cfg = load_config(env={})
    with pytest.raises(ConfigError, match="invalid profile name"):
        cfg.profile_dir(name)


def test_env_key_cannot_mix_a_value_and_a_section():
    env = {
        "API_EVERYTHING__POOL": "5",
        "API_EVERYTHING__POOL__NONE_SIZE": "3",
    }
    with pytest.raises(ConfigError):
        load_config(env=env)


def test_a_profile_may_be_a_folder_or_an_attach_address(tmp_path):
    path = write(
        tmp_path,
        f"profiles:\n  quora: {tmp_path}/q\n  reddit:\n    attach: http://127.0.0.1:9333\n",
    )
    cfg = load_config(path, env={})
    assert cfg.profile_attach("quora") is None and cfg.profile_dir("quora") == tmp_path / "q"
    attach = cfg.profile_attach("reddit")
    assert isinstance(attach, AttachProfile) and attach.port == 9333
    assert attach.url == "http://127.0.0.1:9333"
    # an attached profile still has a folder: where `api-everything chrome` keeps it
    assert cfg.profile_dir("reddit") == Path("~/.api-everything/profiles/reddit").expanduser()
    assert cfg.profile_attach("never-mentioned") is None


@pytest.mark.parametrize(
    "address",
    [
        "http://example.com:9222",  # not this machine
        "http://192.168.1.5:9222",
        "http://0.0.0.0:9222",
        "http://127.0.0.1",  # no port
        "https://127.0.0.1:9222",
        "ws://127.0.0.1:9222",
        "http://127.0.0.1:9222/json",
        "http://127.0.0.1:9222?x=1",
        "127.0.0.1:9222",
        "",
    ],
)
def test_an_attach_address_must_be_this_machine_with_a_port(tmp_path, address):
    path = write(tmp_path, f"profiles:\n  reddit:\n    attach: '{address}'\n")
    with pytest.raises(ConfigError, match="attach"):
        load_config(path, env={})


def test_an_attach_profile_rejects_unknown_keys(tmp_path):
    path = write(tmp_path, "profiles:\n  reddit:\n    attach: http://[::1]:9222\n    port: 1\n")
    with pytest.raises(ConfigError):
        load_config(path, env={})
