"""The DevTools pipe client against a fake peer: no browser is started."""
import json
import os
import stat
import sys
import threading
import time

import pytest

from annzarro.headless import cdp


class Peer:
    """The browser's side of a pipe pair: answers by a handler, or stays silent."""

    def __init__(self, handler):
        self.to_peer_r, self.to_peer_w = os.pipe()
        self.from_peer_r, self.from_peer_w = os.pipe()
        self.handler = handler
        self.seen = []
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        buf = b""
        while True:
            try:
                chunk = os.read(self.to_peer_r, 1 << 20)
            except OSError:
                return
            if not chunk:
                return
            buf += chunk
            while b"\0" in buf:
                raw, buf = buf.split(b"\0", 1)
                message = json.loads(raw)
                self.seen.append(message)
                for out in self.handler(self, message) or []:
                    self.send(out)

    def send(self, message, split_at=None):
        data = (message if isinstance(message, bytes) else json.dumps(message).encode()) + b"\0"
        if split_at:
            os.write(self.from_peer_w, data[:split_at])
            time.sleep(0.01)    # a second read on purpose: the message arrives in two pieces
            os.write(self.from_peer_w, data[split_at:])
        else:
            view = memoryview(data)
            while view:
                view = view[os.write(self.from_peer_w, view):]

    def client(self, kill=None):
        return cdp.CdpClient(self.from_peer_r, self.to_peer_w, kill=kill)

    def hang_up(self):
        os.close(self.from_peer_w)


def echo(peer, message):
    return [{"id": message["id"], "result": {"echo": message["method"], "params": message["params"]}}]


def test_a_reply_is_matched_to_its_call_by_id():
    peer = Peer(echo)
    client = peer.client()
    assert client.call("A.one", {"x": 1})["echo"] == "A.one"
    assert client.call("B.two", session="S1")["echo"] == "B.two"
    assert peer.seen[1]["sessionId"] == "S1" and "sessionId" not in peer.seen[0]


def test_replies_out_of_order_still_reach_their_callers():
    held = []

    def handler(peer, message):
        held.append(message)
        if len(held) == 2:
            return [{"id": m["id"], "result": {"n": m["params"]["n"]}} for m in reversed(held)]

    peer = Peer(handler)
    client = peer.client()
    out = {}
    first = threading.Thread(target=lambda: out.__setitem__(1, client.call("M", {"n": 1})))
    first.start()
    deadline = time.time() + 5
    while not held and time.time() < deadline:
        time.sleep(0.005)
    assert client.call("M", {"n": 2}) == {"n": 2}
    first.join(5)
    assert out[1] == {"n": 1}


def test_an_error_reply_raises_with_its_message_and_code():
    peer = Peer(lambda p, m: [{"id": m["id"], "error": {"code": -32601, "message": "'X.y' wasn't found"}}])
    client = peer.client()
    with pytest.raises(cdp.CdpError) as raised:
        client.call("X.y")
    assert raised.value.code == -32601 and "wasn't found" in str(raised.value)


def test_a_message_split_across_reads_is_put_together():
    peer = Peer(lambda p, m: None)
    client = peer.client()
    waiter = {}
    threading.Thread(target=lambda: waiter.update(r=client.call("Slow")), daemon=True).start()
    deadline = time.time() + 5
    while not peer.seen and time.time() < deadline:
        time.sleep(0.005)
    peer.send({"id": peer.seen[0]["id"], "result": {"ok": True}}, split_at=7)
    deadline = time.time() + 5
    while "r" not in waiter and time.time() < deadline:
        time.sleep(0.005)
    assert waiter["r"] == {"ok": True}


def test_a_five_megabyte_message_arrives_whole():
    big = "x" * (5 * 1024 * 1024)
    peer = Peer(lambda p, m: [{"id": m["id"], "result": {"data": big}}])
    client = peer.client()
    assert client.call("Big", timeout=30)["data"] == big


def test_a_five_megabyte_request_is_sent_whole():
    peer = Peer(lambda p, m: [{"id": m["id"], "result": {"n": len(m["params"]["s"])}}])
    client = peer.client()
    assert client.call("Big", {"s": "y" * (5 * 1024 * 1024)}, timeout=30) == {"n": 5 * 1024 * 1024}


def test_events_are_queued_and_found_by_method_session_and_predicate():
    peer = Peer(echo)
    client = peer.client()
    peer.send({"method": "Page.loadEventFired", "params": {"n": 1}, "sessionId": "A"})
    peer.send({"method": "Page.loadEventFired", "params": {"n": 2}, "sessionId": "B"})
    assert client.wait_event("Page.loadEventFired", 5, session="B") == {"n": 2}
    assert client.wait_event("Page.loadEventFired", 5, predicate=lambda p: p["n"] == 1) == {"n": 1}


