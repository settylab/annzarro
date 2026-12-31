"""A prompt with several addresses (``agent connect AZC1-... --at A --at B``): this computer first, then the encrypted door at every address,
then the page's port at every address; what a program that is not AnnZarro gets to see at any of them; and how long the search may take."""
import re
import socket
import threading
import time

import pytest

from annzarro.agent import fingerprint, signed, wire
from annzarro.agent.bridge import key_connect, key_local, local, page_port, sentences, transport, ways
from annzarro.cli import main
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)
from annzarro.tests.server.test_agent_entrance import certificate, free_port
from annzarro.tests.server.test_agent_way_a import door as another_door      # noqa: F401  (a fixture)

HELLO = re.compile(rb"GET /api/v1/agent/hello\?challenge=[0-9a-f]{32} HTTP/1\.1\r\n")


class Program:
    """Another program at an address. It keeps what it receives, and answers with ``says`` or, where that is None, not at all. ``slowly``: a
    byte now and then, without end."""

    def __init__(self, says=None, slowly=False):
        self.got, self.kept, self.says, self.slowly = [], [], says, slowly
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                sock = self.listener.accept()[0]
            except OSError:
                return
            self.kept.append(sock)
            threading.Thread(target=self._one, args=(sock,), daemon=True).start()

    def _one(self, sock):
        try:
            self.got.append(sock.recv(65536))
            if self.slowly:
                sock.sendall(b"HTTP/1.1 200 OK\r\nX-Long: ")
                while True:
                    sock.sendall(b"a")
                    time.sleep(0.05)
            if self.says is not None:
                sock.sendall(self.says)
                sock.close()
        except OSError:
            pass

    def close(self):
        self.listener.close()
        for sock in self.kept:
            sock.close()


@pytest.fixture
def program():
    made = []

    def start(*args, **more):
        made.append(Program(*args, **more))
        return made[-1]
    yield start
    for one in made:
        one.close()


def _connect(site, addresses, text, runs=(), name="Agent A"):      # noqa: F811
    try:
        said, failed = key_local.connect_anywhere(addresses, text, name, runs, home=site.home), False
    except sentences.CannotConnect as error:
        said, failed = error.said, True
    return "\n".join(said.lines()), failed


def _says(body, status="200 OK"):
    return f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n{body}".encode()


# ---- what another program gets --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("says", [b"MARKER 220 ready\r\n", _says('{"error": "MARKER"}', "404 Not Found"), _says('{"annzarro": true, "nonce": "MARKER"}')],
                         ids=["no http", "another site", "one that says it is AnnZarro"])
def test_another_program_at_the_pages_port_gets_one_question_with_nothing_of_the_prompt(site, program, says):      # noqa: F811
    other, text = program(says), site.prompt(port=0)
    said, failed = _connect(site, [other.url, site.address], text)
    assert not failed and "Request code: AZA1-" in said and "MARKER" not in said, said
    assert len(other.got) == 1 and HELLO.match(other.got[0]), other.got
    assert sorted(line.split(b":")[0].lower() for line in other.got[0].split(b"\r\n")[1:] if line) == [b"accept-encoding", b"host"]
    prompt = fingerprint.read_connect_string(text)
    for secret in (prompt.invitation, prompt.fingerprint, text, "Agent A"):
        assert secret.encode() not in other.got[0] and secret.replace("-", "").encode() not in other.got[0].replace(b"-", b"")
    assert site.found().waiting["url"] == site.address


def test_another_program_at_the_encrypted_port_gets_no_request(site, another_door, tmp_path):      # noqa: F811
    other = another_door(certificate(tmp_path, None, None))
    text = site.prompt(port=other.port)
    said, failed = _connect(site, ["http://127.0.0.1:1", site.address], text)
    other.close()
    assert not failed and "Request code: AZA1-" in said, said
    assert other.tries == 2 and not any(other.got), "one try for each address, and not a byte of a request"


@pytest.fixture
def asked(monkeypatch):
    """Every request that leaves the helper, in order: ``(way, method, path)``."""
    seen, sender, request = [], page_port.sender, transport.Connection.request

    def page(*args, **more):
        send = sender(*args, **more)
        return lambda method, path, headers, body, **to: seen.append(("page", method, path)) or send(method, path, headers, body, **to)

    def door(self, method, path, *args, **more):
        seen.append(("entrance", method, path))
        return request(self, method, path, *args, **more)
    monkeypatch.setattr(page_port, "sender", page)
    monkeypatch.setattr(transport.Connection, "request", door)
    return seen


