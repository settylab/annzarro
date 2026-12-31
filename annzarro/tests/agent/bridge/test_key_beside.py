"""A saved connection belongs to the instance id, the agent's name and AnnZarro's key (contract 0.10.0, 6.3 step 2 and T2): another key with the
same instance id lies beside it, and takes its place only at the same address, once the user allowed it."""
import types
from pathlib import Path

import pytest

from annzarro.agent import fingerprint
from annzarro.agent.bridge import key_mcp, records
from annzarro.server.agent import instance, key_change
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)
from annzarro.tests.agent.bridge.test_key_connect import _local
from annzarro.tests.agent.bridge.test_key_next import DAY, _announce, _keys, _later
from annzarro.tests.server.agent_helpers import state_dir_of
from annzarro.tests.server.agent_keys import Tab

both_ways = pytest.mark.parametrize("port", [None, 0], ids=["door", "page"])
REPLACES = "This replaces the connection saved for `{}`: AnnZarro there has a new key."


@pytest.fixture
def twins(make, tmp_path):      # noqa: F811
    """AnnZarro and a site with a key of its own that claims the same instance id; one helper for both."""
    here = make("a")
    claimed = state_dir_of(tmp_path / "b") / instance.FILE_NAME
    claimed.write_bytes((Path(here.state_dir) / instance.FILE_NAME).read_bytes())
    claimed.chmod(0o600)
    there = make("b")
    there.home = here.home
    return here, there


def _records(site):      # noqa: F811
    return {f.record["url"]: f.record for f in records.known(site.home) if f.record}


def _new_key(site):      # noqa: F811
    key_change.now(site.app.config, instance.instance_id(site.app.config))
    site.tab = Tab(site.app, "a")               # every page is locked then


@both_ways
def test_another_key_at_another_address_lies_beside_the_first(twins, port):
    here, there = twins
    here.connected(port=port)
    before = here.files()
    text = there.connected(port=port)
    now = here.files()
    assert {name: now[name] for name in before} == before, "byte for byte, also after the paste and the collect"
    key = _records(here)[there.address]["server_key"]
    added = sorted(set(now) - set(before))
    assert added and all(f".agent-a.{key[5:9]}{key[10:14]}." in name for name in added), added
    assert here.whoami()["datasets"] == there.whoami()["datasets"] == ["a.zarr"]
    assert _records(here)[here.address]["grant"] == here.row()["id"] and _records(here)[there.address]["grant"] == there.row()["id"]
    for one, said in ((there, there.connect(text)), (here, here.connect(here.prompt(port=port)))):
        assert said[0].startswith("Already connected as 'Agent A'") and not said[1], said
        assert one.whoami()["datasets"] == ["a.zarr"]


@both_ways
def test_after_a_new_key_at_once_the_running_agent_hears_of_another_key(site, port):      # noqa: F811
    """AnnZarro answers, with its new key: not "does not answer there now" (lane Docs, finding 2), but what ``check`` says."""
    site.connected(port=port)
    fw = site.mcp()
    assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    _new_key(site)
    told = f"The program at `{site.address}` is not the AnnZarro of this prompt: its key is another one. Nothing was sent."
    for one in (fw, site.mcp()):
        said = site.whoami(fw=one)
        assert isinstance(said, str) and said.startswith(told), said


@both_ways
def test_a_new_key_at_the_same_address_replaces_the_record_once_it_is_allowed(site, port):      # noqa: F811
    site.connected(port=port)
    before, old = site.files(), _keys(site)[0]
    _new_key(site)
    text = site.prompt(port=port)
    site.paste(site.code(text))
    now = site.files()
    assert {name: now[name] for name in before} == before, "not before it collects"
    said, failed = site.connect(text)
    assert not failed and REPLACES.format(site.address) in said.splitlines(), said
    assert len(records.known(site.home)) == 1 and _keys(site)[0] != old and site.whoami()["datasets"] == ["a.zarr"]
    assert "This replaces" not in site.connect(text)[0]


