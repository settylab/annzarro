"""M2-CONTRACT 3h item 8 (M14), prompt and bridge tested against each other: every command the Connect text prints, for every case of the
table, is one the bridge would carry out (the red-team's p07 turned round). Node writes the commands; this reads them."""
import argparse
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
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
        if case["case"] in ("loopback_here", "loopback_server_other_user", "loopback_elsewhere", "loopback_here_tunnel"):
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


def _command_lines(case):
    """Every shell command line the text prints that runs ``annzarro``: a whole line after its label, or a backticked span."""
    out = []
    for line in case["lines"]:
        out += [span for span in re.findall(r"`([^`]*annzarro [^`]*)`", line)]
        label = re.match(r"(?:To connect|Then connect|Check first(?:, if in doubt)?):\s+(.*)$", line)
        if label:
            out.append(label.group(1))
    return out


def _segments(line):
    lexer = shlex.shlex(line.replace("<you>", "me"), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    segments = [[]]
    for word in lexer:
        segments.append([]) if word == "|" else segments[-1].append(word)
    return segments


@pytest.mark.parametrize("case", CASES, ids=[c["case"] for c in CASES])
def test_no_command_the_text_prints_carries_the_code_in_a_programs_arguments(case):
    for line in _command_lines(case):
        for words in _segments(line):
            assert words, line
            if words[0] == "printf":        # a builtin of the shell: it starts no process
                continue
            assert case["code"] not in " ".join(words), f"{case['case']}: the code is an argument of `{words[0]}`: {line}"
            assert not any(w == "--code" or w.startswith("--code=") for w in words), line


def test_the_printed_connect_line_gives_the_program_the_code_on_stdin_only(tmp_path):
    """The line as a shell runs it, with a stand-in ``annzarro`` that records what it was given."""
    seen = tmp_path / "seen.json"
    fake = tmp_path / "bin" / "annzarro"
    fake.parent.mkdir()
    fake.write_text(f"#!{sys.executable}\nimport json, sys\n"
                    f"json.dump({{'argv': sys.argv[1:], 'stdin': sys.stdin.read()}}, open({str(seen)!r}, 'w'))\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    ran = 0
    for case in CASES:
        if not case["needsCode"]:
            continue
        (line,) = [l for l in _command_lines(case) if l.startswith("printf ")]        # the marked fallback
        done = subprocess.run(["sh", "-c", line], env={**os.environ, "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}"},
                              capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr[-500:]
        got = json.loads(seen.read_text())
        assert got["stdin"] == case["code"] + "\n", case["case"]
        assert case["code"] not in " ".join(got["argv"]), case["case"]
        args = _parser().parse_args(got["argv"])
        assert args.code_stdin and not args.code_file and args.code is None
        ran += 1
    assert ran >= 4, "the network cases make a code"


def test_the_native_mcp_line_is_printed_only_where_the_bridge_would_send_a_code_unpinned():
    """A native MCP client proves the server by the certificate alone: no plain HTTP, and no pinned certificate it cannot check."""
    printed = 0
    for case in CASES:
        urls = re.findall(r"add (\S+)/mcp as an MCP server", case["text"] or "")
        for url in urls:
            assert url.startswith("https://") and connect.would_send(url, False), case["case"]
            assert "--cert-sha256" not in case["text"], case["case"]
            printed += 1
        assert "/api/v1/agent/hello" not in (case["text"] or ""), "the public instance id is no proof of the server"
    assert printed >= 3


def test_no_text_names_local_where_there_is_no_run_file():
    for case in CASES:
        if not case["localConnect"]:
            assert "--local" not in (case["text"] or ""), case["case"]


@pytest.mark.parametrize("case", [c for c in CASES if c["case"] != "desktop"], ids=[c["case"] for c in CASES if c["case"] != "desktop"])
def test_wherever_the_bridge_would_send_a_code_the_text_is_a_code_case(case):
    """The converse of the first test (3k item 2): a working way is not withheld. ``--local`` needs no code and is exempt."""
    if any("--local" in c for c in case["commands"]) and case["kind"] == "prompt":
        return
    assert case["needsCode"] == connect.would_send(case["address"], False), f"{case['case']}: {case['address']}"


def test_the_code_stands_in_its_own_line_and_the_marked_fallback_only():
    ran = 0
    for case in CASES:
        if not case["needsCode"]:
            continue
        holding = [line for line in case["lines"] if case["code"] in line]
        assert len(holding) == 2 and holding[0].startswith("One-time pairing code: "), (case["case"], holding)
        assert holding[1].startswith("If you have no file-writing tool: ") and "can then read the code" in holding[1], holding[1]
        (first,) = [l for l in _command_lines(case) if "--code-file" in l]
        assert _parser().parse_args(shlex.split(first)[1:]).code_file
        ran += 1
    assert ran >= 6
