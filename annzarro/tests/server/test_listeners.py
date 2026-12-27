"""With agent connections on and no sign-in the server holds both loopback addresses of its port, and the run file names one of them
(M2-CONTRACT 3h item 3). Another account could otherwise listen on the address a program dials."""
import contextlib
import errno
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import warnings

import psutil
import pytest

from annzarro.server import listeners
from annzarro.server.agent import owner
from annzarro.tests.server.agent_helpers import make_agent_app

V6 = socket.has_ipv6


def _has_v6_loopback():
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as s:
            s.bind(("::1", 0))
        return True
    except OSError:
        return False


def _has_address(address):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((address, 0))
        return True
    except OSError:
        return False


if os.environ.get("ANNZARRO_REQUIRE_LO0_ALIAS") == "1" and not _has_address("127.0.0.2"):
    # the CI job added the alias to run these tests on 127.0.0.2; without it they would pass on ``::1`` and prove less
    pytest.fail("ANNZARRO_REQUIRE_LO0_ALIAS=1 and 127.0.0.2 cannot be bound (sudo ifconfig lo0 alias 127.0.0.2)", pytrace=False)


#: A ``--host`` that can be listened on and is not ``127.0.0.1``, so that ``127.0.0.1`` has to be held beside it. Linux answers on all
#: of 127/8; macOS has only 127.0.0.1 on lo0 unless somebody adds an alias, so ``::1`` stands there (LAPTOP-QUEUE LQ12).
OTHER = "::1" if sys.platform == "darwin" and not _has_address("127.0.0.2") else "127.0.0.2"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _another_can_listen(address, port) -> bool:
    """What another program on this machine would try."""
    sock = socket.socket(socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((address, port))
        sock.listen()
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _close(sockets):
    for sock in sockets:
        sock.close()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", OTHER, "0.0.0.0", "::"])
def test_whatever_host_names_nobody_else_can_listen_on_the_address_the_run_file_names(host):
    if ":" in host and not _has_v6_loopback():
        pytest.skip("no IPv6 loopback on this machine")
    sockets, declared = listeners.hold(host, _free_port())
    try:
        literal = listeners.literal_for(declared)
        assert literal in ("127.0.0.1", "::1") and declared["taken"] == []
        assert not _another_can_listen(literal, declared["port"])
        assert not _another_can_listen("127.0.0.1", declared["port"])
        if _has_v6_loopback():
            assert not _another_can_listen("::1", declared["port"])
    finally:
        _close(sockets)


def test_a_loopback_address_somebody_holds_is_said_to_be_taken():
    other = socket.socket()
    other.bind(("127.0.0.1", 0))
    other.listen()
    port = other.getsockname()[1]
    try:
        sockets, declared = listeners.hold(OTHER, port)
        _close(sockets)
        assert declared["taken"] == [f"127.0.0.1:{port}"] and "127.0.0.1" not in declared["addresses"]
    finally:
        other.close()


def test_where_the_host_itself_cannot_be_bound_the_start_fails_as_before():
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        with pytest.raises(OSError):
            listeners.hold("127.0.0.1", other.getsockname()[1])


def test_a_machine_without_an_ipv6_loopback_is_not_called_taken(monkeypatch):
    real = listeners._listen

    def none_of_v6(family, sockaddr):
        if family == socket.AF_INET6:
            raise OSError(errno.EADDRNOTAVAIL, "Cannot assign requested address")
        return real(family, sockaddr)
    monkeypatch.setattr(listeners, "_listen", none_of_v6)
    sockets, declared = listeners.hold("127.0.0.1", _free_port())
    _close(sockets)
    assert declared["taken"] == [] and declared["addresses"] == ["127.0.0.1"]


def test_elsewhere_than_linux_the_loopbacks_are_bound_beside_a_wildcard(monkeypatch):
    asked = []

    class Fake:
        def getsockname(self):
            return ("x", 8000)

        def close(self):
            pass
    monkeypatch.setattr(listeners, "_listen", lambda family, sockaddr: asked.append(sockaddr[0]) or Fake())
    monkeypatch.setattr(listeners.sys, "platform", "darwin")
    listeners.hold("0.0.0.0", 8000)
    assert asked == ["0.0.0.0", "127.0.0.1", "::1"]
    asked.clear()
    monkeypatch.setattr(listeners.sys, "platform", "linux")
    listeners.hold("0.0.0.0", 8000)
    assert asked == ["0.0.0.0", "::1"], "0.0.0.0 covers 127.0.0.1 there"


@pytest.mark.parametrize("host, declared, url", [
    ("10.1.2.3", {"addresses": ["10.1.2.3", "127.0.0.1", "::1"], "port": 8000, "taken": []}, "http://127.0.0.1:8000"),
    ("lab.example.org", {"addresses": ["10.1.2.3", "127.0.0.1"], "port": 8000, "taken": []}, "http://127.0.0.1:8000"),
    ("localhost", {"addresses": ["127.0.0.1", "::1"], "port": 8000, "taken": []}, "http://127.0.0.1:8000"),
    ("::", {"addresses": ["::", "127.0.0.1"], "port": 8001, "taken": []}, "http://127.0.0.1:8001"),
    ("::1", {"addresses": ["::1"], "port": 8000, "taken": []}, "http://[::1]:8000"),
    ("0.0.0.0", None, "http://127.0.0.1:8000"), ("localhost", None, "http://127.0.0.1:8000"),
    ("127.0.0.2", None, "http://127.0.0.2:8000"), ("::1", None, "http://[::1]:8000")])
def test_the_run_files_address_is_a_literal_this_server_holds(host, declared, url):
    config = {"host": host, "port": 8000, **({listeners.KEY: declared} if declared else {})}
    assert owner.local_url(config) == url


def test_over_tls_it_is_the_listeners_own_address():
    declared = {"addresses": ["10.1.2.3", "127.0.0.1"], "port": 8443, "taken": []}
    assert owner.local_url({"host": "node7", "https_enabled": True, listeners.KEY: declared}) == "https://10.1.2.3:8443"


@pytest.mark.parametrize("config", [{"host": "10.1.2.3"}, {"host": "lab.example.org"}])
def test_without_a_declaration_a_host_that_is_not_loopback_leaves_agents_off(tmp_path, config):
    app = make_agent_app(tmp_path, auth=False, **config)
    assert "annzarro_agent" not in app.extensions and not list((tmp_path / "state" / "run").glob("agent-*.json"))


def test_a_taken_loopback_leaves_agents_off_and_no_run_file(tmp_path, caplog):
    app = make_agent_app(tmp_path, auth=False,
                         **{listeners.KEY: {"addresses": ["10.1.2.3"], "port": 8000, "taken": ["127.0.0.1:8000"]}})
    assert "annzarro_agent" not in app.extensions and not list((tmp_path / "state" / "run").glob("agent-*.json"))


def test_the_port_used_last_time_is_named_when_another_program_holds_it(tmp_path):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        last = other.getsockname()[1]
        assert listeners.note_port(tmp_path, last) is None, "nothing remembered yet"
        said = listeners.note_port(tmp_path, _free_port())       # not the next one: an AnnZarro on ``last`` would have its agents' entrance there
        assert said == (f"Port {last}, used last time, is held by another program. AnnZarro is on "
                        f"{int((tmp_path / 'agent-last-port').read_text())}. A tunnel to {last} now leads to that program.")
    assert listeners.note_port(tmp_path, _free_port()) is None, "a free old port is nothing to say"


# ---- a real start ------------------------------------------------------------------------------------------------------------

def _start(tmp_path, host, port, *extra):
    env = {**os.environ, "ANNZARRO_HEADLESS": "1", "HOME": str(tmp_path / "home"), "ANNZARRO_EXIT_WITH_PARENT": str(os.getpid())}
    state = tmp_path / "state"
    if not state.exists():
        state.mkdir(mode=0o700)
    (tmp_path / "data").mkdir(exist_ok=True)
    log = open(tmp_path / "start.log", "w")
    process = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", host, "--port", str(port), "--auth-disabled",
                                "--agents", "--no-browser", "--data-dir", str(tmp_path / "data"), "--state-dir", str(state), *extra],
                               env=env, stdout=log, stderr=subprocess.STDOUT)
    return process, state, log


