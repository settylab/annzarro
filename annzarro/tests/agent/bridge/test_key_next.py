"""AnnZarro announces its next key, and the helper goes over to it on both ways (contract 0.10.0: 5.4, T8, T16's named case): what it learns is in
the record, so a helper that starts later goes on too, and from the first answer of the next key the old one is not taken again."""
import errno
import logging
import time
from types import SimpleNamespace

import pytest

from annzarro.agent import fingerprint, keys, messages, next_key, signed, wire
from annzarro.agent.bridge import door, key_connect, key_local, local, records, transport, ways
from annzarro.server.agent import identity, instance, key_change, tools
from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)
from annzarro.tests.server.test_agent_entrance import certificate
from annzarro.tests.server.test_agent_way_a import _key_of, door as listener      # noqa: F401  (a fixture)

DAY = 86400
WAYS = pytest.mark.parametrize("way", ["entrance", "page"])


def _connected(site, way):      # noqa: F811
    text = site.connected(port=0 if way == "page" else None)
    assert site.found().record["way"] == way
    return text


def _announce(site):      # noqa: F811
    """``(the key now, the next one)``"""
    old = identity.read(site.app.config).fingerprint
    return old, key_change.announce(site.app.config, instance.instance_id(site.app.config))[0]


def _keys(site, waiting=False):      # noqa: F811
    record = site.found().waiting if waiting else site.found().record
    return record["server_key"], record["next_server_key"]


def _works(site, fw=None):      # noqa: F811
    told = site.whoami(fw=fw)
    assert isinstance(told, dict) and told["datasets"] == ["a.zarr"], told


def _later(site, seconds, fw):      # noqa: F811
    """Time passes for AnnZarro, and for a helper that runs on: the nonces it holds are over."""
    site.later(seconds)
    if fw.side and hasattr(fw.side, "_nonces"):
        fw.side._nonces = []


def _folder(site):      # noqa: F811
    return {p: p.read_bytes() for p in identity.directory(site.app.config).iterdir() if p.is_file()}


def _serve_again(site, kept, key):      # noqa: F811
    """Whoever has the old files: the same AnnZarro, with the key of before and no word of another."""
    for path in list(_folder(site)):
        path.unlink()
    for path, data in kept.items():
        path.write_bytes(data)
        path.chmod(0o600)
    identity.know(site.app.config, key)
    assert identity.read(site.app.config).fingerprint == key


def _ran(monkeypatch):
    done, tool = [], tools.TOOLS["whoami"]
    monkeypatch.setitem(tools.TOOLS, "whoami", tool._replace(function=lambda *a, **k: done.append(1) or tool.function(*a, **k)))
    return done


# ---- learned, kept, and gone over to ----------------------------------------------------------------------------------------------------

@WAYS
@pytest.mark.parametrize("restart", [False, True])
def test_an_agent_of_before_goes_over_and_the_old_key_is_refused_from_then_on(site, monkeypatch, way, restart):      # noqa: F811
    """The helper ran before the announcement and never connects again; ``restart``: another one starts, from the record, at every step."""
    _connected(site, way)
    fw, kept, ran = site.mcp(), _folder(site), _ran(monkeypatch)
    _works(site, fw)
    old, new = _announce(site)
    _works(site, fw)
    assert _keys(site) == (old, new), "learned from an answer, with no hello and no connect"
    _later(site, 4 * DAY, fw)
    fw = site.mcp() if restart else fw
    _works(site, fw)
    assert fw.side.doors == (old, new), "before its day both are taken"
    _later(site, 4 * DAY + 1, fw)
    fw = site.mcp() if restart else fw
    _works(site, fw)
    assert identity.read(site.app.config).fingerprint == new and fw.side.doors == (new,) and _keys(site) == (new, None)
    _serve_again(site, kept, old)
    fw = site.mcp() if restart else fw
    before = len(ran)
    assert isinstance(site.whoami(fw=fw), str) and len(ran) == before and fw.side.doors == (new,) and _keys(site) == (new, None)


@WAYS
def test_a_next_key_that_is_known_is_not_written_again(site, way):      # noqa: F811
    _connected(site, way)
    fw, (old, new) = site.mcp(), _announce(site)
    _works(site, fw)
    files = site.files()
    for one in (fw, fw, site.mcp()):
        _works(site, one)
    assert _keys(site) == (old, new) and site.files() == files, "also not the same bytes: the times are compared too"


