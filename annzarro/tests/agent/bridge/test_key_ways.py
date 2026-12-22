"""Which way an agent takes and when it changes it (contract 0.10.0, 6.3 step 2, and T16's half of the helper): up to the encrypted door by
itself, down only at a new prompt; and what it says when somebody on the way answers, changes or keeps an answer."""
import json
import socket
import threading
import time

import pytest

from annzarro.agent import fingerprint, signed
from annzarro.agent.bridge import door, page_port, sentences, transport, ways
from annzarro.server.agent import certificates, guard, key_grants, store, tools
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)
from annzarro.tests.agent.bridge.prompt_world import WHOAMI
from annzarro.tests.server.test_agent_entrance import certificate, free_port
from annzarro.tests.server.test_agent_way_a import door as another_door      # noqa: F401  (a fixture)

SHUT = "It does not go to the unencrypted way by itself. With a new prompt from the user it chooses the way again."


@pytest.fixture
def blocked(site, monkeypatch):      # noqa: F811
    """The ports in this set cannot be reached from the agent's computer."""
    ports, real = set(), transport.connect_socket

    def dial(target, *args, **kwargs):
        if target.port in ports:
            raise transport.ConnectionFailed("blocked")
        return real(target, *args, **kwargs)
    monkeypatch.setattr(transport, "connect_socket", dial)
    return ports


def _wire(monkeypatch, change):
    """Somebody on the page's way: ``change(method, path, send)`` gives the answer, with ``send()`` for AnnZarro's own."""
    real = page_port.sender

    def sender(*args, **kwargs):
        send = real(*args, **kwargs)
        return lambda method, path, headers, body: change(method, path, lambda: send(method, path, headers, body))
    monkeypatch.setattr(page_port, "sender", sender)


# ---- the choice -------------------------------------------------------------------------------------------------------------------------

def test_with_the_door_in_reach_the_pages_port_is_never_used(site, monkeypatch):      # noqa: F811
    monkeypatch.setattr(page_port, "sender", lambda *a, **k: pytest.fail("the page's port was used"))
    site.connected()
    assert site.whoami()["datasets"] == ["a.zarr"] and site.row()["way"] == "encrypted"


def test_a_connection_that_succeeds_by_the_other_way_warns_of_nothing(site, caplog):      # noqa: F811
    caplog.set_level("INFO", logger=transport.logger.name)
    said, failed = site.connect(site.prompt(port=free_port()))
    assert not failed and site.found().waiting["way"] == "page", said
    told = [(r.levelname, r.getMessage()) for r in caplog.records if r.name == transport.logger.name]
    assert told and all(level == "INFO" and "ConnectionRefusedError" in text for level, text in told), told


@pytest.mark.parametrize("what", ["another key", "plain text", "silence"])
def test_another_program_at_the_doors_port_is_named_and_the_signed_way_taken(site, another_door, tmp_path, monkeypatch, what):      # noqa: F811
    listener = None
    if what == "another key":
        other = another_door(certificate(tmp_path, None, None))
        port = other.port
    else:
        listener = socket.create_server(("127.0.0.1", 0))
        port, kept = listener.getsockname()[1], []

        def serve():
            while True:
                try:
                    kept.append(listener.accept()[0])
                except OSError:
                    return
                if what == "plain text":
                    kept[-1].sendall(b"MARKER 220 ready\r\n")
        threading.Thread(target=serve, daemon=True).start()
        monkeypatch.setattr(ways.try_door, "__defaults__", (None, 1.0))
    text = site.prompt(port=port)
    said, failed = site.connect(text)
    if listener:
        listener.close()
    assert not failed and said.startswith(f"Another program answers at port {port} of `127.0.0.1`, not AnnZarro's encrypted door.\n"), said
    assert "MARKER" not in said and site.found().waiting["way"] == "page"
    if what == "another key":
        other.close()
        assert b"".join(other.got) == b"", "it was told nothing"
    site.paste(site.found().waiting and site.code(text))
    assert "Not encrypted (http)" in site.connect(text)[0] and site.row()["way"] == "http"


