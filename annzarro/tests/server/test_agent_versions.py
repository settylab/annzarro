"""Protection versions at AnnZarro's side, on both ways (annzarro/server/agent/versions.py; contract 0.10.0, 8.1 to 8.4; T10 and T11 as far as
the server goes).

This release has version 1 alone. So that the switch is not used first when it is needed, **version 9 stands in** here: version 1 under
another number. It exists only in these tests."""
import itertools
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys

import pytest

from annzarro.agent import next_key, signed, version1, versions, wire
from annzarro.server.agent import grants, instance, key_change, limits, owner, store
from annzarro.server.agent import versions as check
from annzarro.server.policy import REGISTRY
from annzarro.tests.server.signed_helpers import CALL, Signer, Tab, joined, world
from annzarro.tests.server.test_agent_entrance import HELLO, allowed_agent, client_context, serve  # noqa: F401  (a fixture)

HEADER = "X-AnnZarro-Versions"
WAYS = ["entrance", "page"]
PING = {"jsonrpc": "2.0", "id": 1, "method": "ping"}


@pytest.fixture
def stand_in(monkeypatch):
    """``stand_in(app, known, used, least)``: what AnnZarro has, the version this connection is of, and ``agent.min_version``."""
    def put(app, known=(1, 9), used=1, least=1):
        monkeypatch.setattr(versions, "KNOWN", known)
        monkeypatch.setattr(version1, "NUMBER", used)
        monkeypatch.setattr(REGISTRY.get("agent.min_version").type, "max", max(known))
        app.config["agent"] = {**app.config["agent"], "min_version": least}
    return put


@pytest.fixture
def made(tmp_path, monkeypatch):
    """``(app, tab, agent)``: one agent with one grant, which can come both ways."""
    app, _ = world(tmp_path, monkeypatch)
    tab = Tab(app, "a")
    agent = joined(app, tab)
    agent.certificate = agent.collect("")["certificate"]
    return app, tab, agent


def ask(agent, way, said, method="POST", path="/mcp", message=CALL):
    """``(status, body)`` of a request that says ``said`` (None: nothing) of the agent's versions."""
    body = json.dumps(message).encode() if method == "POST" else b""
    kind = "application/json" if method == "POST" else ""
    if way == "page":
        agent.side.versions = said or ""
        answer = agent.side.request(method, path, body, kind)
        return answer.status, answer.json()
    reply = agent.ask(method, path, data=body, headers={"Content-Type": kind, **({HEADER: said} if said is not None else {})})
    return reply.status_code, reply.get_json(silent=True)


def refused(version, here, least=1):
    return 426, {"error": "use_version", "version": version, "versions": here, "min_version": least}


# ---- the rule ---------------------------------------------------------------------------------------------------------------------

def test_the_rule_for_every_meeting_of_two_lists(stand_in, made):
    """An agent goes on only where its version is taken here, is one it says it has, and is the best of both. It is never sent to a lower one."""
    app, _, _ = made
    lists = [c for n in range(1, 4) for c in itertools.combinations((1, 2, 9), n)]
    seen = set()
    for known, used, least, said in itertools.product(lists, (1, 2, 9), (1, 2, 9), [None, *lists]):
        if least > max(known):
            continue
        stand_in(app, known, used, least)
        here, theirs = [v for v in known if v >= least], said or (used,)
        both = [v for v in here if v in theirs]
        found = check.refusal(app.config, said and ",".join(map(str, said)))
        if both and max(both) == used:
            assert found is None, (known, used, least, said)
        else:
            higher = [v for v in both if v > used]
            assert found == refused(max(higher, default=None), here, least), (known, used, least, said)
        seen.add(found and (found[1]["version"] is None))
    assert seen == {None, True, False}


# ---- T10 on both ways --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("way", WAYS)
def test_a_version_only_one_side_has_changes_nothing(made, stand_in, way):
    app, _, agent = made
    assert ask(agent, way, "1")[0] == 200
    assert ask(agent, way, "1,9")[0] == 200, "only the agent has it"
    stand_in(app)
    assert ask(agent, way, "1")[0] == 200, "only AnnZarro has it"


@pytest.mark.parametrize("way", WAYS)
def test_an_agent_below_the_best_version_of_both_is_told_which(made, stand_in, way):
    app, _, agent = made
    stand_in(app)
    for asked in (("POST", "/mcp"), ("GET", wire.GUIDE_PATH)):
        assert ask(agent, way, "1,9", *asked) == refused(9, [1, 9]), asked
    stand_in(app, used=9)
    assert ask(agent, way, "1,9")[0] == 200


