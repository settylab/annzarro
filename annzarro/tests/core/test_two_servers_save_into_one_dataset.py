"""Two servers save panel sets into one dataset, each with a state directory of its own: two installations, two machines on one storage.

Each knows the lock files in its own state directory alone; both hold a file of the dataset that no save touches. An .h5ad file is not
asked here: a save into one that somebody else has open is refused and told (test_dataset_panel_sets_h5ad.py)."""
import errno
import os
import subprocess
import sys
import threading
import time

import pytest

from annzarro.core import dataset_panel_sets as ps
from annzarro.core.zarr_reader import consolidated_staleness
from annzarro.server import atomic_store
from annzarro.tests.core.panel_sets_store import KINDS, sample_set
from annzarro.tests.core.test_dataset_panel_sets_write import build


@pytest.fixture(params=[one for one in KINDS if one != "h5ad"])
def path(request, tmp_path):
    return str(build(request.param, tmp_path, "consolidated", sets={"A": sample_set("A")}))


def _names(path):
    return {s["name"] for s in ps.read_listing(path)["sets"]}


def _files(path):
    return {os.path.join(folder, name) for folder, _, names in os.walk(path) for name in names}


SAVES = """import sys, time
from annzarro.core import dataset_panel_sets as ps
from annzarro.tests.core.panel_sets_store import sample_set
path, state, who, pause = sys.argv[1:]
sys.stdin.readline()
for n in range(20):
    time.sleep(float(pause))
    ps.save_set(path, f"{who}{n}", sample_set(), state_dir=state)
"""


def test_two_servers_with_a_state_directory_each_lose_no_save(path, tmp_path):
    """Each saves its own sets into one dataset at the same time; neither knows the other's lock files."""
    them = [subprocess.Popen([sys.executable, "-c", SAVES, path, str(tmp_path / who), who, "0"], stdin=subprocess.PIPE, text=True) for who in "xy"]
    for one in them:
        one.stdin.write("go\n")
        one.stdin.flush()
    assert [one.wait(120) for one in them] == [0, 0]
    assert _names(path) == {"A"} | {f"{who}{n}" for who in "xy" for n in range(20)}
    assert not consolidated_staleness(path), "its listing names them too"


def test_a_dataset_held_by_another_server_is_waited_for_and_refused_at_the_end(path, tmp_path, monkeypatch):
    before = _files(path)
    with monkeypatch.context() as soon, ps._between_servers(path):
        soon.setattr(atomic_store, "DEFAULT_LOCK_TIMEOUT", 0.3)
        with pytest.raises(atomic_store.LockTimeout):
            ps.save_set(path, "B", sample_set(), state_dir=str(tmp_path / "two"))
    assert _files(path) == before
    held = ps._between_servers(path)
    held.__enter__()
    threading.Timer(0.5, held.__exit__, (None, None, None)).start()
    began = time.monotonic()
    ps.save_set(path, "B", sample_set(), state_dir=str(tmp_path / "two"))
    assert 0.4 < time.monotonic() - began < 10 and _names(path) == {"A", "B"}


def test_readers_go_on_beside_a_server_that_never_comes_back(path, tmp_path):
    """The first of them waits a while; those of its own server behind it do not wait again, each for itself."""
    took = {}

    def read(n):
        began = time.monotonic()
        with ps.read_lock(path, str(tmp_path / "two")):
            took[n] = _names(path), time.monotonic() - began
    with ps._between_servers(path):
        readers = [threading.Timer(0.2 * n, read, (n,)) for n in range(4)]
        for one in readers:
            one.start()
        for one in readers:
            one.join(30)
    print("READ", took)
    assert len(took) == 4 and all(names == {"A"} for names, _ in took.values()) and max(t for _, t in took.values()) < ps.READER_WAITS_S + 2
    ps.save_set(path, "B", sample_set(), state_dir=str(tmp_path / "two"))
    assert _names(path) == {"A", "B"}


READS = """import sys, time
from annzarro.core import dataset_panel_sets as ps
path, state = sys.argv[1:]
print("ready", flush=True)
sys.stdin.readline()
began = time.monotonic()
with ps.read_lock(path, state):
    print(len(ps.read_listing(path)["sets"]), time.monotonic() - began)
"""


