"""Somebody between the agent and AnnZarro (contract 0.10.0, T1): a relay that passes every byte on, one with a key of its own, and whoever
holds AnnZarro's ports on another computer of a shared home folder or after AnnZarro was killed.

The server is started as the desktop app starts it, the helper is the command an agent runs, and where they are on two computers the helper has
a network of its own (``second_network.py``). Way A is ``--app``, way B the line of a prompt."""
import http.client
import json
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

import pytest

from annzarro.agent import fingerprint
from annzarro.tests.agent.bridge import second_network
from annzarro.tests.agent.bridge.prompt_world import CODE, INITIALIZE, WHOAMI, Started
from annzarro.tests.server.test_agent_desktop_start import APP
from annzarro.tests.server.test_agent_entrance import certificate

needs_network = pytest.mark.skipif(second_network.why_not() is not None, reason=str(second_network.why_not()))
TOKEN = "the-apps-own-request-token-" + "q" * 20
UNLOCK_KEY = re.compile(r"Unlock key[^:]*: (\S+)")


class App(Started):
    """The desktop app's server: the page, and only the page, has the app's request token."""

    def __init__(self, folder):
        super().__init__(folder, **APP, ANNZARRO_REQUIRE_TOKEN=TOKEN)
        self.runs = 0

    def _answers(self):
        try:
            return super()._answers() or urllib.request.urlopen(self.address, timeout=5).status == 200
        except urllib.error.HTTPError as refused:
            return refused.code == 403
        except OSError:
            return False

    @property
    def owner(self):
        return {**self._owner, "X-AnnZarro-Token": TOKEN}

    @owner.setter
    def owner(self, headers):
        self._owner = headers

    @property
    def run_file(self):
        return next((self.state / "run").glob("agent-*.json"))

    @property
    def record(self):
        return json.loads(self.run_file.read_text())

    @property
    def door(self):
        """The port of the entrance."""
        return int(self.record["entrance"].rsplit(":", 1)[1])

    # ---- the user --------------------------------------------------------------------------------------------------------------------------

    def allow(self, name):
        """Allow for the request of way A, as soon as the page shows it."""
        end = time.monotonic() + 60
        while True:
            row = next((g for g in self.poll()["grants"] if (g["name"], g["status"]) == (name, "pending")), None)
            if row:
                return self.ask("POST", f"grants/{row['id']}/allow", {"datasets": ["a.zarr"], "see_view": True, "page": self.page, "version": row["version"]})
            assert time.monotonic() < end, "the request never showed"
            time.sleep(0.1)

    def told(self, seen):
        """For a command that failed: its words, what its own program asked the run file's AnnZarro again, and the server's log."""
        asked = self.helper("agent", "unlock", "--state-dir", str(self.state))
        return "\n".join([seen.out, seen.err, f"unlock now: {asked.returncode} {asked.stderr}", self.log.read_text()[-2000:]])

    # ---- the commands ------------------------------------------------------------------------------------------------------------------------

    def argv(self, what, name, text=None):
        """``text``: the string of a prompt (way B); without one it is way A."""
        where = [self.address] if text else ["--app"]
        more = {"connect": ["agent", "connect", *where, *([text] if text else []), "--name", name],
                "mcp": ["mcp", "--connect", *where, "--name", name],
                "unlock": ["agent", "unlock", "--state-dir", str(self.state)]}[what]
        return [sys.executable, "-m", "annzarro.cli", *more]

    def elsewhere(self, ports, what, name="", text=None):
        """The command on another computer, where ``ports`` are somebody else's."""
        self.runs += 1
        stdin = "".join(json.dumps(m) + "\n" for m in (INITIALIZE, WHOAMI)) if what == "mcp" else ""
        return second_network.run(self.folder / f"run{self.runs}", ports, self.argv(what, name, text), self.env, stdin, cwd=self.folder / "home")

    def connected(self, name, text=None):
        """An agent that is allowed, over the direct way. Returns the prompt's string."""
        if text is None:
            asking = subprocess.Popen(self.argv("connect", name), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.allow(name)
            out, err = asking.communicate(timeout=60)
            assert f"Connected as '{name}'" in out, out + err
            return None
        self.waiting(name, text)
        said = self.connect(text, name)
        assert f"Connected as '{name}'" in said.stdout, said.stdout + said.stderr
        return text

    def waiting(self, name, text=None):
        """An agent whose request the user has seen and which has not collected: pasted on way B, asked on way A."""
        if text:
            self.paste(CODE.search(self.connect(text, name).stdout).group())
            return
        asking = subprocess.Popen(self.argv("connect", name), env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 60
        while not any(g["name"] == name for g in self.poll()["grants"]):
            assert time.monotonic() < end and asking.poll() is None
            time.sleep(0.1)
        asking.kill()                                       # its answer never came; its key and its request are saved
        asking.wait(20)

    def revoke_all(self):
        for row in self.poll()["grants"]:
            if row["status"] in ("allowed", "pending"):
                self.ask("POST", f"grants/{row['id']}/revoke", {})

    def calls(self, seen):
        """The tool's answer of one ``mcp`` command, or the sentence in its place."""
        answer = [json.loads(line) for line in seen.out.splitlines()][-1] if seen.out else {"error": {"message": seen.err}}
        return answer["error"]["message"] if "error" in answer else answer["result"]["structuredContent"]


@pytest.fixture(scope="module")
def started(tmp_path_factory):
    one = App(tmp_path_factory.mktemp("relay"))
    yield one
    one.stop()


@pytest.fixture
def app(started):
    """The server with its run file and the app's endpoint file as it wrote them, and with no agent."""
    kept = {path: path.read_bytes() for path in (started.run_file, started.folder / "home" / ".annzarro" / "agent-endpoint.json")}
    yield started
    for path, data in kept.items():
        path.write_bytes(data)
    started.revoke_all()


@pytest.fixture
def ways_in(started):
    """``port -> how a relay passes it on``, for both ports of AnnZarro. The path of a unix socket has about 100 characters at most, which
    ``tmp_path`` can exceed."""
    with tempfile.TemporaryDirectory(prefix="az-") as folder:
        made = {port: second_network.WayIn(f"{folder}/{port}", port) for port in (started.port, started.door)}
        yield {port: {"relay": one.path} for port, one in made.items()}
        for one in made.values():
            one.close()


def without_the_computer(app):
    """The files as an AnnZarro that does not say which computer it is on, and gives no token of the app, would write them."""
    for path in (app.run_file, app.folder / "home" / ".annzarro" / "agent-endpoint.json"):
        path.write_text(json.dumps({k: v for k, v in json.loads(path.read_text()).items() if k not in ("machine", "request_token")}))


def words_of(app, *more):
    """What a reader of the way must not find."""
    record = app.record
    return [record["instance"], record["secret"], TOKEN, "whoami", "a.zarr", "/mcp", "/api/v1/agent", "nonce", "AZA1", "PRIVATE KEY", *filter(None, more)]


# ---- (a) a relay that passes every byte on ------------------------------------------------------------------------------------------------------

@needs_network
@pytest.mark.parametrize("way", ["A", "B"])
def test_a_relay_at_the_door_passes_everything_and_reads_nothing(app, ways_in, way):
    name, text = f"Relayed {way}", app.prompt() if way == "B" else None
    seen, secrets = [], []
    if way == "A":
        without_the_computer(app)
        unlock = app.elsewhere(ways_in, "unlock")
        secrets.append(UNLOCK_KEY.search(unlock.out).group(1))
        pressed = threading.Thread(target=app.allow, args=(name,))
        pressed.start()
        connect = app.elsewhere(ways_in, "connect", name)
        pressed.join()
        seen += [unlock, connect]
    else:
        first = app.elsewhere(ways_in, "connect", name, text)
        secrets += [CODE.search(first.out).group(), str(fingerprint.read_connect_string(text).invitation)]
        app.paste(secrets[0])
        connect = app.elsewhere(ways_in, "connect", name, text)
        seen += [first, connect]
    assert f"Connected as '{name}'" in connect.out and "Encrypted." in connect.out, app.told(connect)
    call = app.elsewhere(ways_in, "mcp", name, text)
    assert app.calls(call)["datasets"] == ["a.zarr"], call.out + call.err
    for one in [*seen, call]:
        passed = b"".join(one.sent(app.door) + one.answered(app.door))
        assert len(passed) > 1000 and one.sent(app.port) == [], "all of it went to the door"
        assert [w for w in words_of(app, name, *secrets) if w.encode() in passed] == []
    assert app.grants()[name]["way"] == "encrypted"


@needs_network
def test_a_relay_at_the_pages_port_reads_what_passes_and_can_use_none_of_it(app, ways_in):
    """The control of the test above: the same words, the same three commands, and here the relay does find them."""
    name, text = "Read", app.prompt()
    only_the_page = {app.port: ways_in[app.port]}
    first = app.elsewhere(only_the_page, "connect", name, text)
    app.paste(CODE.search(first.out).group())
    second = app.elsewhere(only_the_page, "connect", name, text)
    assert "Not encrypted (http)." in second.out, second.out + second.err
    call = app.elsewhere(only_the_page, "mcp", name, text)
    assert app.calls(call)["datasets"] == ["a.zarr"], call.out + call.err
    asked = [one for run in (first, second, call) for one in run.sent(app.port)]
    read = b"".join(asked + [one for run in (first, second, call) for one in run.answered(app.port)])
    for word in (name, "whoami", "a.zarr", "/mcp", app.record["instance"], fingerprint.read_connect_string(text).invitation):
        assert word.encode() in read, word
    for word in ("PRIVATE KEY", app.record["secret"], TOKEN, "azagt_", "Authorization", "Cookie"):
        assert word.encode() not in read, word

    before, told = app.grants()[name], []
    for request in [*asked, *reversed(asked)]:              # the relay says again all it read, in both orders
        with socket.create_connection(("127.0.0.1", app.port), timeout=20) as sock:
            sock.sendall(request)
            answer = http.client.HTTPResponse(sock)
            answer.begin()
            told.append((request.split(b" ")[1].split(b"?")[0].decode(), answer.status, answer.read()))
    assert {path for path, _, _ in told} >= {"/mcp", "/api/v1/agent/collect", "/api/v1/agent/hello"}
    for path, status, body in told:
        if path == "/api/v1/agent/collect" and status == 200:
            assert json.loads(body) == {"status": "waiting"}, "no certificate, no grant"
        else:
            assert status == 401 and json.loads(body) == {"error": "nonce_refused"} or path == "/api/v1/agent/hello", (path, status, body)
    assert app.grants()[name] == before


# ---- (b) a relay with a key of its own -------------------------------------------------------------------------------------------------------------

@needs_network
@pytest.mark.parametrize("what", ["connect", "collect", "mcp"])
def test_a_relay_with_its_own_key_gets_no_byte_of_a_prompts_agent(app, tmp_path, what):
    name, text = f"Own key {what}", app.prompt()
    if what == "collect":
        app.waiting(name, text)
    elif what == "mcp":
        app.connected(name, text)
    ports = {app.door: {"pem": certificate(tmp_path, None, None)}}
    if what != "connect":                                   # a new prompt may go to the page's port: that is the user's choice (6.3)
        ports[app.port] = {}
    seen = app.elsewhere(ports, "mcp" if what == "mcp" else "connect", name, text)
    assert seen.shaken(app.door) >= 1 and not any(seen.sent(app.door)), seen.sent(app.door)
    assert seen.sent(app.port) == [], "and it did not go to the page's port"
    if what == "mcp":
        assert "is not the AnnZarro of this prompt: its key is another one. Nothing was sent." in app.calls(seen)
    else:
        assert seen.code != 0 and "onnected as" not in seen.out, seen.out


# ---- (c) the run file on another computer -------------------------------------------------------------------------------------------------------------

@needs_network
@pytest.mark.parametrize("written", ["as it is", "without the computer"])
def test_the_run_file_on_another_computer_sends_nothing_to_whoever_has_the_ports(app, tmp_path, written):
    """Both ports are taken there. As AnnZarro writes the files the helper does not even dial; without that line the key decides alone."""
    app.connected("Allowed")
    app.waiting("Asked")
    if written == "without the computer":
        without_the_computer(app)
    ports = {app.door: {"pem": certificate(tmp_path, None, None)}, app.port: {}}
    for what, name in (("unlock", ""), ("connect", "New"), ("connect", "Asked"), ("connect", "Allowed"), ("mcp", "Allowed"), ("mcp", "Asked")):
        seen = app.elsewhere(ports, what, name)
        assert not any(seen.sent(app.door)) and seen.sent(app.port) == [], (what, name, seen.sent(app.door), seen.sent(app.port))
        if what != "mcp":
            assert seen.code != 0 and seen.shaken(app.door) == (0 if written == "as it is" else 1), (what, name, seen.out, seen.err)
        else:
            assert "datasets" not in app.calls(seen), seen.out
    assert "New" not in app.grants()


# ---- after a crash ------------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.skipif(sys.platform == "win32", reason="kills the server with SIGKILL")
def test_whoever_takes_the_ports_of_a_killed_annzarro_gets_nothing(tmp_path):
    """The same computer, every file as the killed server left it."""
    app = App(tmp_path / "app")
    holders, log = [], tmp_path / "log"
    log.mkdir()
    try:
        app.connected("Local")
        text = app.connected("Prompted", app.prompt())
        waits = app.prompt()
        app.waiting("Asked", waits)
        door = app.door
        app.stop(signal.SIGKILL)
        assert app.run_file.exists()
        holders = [second_network.Holder(door, {"pem": certificate(tmp_path, None, None)}, log), second_network.Holder(app.port, {}, log)]
        said = {}
        for what, name, string in (("unlock", "", None), ("connect", "Local", None), ("mcp", "Local", None), ("connect", "Prompted", text),
                                   ("mcp", "Prompted", text), ("connect", "Asked", waits)):
            stdin = "".join(json.dumps(m) + "\n" for m in (INITIALIZE, WHOAMI)) if what == "mcp" else ""
            done = subprocess.run(app.argv(what, name, string), env=app.env, input=stdin, capture_output=True, text=True, timeout=100)
            said[what, name] = done.stdout + done.stderr
            assert "datasets" not in done.stdout and "onnected as" not in done.stdout, said
    finally:
        app.stop()
        for holder in holders:
            holder.close()
    sent = {port: [p.read_bytes() for p in sorted(log.glob(f"{port}-*.sent"))] for port in (door, app.port)}
    assert len(sent[door]) >= 3 and len(list(log.glob(f"{door}-*.shaken"))) >= 3, ("the helper did dial the port", sent, said)
    assert not any(sent[door]) and sent[app.port] == [], (sent, said)