def test_the_same_key_again_and_an_announced_one_replace_nothing(site):      # noqa: F811
    text = site.connected()
    site.paste(site.code(text, again=True))
    assert "This replaces" not in site.connect(text)[0]
    new, fw = _announce(site)[1], site.mcp()
    for days in (0, 4, 4.1):                    # an agent nobody uses for 7 days ends
        _later(site, days * DAY, fw)
        assert site.whoami(fw=fw)["datasets"] == ["a.zarr"]
    said, failed = site.connect(site.prompt())
    assert not failed and said.startswith("Already connected") and "This replaces" not in said, said
    assert len(records.known(site.home)) == 1 and _keys(site)[0] == new


def test_a_known_site_that_comes_to_the_address_of_another_one_needs_a_paste(twins):
    """The other site is connected too, and now a prompt names it at this AnnZarro's address."""
    here, there = twins
    here.connected()
    there.connected()
    files, theirs = (next(f.files for f in records.known(here.home) if f.record["url"] == one.address) for one in twins)
    for moved, url in ((theirs, "http://127.0.0.1:1"), (files, there.address)):         # as if it had come to where ours was
        with moved.hold():
            moved.save_record({**moved.connection()[0], "url": url})
    text = there.prompt()
    code = there.code(text)
    assert there.mcp().files.path("json") == files.path("json"), "until then the first one is asked"
    there.paste(code)
    said, failed = there.connect(text)
    assert not failed and REPLACES.format(there.address) in said.splitlines(), said
    assert len(records.known(here.home)) == 1 and there.whoami()["datasets"] == ["a.zarr"] and not files.path("key").exists()


def test_a_site_that_announces_our_key_as_its_next_one_is_not_taken_for_ours(twins):
    here, there = twins
    there.connected()
    here.connected()
    ours = _records(here)[here.address]["server_key"]
    files = next(f.files for f in records.known(here.home) if f.record["url"] == there.address)
    with files.hold():
        files.save_record({**files.connection()[0], "next_server_key": ours})
    before = here.files()
    said, failed = here.connect(here.prompt())
    assert not failed and said.startswith("Already connected"), said
    assert here.files() == before
    run = types.SimpleNamespace(server_key=ours, url="http://127.0.0.1:1")
    assert key_mcp.find(None, "Agent A", here.found().files.instance, home=here.home, run=run).record["url"] == here.address


def test_on_annzarros_computer_its_own_agent_is_taken(twins):
    """``annzarro mcp --app`` looks by the instance, and the site that claims it was connected last."""
    here, there = twins
    there.connected()
    key = _records(here)[there.address]["server_key"]
    run = types.SimpleNamespace(server_key=here.door.fingerprint, url=here.address)
    assert key_mcp.find(None, "Agent A", there.found().files.instance, home=here.home, run=run) is None
    assert _local(here).startswith("Next: The user has not allowed this request yet")
    found = key_mcp.find(None, "Agent A", there.found().files.instance, home=here.home, run=run)
    assert found.waiting["server_key"] == here.door.fingerprint != key and found.record is None


def test_a_name_that_is_taken_by_another_key_is_made_longer(tmp_path):
    """The part of the key in a file's name decides nothing: whole keys are compared."""
    home, url = str(tmp_path / "home"), "http://127.0.0.1:{}"
    letters = ["ABCD" * n + "EFGH" * (10 - n) for n in (0, 2, 4, 5)]
    keys = [fingerprint.read("AZS1" + text + fingerprint.check_characters(text)) for text in letters]
    made = []
    with records.Files("5" * 32, "Agent A", home).hold() as files:
        for n, key in enumerate(keys):
            one = files.of(key, url.format(n))
            assert not one.path("json").exists()
            one.save_waiting({"url": url.format(n), "instance": "5" * 32, "server_key": key, "way": "page"})
            made.append(one.tag)
            assert one.path("lock") == files.path("lock")
        assert made == [None, letters[1][:8], letters[2][:16], letters[3]]
        assert [files.of(key, "http://127.0.0.1:9").tag for key in keys] == made