@pytest.mark.parametrize("way", ["entrance", "page"])
def test_the_invitation_is_in_no_first_question_and_does_its_work_afterwards(site, asked, way):      # noqa: F811
    port = None if way == "entrance" else 0
    first = site.connected(port=port)
    questions = [path for _, method, path in asked if method == "GET"]
    assert {one[0] for one in asked} == {way} and questions and not any("invite" in path for path in questions), asked
    again = site.prompt(port=port)
    site.later(3600 - 600)                               # the next prompt has a new invitation
    newer = site.prompt(port=port)
    assert fingerprint.read_connect_string(first).invitation != fingerprint.read_connect_string(newer).invitation
    for text in (again, newer):
        asked.clear()
        said, failed = site.connect(text)
        assert not failed and said.startswith("Already connected as 'Agent A'"), said
        with_it = [n for n, one in enumerate(asked) if "invite=" in one[2]]
        assert with_it and with_it[0] > 0 and "invite" not in asked[0][2] and not any("challenge=" in asked[n][2] for n in with_it), asked


# ---- the order ------------------------------------------------------------------------------------------------------------------------------

def test_the_door_at_every_address_comes_before_the_pages_port_at_any(site, monkeypatch):      # noqa: F811
    tried, door, page = [], ways.try_door, ways.try_page
    monkeypatch.setattr(ways, "try_door", lambda place, *a: tried.append(("door", place.url)) or door(place, *a))
    monkeypatch.setattr(ways, "try_page", lambda place, *a: tried.append(("page", place.url)) or page(place, *a))
    a, b = "http://127.0.0.1:1", site.address
    _connect(site, [a, b], site.prompt(port=free_port()))
    assert tried == [("door", a), ("door", b), ("page", a), ("page", b)]


def test_the_encrypted_door_is_taken_where_only_a_later_address_has_it(site, program, monkeypatch):      # noqa: F811
    real = transport._resolve
    monkeypatch.setattr(transport, "_resolve", lambda host, port: real("127.0.0.1", port if host == "there.example" else free_port()))
    other = program(_says("{}"))
    said, failed = _connect(site, [other.url, f"http://there.example:{site.port}"], site.prompt())
    assert not failed and other.got == [] and "Another program" not in said, said
    waiting = site.found().waiting
    assert waiting["way"] == "entrance" and waiting["url"] == f"http://there.example:{site.port}"


# ---- how long -------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("slowly", [False, True], ids=["silent", "a byte now and then"])
def test_an_address_that_never_ends_does_not_hold_up_the_next(site, program, monkeypatch, slowly):      # noqa: F811
    monkeypatch.setattr(ways, "SEARCH_S", 8.0)
    other = program(slowly=slowly)
    begun = time.monotonic()
    said, failed = _connect(site, [other.url, site.address], site.prompt(port=0))
    assert not failed and site.found().waiting["url"] == site.address, said
    assert 1.9 <= time.monotonic() - begun < 8


def test_a_name_that_never_resolves_ends_with_the_search(site, monkeypatch):      # noqa: F811
    held, real = threading.Event(), transport._resolve
    monkeypatch.setattr(transport, "_resolve", lambda host, port: held.wait(60) if host == "slow.example" else real(host, port))
    monkeypatch.setattr(ways, "SEARCH_S", 4.0)
    begun = time.monotonic()
    said, failed = _connect(site, ["http://slow.example", "http://slow.example:81"], site.prompt())
    took = time.monotonic() - begun
    held.set()
    assert failed and said.startswith("This AnnZarro does not answer from this computer at `http://slow.example` or `http://slow.example:81`."), said
    assert took < 5.5


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")       # the thread ends by it as well
@pytest.mark.parametrize("kind", [ValueError, SystemExit])
def test_what_a_try_raises_reaches_its_caller(kind):
    def step():
        raise kind("x")
    with pytest.raises(kind):
        ways._in_time(1, step)


def test_a_door_that_showed_annzarros_key_and_is_slow_is_not_left_for_the_open_way(site, monkeypatch):      # noqa: F811
    real = transport.Connection.request
    monkeypatch.setattr(transport.Connection, "request", lambda *a, **k: time.sleep(3) or real(*a, **k))
    monkeypatch.setattr(ways, "SEARCH_S", 4.0)
    monkeypatch.setattr(page_port, "sender", lambda *a, **k: pytest.fail("the page's port was used"))
    said, failed = _connect(site, [site.address, site.address + "/b"], site.prompt())
    assert failed and "Nothing answers at" in said


def test_a_proxy_of_the_environment_that_was_not_used_is_named(site, monkeypatch):      # noqa: F811
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    for addresses in (["http://lab.invalid:8000"], ["http://lab.invalid:8000", "http://127.0.0.1:1"]):
        said, failed = _connect(site, addresses, site.prompt(port=0))
        assert failed and "For an http address this program uses only a proxy given with `--proxy`" in said, said
    said, failed = _connect(site, ["http://127.0.0.1:1"], site.prompt(port=0))
    assert failed and "--proxy" not in said, "for this computer none would be used"


