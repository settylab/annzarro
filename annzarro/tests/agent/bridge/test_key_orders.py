"""Orders of runs, and a command that runs beside ``annzarro mcp`` (contract 0.10.0, 6.3 and 6.4): what worked goes on working, and no sentence
leads nowhere."""
import http.client
import os
import re

import pytest

from annzarro.agent import fingerprint, signed, wire
from annzarro.agent.bridge import door, key_connect, key_local, key_mcp, local, page_port, records, sentences, transport, ways
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)
from annzarro.tests.agent.bridge.prompt_world import CODE
from annzarro.tests.agent.bridge.test_key_ways import SHUT, blocked      # noqa: F401  (a fixture)
from annzarro.tests.server.test_agent_entrance import free_port


def _next_prompt(site, **more):      # noqa: F811
    """One with a new invitation."""
    site.later(40 * 60)
    site.tab.poll()
    return site.prompt(**more)


# ---- which prompt is a new one -------------------------------------------------------------------------------------------------------------

def test_a_prompt_from_before_the_last_connection_is_no_new_one(site, blocked):      # noqa: F811
    first = site.connected()
    second = _next_prompt(site)
    site.paste(site.code(second, again=True), replaces=site.row()["id"])
    assert site.connect(second)[0].startswith("Connected as")
    blocked.add(site.door.port)
    before = site.files()
    for text in (first, second):
        said, failed = site.connect(text)
        assert failed and SHUT in said, said
    assert site.files() == before


def test_a_prompt_whose_request_was_denied_is_no_new_one(site, blocked):      # noqa: F811
    text = site.prompt()
    row = site.paste(site.code(text))
    assert site.tab.post(f"grants/{row['id']}/deny").status_code == 200
    assert site.connect(text)[1] and not records.known(site.home)
    blocked.add(site.door.port)
    said, failed = site.connect(text)
    assert failed and SHUT in said, said


# ---- beside a running ``annzarro mcp`` -------------------------------------------------------------------------------------------------------

def test_it_goes_up_although_the_record_was_changed_meanwhile(site, blocked, monkeypatch):      # noqa: F811
    blocked.add(site.door.port)
    site.connected()
    fw = site.mcp()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    real = key_connect.collect

    def meanwhile(*args, **kwargs):
        told = real(*args, **kwargs)
        files = site.found().files
        files.save_record({**files.connection()[0], "invites": ["written by connect"]})
        return told
    blocked.clear()
    monkeypatch.setattr(ways, "TRY_AGAIN_S", -1)
    monkeypatch.setattr(key_connect, "collect", meanwhile)
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"] and site.row()["way"] == "encrypted"
    record = site.found().record
    assert (record["way"], record["invites"]) == ("entrance", ["written by connect"])


@pytest.mark.parametrize("why", ["ended", "gone"])
def test_a_request_that_waits_does_not_stand_before_a_connection(site, monkeypatch, why):      # noqa: F811
    site.connected()
    site.code(_next_prompt(site), again=True)
    if why == "ended":
        site.later(61 * 60)
    else:
        files = site.found().files
        files.save_waiting({**files.waiting()[0], "url": f"http://127.0.0.1:{free_port()}", "port": free_port()})
    assert site.whoami()["datasets"] == ["a.zarr"], "the first message"
    assert site.found().waiting, "it is for ``connect``"


@pytest.mark.parametrize("port", [None, 0], ids=["door", "page"])
def test_after_a_new_connection_the_same_process_works(site, port):      # noqa: F811
    site.connected(port=port)
    fw = site.mcp()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    assert site.tab.post(f"grants/{site.row()['id']}/revoke").status_code == 200
    assert site.whoami(fw=fw).startswith("The user removed this agent.")
    text = _next_prompt(site, port=port)
    site.paste(CODE.search(site.connect(text)[0]).group())
    assert site.connect(text)[0].startswith("Connected as")
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]


def test_after_the_address_was_updated_the_same_process_works(site):      # noqa: F811
    site.connected(port=0)
    fw = site.mcp()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    site.stop()
    site.start()
    assert "Nothing answers" in site.whoami(fw=fw)
    site.tab.poll()
    assert "The address was updated." in site.connect(_next_prompt(site, port=0))[0]
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]


def test_a_waiting_key_that_is_too_old_is_a_sentence(site, monkeypatch):      # noqa: F811
    site.code(site.prompt())
    fw = site.mcp()
    monkeypatch.setattr(key_connect, "KEY_LIFE_S", -1)
    for _ in range(2):
        assert site.whoami(fw=fw) == "This agent's permission has ended. To connect again, ask the user for a new prompt."


