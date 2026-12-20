"""AnnZarro's key changes under ``annzarro serve`` (contract 0.10.0: 5.4, 5.5, T8): real gunicorn, three workers, no restart."""
import json
import os
import shutil
import signal
import ssl
import types
from contextlib import contextmanager

import pytest

pytest.importorskip("gunicorn")

from annzarro.agent import fingerprint, keys
from annzarro.agent.bridge import connect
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
    path = identity.directory(config) / "identity.json"
    record = json.loads(path.read_text())
    record["next"]["from"] = identity._iso(identity.clock() - 1)            # its day has come
    path.write_text(json.dumps(record))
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