# ---- nothing answers --------------------------------------------------------------------------------------------------------------------------

def test_where_nothing_answers_the_user_is_told_the_tunnel(site, program):      # noqa: F811
    here, port = free_port(), free_port()
    said, failed = _connect(site, [f"http://127.0.0.1:{here}", "http://lab.invalid:8000"], site.prompt(port=port))
    assert failed and said == (
        f"This AnnZarro does not answer from this computer at `http://127.0.0.1:{here}` or `http://lab.invalid:8000`.\n"
        f"Next: Tell the user: AnnZarro may have stopped. If it runs on another computer, run `ssh -N -L {here}:127.0.0.1:{here} "
        f"-L {port}:127.0.0.1:{port} lab.invalid` on this computer and leave it open. Then run this command again.")


@pytest.mark.parametrize("more", [[], ["http://lab.invalid:8000"]], ids=["one address", "two"])
@pytest.mark.parametrize("what", ["another key", "another program", "another site"])
def test_what_answers_with_another_key_is_said_and_the_user_is_asked_about_a_new_one(site, make, program, what, more):      # noqa: F811
    url = make("b").address if what == "another key" else program(_says("{}") if what == "another program" else _says("MARKER", "404 Not Found")).url
    said, failed = _connect(site, [url, *more], site.prompt(port=0))
    at = " or ".join(f"`{a}`" for a in [url, *more])
    assert failed and said == (
        f"This AnnZarro does not answer from this computer at {at}. Something else answered at `{url}`: AnnZarro with a new key, or another program. "
        f"Nothing of the prompt was sent to it.\n"
        f"Next: Ask the user whether AnnZarro was given a new key. If so, ask for a new prompt. If not, tell the user that another program answers at `{url}`.")


@pytest.mark.parametrize("address", ["http://$(id):8000", "http://-oProxyCommand=x:8000", "http://a;b:8000", "http://a`b:8000"])
def test_only_a_plain_name_goes_into_the_command(address):
    said = sentences.nowhere(["http://127.0.0.1:8000", address], 0)
    assert "ssh -N -L 8000:127.0.0.1:8000 <AnnZarro's computer>`" in said.next


def test_an_older_annzarro_at_an_address_is_named_besides(site, program):      # noqa: F811
    older = program(_says('{"annzarro": true, "instance": "MARKER"}'))
    said, failed = _connect(site, [older.url, "http://127.0.0.1:1"], site.prompt(port=0))
    assert failed and said.startswith("This AnnZarro does not answer") and f"The AnnZarro at `{older.url}` is older than 0.10" in said and "MARKER" not in said


# ---- this computer ----------------------------------------------------------------------------------------------------------------------------

def test_on_annzarros_own_computer_no_code_is_needed(site):      # noqa: F811
    said, failed = _connect(site, ["http://127.0.0.1:1"], site.prompt(), [lambda: local.read_run_file(site.state_dir)])
    assert not failed and "press Allow next to 'Agent A'" in said and "AZA1-" not in said, said


def test_a_run_file_of_another_annzarro_is_passed_over(site, make, monkeypatch):      # noqa: F811
    other = make("b")
    monkeypatch.setattr(local.LocalSession, "verify_server", lambda *a: pytest.fail("the other AnnZarro was asked"))
    said, failed = _connect(site, [site.address], site.prompt(), [lambda: local.read_run_file(other.state_dir)])
    assert not failed and "Request code: AZA1-" in said, said


@pytest.mark.parametrize("why", ["no run file", "no answer"])
def test_where_the_local_way_is_shut_the_addresses_are_tried(site, monkeypatch, why):      # noqa: F811
    def refuse(*args):
        raise local.LocalError("no")
    if why == "no answer":
        monkeypatch.setattr(local.LocalSession, "verify_server", refuse)
    said, failed = _connect(site, [site.address], site.prompt(), [refuse if why == "no run file" else lambda: local.read_run_file(site.state_dir)])
    assert not failed and "Request code: AZA1-" in said, said


def test_the_whole_command_as_the_prompt_has_it(site, monkeypatch, capsys):      # noqa: F811
    monkeypatch.setenv("ANNZARRO_AGENT_HOME", site.home)
    instance = local.read_run_file(site.state_dir).instance[:8]
    words = ["agent", "connect", site.prompt(), "--instance", instance, "--at", "http://127.0.0.1:1", "--at", site.address, "--name", "Agent A"]
    assert main([*words, "--state-dir", str(site.folder / "none")]) == 0
    assert "Request code: AZA1-" in capsys.readouterr().out
    assert main([*words, "--state-dir", site.state_dir, "--again"]) == 0
    assert "press Allow next to 'Agent A'" in capsys.readouterr().out
