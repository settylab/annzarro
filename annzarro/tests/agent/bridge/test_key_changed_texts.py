"""T2 of contract 0.10.0: somebody changed the texts that are passed by hand, the prompt and the request code. The helper is given another
program's key and address, a site calls itself by this AnnZarro's instance id, and codes are pasted that were made without an invitation, with
one nobody was given, for another user or by another agent.

What is asked each time: did AnnZarro allow anything, or write anything, for somebody the user did not mean; and does the agent's computer
still hold what it held."""
import dataclasses
import http.client
import io
import json
from pathlib import Path

import pytest

from annzarro.agent import fingerprint, messages, wire
from annzarro.agent.bridge import key_mcp, records, transport
from annzarro.server import listeners
from annzarro.server.agent import instance, key_change, key_grants
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)
from annzarro.tests.agent.bridge.prompt_world import CODE, WHOAMI
from annzarro.tests.server.agent_helpers import state_dir_of
from annzarro.tests.server.agent_keys import Agent, Tab, world

AGENTS = (wire.HELLO_PATH, wire.COLLECT_PATH, wire.GUIDE_PATH, wire.MCP_PATH)
NOBODYS = "ABCDEFGHJKMNPQRS"            # 16 characters of an invitation's alphabet that no prompt held


class Got:
    """Everything that agents send to a site, as its owner can keep it."""

    def __init__(self, site):
        self.requests, inner = [], site.app.wsgi_app

        def keep(environ, start_response):
            body = environ["wsgi.input"].read(int(environ.get("CONTENT_LENGTH") or 0))
            environ["wsgi.input"] = io.BytesIO(body)
            headers = {name[5:].replace("_", "-"): value for name, value in environ.items() if name.startswith("HTTP_") and name != "HTTP_HOST"}
            if environ.get("CONTENT_TYPE"):
                headers["Content-Type"] = environ["CONTENT_TYPE"]
            path = environ["PATH_INFO"] + (f"?{environ['QUERY_STRING']}" if environ.get("QUERY_STRING") else "")
            if environ["PATH_INFO"] in AGENTS:
                self.requests.append((environ["REQUEST_METHOD"], path, headers, body))
            return inner(environ, start_response)
        site.app.wsgi_app = keep

    def asked(self):
        return [(method, path.partition("?")[0]) for method, path, _, _ in self.requests]

    def text(self):
        return repr(self.requests)


def _sent(site, method, path, headers, body):
    connection = http.client.HTTPConnection("127.0.0.1", site.port, timeout=20)
    try:
        connection.request(method, path, body=body or None, headers=headers)
        reply = connection.getresponse()
        return reply.status, json.loads(reply.read())
    finally:
        connection.close()


def _at_the_door(site, method, path, headers, body):
    """The same without a certificate, as the entrance hands it on."""
    reply = site.app.test_client().open(path, method=method, data=body, headers=headers, environ_overrides={
        listeners.ENTRANCE: True, listeners.PEER_CERT: None, "REMOTE_ADDR": "127.0.0.1"})
    return reply.status_code, reply.get_json()


def _of_no_use_at(site, got):
    """Every request in ``got``, sent again to ``site`` on both ways: none is let in, and what AnnZarro keeps stays as it is."""
    before, tried = _everything(site), 0
    for method, path, headers, body in got.requests:
        if path.startswith(wire.HELLO_PATH) and wire.SIGNATURE_HEADER.upper() not in headers:
            continue                                # a question anybody may ask
        tried += 1
        for send in (_sent, _at_the_door):
            status, told = send(site, method, path, headers, body)
            if path == wire.COLLECT_PATH:
                assert (status, told) == (200, {"status": "waiting"}), (send.__name__, path, status, told)
            elif path.startswith(wire.HELLO_PATH):
                assert status == 401 or told.get("agent") is None, (send.__name__, path, status, told)
            elif send is _sent and wire.SIGNATURE_HEADER.upper() not in headers:
                # it was sent under the agent's certificate; at the page's port it names no key, and without one nothing is taken over plain http
                assert (status, told) == (403, {"error": "insecure_transport"}), (path, status, told)
            else:
                assert status == 401, (send.__name__, path, status, told)
    assert _everything(site) == before
    return tried


