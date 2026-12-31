"""AnnZarro with its door and its page on real ports in this process, a clock that moves, and the helper's functions with a folder of their
own: for the tests of an agent that connects by a key."""
import socket
import threading
import time

import pytest
from waitress.server import create_server

from annzarro.agent import fingerprint
from annzarro.agent.bridge import key_connect, key_mcp, records, sentences
from annzarro.server import listeners
from annzarro.server.agent import collect, entrance, grants, limits
from annzarro.tests.agent.bridge.prompt_world import CODE, WHOAMI
from annzarro.tests.server.agent_helpers import make_world, state_dir_of
from annzarro.tests.server.agent_keys import Tab
from annzarro.tests.server.test_agent_entrance import free_port


class Site:
    def __init__(self, folder, monkeypatch, auth=False, **agent):
        self.folder, self.home, self.auth = folder, str(folder / "home"), auth
        self.agent = {"connections": True, **agent}
        monkeypatch.setattr(collect, "HOLD_S", 0)
        self.moved = 0
        real = grants.clock
        monkeypatch.setattr(grants, "clock", lambda: real() + self.moved)
        self.start()

    def start(self, **agent):
        limits.reset()
        self.port = free_port()                # the page is where the run file says
        self.app = make_world(self.folder, auth=self.auth, port=self.port, agent={**self.agent, **agent}, **{listeners.SERVES_ENTRANCE: True})
        self.door = self.app.extensions.get(entrance.EXTENSION)
        if self.door:
            self.door.start(self.app)
        page = create_server(self.app, host="127.0.0.1", port=self.port, threads=4)
        threading.Thread(target=page.run, daemon=True).start()
        self._stop = page.close
        self.tab = Tab(self.app, "a", *(["alice"] if self.auth else []))

    def stop(self):
        self.shut_door()
        self._stop()
        end = time.monotonic() + 10             # a thread that still waits on the closed port lets one more connection in, and resets it
        while time.monotonic() < end:
            try:
                socket.create_connection(("127.0.0.1", self.port), 5).close()      # Windows refuses after 2 s
            except ConnectionRefusedError:
                return
            except OSError:
                pass
        raise AssertionError(f"port {self.port} still takes connections")

    def shut_door(self):
        if self.door:
            self.door.close()
            self.door = None

    @property
    def state_dir(self):
        return str(state_dir_of(self.folder))

    @property
    def address(self):
        return f"http://127.0.0.1:{self.port}"

    def prompt(self, tab=None, port=None):
        reply = (tab or self.tab).post("prompt")
        assert reply.status_code == 200, reply.text
        said = fingerprint.read_connect_string(reply.get_json()["connect"])
        return fingerprint.connect_string(said.fingerprint, said.invitation, said.port if port is None else port)

    def connect(self, text, name="Agent A", **more):
        """``(everything printed, whether it is a failure)``."""
        try:
            said, failed = key_connect.connect(self.address, text, name, home=self.home, **more), False
        except sentences.CannotConnect as error:
            said, failed = error.said, True
        lines = said.lines()
        assert lines[-1].startswith("Next: ") and not any(line.startswith("Next:") for line in lines[:-1]), lines
        return "\n".join(lines), failed

    def code(self, text, name="Agent A", **more):
        said, failed = self.connect(text, name, **more)
        assert not failed and CODE.search(said), said
        return CODE.search(said).group()

    def paste(self, code, tab=None, **more):
        reply = (tab or self.tab).paste(code, **more)
        assert reply.status_code == 200, reply.text
        return reply.get_json()

    def connected(self, name="Agent A", port=None):
        """The prompt's string of an agent that is connected."""
        text = self.prompt(port=port)
        self.paste(self.code(text, name))
        said, failed = self.connect(text, name)
        assert not failed and said.startswith(("Connected as", "Another program")), said
        return text

    def found(self, name="Agent A"):
        return next(f for f in records.known(self.home) if f.files.slug == records.slug(name))

    def files(self):
        """What is in the agent's folder, but the locks, with the times of the files."""
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in records.agents_dir(self.home).iterdir() if p.suffix != ".lock"}

    def mcp(self, name="Agent A"):
        return key_mcp.Forwarder(key_mcp.find(self.address, name, home=self.home).files, home=self.home)

    def whoami(self, name="Agent A", fw=None):
        """The tool's answer, or the sentence of the error."""
        told = (fw or self.mcp(name)).forward(WHOAMI)
        return told["error"]["message"] if "error" in told else told["result"]["structuredContent"]

    def row(self, name="Agent A"):
        return next(g for g in self.tab.poll()["grants"] if g["name"] == name and g["status"] == "allowed")

    def later(self, seconds):
        self.moved += seconds


@pytest.fixture
def make(tmp_path, monkeypatch):
    made = []

    def start(name="a", **agent):
        made.append(Site(tmp_path / name, monkeypatch, **agent))
        return made[-1]
    yield start
    for one in made:
        one.stop()


@pytest.fixture
def site(make):
    return make()