def _answers(address, port, process, log_path):
    url = f"http://{'[' + address + ']' if ':' in address else address}:{port}/api/v1/agent/hello"
    for _ in range(150):
        assert process.poll() is None, log_path.read_text()[-3000:]
        try:
            with urllib.request.urlopen(url, timeout=2) as reply:
                return json.load(reply)
        except OSError:
            time.sleep(0.2)
    raise AssertionError(log_path.read_text()[-3000:])


@pytest.mark.parametrize("host", [OTHER, "0.0.0.0", "localhost"])
def test_a_start_holds_the_run_files_address(tmp_path, host):
    port = _free_port()
    process, state, log = _start(tmp_path, host, port)
    try:
        _answers("127.0.0.1", port, process, tmp_path / "start.log")
        [run] = (state / "run").glob("agent-*.json")
        record = json.loads(run.read_text())
        assert record["url"] == f"http://127.0.0.1:{port}" and record["port"] == port and record["pid"] == process.pid
        assert not _another_can_listen("127.0.0.1", port)
        if _has_v6_loopback():
            assert not _another_can_listen("::1", port)
    finally:
        process.terminate()
        process.wait(timeout=20)
        log.close()


def test_a_start_with_its_loopback_taken_has_no_agent_features_and_says_so(tmp_path):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = other.getsockname()[1]
        process, state, log = _start(tmp_path, OTHER, port)
        try:
            for _ in range(150):
                said = (tmp_path / "start.log").read_text()
                if f"127.0.0.1:{port} is held by another program" in said and "Serving on" in said:
                    break
                assert process.poll() is None, said[-3000:]
                time.sleep(0.2)
            assert f"Agent features are off: 127.0.0.1:{port} is held by another program." in said, said[-3000:]
            assert not list((state / "run").glob("agent-*.json"))
        finally:
            process.terminate()
            process.wait(timeout=20)
            log.close()


