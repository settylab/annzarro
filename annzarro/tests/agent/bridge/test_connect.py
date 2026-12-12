"""``agent connect`` (with a code), the token file, and the commands' exit codes."""
import json
import os
import stat

import pytest

from annzarro.agent.bridge import connect, tokens
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import CODE, INSTANCE, OTHER_INSTANCE, StubAnnZarro, make_ca

SHORT = INSTANCE[:8]
NO_ENV = {}


@pytest.fixture
def stub():
    s = StubAnnZarro()
    yield s
    s.stop()


def test_connect_saves_the_token_file_private(stub, tmp_path):
    out = connect.connect_with_code(stub.url, SHORT, CODE, "Claude", home=str(tmp_path), env=NO_ENV)
    path = tmp_path / "agents" / f"{INSTANCE}.json"
    assert out["path"] == str(path) and out["status"] == "pending"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    rec = json.loads(path.read_text())
    assert rec["url"] == stub.url and rec["instance"] == INSTANCE and rec["token"] == stub.token
    assert rec["pin"] is None and rec["name"] == "Claude"
    pair = [r for r in stub.requests if r["path"].endswith("/pair")]
    assert len(pair) == 1 and json.loads(pair[0]["body"]) == {"code": CODE, "name": "Claude"}
    # the check came first: hello was asked before the code was sent
    assert stub.paths() == ["/api/v1/agent/hello", "/api/v1/agent/pair"]


def test_the_code_is_not_sent_to_another_instance(tmp_path):
    other = StubAnnZarro(instance=OTHER_INSTANCE)
    try:
        with pytest.raises(connect.ConnectError, match="The code was not sent"):
            connect.connect_with_code(other.url, SHORT, CODE, "Claude", home=str(tmp_path), env=NO_ENV)
        assert other.paths() == ["/api/v1/agent/hello"]
        assert not (tmp_path / "agents").exists()
    finally:
        other.stop()


def test_the_code_is_not_sent_behind_a_sign_in_wall(tmp_path):
    wall = StubAnnZarro(mode="wall")
    try:
        with pytest.raises(connect.ConnectError, match="sign-in page"):
            connect.connect_with_code(wall.url, SHORT, CODE, "Claude", home=str(tmp_path), env=NO_ENV)
        assert wall.paths() == ["/api/v1/agent/hello"]
    finally:
        wall.stop()


def test_a_pairing_answer_from_another_instance_saves_nothing(stub, tmp_path):
    stub.pair_instance = OTHER_INSTANCE
    with pytest.raises(connect.ConnectError, match="did not match the instance"):
        connect.connect_with_code(stub.url, SHORT, CODE, "Claude", home=str(tmp_path), env=NO_ENV)
    assert not (tmp_path / "agents").exists()


def test_a_wrong_code_saves_nothing(stub, tmp_path):
    with pytest.raises(connect.ConnectError, match="did not accept the code"):
        connect.connect_with_code(stub.url, SHORT, "AAAA-BBBB", "Claude", home=str(tmp_path), env=NO_ENV)
    assert not (tmp_path / "agents").exists()


@pytest.mark.parametrize("bad", ["", "ABC", "K7QF-2MX", "K7QF-2MXD9", "K7Q!-2MXD"])
def test_a_malformed_code_is_refused_before_anything_is_sent(stub, tmp_path, bad):
    with pytest.raises(ValueError):
        connect.connect_with_code(stub.url, SHORT, bad, "Claude", home=str(tmp_path), env=NO_ENV)
    assert stub.requests == []


def test_the_code_may_be_typed_without_the_dash_or_in_lower_case(stub, tmp_path):
    connect.connect_with_code(stub.url, SHORT, CODE.replace("-", "").lower(), "Claude", home=str(tmp_path), env=NO_ENV)