@WAYS
def test_a_paused_agent_learns_it_too(site, way):      # noqa: F811
    _connected(site, way)
    assert site.tab.post(f"grants/{site.row()['id']}/pause", {"paused": True}).status_code == 200
    fw = site.mcp()
    old, new = _announce(site)
    assert "paused" in site.whoami(fw=fw) and _keys(site) == (old, new)


@WAYS
def test_connect_keeps_the_key_that_is_announced_while_it_runs(site, way):      # noqa: F811
    old, new = _announce(site)
    text = site.prompt(port=0 if way == "page" else None)
    code = site.code(text)
    assert _keys(site, waiting=True) == (old, new), "the request that waits knows it"
    site.paste(code)
    assert site.connect(text)[0].startswith("Connected as") and _keys(site) == (old, new)


@WAYS
def test_a_request_that_waited_through_the_change_is_collected_at_the_start_of_the_tools(site, way):      # noqa: F811
    _, new = _announce(site)
    site.later(8 * DAY - 60)
    site.paste(site.code(site.prompt(port=0 if way == "page" else None)))
    site.later(120)
    _works(site)
    assert _keys(site) == (new, None) and site.found().record["way"] == way


@WAYS
def test_the_request_that_waits_learns_what_is_announced_later(site, way):      # noqa: F811
    text = site.prompt(port=0 if way == "page" else None)
    site.code(text)
    old, new = _announce(site)
    site.code(text)
    assert _keys(site, waiting=True) == (old, new)


@WAYS
def test_a_new_connect_forgets_a_next_key_that_is_not_announced(site, tmp_path, way):      # noqa: F811
    text = _connected(site, way)
    found, other = site.found(), _key_of(certificate(tmp_path, None, None))
    found.files.save_record({**found.record, "next_server_key": other})
    assert site.connect(text)[0].startswith("Already connected") and _keys(site)[1] is None


@WAYS
def test_a_next_key_too_far_ahead_is_not_taken(site, monkeypatch, way):      # noqa: F811
    text = _connected(site, way)
    monkeypatch.setattr(identity, "ANNOUNCED_S", 8 * DAY + 3600)
    old, _ = _announce(site)
    fw = site.mcp()
    _works(site, fw)
    site.connect(text)
    assert fw.side.doors == (old,) and _keys(site) == (old, None)


def test_check_shows_the_next_key(site):      # noqa: F811
    text = site.prompt()
    assert "next key" not in "\n".join(key_connect.check(site.address, text).lines())
    _, new = _announce(site)
    assert f"AnnZarro has announced its next key: {new}." in "\n".join(key_connect.check(site.address, text).lines())


def test_going_up_to_the_door_on_the_day_keeps_the_key_that_answered_there(site, monkeypatch):      # noqa: F811
    blocked, real = {site.door.port}, transport.connect_socket

    def dial(target, *args, **kwargs):
        if target.port in blocked:
            raise transport.ConnectionFailed("blocked")
        return real(target, *args, **kwargs)
    monkeypatch.setattr(transport, "connect_socket", dial)
    site.connected()
    assert site.found().record["way"] == "page"
    _, new = _announce(site)
    site.later(4 * DAY)
    _works(site)
    site.later(4 * DAY + 1)
    blocked.clear()
    monkeypatch.setattr(ways, "TRY_AGAIN_S", -1)
    fw = site.mcp()
    fw._ready()
    assert site.found().record["way"] == "entrance" and _keys(site) == (new, None) and fw.side.doors == (new,), "before the first message"
    _works(site, fw)


# ---- the record -------------------------------------------------------------------------------------------------------------------------

@WAYS
def test_an_answer_is_not_held_up_by_a_record_that_is_in_use(site, way):      # noqa: F811
    _connected(site, way)
    fw = site.mcp()
    _works(site, fw)
    old, new = _announce(site)
    with site.found().files.hold():
        began = time.monotonic()
        _works(site, fw)
        assert time.monotonic() - began < 5 and _keys(site) == (old, None) and fw.side.doors == (old, new)
    _works(site, fw)
    assert _keys(site) == (old, new), "written with the next message"