# ---- gunicorn, which binds by itself ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("host, bound", [("127.0.0.1", ["127.0.0.1:{p}"]), ("0.0.0.0", ["0.0.0.0:{p}"]),
                                         ("127.0.0.2", ["127.0.0.2:{p}", "127.0.0.1:{p}"])])      # names it only: nothing binds it
def test_gunicorn_is_given_the_loopbacks_to_listen_on(host, bound):
    port = _free_port()
    bind, taken = listeners.with_loopbacks(host, port)
    extra = ["[::1]:{p}"] if _has_v6_loopback() else []
    if host == "0.0.0.0" and not sys.platform.startswith("linux"):
        bound = bound + ["127.0.0.1:{p}"]           # only Linux's wildcard is taken to cover the loopback (listeners.py)
    assert bind == [b.format(p=port) for b in bound + extra] and taken == []


def test_what_gunicorn_declares_is_what_its_sockets_say(monkeypatch):
    monkeypatch.setattr(listeners, "_dual_stack", lambda: True)
    assert listeners.declaration([("10.1.2.3", 8000), ("127.0.0.1", 8000)]) == \
        {"addresses": ["10.1.2.3", "127.0.0.1"], "port": 8000, "taken": []}
    assert listeners.declaration([("::", 8000, 0, 0)])["addresses"] == ["::", "0.0.0.0"]
    assert listeners.literal_for(listeners.declaration([("10.1.2.3", 8000)])) is None, "a --bind of its own leaves agents off"


#: Loaded by every Python of a start (``serve`` replaces itself with gunicorn, whose workers are forks): SIGPROF, which gunicorn leaves alone,
#: then prints the stacks of all threads and ends nothing. Another ``sitecustomize`` is loaded as it would be without this one.
SHOWS_STACKS = """import faulthandler, os, signal, sys
faulthandler.register(signal.SIGPROF, file=open(os.environ["ANNZARRO_TEST_STACKS"], "a"), all_threads=True)
sys.path.remove(os.path.dirname(__file__))
ours = sys.modules.pop("sitecustomize")
try:
    import sitecustomize
except ImportError:
    sys.modules["sitecustomize"] = ours          # there is no other, and the import of this one still looks for it
"""


def _shows_stacks(folder):
    """The environment of a start whose end :func:`_end` waits for."""
    (folder / "at-start").mkdir()
    (folder / "at-start" / "sitecustomize.py").write_text(SHOWS_STACKS)
    return {"PYTHONPATH": os.pathsep.join(filter(None, [str(folder / "at-start"), os.environ.get("PYTHONPATH")])), "ANNZARRO_TEST_STACKS": str(folder / "stacks.txt")}