def test_use_version_has_no_upgrade_header(made, stand_in):
    """HTTP asks for one with this status; the name of the error says it here (contract 8.2)."""
    app, _, agent = made
    stand_in(app)
    reply = agent.ask("POST", "/mcp", json=CALL, headers={HEADER: "1,9"})
    agent.side.versions = "1,9"
    assert reply.status_code == agent.call().status == 426
    assert "upgrade" not in {name.lower() for name, _ in [*reply.headers, *agent.way.seen[-1][1].headers]}


@pytest.mark.parametrize("way", WAYS)
def test_a_version_retired_here(made, stand_in, way):
    app, _, agent = made
    stand_in(app, least=9)
    assert ask(agent, way, "1") == ask(agent, way, None) == refused(None, [9], 9)
    assert ask(agent, way, "1,9") == refused(9, [9], 9)


@pytest.mark.parametrize("way", WAYS)
def test_a_version_the_agent_retired(made, stand_in, way):
    """It knows only a later one, and says so on a connection of version 1."""
    app, _, agent = made
    assert ask(agent, way, "9") == refused(None, [1])
    stand_in(app)
    assert ask(agent, way, "9") == refused(9, [1, 9])
    stand_in(app, used=9)
    assert ask(agent, way, "1") == refused(None, [1, 9]), "and nobody is sent down to version 1"


@pytest.mark.parametrize("way", WAYS)
def test_without_a_list_an_agent_has_the_version_it_uses(made, stand_in, way):
    app, _, agent = made
    assert ask(agent, way, None)[0] == 200
    stand_in(app)
    assert ask(agent, way, None)[0] == 200


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("said", ["1,1", "9,1", "1, 9", "1,", "0", "01", "1;9", "x", "1" * 500])
def test_a_damaged_list_is_refused(made, way, said):
    assert ask(made[2], way, said) == (400, {"error": "bad_request"})


@pytest.mark.parametrize("way", WAYS)
def test_a_refused_request_counts_for_nothing_and_runs_nothing(made, stand_in, way, monkeypatch):
    app, _, agent = made
    counted, take = [], limits.take
    monkeypatch.setattr(limits, "take", lambda config, grant, budget: counted.append(budget) or take(config, grant, budget))
    stand_in(app)
    look = {**CALL, "params": {"name": "describe_dataset", "arguments": {"dataset": "a.zarr"}}}
    assert ask(agent, way, "1,9", message=look)[0] == 426 and counted == []
    assert ask(agent, way, "1", message=look)[0] == 200 and len(counted) == 1


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("said,status", [("9", 426), ("x", 400), ("1", 200)])
def test_a_refused_version_is_no_use_of_the_grant(made, way, said, status, monkeypatch):
    """An agent that asks every day and is refused each time ends after 7 unused days, as if it had not come."""
    app, _, agent = made
    moved, real = [0], grants.clock
    monkeypatch.setattr(grants, "clock", lambda: real() + moved[0])
    assert ask(agent, way, "1")[0] == 200
    before = store.read(app.config)
    for day in range(1, 7):
        moved[0] = day * 86400
        agent.side._nonces = []                 # only AnnZarro's clock moves here
        assert ask(agent, way, said)[0] == status, day
        assert (store.read(app.config) == before) is (status != 200), day
    moved[0] = 7 * 86400 + 60
    agent.side._nonces = []
    assert ask(agent, way, "1") == (401, {"error": "ended", "why": "unused"}) if status != 200 else ask(agent, way, "1")[0] == 200


@pytest.mark.parametrize("way", WAYS)
def test_an_agent_that_has_ended_hears_that_and_not_its_version(made, stand_in, way):
    app, tab, agent = made
    stand_in(app)
    tab.post(f"grants/{agent.side.grant}/revoke")
    assert ask(agent, way, "1,9") == (401, {"error": "ended", "why": "removed"})


@pytest.mark.parametrize("way", WAYS)
def test_nobody_connects_with_a_version_that_is_not_the_one_to_use(made, stand_in, way):
    """The user pasted the code; the agent is told before anything is written."""
    app, tab, _ = made
    agent, invite = Signer(app, "Agent B"), tab.prompt()
    tab.paste(agent.code(invite))
    collect = agent.ask_to_collect if way == "page" else agent.collect
    stand_in(app, least=9)
    before = store.read(app.config)
    assert collect(invite) == refused(None, [9], 9)[1]
    assert store.read(app.config) == before
    stand_in(app)
    assert collect(invite)["status"] == "allowed"


