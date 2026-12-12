"""M2-CONTRACT 3h item 8 (M14), prompt and bridge tested against each other: every command the Connect text prints, for every case of the
table, is one the bridge would carry out (the red-team's p07 turned round). Node writes the commands; this reads them."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from annzarro.agent.bridge import connect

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
