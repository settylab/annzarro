"""The docs on connecting an agent with a prompt say what the helper says, word for word, and name the settings and limits the code has."""
import json
import re
import shlex
from pathlib import Path
from types import SimpleNamespace

from annzarro.agent import wire
from annzarro.agent.bridge import key_connect, sentences
from annzarro.server.agent import grants, identity, key_grants

DOCS = Path(__file__).resolve().parents[3] / "docs"

SAID = key_connect.use_tools(SimpleNamespace(url="http://127.0.0.1:8000", proxy=None), "Claude")


def page(name):
    return (DOCS / name).read_text(encoding="utf-8")


def flat(text):
    return re.sub(r"\s+", " ", text)


AGENTS, CHECKLIST = flat(page("agents.md")), flat(page("deployment/hosting-checklist.md"))


def test_the_steps_show_the_lines_the_command_prints():
    assert f"Next: {sentences.PASTE}" in AGENTS
    assert "Request code: AZA1-..." in AGENTS
    assert f"Next: {SAID}" in AGENTS
    assert f'"{sentences.LOST.text}"' in AGENTS
    shown = re.search(r"Connected as 'Claude' to instance \w{8}\. (\w+)\. (Protection version 1\. Key exchange: \w+ \(expected\)\.)", AGENTS)
    from annzarro.agent import version1
    assert shown.group(1) == sentences.way_words(wire.WAY_ENTRANCE, "http")
    assert shown.group(2) == f"Protection version 1. Key exchange: {version1.HYBRID} (expected)."


def test_the_docs_ask_for_the_version_the_prompt_asks_for():
    """One place has it, ``wire.PROGRAM_FROM``: every other mention is held to it here."""
    assert wire.PROGRAM_BY_UVX == f'uvx --no-build "annzarro>={wire.PROGRAM_FROM}"'
    bounds = [(path.name, found) for path in sorted(DOCS.rglob("*.md")) for found in re.findall(r"annzarro(?:\[\w+\])?>=([\d.]*\d)", path.read_text(encoding="utf-8"))]
    assert ("agents.md", wire.PROGRAM_FROM) in bounds and {found for name, found in bounds if name == "agents.md"} == {wire.PROGRAM_FROM}
    for text in (AGENTS, flat(page("user-guide/agents.md"))):
        assert re.findall(r"the `annzarro` program, version ([\d.]*\d) or later", text) == [wire.PROGRAM_FROM]


def test_the_configuration_in_the_docs_is_the_command_without_the_quotes_of_the_shell():
    shown = json.loads(re.search(r"```json\n(\{\"command\": \"uvx\".*)\n```", page("agents.md")).group(1))
    said = re.search(r"`annzarro (mcp [^`]+)`", SAID).group(1)
    assert [shown["command"], *shown["args"]] == shlex.split(f"{wire.PROGRAM_BY_UVX} {said}")


def test_the_table_of_ways_has_the_words_of_the_command():
    rows = re.findall(r"^\| ([^|]+) \| [^|]+ \| [^|]+ \|$", page("agents.md").split("(agents-ways)=")[1].split("(agents-own-computer)=")[0], re.M)
    assert rows[1:] == [sentences.way_words(*way) for way in ((wire.WAY_ENTRANCE, "http"), (wire.WAY_PAGE, "http"), (wire.WAY_PAGE, "https"))]


def test_the_three_texts_are_named_by_the_prefixes_they_have():
    for prefix in (wire.CONNECT_PREFIX, wire.AGENT_KEY_PREFIX, wire.SERVER_KEY_PREFIX):
        assert f"| `{prefix}-` |" in AGENTS, prefix


def _said():
    """Every sentence the helper can print where a connection fails, with ``…`` for what differs."""
    gap = "\u2026"
    fixed = [said.text for said in vars(sentences).values() if isinstance(said, sentences.Said)]
    made = [sentences.another_key(gap), sentences.unknown_host(gap), sentences.nothing_answers(gap), sentences.door_gone(gap), sentences.way_off(gap)]
    return [text.replace("`", "") for text in (*fixed, *(said.text for said in made), sentences.another_program(gap, gap))]


def test_each_sentence_in_the_troubleshooting_table_is_one_the_helper_prints():
    table = page("reference/troubleshooting.md").split("### My agent cannot connect")[1].split("\n## ")[0]
    quoted = re.findall(r'^\| "([^"]+)" \|', table, re.M)
    assert len(quoted) == 8
    for text in quoted:
        assert any(said.startswith(text.rstrip("\u2026 ")) for said in _said()), text


def test_the_checklist_names_the_days_an_agent_lasts_and_what_is_readable():
    assert CHECKLIST.count(f"{grants.TOKEN_DAYS} days") >= 2
    for text in ("Signing does not hide anything.", "everybody who can read the network traffic reads the whole conversation", "**A copied state folder.**",
                 "The operating system does not separate a user from their programs.", "**The first prompt is a command the agent runs.**", "**A copied agent folder**"):
        assert text in CHECKLIST, text


def test_the_days_of_an_announced_key_are_whole_and_the_invitation_is_an_hour():
    assert identity.ANNOUNCED_S % 86400 == 0
    assert key_grants.INVITATION_S == 3600 and "A prompt works for an hour at most" in page("reference/troubleshooting.md")


def test_a_container_publishes_the_port_the_server_is_told():
    text = page("deployment/containers.md")
    ports = re.findall(r"ANNZARRO_AGENT_PORT[=:] ?\"?(\d+)", text)
    assert len(ports) == 2
    for port in ports:
        assert f"{port}:{port}" in text
