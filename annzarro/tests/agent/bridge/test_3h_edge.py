"""M2-CONTRACT 3h, the bridge's items: the run file's address as written (3c), the retry of a 429 (7), `would_send` (8), a hostile body (L7),
the unlock text (3e) and one limit for figures and bodies (L22). Each test fails on the bridge before these fixes."""
import io
import json

import pytest

from annzarro.agent.bridge import connect, figures, local, mcp_stdio, transport
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import CODE, INSTANCE, StubAnnZarro, write_run

SHORT = INSTANCE[:8]
NO_ENV = {}


@pytest.fixture
def stub():
    s = StubAnnZarro()
    yield s
    s.stop()


@pytest.fixture
def state(tmp_path):
    d = tmp_path / "state"
    d.mkdir(mode=0o700)
    return d


# ------------------------------------------------------------------------------------------- 3c: the address as written

@pytest.mark.parametrize("url", ["http://203.0.113.9:{port}", "http://localhost:{port}", "http://lab.example.org:{port}",
                                 "https://203.0.113.9:{port}", "http://127.0.0.1:{port}/prefix", "ftp://127.0.0.1:{port}"])
def test_a_run_file_naming_an_address_the_bridge_does_not_trust_dials_nothing(stub, state, url):
    """p7_relay turned round: a squatter holds 127.0.0.1:P; the run file names the server's real (non-loopback) address."""
    write_run(state, stub, url=url.format(port=stub.port))
    with pytest.raises(local.LocalError, match="does not trust"):
        connect.unlock(str(state))
    with pytest.raises(local.LocalError, match="does not trust"):
        connect.connect_local(str(state), "Claude", home=str(state))
    assert stub.requests == []  # nothing, not one byte, went to the substituted 127.0.0.1


def test_the_refusal_names_the_address_and_says_nothing_was_sent(stub, state):
    write_run(state, stub, url="http://203.0.113.9:1234")
    with pytest.raises(local.LocalError) as e:
        connect.unlock(str(state))
    assert str(e.value) == "The run file names an address this command does not trust (`http://203.0.113.9:1234`). Nothing was sent."


def test_a_loopback_ip_literal_is_dialled_exactly_as_written(stub, state):
    write_run(state, stub, url=f"http://127.0.0.1:{stub.port}")
    assert local.read_run_file(str(state)).url == f"http://127.0.0.1:{stub.port}"
    assert local.trusted_address("http://[::1]:41523", None) and local.trusted_address("http://127.0.0.2:1", None)


def test_https_is_trusted_only_with_the_fingerprint_the_run_file_carries_and_is_never_dialled_as_http(stub, state):
    fp = "ab" * 32
    assert local.trusted_address("https://node.example:8443", fp)
    assert not local.trusted_address("https://node.example:8443", None)
    assert not local.trusted_address("https://node.example:8443", "nothex")
    path = write_run(state, stub, url="https://203.0.113.9:8443")
    data = json.loads(path.read_text())
    data["cert_sha256"] = fp
    path.write_text(json.dumps(data))
    run = local.read_run_file(str(state))
    assert run.url == "https://203.0.113.9:8443" and run.cert_sha256 == fp
    session = local.LocalSession(run)
    assert session.conn.target.scheme == "https" and session.conn.pin == fp  # the pin is what proves the listener
    session.close()


@pytest.mark.parametrize("spelling", ["HTTPS://203.0.113.9:8443", " https://203.0.113.9:8443", "Https://203.0.113.9:8443 "])
def test_an_https_address_in_another_spelling_is_dialled_with_its_pin_and_as_lower_case(stub, state, spelling):
    fp = "cd" * 32
    path = write_run(state, stub, url="https://203.0.113.9:8443")
    data = json.loads(path.read_text())
    data["cert_sha256"], data["url"] = fp, spelling
    path.write_text(json.dumps(data))
    run = local.read_run_file(str(state))
    session = local.LocalSession(run)
    assert run.cert_sha256 == fp and run.url == "https://203.0.113.9:8443"
    assert session.conn.pin == fp and session.conn.target.scheme == "https"
    session.close()


# ------------------------------------------------------------------------------------- 7: a 429 is waited out, up to 60 s

class Clock:
    def __init__(self):
        self.now, self.slept = 0.0, []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture(autouse=True)
def code_over_plain_loopback(monkeypatch):
    monkeypatch.setattr(mcp_stdio, "PROVE_ON_LOOPBACK", True)


def test_a_429_is_retried_and_the_code_that_was_never_looked_at_pairs(stub, tmp_path):
    stub.pair_429 = 3
    c = Clock()
    out = connect.connect_with_code(stub.url, SHORT, CODE, "Claude", home=str(tmp_path), env=NO_ENV, sleep=c.sleep, clock=c.clock)
    assert out["status"] == "pending" and c.slept == [2.0, 2.0, 2.0]
    assert [r["path"] for r in stub.requests].count("/api/v1/agent/pair") == 4


