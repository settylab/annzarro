"""Protection versions on the agent's side (annzarro/agent/bridge/agreement.py; contract 0.10.0, 8.2 to 8.4, T10 and T11), at the encrypted door
and on the page's port. AnnZarro is real. **Version 9 stands in** for a later one, as in the server's tests: version 1 under another number.

The two sides are in one process here, so AnnZarro's list is put into its own module, and the version a connection is of is what the agent's
record names: with a real second version the key would say it."""
import http.client
import itertools
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from annzarro import __version__
from annzarro.agent import version1, versions
from annzarro.agent.bridge import agreement, records, sentences, transport, ways
from annzarro.server.agent import tools
from annzarro.server.agent import versions as check
from annzarro.server.policy import REGISTRY
from annzarro.tests.agent.bridge import prompt_world
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)
from annzarro.tests.agent.bridge.prompt_world import CODE
from annzarro.tests.agent.bridge.test_key_connect import _local, _pending
from annzarro.tests.agent.bridge.test_key_next import _announce, _keys
from annzarro.tests.agent.bridge.test_key_ways import _wire
from annzarro.tests.server.test_agent_versions import older_python      # noqa: F401  (a fixture)

both_ways = pytest.mark.parametrize("port", [None, 0], ids=["door", "page"])
LESS = ("This AnnZarro used protection version 9 before and offers only 1 now. That should not happen. Tell the user; connect again only if they "
        "confirm AnnZarro was changed on purpose.")
TOO_OLD = f"This AnnZarro no longer accepts protection version 1, the newest this annzarro ({__version__}) knows. Update annzarro on the agent's computer."


@pytest.fixture
def has(site, monkeypatch):      # noqa: F811
    """``has(agent=..., annzarro=..., least=..., retired=...)``: the versions of the two sides from now on."""
    class Connection:
        @property
        def NUMBER(self):
            found = [f.record for f in records.known(site.home) if f.record]
            return found[0]["version"] if found else 1

    def put(agent=(1,), annzarro=(1,), least=1, retired=()):
        monkeypatch.setattr(versions, "KNOWN", agent)
        monkeypatch.setattr(versions, "RETIRED", retired)
        monkeypatch.setattr(check, "versions", SimpleNamespace(KNOWN=annzarro, read=versions.read, better=versions.better))
        monkeypatch.setattr(check, "version1", Connection())
        monkeypatch.setattr(REGISTRY.get("agent.min_version").type, "max", 9)
        site.app.config["agent"] = {**site.app.config["agent"], "min_version": least}
    return put


@pytest.fixture
def asked(monkeypatch):
    """The last words of the paths the agent asks for, at the door and at the page's port, as they leave its computer."""
    seen, real = [], http.client.HTTPConnection.putrequest

    def note(path):
        seen.append(path.partition("?")[0].rsplit("/", 1)[-1])
    monkeypatch.setattr(http.client.HTTPConnection, "putrequest", lambda self, method, path, *a, **k: note(path) or real(self, method, path, *a, **k))
    return seen


def _versions(site):      # noqa: F811
    record = site.found().record
    return record["version"], record["best_version"]


def _works(said):
    return isinstance(said, dict) and said["datasets"] == ["a.zarr"]


def _nothing_may_be_sent(monkeypatch):
    monkeypatch.setattr(transport, "connect_socket", lambda *a, **k: pytest.fail("something was sent"))


# ---- the rule ---------------------------------------------------------------------------------------------------------------------------

