"""AnnZarro's key changes under ``annzarro serve`` (contract 0.10.0: 5.4, 5.5, T8): real gunicorn, three workers, no restart."""
import json
import os
import random
import shutil
import signal
import ssl
import threading
import time
import types
from contextlib import contextmanager

import pytest

pytest.importorskip("gunicorn")

from annzarro.agent import fingerprint, keys
from annzarro.agent.bridge import connect
from annzarro.server import atomic_store
from annzarro.server.agent import identity, instance, key_change
from annzarro.tests.server.test_agent_entrance import allowed_agent
from annzarro.tests.server.test_agent_entrance_workers import _replace_all, _stop, site      # noqa: F401  (a fixture)


def _beside(served):
    """The state directory as another process of the user's sees it: the command, or another worker."""
    return types.SimpleNamespace(app=types.SimpleNamespace(config={"state_dir": str(served.state), "auth_enabled": False,
                                                                   "user_file": str(served.state.parent / "users.json")}))


@contextmanager
def _alone(pid, pids):
    others = [p for p in pids if p != pid]
    try:
        _stop(others)
        yield
    finally:
        for other in others:
            os.kill(other, signal.SIGCONT)


def _key_shown(served):
    with served.connect() as sock:
        return fingerprint.of(keys.spki_of(sock.getpeercert(binary_form=True)), "AZS1")


def _come(config):
    """The day of the announced key has come."""
    path = identity.directory(config) / "identity.json"
    with atomic_store.locked(str(path)):
        record = json.loads(path.read_text())
        record["next"]["from"] = identity._iso(identity.clock() - 1)
        atomic_store.write_json(str(path), record)


def _each(served, pids, what):
    """``what()`` of every worker, asked while the others stand still."""
    out = []
    for pid in pids:
        with _alone(pid, pids):
            out.append(what())
    return out


def _run_file(served):
    return json.loads(next((served.state / "run").glob("agent-*.json")).read_text())


def test_every_worker_shows_the_next_key_from_its_day_and_takes_the_agents_of_before(site, tmp_path):      # noqa: F811
    served = site()
    config = _beside(served).app.config
    cert, _ = allowed_agent(_beside(served), tmp_path)
    key, _ = key_change.announce(config, instance.instance_id(config))
    pids = served.workers()
    for pid in pids:            # each has made its context before the change
        with _alone(pid, pids):
            assert _key_shown(served) == served.key
    _come(config)
    assert connect.unlock(str(served.state))["key"], "way A at the first try"
    for pid in pids:
        with _alone(pid, pids):
            assert _key_shown(served) == key and served.ask("POST", "/mcp", body=b"{}", cert=cert).status == 400
    assert _run_file(served)["server_key"] == key and set(served.workers()) == set(pids)


def test_a_new_key_at_once_ends_every_agent_in_every_worker(site, tmp_path):      # noqa: F811
    served = site()
    config = _beside(served).app.config
    cert, _ = allowed_agent(_beside(served), tmp_path)
    pids = served.workers()
    for pid in pids:
        with _alone(pid, pids):
            assert served.ask("POST", "/mcp", body=b"{}", cert=cert).status == 400
    secret = _run_file(served)["secret"]
    changed = key_change.now(config, instance.instance_id(config))
    for pid in pids:
        with _alone(pid, pids):
            assert _key_shown(served) == changed.fingerprint
            with pytest.raises((ssl.SSLError, OSError, ValueError)):
                served.ask("POST", "/mcp", body=b"{}", cert=cert)
    assert _run_file(served)["secret"] != secret and connect.unlock(str(served.state))["key"] and set(served.workers()) == set(pids)
    _replace_all(served)
    assert _key_shown(served) == changed.fingerprint, "a replaced worker knows the key of a change"


@pytest.mark.parametrize("entrance", ["true", "false"])
def test_a_replaced_worker_makes_no_key_where_the_folder_went_away(site, entrance):      # noqa: F811
    served = site(ANNZARRO_AGENT_ENTRANCE=entrance)
    folder = served.state / "agent-identity"
    shutil.rmtree(folder)
    _replace_all(served)
    assert not list(folder.glob("*.key")) and served.page_answers()
    assert "Agent features are off: " in served.log.read_text()


def test_a_replaced_worker_serves_no_key_that_was_put_there_by_hand(site):      # noqa: F811
    served = site()
    config = _beside(served).app.config
    folder = identity.directory(config)
    name = identity._new_key(folder)
    identity._frame(folder, name, instance.instance_id(config))
    identity._make_current(folder, name)
    _replace_all(served)
    assert "holds another key than the one this AnnZarro serves" in served.log.read_text() and served.page_answers()