def test_an_event_that_arrives_while_waiting_wakes_the_wait():
    peer = Peer(echo)
    client = peer.client()
    threading.Timer(0.1, lambda: peer.send({"method": "E.x", "params": {"ok": 1}})).start()
    assert client.wait_event("E.x", 5) == {"ok": 1}


def test_take_event_returns_the_next_one_or_none_and_never_stops_the_browser():
    killed = threading.Event()
    peer = Peer(echo)
    client = peer.client(kill=killed.set)
    assert client.take_event("E.x", 0.05) is None, "no event: an answer, not an error"
    assert not killed.is_set()
    threading.Timer(0.1, lambda: peer.send({"method": "E.x", "params": {"n": 1}, "sessionId": "A"})).start()
    peer.send({"method": "E.y", "params": {"n": 0}, "sessionId": "A"})
    assert client.take_event("E.x", 5, session="A") == {"n": 1}, "found by method and session, when it arrives while waiting"
    assert client.take_event("E.x", 0.05) is None, "taken once"
    assert client.wait_event("E.y", 5) == {"n": 0}, "the others stay queued"
    assert not killed.is_set()


def test_page_exceptions_are_drained_as_texts():
    peer = Peer(echo)
    client = peer.client()
    peer.send({"method": "Runtime.exceptionThrown", "sessionId": "S",
               "params": {"exceptionDetails": {"text": "Uncaught", "exception": {"description": "Error: boom"}}}})
    page = cdp.Page(client, "T", "S")
    deadline = time.time() + 5
    errors = []
    while not errors and time.time() < deadline:
        errors = page.page_errors()
        time.sleep(0.005)
    assert errors == ["Error: boom"]
    assert page.page_errors() == []


def test_evaluate_returns_the_value_and_raises_the_scripts_exception():
    def handler(peer, message):
        if message["params"]["expression"] == "boom":
            return [{"id": message["id"], "result": {"exceptionDetails": {
                "text": "Uncaught", "exception": {"description": "Error: no good"}}}}]
        return [{"id": message["id"], "result": {"result": {"type": "number", "value": 42}}}]

    peer = Peer(handler)
    page = cdp.Page(peer.client(), "T", "S")
    assert page.evaluate("1+41") == 42
    sent = peer.seen[0]["params"]
    assert sent["awaitPromise"] is True and sent["returnByValue"] is True
    with pytest.raises(cdp.CdpError, match="no good"):
        page.evaluate("boom")


def test_a_call_past_its_deadline_kills_the_browser_and_raises():
    killed = threading.Event()
    peer = Peer(lambda p, m: None)         # never answers
    client = peer.client(kill=killed.set)
    start = time.monotonic()
    with pytest.raises(cdp.CdpTimeout):
        client.call("Hang", timeout=0.3)
    assert killed.is_set()
    assert time.monotonic() - start < 5
    with pytest.raises(cdp.CdpTimeout):     # and it stays stopped
        client.call("After")


def test_a_wait_for_an_event_past_its_deadline_kills_the_browser():
    killed = threading.Event()
    client = Peer(echo).client(kill=killed.set)
    with pytest.raises(cdp.CdpTimeout):
        client.wait_event("Never.comes", 0.2)
    assert killed.is_set()


def test_the_peer_hanging_up_fails_waiting_calls_as_closed():
    peer = Peer(lambda p, m: None)
    client = peer.client()
    errors = []

    def call():
        try:
            client.call("Wait", timeout=30)
        except cdp.CdpError as exc:
            errors.append(exc)

    waiter = threading.Thread(target=call)
    waiter.start()
    deadline = time.time() + 5
    while not peer.seen and time.time() < deadline:
        time.sleep(0.005)
    peer.hang_up()
    waiter.join(5)
    assert len(errors) == 1 and isinstance(errors[0], cdp.CdpClosed)


def test_the_watchdog_fires_from_its_own_thread_while_a_call_is_blocked():
    killed = threading.Event()
    client = Peer(lambda p, m: None).client(kill=killed.set)
    with cdp.Watchdog(0.2, client.expire) as dog:
        with pytest.raises(cdp.CdpTimeout):
            client.call("Hang", timeout=60)
    assert dog.expired and killed.is_set()


