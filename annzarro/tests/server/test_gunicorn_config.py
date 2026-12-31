"""
annzarro/server/gunicorn_config.py must be a config gunicorn accepts.

Gunicorn takes every module-level name that matches one of its settings. A
variable called ``config`` (the AnnZarro settings dict) matched gunicorn's own
``config`` setting and every documented way to start the server
(run_gunicorn.sh, annzarro.service) exited with "Error: Not a string".
"""
import contextlib
import importlib
import os
import signal
import subprocess
import sys
import time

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
    assert cfg.worker_class_str == "gthread" and cfg.threads == 16


def test_gunicorn_check_config_accepts_it(site_yaml, tmp_path):
    gunicorn = os.path.join(os.path.dirname(sys.executable), "gunicorn")
    if not os.path.exists(gunicorn):
        pytest.skip("gunicorn executable not installed")
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    env = dict(os.environ, PYTHONPATH=repo)
    result = subprocess.run(
        [gunicorn, "--check-config", "-c", "python:annzarro.server.gunicorn_config",
         "annzarro.server.wsgi:create_wsgi_app()"],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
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


# ---- agents: a scheme only an undeclared forwarder says is plain HTTP; the page keeps today's behaviour ----------------------

def _behind_a_forwarder(base):
    """A browser behind a forwarder on the same machine that terminates TLS, says so, and was never declared."""
    import http.cookiejar
    from annzarro.tests.server.multiworker_helpers import Client

    class Behind(Client):
        def request(self, method, path, body=None, headers=None, form=None):
            head = {"X-Forwarded-Proto": "https", "X-Forwarded-For": "198.51.100.7", **(headers or {})}
            if method != "GET":
                head.setdefault("Origin", self.base.replace("http://", "https://"))
            return super().request(method, path, body=body, headers=head, form=form)

    client = Behind(base)
    client.jar.set_policy(http.cookiejar.DefaultCookiePolicy(secure_protocols=("http", "https")))      # the browser's side is https
    return client


@pytest.mark.parametrize("extra,declared", [("", False), ("  proxy_count: 1\n", True)], ids=["undeclared", "declared"])
def test_a_loopback_peer_saying_https_under_gunicorn(tmp_path, monkeypatch, extra, declared):
    """A real server: a one-time code is a hosted site's, so it is given and taken only where the proxy that says https is declared. A page
    change through the same forwarder passes either way (CSRF, ``Secure`` cookie)."""
    import datetime
    import json
    import urllib.error
    import urllib.request
    from annzarro.tests.server.multiworker_helpers import start_cluster, stop_all
    monkeypatch.setenv("ANNZARRO_AGENT_CONNECTIONS", "1")          # the master inherits it (test_listeners.py)
    (tmp_path / "home").mkdir(mode=0o700)      # the cluster's state folder: agents stay off where others can write it
    procs = []
    try:
        cluster = start_cluster(tmp_path, workers=1, extra_server=extra, procs=procs)
        page = _behind_a_forwarder(cluster.url).sign_in("root", admin_page=True)
        assert page.post("/api/v1/agent/revoke-all", {}).status == 200          # the page's change passes CSRF as before
        made = page.post("/api/v1/agent/pairing", {})
        code = made.json()["code"] if declared else "AAAA-AAAA-AAAA-AAAA"
        asked = urllib.request.Request(cluster.url + "/api/v1/agent/pair", data=json.dumps({"code": code, "name": "Claude"}).encode(),
                                       headers={"Content-Type": "application/json", "X-Forwarded-Proto": "https",      # no browser headers
                                                "X-Forwarded-For": "198.51.100.7"})
        if not declared:
            assert made.status == 404
            with pytest.raises(urllib.error.HTTPError) as refused:
                urllib.request.urlopen(asked, timeout=30)
            assert refused.value.code == 403
            assert json.load(refused.value) == {"error": "insecure_transport", "reason": "undeclared_proxy"}
            return
        assert made.status == 200, made.body
        assert "token" in json.load(urllib.request.urlopen(asked, timeout=30))
        (row,) = page.get("/api/v1/agent/state").json()["grants"]
    finally:
        stop_all(procs)
    left = datetime.datetime.fromisoformat(row["expires"].replace("Z", "+00:00")) - datetime.datetime.now(datetime.timezone.utc)
    assert abs(left.total_seconds() - 30 * 24 * 3600) < 600, row["expires"]


def test_a_server_that_terminates_tls_itself_is_https_whatever_the_headers_say(tmp_path):
    """gunicorn with a certificate: the connection is TLS, so a forwarded-scheme header does not make the agent's mark plain HTTP."""
    import ssl
    import time
    import urllib.request
    from annzarro.tests.agent.bridge.stub import make_ca
    from annzarro.tests.server.multiworker_helpers import REPO, free_port, gunicorn_executable
    gunicorn = gunicorn_executable()
    ca, cert, key = make_ca(tmp_path)
    (tmp_path / "tls_app.py").write_text("from flask import Flask\n"
                                         "from annzarro.server.agent import guard\n"
                                         "app = Flask(__name__)\n"
                                         "app.add_url_rule('/', 'transport', lambda: guard.transport())\n")
    port, trust = free_port(), ssl.create_default_context(cafile=ca)
    env = dict(os.environ, PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    with open(tmp_path / "tls.log", "w") as log:
        proc = subprocess.Popen([gunicorn, "--certfile", cert, "--keyfile", key, "--bind", f"127.0.0.1:{port}",
                                 "--threads", "2", "tls_app:app"], cwd=tmp_path, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(f"https://127.0.0.1:{port}/", context=trust, timeout=2)
                    break
                except OSError:
                    assert proc.poll() is None, (tmp_path / "tls.log").read_text()[-2000:]
                    time.sleep(0.2)
            said = [urllib.request.urlopen(urllib.request.Request(f"https://127.0.0.1:{port}/", headers=headers),
                                           context=trust, timeout=10).read() for headers in ({}, {"X-Forwarded-Proto": "https"})]
        finally:
            proc.terminate()
            proc.wait(15)
    assert said == [b"https", b"https"]


def _wait_for(there, process, said, seconds=60):
    until = time.monotonic() + seconds
    while not (found := there()):
        assert process.poll() is None and time.monotonic() < until, said.read_text()[-3000:]
        time.sleep(0.05)
    return found


@pytest.mark.parametrize("stop", ["SIGTERM", "SIGINT"])        # the master hands its workers SIGTERM for the one, SIGQUIT for the other
@pytest.mark.parametrize("held", ["fork", "hook"])
def test_a_stop_in_a_workers_first_moment_is_heard(site_yaml, tmp_path, stop, held):
    """The worker is held before gunicorn's own handlers are there, and the stop comes then. ``fork``: between the system's fork and Python's
    own work after it, where the worker stands in the C library's ``pause()`` until any signal it hears. ``hook``: in ``post_fork``."""
    psutil = pytest.importorskip("psutil")
    (tmp_path / "held.py").write_text(
        "import ctypes, time\n"
        "from annzarro.server.gunicorn_config import *\n"
        "_ours = globals().get('pre_fork')\n"
        "bind, workers, graceful_timeout = '127.0.0.1:0', 1, 25\n"
        + {"fork":
           "def pre_fork(server, worker):\n"
           "    if _ours:\n"
           "        _ours(server, worker)\n"
           "    libc = ctypes.CDLL(None)\n"
           "    atfork = getattr(libc, 'pthread_atfork', None) or libc.__register_atfork\n"
           "    assert atfork(None, None, ctypes.cast(libc.pause, ctypes.c_void_p), None) == 0\n"
           "    server.log.info('held')\n",
           "hook":
           "def post_fork(server, worker):\n"
           "    server.log.info('held')\n"
           "    until = time.monotonic() + 2\n"
           "    while time.monotonic() < until:\n"
           "        time.sleep(0.05)\n"}[held])
    said = tmp_path / "said.log"
    with open(said, "w") as log:
        process = subprocess.Popen([sys.executable, "-m", "gunicorn", "-c", str(tmp_path / "held.py"), "annzarro.server.wsgi:create_wsgi_app()"],
                                   stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "ANNZARRO_EXIT_WITH_PARENT": str(os.getpid())})
        workers = []
        try:
            _wait_for(lambda: "held" in said.read_text(), process, said)        # before it a child is not the worker: the start has others
            workers = _wait_for(psutil.Process(process.pid).children, process, said)
            began = time.monotonic()
            process.send_signal(getattr(signal, stop))
            if held == "fork":
                _wait_for(lambda: "Handling signal" in said.read_text(), process, said)
                time.sleep(0.5)                                 # the master sends its own right after that line
                workers[0].send_signal(signal.SIGWINCH)         # the worker goes on
            assert process.wait(timeout=60) == 0, said.read_text()[-3000:]
            assert time.monotonic() - began < 15, "the master waited for a worker that did not hear the stop:\n" + said.read_text()[-3000:]
            assert "was sent " not in said.read_text(), "the signal itself ended the worker, and SIGQUIT then leaves a core file"
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            for worker in workers:
                with contextlib.suppress(psutil.NoSuchProcess):
                    worker.kill()


def test_nobody_is_left_deaf_to_a_stop(site_yaml):
    """What is held back for a fork is given back as it was: in the master, also where the fork fails, in the worker and in what that starts."""
    done = subprocess.run([sys.executable, "-c", """
import os, resource, signal, subprocess, sys, types
from annzarro.server import gunicorn_config as ours
def held():
    return signal.pthread_sigmask(signal.SIG_BLOCK, [])
def ended(pid):
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
before, stops = {signal.SIGUSR2}, {signal.SIGTERM, signal.SIGINT, signal.SIGQUIT}
signal.pthread_sigmask(signal.SIG_BLOCK, before)
server = types.SimpleNamespace()
for turn in range(2):
    ours.pre_fork(server, None)
    assert held() == before | stops
    pid = os.fork()
    if pid == 0:
        show = "import signal; print(sorted(map(int, signal.pthread_sigmask(signal.SIG_BLOCK, []))))"
        started = subprocess.run([sys.executable, "-c", show], capture_output=True, text=True).stdout.strip()
        child = os.fork()
        if child == 0:
            os._exit(held() != before)
        os._exit((held() != before) + 2 * ended(child) + 4 * (started != str([int(signal.SIGUSR2)])))
    assert held() == before, "the master"
    assert ended(pid) == 0, "the worker 1, its fork 2, its program 4"
ours.pre_fork(server, None)
resource.setrlimit(resource.RLIMIT_NPROC, (0, resource.getrlimit(resource.RLIMIT_NPROC)[1]))
try:
    if os.fork() == 0:              # root is not limited
        os._exit(0)
    print("the fork did not fail")
except OSError:
    print("the fork failed")
assert held() == before, "the master, after a fork that failed"
"""], capture_output=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr[-3000:]
    assert os.getuid() == 0 or "the fork failed" in done.stdout