def test_the_rule_for_every_meeting(monkeypatch):
    """The best version of both, never below the one in use, and never at an AnnZarro that offers less than it once did."""
    lists, seen = [c for n in range(1, 4) for c in itertools.combinations((1, 2, 9), n)], set()
    for mine, offered, used, best, again in itertools.product(lists, lists, (1, 2, 9), (0, 1, 2, 9), (False, True)):
        monkeypatch.setattr(versions, "KNOWN", mine)
        common = [v for v in mine if v in offered and v >= used]
        case = (mine, offered, used, best, again)
        try:
            found = agreement.agree(list(offered), used, best, again)
        except sentences.CannotConnect as error:
            if max(offered) < best and not again:
                assert error.said == sentences.offers_less(best, max(offered)), case
                seen.add("less")
            else:
                assert not common and error.said == sentences.no_longer_accepted(max(mine)), case
                seen.add("none")
        else:
            assert common and (again or max(offered) >= best), case
            assert found == (max(common), max(offered)), case
            seen.add("up" if found.version > used else "same")
    assert seen == {"less", "none", "up", "same"}


@pytest.mark.parametrize("offered", [None, [], "1", [9, 1], [1, 1], [True], [1.0], [0], [-1], ["x"], {"1": 2}, 1, [[1]], [10 ** 9]], ids=str)
def test_what_is_no_list_of_versions_is_not_gone_on_with(offered):
    with pytest.raises(sentences.CannotConnect):
        agreement.agree(offered, 1)


def test_this_release_has_version_1_and_has_retired_none():
    assert (versions.KNOWN, versions.RETIRED, agreement.PROMPT) == ((version1.NUMBER,), (), 1)


# ---- one side only, both ----------------------------------------------------------------------------------------------------------------

@both_ways
def test_a_version_only_one_side_has_changes_nothing_but_is_remembered(site, has, port):      # noqa: F811
    has(agent=(1, 9))
    site.connected(port=port)
    assert _works(site.whoami()) and _versions(site) == (1, 1), "only the agent has it"
    has(annzarro=(1, 9))
    assert _works(site.whoami()) and _versions(site) == (1, 9), "only AnnZarro has it"


@both_ways
def test_a_new_agent_has_the_best_version_of_both(site, has, port):      # noqa: F811
    has((1, 9), (1, 9))
    text = site.prompt(port=port)
    site.paste(site.code(text))
    assert "Protection version 9." in site.connect(text)[0] and _versions(site) == (9, 9) and _works(site.whoami())


@both_ways
@pytest.mark.parametrize("runs", [True, False], ids=["running", "started-anew"])
def test_a_connected_agent_goes_up_without_a_new_prompt(site, has, asked, monkeypatch, port, runs):      # noqa: F811
    site.connected(port=port)
    fw, ran, call = site.mcp(), [], tools.call
    assert _works(site.whoami(fw=fw))
    monkeypatch.setattr(tools, "call", lambda *a, **k: ran.append(1) or call(*a, **k))
    has((1, 9), (1, 9))
    if port == 0:
        fw.side.versions = "1,9"                # a release has the same list all its life; here it changed under a running agent
    asked.clear()
    assert _works(site.whoami(fw=fw if runs else None)) and _versions(site) == (9, 9)
    assert len(ran) == 1 and asked.count("mcp") == (2 if runs else 1), "what was refused for its version ran nothing"
    assert _works(site.whoami(fw=fw)) and site.row()["id"] == site.found().record["grant"]


@both_ways
def test_connect_again_takes_a_connection_up(site, has, port):      # noqa: F811
    text = site.connected(port=port)
    has((1, 9), (1, 9))
    said, failed = site.connect(text)
    assert not failed and "Already connected" in said and _versions(site) == (9, 9)


# ---- retired ----------------------------------------------------------------------------------------------------------------------------

@both_ways
@pytest.mark.parametrize("runs", [True, False], ids=["running", "started-anew"])
def test_a_version_retired_at_annzarro(site, has, asked, port, runs):      # noqa: F811
    text = site.connected(port=port)
    fw = site.mcp()
    assert _works(site.whoami(fw=fw))
    has(annzarro=(1, 9), least=9)
    asked.clear()
    assert site.whoami(fw=fw if runs else None) == TOO_OLD and asked.count("mcp") == runs
    for prompt in (text, site.prompt(port=port)):
        said, failed = site.connect(prompt)
        assert failed and said.startswith(TOO_OLD) and not CODE.search(said)