def test_a_proxy_of_the_environment_is_never_used_for_the_door(site, monkeypatch):      # noqa: F811
    monkeypatch.setattr(transport.Target, "is_loopback", False)
    monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{free_port()}")
    site.connected()
    assert site.found().record["way"] == "entrance"


def test_nothing_at_either_port(site, blocked):      # noqa: F811
    text = site.prompt()
    blocked |= {site.port, site.door.port}
    said, failed = site.connect(text)
    assert failed and said.startswith(f"Nothing answers at `{site.address}`. AnnZarro may have stopped or moved.")


def test_where_plain_http_is_closed_the_door_is_named(make, monkeypatch):      # noqa: F811
    site = make(plain_http=False)      # noqa: F811
    closed = free_port()
    said, failed = site.connect(site.prompt(port=closed))
    assert failed and said.startswith(f"This AnnZarro takes agents only at its encrypted door, port {closed}, and this computer cannot reach it."), said


def test_an_agent_on_the_pages_port_is_told_when_that_way_was_closed(site):      # noqa: F811
    """AnnZarro answers, signed, that it takes agents only at its door: a helper that starts anew hears it at the first question."""
    site.connected(port=0)
    files = site.found().files
    with files.hold():
        files.save_record({**site.found().record, "port": site.door.port, "tried_entrance": int(time.time())})
    running = site.mcp()
    assert site.whoami(fw=running)["datasets"] == ["a.zarr"]
    site.app.config["agent"] = {**site.app.config["agent"], "plain_http": False}
    told = f"This AnnZarro takes agents only at its encrypted door, port {site.door.port}, and this computer cannot reach it."
    for fw in (site.mcp(), running):
        said = site.whoami(fw=fw)
        assert isinstance(said, str) and said.startswith(told), said


# ---- up by itself -----------------------------------------------------------------------------------------------------------------------

def test_an_agent_on_the_pages_port_goes_up_once_the_door_opens(site, blocked, monkeypatch, caplog):      # noqa: F811
    blocked.add(site.door.port)
    site.connected()
    grant, fw = site.found().record["grant"], site.mcp()
    assert site.found().record["way"] == "page" and site.whoami(fw=fw) and site.row()["way"] == "http"
    blocked.clear()
    assert site.whoami(fw=fw) and site.found().record["way"] == "page", "it looks once a day"
    monkeypatch.setattr(ways, "TRY_AGAIN_S", -1)
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    record = site.found().record
    assert (record["way"], record["grant"]) == ("entrance", grant) and site.row()["way"] == "encrypted"
    assert site.whoami(fw=fw) and caplog.text.count("This agent now uses AnnZarro's encrypted door.") == 1
    assert site.whoami() and site.row()["id"] == grant, "and an agent that starts now has its certificate"


def test_the_same_command_goes_up_as_well(site, blocked, monkeypatch):      # noqa: F811
    blocked.add(site.door.port)
    text = site.connected()
    blocked.clear()
    assert site.connect(text)[0].startswith("Already connected") and site.found().record["way"] == "page"
    monkeypatch.setattr(ways, "TRY_AGAIN_S", -1)
    said, failed = site.connect(text)
    assert not failed and said.startswith("This agent now uses AnnZarro's encrypted door.\nAlready connected as 'Agent A'"), said
    assert site.whoami()["datasets"] == ["a.zarr"] and site.row()["way"] == "encrypted"


# ---- down only at a new prompt -----------------------------------------------------------------------------------------------------------

def test_an_agent_of_the_door_stays_there_until_the_user_gives_a_new_prompt(site, blocked, monkeypatch):      # noqa: F811
    text = site.connected()
    fw, before, port = site.mcp(), site.files(), site.door.port
    assert site.whoami(fw=fw)
    blocked.add(port)
    with monkeypatch.context() as shut:
        shut.setattr(page_port, "sender", lambda *a, **k: pytest.fail("the page's port was used"))
        for said in (site.whoami(fw=fw), site.whoami(), site.connect(text)[0]):
            assert said.startswith(f"This agent uses AnnZarro's encrypted door at port {port}, and AnnZarro does not answer there now.") and SHUT in said
    assert site.files() == before
    site.later(40 * 60)
    site.tab.poll()
    said, failed = site.connect(site.prompt())
    assert not failed and "Already connected as 'Agent A'" in said and site.found().record["way"] == "page", said
    assert site.whoami()["datasets"] == ["a.zarr"]
    row = site.row()
    assert row["way"] == "http" and row["connected"]["what"] == "readable", "the page says it again"
    assert site.whoami(fw=fw) == sentences.CHANGED, "the one that ran all along does not go down, and says what to do"