def test_of_two_annzarros_at_one_address_the_last_connected_is_taken(site):      # noqa: F811
    site.connected()
    mine = site.found().files
    record, key = mine.connection()
    other = records.Files("5" * 32, "Agent A", site.home)
    other.allowed({**record, "instance": "5" * 32}, key, None)
    for newest, oldest in ((mine, other), (other, mine)):
        os.utime(oldest.path("json"), (1, 1))
        os.utime(newest.path("json"), (2, 2))
        assert key_mcp.find(site.address, "Agent A", home=site.home).files.instance == newest.instance


# ---- AnnZarro's own computer -------------------------------------------------------------------------------------------------------------------

def test_the_run_file_wins_for_an_agent_that_connected_by_a_prompt(site):      # noqa: F811
    site.connected()
    files = site.found().files
    site.stop()
    site.start(port=free_port())
    assert site.whoami(fw=key_mcp.Forwarder(files, home=site.home)).startswith("This agent uses AnnZarro's encrypted door"), "the control"
    assert site.whoami(fw=key_mcp.Forwarder(files, home=site.home, state_dir=site.state_dir))["datasets"] == ["a.zarr"]


def test_a_request_that_was_refused_is_asked_again(site, monkeypatch):      # noqa: F811
    def run():
        return "\n".join(key_local.connect(local.read_run_file(site.state_dir), "Agent A", home=site.home).lines())

    def refuse(*args):
        raise local.LocalError("The server refused the request (403: too_many_agents).")
    with monkeypatch.context() as full:
        full.setattr(local.LocalSession, "connect_key", refuse)
        with pytest.raises(sentences.CannotConnect, match="too_many_agents"):
            run()
    assert run().startswith("Next: The user has not allowed this request yet. Tell them to press Allow")


# ---- sentences -----------------------------------------------------------------------------------------------------------------------------------

def test_a_nonce_that_waited_for_the_lock_is_not_used(site):      # noqa: F811
    from annzarro.agent import keys
    prompt = fingerprint.read_connect_string(site.prompt())
    reached = ways.try_door(ways.Place(site.address, prompt.port, prompt.fingerprint))
    reached.side._until = 0
    site.later(61)
    assert key_connect.collect(reached, keys.new_key(), "Agent A", prompt.invitation)["status"] == "waiting"


def test_a_door_that_says_nothing_had_no_call(site, monkeypatch):      # noqa: F811
    def silent(*args):
        raise signed.NoAnswer()
    monkeypatch.setattr(door.Door, "hello", silent)
    said, failed = site.connect(site.prompt())
    assert failed and said.startswith(f"Nothing answers at `{site.address}`.") and "may have happened" not in said


def test_a_site_whose_certificate_is_not_trusted_gets_no_offer_of_a_pin(site, monkeypatch):      # noqa: F811
    def send(*args):
        raise signed.NotSent() from transport.TlsFailed("The certificate is not trusted here. Ask the user for `--ca FILE`.")
    monkeypatch.setattr(page_port, "sender", lambda *a, **k: send)
    said, failed = site.connect(site.prompt(port=0))
    assert failed and said.startswith("The certificate is not trusted here. Ask the user for `--ca FILE`.\n") and "cert-sha256" not in said


def test_a_line_that_is_no_http_is_not_logged(caplog):
    caplog.set_level(0)
    transport._reason(http.client.BadStatusLine("MARKER"))
    assert "BadStatusLine" in caplog.text and "MARKER" not in caplog.text


def test_an_agent_without_annzarro_on_its_path_can_go_on_from_every_sentence(site):      # noqa: F811
    """It was started as ``uvx "annzarro>=..."`` or by its path, which the program cannot know surely: the one sentence with a whole command says
    both, and the others name none."""
    (place,), _ = key_connect.read_prompt("http://127.0.0.1:8000", site.prompt())
    said = key_connect.use_tools(place, "A")
    assert re.findall(r"`([^`]+)`", said) == ["annzarro mcp --connect http://127.0.0.1:8000 --name A", "annzarro", wire.PROGRAM_BY_UVX]
    texts = [part for one in vars(sentences).values() for part in (one if isinstance(one, sentences.Said) else (one,)) if isinstance(part, str)]
    texts += [*sentences.offers_less(2, 1), *sentences.several(["A", "B"]), *sentences.nowhere(["http://127.0.0.1:8000"], 8001), *sentences.nowhere(["http://a:1"], None)]
    assert len(texts) > 40 and not [text for text in texts if "`annzarro" in text and text != sentences.__doc__]


def test_the_authority_file_is_kept_whole_and_the_proxy_is_in_the_command(site, tmp_path, monkeypatch):      # noqa: F811
    monkeypatch.chdir(tmp_path)
    (place,), _ = key_connect.read_prompt("https://example.org", site.prompt(), "socks5h://127.0.0.1:1080", "ca.pem")
    assert place.ca == str(tmp_path / "ca.pem")
    assert "--proxy socks5h://127.0.0.1:1080`" in key_connect.use_tools(place, "A")
    assert "secret" not in key_connect.use_tools(place._replace(proxy="http://me:secret@127.0.0.1:1"), "A")
