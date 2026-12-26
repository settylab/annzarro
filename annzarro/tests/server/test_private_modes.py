"""What AnnZarro writes in its state folder is its owner's alone, whatever the umask: folders 0700, files 0600 (M2 item 17,
laptop LQ11: at umask 002 and 022 another account could read the server log).

Shared on purpose, and so not held to this: datasets and what is written into them (``uns/annzarro/panel_sets``), and panel
sets in a folder a group shares (``server.panel_sets_dir``, the older ``<data_dir>/sessions``), which keep what the umask
gives."""
import logging
import os
import stat
import subprocess
import sys

import anndata as ad
import numpy as np
import pytest

from annzarro.server import core as server_core
from annzarro.tests.server.admin_helpers import make_app
from annzarro.tests.server.test_agent_desktop_start import REPO
from annzarro.utils import paths, private_files

pytestmark = pytest.mark.skipif(not hasattr(os, "getuid"), reason="POSIX permissions")

SESSIONS = "/api/v1/sessions"


def _mode(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


def _open_to_others(root):
    """Every file and folder under ``root`` (and ``root``) that group or others can reach; links have no mode of their own."""
    found = [str(root)] if _mode(root) & 0o077 else []
    for folder, folders, files in os.walk(root):
        for name in folders + files:
            path = os.path.join(folder, name)
            if not os.path.islink(path) and _mode(path) & 0o077:
                found.append(f"{os.path.relpath(path, root)} {_mode(path):04o}")
    return sorted(found)


@pytest.fixture(params=[0o002, 0o022], ids=["umask002", "umask022"])
def umask(request):
    old = os.umask(request.param)
    yield request.param
    os.umask(old)


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home of its own with no ``.annzarro`` yet: whatever writes first makes it."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for name in ("ANNZARRO_AGENT_HOME", *paths.STATE_DIR_ENVS):
        monkeypatch.delenv(name, raising=False)
    paths.set_state_dir(home / ".annzarro")
    root = logging.getLogger("")
    handlers, level = root.handlers[:], root.level
    yield home
    for handler in root.handlers[:]:
        root.removeHandler(handler)
        handler.close()
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(level)
    paths.set_state_dir(None)


def _dataset(tmp_path):
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    store = data / "a.zarr"
    ad.AnnData(np.arange(12, dtype=np.float32).reshape(4, 3)).write_zarr(store)
    for folder, folders, files in os.walk(store):
        for name in folders + files:        # the moments cache sums nothing of a store written this moment
            os.utime(os.path.join(folder, name), (1e9, 1e9))
    return store


def test_nothing_the_writers_make_in_the_state_folder_is_open_to_others(tmp_path, home, umask):
    from annzarro.agent import handoff
    from annzarro.agent.bridge import figures, records
    from annzarro import export
    from annzarro.core import fingerprint, freshness, h5ad_gate, h5ad_panel_sets, name_repeats
    from annzarro.server import listeners, secret_key, text_index
    from annzarro.server.admin import audit, state_dir as admin_dir
    from annzarro.server.agent import activity, desktop, owner, proposals, renders
    from annzarro.server.auth import AuthManager
    from annzarro.server.snapshots import Snapshots
    from annzarro.tests.core.moments_helpers import build
    from annzarro.tests.server.agent_helpers import Page, make_token
    from annzarro.utils import server_record

    state = home / ".annzarro"
    assert not state.exists()
    store = _dataset(tmp_path)

    # the server: its log is the first thing to write, so it makes the state folder
    app = make_app(tmp_path, auth=False, state_dir=str(state), log_file=None, agent={"connections": True})
    assert "annzarro_agent" in app.extensions, "at umask 002 a group-writable state folder used to turn agents off"
    config = app.config
    assert (state / "logs" / "annzarro_server.log").is_file()

    users = AuthManager(user_file=str(state / "auth" / "users.json"))
    users.create_user("alice", "correct horse battery staple")
    secret_key._create_key(str(state / "auth" / "annzarro_secret_key"))
    admin_config = {**config, "user_file": str(state / "auth" / "users.json")}
    audit.append(admin_dir(admin_config, create=True), actor="alice", addr="127.0.0.1", via="test", action="probe")
    listeners.note_port(admin_dir(admin_config), 8765)
    Snapshots(os.path.join(admin_dir(admin_config), "health")).write()

    # panel sets, agents, the pairing
    client = app.test_client()
    saved = client.post(f"{SESSIONS}/save", json={"name": "s1", "dataset": str(store)})
    assert saved.status_code == 200, saved.get_json()
    page = Page(app)
    page.client.get("/api/v1/agent/state", headers=page.headers)
    make_token(app, datasets=[])
    assert page.post("pairing/start").status_code < 500

    # caches and the other state of reading datasets
    build(str(store))
    name_repeats.repeats(str(store), lambda: np.array(["a", "b", "a"]), n_hint=3)
    fingerprint._persist(str(store), "key", {"data": "x"})
    freshness.bump(str(store), reason="test")
    freshness._record_check(str(store), {"ok": True})
    text_index.write_index(config, [], 0.0, True)
    text_index.invalidate(config)
    h5ad = tmp_path / "data" / "b.h5ad"
    ad.AnnData(np.zeros((2, 2), dtype=np.float32)).write_h5ad(h5ad)
    h5ad_gate.shared(str(h5ad), str(state)).release()
    h5ad_panel_sets._write_marker(str(h5ad), str(state), "uns/annzarro")
    renders.update(config, lambda data: None)
    proposals.update(config, lambda data: None)
    activity.record(config, user="user:alice", text="probe", action="probe")
    assert server_record.write(state, "127.0.0.1", 8765, str(tmp_path / "data"))

    # the bridge, the hand-off, the export and the desktop endpoint
    instance = "0" * 32
    files = records.Files(instance, "agent-a")
    with files.hold():
        files.save_record({"instance": instance, "url": "http://127.0.0.1:1"})
    figures._write(figures.folder(instance) / "r1" / "p1.png", b"png")
    handoff._redirect_file("http://127.0.0.1:1/")
    export._private_dir(paths.cache_dir() / "export" / "key")
    assert desktop.write_endpoint(instance, str(state)) is None
    owner.unlock_file(config, "http://127.0.0.1:8765/")

    written = {os.path.relpath(os.path.join(folder, name), state).split(os.sep)[0]
               for folder, _, names in os.walk(state) for name in names}
    expected = {"logs", "auth", "panel-sets", "cache", "fingerprints", "freshness", "dataset-locks",
                "hand-off", "run", "agents.json", "dataset-writes", "agent-renders.json", "instance-id", "server.json", "agent-endpoint.json"}
    assert expected <= written, expected - written
    assert _open_to_others(state) == []
    of_agents = home / ".annzarro-agent"        # an agent's program keeps its own folder beside the server's
    assert {"agents", "figures"} <= {path.name for path in of_agents.iterdir()} and _open_to_others(of_agents) == []


@pytest.mark.parametrize("folder", ["default", "named"])
def test_logs_of_an_earlier_start_are_closed_and_a_rotated_log_starts_closed(tmp_path, home, umask, folder):
    """The default folder is closed too; a folder named by ``server.log_file`` keeps its mode."""
    logs = home / ".annzarro" / "logs" if folder == "default" else tmp_path / "var-log"
    logs.mkdir(parents=True)
    logs.chmod(0o775)
    log = logs / "annzarro_server.log"
    earlier = [log, logs / "annzarro_server.log.1", logs / "annzarro_server.log.2.gz"]
    for path in earlier:
        path.write_text("earlier\n")
        path.chmod(0o644)
    other = logs / "other.log"
    other.write_text("not AnnZarro's\n")
    other.chmod(0o644)

    server_core.setup_logging({} if folder == "default" else {"log_file": str(log)})

    assert [_mode(p) for p in earlier] == [0o600, 0o600, 0o600]
    assert _mode(logs) == (0o700 if folder == "default" else 0o775) and _mode(other) == 0o644
    handler = next(h for h in logging.getLogger("").handlers if isinstance(h, logging.FileHandler))
    os.rename(log, logs / "annzarro_server.log.3")          # what logrotate does, then the handler opens anew
    handler.close()
    logging.getLogger("annzarro.test").warning("after the rotation")
    assert "after the rotation" in log.read_text() and _mode(log) == 0o600


def test_a_log_that_is_a_device_keeps_its_mode(home):
    before = os.stat(os.devnull).st_mode
    server_core.setup_logging({"log_file": os.devnull})
    assert os.stat(os.devnull).st_mode == before


def test_an_existing_state_folder_keeps_its_mode_and_its_own_folders_are_closed(tmp_path, home, umask):
    state = home / ".annzarro"
    old = [state / name for name in ("logs", "cache", "fingerprints", "panel-sets")]
    for path in [state, *old]:
        path.mkdir(exist_ok=True)
        path.chmod(0o755)
    server_core.setup_logging({})
    assert _mode(state) == 0o755, "the state folder's mode is the operator's"
    assert [_mode(p) for p in old] == [0o700] * len(old)
    private_files.tighten(state)
    assert _mode(state) == 0o755


def test_missing_parents_are_made_closed(tmp_path, umask):
    private_files.makedirs(tmp_path / "a" / "b" / "c")
    assert [_mode(tmp_path / p) for p in ("a", "a/b", "a/b/c")] == [0o700] * 3


def test_a_panel_set_in_a_folder_a_group_shares_keeps_what_the_umask_gives(tmp_path, home):
    from annzarro.server import session_store
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o770)
    session_store.write(str(shared / "s.json"), {})
    assert _mode(shared / "s.json") == 0o666 & ~session_store._UMASK