def test_a_flood_that_outlasts_a_minute_ends_with_a_sentence_and_no_token(stub, tmp_path):
    stub.pair_429 = 10_000
    stub.retry_after = "5"
    c = Clock()
    with pytest.raises(connect.ConnectError, match="limiting how often"):
        connect.connect_with_code(stub.url, SHORT, CODE, "Claude", home=str(tmp_path), env=NO_ENV, sleep=c.sleep, clock=c.clock)
    assert 55 <= sum(c.slept) <= 60
    assert not (tmp_path / "agents").exists()


@pytest.mark.parametrize("header,expect", [("0", 1.0), ("3", 3.0), ("9999", 10.0), ("soon", 1.0), ("nan", 1.0), ("inf", 10.0)])
def test_the_pause_follows_retry_after_within_bounds(stub, tmp_path, header, expect):
    stub.pair_429, stub.retry_after = 1, header
    c = Clock()
    connect.connect_with_code(stub.url, SHORT, CODE, "Claude", home=str(tmp_path), env=NO_ENV, sleep=c.sleep, clock=c.clock)
    assert c.slept == [expect]


# ----------------------------------------------------------------------------------------- 8: would_send, the one rule

@pytest.mark.parametrize("url,readable,proxy,expected", [
    ("https://lab.example.org", False, None, True),
    ("https://lab.example.org", True, None, True),
    ("http://127.0.0.1:8000", False, None, True),    # Q8 (a) below; see the Q8 (b) test
    ("http://127.0.0.1:8000", True, None, False),    # the run file is readable: --local, no code
    ("http://lab.example.org:8000", False, None, True),     # the server decides: check_reach asks its hello (item 13)
    ("http://lab.example.org:8000", False, "socks5h://127.0.0.1:1080", True),
    ("http://127.0.0.1:8000", False, "socks5h://127.0.0.1:1080", False),
])
def test_would_send_is_the_rule_connect_with_code_applies(url, readable, proxy, expected):
    assert connect.would_send(url, readable, proxy) is expected


def test_would_send_under_q8_b_refuses_a_code_on_plain_loopback(monkeypatch):
    monkeypatch.setattr(mcp_stdio, "PROVE_ON_LOOPBACK", False)
    assert connect.would_send("http://127.0.0.1:8000", False) is False
    assert connect.would_send("https://lab.example.org", False) is True
    assert connect.refusal("http://127.0.0.1:8000", False) == connect.CODE_NOT_SENT_ON_LOOPBACK


def test_connect_with_code_sends_nothing_where_would_send_is_false(stub, state, tmp_path):
    write_run(state, stub)
    assert connect.would_send(stub.url, True) is False
    with pytest.raises(connect.ConnectError):
        connect.connect_with_code(stub.url, SHORT, CODE, "Claude", home=str(tmp_path), env=NO_ENV, state_dir=str(state))
    assert stub.requests == []


# ------------------------------------------------------------------------------------------------ L7: a hostile body

def test_a_body_too_deep_to_parse_is_no_json_not_a_crash():
    assert transport.Answer(200, {}, b"[" * 100_000).json() is None


def test_the_stdio_loop_survives_a_deep_line_and_a_deep_answer(stub, state, tmp_path):
    write_run(state, stub)
    connect.connect_local(str(state), "Claude", home=str(tmp_path))
    from annzarro.agent.bridge import tokens
    record = tokens.load(INSTANCE, str(tmp_path))
    stub.mcp = lambda msg: {"result": {"ok": True}}
    rpc = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    out = io.StringIO()
    mcp_stdio.serve(record, io.StringIO("[" * 100_000 + "\n" + rpc + "\n"), out, env=NO_ENV, state_dir=str(state), home=str(tmp_path))
    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert lines[0]["error"]["code"] == -32700 and lines[1]["id"] == 2  # the next message is answered


# ------------------------------------------------------------------------------------------------------ 3e: the unlock text

def test_unlock_prints_the_port_the_key_belongs_to_and_the_tunnel_sentence(stub, state, capsys):
    write_run(state, stub)
    assert main(["agent", "unlock", "--state-dir", str(state)]) == 0
    out = capsys.readouterr().out
    assert f"This AnnZarro listens on port {stub.port} of {__import__('socket').gethostname()}." in out
    assert "Paste the key only into a page that reaches that port." in out
    assert f"Through an SSH tunnel: the tunnel must end at 127.0.0.1:{stub.port}; after a restart of AnnZarro, make the tunnel again first." in out
    assert "lock icon" not in out  # no lock icon exists beyond loopback (L23)


# --------------------------------------------------------------------------------------------------- L22: one limit

def test_a_figure_the_limit_allows_fits_in_one_response_body():
    assert figures.MAX_BYTES == transport.MAX_BODY * 3 // 4 - 64 * 1024
    base64_size = (figures.MAX_BYTES + 2) // 3 * 4
    assert base64_size + 64 * 1024 <= transport.MAX_BODY


def test_a_figure_of_the_largest_allowed_size_is_fetched(tmp_path):
    import base64
    blob = base64.b64encode(b"x" * figures.MAX_BYTES).decode()
    got = figures._fetch(lambda uri: {"result": {"contents": [{"blob": blob}]}}, "annzarro-render://0123456789abcdef/p.png")
    assert len(got) == figures.MAX_BYTES