def test_hello_says_what_is_offered_to_everybody(made, stand_in):
    app, _, agent = made
    for known, least, here in (((1,), 1, [1]), ((1, 9), 1, [1, 9]), ((1, 9), 9, [9])):
        stand_in(app, known, least=least)
        for told in (agent.hello(), agent.side.hello(), agent.side.request("GET", wire.HELLO_PATH).json()):
            assert (told["versions"], told["min_version"]) == (here, least)
        assert agent.call().versions == ",".join(map(str, here))


def test_hello_and_the_signed_answers_say_the_versions_and_the_next_key(made, stand_in):
    """Both are fields of the same answers, and neither may push the other out."""
    app, _, agent = made
    stand_in(app)
    new = key_change.announce(app.config, instance.instance_id(app.config))[0]
    for told in (agent.hello(), agent.side.hello(), agent.side.request("GET", wire.HELLO_PATH).json()):
        assert told["versions"] == [1, 9] and next_key.read(told["next_key"], grants.clock()).fingerprint == new
    answer = agent.call()
    assert answer.versions == "1,9" and next_key.read(answer.next_key, grants.clock()).fingerprint == new


def test_the_run_file_says_what_is_offered(serve, monkeypatch):  # noqa: F811
    monkeypatch.setattr(versions, "KNOWN", (1, 9))
    served = serve()
    assert json.loads(owner.run_file(served.app.config, served.app.extensions["annzarro_agent"].instance).read_text(encoding="utf-8"))["versions"] == [1, 9]


# ---- somebody on the way ------------------------------------------------------------------------------------------------------------

def changed(headers, to):
    """``headers`` with other ones of this name: ``to`` is a list of values."""
    return [(k, v) for k, v in headers if k.lower() != HEADER.lower()] + [(HEADER, value) for value in to]


@pytest.mark.parametrize("to", [["1"], ["9"], [], [""], ["1", "9"], ["1,9", "1,9"], ["1,9", "1"], ["1,9 "], ["x"]],
                         ids=["lowered", "only-later", "missing", "empty", "split", "doubled", "a-second", "a-space", "damaged"])
def test_a_list_changed_on_the_way_to_annzarro_never_counts(made, stand_in, to):
    """The agent signed its list. What AnnZarro decides, it decides from that one, or nothing at all and without a signature."""
    app, _, agent = made
    stand_in(app)
    agent.side.versions = "1,9"
    agent.way.out = lambda m, p, h, b: (m, p, changed(h, to) if p == "/mcp" else h, b)
    try:
        answer = agent.call()
    except signed.SomethingAnswered as error:
        assert error.status == 401
    else:
        assert to == ["1", "9"] and (answer.status, answer.json()) == refused(9, [1, 9]), "the server's joining of two headers gave what was signed"


@pytest.mark.parametrize("to", [["1"], [], ["1", "1,9"], ["1,9", "1,9"], ["1,9,10"], ["x"]],
                         ids=["lowered", "missing", "a-second", "doubled", "raised", "damaged"])
def test_a_list_changed_on_the_way_back_is_not_annzarros(made, stand_in, to):
    app, _, agent = made
    stand_in(app)
    agent.side.hello()
    agent.way.back = lambda raw: raw._replace(headers=changed(raw.headers, to))
    with pytest.raises(signed.SomethingAnswered):
        agent.call()


def test_a_hello_with_a_lowered_list_is_not_annzarros(made, stand_in):
    app, _, agent = made
    stand_in(app)

    def lower(raw):
        body = raw.body.replace(b'"versions": [1, 9]', b'"versions": [1]')
        assert body != raw.body
        return raw._replace(body=body)
    agent.way.back = lower
    with pytest.raises(signed.WrongKey):
        agent.side.hello()


def test_use_version_made_up_on_the_way_is_not_annzarros(made):
    _, _, agent = made
    agent.side.hello()
    agent.way.back = lambda raw: raw._replace(status=426, body=json.dumps(refused(1, [1])[1]).encode())
    with pytest.raises(signed.SomethingAnswered):
        agent.call()


# ---- on the entrance's own sockets ---------------------------------------------------------------------------------------------------