def test_saving_into_a_named_panel_sets_folder_leaves_it_and_its_sets_to_the_group(tmp_path, home):
    from annzarro.server import session_store
    shared = tmp_path / "shared-sets"
    shared.mkdir()
    shared.chmod(0o770)
    app = make_app(tmp_path, auth=False, panel_sets_dir=str(shared))
    saved = app.test_client().post(f"{SESSIONS}/save", json={"name": "s1", "dataset": str(_dataset(tmp_path))})
    assert saved.status_code == 200, saved.get_json()
    assert _mode(shared) == 0o770 and _mode(shared / "s1.json") == 0o666 & ~session_store._UMASK


# Writers that must be the first to reach a folder: in the walk above another writer has made it already, or they are not
# called at all. Each gets a state folder of its own.

def test_the_dataset_lock_of_a_zarr_store_makes_closed_folders(tmp_path, home, umask):
    from annzarro.core import dataset_panel_sets
    state = home / ".annzarro"
    with dataset_panel_sets.dataset_lock(str(_dataset(tmp_path)), str(state)):
        pass
    assert list((state / "dataset-locks").iterdir()) and _open_to_others(state) == []


def test_clearing_a_write_flag_keeps_its_undo_record_closed(tmp_path, home, umask):
    from annzarro.core import h5ad_write_flag
    from annzarro.tests.core.test_h5ad_write_flag import make_file, writer
    state = home / ".annzarro"
    path = make_file(tmp_path / "flagged.h5ad")
    killed = writer(path)                       # a killed writer leaves the file marked as open
    killed.kill()
    killed.wait()
    assert h5ad_write_flag.clear_write_flag(path, state_dir=str(state))["status"] == "cleared"
    assert list((state / "write-flag-undo").iterdir()) and _open_to_others(state) == []


def test_migrated_panel_sets_lose_the_mode_of_the_old_folder(tmp_path, home, umask):
    from annzarro.server import panel_sets
    state = home / ".annzarro"
    old = tmp_path / "data" / "sessions" / "s1.json"
    old.parent.mkdir(parents=True)
    old.write_text("{}")
    old.chmod(0o664)
    report = panel_sets.migrate({"data_dir": str(tmp_path / "data"), "state_dir": str(state)})
    assert report.copied == ["s1.json"] and _mode(old) == 0o664, "the source is left as it is"
    assert _open_to_others(state) == []


def test_user_add_on_a_fresh_install_makes_closed_folders(tmp_path, home, umask):
    env = {name: value for name, value in os.environ.items() if not name.startswith("ANNZARRO_")}
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(tmp_path / "xdg"), PYTHONPATH=REPO + os.pathsep + env.get("PYTHONPATH", ""))
    done = subprocess.run([sys.executable, "-m", "annzarro.cli", "user", "add", "--username", "alice", "--password",
                           "correct horse battery staple"], env=env, cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", timeout=90)
    state = home / ".annzarro"
    assert done.returncode == 0 and (state / "auth" / "users.json").is_file(), done.stderr[-2000:]
    assert _open_to_others(state) == []
