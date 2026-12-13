"""The bridge over plain HTTP beyond loopback (operator ruling on item 13): the server decides. A code and a token go only where its
``hello`` says the request came over plain HTTP and pairing is open (a server with sign-in), and a token only after ``prove``."""
import io
import json
import os

import pytest

from annzarro.agent.bridge import code_file, connect, mcp_stdio, tokens
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import CODE, INSTANCE, OTHER_INSTANCE, StubAnnZarro, StubProxy

SHORT = INSTANCE[:8]
NO_ENV = {}
RPC = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
HELLO = "/api/v1/agent/hello"


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANNZARRO_AGENT_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture
def stub():
    """A server with sign-in reached over plain HTTP."""
    s = StubAnnZarro()
    s.transport = "http"
    yield s
    s.stop()


@pytest.fixture
def proxy(stub):
    """Makes the stub reachable under a name that is not loopback."""
    p = StubProxy(stub.port)
    p.url = f"http://annz.example:{stub.port}"
    p.address = f"http://127.0.0.1:{p.port}"
    yield p
    p.stop()


def record(stub, proxy, **changes):
    return {"url": proxy.url, "instance": INSTANCE, "pin": None, "ca": None, "token": stub.token, "grant": "g1", **changes}


def forward(rec, proxy):
    fw = mcp_stdio.Forwarder(rec, proxy=proxy.address, env=NO_ENV, state_dir=None)
    try:
        return fw.forward(dict(RPC))
    finally:
        fw.close()


def token_sent(stub):
    return [r["path"] for r in stub.requests if "Authorization" in r["headers"] or stub.token.encode() in r["body"]]


def test_a_code_goes_over_plain_http_to_a_server_that_takes_it(stub, proxy, home):
    why = connect.refusal(proxy.url, False, proxy.address)
    assert why is None
    out = connect.connect_with_code(proxy.url, SHORT, CODE, "Claude", proxy=proxy.address, home=str(home), env=NO_ENV)
    assert out.get("plain_http") is True and stub.paths() == [HELLO, "/api/v1/agent/pair"]
    assert tokens.load(INSTANCE, str(home))["url"] == proxy.url


# what ``hello`` says: (pairing, transport). Only ("open", "http") takes a secret over plain HTTP beyond loopback
REFUSING = [("insecure", "http"), ("open", "loopback"), ("open", "https"), ("open", None)]
IDS = ["no-sign-in", "sees-loopback", "sees-https", "no-transport"]


@pytest.mark.parametrize("pairing,transport", REFUSING, ids=IDS)
def test_a_code_is_not_sent_where_the_server_does_not_say_it_takes_plain_http(stub, proxy, home, pairing, transport):
    stub.pairing, stub.transport = pairing, transport
    with pytest.raises(connect.ConnectError) as e:
        connect.connect_with_code(proxy.url, SHORT, CODE, "Claude", proxy=proxy.address, home=str(home), env=NO_ENV)
    assert "plain HTTP over a network" in str(e.value)
    assert stub.paths() == [HELLO] and not (home / "agents").exists()


@pytest.mark.parametrize("transport,told", [("http", 1), ("loopback", 0)], ids=["over-http", "over-loopback"])
def test_connect_tells_the_user_once_that_the_connection_is_plain_http(stub, proxy, monkeypatch, capsys, transport, told):
    monkeypatch.setattr(mcp_stdio, "PROVE_ON_LOOPBACK", True)          # for the loopback case (test_connect.py)
    monkeypatch.setattr("sys.stdin", io.StringIO(CODE + "\n"))
    stub.transport = transport
    where = [proxy.url, "--proxy", proxy.address] if transport == "http" else [stub.url]
    assert main(["agent", "connect", *where, "--instance", SHORT, "--code-stdin", "--name", "Claude"]) == 0
    out = capsys.readouterr().out
    assert out.count("--cert-sha256") == told and out.count("SSH tunnel") == told


def test_a_code_file_is_kept_where_the_server_does_not_take_plain_http(stub, proxy, home, capsys):
    stub.pairing = "insecure"
    path = code_file.path_of(SHORT)
    path.parent.mkdir(parents=True, mode=0o700)
    os.chmod(path.parent.parent, 0o700)
    path.write_text(CODE)
    os.chmod(path, 0o600)
    words = ["agent", "connect", proxy.url, "--proxy", proxy.address, "--instance", SHORT, "--code-file"]
    assert main(words) == 1
    assert "plain HTTP over a network" in capsys.readouterr().err
    assert stub.paths() == [HELLO] and path.read_text() == CODE