def _everything(site):
    """What is in the state folder, but the logs."""
    return {str(p): p.read_bytes() for p in Path(site.state_dir).rglob("*") if p.is_file() and not p.name.endswith((".log", ".lock"))}


def _no_secret_in(got, site):
    """Nothing that arrived is a token or a part of a private key that the agent's computer holds."""
    text = got.text()
    assert "azagt_" not in text and not [headers for _, _, headers, _ in got.requests if "AUTHORIZATION" in headers or "COOKIE" in headers]
    for name, (content, _) in site.files().items():
        if name.endswith(".key"):
            for line in content.decode().splitlines()[1:-1]:
                assert line not in text, name


# ---- another key and address -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("port", [None, 0], ids=["at the door", "on the page's port"])
def test_with_another_sites_prompt_the_agent_connects_there_and_that_site_gains_nothing_here(make, port):      # noqa: F811
    here, there = make("a"), make("b")
    here.home = there.home                          # one computer, with a connection to each
    here.connected("Agent H", port=port)
    got = Got(there)
    assert there.connected("Agent A", port=port) and there.whoami()["datasets"] == ["a.zarr"], "the agent trusts the prompt it was given"
    assert ("POST", wire.COLLECT_PATH) in got.asked() and ("POST", wire.MCP_PATH) in got.asked()
    _no_secret_in(got, there)
    assert _of_no_use_at(here, got) >= 2
    assert [g["name"] for g in here.tab.poll()["grants"]] == ["Agent H"] and here.tab.poll()["requests"] == []
    assert here.whoami("Agent H")["datasets"] == ["a.zarr"], "the connection here works as before"


@pytest.fixture
def twins(make, tmp_path):      # noqa: F811
    """AnnZarro and a site with a key of its own that claims the same instance id."""
    here = make("a")
    (state_dir_of(tmp_path / "b") / instance.FILE_NAME).write_bytes((Path(here.state_dir) / instance.FILE_NAME).read_bytes())
    (tmp_path / "b" / "state" / instance.FILE_NAME).chmod(0o600)
    there = make("b")
    there.home = here.home
    assert _sent(here, "GET", wire.HELLO_PATH, {}, b"")[1]["instance"] == _sent(there, "GET", wire.HELLO_PATH, {}, b"")[1]["instance"]
    return here, there


@pytest.mark.parametrize("port", [None, 0], ids=["at the door", "on the page's port"])
def test_a_site_with_the_same_instance_id_in_annzarros_place_is_told_nothing(twins, monkeypatch, port):      # noqa: F811
    """It answers at AnnZarro's own address and ports: the running agent and a new ``connect`` find another key."""
    here, there = twins
    text, before = here.connected(port=port), here.files()
    got, real = Got(there), transport.connect_socket
    moved = {here.port: there.port, here.door.port: there.door.port}
    monkeypatch.setattr(transport, "connect_socket", lambda target, *a, **k: real(dataclasses.replace(target, port=moved.get(target.port, target.port)), *a, **k))
    said = here.whoami()
    assert "is not the AnnZarro of this prompt: its key is another one. Nothing was sent." in said, said         # at the door as on the page's port
    for again in (text, here.prompt(port=port)):
        said, failed = here.connect(again)
        assert failed and ("its key is another one. Nothing was sent." in said or "does not answer there now" in said), said
    assert here.files() == before
    assert set(got.asked()) <= {("GET", wire.HELLO_PATH)} and not [h for _, _, h, _ in got.requests if any("ANNZARRO" in name for name in h)]
    monkeypatch.setattr(transport, "connect_socket", real)
    assert here.whoami()["datasets"] == ["a.zarr"]


@pytest.mark.parametrize("port", [None, 0], ids=["at the door", "on the page's port"])
def test_the_prompt_of_a_site_with_the_same_instance_id_leaves_the_connection_as_it_is(twins, port):      # noqa: F811
    here, there = twins
    here.connected(port=port)
    before, got = here.files(), Got(there)
    text = there.prompt(port=port)
    code = there.code(text)
    assert "has not allowed this request yet" in there.connect(text)[0] and ("POST", wire.COLLECT_PATH) in got.asked()
    now = here.files()
    assert {name: now[name] for name in before} == before and sorted(set(now) - set(before))[0].endswith(".waiting.json")
    assert here.row()["status"] == "allowed" and here.whoami()["datasets"] == ["a.zarr"]
    _no_secret_in(got, here)
    here.prompt()
    here.paste(code)                                # even the code it can name here is of no use to it
    assert _of_no_use_at(here, got) >= 1
    assert [g["name"] for g in here.tab.poll()["grants"]] == ["Agent A"]