def _end(process, folder, limit=30, look=25):
    """Stop a start and wait ``limit`` seconds for its end. After ``look`` seconds, while its workers are still there, their stacks and its own are taken."""
    began, stacks = time.monotonic(), folder / "stacks.txt"
    process.terminate()
    with contextlib.suppress(subprocess.TimeoutExpired):
        return process.wait(timeout=look)
    family = [psutil.Process(process.pid)]
    with contextlib.suppress(psutil.Error):
        family = family[0].children(recursive=True) + family
    for one in family:
        with contextlib.suppress(psutil.Error):
            with open(stacks, "a") as out:
                out.write(f"\n== {'the master' if one.pid == process.pid else 'a worker'}, process {one.pid}, {one.status()}, {time.monotonic() - began:.1f} s after the stop\n")
            one.send_signal(signal.SIGPROF)
            time.sleep(0.3)
    seen = f"{stacks.read_text()}\n== the end of start.log\n{(folder / 'start.log').read_text()[-3000:]}"
    try:
        code = process.wait(timeout=max(0, limit - (time.monotonic() - began)))
        warnings.warn(f"the server took {time.monotonic() - began:.1f} s to end\n{seen}", stacklevel=2)
        return code
    except subprocess.TimeoutExpired:
        for one in family:
            with contextlib.suppress(psutil.Error):
                one.kill()
        process.wait(timeout=10)
        raise AssertionError(f"the server had not ended {limit} s after its stop\n{seen}") from None


def _ended(process):
    """Whether a process is gone, or dead and not yet waited for. It can go between the two questions."""
    try:
        return not process.is_running() or process.status() in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD)
    except psutil.NoSuchProcess:
        return True


@pytest.mark.skipif(os.name == "nt", reason="a process that has ended and is not waited for is not there")
def test_a_process_has_ended_also_where_it_goes_between_two_questions(monkeypatch):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        seen = psutil.Process(child.pid)
        assert not _ended(seen), "it is alive"
    finally:
        child.kill()
    until = time.monotonic() + 10
    while seen.status() != psutil.STATUS_ZOMBIE and time.monotonic() < until:
        time.sleep(0.01)
    assert seen.status() == psutil.STATUS_ZOMBIE and _ended(seen)
    monkeypatch.setattr(seen, "is_running", lambda: child.wait(10) is not None)        # there at this question, gone at the next
    assert _ended(seen)
    monkeypatch.undo()
    assert not seen.is_running() and _ended(seen)


@pytest.mark.skipif(os.name == "nt", reason="gunicorn, its forks and SIGPROF are not there")
def test_a_server_that_does_not_end_is_shown_with_the_stacks_of_its_workers(tmp_path):
    code = """import os, signal, threading, time
def held_in_the_worker(): time.sleep(60)
def held_in_the_master(): time.sleep(60)
signal.signal(signal.SIGTERM, signal.SIG_IGN)
if os.fork() == 0:
    threading.Thread(target=held_in_the_worker, daemon=True).start()
    print("up", flush=True)
    time.sleep(60)
held_in_the_master()"""
    with open(tmp_path / "start.log", "w") as log:
        process = subprocess.Popen([sys.executable, "-c", code], env={**os.environ, **_shows_stacks(tmp_path)}, stdout=log, stderr=subprocess.STDOUT)
        until = time.monotonic() + 20
        while "up" not in (tmp_path / "start.log").read_text() and time.monotonic() < until:
            time.sleep(0.05)
        [worker] = psutil.Process(process.pid).children()
        with pytest.raises(AssertionError) as said:
            _end(process, tmp_path, limit=3, look=1)
    shown = str(said.value)
    assert shown.index("a worker, process") < shown.index("in held_in_the_worker") < shown.index("the master, process") < shown.index("in held_in_the_master")
    assert shown.splitlines()[-1] == "up" and "Error in sitecustomize" not in shown and process.poll() is not None
    until = time.monotonic() + 10       # nothing waits for the worker's end: its kill may still be under way
    while not _ended(worker) and time.monotonic() < until:
        time.sleep(0.05)
    assert _ended(worker)


