"""``annzarro agent connect ADDRESS AZC1-...`` from run to run (contract 0.10.0, 6.3, 6.7 and T6): what the helper prints, keeps and never
changes. AnnZarro is real, at its door and at its page's port."""
import io
import json
import os
import stat
import sys
import threading

import pytest

from annzarro.agent import fingerprint, keys, messages
from annzarro.agent.bridge import app, door, key_connect, key_local, local, records, sentences, transport
from annzarro.cli import main
from annzarro.server.agent import collect, pages
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)
from annzarro.tests.agent.bridge.prompt_world import CODE, INITIALIZE, INITIALIZED, WHOAMI
from annzarro.tests.server.agent_keys import Tab
from annzarro.tests.server.test_agent_entrance import free_port


WAYS = pytest.mark.parametrize("port", [None, 0], ids=["door", "page"])


# ---- the first runs --------------------------------------------------------------------------------------------------------------------

@WAYS
def test_the_command_is_run_until_the_user_has_pasted_the_code(site, port):
    text = site.prompt(port=port)
    code = site.code(text)
    assert site.tab.poll()["grants"] == site.tab.poll()["requests"] == [], "nothing on the server changed"
    for _ in range(2):
        said, failed = site.connect(text)
        assert (said, failed) == (f"Next: The user has not allowed this request yet ({code}). Run this command again when they have.", False)
    site.paste(code)
    said, failed = site.connect(text)
    way = "Encrypted" if port is None else "Not encrypted (http)"
    assert not failed and said.startswith(f"Connected as 'Agent A' to instance {site.found().files.instance[:8]}. {way}. Protection version 1."), said
    assert site.found().waiting is None and site.whoami()["datasets"] == ["a.zarr"]


@WAYS
def test_more_runs_say_already_connected_and_change_no_file(site, port):
    text = site.connected(port=port)
    before = site.files()
    for _ in range(2):
        said, failed = site.connect(text)
        assert not failed and said.startswith("Already connected as 'Agent A' to instance") and "updated" not in said and "page" not in said.split("Next")[0]
    assert site.files() == before


def test_the_signed_way_says_that_it_can_be_read_and_the_door_does_not(site):
    words = "This connection is not encrypted: what you send and receive can be read on the way."
    assert words in site.connect(site.prompt(port=0), "Agent page")[0] and words not in site.connect(site.prompt(), "Agent door")[0]


def test_a_name_that_is_annzarros_sends_nothing(site, monkeypatch):
    text = site.prompt()
    monkeypatch.setattr(transport, "connect_socket", lambda *a, **k: pytest.fail("something was sent"))
    said, failed = site.connect(text, "Ann-Zarro")
    assert failed and "Nothing was sent." in said and "a name of your own" in said and not records.known(site.home)


@pytest.mark.parametrize("change", ["letter", "swap", "prefix", "code", "cut"])
def test_a_string_that_was_not_copied_right_sends_nothing(site, monkeypatch, change):
    text = site.prompt()
    if change == "letter":
        bad = text[:6] + ("A" if text[6] != "A" else "B") + text[7:]
    elif change == "swap":
        at = next(i for i in range(5, 60) if text[i] != text[i + 1] and "-" not in text[i:i + 2])
        bad = text[:at] + text[at + 1] + text[at] + text[at + 2:]
    else:
        bad = {"prefix": "AZS1" + text[4:], "code": fingerprint.of(b"x", "AZA1"), "cut": text[:-5]}[change]
    monkeypatch.setattr(transport, "connect_socket", lambda *a, **k: pytest.fail("something was sent"))
    said, failed = site.connect(bad)
    assert failed and ("copied wrongly" if change in ("letter", "swap") else "not the string of a prompt") in said and "Nothing was sent." in said
    assert bad not in said and not records.known(site.home)