# ---- whose connection a saved one is: the instance id, the agent's name and AnnZarro's key ------------------------------------------------



def _at(site, name="Agent A"):
    """What ``annzarro mcp`` finds for the address of ``site``: ``(AnnZarro's key, the grant)``; None where it finds nothing."""
    found = key_mcp.find(site.address, name, home=site.home)
    return found and found.record and (found.record["server_key"], found.record["grant"])


def _connections(site):
    return [f.record for f in records.known(site.home) if f.record]


@pytest.mark.parametrize("port", [None, 0], ids=["at the door", "on the page's port"])
def test_a_site_with_the_same_instance_id_that_allows_the_agent_gets_a_connection_of_its_own(twins, port):      # noqa: F811
    """The user pasted the code there too. Two connections of one name, each found by its address, and nothing of the first was written."""
    here, there = twins
    text, before, mine = here.connected(port=port), here.files(), _at(here)
    there.connected(port=port)
    now = here.files()
    assert {name: now.get(name) for name in before} == before, "the first connection's files"
    assert _at(here) == mine and _at(there) and _at(there)[0] != mine[0] and len(_connections(here)) == 2
    for site in (here, there, here):
        told = site.whoami()
        assert isinstance(told, dict) and told["datasets"] == ["a.zarr"], told
    assert here.connect(text)[0].startswith("Already connected") and _at(here) == mine


@pytest.mark.parametrize("port", [None, 0], ids=["at the door", "on the page's port"])
def test_after_new_key_the_connection_at_the_same_address_is_replaced_and_the_helper_says_so(site, port):      # noqa: F811
    site.connected(port=port)
    before, files = _at(site), site.files()
    key_change.now(site.app.config, instance.instance_id(site.app.config))          # the user pressed New key
    site.tab = Tab(site.app, "a")                                                   # which locked the page
    said = {}
    for name in ("Agent A", "Agent B"):
        text = site.prompt(port=port)
        first = site.connect(text, name)[0]
        if name == "Agent A":
            kept = site.files()
            assert {end: kept.get(end) for end in files} == files, "nothing is replaced before the user allowed it"
        site.paste(CODE.search(first).group())
        last, failed = site.connect(text, name)
        assert not failed and f"Connected as '{name}'" in last, last
        said[name] = {CODE.sub("CODE", line).replace(name, "NAME") for line in (first + "\n" + last).splitlines()}
    assert [r["name"] for r in _connections(site)].count("Agent A") == 1 and _at(site)[0] != before[0]
    told = site.whoami()
    assert isinstance(told, dict) and told["datasets"] == ["a.zarr"], told
    assert said["Agent A"] - said["Agent B"], "the words are those of an agent that had no connection here"


@pytest.mark.parametrize("port", [None, 0], ids=["at the door", "on the page's port"])
def test_a_prompt_with_the_key_that_was_announced_is_for_the_connection_there_is(site, port):      # noqa: F811
    """The change was announced and its day came: the new prompt names another key than the one the agent connected with."""
    site.connected(port=port)
    old, grant = _at(site)
    announced = key_change.announce(site.app.config, instance.instance_id(site.app.config))[0]
    found = site.found()
    found.files.save_record({**found.record, "next_server_key": announced})          # as the helper keeps what it was told
    site.later(4 * 86400)
    assert site.whoami()["datasets"] == ["a.zarr"], "in use: a week without a call would end its permission"
    site.later(4 * 86400 + 1)
    text = site.prompt(port=port)
    assert fingerprint.read_connect_string(text).fingerprint == announced != old
    said, failed = site.connect(text)
    assert not failed and said.startswith("Already connected"), said
    assert [(r["server_key"], r["grant"]) for r in _connections(site)] == [(announced, grant)]
    assert site.tab.poll()["requests"] == [] and [g["id"] for g in site.tab.poll()["grants"]] == [grant]
    told = site.whoami()
    assert isinstance(told, dict) and told["datasets"] == ["a.zarr"], told