@WAYS
def test_what_another_process_wrote_before_the_change_does_not_bring_the_old_key_back(site, monkeypatch, way):      # noqa: F811
    _connected(site, way)
    fw, kept, ran = site.mcp(), _folder(site), _ran(monkeypatch)
    _works(site, fw)
    old, new = _announce(site)
    _works(site, fw)
    _later(site, 4 * DAY, fw)
    _works(site, fw)
    _later(site, 4 * DAY + 1, fw)
    _works(site, fw)
    files = site.found().files
    files.save_record({**site.found().record, "server_key": old, "next_server_key": new, "best_version": 1})
    changed = _folder(site)
    _serve_again(site, kept, old)
    before = len(ran)
    assert isinstance(site.whoami(fw=fw), str) and len(ran) == before and fw.side.doors == (new,), "the old key is refused, whatever the file says"
    _serve_again(site, changed, new)
    _works(site, fw)
    assert fw.side.doors == (new,) and _keys(site) == (new, None)


@WAYS
def test_what_connect_wrote_meanwhile_is_not_lost(site, way):      # noqa: F811
    """The record is changed by somebody else between the message and the writing of the key."""
    _connected(site, way)
    fw = site.mcp()
    _works(site, fw)
    old, new = _announce(site)
    real = fw.side.request

    def then_it_is_written(*args):
        answer = real(*args)
        site.found().files.save_record({**site.found().record, "user": "MARKER"})
        return answer
    fw.side.request = then_it_is_written
    _works(site, fw)
    assert _keys(site) == (old, new) and site.found().record["user"] == "MARKER"
    _works(site, fw)
    assert fw.record["user"] == "MARKER", "and it is read at the next message"


# ---- a record that cannot be written, or that another process writes ----------------------------------------------------------------------

def _full(monkeypatch):
    """A disk that takes no new file of the helper's, until ``["full"]`` is False."""
    real, disk = records.tempfile, {"full": True}

    def mkstemp(*args, **more):
        if disk["full"]:
            raise OSError(errno.ENOSPC, "no space")
        return real.mkstemp(*args, **more)
    monkeypatch.setattr(records, "tempfile", SimpleNamespace(mkstemp=mkstemp))
    return disk


def _past_the_change(site, fw):      # noqa: F811
    for seconds in (4 * DAY, 4 * DAY + 1):
        _later(site, seconds, fw)
        _works(site, fw)


def _another_writes(site, **what):      # noqa: F811
    site.found().files.save_record({**site.found().record, "user": "MARKER", **what})


def _refused_with(site, kept, key, fw, ran):      # noqa: F811
    """A server with the files ``kept`` gets no call from ``fw``; afterwards the right one is there again."""
    now, name, before = _folder(site), identity.read(site.app.config).fingerprint, len(ran)
    _serve_again(site, kept, key)
    said = site.whoami(fw=fw)
    assert len(ran) == before and isinstance(said, str), "the old key was taken again"
    _serve_again(site, now, name)


@WAYS
def test_a_file_that_missed_the_change_does_not_bring_the_old_key_back(site, monkeypatch, way):      # noqa: F811
    """Nothing could be written from the announcement to after the change; then another process writes first."""
    _connected(site, way)
    fw, kept, ran = site.mcp(), _folder(site), _ran(monkeypatch)
    _works(site, fw)
    disk = _full(monkeypatch)
    old, new = _announce(site)
    _works(site, fw)
    _past_the_change(site, fw)
    assert fw.side.doors == (new,) and _keys(site) == (old, None)
    disk["full"] = False
    _another_writes(site)
    _refused_with(site, kept, old, fw, ran)
    _works(site, fw)
    assert fw.side.doors == (new,) and _keys(site) == (new, None) and site.found().record["user"] == "MARKER"


def test_the_daily_look_for_the_door_does_not_bring_the_old_key_back(site, monkeypatch):      # noqa: F811
    _connected(site, "page")
    fw = site.mcp()
    _works(site, fw)
    disk = _full(monkeypatch)
    _, new = _announce(site)
    _works(site, fw)
    _past_the_change(site, fw)
    disk["full"] = False
    monkeypatch.setattr(ways, "TRY_AGAIN_S", -1)
    _works(site, fw)
    assert fw.side.doors == (new,) and _keys(site) == (new, None)


@WAYS
def test_what_was_learned_outlives_the_writing_of_another_process(site, way):      # noqa: F811
    _connected(site, way)
    fw = site.mcp()
    _works(site, fw)
    old, new = _announce(site)
    _later(site, 4 * DAY, fw)
    with site.found().files.hold():
        _works(site, fw)
    assert fw.side.doors == (old, new) and _keys(site) == (old, None)
    _another_writes(site)
    _later(site, 4 * DAY + 1, fw)
    _works(site, fw)
    assert _keys(site) == (new, None)