@both_ways
def test_a_version_retired_here_is_not_even_dialled(site, has, monkeypatch, port):      # noqa: F811
    text, fw = site.connected(port=port), site.mcp()
    before = site.files()
    has(agent=(9,), annzarro=(1, 9), retired=(1,))
    _nothing_may_be_sent(monkeypatch)
    said, failed = site.connect(text)
    assert failed and said.startswith("This prompt offers only protection version 1, which this annzarro no longer uses because it is no longer safe. "
                                      "Update AnnZarro where it runs. Nothing was sent.")
    told = site.whoami(fw=fw)
    assert told.startswith("This connection uses protection version 1, which this annzarro no longer uses") and told.endswith("Nothing was sent.")
    assert site.files() == before


def test_a_version_retired_here_is_not_dialled_by_the_daily_look_for_the_door(site, has, monkeypatch):      # noqa: F811
    site.connected(port=0)
    found = site.found()
    found.files.save_record({**found.record, "port": site.door.port, "tried_entrance": 0})
    has(agent=(9,), annzarro=(1, 9), retired=(1,))
    _nothing_may_be_sent(monkeypatch)
    assert site.whoami() == sentences.retired_connection(1).text


@both_ways
def test_a_request_that_waits_with_a_version_retired_here_is_not_dialled(site, has, monkeypatch, port):      # noqa: F811
    site.code(site.prompt(port=port))
    assert site.found().waiting["version"] == agreement.PROMPT, "it says which version it was made with"
    before = site.files()
    has(agent=(9,), annzarro=(1, 9), retired=(1,))
    _nothing_may_be_sent(monkeypatch)
    assert site.whoami() == sentences.retired_connection(1).text and site.files() == before


def test_a_connection_of_a_later_annzarro_is_not_taken_down(site, has, monkeypatch):      # noqa: F811
    has((1, 9), (1, 9))
    text = site.prompt()
    site.paste(site.code(text))
    site.connect(text)
    has((1,), (1, 9))
    _nothing_may_be_sent(monkeypatch)
    assert site.whoami() == sentences.unknown_version(9).text and _versions(site) == (9, 9)


# ---- less than before -------------------------------------------------------------------------------------------------------------------

@both_ways
def test_an_annzarro_that_offers_less_than_before_is_asked_nothing(site, has, asked, port):      # noqa: F811
    text = site.connected(port=port)
    has(annzarro=(1, 9))
    assert _works(site.whoami()) and _versions(site) == (1, 9)
    has()
    asked.clear()
    before = site.files()
    for _ in range(2):
        assert site.whoami() == f"{LESS} Nothing was sent."
        for prompt in (text, site.prompt(port=port)):
            said, failed = site.connect(prompt)
            assert failed and said.startswith(f"{LESS} Nothing was sent.\n") and not CODE.search(said)
    assert set(asked) == {"hello"} and site.files() == before, "and the record is not lowered"
    has(annzarro=(1, 9))
    assert _works(site.whoami()), "it goes on once AnnZarro offers it again"


def _while_the_record_is_in_use(site, fw, during=lambda: None):      # noqa: F811
    """One call of ``fw`` while another process holds the files, which then does ``during``."""
    fw._use(fw.files.connection())                  # what the first message does, under the lock itself
    with site.found().files.hold():
        assert _works(site.whoami(fw=fw)) and _versions(site) == (1, 1), "the call is not held up, and nothing could be saved"
        during()


@both_ways
def test_a_best_version_that_could_not_be_saved_is_saved_at_the_next_call(site, has, port):      # noqa: F811
    site.connected(port=port)
    has(annzarro=(1, 9))
    fw = site.mcp()
    _while_the_record_is_in_use(site, fw)
    assert _works(site.whoami(fw=fw)) and _versions(site) == (1, 9)
    has()
    assert site.whoami() == f"{LESS} Nothing was sent.", "also for an agent that starts later"


