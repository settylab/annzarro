"""M2-CONTRACT 3h item 8 (M14), prompt and bridge tested against each other: every command the Connect text prints, for every case of the
table, is one the bridge would carry out (the red-team's p07 turned round). Node writes the commands; this reads them."""
import argparse
import json
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from annzarro.agent.bridge import command, connect

EMIT = Path(__file__).resolve().parents[2] / "js" / "emit-prompt-commands.mjs"


def _cases():
    node = shutil.which("node")
    assert node, "node is needed for the prompt-and-bridge test"
    done = subprocess.run([node, str(EMIT)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-500:]
    return json.loads(done.stdout)


CASES = _cases()


def _url(command):
    match = re.match(r"annzarro agent connect (\S+)", command)
    return match.group(1) if match and not match.group(1).startswith("-") else None


def _proxy(command):
    match = re.search(r"--proxy (\S+)", command)
    return match.group(1) if match else None


@pytest.mark.parametrize("case", CASES, ids=[c["case"] for c in CASES])
def test_every_command_the_text_prints_is_one_the_bridge_sends(case):
    for command in case["commands"]:
        if "--code" not in command:
            continue
        url = _url(command)
        assert url, command
        # the agent may be another account, or have no run file: the least it can have
        assert connect.would_send(url, False, _proxy(command)), f"{case['case']}: the bridge would refuse `{command}`"


def test_the_plain_loopback_cases_print_no_code_command_at_all():
    for case in CASES:
        if case["case"] in ("loopback_here", "loopback_server_other_user", "loopback_elsewhere", "loopback_here_tunnel", "loopback_server_https"):
            assert not case["needsCode"] and not any("--code" in c for c in case["commands"]), case["case"]
            assert "/mcp" not in case["text"] and "K7QF" not in case["text"]


def test_the_bridge_refuses_the_address_the_text_must_not_print():
    assert not connect.would_send("http://localhost:8765", False)


def _parser():
    parser = argparse.ArgumentParser(prog="annzarro", exit_on_error=False)
    command.add_parsers(parser.add_subparsers(dest="command", required=True))
    return parser


def test_every_command_the_text_prints_parses_with_the_bridges_own_arguments():
    """T3 (review of 3h-page): `--local --instance … --name …` and every other printed `annzarro agent …` line is accepted by the real parser,
    so a flag the text prints and the bridge renamed or dropped fails here."""
    parsed = 0
    for case in CASES:
        for line in case["commands"]:
            words = shlex.split(line.replace("<you>", "me"))
            if words[:2] != ["annzarro", "agent"]:
                continue
            try:
                args = _parser().parse_args(words[1:])
            except (argparse.ArgumentError, SystemExit) as error:
                pytest.fail(f"{case['case']}: the bridge does not accept `{line}` ({error})")
            assert args.agent_command in ("connect", "check", "unlock", "mcp")
            parsed += 1
    assert parsed >= 5, "the cases print their commands"
    assert any("--local" in c for case in CASES for c in case["commands"]), "a --local command is among them"


def test_the_apps_command_is_app_with_the_instance_and_needs_no_code():
    """M3-CONTRACT 10.4: no address and no code, so there is nothing `would_send` could refuse; the parser takes it as `--app`."""
    case = next(c for c in CASES if c["case"] == "desktop")
    (command,) = case["commands"]
    args = _parser().parse_args(shlex.split(command.replace("<you>", "me"))[1:])
    assert (args.app, args.url, args.code, case["needsCode"]) == (True, None, None, False), command
    assert re.search(r"--instance [0-9a-f]{32} ", command), command