def test_a_token_goes_over_plain_http_after_hello_and_the_grants_proof(stub, proxy):
    answer = forward(record(stub, proxy), proxy)
    assert answer.get("result") == {"echo": "tools/list"}, answer
    assert stub.paths() == [HELLO, "/api/v1/agent/prove", "/mcp"] and token_sent(stub) == ["/mcp"]


@pytest.mark.parametrize("pairing,transport", REFUSING, ids=IDS)
def test_a_token_is_not_sent_where_the_server_does_not_say_it_takes_plain_http(stub, proxy, pairing, transport):
    stub.pairing, stub.transport = pairing, transport
    answer = forward(record(stub, proxy), proxy)
    assert "plain HTTP beyond this computer" in answer["error"]["message"]
    assert stub.paths() == [HELLO] and token_sent(stub) == []


@pytest.mark.parametrize("change,sentence,paths", [
    ("proof", "could not prove", [HELLO, "/api/v1/agent/prove"]),
    ("instance", "not the AnnZarro this token was made for", [HELLO]),
    ("grant", "this record cannot prove its server", [HELLO]),
], ids=["wrong-proof", "another-instance", "no-grant"])
def test_a_token_is_not_sent_over_plain_http_to_a_server_that_cannot_prove_itself(stub, proxy, change, sentence, paths):
    rec = record(stub, proxy)
    if change == "proof":
        stub.knows_token = False
    elif change == "instance":
        stub.instance = OTHER_INSTANCE
    else:
        del rec["grant"]
    answer = forward(rec, proxy)
    assert sentence in answer["error"]["message"], answer
    assert stub.paths() == paths and token_sent(stub) == []


def test_the_refusal_names_only_ways_that_work():
    """`agent connect` sends no code through a tunnel to plain loopback without the run file (Q8), so the refusal offers none."""
    from annzarro.agent.bridge.reach import PLAIN_HTTP_MESSAGE
    assert "tunnel" not in PLAIN_HTTP_MESSAGE
    assert "--cert-sha256" in PLAIN_HTTP_MESSAGE and "`annzarro agent connect --local` on the computer it runs on" in PLAIN_HTTP_MESSAGE


def test_the_note_cannot_be_taken_out_of_the_answer(stub, proxy, monkeypatch, capsys):
    """The bridge knows its own URL is plain HTTP beyond loopback; it does not wait to be told."""
    monkeypatch.setattr("sys.stdin", io.StringIO(CODE + "\n"))
    stub.pair_without_transport = True
    assert main(["agent", "connect", proxy.url, "--proxy", proxy.address, "--instance", SHORT, "--code-stdin", "--name", "Claude"]) == 0
    assert capsys.readouterr().out.count("--cert-sha256") == 1


# ---- a proxy the server was not told of -------------------------------------------------------------------------------------

def says_the_proxy_is_not_declared(text):
    return "a proxy in front of it is not declared" in text and "server.proxy_count" in text and "Use HTTPS" not in text


def test_a_refusal_behind_an_undeclared_proxy_names_it(stub, proxy, home):
    stub.pairing, stub.why = "insecure", "undeclared_proxy"
    with pytest.raises(connect.ConnectError) as e:
        connect.connect_with_code(proxy.url, SHORT, CODE, "Claude", proxy=proxy.address, home=str(home), env=NO_ENV)
    assert says_the_proxy_is_not_declared(str(e.value)), str(e.value)
    assert stub.paths() == [HELLO]


def test_connect_says_why_the_lifetime_is_short_behind_an_undeclared_proxy(stub, monkeypatch, capsys):
    """An address that is not plain HTTP beyond this machine (the user's own end): the server's reason decides the sentence."""
    monkeypatch.setattr(mcp_stdio, "PROVE_ON_LOOPBACK", True)          # the stub stands for the far end (test_connect.py)
    monkeypatch.setattr("sys.stdin", io.StringIO(CODE + "\n"))
    stub.why = "undeclared_proxy"
    assert main(["agent", "connect", stub.url, "--instance", SHORT, "--code-stdin", "--name", "Claude"]) == 0
    out = capsys.readouterr().out
    assert says_the_proxy_is_not_declared(out) and "--cert-sha256" not in out


def test_a_refused_message_behind_an_undeclared_proxy_does_not_blame_the_token(stub, proxy):
    stub.mcp_error, stub.why = "insecure_transport", "undeclared_proxy"
    said = forward(record(stub, proxy), proxy)["error"]["message"]
    assert says_the_proxy_is_not_declared(said) and "revoked" not in said, said