@both_ways
def test_a_best_version_that_was_not_saved_outlives_what_another_process_writes(site, has, port):      # noqa: F811
    site.connected(port=port)
    has(annzarro=(1, 9))
    fw, found = site.mcp(), site.found()
    _while_the_record_is_in_use(site, fw, lambda: found.files.save_record({**found.record, "user": "another"}))
    has()
    assert site.whoami(fw=fw) == f"{LESS} Nothing was sent." and fw.record["user"] == "another"


@both_ways
def test_an_agent_that_stopped_still_learns_the_next_key(site, has, port):      # noqa: F811
    """It asks only ``hello`` then. Without the key it would be cut off when AnnZarro offers the version again."""
    site.connected(port=port)
    has(annzarro=(1, 9))
    assert _works(site.whoami())
    has()
    old, new = _announce(site)
    assert site.whoami() == f"{LESS} Nothing was sent." and _keys(site) == (old, new) and _versions(site) == (1, 9)


def test_a_running_agent_on_the_pages_port_notices_it_at_the_next_answer(site, has, asked):      # noqa: F811
    site.connected(port=0)
    has(annzarro=(1, 9))
    fw = site.mcp()
    assert _works(site.whoami(fw=fw))
    has()
    assert _works(site.whoami(fw=fw)), "this answer is AnnZarro's, and the call did happen"
    asked.clear()
    assert site.whoami(fw=fw) == site.whoami(fw=fw) == f"{LESS} Nothing was sent." and set(asked) == {"hello"}
    has(annzarro=(1, 9))
    assert _works(site.whoami(fw=fw))


@both_ways
def test_a_running_agent_of_the_version_that_is_gone(site, has, port):      # noqa: F811
    """The request had left, so the sentence does not say that nothing did."""
    has((1, 9), (1, 9))
    text = site.prompt(port=port)
    site.paste(site.code(text))
    site.connect(text)
    fw = site.mcp()
    assert _works(site.whoami(fw=fw))
    has((1, 9), (1,))
    assert site.whoami(fw=fw) == LESS and _versions(site) == (9, 9)


@both_ways
def test_only_the_users_word_takes_an_agent_down(site, has, port):      # noqa: F811
    """``--again`` once, for the request; the runs after it need no more."""
    site.connected(port=port)
    has(annzarro=(1, 9))
    assert _works(site.whoami())
    has()
    text = site.prompt(port=port)
    assert site.connect(text)[1]
    code = site.code(text, again=True)
    assert _versions(site) == (1, 9), "until the user allowed it, the connection keeps what it knows"
    assert code in site.connect(text)[0]
    site.paste(code)
    assert "Connected as" in site.connect(text)[0] and _versions(site) == (1, 1) and _works(site.whoami())


def test_on_annzarros_computer_the_same_rule_holds(site, has):      # noqa: F811
    has(annzarro=(1, 9))
    _local(site)
    site.tab.post(f"grants/{_pending(site)['id']}/allow", {"datasets": ["a.zarr"], "see_view": True, "page": site.tab.page})
    assert _local(site).startswith("Connected as") and _versions(site) == (1, 9)
    has()
    assert _local(site).startswith(f"{LESS} Nothing was sent.") and _versions(site) == (1, 9)
    assert "has not allowed this request yet" in _local(site, again=True)


def test_a_request_that_ended_keeps_what_was_offered(site, has):      # noqa: F811
    has(annzarro=(1, 9))
    text = site.prompt()
    site.code(text)
    site.later(61 * 60)
    assert site.connect(text)[1] and not records.known(site.home)
    has()
    said, failed = site.connect(site.prompt())
    assert failed and said.startswith(LESS)


def test_a_door_that_offers_less_is_not_moved_up_to(site, has, monkeypatch):      # noqa: F811
    site.connected(port=0)
    has(annzarro=(1, 9))
    fw = site.mcp()
    assert _works(site.whoami(fw=fw))
    has()
    monkeypatch.setattr(ways, "TRY_AGAIN_S", -1)
    with fw.files.hold():
        fw.files.save_record({**site.found().record, "port": site.door.port})
    site.whoami(fw=fw)
    assert site.found().record["way"] == "page" and site.found().files.certificate is None