# ---- codes -------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("invite", ["", NOBODYS], ids=["no invitation", "one nobody was given"])
def test_a_code_without_an_invitation_of_the_user_is_taken_and_nothing_collects_it(tmp_path, monkeypatch, invite):
    app, clock = world(tmp_path, monkeypatch)
    tab, agent = Tab(app, "a"), Agent(app)
    live = tab.prompt()
    assert tab.paste(agent.code(invite)).status_code == 200
    for _ in range(2):
        for said in ("", invite, live):
            assert agent.collect(said)["status"] in ("waiting", "invitation_ended"), said
    assert agent.tool("whoami")[0] == 401
    assert tab.poll()["grants"] == [] and [r["status"] for r in tab.poll()["requests"]] == ["waiting"]
    clock.on(key_grants.REQUEST_S + 1)
    assert [(r["status"], r["ended"]) for r in tab.poll()["requests"]] == [("ended", "not_collected")]
    assert agent.collect(invite)["status"] != "allowed"


@pytest.mark.parametrize("first", ["alice", "bob"])
def test_where_two_users_paste_one_code_the_agent_goes_to_the_one_whose_prompt_it_had(tmp_path, monkeypatch, first):
    app, clock = world(tmp_path, monkeypatch, auth=True)
    tabs = {"alice": Tab(app, "a", "alice"), "bob": Tab(app, "b", "bob")}
    agent, hers, _ = Agent(app), tabs["alice"].prompt(), tabs["bob"].prompt()
    for name in sorted(tabs, key=lambda name: name != first):
        assert tabs[name].paste(agent.code(hers)).status_code == 200
        clock.on(1)
    told = agent.collect(hers)
    assert (told["status"], told["user"]) == ("allowed", "alice")
    assert [g["name"] for g in tabs["alice"].poll()["grants"]] == ["Agent A"]
    assert tabs["bob"].poll()["grants"] == [] and [r["status"] for r in tabs["bob"].poll()["requests"]] in ([], ["waiting"])
    clock.on(key_grants.REQUEST_S + 1)
    assert tabs["bob"].poll()["grants"] == [] and {r["ended"] for r in tabs["bob"].poll()["requests"]} <= {"not_collected"}
    assert agent.collect("")["user"] == "alice" and agent.tool("whoami") == (200, None)


def test_the_name_shown_is_the_agents_own_whatever_somebody_else_said_with_its_key(tmp_path, monkeypatch):
    app, _ = world(tmp_path, monkeypatch)
    tab, agent = Tab(app, "a"), Agent(app)
    invite = tab.prompt()
    tab.paste(agent.code(invite))
    other = Agent(app, "Somebody else")
    said = other.body(invite, key=agent.body(invite)["key"])            # the agent's public key, the signature of another one
    for body in (said, {**said, "signature": ""}, {**agent.body(invite), "name": "Somebody else"}):
        reply = other.ask("POST", wire.COLLECT_PATH, certified=False, json=body)
        assert (reply.status_code, reply.get_json()) == (200, {"status": "waiting"})
    assert "Somebody else" not in json.dumps(tab.poll())
    assert agent.collect(invite)["status"] == "allowed"
    assert [g["name"] for g in tab.poll()["grants"]] == ["Agent A"]


def test_the_code_of_another_agent_that_had_the_prompt_is_allowed_when_the_user_pastes_it(tmp_path, monkeypatch):
    """Not closed, and not to be taken for closed: a code says which key and which prompt, not whose key. Who reads the prompt while it is
    live and gets the user to paste their code instead of the agent's is connected, under the name they choose. What is left to the user is
    the line in the panel, and that the agent they meant is not connected."""
    app, _ = world(tmp_path, monkeypatch)
    tab = Tab(app, "a")
    meant, other, invite = Agent(app), Agent(app), tab.prompt()
    assert messages.request_code(invite, other.spki) != messages.request_code(invite, meant.spki)
    tab.paste(other.code(invite))
    assert meant.collect(invite) == {"status": "waiting"}
    assert other.collect(invite)["status"] == "allowed" and other.tool("whoami") == (200, None)
    assert [g["name"] for g in tab.poll()["grants"]] == ["Agent A"], "the panel shows the name it gave itself"
    assert meant.collect(invite) == {"status": "waiting"} and meant.tool("whoami")[0] == 401
