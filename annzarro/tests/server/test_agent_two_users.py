"""An agent that is connected by a key of its own, and somebody else on the same computer (contract 0.10.0, 5.1, 6.4, 7.2 and T3).

What the other one tries is written once, in :func:`tries_everything`. ``test_a_second_account_...`` runs it as another operating-system
account and needs one (``needs_second_user``; the job ``two-users`` has it). ``test_another_home_...`` runs it for this account from a home
folder of its own: what the ports tell is then shown as well, and instead of a refused read the modes of every file are looked at."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from annzarro.agent import fingerprint, wire
from annzarro.server.agent import activity, store
from annzarro.tests.agent.bridge.prompt_world import CODE, INITIALIZE, INITIALIZED, WHOAMI, Started, free_port
from annzarro.tests.server.test_agent_owner import BIND, READ, REPO, WATCHED_CLI, as_second, needs_second_user
from annzarro.tests.server.test_listeners import _has_v6_loopback

NAME = "Agent A"
API = "/api/v1/agent/"
#: its argument: ``[[address, method, path, body], ...]``; prints ``[[status, body], ...]``. A stranger need not look at the certificate
ASK_ALL = """import json, ssl, sys, urllib.error, urllib.request
context, answers = ssl._create_unverified_context(), []
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
for base, method, path, body in json.loads(sys.argv[1]):
    request = urllib.request.Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        reply = opener.open(request, timeout=20)
    except urllib.error.HTTPError as refused:
        reply = refused
    answers.append([reply.status, json.loads(reply.read() or b"null")])
print(json.dumps(answers))"""


class SecondAccount:
    """The other operating-system account, with a home folder that it made itself."""
    other = True

    def __init__(self):
        made = self.python("import tempfile; print(tempfile.mkdtemp(prefix='az-stranger-', dir='/tmp'))")
        assert made.returncode == 0, made.stderr
        self.home = made.stdout.strip()

    def run(self, *argv):
        return as_second(*argv)

    def python(self, script, *args):
        return self.run(sys.executable, "-I", "-c", script, *args)

    def annzarro(self, *args, **env):
        settings = {"HOME": self.home, "PYTHONPATH": REPO, **env}
        return self.run("env", *(f"{k}={v}" for k, v in settings.items()), sys.executable, "-c", WATCHED_CLI, *args)

    def messages(self, started, **env):
        """What ``annzarro mcp`` answers here to the messages that get the user's agent its data. ``sh`` gives them: ``as_second`` has no stdin."""
        settings = {"HOME": self.home, "PYTHONPATH": REPO, **env}
        sent = "\n".join(json.dumps(m) for m in (INITIALIZE, INITIALIZED, WHOAMI))
        return self.run("env", *(f"{k}={v}" for k, v in settings.items()), "sh", "-c", 'printf "%s\\n" "$1" | "$2" -c "$3" mcp --connect "$4" --name "$5"',
                        "sh", sent, sys.executable, WATCHED_CLI, started.address, NAME)

    def close(self):
        self.python("import shutil, sys; shutil.rmtree(sys.argv[1])", self.home)