def test_the_pin_and_the_authority_file_are_recorded_with_the_token(tmp_path):
    ca, cert, key, leaf = make_ca(tmp_path)
    s = StubAnnZarro(tls=(cert, key))
    try:
        connect.connect_with_code(s.url, SHORT, CODE, "Claude", ca_file=ca, pin=leaf, home=str(tmp_path), env=NO_ENV)
        rec = tokens.load(INSTANCE, str(tmp_path))
        assert rec["pin"] == leaf and rec["ca"] == ca
    finally:
        s.stop()


def test_a_token_file_that_is_not_private_is_not_used(stub, tmp_path):
    connect.connect_with_code(stub.url, SHORT, CODE, "Claude", home=str(tmp_path), env=NO_ENV)
    path = tmp_path / "agents" / f"{INSTANCE}.json"
    os.chmod(path, 0o640)
    with pytest.raises(tokens.TokenFileError, match="not private to you"):
        tokens.load(INSTANCE, str(tmp_path))
    with pytest.raises(tokens.TokenFileError):
        tokens.find_by_url(stub.url, str(tmp_path))


def test_the_file_is_never_wider_than_0600_while_it_is_written(stub, tmp_path, monkeypatch):
    seen = []
    real = os.replace

    def spy(src, dst):
        seen.append(stat.S_IMODE(os.stat(src).st_mode))
        return real(src, dst)
    monkeypatch.setattr(os, "replace", spy)
    connect.connect_with_code(stub.url, SHORT, CODE, "Claude", home=str(tmp_path), env=NO_ENV)
    assert seen == [0o600]


# ------------------------------------------------------------------------------------------------ the commands

def test_cli_check_exit_codes_and_streams(stub, capsys):
    assert main(["agent", "check", stub.url, "--instance", SHORT]) == 0
    assert capsys.readouterr().out.startswith(f"Reached AnnZarro `{SHORT}`")
    assert main(["agent", "check", stub.url, "--instance", OTHER_INSTANCE[:8]]) == 1
    err = capsys.readouterr().err
    assert err.startswith("[instance] This is AnnZarro, but another one")


def test_cli_connect_prints_no_token(stub, tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("ANNZARRO_AGENT_HOME", str(tmp_path))
    assert main(["agent", "connect", stub.url, "--instance", SHORT, "--code", CODE, "--name", "Claude"]) == 0
    out = capsys.readouterr()
    assert stub.token not in out.out + out.err and "press Allow" in out.out
    assert (tmp_path / "agents" / f"{INSTANCE}.json").exists()


def test_cli_connect_needs_its_arguments(capsys):
    assert main(["agent", "connect", "http://x", "--instance", SHORT]) == 2
    assert main(["agent", "connect", "--local", "http://x"]) == 2


def test_there_is_no_way_to_turn_verification_off():
    import annzarro.agent.bridge.command as command
    import annzarro.agent.bridge.transport as transport
    import inspect
    import argparse
    parser = argparse.ArgumentParser()
    command.add_parsers(parser.add_subparsers())
    text = inspect.getsource(command) + inspect.getsource(transport)
    for word in ("insecure", "CERT_NONE", "check_hostname = False", "_create_unverified_context", "verify=False"):
        assert word not in text.replace("There is no option that turns certificate checking off", "")
    for argv in (["agent", "check", "https://x", "--instance", "abcdef01", "--insecure"],
                 ["agent", "check", "https://x", "--instance", "abcdef01", "--no-verify"]):
        with pytest.raises(SystemExit):
            parser.parse_args(argv)


@pytest.mark.parametrize("argv", [["agent"], ["agent", "check"], ["agent", "connect"], ["agent", "unlock"], ["mcp"]],
                         ids=" ".join)
def test_help_ends_with_the_agents_page(argv, capsys):
    from annzarro.cli import AGENTS_PAGE
    with pytest.raises(SystemExit) as stop:
        main([*argv, "--help"])
    assert stop.value.code == 0
    assert [l for l in capsys.readouterr().out.splitlines() if l.strip()][-1] == f"For AI agents: {AGENTS_PAGE}"
