"""``annzarro mcp --connect URL``: the stdio server that forwards to ``/mcp`` with the saved token."""
import io
import json

import pytest

from annzarro.agent.bridge import connect, mcp_stdio, tokens
from annzarro.tests.agent.bridge.stub import CODE, INSTANCE, OTHER_INSTANCE, StubAnnZarro

NO_ENV = {}


def run_lines(record, lines, proxy=None):
    out = io.StringIO()
    mcp_stdio.serve(record, io.StringIO("\n".join(lines) + "\n"), out, proxy=proxy, env=NO_ENV)
    return [json.loads(l) for l in out.getvalue().splitlines()]


@pytest.fixture
def stub():
    s = StubAnnZarro()
    yield s
    s.stop()


@pytest.fixture
def record(stub, tmp_path):
    connect.connect_with_code(stub.url, INSTANCE[:8], CODE, "Claude", home=str(tmp_path), env=NO_ENV)
    stub.requests.clear()
    return tokens.load(INSTANCE, str(tmp_path))


def test_requests_are_forwarded_with_the_token_and_notifications_get_no_answer(stub, record):
    out = run_lines(record, [json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
                             json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                             json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call"})])
    assert out == [{"jsonrpc": "2.0", "id": 1, "result": {"echo": "tools/list"}},
                   {"jsonrpc": "2.0", "id": 2, "result": {"echo": "tools/call"}}]
    mcp = [r for r in stub.requests if r["path"] == "/mcp"]
    assert len(mcp) == 3 and all(r["headers"]["Authorization"] == f"Bearer {stub.token}" for r in mcp)
    assert stub.paths()[0] == "/api/v1/agent/hello"  # the instance was proved before the first token was sent


def test_the_token_is_not_sent_to_another_instance(stub, record):
    stub.instance = OTHER_INSTANCE
    out = run_lines(record, [json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})])
    assert "not the AnnZarro this token was made for" in out[0]["error"]["message"]
    assert "/mcp" not in stub.paths()
    assert all("Authorization" not in r["headers"] for r in stub.requests)


def test_a_redirect_is_never_followed_with_the_token(stub, record):
    other = StubAnnZarro()  # where a sign-in wall would send the token
    try:
        stub.mode = "wall"
        stub.wall_location = other.url + "/mcp"
        out = run_lines(record, [json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})])
        assert out[0]["error"]
        assert other.requests == []
        assert all("Authorization" not in r["headers"] for r in stub.requests)  # the hello check failed first
    finally:
        other.stop()


def test_a_redirect_on_mcp_itself_is_reported_not_followed(stub, record, monkeypatch):
    other = StubAnnZarro()
    try:
        from annzarro.tests.agent.bridge import stub as stubmod
        real = stubmod._Handler._handle

        def handle(self, method):
            if self.path == "/mcp":
                self._read()
                return self._send(307, headers={"Location": other.url + "/mcp"})
            return real(self, method)
        monkeypatch.setattr(stubmod._Handler, "_handle", handle)
        out = run_lines(record, [json.dumps({"jsonrpc": "2.0", "id": 1, "method": "x"})])
        assert "never follows a redirect" in out[0]["error"]["message"]
        assert other.requests == []
    finally:
        other.stop()


def test_a_revoked_token_is_an_error_that_says_so(stub, record):
    record = dict(record, token="azagt_" + "X" * 43)
    out = run_lines(record, [json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/list"})])
    assert out[0]["id"] == 7 and "refused the token (401" in out[0]["error"]["message"]


def test_unparsable_input_is_a_parse_error_and_the_loop_continues(stub, record):
    out = run_lines(record, ["{nope", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "m"})])
    assert out[0]["error"]["code"] == -32700 and out[1]["result"] == {"echo": "m"}
    assert "Authorization" not in json.dumps(out)


def test_the_token_never_reaches_stdout(stub, record):
    out = io.StringIO()
    mcp_stdio.serve(record, io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "m"}) + "\n"), out, env=NO_ENV)
    assert stub.token not in out.getvalue()


def test_run_looks_the_connection_up_by_url_and_refuses_a_mismatch(stub, record, tmp_path):
    rec = tokens.find_by_url(stub.url, str(tmp_path))
    assert rec["instance"] == INSTANCE
    with pytest.raises(tokens.TokenFileError, match="No saved connection"):
        tokens.find_by_url("http://localhost:1", str(tmp_path))
    with pytest.raises(tokens.TokenFileError, match="is for"):
        mcp_stdio.run("http://localhost:1", instance=INSTANCE, home=str(tmp_path))


def test_an_answer_stamped_with_another_instance_is_dropped(stub, record):
    stub.header_instance = OTHER_INSTANCE  # hello's body still names the right one
    out = run_lines(record, [json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})])
    assert "another AnnZarro instance" in out[0]["error"]["message"] and "result" not in out[0]