def test_the_workers_of_one_server_go_on_beside_it_too(path, tmp_path):
    """Each worker finds out by itself, and none waits behind another."""
    with ps._between_servers(path):
        them = [subprocess.Popen([sys.executable, "-c", READS, path, str(tmp_path / "two")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) for _ in range(5)]
        assert [one.stdout.readline() for one in them] == ["ready\n"] * 5
        for one in them:
            one.stdin.write("go\n")
            one.stdin.flush()
        said = [one.communicate(timeout=60)[0].split() for one in them]
    print("WORKERS", said)
    assert [n for n, _ in said] == ["1"] * 5 and max(float(t) for _, t in said) < ps.READER_WAITS_S + 3


def test_two_who_read_do_not_wait_for_each_other(path, tmp_path, monkeypatch):
    monkeypatch.setattr(atomic_store, "DEFAULT_LOCK_TIMEOUT", 0.3)
    with ps.read_lock(path, str(tmp_path / "one")), ps.read_lock(path, str(tmp_path / "two")):
        pass


def test_the_sets_are_all_listed_all_the_while_another_server_saves(path, tmp_path):
    """Who lists them waits for a save and never sees none, or fewer than before."""
    saving = subprocess.Popen([sys.executable, "-c", SAVES, path, str(tmp_path / "x"), "x", "0.05"], stdin=subprocess.PIPE, text=True)
    saving.stdin.write("go\n")
    saving.stdin.flush()
    seen, longest = [{"A"}], 0
    while saving.poll() is None:
        began = time.monotonic()
        with ps.read_lock(path, str(tmp_path / "two")):
            now = _names(path)
        longest = max(longest, time.monotonic() - began)
        assert seen[-1] <= now
        seen += [now] if now != seen[-1] else []
    print("LISTED", len(seen), "longest", longest)
    assert saving.returncode == 0 and len(_names(path)) == 21 and any(1 < len(one) < 21 for one in seen), "the case: listed between two saves"


MANY = """import sys, threading
from annzarro.core import dataset_panel_sets as ps
path, state = sys.argv[1:]
stop = threading.Event()
def page():
    while not stop.is_set():
        with ps.read_lock(path, state):
            ps.read_listing(path)
pages = [threading.Thread(target=page) for _ in range(6)]
[one.start() for one in pages]
print("ready", flush=True)
sys.stdin.readline()
stop.set()
"""


def test_a_save_has_its_turn_while_other_servers_list_without_a_pause(path, tmp_path):
    """Three servers with six pages each, one listing after the other: there is no moment in which nobody reads."""
    them = [subprocess.Popen([sys.executable, "-c", MANY, path, str(tmp_path / f"o{n}")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) for n in range(3)]
    try:
        assert [one.stdout.readline() for one in them] == ["ready\n"] * 3
        took = []
        for n in range(10):
            began = time.monotonic()
            ps.save_set(path, f"s{n}", sample_set(), state_dir=str(tmp_path / "one"))
            took.append(round(time.monotonic() - began, 2))
        print("SAVED", took)
    finally:
        for one in them:
            one.communicate("stop\n", timeout=60)
    assert _names(path) == {"A"} | {f"s{n}" for n in range(10)} and max(took) < 5


WAITS = """import sys
from annzarro.core import dataset_panel_sets as ps
from annzarro.server import atomic_store
real = atomic_store.time.sleep
atomic_store.time.sleep = lambda s: (print("waits", flush=True), real(s))
with ps._between_servers(sys.argv[1]):
    print("in", flush=True)
"""


def test_a_save_that_is_killed_while_it_waits_gives_its_turn_back(path, tmp_path):
    with ps._between_servers(path, shared=True):
        waiting = subprocess.Popen([sys.executable, "-c", WAITS, path], stdout=subprocess.PIPE, text=True)
        assert waiting.stdout.readline() == "waits\n"
        began = time.monotonic()
        with ps.read_lock(path, str(tmp_path / "two")):
            assert _names(path) == {"A"}
        waited = time.monotonic() - began
        assert ps.READER_WAITS_S - 1 < waited < ps.READER_WAITS_S + 2, "the case: it has the turn, and who reads waits for it once"
        waiting.kill()
        waiting.communicate()
    began = time.monotonic()
    ps.save_set(path, "B", sample_set(), state_dir=str(tmp_path / "one"))
    assert _names(path) == {"A", "B"} and time.monotonic() - began < 3


@pytest.mark.parametrize("gone", ["var", "obs"])
def test_a_dataset_without_one_of_the_two_tables_is_saved_into_as_before(path, tmp_path, gone):
    names = [os.path.join(path, gone, name) for name in ("zarr.json", ".zgroup") if os.path.isfile(os.path.join(path, gone, name))]
    there = {name: open(name, "rb").read() for name in names}
    for name in names:
        os.remove(name)
    with ps._between_servers(path), ps._between_servers(str(tmp_path / "nothing")):
        pass
    with ps._between_servers(path, shared=True), ps._between_servers(path, shared=True):
        pass
    for name, content in there.items():
        with open(name, "wb") as f:
            f.write(content)
    ps.save_set(path, "B", sample_set(), state_dir=str(tmp_path / "one"))
    assert _names(path) == {"A", "B"}


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a user whose rights count")
def test_who_may_write_the_sets_and_not_the_cells_saves_and_is_waited_for(path, tmp_path, monkeypatch):
    own = [os.path.join(path, "obs", name) for name in ("zarr.json", ".zgroup") if os.path.isfile(os.path.join(path, "obs", name))]
    for one in own:
        os.chmod(one, 0o444)
    ps.save_set(path, "B", sample_set(), state_dir=str(tmp_path / "one"))
    monkeypatch.setattr(atomic_store, "DEFAULT_LOCK_TIMEOUT", 0.3)
    with ps._between_servers(path), pytest.raises(atomic_store.LockTimeout):
        ps.save_set(path, "C", sample_set(), state_dir=str(tmp_path / "two"))
    assert _names(path) == {"A", "B"}


def test_a_storage_without_such_locks_is_written_as_before(path, tmp_path, monkeypatch, caplog):
    fcntl = pytest.importorskip("fcntl")
    real, own = fcntl.flock, [os.stat(os.path.join(path, "obs", n)) for n in os.listdir(os.path.join(path, "obs")) if n in ("zarr.json", ".zgroup")]

    def flock(fd, how):
        if any(os.path.samestat(os.fstat(fd), one) for one in own):
            raise OSError(errno.ENOLCK, "no locks")
        return real(fd, how)
    monkeypatch.setattr(fcntl, "flock", flock)
    ps.save_set(path, "B", sample_set(), state_dir=str(tmp_path / "state"))
    ps.save_set(path, "C", sample_set(), state_dir=str(tmp_path / "state"))
    assert _names(path) == {"A", "B", "C"} and caplog.text.count("cannot be locked") == 1