def test_a_lowered_hello_on_the_way_is_not_annzarros(site, has, monkeypatch):      # noqa: F811
    site.connected(port=0)
    has(annzarro=(1, 9))
    assert _works(site.whoami())

    def lower(method, path, send):
        raw = send()
        if not path.startswith("/api/v1/agent/hello"):
            return raw
        body = raw.body.replace(b'"versions": [1, 9]', b'"versions": [1]').replace(b'"versions":[1,9]', b'"versions":[1]')
        assert body != raw.body
        return raw._replace(body=body)
    _wire(monkeypatch, lower)
    said = site.whoami()
    assert "its key is another one" in said and "protection version" not in said and _versions(site) == (1, 9)


# ---- T11: a Python with an older OpenSSL, as a whole program --------------------------------------------------------------------------------

NOT_HYBRID = "Key exchange: P-384, not post-quantum, because the Python on {} has an OpenSSL older than 3.5"


@pytest.fixture
def older(older_python, monkeypatch):      # noqa: F811
    """That Python with the packages of this one: the same minor version is needed for them."""
    packages = os.pathsep.join([prompt_world.REPO, *(p for p in sys.path if p.endswith("site-packages"))])
    look = f"import sys; assert sys.version_info[:2] == {sys.version_info[:2]}; import annzarro.agent.keys, annzarro.cli"
    tried = subprocess.run([older_python, "-c", look], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONPATH": packages}, timeout=100)
    if tried.returncode:
        pytest.skip(f"the Python with the older OpenSSL cannot run annzarro: {tried.stderr.strip().splitlines()[-1]}")
    monkeypatch.setattr(prompt_world, "REPO", packages)
    return older_python


@pytest.fixture
def told_older(tmp_path):
    """A PYTHONPATH for a program of this Python that takes its OpenSSL for an older one, and so offers P-384 alone."""
    folder = tmp_path / "older"
    folder.mkdir()
    (folder / "sitecustomize.py").write_text("import ssl\nssl.OPENSSL_VERSION_INFO = (3, 4, 0, 0, 0)\n", encoding="utf-8")
    return os.pathsep.join([str(folder), prompt_world.REPO])


def _connects_by_p_384(running, side, **env):
    text = running.prompt()
    running.paste(CODE.search(running.helper("agent", "connect", running.address, text, "--name", "Agent A", **env).stdout).group())
    said = running.helper("agent", "connect", running.address, text, "--name", "Agent A", **env)
    assert "Encrypted. Protection version 1. " + NOT_HYBRID.format(side) in said.stdout, said.stdout + said.stderr
    assert running.mcp(prompt_world.INITIALIZE, prompt_world.WHOAMI)[-1]["result"]["structuredContent"]["datasets"] == ["a.zarr"]


only_newer = pytest.mark.skipif(not version1.has_hybrid(), reason="this side's OpenSSL is the older one")
SIDES = pytest.mark.parametrize("side", ["this computer", "AnnZarro's computer"])


@only_newer
@SIDES
def test_a_side_that_offers_p_384_alone_is_named(tmp_path, told_older, side):
    here = side == "this computer"
    running = prompt_world.Started(tmp_path, **({} if here else {"PYTHONPATH": told_older}))
    try:
        _connects_by_p_384(running, side, **({"PYTHONPATH": told_older} if here else {}))
    finally:
        running.stop()


@only_newer
@SIDES
def test_a_side_with_an_older_openssl_is_named(tmp_path, older, side):
    here = side == "this computer"
    running = prompt_world.Started(tmp_path, python=sys.executable if here else older)
    running.python = older if here else sys.executable
    try:
        _connects_by_p_384(running, side)
    finally:
        running.stop()
