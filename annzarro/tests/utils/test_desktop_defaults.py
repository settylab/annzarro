"""The desktop app's configuration default for agents (M3-CONTRACT 10.0, 10.1): one layer, ``defaults:desktop``, after the built-in
files and before everything a user or an operator writes; and one reader of "this is the app's server"."""
from pathlib import Path

import pytest

from annzarro.utils.config_manager import ConfigManager

PACKAGE = Path(__file__).resolve().parents[2]


@pytest.fixture
def clean(tmp_path, monkeypatch):
    for name in ("ANNZARRO_ELECTRON_MODE", "ANNZARRO_ELECTRON_APP", "ANNZARRO_AGENT_CONNECTIONS", "ANNZARRO_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ConfigManager, "SYSTEM_CONFIG_PATH", str(tmp_path / "system.yaml"))
    monkeypatch.setattr(ConfigManager, "USER_CONFIG_PATH", str(tmp_path / "user.yaml"))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _load(env="production"):
    manager = ConfigManager()
    manager.load_config(env=env)
    return manager


def test_in_the_app_agents_are_on_by_the_desktop_layer(clean, monkeypatch):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    manager = _load()
    assert manager.config["agent"]["connections"] is True
    assert manager.origins["agent.connections"] == "defaults:desktop"
    assert "defaults:desktop" in [layer["name"] for layer in manager.layers]
    assert manager.config["agent"]["images"] == "on", "nothing else moves"


@pytest.mark.parametrize("where", ["system.yaml", "user.yaml"])
def test_a_config_file_that_says_false_wins(clean, monkeypatch, where):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    (clean / where).write_text("agent:\n  connections: false\n")
    assert _load().config["agent"]["connections"] is False


def test_the_environment_variable_that_says_false_wins(clean, monkeypatch):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    monkeypatch.setenv("ANNZARRO_AGENT_CONNECTIONS", "false")
    assert _load().config["agent"]["connections"] is False


@pytest.mark.parametrize("extra", [None, "ANNZARRO_ELECTRON_APP"])
def test_elsewhere_agents_stay_off_and_there_is_no_layer(clean, monkeypatch, extra):
    if extra:
        monkeypatch.setenv(extra, "true")
    manager = _load()
    assert manager.config["agent"]["connections"] is False
    assert "defaults:desktop" not in [layer["name"] for layer in manager.layers]


def test_one_reader_says_which_server_is_the_apps():
    """No agent code names either variable: it asks utils/host_words (through reach.desktop())."""
    named = [str(p.relative_to(PACKAGE)) for p in (PACKAGE / "server" / "agent").rglob("*.py") if "ANNZARRO_ELECTRON" in p.read_text()]
    assert named == []


@pytest.mark.parametrize("user,expected", [(None, True), ("agent:\n  connections: false\n", False)])
def test_the_server_that_is_built_from_it_agrees(clean, monkeypatch, user, expected):
    """What the server asks is the policy resolver, which passes over the package's own defaults: this layer is not one of those."""
    from annzarro.server.policy import agents
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    if user:
        (clean / "user.yaml").write_text(user)
    assert agents.enabled(_load().to_flask_config()) is expected
