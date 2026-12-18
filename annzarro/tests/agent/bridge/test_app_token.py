"""``agent connect --app`` and ``mcp --connect`` against the desktop app's guarded server (Q73): the server refuses every request
without its per-run ``X-AnnZarro-Token``, so the app writes the token into its owner-only run file and the agent client sends it from
there. The token is never printed, logged or put in a sentence an agent reads."""
import json
import logging
import os
import stat

import pytest

from annzarro.agent.bridge import connect, local, tokens
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import INSTANCE, StubAnnZarro, write_run
from annzarro.tests.agent.bridge.test_app import _endpoint, home, state  # noqa: F401  (fixtures)

TOKEN = "RUN-TOKEN-" + "q" * 40
HEADER = "X-AnnZarro-Token"


@pytest.fixture
def stub():
    s = StubAnnZarro()
    s.require_token = TOKEN
    yield s
    s.stop()


def test_a_local_agent_connects_to_the_guarded_app_through_the_run_file(stub, state, home, capsys, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    write_run(state, stub, request_token=TOKEN)
    _endpoint(home, state)
    assert main(["agent", "connect", "--app", "--name", "Claude"]) == 0
    assert stub.paths() == ["/api/v1/agent/local/hello", "/api/v1/agent/local/connect"]
    assert {r["headers"].get(HEADER) for r in stub.requests} == {TOKEN}
    assert tokens.load(INSTANCE)["token"] == stub.token
    seen = capsys.readouterr()
    assert TOKEN not in seen.out + seen.err + caplog.text
    assert TOKEN not in (home / ".annzarro" / "agents" / f"{INSTANCE}.json").read_text(), "the saved connection must not carry the request token"


def test_without_the_token_in_the_run_file_the_guarded_app_still_refuses(stub, state):  # noqa: F811
    write_run(state, stub)                     # an older app's run file: no request_token
    with pytest.raises(local.LocalError) as refused:
        connect.unlock(str(state))
    assert TOKEN not in str(refused.value)
    assert all(r["headers"].get(HEADER) is None for r in stub.requests)
    assert stub.paths() == ["/api/v1/agent/local/hello"], "nothing past the refused hello is sent"


def test_a_wrong_token_in_the_run_file_is_refused_and_not_echoed(stub, state):  # noqa: F811
    write_run(state, stub, request_token="WRONG-" + "z" * 30)
    with pytest.raises(local.LocalError) as refused:
        connect.unlock(str(state))
    assert "WRONG-" not in str(refused.value) and TOKEN not in str(refused.value)
    assert stub.paths() == ["/api/v1/agent/local/hello"]


def test_a_server_without_the_guard_gets_no_header_when_the_run_file_has_no_token(state):  # noqa: F811
    plain = StubAnnZarro()
    try:
        write_run(state, plain)
        connect.unlock(str(state))
        assert all(HEADER not in r["headers"] for r in plain.requests)
    finally:
        plain.stop()


@pytest.mark.parametrize("bad", ["", "has space", "line\nbreak", "tab\tbed", "é" * 4, "x" * 513, 5, ["a"]])
def test_a_token_that_cannot_be_a_header_value_is_as_if_there_were_none(stub, state, bad):  # noqa: F811
    path = write_run(state, stub, request_token="placeholder")
    record = json.loads(path.read_text())
    record["request_token"] = bad
    path.write_text(json.dumps(record))
    assert local.read_run_file(str(state)).request_token is None


def test_the_run_file_object_never_shows_the_token(stub, state):  # noqa: F811
    write_run(state, stub, request_token=TOKEN)
    run = local.read_run_file(str(state))
    assert run.request_token == TOKEN
    assert TOKEN not in repr(run) and TOKEN not in str(run)


def test_the_token_rides_every_request_of_the_session_not_only_the_first(stub, state):  # noqa: F811
    write_run(state, stub, request_token=TOKEN)
    with local.LocalSession(local.read_run_file(str(state))) as session:
        session.verify_server()
        session.unlock_key()
        session.verify_server()
        assert len(stub.requests) == 3
    assert {r["headers"].get(HEADER) for r in stub.requests} == {TOKEN}