def test_lists_at_the_real_entrance(serve, tmp_path):  # noqa: F811
    served = serve()
    cert, _ = allowed_agent(served, tmp_path)
    body = json.dumps(PING).encode()

    def told(*lists):
        with served.connect(cert) as sock:
            sock.sendall(b"POST /mcp HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: %d\r\n" % len(body)
                         + b"".join(b"%s: %s\r\n" % (name, value) for name, value in lists) + b"\r\n" + body)
            return int(b"".join(iter(lambda: sock.recv(65536), b"")).split()[1])
    name = HEADER.encode()
    assert told() == told((name, b"1")) == told((name.lower(), b"1,9")) == 200
    assert told((name, b"9")) == 426
    assert told((name, b"1"), (name, b"9")) == told((name, b"1"), (name.lower(), b"1")) == told((name, b"1"), (name, b"")) == 400
    assert told((b"X_AnnZarro_Versions", b"9")) == 200, "another name is no list"
    assert served.ask("GET", HELLO, headers={HEADER: "x"}).status == 200, "hello says what there is to whoever asks"


# ---- T11: the key exchange with an older OpenSSL ---------------------------------------------------------------------------------------

#: run by the other Python, which has nothing of AnnZarro but the one file: ``role, version1.py, port or certificate``
OLDER = """
import importlib.util, socket, ssl, sys
role, path, what = sys.argv[1:]
spec = importlib.util.spec_from_file_location("version1", path)
version1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(version1)
assert not version1.has_hybrid()
if role == "client":
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    version1.restrict(context)
    sock = context.wrap_socket(socket.create_connection(("127.0.0.1", int(what)), 20))
    print(sock.version(), version1.agreed(sock))
else:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    version1.restrict(context)
    context.load_cert_chain(what)
    listening = socket.create_server(("127.0.0.1", 0))
    listening.settimeout(30)
    print(listening.getsockname()[1], flush=True)
    for _ in range(int(sys.stdin.readline())):
        try:
            sock = context.wrap_socket(listening.accept()[0], server_side=True)
            sock.sendall(b"%s %s" % (sock.version().encode(), str(version1.agreed(sock)).encode()))
            sock.close()
        except (ssl.SSLError, ConnectionError):
            pass
"""


@pytest.fixture(scope="module")
def older_python():
    """A Python of 3.8 or later whose OpenSSL has TLS 1.3 and is older than 3.5: ``ANNZARRO_OLDER_OPENSSL_PYTHON``, or the system's."""
    # macOS's own is built with LibreSSL, which calls itself 2.0 and has no TLS 1.3
    look = "import ssl, sys; sys.exit(not (sys.version_info >= (3, 8) and ssl.HAS_TLSv1_3 and (1, 1, 1) <= ssl.OPENSSL_VERSION_INFO[:3] < (3, 5)))"
    for python in (os.environ.get("ANNZARRO_OLDER_OPENSSL_PYTHON"), "/usr/bin/python3"):
        if python and shutil.which(python) and subprocess.run([python, "-I", "-c", look], capture_output=True, timeout=60).returncode == 0:
            return python
    pytest.skip("no Python with an OpenSSL older than 3.5 here")


newer = pytest.mark.skipif(not version1.has_hybrid(), reason="this side's OpenSSL is the older one")


@newer
def test_an_older_openssl_connects_to_the_entrance(serve, older_python):  # noqa: F811
    done = subprocess.run([older_python, "-I", "-c", OLDER, "client", version1.__file__, str(serve().port)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.stdout.split() == ["TLSv1.3", "True"], done.stderr


@newer
def test_a_newer_openssl_connects_to_an_older_one_by_p_384_alone(serve, older_python, tmp_path):  # noqa: F811
    served = serve()
    cert, _ = allowed_agent(served, tmp_path)
    server = subprocess.Popen([older_python, "-I", "-c", OLDER, "server", version1.__file__, cert], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        port = int(server.stdout.readline())
        server.stdin.write("2\n")
        server.stdin.flush()
        # a client that has only X25519 finds nothing in common: the older side offers P-384 alone, not merely first
        other = client_context()
        other.set_ecdh_curve("X25519")
        with pytest.raises(OSError):
            other.wrap_socket(socket.create_connection(("127.0.0.1", port), 20)).recv(1)
        ours = client_context()
        version1.restrict(ours)
        with ours.wrap_socket(socket.create_connection(("127.0.0.1", port), 20)) as sock:
            assert version1.agreed(sock) and sock.recv(100) == b"TLSv1.3 True"
    finally:
        server.kill()
        server.wait()
        server.stdin.close()
        server.stdout.close()


def test_hello_names_the_side_with_the_older_openssl(made, monkeypatch):
    _, _, agent = made
    for openssl, hybrid in (((3, 4, 9, 0, 0), False), ((3, 5, 0, 0, 0), True)):
        monkeypatch.setattr(ssl, "OPENSSL_VERSION_INFO", openssl)
        assert agent.side.hello()["hybrid"] is agent.hello()["hybrid"] is hybrid