@pytest.mark.parametrize("address", ["ftp://127.0.0.1", "127.0.0.1:8050", "http://user:secret@127.0.0.1"])
def test_an_address_that_is_none_sends_nothing(site, monkeypatch, address):
    monkeypatch.setattr(transport, "connect_socket", lambda *a, **k: pytest.fail("something was sent"))
    with pytest.raises(ValueError):
        key_connect.connect(address, site.prompt(), "Agent A", home=site.home)


# ---- times -----------------------------------------------------------------------------------------------------------------------------

def test_the_slow_user_gets_the_first_key(site):
    """Printed at 0:00, pasted at 0:09, run again at 0:11 (contract T6)."""
    text = site.prompt()
    code = site.code(text)
    site.later(9 * 60)
    site.paste(code)
    site.later(2 * 60)
    assert site.connect(text)[0].startswith("Connected as")


def test_a_paste_that_waited_too_long_is_asked_for_again_with_the_same_code(site):
    text = site.prompt()
    code = site.code(text)
    site.paste(code)
    site.later(11 * 60)
    said, failed = site.connect(text)
    assert not failed and said.startswith(f"The user's paste waited 10 minutes for you. Ask them to paste the code again: {code}"), said
    site.paste(code)
    assert site.connect(text)[0].startswith("Connected as")


def test_an_invitation_that_ended_before_the_paste(site):
    """The waiting key goes, and the next prompt gets a new one."""
    text = site.prompt()
    code = site.code(text)
    site.later(61 * 60)
    said, failed = site.connect(text)
    assert failed and said.startswith("The prompt you used is too old") and not records.known(site.home)
    assert site.code(site.prompt()) != code


def test_a_waiting_key_is_not_used_for_more_than_a_day(site, monkeypatch):
    text = site.prompt()
    code = site.code(text)
    monkeypatch.setattr(key_connect, "KEY_LIFE_S", -1)
    assert site.code(text) != code


# ---- what the user decided ---------------------------------------------------------------------------------------------------------------

def test_a_request_the_user_took_back(site):
    text = site.prompt()
    row = site.paste(site.code(text))
    assert site.tab.post(f"grants/{row['id']}/deny").status_code == 200
    said, failed = site.connect(text)
    assert failed and said.startswith("The user took this request back. To connect again, ask the user for a new prompt."), said


def test_the_mcp_server_waits_for_the_paste_and_says_how_a_request_ended(site):
    """It may be started before the user has pasted, and goes on by itself once they have."""
    text = site.prompt()
    code = site.code(text)
    fw = site.mcp()
    assert site.whoami(fw=fw) == f"The user has not allowed this request yet ({code}). Call the tool again when they have."
    row = site.paste(code)
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    row = site.paste(site.code(site.prompt(), "Agent B"))
    fw = site.mcp("Agent B")
    assert site.tab.post(f"grants/{row['id']}/deny").status_code == 200
    for _ in range(2):
        assert site.whoami(fw=fw) == "The user took this request back. To connect again, ask the user for a new prompt."


@WAYS
def test_an_agent_the_user_removed_is_told_why_and_asks_anew(site, port):
    site.connected(port=port)
    fw = site.mcp()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    assert site.tab.post(f"grants/{site.row()['id']}/revoke").status_code == 200
    assert site.whoami(fw=fw) == "The user removed this agent. To connect again, ask the user for a new prompt."
    said, failed = site.connect(site.prompt(port=port))
    assert not failed and CODE.search(said)
    assert said.startswith("The user removed this agent. This is a new request.\n") and "new prompt" not in said, "it has the new prompt already"


def test_a_paused_agent_is_told_so(site):
    site.connected()
    assert site.tab.post(f"grants/{site.row()['id']}/pause").status_code == 200
    assert site.whoami()["paused"] is True, "this tool answers all the same"
    told = site.mcp().forward({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "describe_dataset", "arguments": {"dataset": "a.zarr"}}})
    assert "paused" in json.dumps(told) and "n_obs" not in json.dumps(told), told


# ---- a connection and a new request ------------------------------------------------------------------------------------------------------

