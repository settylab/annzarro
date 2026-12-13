"""
annzarro/server/gunicorn_config.py must be a config gunicorn accepts.

Gunicorn takes every module-level name that matches one of its settings. A
variable called ``config`` (the AnnZarro settings dict) matched gunicorn's own
``config`` setting and every documented way to start the server
(run_gunicorn.sh, annzarro.service) exited with "Error: Not a string".
"""
import importlib
import os
import subprocess
import sys

import pytest

gunicorn_config_mod = pytest.importorskip("gunicorn.config")


@pytest.fixture
def site_yaml(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("ANNZARRO_"):
            monkeypatch.delenv(name, raising=False)
    (tmp_path / "data").mkdir()
    path = tmp_path / "site.yaml"
    path.write_text(
        "server:\n"
        f"  data_dir: \"{tmp_path / 'data'}\"\n"
        f"  log_file: \"{tmp_path / 'test.log'}\"\n"
        "  port: 8839\n"
        "auth:\n"
        f"  user_file: \"{tmp_path / 'users.json'}\"\n"
    )
    monkeypatch.setenv("ANNZARRO_CONFIG", str(path))
    return path


def _settings(module):
    return {k: v for k, v in vars(module).items()
            if k in gunicorn_config_mod.Config().settings}


def test_every_setting_in_the_module_is_valid_for_gunicorn(site_yaml):
    import annzarro.server.gunicorn_config as module
    module = importlib.reload(module)
    cfg = gunicorn_config_mod.Config()
    settings = _settings(module)
    assert "config" not in settings, "gunicorn reads a module variable `config` as its own --config"
    for name, value in settings.items():
        cfg.set(name, value)  # raises on a value gunicorn rejects
    assert cfg.bind == ["127.0.0.1:8839"]
    assert "user" not in settings, "the account belongs to systemd User=, not a hard-coded www-data"
    # issue #83: one slow request must not hold a whole worker process
    assert cfg.worker_class_str == "gthread" and cfg.threads == 4


def test_gunicorn_check_config_accepts_it(site_yaml, tmp_path):
    gunicorn = os.path.join(os.path.dirname(sys.executable), "gunicorn")
    if not os.path.exists(gunicorn):
        pytest.skip("gunicorn executable not installed")
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    env = dict(os.environ, PYTHONPATH=repo)
    result = subprocess.run(
        [gunicorn, "--check-config", "-c", "python:annzarro.server.gunicorn_config",
         "annzarro.server.wsgi:create_wsgi_app()"],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr[-2000:]


def test_deploy_files_use_the_importable_config():
    """A relative ``-c annzarro/server/gunicorn_config.py`` only works from a checkout root."""
    here = os.path.dirname(os.path.abspath(__file__))
    server = os.path.join(here, "..", "..", "server")
    for name in ("run_gunicorn.sh", "annzarro.service"):
        text = open(os.path.join(server, name)).read()
        assert "-c python:annzarro.server.gunicorn_config" in text, name


def test_threads_come_from_the_configuration(site_yaml, monkeypatch):
    site_yaml.write_text(site_yaml.read_text().replace("  port: 8839\n", "  port: 8839\n  threads: 2\n  workers: 1\n"))
    import annzarro.server.gunicorn_config as module
    module = importlib.reload(module)
    assert (module.workers, module.threads, module.worker_class) == (1, 2, "gthread")


def test_workers_are_recycled_and_requests_are_bounded(site_yaml):
    """A worker that is never replaced keeps whatever memory crept into it, and
    a request line or header of any size was accepted up to gunicorn's own defaults."""
    import annzarro.server.gunicorn_config as module
    module = importlib.reload(module)
    cfg = gunicorn_config_mod.Config()
    for name, value in _settings(module).items():
        cfg.set(name, value)
    assert (cfg.max_requests, cfg.max_requests_jitter) == (20000, 2000)
    assert (cfg.limit_request_line, cfg.limit_request_fields, cfg.limit_request_field_size) == (0, 100, 8190)


def test_the_recycling_and_header_limits_come_from_the_configuration(site_yaml):
    site_yaml.write_text(site_yaml.read_text().replace(
        "  port: 8839\n", "  port: 8839\n  max_requests: 0\n  limit_request_line: 4094\n"))
    import annzarro.server.gunicorn_config as module
    module = importlib.reload(module)
    assert module.max_requests == 0 and module.limit_request_line == 4094


def test_control_socket_is_disabled_where_gunicorn_has_one(site_yaml):
    """gunicorn 26 creates a control socket by default; under a deep working
    directory that logged 'Control server error: AF_UNIX path too long'."""
    import annzarro.server.gunicorn_config as module
    module = importlib.reload(module)
    if "control_socket_disable" not in gunicorn_config_mod.Config().settings:
        pytest.skip("this gunicorn has no control socket")
    cfg = gunicorn_config_mod.Config()
    for name, value in _settings(module).items():
        cfg.set(name, value)
    assert cfg.control_socket_disable is True


# ---- an undeclared proxy is plain HTTP under gunicorn too -------------------------------------------------------------------

def _loaded_settings():
    sys.modules.pop("annzarro.server.gunicorn_config", None)      # a reload would keep names an earlier load set
    module = importlib.import_module("annzarro.server.gunicorn_config")
    cfg = gunicorn_config_mod.Config()
    for name, value in _settings(module).items():
        cfg.set(name, value)
    return cfg


def test_without_a_declared_proxy_no_forwarded_scheme_is_trusted(site_yaml, monkeypatch):
    """gunicorn's default trusts ``X-Forwarded-Proto`` from a loopback peer, so plain HTTP would pass for HTTPS."""
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")      # gunicorn's own variable: the configuration file is stronger
    assert _loaded_settings().forwarded_allow_ips == []


def test_a_declared_proxy_keeps_gunicorns_own_trust(site_yaml):
    site_yaml.write_text(site_yaml.read_text().replace("  port: 8839\n", "  port: 8839\n  proxy_count: 1\n"))
    assert _loaded_settings().forwarded_allow_ips == gunicorn_config_mod.Config().forwarded_allow_ips


@pytest.mark.parametrize("extra,transport", [("", "http"), ("  proxy_count: 1\n", "https")], ids=["undeclared", "declared"])
def test_a_loopback_peer_saying_https_under_gunicorn(tmp_path, monkeypatch, extra, transport):
    """A real server: what ``hello`` calls a request from this machine that carries ``X-Forwarded-Proto: https``."""
    import json
    import urllib.request
    from annzarro.tests.server.multiworker_helpers import start_cluster, stop_all
    procs = []
    try:
        monkeypatch.setenv("ANNZARRO_AGENT_CONNECTIONS", "1")          # the master inherits it (test_listeners.py)
        (tmp_path / "home").mkdir(mode=0o700)      # the cluster's state folder: agents stay off where others can write it
        cluster = start_cluster(tmp_path, workers=1, extra_server=extra, procs=procs)
        request = urllib.request.Request(cluster.url + "/api/v1/agent/hello", headers={"X-Forwarded-Proto": "https"})
        told = json.load(urllib.request.urlopen(request, timeout=10))
    finally:
        stop_all(procs)
    assert told["transport"] == transport