class OtherHome(SecondAccount):
    """This account with another home folder: it knows nothing of the agent but what the ports and the command line show."""
    other = False

    def __init__(self, home):
        home.mkdir(mode=0o700)
        self.home = str(home)

    def run(self, *argv):
        env = {k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_") and not k.lower().endswith("_proxy")}
        return subprocess.run(argv, cwd="/", env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=100)

    def close(self):
        pass


def connected(started):
    """The user's agent, connected from a prompt through the entrance; returns the prompt's string."""
    text = started.prompt()
    first = started.connect(text, NAME)
    assert first.returncode == 0, first.stderr[-3000:]
    started.paste(CODE.search(first.stdout).group())
    second = started.connect(text, NAME)
    assert second.returncode == 0 and f"Connected as '{NAME}'" in second.stdout, second.stdout + second.stderr
    return text


def answers(started):
    _, told = started.mcp(INITIALIZE, INITIALIZED, WHOAMI, name=NAME)
    return told["result"]["isError"] is False and told["result"]["structuredContent"]["datasets"] == ["a.zarr"]


def private_folders(started):
    """The folders the contract names, and what must be among their files."""
    return {started.state / "agent-identity": {".key", ".crt", ".json"}, started.state / "run": {".json"},
            started.folder / "home" / ".annzarro-agent" / "agents": {".key", ".crt", ".json", ".lock"}}


def private_files(started):
    """Every file AnnZarro and the helper wrote."""
    found = sorted(f for folder in (started.state, started.folder / "home") for f in folder.rglob("*") if f.is_file() and f.name != "control")
    for folder, ends in private_folders(started).items():
        assert ends <= {f.suffix for f in found if f.parent == folder}, (folder, found)
    return found


def contents(started):
    """Of the files about agents; AnnZarro writes its log and its list of the datasets at any time."""
    folders = private_folders(started)
    found = {str(f): f.read_bytes() for f in private_files(started)
             if f.parent in folders or f.parent == started.state and f.name in (store.FILE, activity.FILE)}
    assert len([f for f in found if Path(f).parent == started.state]) == 2, found.keys()
    return found


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def tries_everything(started, stranger):
    text = connected(started)
    run = json.loads(next((started.state / "run").glob("agent-*.json")).read_text(encoding="utf-8"))
    ports = {"page": started.port, "entrance": urlsplit(run["entrance"]).port}
    grants = started.grants()
    assert list(grants) == [NAME]
    before = contents(started)

    # the files
    for folder in (started.state, started.folder / "home"):
        folder.chmod(0o755)                              # what keeps the other one out must be what AnnZarro wrote
    control = started.state / "control"
    control.write_text("x", encoding="utf-8")
    control.chmod(0o644)
    if stranger.other:
        assert stranger.python(READ, str(control)).returncode == 0, "the control: the other account reaches the state folder"
        assert [str(f) for f in private_files(started) if stranger.python(READ, str(f)).returncode != 13] == [], "readable by the other account"
    assert mode(control) & 0o077, "the control: an open file is seen as one"
    assert [(str(f), oct(mode(f))) for f in private_files(started) if mode(f) & 0o177] == [], "a file that is not closed"
    assert [(str(f), oct(mode(f))) for f in private_folders(started) if mode(f) & 0o777 != 0o700] == [], "a folder that is not closed"

    # the ports
    guess = {"nonce": "0" * 32, "proof": "0" * 64}
    key = {"name": NAME, "key": "AAAA", **guess}
    asked = [
        ("page", "GET", API + "state", None, 403, "locked"), ("page", "POST", API + "prompt", {}, 403, "locked"),
        ("page", "POST", API + "requests", {}, 403, "locked"), ("page", "POST", API + "revoke-all", {}, 403, "locked"),
        ("page", "POST", wire.LOCAL_UNLOCK_PATH, guess, 404, "not_found"), ("page", "POST", wire.LOCAL_CONNECT_PATH, key, 404, "not_found"),
        ("page", "POST", wire.COLLECT_PATH, {}, 200, None),
        ("entrance", "GET", API + "state", None, 404, "not_found"), ("entrance", "POST", API + "prompt", {}, 404, "not_found"),
        ("entrance", "GET", "/api/v1/config", None, 404, "not_found"),
        ("entrance", "POST", wire.LOCAL_UNLOCK_PATH, guess, 403, "bad_proof"), ("entrance", "POST", wire.LOCAL_CONNECT_PATH, key, 403, "bad_proof"),
        ("entrance", "POST", wire.MCP_PATH, WHOAMI, 401, "no_certificate"), ("entrance", "POST", wire.COLLECT_PATH, {}, 200, None)]
    bases = {"page": started.address, "entrance": f"https://127.0.0.1:{ports['entrance']}"}
    said = stranger.python(ASK_ALL, json.dumps([(bases[port], method, path, body) for port, method, path, body, *_ in asked]))
    assert said.returncode == 0, said.stderr[-3000:]
    for (port, method, path, _, status, word), (got, told) in zip(asked, json.loads(said.stdout), strict=True):
        assert (got, told.get("error")) == (status, word), (port, method, path, told)
    hosts = ["127.0.0.1", *(["::1"] if _has_v6_loopback() else [])]
    for what, port in ports.items():
        for host in hosts:
            assert stranger.python(BIND, host, str(port)).stdout.strip() == "EADDRINUSE", (what, host)

    # the helper: the same prompt (a command line can be seen by everybody on the computer) and the same name, in the stranger's own home.
    # By the page's port, where a question nobody pasted the code of is answered at once; the entrance holds it for 25 s
    said = fingerprint.read_connect_string(text)
    seen = fingerprint.connect_string(said.fingerprint, said.invitation, free_port())
    for turn in ("a new request", "the same one, which waits"):
        own = stranger.annzarro("agent", "connect", started.address, seen, "--name", NAME)
        assert own.returncode == 0 and "onnected as" not in own.stdout, (turn, own.stdout, own.stderr[-2000:])
        assert CODE.search(own.stdout), (turn, own.stdout)
    told = stranger.messages(started)
    replies = [json.loads(line) for line in told.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2] and "a.zarr" not in told.stdout, (told.stdout, told.stderr[-2000:])
    assert "error" in replies[1] or replies[1]["result"]["isError"] is True, replies[1]          # the helper answers `initialize` itself
    if stranger.other:
        for refused in (stranger.annzarro("agent", "connect", "--local", "--state-dir", str(started.state), "--name", NAME),
                        stranger.annzarro("agent", "unlock", "--state-dir", str(started.state)),
                        stranger.messages(started, ANNZARRO_AGENT_HOME=str(started.folder / "home" / ".annzarro-agent"))):
            assert refused.returncode != 0 and "Traceback" not in refused.stderr, (refused.args, refused.returncode, refused.stderr[-2000:])
            assert "TRIED" not in refused.stderr, (refused.args, "something of it was sent")

    assert contents(started) == before, "something of the stranger's changed a file of the user's"
    assert started.grants() == grants
    assert answers(started), "the user's agent works as before"
    started.stop()
    for what, port in ports.items():
        for host in hosts:
            assert stranger.python(BIND, host, str(port)).stdout.strip() == "bound", ("the control: free once the server is gone", what, host)


@pytest.fixture(autouse=True)
def usual_umask():
    """A file its writer does not close is then readable by everybody."""
    before = os.umask(0o022)
    yield
    os.umask(before)


def test_a_second_account_gets_nothing_of_a_connected_agent():
    needs_second_user()
    base = Path(tempfile.mkdtemp(prefix="az-two-key-", dir="/tmp"))     # pytest's own folders are closed to every other account
    base.chmod(0o755)
    started = stranger = None
    try:
        stranger, started = SecondAccount(), Started(base / "user")
        started.folder.chmod(0o755)
        tries_everything(started, stranger)
    finally:
        if started is not None:
            started.stop()
        if stranger is not None:
            stranger.close()
        shutil.rmtree(base, ignore_errors=True)


@pytest.mark.skipif(sys.platform == "win32", reason="file modes are those of Linux and macOS")
def test_another_home_of_this_account_gets_nothing_of_a_connected_agent_and_every_file_is_closed(tmp_path):
    started = Started(tmp_path / "user")
    try:
        tries_everything(started, OtherHome(tmp_path / "stranger"))
    finally:
        started.stop()