@WAYS
def test_a_key_that_another_process_left_is_not_taken_from_the_file_again(site, monkeypatch, way):      # noqa: F811
    """This helper never met the next key itself before it read it as the only one."""
    _connected(site, way)
    fw, other, kept, ran = site.mcp(), site.mcp(), _folder(site), _ran(monkeypatch)
    old, new = _announce(site)
    _works(site, fw)
    _past_the_change(site, other)
    _later(site, 0, fw)
    _works(site, fw)
    _another_writes(site, server_key=old, next_server_key=None)
    _refused_with(site, kept, old, fw, ran)
    assert fw.side.doors == (new,)


@WAYS
def test_a_connection_made_anew_with_a_key_of_before_learns_from_the_file(site, monkeypatch, way):      # noqa: F811
    """The user brought the old files back and connected the agent again: the key this helper had left is AnnZarro's again."""
    real = time.time
    monkeypatch.setattr(next_key, "time", SimpleNamespace(time=lambda: real() + site.moved))
    _connected(site, way)
    fw, kept = site.mcp(), _folder(site)
    _works(site, fw)
    old, _ = _announce(site)
    _works(site, fw)
    _past_the_change(site, fw)
    _serve_again(site, kept, old)
    text = site.prompt(port=0 if way == "page" else None)
    site.paste(site.code(text, again=True))
    assert site.connect(text)[0].startswith("Connected as")
    _works(site, fw)
    assert fw.side.doors == (old,)
    _, third = _announce(site)
    other = site.mcp()
    _works(site, other)
    _later(site, 4 * DAY, other)
    _works(site, other)
    assert _keys(site) == (old, third)
    _later(site, 4 * DAY + 1, fw)
    _works(site, fw)
    assert _keys(site) == (third, None)


def _warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING and "could not be written" in r.getMessage()]


def test_a_full_disk_at_the_daily_look_ends_nothing_and_is_one_warning(site, monkeypatch, caplog):      # noqa: F811
    _connected(site, "page")
    fw = site.mcp()
    _works(site, fw)
    _full(monkeypatch)
    monkeypatch.setattr(ways, "TRY_AGAIN_S", -1)
    _works(site, fw)
    _works(site, fw)
    [said] = _warnings(caplog)
    assert "cannot be written (OSError)" in said


@WAYS
def test_a_next_key_that_cannot_be_written_is_one_warning_and_a_record_in_use_is_none(site, monkeypatch, caplog, way):      # noqa: F811
    caplog.set_level(logging.INFO)
    _connected(site, way)
    fw = site.mcp()
    _works(site, fw)
    _announce(site)
    with site.found().files.hold():
        _works(site, fw)
    assert not _warnings(caplog) and "could not be written" in caplog.text
    _full(monkeypatch)
    _works(site, fw)
    _works(site, fw)
    assert len(_warnings(caplog)) == 1


# ---- an agent of this computer ------------------------------------------------------------------------------------------------------------

def _connect_here(site, run=None):      # noqa: F811
    said = key_local.connect(run or local.read_run_file(site.state_dir), "Here", home=site.home)
    return "\n".join(said.lines())


def test_an_agent_of_this_computer_goes_over_too(site):      # noqa: F811
    _connect_here(site)
    gid = next(g["id"] for g in site.tab.poll()["grants"] if g["status"] == "pending")
    assert site.tab.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "page": site.tab.page}).status_code == 200
    assert "Connected as 'Here'" in _connect_here(site)
    old, new = _announce(site)
    _works(site, site.mcp("Here"))
    assert site.found("Here").record["next_server_key"] == new
    site.later(4 * DAY)
    _works(site, site.mcp("Here"))
    site.later(4 * DAY + 1)
    _works(site, site.mcp("Here"))
    assert (site.found("Here").record["server_key"], site.found("Here").record["next_server_key"]) == (new, None)


def test_a_key_that_changed_after_the_run_file_was_read_is_met_by_connect(site):      # noqa: F811
    run = local.read_run_file(site.state_dir)
    _, new = _announce(site)
    site.later(8 * DAY + 1)
    assert "Nothing answers" not in _connect_here(site, run)
    assert site.found("Here").waiting["server_key"] == new


# ---- the door alone, at a far end of the test's own ----------------------------------------------------------------------------------------

