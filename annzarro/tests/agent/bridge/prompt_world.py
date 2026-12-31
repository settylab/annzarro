"""A running ``annzarro start``, the user's page as HTTP requests, and the helper as the process an agent starts: for the tests that connect
from a pasted prompt."""
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from annzarro.agent import fingerprint

REPO = str(Path(__file__).resolve().parents[4])
CODE = re.compile(r"AZA1(?:-[A-Z2-9]{4}){10}-[A-Z2-9]{2}")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Started:
    """``annzarro start`` with one dataset, and its page: unlocked as the user does it, by ``annzarro agent unlock``."""

    def __init__(self, folder, page="a" * 16, python=sys.executable, **env):
        """``python``: what runs AnnZarro and the helper."""
        from annzarro.tests.server.rich_store import make_rich_store
        self.folder, self.page, self.python = folder, page, python
        self.state, self.port, self.log = folder / "state", free_port(), folder / "start.log"
        self.state.mkdir(mode=0o700, parents=True)
        (folder / "data").mkdir()
        make_rich_store(folder / "data" / "a.zarr", zarr2=True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_") and not k.lower().endswith("_proxy")}
        self.env.update(HOME=str(folder / "home"), PYTHONPATH=REPO, PYTHONUNBUFFERED="1")
        (folder / "home").mkdir(mode=0o700)
        self.settings = {"ANNZARRO_SERVER_HOST": "127.0.0.1", "ANNZARRO_SERVER_PORT": str(self.port), "ANNZARRO_SERVER_STATE_DIR": str(self.state),
                         "ANNZARRO_SERVER_DATA_DIR": str(folder / "data"), "ANNZARRO_AGENT_CONNECTIONS": "1", "ANNZARRO_AUTH_DISABLED": "1",
                         "PYTHONIOENCODING": "utf-8", **env}
        self.start()

    @property
    def address(self):
        return f"http://127.0.0.1:{self.port}"

    def start(self):
        self.detached = False
        with open(self.log, "a", encoding="utf-8") as log:
            self.process = subprocess.Popen([self.python, "-m", "annzarro.cli", "start", "--no-browser"], env={**self.env, **self.settings},
                                            stdout=log, stderr=subprocess.STDOUT, cwd=self.folder)
        self.unlock()

    def unlock(self):
        """Once it answers: the page of the user, unlocked."""
        end = time.monotonic() + 60
        while not self._answers():
            assert (self.process.poll() is None or self.detached) and time.monotonic() < end, self.log.read_text(encoding="utf-8")[-3000:]
            time.sleep(0.1)
        if self.settings.get("ANNZARRO_AGENT_ENTRANCE") == "false":          # `agent unlock` needs the entrance
            from annzarro.server.agent import owner
            self.owner = {owner.HEADER: owner.issue_token({"state_dir": str(self.state)})}
            return
        key = re.search(r"Unlock key[^:]*: (\S+)", self.helper("agent", "unlock", "--state-dir", str(self.state)).stdout).group(1)
        self.owner = {}
        self.owner = {"X-AnnZarro-Owner": self.ask("POST", "owner", {"key": key})["token"]}

    def _answers(self):
        try:
            with urllib.request.urlopen(f"{self.address}/api/v1/config", timeout=5) as reply:
                return reply.status == 200
        except OSError:
            return False

    def stop(self, sig=signal.SIGTERM):
        if self.process.poll() is None:
            self.process.send_signal(sig)
            try:
                self.process.wait(20)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(10)

    # ---- the page ----------------------------------------------------------------------------------------------------------------------

    def ask(self, method, path, body=None):
        request = urllib.request.Request(f"{self.address}/api/v1/agent/{path}", method=method, data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "Sec-Fetch-Site": "same-origin", **self.owner})
        try:
            with urllib.request.urlopen(request, timeout=20) as reply:
                return json.loads(reply.read())
        except urllib.error.HTTPError as error:
            raise AssertionError(f"{method} {path}: {error.code} {error.read()[:500]}") from None

    def poll(self):
        return self.ask("GET", f"state?page={self.page}&load={self.page}")

    def prompt(self, port=None):
        """The connect string of a new prompt; ``port``: with another port for the door."""
        text = self.ask("POST", "prompt", {})["connect"]
        if port is None:
            return text
        said = fingerprint.read_connect_string(text)
        return fingerprint.connect_string(said.fingerprint, said.invitation, port)

    def paste(self, code, **more):
        return self.ask("POST", "requests", {"request": code, "page": self.page, "datasets": ["a.zarr"], "see_view": True, "replaces": None,
                                             "version": self.poll()["version"], **more})

    def grants(self):
        return {g["name"]: g for g in self.poll()["grants"]}

    # ---- the agent's computer ------------------------------------------------------------------------------------------------------------

    def helper(self, *args, stdin="", **env):
        return subprocess.run([self.python, "-m", "annzarro.cli", *args], input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=100,
                              env={**self.env, **env}, cwd=self.folder / "home")

    def connect(self, text, name="Agent A", *more):
        return self.helper("agent", "connect", self.address, text, "--name", name, *more)

    def mcp(self, *messages, name="Agent A"):
        """The answers of one ``annzarro mcp`` process to these messages."""
        out = self.helper("mcp", "--connect", self.address, "--name", name, stdin="".join(json.dumps(m) + "\n" for m in messages))
        assert out.returncode == 0, out.stderr[-3000:]
        return [json.loads(line) for line in out.stdout.splitlines()]


INITIALIZE = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
WHOAMI = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}}
