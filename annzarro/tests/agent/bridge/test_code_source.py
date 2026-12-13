"""Where ``agent connect`` takes the pairing code from: never the command line in anything AnnZarro tells an agent to run.

A command line is readable by every user of the machine (``ps``). ``--code`` still works and says so.
"""
import io
import json
import logging

import pytest

from annzarro.agent.bridge import command, mcp_stdio
from annzarro.cli import main
from annzarro.tests.agent.bridge.stub import CODE, INSTANCE, StubAnnZarro

SHORT = INSTANCE[:8]


@pytest.fixture(autouse=True)
def a_code_may_be_spent_on_the_stub(monkeypatch, tmp_path):
    monkeypatch.setattr(mcp_stdio, "PROVE_ON_LOOPBACK", True)      # the stub is plain loopback (test_connect.py)
    monkeypatch.setenv("ANNZARRO_AGENT_HOME", str(tmp_path))
    monkeypatch.delenv("ANNZARRO_PAIRING_CODE", raising=False)


@pytest.fixture
def stub():
    s = StubAnnZarro()
    yield s
    s.stop()


class _Stdin(io.StringIO):
    def __init__(self, text="", tty=False):
        super().__init__(text)
        self.tty = tty

    def isatty(self):
        return self.tty


def _connect(stub, *extra):
    return main(["agent", "connect", stub.url, "--instance", SHORT, *extra])


def _sent_codes(stub):
    return [json.loads(r["body"])["code"] for r in stub.requests if r["path"].endswith("/pair")]


def test_code_stdin_reads_one_line(stub, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", _Stdin(CODE + "\n"))
    assert _connect(stub, "--code-stdin") == 0
    assert _sent_codes(stub) == [CODE]
    assert "--code " not in capsys.readouterr().err


def test_the_environment_variable_gives_the_code(stub, monkeypatch):
    monkeypatch.setenv("ANNZARRO_PAIRING_CODE", CODE)
    monkeypatch.setattr("sys.stdin", _Stdin("not-the-code\n"))
    assert _connect(stub) == 0
    assert _sent_codes(stub) == [CODE]


def test_at_a_terminal_the_code_is_asked_for_without_echo(stub, monkeypatch):
    asked = []
    monkeypatch.setattr("sys.stdin", _Stdin(tty=True))
    monkeypatch.setattr("getpass.getpass", lambda prompt="", **_: asked.append(prompt) or CODE)
    assert _connect(stub) == 0
    assert _sent_codes(stub) == [CODE] and len(asked) == 1 and "pairing code" in asked[0].lower()


def test_with_no_code_and_no_terminal_nothing_is_sent_and_the_ways_are_named(stub, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", _Stdin(CODE + "\n"))      # a pipe without --code-stdin is not read
    assert _connect(stub) == 2
    err = capsys.readouterr().err
    assert "--code-stdin" in err and "ANNZARRO_PAIRING_CODE" in err
    assert stub.requests == []


@pytest.mark.parametrize("line", ["", "\n", "nonsense-nonsense\n"])
def test_an_empty_or_malformed_line_is_refused_without_echoing_it(stub, monkeypatch, capsys, line):
    monkeypatch.setattr("sys.stdin", _Stdin(line))
    assert _connect(stub, "--code-stdin") != 0
    err = capsys.readouterr().err
    assert "8 characters" in err and "nonsense" not in err
    assert stub.requests == []


def test_code_on_the_command_line_still_works_and_warns_without_repeating_it(stub, capsys):
    assert _connect(stub, "--code", CODE) == 0
    out = capsys.readouterr()
    assert "--code-stdin" in out.err and "command line" in out.err
    assert CODE not in out.out + out.err
    assert _sent_codes(stub) == [CODE]


def test_code_and_code_stdin_are_one_or_the_other(stub):
    with pytest.raises(SystemExit):
        _connect(stub, "--code", CODE, "--code-stdin")
    assert stub.requests == []


@pytest.mark.parametrize("extra", [["--local"], ["--app"]])
def test_local_and_app_take_no_code_from_stdin(extra, capsys):
    assert main(["agent", "connect", *extra, "--code-stdin"]) == 2
    assert "no code" in capsys.readouterr().err


def test_the_variable_is_not_read_as_a_configuration_key(monkeypatch, caplog, tmp_path):
    from annzarro.utils.config_manager import ConfigManager
    monkeypatch.setenv("ANNZARRO_PAIRING_CODE", CODE)
    caplog.set_level(logging.DEBUG)
    ConfigManager().load_config(env="production")
    assert "ANNZARRO_PAIRING_CODE" not in caplog.text and CODE not in caplog.text


def test_help_names_the_ways_and_the_module_doc_prints_none_with_the_code_in_argv():
    assert "--code-stdin" in command.__doc__ and "--code CODE" not in command.__doc__