@pytest.fixture
def two(tmp_path):
    """``(the old key's file, the next one's)``"""
    return certificate(tmp_path, None, None, "old"), certificate(tmp_path, None, None, "new")


def _side(port, two, **more):
    return door.Door("127.0.0.1", port, _key_of(two[0]), _key_of(two[1]), **more)


def _call(side):
    assert side.request("POST", wire.MCP_PATH, b"{}", "application/json").status == 200


def test_the_door_takes_both_keys_before_and_the_old_one_no_more_after(listener, two):      # noqa: F811
    old, new = two
    far = listener(old, new, old, new, answer=lambda body: {})
    side = _side(far.port, two)
    _call(side)
    assert side.doors == (_key_of(old), _key_of(new)), "the old one answered: both are taken"
    _call(side)
    assert side.doors == (_key_of(new),)
    with pytest.raises(signed.NotSent) as refused:
        side.request("POST", wire.MCP_PATH, b"{}", "application/json")
    assert isinstance(refused.value.__cause__, transport.AnotherKey)
    _call(side)
    far.close()
    assert [bool(sent) for sent in far.got] == [True, True, False, True], "nothing was sent to the old key"


def test_a_request_that_took_longer_does_not_bring_the_old_key_back(listener, two, monkeypatch):      # noqa: F811
    far, other = (listener(pem, answer=lambda body: {}) for pem in two)
    side, real = _side(far.port, two), transport.Connection.open

    def slow(self):
        made = real(self)
        monkeypatch.setattr(transport.Connection, "open", real)
        here, side.url = side.url, f"https://127.0.0.1:{other.port}"
        _call(side)                     # another request meets the next key meanwhile
        side.url = here
        return made
    monkeypatch.setattr(transport.Connection, "open", slow)
    _call(side)
    assert side.doors == (_key_of(two[1]),)


@pytest.mark.parametrize("answers", [0, 1])
def test_collect_is_signed_for_the_key_that_answers_it(listener, two, answers):      # noqa: F811
    """The nonce was given under the old key, and the change comes before ``collect``."""
    got = []
    far = listener(two[answers], answer=lambda body: got.append(body) or {"status": "waiting"})
    side = _side(far.port, two, key=keys.new_key())
    side.instance, side._nonce, side._until = "5" * 32, "nonce", time.monotonic() + 50
    assert side.collect("Agent A", "INVITE") == {"status": "waiting"}
    [body], shown = got, _key_of(two[answers])
    message = messages.collect_message(shown, wire.WAY_ENTRANCE, "5" * 32, "INVITE", "nonce", "Agent A")
    assert body["door"] == shown == side.door and keys.verified(side.key.public_key(), message, body["signature"])


# ---- the signed way alone ------------------------------------------------------------------------------------------------------------------

def test_a_next_key_that_another_one_replaced_signs_nothing_any_more():
    """An answer signed by the first announced key, after a second announcement took its place."""
    now, first, second = (keys.new_key() for _ in range(3))
    by = [now]

    def send(method, path, headers, body):
        message = messages.signed(messages.REQUEST, {**{name: headers.get(header, "") for name, header in messages.HEADERS[messages.REQUEST].items()},
                                                     "door": _name(now), "way": "page", "method": method, "path": path, "body-hash": messages.digest(body or b"")})
        said = {"content-type": "", "versions": "1", "next-key": "", "next-nonces": ""}
        fields = {**said, "nonce": "n", "status": "200", "body-hash": messages.digest(b"{}"), "request-hash": messages.digest(message)}
        headers = [(messages.HEADERS[messages.ANSWER][name], value) for name, value in said.items() if value]
        return signed.Raw(200, [*headers, (wire.SIGNATURE_HEADER, keys.sign(by[0], messages.signed(messages.ANSWER, fields)))], b"{}")
    side = signed.SignedWay(send, _name(now), key=keys.new_key(), grant="g")
    side.door, side._public = _name(now), {_name(now): now.public_key()}

    def ask():
        side._nonces = [(float("inf"), "n")]
        return side.request("POST", "/mcp", b"{}").status
    assert ask() == 200
    side.accept(keys.spki(first.public_key()))
    side.accept(keys.spki(second.public_key()))
    by[0] = first
    with pytest.raises(signed.SomethingAnswered):
        ask()
    by[0] = second
    assert ask() == 200 and side.doors == (_name(second),)


def _name(key):
    return fingerprint.of(keys.spki(key.public_key()), wire.SERVER_KEY_PREFIX)
