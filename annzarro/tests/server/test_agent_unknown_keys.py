"""A key under ``agent.`` that AnnZarro does not know (a typo such as ``agent.conections``) warns at start-up, on what the start prints
and in the server's log, and does not stop the start. It was silently ignored."""
import logging
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from annzarro.tests.server.agent_helpers import make_world
from annzarro.utils.config_manager import ConfigManager

REPO = str(Path(__file__).resolve().parents[3])
TYPOS = "agent:\n  connections: true\n  conections: true\n  owner_idle_hours: 5\n"


def _warned(records, name):
    return [r.getMessage() for r in records if r.levelno == logging.WARNING and name in r.getMessage()]


def _loaded(tmp_path, monkeypatch, text):
    for name in [n for n in os.environ if n.startswith("ANNZARRO_AGENT_") or n in ("ANNZARRO_CONFIG", "ANNZARRO_ELECTRON_MODE")]:
        monkeypatch.delenv(name)
    monkeypatch.setattr(ConfigManager, "SYSTEM_CONFIG_PATH", str(tmp_path / "system.yaml"))
    monkeypatch.setattr(ConfigManager, "USER_CONFIG_PATH", str(tmp_path / "user.yaml"))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "user.yaml").write_text(text, encoding="utf-8")
    manager = ConfigManager()
    manager.load_config(env="production")
    return manager


@pytest.mark.parametrize("connections", ["true", "false"])
def test_the_configuration_check_warns_of_each_unknown_agent_key_and_still_passes(tmp_path, monkeypatch, caplog, connections):
    manager = _loaded(tmp_path, monkeypatch, TYPOS.replace("connections: true", "connections: " + connections))
    assert manager.validate_config() == (True, [])
    for name in ("agent.conections", "agent.owner_idle_hours"):
        assert _warned(caplog.records, name), name


def test_an_unknown_agent_environment_variable_warns_and_the_bridges_own_does_not(tmp_path, monkeypatch, caplog):
    manager = _loaded(tmp_path, monkeypatch, "{}\n")
    monkeypatch.setenv("ANNZARRO_AGENT_CONECTIONS", "true")
    monkeypatch.setenv("ANNZARRO_AGENT_HOME", str(tmp_path))
    monkeypatch.setenv("ANNZARRO_AGENT_OWNER_IDLE_H", "5")
    manager.load_config(env="production")
    assert manager.validate_config() == (True, [])
    assert _warned(caplog.records, "ANNZARRO_AGENT_CONECTIONS")
    assert not _warned(caplog.records, "ANNZARRO_AGENT_HOME") and not _warned(caplog.records, "ANNZARRO_AGENT_OWNER_IDLE_H")


def test_the_shipped_defaults_and_every_declared_key_are_known(tmp_path, monkeypatch, caplog):
    from annzarro.server.policy import agents
    manager = _loaded(tmp_path, monkeypatch, "{}\n")
    assert manager.validate_config() == (True, [])
    manager.config["agent"].update({name.split(".", 1)[1]: None for name in (agents.KEY, *agents.SETTINGS)})
    manager.validate_config()
    assert not [r for r in caplog.records if "unknown" in r.getMessage().lower() and "agent" in r.getMessage().lower()]


def test_an_app_built_without_the_configuration_check_warns_too(tmp_path):
    log = tmp_path / "app.log"     # create_app replaces the root logger's handlers, so the log file is what to read
    make_world(tmp_path, agent={"connections": True, "conections": True}, log_file=str(log))
    assert "Unknown setting agent.conections" in log.read_text(encoding="utf-8")


@pytest.mark.skipif(os.name == "nt", reason="stops the server with SIGTERM")
def test_a_real_start_says_it_on_its_output_and_in_its_log(tmp_path):
    for name in ("home", "data", "state"):
        (tmp_path / name).mkdir(mode=0o700)
    (tmp_path / "site.yaml").write_text(TYPOS + f"server:\n  log_file: {tmp_path / 'server.log'}\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_")}
    env.update(HOME=str(tmp_path / "home"), ANNZARRO_CONFIG=str(tmp_path / "site.yaml"), PYTHONIOENCODING="utf-8",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    out = tmp_path / "out.txt"
    with open(out, "wb") as handle:
        proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(port), "--data-dir",
                                 str(tmp_path / "data"), "--state-dir", str(tmp_path / "state"), "--auth-disabled", "--no-browser"],
                                env=env, cwd=str(tmp_path), stdout=handle, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 90
        while True:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/config", timeout=2)
                break
            except OSError:
                assert proc.poll() is None and time.monotonic() < deadline, out.read_text(encoding="utf-8")[-3000:]
                try:
                    proc.wait(0.2)
                except subprocess.TimeoutExpired:
                    pass
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.kill()
    for text in (out.read_text(encoding="utf-8"), (tmp_path / "server.log").read_text(encoding="utf-8")):
        assert "agent.conections" in text and "agent.owner_idle_hours" in text