def test_a_serve_start_holds_the_run_files_address(tmp_path):
    pytest.importorskip("gunicorn")
    port = _free_port()
    (tmp_path / "state").mkdir(mode=0o700)
    (tmp_path / "data").mkdir()
    env = {**os.environ, "HOME": str(tmp_path / "home"), "ANNZARRO_EXIT_WITH_PARENT": str(os.getpid()),
           "ANNZARRO_SERVER_HOST": OTHER, "ANNZARRO_SERVER_PORT": str(port), "ANNZARRO_AUTH_DISABLED": "1",
           "ANNZARRO_AGENT_CONNECTIONS": "1", "ANNZARRO_SERVER_STATE_DIR": str(tmp_path / "state"),
           "ANNZARRO_SERVER_DATA_DIR": str(tmp_path / "data"), **_shows_stacks(tmp_path)}
    env.pop("ANNZARRO_HOME", None)          # the suite's own state folder; this start names one
    log = open(tmp_path / "start.log", "w")
    process = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "serve"], env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        _answers("127.0.0.1", port, process, tmp_path / "start.log")
        [run] = (tmp_path / "state" / "run").glob("agent-*.json")
        assert json.loads(run.read_text())["url"] == f"http://127.0.0.1:{port}"
        assert not _another_can_listen("127.0.0.1", port)
    finally:
        _end(process, tmp_path)
        log.close()


# ---- what is opened, and what the page shows, when agent features are off ------------------------------------------------------

def test_with_the_loopback_taken_the_browser_is_sent_to_an_address_the_server_holds(tmp_path, monkeypatch):
    """Agents off because 127.0.0.1 is another program's: opening that address would open the other program."""
    import webbrowser
    from annzarro.server.server import open_in_browser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)
    app = make_agent_app(tmp_path, agent={"connections": False},
                         **{listeners.KEY: {"addresses": ["127.0.0.2"], "port": 8765, "taken": ["127.0.0.1:8765"]}})
    open_in_browser(app, app.config, "http", 8765, wait=0)
    assert opened == ["http://127.0.0.2:8765/"]


def test_a_page_has_no_agent_script_where_agent_features_are_off(tmp_path):
    """Configured is not the same as on: a state directory others can write leaves them off, and the page holds no agent interface."""
    state = tmp_path / "open-state"
    state.mkdir()
    os.chmod(state, 0o770)
    app = make_agent_app(tmp_path, state_dir=str(state))
    assert "annzarro_agent" not in app.extensions
    assert "js/agents/boot.js" not in app.test_client().get("/").get_data(as_text=True)
    on = make_agent_app(tmp_path / "on")
    assert "js/agents/boot.js" in on.test_client().get("/").get_data(as_text=True)


# ---- L27: a name that resolves to a family this machine lacks ----------------------------------------------------------------

def _no_v6(monkeypatch):
    real = listeners._listen

    def none_of_v6(family, sockaddr):
        if family == socket.AF_INET6:
            raise OSError(errno.EADDRNOTAVAIL, "Cannot assign requested address")
        return real(family, sockaddr)
    monkeypatch.setattr(listeners, "_listen", none_of_v6)
    monkeypatch.setattr(listeners.socket, "getaddrinfo", lambda host, port, **kw:
                        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
                         (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", port, 0, 0))] if host == "localhost" else
                        [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", (host, port, 0, 0))] if ":" in host else
                        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, port))])


def test_a_host_name_with_a_missing_family_is_served_on_the_address_there_is(monkeypatch):
    _no_v6(monkeypatch)
    assert listeners.servable("localhost") == "127.0.0.1"
    assert listeners.servable("127.0.0.1") == "127.0.0.1" and listeners.servable("0.0.0.0") == "0.0.0.0"
    assert listeners.servable("::1") == "::1", "nothing of it can be served: the start fails and says so, as before"


def test_a_start_without_agents_on_localhost_serves_where_there_is_no_ipv6_loopback(tmp_path, monkeypatch):
    from annzarro.server import server
    _no_v6(monkeypatch)
    served = []
    monkeypatch.setattr(server, "_serve_with_waitress", lambda app, host, port, *a, **k: served.append((host, k.get("sockets"))))
    monkeypatch.setenv("ANNZARRO_HEADLESS", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    server.run_server(config={"auth_enabled": False, "agent": {"connections": False}}, host="localhost", port=_free_port(),
                      data_dir=str(tmp_path), no_browser=True)
    assert served == [("127.0.0.1", None)]