def test_a_connection_works_until_the_new_one_is_allowed(site):
    text = site.connected()
    before = site.row()["id"]
    code = site.code(text, again=True)
    assert site.whoami()["datasets"] == ["a.zarr"] and site.found().waiting and site.found().record["grant"] == before
    site.paste(code, replaces=before)
    assert site.row()["id"] == before, "it ends when the new one comes, and not before"
    assert site.connect(text)[0].startswith("Connected as")
    assert site.row()["id"] == site.found().record["grant"] != before and site.whoami()["datasets"] == ["a.zarr"]


@WAYS
def test_a_prompt_from_the_same_user_moves_nothing(site, port):
    """6.7: the page it was made in does not matter, and no code is needed."""
    site.connected(port=port)
    site.later(40 * 60)                         # the next prompt has a new invitation
    other = Tab(site.app, "b")
    other.poll(), site.tab.poll()
    said, failed = site.connect(site.prompt(other, port=port))
    assert not failed and said.startswith("Already connected as 'Agent A'") and "press Move here next to 'Agent A'" in said, said
    assert site.tab.row(site.found().record["grant"])["page"] == "here"


def test_an_agent_whose_page_was_closed_is_told_to_ask_for_use_here(site):
    text = site.connected()
    site.tab.bye()
    site.later(pages.GONE_S + 1)
    said, _ = site.connect(text)
    assert "Its page is closed: tell the user to press Use here next to 'Agent A' in Agents." in said, said


def test_the_moved_port_keeps_the_key_and_the_grant(site):
    site.connected()
    before = site.found().record
    key = site.found().files.connection()[1]
    site.stop()
    site.start(port=free_port())
    site.tab.poll()
    site.later(40 * 60)
    text = site.prompt()
    said, failed = site.connect(text)
    assert not failed and "Already connected" in said and "The address was updated." in said, said
    now = site.found()
    assert now.record["url"] == site.address != before["url"] and now.record["port"] == site.door.port != before["port"]
    assert now.record["grant"] == before["grant"] and keys.to_pem(now.files.connection()[1]) == keys.to_pem(key)
    assert site.whoami()["datasets"] == ["a.zarr"]


def test_the_invitation_of_another_user_is_a_new_request(make):
    site = make(auth=True)
    site.connected()
    assert "in the account of alice" in site.connect(site.prompt(), again=True)[0] or site.found().record["user"] == "alice"
    before = site.found().record
    bob = Tab(site.app, "b", "bob")
    text = site.prompt(bob)
    code = site.code(text, "Agent A")
    assert site.found().record == before
    site.paste(code, bob)
    assert "in the account of bob" in site.connect(text)[0] and site.found().record["user"] == "bob"


def test_a_lost_answer_is_got_again_two_hours_later(site, monkeypatch):
    text = site.prompt()
    site.paste(site.code(text))
    with monkeypatch.context() as lost:
        real = door.Door._ask

        def lose(self, method, path, *rest):
            got = real(self, method, path, *rest)
            if path.endswith("/collect"):
                raise transport.ConnectionClosed("broke")
            return got
        lost.setattr(door.Door, "_ask", lose)
        said, failed = site.connect(text)
        assert failed and said.startswith("No answer came that can be trusted. The call may have happened."), said
    assert site.found().waiting and site.found().record is None
    site.later(2 * 3600)
    assert site.connect(text)[0].startswith("Connected as") and site.whoami()["datasets"] == ["a.zarr"]


# ---- files -------------------------------------------------------------------------------------------------------------------------------

def test_two_runs_at_once_print_one_code(site):
    text, said = site.prompt(), []
    runs = [threading.Thread(target=lambda: said.append(site.connect(text)[0])) for _ in range(2)]
    for run in runs:
        run.start()
    for run in runs:
        run.join(60)
    assert len(said) == 2 and len({CODE.search(one).group() for one in said}) == 1, said


def test_an_agent_may_be_called_waiting(site):
    site.connected("Waiting")
    assert site.whoami("Waiting")["datasets"] == ["a.zarr"]