@pytest.mark.parametrize("how", ["announced", "at once"])
def test_no_worker_serves_the_folder_of_before_when_it_is_put_back(site, tmp_path, how):      # noqa: F811
    served = site()
    config = _beside(served).app.config
    folder, name = identity.directory(config), instance.instance_id(config)
    shutil.copytree(folder, tmp_path / "before")
    pids = served.workers()
    if how == "announced":
        new, _ = key_change.announce(config, name)
        _come(config)
    else:
        new = key_change.now(config, name).fingerprint
    assert _each(served, pids, lambda: _key_shown(served)) == [new] * len(pids)
    shutil.rmtree(folder)
    shutil.copytree(tmp_path / "before", folder)

    def shown():
        try:
            return _key_shown(served)
        except (OSError, ValueError):
            return "refused"
    assert served.key not in _each(served, pids, shown)
    with pytest.raises(identity.IdentityError, match="another key than the one this AnnZarro serves"):
        key_change.announce(config, name)
    assert served.key not in _each(served, pids, shown), "nor after somebody asked for a next key"


def test_a_worker_that_stood_still_through_two_changes_shows_the_last_key(site, tmp_path):      # noqa: F811
    served = site()
    config = _beside(served).app.config
    cert, _ = allowed_agent(_beside(served), tmp_path)
    pids = served.workers()
    assert _each(served, pids, lambda: _key_shown(served)) == [served.key] * len(pids)
    _stop(pids[:1])
    try:
        for _ in range(2):
            key, _ = key_change.announce(config, instance.instance_id(config))
            _come(config)
            with _alone(pids[1], pids[1:]):
                assert _key_shown(served) == key
    finally:
        os.kill(pids[0], signal.SIGCONT)
    assert _each(served, pids, lambda: (_key_shown(served), served.ask("POST", "/mcp", body=b"{}", cert=cert).status)) == [(key, 400)] * len(pids)
    assert _run_file(served)["server_key"] == key and connect.unlock(str(served.state))["key"]
    _replace_all(served)
    assert _key_shown(served) == key and served.ask("POST", "/mcp", body=b"{}", cert=cert).status == 400


def test_a_worker_that_stood_still_through_new_key_takes_no_certificate_of_before(site, tmp_path):      # noqa: F811
    served = site()
    config = _beside(served).app.config
    cert, _ = allowed_agent(_beside(served), tmp_path)
    pids = served.workers()
    _each(served, pids, lambda: _key_shown(served))
    _stop(pids[:1])
    try:
        for _ in range(2):
            key = key_change.now(config, instance.instance_id(config)).fingerprint
    finally:
        os.kill(pids[0], signal.SIGCONT)

    def let_in():
        try:
            return served.ask("POST", "/mcp", body=b"{}", cert=cert).status in (200, 400)
        except (OSError, ValueError):
            return False
    assert _each(served, pids, lambda: (_key_shown(served), let_in())) == [(key, False)] * len(pids)


def test_changes_under_load_show_no_key_that_was_never_made(site):      # noqa: F811
    """Announced changes, and New key twice at once, while strangers shake hands and workers stand still for a moment."""
    served = site()
    config = _beside(served).app.config
    name, pids, rng = instance.instance_id(config), served.workers(), random.Random(5)
    made, shown, failed, end = {served.key}, set(), [], threading.Event()

    def meet():
        while not end.is_set():
            try:
                shown.add(_key_shown(served))
            except (OSError, ValueError):
                pass                        # in the middle of a change a handshake may fail

    def freeze():
        while not end.is_set():
            pid = rng.choice(pids)
            os.kill(pid, signal.SIGSTOP)
            time.sleep(rng.random() * 0.4)
            os.kill(pid, signal.SIGCONT)
            time.sleep(0.1)

    def new():
        try:
            made.add(key_change.now(config, name).fingerprint)
        except Exception as error:
            failed.append(repr(error))
    around = [threading.Thread(target=what) for what in (meet, meet, freeze)]
    for thread in around:
        thread.start()
    try:
        for _ in range(5):
            made.add(key_change.announce(config, name)[0])
            _come(config)
            time.sleep(0.3)
            two = [threading.Thread(target=new) for _ in range(2)]
            for thread in two:
                thread.start()
            for thread in two:
                thread.join(60)
            time.sleep(0.3)
    finally:
        end.set()
        for thread in around:
            thread.join(60)
    key = identity.read(config).fingerprint
    assert not failed and len(shown) > 1 and shown <= made
    assert _each(served, pids, lambda: _key_shown(served)) == [key] * len(pids) and _run_file(served)["server_key"] == key
    assert {p.name for p in identity.directory(config).iterdir() if p.suffix in (".key", ".crt")} == {f"{key}.key", f"{key}.crt"}
    assert set(served.workers()) == set(pids) and "Traceback" not in served.log.read_text()