def test_a_cancelled_watchdog_never_fires():
    fired = threading.Event()
    dog = cdp.Watchdog(0.1, fired.set).start()
    dog.cancel()
    assert not fired.wait(0.4) and not dog.expired


def test_chrome_args_use_the_pipe_never_a_port_and_a_private_profile():
    args = cdp.chrome_args("/p/profile")
    assert "--remote-debugging-pipe" in args and "--user-data-dir=/p/profile" in args
    assert not any(a.startswith("--remote-debugging-port") for a in args)
    assert "--headless=new" in args and "--use-angle=swiftshader" in args
    assert "--no-sandbox" not in args
    assert "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1" in args


def test_chrome_args_gpu_and_no_sandbox_are_opt_in():
    args = cdp.chrome_args("/p", gpu=True, sandbox=False)
    assert "--no-sandbox" in args and "--use-angle=swiftshader" not in args
    assert "--force-color-profile=srgb" in args


FAKE_BROWSER = r'''#!{python}
import json, os, sys
# a stand-in browser: reads fd 3, answers on fd 4
buf = b""
while True:
    chunk = os.read(3, 65536)
    if not chunk:
        break
    buf += chunk
    while b"\0" in buf:
        raw, buf = buf.split(b"\0", 1)
        m = json.loads(raw)
        if m["method"] == "Browser.getVersion":
            result = {{"product": "FakeChrome/999.0", "argv": sys.argv[1:]}}
        elif m["method"] == "Browser.close":
            os.write(4, json.dumps({{"id": m["id"], "result": {{}}}}).encode() + b"\0")
            sys.exit(0)
        else:
            result = {{}}
        os.write(4, json.dumps({{"id": m["id"], "result": result}}).encode() + b"\0")
'''


@pytest.mark.skipif(os.name != "posix", reason="POSIX pipe launch")
def test_launch_hands_the_pipe_to_the_browser_as_fd_3_and_4(tmp_path):
    program = tmp_path / "fake-browser"
    program.write_text(FAKE_BROWSER.format(python=sys.executable))
    program.chmod(program.stat().st_mode | stat.S_IEXEC)
    browser = cdp.launch(str(program), ["--remote-debugging-pipe", "--flag=a b"], deadline=60)
    try:
        info = browser.version()
        assert info["product"] == "FakeChrome/999.0"
        assert info["argv"] == ["--remote-debugging-pipe", "--flag=a b"]
    finally:
        browser.close()
    assert browser.proc.poll() is not None
    assert browser.watchdog is not None and not browser.watchdog.expired


@pytest.mark.skipif(os.name != "posix", reason="POSIX pipe launch")
def test_a_browser_that_exits_at_once_is_a_start_error_with_its_stderr(tmp_path):
    program = tmp_path / "dies"
    program.write_text(f"#!{sys.executable}\nimport sys\nsys.stderr.write('no display, sorry\\n')\nsys.exit(3)\n")
    program.chmod(program.stat().st_mode | stat.S_IEXEC)
    with pytest.raises(cdp.CdpError, match="did not start.*no display, sorry"):
        cdp.launch(str(program), ["--remote-debugging-pipe"])


@pytest.mark.skipif(os.name != "posix", reason="POSIX process groups")
def test_a_deadline_kills_the_browsers_whole_process_tree(tmp_path, monkeypatch):
    marker = tmp_path / "child.pid"

    class StartsOnceTheTreeExists(cdp.Watchdog):
        """The 0.5 s starts when the grandchild is recorded, not at launch: two interpreter starts on a loaded node
        can outlast a fixed 0.5 s, which killed the tree before there was a grandchild to check."""

        def start(self):
            def gate():
                limit = time.time() + 30
                while not marker.exists() and time.time() < limit:
                    time.sleep(0.01)
                super(StartsOnceTheTreeExists, self).start()
            threading.Thread(target=gate, daemon=True).start()
            return self
    monkeypatch.setattr(cdp, "Watchdog", StartsOnceTheTreeExists)
    program = tmp_path / "forks"
    program.write_text(
        f"#!{sys.executable}\nimport os, subprocess, sys, time\n"
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
        f"open({str(marker)!r}, 'w').write(str(p.pid))\ntime.sleep(300)\n")
    program.chmod(program.stat().st_mode | stat.S_IEXEC)
    with pytest.raises(cdp.CdpError):
        cdp.launch(str(program), ["--remote-debugging-pipe"], deadline=0.5)
    child = int(marker.read_text())
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    os.kill(child, 9)
    pytest.fail("the grandchild outlived the deadline")