def test_two_names_are_two_agents_with_a_key_each(site):
    text = site.prompt()
    codes = [site.code(text, name) for name in ("Agent A", "Agent B")]
    for code in codes:
        site.paste(code)
    for name in ("Agent A", "Agent B"):
        assert site.connect(text, name)[0].startswith(f"Connected as '{name}'")
    a, b = site.found("Agent A"), site.found("Agent B")
    assert a.record["grant"] != b.record["grant"] and a.files.path("key").read_bytes() != b.files.path("key").read_bytes()
    with pytest.raises(sentences.CannotConnect, match="holds several agents for this AnnZarro: Agent A, Agent B. Say which with `--name`."):
        site.mcp(None)


@pytest.mark.parametrize("name,slug", [("Claude Code", "claude-code"), ("a  b--c", "a-b-c"), ("../../x", "-x"), ("", "-"), ("Ünï", "ünï"), (".waiting", "-waiting")])
def test_a_name_is_one_plain_part_of_a_file_name(name, slug):
    assert records.slug(name) == slug == records.slug(slug)


def test_long_names_stay_apart():
    one, two = records.slug("n" * 300 + "1"), records.slug("n" * 300 + "2")
    assert one != two and len(one) < 80 and records.slug(one) == one


def test_every_file_is_its_owners_alone_and_lies_outside_the_state_folder(site, monkeypatch):
    old = os.umask(0)
    try:
        site.connected()
    finally:
        os.umask(old)
    folder = records.agents_dir(site.home)
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert {p.name: oct(stat.S_IMODE(p.stat().st_mode)) for p in folder.iterdir() if stat.S_IMODE(p.stat().st_mode) != 0o600} == {}
    monkeypatch.delenv("ANNZARRO_AGENT_HOME", raising=False)
    monkeypatch.setenv("HOME", "/data/proj-x")
    assert str(records.agents_dir()) == "/data/proj-x/.annzarro-agent/agents"


@pytest.mark.parametrize("which", ["folder", "key"])
def test_a_key_that_others_can_read_is_not_used(site, which):
    text = site.connected()
    files = site.found().files
    (files.folder if which == "folder" else files.path("key")).chmod(0o755 if which == "folder" else 0o644)
    if which == "folder":                       # ``connect`` closes its own folder; reading alone changes nothing and refuses
        with pytest.raises(records.RecordError, match="not private to you"):
            files.connection()
    else:
        with pytest.raises(records.RecordError, match="not private to you"):
            site.connect(text)


def test_no_key_is_in_anything_that_is_printed_or_logged(site, caplog):
    caplog.set_level(0)
    said = []
    for port in (None, 0):
        name = f"Agent {port}"
        text = site.prompt(port=port)
        said.append(site.connect(text, name)[0])
        site.paste(CODE.search(said[-1]).group())
        said += [site.connect(text, name)[0], site.connect(text, name)[0], json.dumps(site.whoami(name))]
    everything = "\n".join([*said, caplog.text])
    for path in records.agents_dir(site.home).glob("*.key"):
        for line in path.read_text(encoding="utf-8").splitlines()[1:-1]:
            assert line not in everything


# ---- the key that answers ------------------------------------------------------------------------------------------------------------------

def test_another_annzarro_with_its_own_key_changes_no_record(make):
    """The prompt's string is of one AnnZarro, the address of another one."""
    site, other = make("a"), make("b")
    site.connected()
    before, theirs = site.files(), other.prompt(port=0)
    said, failed = site.connect(theirs)
    assert failed and "is not the AnnZarro of this prompt: its key is another one. Nothing was sent." in said, said
    assert site.files() == before


# ---- way A ---------------------------------------------------------------------------------------------------------------------------------

def _local(site, name="Agent A", **more):
    try:
        return "\n".join(key_local.connect(local.read_run_file(site.state_dir), name, home=site.home, **more).lines())
    except sentences.CannotConnect as error:
        return "\n".join(error.said.lines())


def _pending(site):
    return next((g for g in site.tab.poll()["grants"] if g["status"] == "pending"), None)


