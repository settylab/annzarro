"""The folder of AnnZarro's key is put back as it was while AnnZarro runs (contract 0.10.0: 5.4, 5.5), and then everything that may write its
keys down. No key of before is served again, in no process."""
import pytest

from annzarro.server.agent import entrance_key, identity, instance, key_change
from annzarro.tests.server.test_agent_entrance_workers import _replace_all, site      # noqa: F401  (a fixture)
from annzarro.tests.server.test_agent_key_change import DAY, _announce, _name, _now, _run, here      # noqa: F401  (a fixture)
from annzarro.tests.server.test_agent_key_change_again import _copy, _put_back, _settle
from annzarro.tests.server.test_agent_key_change_workers import _alone, _beside, _come, _each, _key_shown, _run_file


def _served(app):
    """The key a reader gets, or None where the folder is refused."""
    try:
        return identity.read(app.config).fingerprint
    except identity.IdentityError:
        return None


def _do(app, clock, step):
    if step == "9 days":
        clock.on(9 * DAY)
    elif step == "settle":
        key_change.settle_or_say(app.config, _name(app.config))
    elif step == "follow":
        key_change.follow(app.config, _name(app.config))
    else:
        try:
            _announce(app)
        except identity.IdentityError:
            pass


@pytest.mark.parametrize("change", ["announced", "at once"])
@pytest.mark.parametrize("copy", ["before", "during"])
@pytest.mark.parametrize("then", ["settle", "announce", "follow", "announce, 9 days, follow", "9 days, follow", "9 days, announce"])
def test_no_key_of_before_is_served_whatever_follows(here, change, copy, then):      # noqa: F811
    app, clock = here
    first, kept = _served(app), _copy(app)
    second, begins = _announce(app)
    if copy == "during":
        kept = _copy(app)
    if change == "announced":
        clock.now = begins
        _settle(app)
        new, old = second, {first}
    else:
        new, old = _now(app).fingerprint, {first, second}
    good = _copy(app)
    _put_back(app, kept)
    seen = {_served(app)}
    for step in then.split(", "):
        _do(app, clock, step)
        seen.add(_served(app))
    assert not seen & old
    if not (change == "announced" and copy == "during" and "announce" in then):      # there the copy serves the new key, which may announce another
        assert seen <= {new, None}
    if None in seen:
        assert _run(app).get("server_key") not in old
        _put_back(app, good)
        assert _served(app) == new, "the right folder is served again"
        _put_back(app, kept)
        assert _now(app).fingerprint == _served(app) and sum(name.endswith(".key") for name in _copy(app)) == 1, "New key mends it"


def test_after_three_changes_no_folder_of_before_is_served(here):      # noqa: F811
    app, clock = here
    copies = []
    for _ in range(3):
        copies.append(_copy(app))
        clock.now = _announce(app)[1]
        _settle(app)
    new, good = _served(app), _copy(app)
    for kept in copies:
        _put_back(app, kept)
        for step in ("settle", "announce", "9 days", "follow"):
            _do(app, clock, step)
            assert _served(app) is None
    _put_back(app, good)
    assert _served(app) == new
    name, clock.now = _announce(app)
    _do(app, clock, "follow")
    assert _served(app) == name, "and the next change goes as ever"


@pytest.mark.parametrize("change", ["announced", "at once"])
def test_a_door_that_met_nobody_in_between_refuses_it_too(here, change):      # noqa: F811
    """Its context was made for the very record that is put back."""
    app, clock = here
    door, other = (entrance_key.Door(app.config, _name(app.config)) for _ in range(2))
    door.context()
    kept = _copy(app)
    if change == "announced":
        clock.now = _announce(app)[1]
        other.context()
    else:
        _now(app)
    good = _copy(app)
    _put_back(app, kept)
    for one in (other, door):
        with pytest.raises(identity.IdentityError):
            one.context()
    _put_back(app, good)
    assert door.context() is door.context(), "the right folder: one context again, kept"


@pytest.mark.parametrize("change", ["announced", "at once"])
def test_workers_that_met_nobody_in_between_refuse_it_too(site, change):      # noqa: F811
    served = site()
    beside = _beside(served).app
    name, pids = instance.instance_id(beside.config), served.workers()

    def shown():
        try:
            return _key_shown(served)
        except (OSError, ValueError):
            return "refused"
    assert _each(served, pids, shown) == [served.key] * len(pids)
    kept = _copy(beside)
    if change == "announced":
        new, _ = key_change.announce(beside.config, name)
        _come(beside.config)
        with _alone(pids[0], pids):
            assert shown() == new, "one worker meets somebody, and writes the change down"
    else:
        new = key_change.now(beside.config, name).fingerprint
    _put_back(beside, kept)
    with pytest.raises(identity.IdentityError):
        key_change.announce(beside.config, name)
    assert _each(served, pids, shown) == ["refused"] * len(pids)
    _replace_all(served)
    assert _run_file(served)["server_key"] == new
