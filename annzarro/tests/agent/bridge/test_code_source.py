"""Where ``agent connect`` takes the pairing code from: never a command line (M2-CONTRACT 3k item 1).

A command line is readable by every user of the computer, a shell's included. The way the Connect text leads with is
``--code-file``: the bridge makes a private folder, the agent writes the code there with its file tool.
"""
import json
import os
import pty
import select
import stat
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from annzarro.agent.bridge import command, mcp_stdio
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import CODE, INSTANCE, StubAnnZarro, make_ca, StubProxy

SHORT = INSTANCE[:8]
REPO = Path(__file__).resolve().parents[4]
EXPOSED = ("The code file could be read by other users of this computer, so the code was not used. Ask the user for a new "
           "code and run this command again.")
ON_THE_LINE = ("A code on the command line can be read by other users of this computer. Ask the user for a new code and use "
               "--code-file.")


@pytest.fixture(autouse=True)
def agent_home(monkeypatch, tmp_path):
    monkeypatch.setattr(mcp_stdio, "PROVE_ON_LOOPBACK", True)      # the stub is plain loopback (test_connect.py)
    monkeypatch.setenv("ANNZARRO_AGENT_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture
def folder(agent_home):
    return agent_home / "agents" / "pairing"


@pytest.fixture
def stub():
    s = StubAnnZarro()
    yield s
    s.stop()


class _Stdin:
    def __init__(self, text="", tty=False):
        self.text, self.tty = text, tty

    def readline(self):
        return self.text

    def isatty(self):
        return self.tty


def _connect(stub, *extra):
    return main(["agent", "connect", stub.url, "--instance", SHORT, *extra])


def _sent_codes(stub):
    return [json.loads(r["body"])["code"] for r in stub.requests if r["path"].endswith("/pair")]


def _mode(path):
    return stat.S_IMODE(path.lstat().st_mode)


def _first_run(stub, folder, capsys):
    assert _connect(stub, "--code-file") == 0
    out = capsys.readouterr().out
    path = folder / f"{SHORT}.code"
    assert str(path) in out and "file-writing tool, not with a shell command" in out and "run this command again" in out
    return path


def test_the_first_run_makes_a_private_folder_prints_the_path_and_sends_nothing(stub, folder, capsys):
    path = _first_run(stub, folder, capsys)
    assert _mode(folder) == 0o700 and not path.exists() and stub.requests == []


def test_the_first_run_clears_what_was_left_in_the_folder(stub, folder, capsys):
    folder.mkdir(parents=True, mode=0o700)
    os.chmod(folder.parent, 0o700)
    (folder / "aaaaaaaa.code").write_text("left over")
    _first_run(stub, folder, capsys)
    assert list(folder.iterdir()) == []


def test_the_second_run_pairs_and_the_file_is_gone_before_the_first_request(stub, folder, capsys, monkeypatch):
    path = _first_run(stub, folder, capsys)
    path.write_text(CODE + "\n")
    os.chmod(path, 0o644)                               # what a file tool writes: the folder is what closes it
    seen = []
    from annzarro.agent.bridge import transport
    real = transport.Connection.request
    monkeypatch.setattr(transport.Connection, "request", lambda self, *a, **k: seen.append(path.exists()) or real(self, *a, **k))
    assert _connect(stub, "--code-file") == 0
    assert _sent_codes(stub) == [CODE] and seen and not any(seen) and not path.exists()


def test_a_folder_open_to_others_sends_nothing_removes_the_file_and_closes_the_folder(stub, folder, capsys):
    path = _first_run(stub, folder, capsys)
    path.write_text(CODE)
    os.chmod(folder, 0o755)
    assert _connect(stub, "--code-file") == 1
    assert EXPOSED in capsys.readouterr().err
    assert not path.exists() and _mode(folder) == 0o700 and stub.requests == []


@pytest.mark.parametrize("what", ["link to a file", "a folder", "longer than 64 bytes"])
def test_what_is_not_a_small_plain_file_is_not_read(stub, folder, capsys, tmp_path, what):
    path = _first_run(stub, folder, capsys)
    target = tmp_path / "elsewhere"
    target.write_text(CODE)
    if what == "link to a file":
        path.symlink_to(target)
    elif what == "a folder":
        path.mkdir()
    else:
        path.write_text(CODE + " " * 64)
    assert _connect(stub, "--code-file") == 1
    assert "not used" in capsys.readouterr().err and stub.requests == []
    assert target.read_text() == CODE, "a link's target is left alone"


def test_a_link_in_place_of_the_folder_is_refused(stub, folder, capsys, tmp_path):
    other = tmp_path / "other"
    other.mkdir(mode=0o700)
    (other / f"{SHORT}.code").write_text(CODE)
    folder.parent.mkdir(parents=True, mode=0o700)
    folder.symlink_to(other)
    assert _connect(stub, "--code-file") == 1
    assert "not used" in capsys.readouterr().err and stub.requests == []
    assert (other / f"{SHORT}.code").exists()


def test_a_file_of_another_owner_is_refused(stub, folder, capsys, monkeypatch):
    path = _first_run(stub, folder, capsys)
    path.write_text(CODE)
    real = os.fstat

    class Foreign:
        def __init__(self, st):
            self.st_mode, self.st_size, self.st_uid = st.st_mode, st.st_size, st.st_uid + 1
    monkeypatch.setattr(os, "fstat", lambda fd: Foreign(real(fd)))
    assert _connect(stub, "--code-file") == 1
    assert stub.requests == []


def test_a_file_older_than_the_codes_ten_minutes_is_removed_and_the_step_starts_again(stub, folder, capsys):
    path = _first_run(stub, folder, capsys)
    path.write_text(CODE)
    old = time.time() - 601
    os.utime(path, (old, old))
    _first_run(stub, folder, capsys)
    assert not path.exists() and stub.requests == []


def test_windows_refuses_the_code_file_and_names_the_prompt(stub, capsys, monkeypatch):
    monkeypatch.setattr(command, "WINDOWS", True)
    assert _connect(stub, "--code-file") == 2
    assert "terminal" in capsys.readouterr().err and stub.requests == []


def test_code_stdin_reads_one_line(stub, monkeypatch):
    monkeypatch.setattr("sys.stdin", _Stdin(CODE + "\n"))
    assert _connect(stub, "--code-stdin") == 0
    assert _sent_codes(stub) == [CODE]


def test_with_no_code_option_and_no_terminal_nothing_is_read_or_sent(stub, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", _Stdin(CODE + "\n"))      # a pipe without --code-stdin is not read
    monkeypatch.setenv("ANNZARRO_PAIRING_CODE", CODE)           # no environment variable carries a code
    assert _connect(stub) == 2
    assert "--code-file" in capsys.readouterr().err and stub.requests == []


@pytest.mark.parametrize("line", ["", "\n", "nonsense\n", "nonsense-nonsense-x\n"])
def test_an_empty_or_malformed_code_is_refused_without_echoing_it(stub, monkeypatch, capsys, line):
    monkeypatch.setattr("sys.stdin", _Stdin(line))
    assert _connect(stub, "--code-stdin") == 1
    err = capsys.readouterr().err
    assert "16 letters and digits in four groups" in err and "nonsense" not in err and stub.requests == []


@pytest.mark.parametrize("extra", [["--code", CODE], [f"--code={CODE}"]])
def test_a_code_on_the_command_line_is_not_used(stub, capsys, extra):
    assert _connect(stub, *extra) == 2
    out = capsys.readouterr()
    assert ON_THE_LINE in out.err and CODE not in out.out + out.err and stub.requests == []


def test_the_removed_option_is_not_offered_in_help(capsys):
    with pytest.raises(SystemExit):
        main(["agent", "connect", "--help"])
    text = capsys.readouterr().out
    assert "--code-file" in text and "--code-stdin" in text and "--code " not in text


@pytest.mark.parametrize("extra", [["--local"], ["--app"]])
@pytest.mark.parametrize("option", ["--code-stdin", "--code-file"])
def test_local_and_app_take_no_code(extra, option, capsys):
    assert main(["agent", "connect", *extra, option]) == 2
    assert "no code" in capsys.readouterr().err


@pytest.mark.parametrize("when", ["before the first run", "after the first run"])
def test_a_folder_where_the_code_file_belongs_is_named_with_the_way_out(stub, folder, capsys, when):
    path = folder / f"{SHORT}.code"
    if when == "after the first run":
        _first_run(stub, folder, capsys)
    else:
        folder.mkdir(parents=True, mode=0o700)
        os.chmod(folder.parent, 0o700)
    path.mkdir()
    (path / "inside").write_text("x")
    old = time.time() - 700
    os.utime(path, (old, old))
    assert _connect(stub, "--code-file") == 1
    err = capsys.readouterr().err
    assert f"`{path}` is a folder" in err and "Remove it" in err and "was removed" not in err
    assert stub.requests == [] and path.is_dir()
    (path / "inside").unlink()
    path.rmdir()                                  # the way out the sentence names
    _first_run(stub, folder, capsys)


@pytest.mark.parametrize("url, sentence", [("remote", "plain HTTP over a network"),
                                           ("loopback", "The code was not sent: this connection is to plain loopback")])
def test_no_code_is_asked_for_where_the_second_run_would_not_send_it(stub, folder, capsys, monkeypatch, url, sentence):
    monkeypatch.setattr(mcp_stdio, "PROVE_ON_LOOPBACK", False)
    proxy, asked = None, []
    words = []
    if url == "remote":          # plain HTTP beyond loopback: the server is asked, and this one (no sign-in) says it does not take it
        proxy = StubProxy(stub.port)
        stub.pairing, stub.transport = "insecure", "http"
        url, words, asked = f"http://annz.example:{stub.port}", ["--proxy", f"http://127.0.0.1:{proxy.port}"], ["/api/v1/agent/hello"]
    url = stub.url if url == "loopback" else url
    words = ["agent", "connect", url, "--instance", SHORT, "--code-file", *words]
    assert main(words) == 1
    out = capsys.readouterr()
    assert sentence in out.err and ".code" not in out.out and not folder.exists() and stub.paths() == asked
    folder.mkdir(parents=True, mode=0o700)        # a code already written is not spent or lost by the refusal
    os.chmod(folder.parent, 0o700)
    (folder / f"{SHORT}.code").write_text(CODE)
    assert main(words) == 1
    assert (folder / f"{SHORT}.code").read_text() == CODE and stub.paths() == asked * 2
    if proxy:
        proxy.stop()


# ------------------------------------------------------------------------ the property: no process argument holds the code

def _argv_of_the_tree(pid):
    top = psutil.Process(pid)
    found = []
    for process in [top, *top.children(recursive=True)]:           # this test's own processes only
        try:
            found += process.cmdline()
        except psutil.NoSuchProcess:
            pass
    return found


@pytest.fixture
def slow_stub(tmp_path):
    """An https stub that holds ``pair`` open until the test has looked at the process list."""
    import threading
    ca, cert, key, _ = make_ca(tmp_path)
    s = StubAnnZarro(tls=(cert, key))
    s.arrived, s.release = threading.Event(), threading.Event()
    handler = s.httpd.RequestHandlerClass
    plain = handler._handle

    def held(self, method):
        if self.path.endswith("/pair"):
            self.server.stub.arrived.set()
            self.server.stub.release.wait(60)
        return plain(self, method)
    s.httpd.RequestHandlerClass = type("Held", (handler,), {"_handle": held})
    s.ca = ca
    yield s
    s.release.set()
    s.stop()


@pytest.mark.parametrize("way", ["--code-file", "--code-stdin", "terminal"])
def test_no_process_argument_holds_the_code_while_the_server_has_it(slow_stub, folder, agent_home, way):
    s = slow_stub
    argv = [sys.executable, "-m", "annzarro.cli", "agent", "connect", s.url, "--instance", SHORT, "--ca", s.ca]
    env = dict(os.environ, ANNZARRO_AGENT_HOME=str(agent_home), PYTHONPATH=str(REPO))
    if way == "terminal":
        pid, fd = pty.fork()
        if pid == 0:
            os.execve(argv[0], argv, env)
        shown = b""
        while b"Pairing code:" not in shown:
            assert select.select([fd], [], [], 60)[0], shown
            shown += os.read(fd, 1024)
        os.write(fd, (CODE + "\n").encode())
    else:
        argv.append(way)
        if way == "--code-file":
            subprocess.run(argv, env=env, check=True, capture_output=True, timeout=60)
            (folder / f"{SHORT}.code").write_text(CODE)
        child = subprocess.Popen(argv, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        pid = child.pid
        if way == "--code-stdin":
            child.stdin.write((CODE + "\n").encode())
        child.stdin.close()
    assert s.arrived.wait(60), "the code reached the server"
    seen = _argv_of_the_tree(pid)
    s.release.set()
    assert any("connect" == word for word in seen), seen
    assert not any(CODE in word for word in seen), seen
    if way == "terminal":
        try:
            while select.select([fd], [], [], 60)[0]:
                more = os.read(fd, 1024)
                if not more:
                    break
                shown += more
        except OSError:              # the child closed the terminal
            pass
        assert os.waitpid(pid, 0)[1] == 0, shown
        assert CODE.encode() not in shown, "the prompt does not echo"
    else:
        assert child.wait(60) == 0, child.stderr.read()