def test_on_annzarros_computer_the_user_only_presses_allow(site):
    said = _local(site)
    assert said.startswith("Next: The user has not allowed this request yet.") and not CODE.search(said)
    assert _local(site) == said and _pending(site)["name"] == "Agent A", "the second run asks for the same request"
    row = _pending(site)
    assert site.tab.post(f"grants/{row['id']}/allow", {"datasets": ["a.zarr"], "see_view": True, "page": site.tab.page}).status_code == 200
    assert _local(site).startswith("Connected as 'Agent A'")
    before = site.files()
    assert _local(site).startswith("Already connected as 'Agent A'") and site.files() == before
    assert site.whoami()["datasets"] == ["a.zarr"] and site.row()["way"] == "encrypted"


def test_on_annzarros_computer_a_request_the_user_denied(site):
    _local(site)
    assert site.tab.post(f"grants/{_pending(site)['id']}/deny").status_code == 200
    assert _local(site).startswith("The user did not allow this request. Nothing was connected.")
    assert _local(site).startswith("Next: The user has not allowed") and _pending(site), "the run after that asks anew"


def test_on_annzarros_computer_a_restart_on_another_port_changes_nothing(site):
    _local(site)
    assert site.tab.post(f"grants/{_pending(site)['id']}/allow", {"datasets": ["a.zarr"], "page": site.tab.page}).status_code == 200
    _local(site)
    fw = site.mcp()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    site.stop()
    site.start(port=free_port())
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"], "the run file says where it is now"


def test_an_agent_of_an_annzarro_that_was_stopped_is_told_to_have_it_started(site):
    _local(site)
    assert site.tab.post(f"grants/{_pending(site)['id']}/allow", {"datasets": ["a.zarr"], "page": site.tab.page}).status_code == 200
    _local(site)
    fw = site.mcp()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    site.stop()
    next((records.Path(site.state_dir) / "run").glob("agent-*.json")).unlink()
    assert site.whoami(fw=fw) == "AnnZarro is not running on this computer. Tell the user to start it, then try again. This connection stays."
    site.start()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"], "no new prompt was needed"


@pytest.mark.parametrize("where", ["app", "address"])
def test_a_client_is_answered_at_once_while_the_user_has_not_allowed_the_agent(site, monkeypatch, where):
    """An MCP client gives up on a server that says nothing, and AnnZarro holds a question that waits for the user."""
    monkeypatch.setenv("ANNZARRO_AGENT_HOME", site.home)
    monkeypatch.setattr(app, "read_endpoint", lambda instance: local.read_run_file(site.state_dir))
    code = None if where == "app" else site.code(site.prompt())
    asked, real = [], collect.answer
    monkeypatch.setattr(collect, "answer", lambda *a: asked.append(1) or real(*a))

    def run(*messages):
        out = io.StringIO()
        monkeypatch.setattr(sys, "stdin", io.StringIO("".join(json.dumps(m) + "\n" for m in messages)))
        monkeypatch.setattr(sys, "stdout", out)
        assert main(["mcp", "--connect", "--app"] if where == "app" else ["mcp", "--connect", site.address]) == 0
        return [json.loads(line) for line in out.getvalue().splitlines()]
    (first,) = run(INITIALIZE, INITIALIZED)
    said = first["result"]["instructions"]
    assert asked == [] and first["id"] == 1 and first["result"]["protocolVersion"] == "2025-06-18"
    assert (code or "press Allow next to 'Agent'") in said and "command" not in said, said
    (refused,) = run(WHOAMI)
    assert asked == [1] and "has not allowed this request yet" in refused["error"]["message"] and "command" not in refused["error"]["message"]


def test_a_run_file_from_another_computer_names_it(site):
    run = next((records.Path(site.state_dir) / "run").glob("agent-*.json"))
    run.write_text(json.dumps({**json.loads(run.read_text(encoding="utf-8")), "host": "node01"}), encoding="utf-8")
    site.shut_door()
    assert _local(site).startswith("This AnnZarro was started on node01. Run the agent there, or use the prompt from its Agents panel.")