def test_a_request_made_at_the_door_is_not_collected_elsewhere(site, blocked, monkeypatch):      # noqa: F811
    text = site.prompt()
    site.paste(site.code(text))
    blocked.add(site.door.port)
    monkeypatch.setattr(page_port, "sender", lambda *a, **k: pytest.fail("the page's port was used"))
    said, failed = site.connect(text)
    assert failed and SHUT in said and SHUT in site.whoami()


# ---- somebody on the way ----------------------------------------------------------------------------------------------------------------

def _calls(monkeypatch):
    """One entry for every time the tool really ran."""
    done, tool = [], tools.TOOLS["whoami"]
    monkeypatch.setitem(tools.TOOLS, "whoami", tool._replace(function=lambda *a, **k: done.append(1) or tool.function(*a, **k)))
    return done


@pytest.mark.parametrize("what", ["kept", "changed", "page", "header", "sent twice"])
def test_an_answer_that_is_not_annzarros_is_never_used_and_nothing_is_repeated(site, monkeypatch, what):      # noqa: F811
    site.connected(port=0)
    fw, asked, ran = site.mcp(), [], _calls(monkeypatch)

    def change(method, path, send):
        if path != "/mcp":
            return send()
        asked.append(1)
        raw = send()
        if what == "kept":
            raise ConnectionResetError
        if what == "sent twice":
            return send()
        if what == "page":
            return signed.Raw(502, [("Content-Type", "text/html")], b"MARKER bad gateway")
        if what == "header":
            return raw._replace(headers=[*raw.headers, ("X-AnnZarro-Next-Key", "MARKER")])
        return raw._replace(body=raw.body.replace(b"a.zarr", b"MARKER"))
    _wire(monkeypatch, change)
    said = site.whoami(fw=fw)
    lost = "No answer came that can be trusted. The call may have happened. Nothing was repeated."
    other = f"Something on the way answered in place of AnnZarro (status {502 if what == 'page' else 200}). Nothing of it was used."
    assert said == (lost if what in ("kept", "sent twice") else other) and asked == [1] and ran == [1], said


def test_a_hello_signed_by_another_key_is_the_last_thing_that_is_sent(make, monkeypatch):      # noqa: F811
    site, other = make("a"), make("b")      # noqa: F811
    sent = []
    _wire(monkeypatch, lambda method, path, send: sent.append((method, path.split("?")[0])) or send())
    assert site.connect(other.prompt(port=0))[1]
    assert sent == [("GET", "/api/v1/agent/hello")]


@pytest.mark.parametrize("body", [{"annzarro": True, "instance": "5" * 32, "pairing": "open"}, {"error": "MARKER"}])
def test_an_annzarro_before_this_one_is_named_and_gets_nothing(site, monkeypatch, body):      # noqa: F811
    _wire(monkeypatch, lambda method, path, send: signed.Raw(200, [], json.dumps(body).encode()))
    said, failed = site.connect(site.prompt(port=0))
    assert failed and "MARKER" not in said
    assert ("is older than 0.10 and cannot take this agent" if "pairing" in body else "is not the AnnZarro of this prompt") in said


def test_a_name_annzarro_does_not_take_agents_under_is_said(site, monkeypatch):      # noqa: F811
    """The refusal is not signed: it chooses the sentence, and nothing more is sent."""
    text, sent = site.connected(port=0), []
    refused = signed.Raw(403, [], json.dumps({"error": "unknown_host", "message": "MARKER"}).encode())
    _wire(monkeypatch, lambda method, path, send: sent.append((method, path.split("?")[0])) or refused)
    before = site.files()
    said, failed = site.connect(text)
    words = f"The program at `{site.address}` takes no agents under that name. Use the address from the prompt."
    assert failed and said.startswith(words) and "`agent.public_url` or `server.allowed_hosts`" in said and "MARKER" not in said, said
    told = site.whoami()
    assert told.startswith(words) and "MARKER" not in told, told
    assert set(sent) == {("GET", "/api/v1/agent/hello")} and site.files() == before


def test_the_real_refusal_of_a_name_is_a_hint_at_every_step_and_nothing_is_dropped(site, monkeypatch):      # noqa: F811
    """AnnZarro's own unsigned 403: to ``hello``, to a question for a request that waits, and to a call with a nonce that was kept."""
    words, known = f"The program at `{site.address}` takes no agents under that name.", guard.host_known
    text = site.prompt(port=0)
    code, waits = site.code(text), site.files()
    monkeypatch.setattr(guard, "host_known", lambda config, host: False)
    said, failed = site.connect(text)
    assert failed and said.startswith(words) and "Nothing was sent." in said and site.files() == waits, said
    monkeypatch.setattr(guard, "host_known", known)
    site.paste(code)
    assert "Connected as" in site.connect(text)[0]
    fw, before = site.mcp(), site.files()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    monkeypatch.setattr(guard, "host_known", lambda config, host: False)
    assert fw.side._nonces, "a nonce is kept, so the call goes without a hello"
    told = site.whoami(fw=fw)
    assert told.startswith(words) and "Nothing was sent" not in told and "key" not in told and "Something on the way" not in told, told
    assert site.files() == before
    monkeypatch.setattr(guard, "host_known", known)
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]


# ---- refusals at the door ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("size", [10, 2_000_000])
def test_a_certificate_that_ended_is_told_from_a_lost_answer(site, size):      # noqa: F811
    """The server refuses it inside TLS, and with a long request that word is often lost on the first connection (7.1 item 5)."""
    site.connected()
    found = site.found()
    key = key_grants.allowed(store.read(site.app.config), _key(found), time.time())
    old = certificates.issue(site.app.config, _key(found), key["id"], time.time() - 86400)
    found.files.save_certificate(old)
    fw = site.mcp()
    said = fw.forward({**WHOAMI, "params": {"name": "whoami", "arguments": {"x": "x" * size}}})["error"]["message"]
    assert said == "This agent's permission ended after 30 days. To connect again, ask the user for a new prompt."


def _key(found):
    from annzarro.agent import keys
    return key_grants.key_of(keys.spki(found.files.connection()[1].public_key()))


def test_a_certificate_of_another_annzarro_is_not_known(make):      # noqa: F811
    site, other = make("a"), make("b")      # noqa: F811
    site.connected(), other.connected()
    site.found().files.save_certificate(certificates.issue(other.app.config, _key(site.found()), "0" * 16, time.time() + 86400))
    assert site.whoami().startswith("AnnZarro does not know this agent any more")


def test_a_connection_that_breaks_after_the_request_may_have_done_it(site, monkeypatch):      # noqa: F811
    site.connected()
    real, asked = transport.Connection.request, []

    def lose(self, method, path, *args):
        got = real(self, method, path, *args)
        if path == "/mcp":
            asked.append(1)
            raise transport.ConnectionClosed("broke")
        return got
    monkeypatch.setattr(transport.Connection, "request", lose)
    assert site.whoami() == "No answer came that can be trusted. The call may have happened. Nothing was repeated." and asked == [1]


def test_an_answer_that_was_cut_short_is_not_an_answer(another_door, tmp_path):      # noqa: F811
    """TLS does not say that the end is missing: Python hands on what came."""
    pem = certificate(tmp_path, None, None)
    from annzarro.tests.server.test_agent_way_a import _key_of
    import ssl
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem)
    listener = socket.create_server(("127.0.0.1", 0))

    def serve():
        for _ in range(2):
            with context.wrap_socket(listener.accept()[0], server_side=True) as sock:
                sock.recv(65536)
                sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n{}")
    threading.Thread(target=serve, daemon=True).start()
    side = door.Door("127.0.0.1", listener.getsockname()[1], _key_of(pem))
    with pytest.raises(signed.MayHaveHappened):
        side.request("POST", "/mcp", b"{}", "application/json")
    listener.close()
    assert fingerprint.read(side.door)
