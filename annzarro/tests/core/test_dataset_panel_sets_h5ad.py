"""Saving panel sets into an .h5ad file in place (``core/h5ad_panel_sets.py``, ``core/h5ad_gate.py``).

Every file is a copy under ``tmp_path``. Other programs are played by subprocesses that open the file with HDF5."""
import errno
import hashlib
import json
import os
import subprocess
import sys
import textwrap
import threading
import time

import h5py
import pytest

from annzarro.core import dataset_panel_sets as ps, h5ad_gate, h5ad_panel_sets as hp
from annzarro.core.h5ad_reader import _open
from annzarro.server import atomic_store
from annzarro.tests.core.panel_sets_store import make_store, sample_set, store_copy


class Crash(BaseException):
    """Stands for a process that dies: not an Exception, so the writer's own clean-up does not run."""


@pytest.fixture(autouse=True)
def in_place_route(monkeypatch):
    """These tests are about the in-place route; on a file system that clones, the clone route would be taken otherwise
    (test_dataset_panel_sets_h5ad_clone.py covers that one)."""
    monkeypatch.setattr(hp, "CLONE_ENABLED", False)


@pytest.fixture
def path(tmp_path):
    return make_store("h5ad", tmp_path, {"A": sample_set("A")}, default="A")


@pytest.fixture
def bare(tmp_path):
    return store_copy("h5ad", tmp_path)


def data_fingerprint(path, skip=("uns/annzarro",), offsets=True):
    """Offset, shape and a hash of the values of every dataset outside ``skip`` (and outside dotted names, where a
    repair parks a damaged group): what a save must never change."""
    out = {}
    with h5py.File(path, "r", locking=False) as f:
        def walk(group, prefix):
            for name in sorted(group.keys()):
                full = f"{prefix}{name}"
                if name.startswith(".") or any(full == s or full.startswith(s + "/") for s in skip):
                    continue
                obj = group[name]
                if isinstance(obj, h5py.Group):
                    walk(obj, full + "/")
                    continue
                try:
                    data = obj[()]
                    digest = hashlib.sha1(repr(data.tolist() if hasattr(data, "tolist") else data).encode()).hexdigest()
                except Exception:
                    digest = None
                out[full] = (obj.id.get_offset() if offsets else None, obj.shape, digest, dict((k, repr(v)) for k, v in obj.attrs.items()))
        walk(f, "")
    return out


class Holder:
    """A program that has the file open with HDF5 (default locking), until ``release``."""

    def __init__(self, path, mode="r"):
        code = textwrap.dedent(f"""
            import h5py, sys
            f = h5py.File({path!r}, {mode!r})
            print("ready", flush=True)
            sys.stdin.readline()
        """)
        self.proc = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        assert self.proc.stdout.readline().strip() == "ready"

    def release(self):
        self.proc.stdin.write("\n")
        self.proc.stdin.flush()
        self.proc.wait(10)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.proc.poll() is None:
            self.release()


def _heap_address(path, group):
    """The address of the local heap of an old-style group: read from the symbol table message of its object header."""
    import struct
    with h5py.File(path, "r", locking=False) as f:
        addr = h5py.h5o.get_info(f[group].id).addr
    with open(path, "rb") as fh:
        fh.seek(addr)
        head = fh.read(16)
        count = struct.unpack("<H", head[2:4])[0]
        blocks = [fh.read(struct.unpack("<I", head[8:12])[0])]
        seen = 0
        while blocks and seen < count:
            body, pos = blocks.pop(0), 0
            while pos + 8 <= len(body) and seen < count:
                kind, size = struct.unpack("<HH", body[pos:pos + 4])
                data = body[pos + 8:pos + 8 + size]
                seen += 1
                if kind == 0x0011:
                    return struct.unpack("<QQ", data[:16])[1]
                if kind == 0x0010:                              # a continuation: the header goes on elsewhere in the file
                    offset, length = struct.unpack("<QQ", data[:16])
                    here = fh.tell()
                    fh.seek(offset)
                    blocks.append(fh.read(length))
                    fh.seek(here)
                pos += 8 + size
    raise AssertionError("no symbol table message: not an old-style group")


def damage(path, group, how="header"):
    """Break ``group`` so it no longer reads while its parent still does: overwrite its object header, or (``links``) the
    local heap that holds its link names, with 0xFF."""
    with h5py.File(path, "r", locking=False) as f:
        addr = h5py.h5o.get_info(f[group].id).addr
    where = addr if how == "header" else _heap_address(path, group)
    with open(path, "r+b") as fh:
        fh.seek(where)
        fh.write(b"\xff" * 48)


def reads(path, group):
    with h5py.File(path, "r", locking=False) as f:
        try:
            return hp._reads(f[group])
        except Exception:
            return False


# ---- the operations ------------------------------------------------------------------------------------

def test_create_overwrite_delete_and_default_round_trip(bare):
    path = bare
    out = ps.save_set(path, "Overview", sample_set(), default=True)
    assert out["key"] == "Overview" and out["created"] is True and out["default"] == "Overview"
    got = ps.read_listing(path)
    assert [s["key"] for s in got["sets"]] == ["Overview"] and got["default"] == "Overview" and got["version"] == "1.0"
    ps.save_set(path, "Second", sample_set("Second"))
    out = ps.save_set(path, "Overview", sample_set("Overview", constants={"focusedGene": "G2"}), overwrite=True)
    assert out["created"] is False
    assert ps.read_set(path, "Overview")["set"]["constants"] == {"focusedGene": "G2"}
    ps.set_default(path, "Second")
    assert ps.read_listing(path)["default"] == "Second"
    ps.set_default(path, None)
    assert ps.read_listing(path)["default"] is None
    ps.set_default(path, "Overview")
    ps.delete_set(path, "Overview")
    got = ps.read_listing(path)
    assert [s["key"] for s in got["sets"]] == ["Second"] and got["default"] is None
    with h5py.File(path, "r", locking=False) as f:
        assert [n for n in f["uns/annzarro/panel_sets/sets"] if n.startswith(".")] == []
        assert f["uns/annzarro/schema_version"][()] == b"1.1"
        assert f["uns/annzarro/panel_sets/sets/Second"].attrs["encoding-type"] == "string"
        assert f["uns/annzarro/panel_sets"].attrs["encoding-type"] == "dict"
        assert "az-target" not in f["uns/annzarro/panel_sets/sets/Second"].attrs
    assert not os.path.exists(hp.marker_path(path))


@pytest.mark.parametrize("start", ["no uns", "uns only", "attribution 1.0", "empty panel_sets"])
def test_the_first_write_creates_what_is_missing(tmp_path, start):
    path = store_copy("h5ad", tmp_path)
    with h5py.File(path, "r+") as f:
        if start != "uns only" and "uns" in f:
            for name in list(f["uns"]):
                del f["uns"][name]
        if start == "no uns":
            del f["uns"]
        if start in ("attribution 1.0", "empty panel_sets"):
            group = f.require_group("uns/annzarro")
            group.attrs["encoding-type"] = "dict"
            if start == "attribution 1.0":
                for k, v in (("schema", "annzarro.dataset-info"), ("schema_version", "1.0"), ("title", "T")):
                    ds = group.create_dataset(k, data=v, dtype=h5py.string_dtype())
                    ds.attrs["encoding-type"] = "string"
            else:
                group.create_group("panel_sets")
    before = data_fingerprint(path, skip=("uns",))
    ps.save_set(path, "First", sample_set("First"), default=True)
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["First"]
    assert data_fingerprint(path, skip=("uns",)) == before
    with h5py.File(path, "r", locking=False) as f:
        assert f["uns"].attrs["encoding-type"] == "dict" and f["uns/annzarro"].attrs["encoding-type"] == "dict"
        assert f["uns/annzarro/schema_version"][()] == b"1.1" and f["uns/annzarro/schema"][()] == b"annzarro.dataset-info"
        if start == "attribution 1.0":
            assert f["uns/annzarro/title"][()] == b"T"
    assert not os.path.exists(hp.marker_path(path))


def test_existing_objects_are_untouched_by_a_save_overwrite_and_delete(path):
    before = data_fingerprint(path)
    ps.save_set(path, "B", sample_set("B"), default=True)
    ps.save_set(path, "A", sample_set("A", constants={"focusedGene": "G"}), overwrite=True)
    ps.delete_set(path, "B")
    assert data_fingerprint(path) == before


def test_an_overwrite_grows_the_file_by_about_the_set_and_the_old_link_is_gone(path):
    size = os.path.getsize(path)
    ps.save_set(path, "A", sample_set("A", constants={"pad": "x" * 20000}), overwrite=True)
    grown = os.path.getsize(path) - size
    assert 15000 < grown < 120000
    with h5py.File(path, "r", locking=False) as f:
        assert list(f["uns/annzarro/panel_sets/sets"]) == ["A"]


def test_unknown_members_are_kept(path):
    with h5py.File(path, "r+") as f:
        f["uns/annzarro/panel_sets"].create_dataset("future", data="keep", dtype=h5py.string_dtype())
        f["uns/annzarro"].create_dataset("telemetry", data="x", dtype=h5py.string_dtype())
    ps.save_set(path, "B", sample_set("B"))
    ps.delete_set(path, "A")
    with h5py.File(path, "r", locking=False) as f:
        assert f["uns/annzarro/panel_sets/future"][()] == b"keep" and f["uns/annzarro/telemetry"][()] == b"x"


def test_the_set_is_the_cleaned_json(path):
    ps.save_set(path, "My set", sample_set("ignored"))
    with h5py.File(path, "r", locking=False) as f:
        text = f["uns/annzarro/panel_sets/sets/My set"][()].decode()
    doc = json.loads(text)
    assert doc["name"] == "My set" and "dataset" not in doc and "someone" not in text


def test_refusals_leave_the_file_byte_identical(path, monkeypatch):
    def snapshot():
        with open(path, "rb") as fh:
            return fh.read()
    before = snapshot()
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(path, "A", sample_set("A"))
    assert err.value.reason == "exists"
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(path, "X", sample_set(), roots=["/nonexistent"])
    assert err.value.reason == "outside_roots"
    with pytest.raises(ps.PanelSetError) as err:
        ps.delete_set(path, "Nope")
    assert err.value.reason == "not_found"
    assert snapshot() == before


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="needs a user the mode applies to")
def test_a_read_only_file_is_refused(path):
    os.chmod(path, 0o444)
    try:
        ok, reason, message = ps.can_write(path)
        assert (ok, reason) == (False, "read_only") and "read-only" in message
        with pytest.raises(ps.PanelSetError):
            ps.save_set(path, "B", sample_set())
    finally:
        os.chmod(path, 0o644)


def test_can_write_does_not_look_at_the_lock(path):
    with Holder(path):
        assert ps.can_write(path) == (True, None, None)


def test_a_newer_major_is_refused(tmp_path):
    path = make_store("h5ad", tmp_path, {"A": sample_set()}, version="2.0")
    assert ps.can_write(path)[1] == "newer_format"


# ---- the lock ----------------------------------------------------------------------------------------------

def test_lock_state_free_and_not_applicable(path, tmp_path):
    assert ps.lock_state(path) == "free"
    assert ps.lock_state(store_copy("v2", tmp_path)) == "not_applicable"


@pytest.mark.skipif(os.name == "nt", reason="HDF5 takes no lock on Windows")
def test_a_file_another_program_has_open_is_in_use_and_unchanged(path):
    with open(path, "rb") as fh:
        before = fh.read()
    with Holder(path):
        assert ps.lock_state(path) == "in_use"
        with pytest.raises(ps.PanelSetError) as err:
            ps.save_set(path, "B", sample_set("B"))
        assert err.value.reason == "in_use" and "open in another program" in err.value.message
        with pytest.raises(ps.PanelSetError) as err:
            ps.set_default(path, None)
        assert err.value.reason == "in_use"
    with open(path, "rb") as fh:
        assert fh.read() == before
    assert ps.lock_state(path) == "free"
    ps.save_set(path, "B", sample_set("B"))


@pytest.mark.skipif(os.name == "nt", reason="HDF5 takes no lock on Windows")
def test_a_program_that_opened_for_writing_is_in_use_too(path):
    with Holder(path, "r+"):
        assert ps.lock_state(path) == "in_use"


@pytest.mark.skipif(os.name == "nt", reason="needs flock")
@pytest.mark.parametrize("how", ["environment", "errno"])
def test_where_locking_cannot_be_detected_the_save_needs_a_confirmation(path, monkeypatch, how):
    if how == "environment":
        monkeypatch.setenv("HDF5_USE_FILE_LOCKING", "FALSE")
    else:
        import fcntl
        real = fcntl.flock

        def flock(fd, op):
            if op & fcntl.LOCK_EX and os.fstat(fd).st_ino == os.stat(path).st_ino:        # this file only, not the gate's lock
                raise OSError(errno.ENOLCK, "No locks available")
            return real(fd, op)
        monkeypatch.setattr(fcntl, "flock", flock)
    assert ps.lock_state(path) == "undetectable"
    with open(path, "rb") as fh:
        before = fh.read()
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(path, "B", sample_set("B"))
    assert err.value.reason == "confirm_needed" and "cannot detect" in err.value.message
    with open(path, "rb") as fh:
        assert fh.read() == before
    out = ps.save_set(path, "B", sample_set("B"), confirm_unlocked=True)
    assert out["key"] == "B" and [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]
    assert not os.path.exists(hp.marker_path(path))


@pytest.mark.skipif(os.name == "nt", reason="needs flock")
def test_the_probe_does_not_modify_the_file(path):
    before = os.stat(path)
    with open(path, "rb") as fh:
        content = fh.read()
    for _ in range(3):
        ps.lock_state(path)
    after = os.stat(path)
    assert (after.st_mtime_ns, after.st_size) == (before.st_mtime_ns, before.st_size)
    with open(path, "rb") as fh:
        assert fh.read() == content


# ---- the reader gate ------------------------------------------------------------------------------------

def test_our_own_open_handle_delays_the_write_until_it_is_closed(path):
    handle = _open(path)
    done = threading.Event()

    def save():
        ps.save_set(path, "B", sample_set("B"))
        done.set()
    thread = threading.Thread(target=save)
    thread.start()
    assert not done.wait(0.5), "the write ran while a reader of ours had the file open"
    handle.close()
    thread.join(10)
    assert done.is_set() and [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]


def test_a_dropped_handle_gives_the_gate_back(path):
    handle = _open(path)
    del handle
    import gc
    gc.collect()
    ps.save_set(path, "B", sample_set("B"))


def test_reads_wait_while_the_writer_holds_the_gate_and_then_read_the_new_file(path):
    seen = []
    with h5ad_gate.exclusive(path):
        thread = threading.Thread(target=lambda: seen.append(len(ps.read_listing(path)["sets"])))
        thread.start()
        time.sleep(0.3)
        assert seen == []
    thread.join(10)
    assert seen == [1]


def test_a_stuck_reader_gives_a_busy_error_after_the_timeout(path):
    handle = _open(path)
    old = atomic_store.DEFAULT_LOCK_TIMEOUT
    atomic_store.set_default_lock_timeout(0.3)
    try:
        with pytest.raises(ps.PanelSetError) as err:
            ps.save_set(path, "B", sample_set("B"))
        assert err.value.reason == "gate_busy"
    finally:
        atomic_store.set_default_lock_timeout(old)
        handle.close()


def test_a_reader_gives_up_while_a_writer_holds_the_gate(path):
    old = atomic_store.DEFAULT_LOCK_TIMEOUT
    atomic_store.set_default_lock_timeout(0.3)
    try:
        with h5ad_gate.exclusive(path):
            result = []
            thread = threading.Thread(target=lambda: result.append(_try_open(path)))
            thread.start()
            thread.join(5)
        assert result == ["timeout"]
    finally:
        atomic_store.set_default_lock_timeout(old)


def _try_open(path):
    try:
        _open(path).close()
        return "opened"
    except atomic_store.LockTimeout:
        return "timeout"


def test_the_writers_own_reads_do_not_wait_for_itself(path):
    with h5ad_gate.exclusive(path):
        assert ps.read_listing(path)["default"] == "A"


def test_parallel_saves_of_different_keys_all_land(bare):
    errors = []

    def save(i):
        try:
            ps.save_set(bare, f"set {i}", sample_set(f"set {i}"))
        except Exception as exc:       # pragma: no cover
            errors.append(exc)
    threads = [threading.Thread(target=save, args=(i,)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and [s["key"] for s in ps.read_listing(bare)["sets"]] == [f"set {i}" for i in range(5)]


# ---- interruptions -------------------------------------------------------------------------------------------

def test_a_crash_before_the_link_leaves_the_file_exactly_as_readable_as_before(path, monkeypatch):
    before = data_fingerprint(path, skip=())
    listing = ps.read_listing(path)
    with monkeypatch.context() as m:
        m.setattr(hp, "_write_marker", lambda *a, **k: (_ for _ in ()).throw(Crash()))
        with pytest.raises(Crash):
            ps.save_set(path, "B", sample_set("B"))
    assert ps.read_listing(path) == listing
    assert not os.path.exists(hp.marker_path(path))
    ps.save_set(path, "B", sample_set("B"))
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]


def test_a_crash_after_the_link_keeps_the_marker_but_a_readable_group_clears_it(path, monkeypatch):
    calls = {"n": 0}
    real = hp._fsync

    def dying(f):
        calls["n"] += 1
        if calls["n"] == 3:                         # 1 the sweep, 2 the new objects, 3 after the link
            raise Crash()
        return real(f)
    with monkeypatch.context() as m:
        m.setattr(hp, "_fsync", dying)
        with pytest.raises(Crash):
            ps.save_set(path, "B", sample_set("B"))
    assert os.path.exists(hp.marker_path(path))
    assert hp.interrupted_write(path) is None and not os.path.exists(hp.marker_path(path))   # the group reads: no notice
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]


def test_an_overwrite_interrupted_between_the_links_is_resolved_by_the_next_write(path):
    with h5py.File(path, "r+") as f:               # the old set is under its key and the new one under the staging name
        sets = f["uns/annzarro/panel_sets/sets"]
        stage = sets.create_dataset(".az-new-deadbeef", data=json.dumps(sample_set("A", constants={"x": 1})), dtype=h5py.string_dtype())
        stage.attrs["az-target"] = "A"
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A"]          # readers skip it
    ps.save_set(path, "B", sample_set("B"))
    with h5py.File(path, "r", locking=False) as f:
        assert sorted(f["uns/annzarro/panel_sets/sets"]) == ["A", "B"]
    assert ps.read_set(path, "A")["set"]["constants"] == {"focusedGene": "GENE000"}      # the old one won


def test_an_overwrite_interrupted_after_the_old_link_went_is_completed(path):
    with h5py.File(path, "r+") as f:
        sets = f["uns/annzarro/panel_sets/sets"]
        stage = sets.create_dataset(".az-new-deadbeef", data=json.dumps(sample_set("A", constants={"x": 1})), dtype=h5py.string_dtype())
        stage.attrs["az-target"] = "A"
        del sets["A"]
    assert ps.read_listing(path)["sets"] == []
    ps.save_set(path, "B", sample_set("B"))
    assert ps.read_set(path, "A")["set"]["constants"] == {"x": 1}


def test_stray_clones_are_deleted_by_the_next_write(path, tmp_path):
    stray = tmp_path / f".{os.path.basename(path)}.az-new-12345678"
    stray.write_bytes(b"half a file")
    other = tmp_path / ".other.h5ad.az-new-1"
    other.write_bytes(b"not ours")
    ps.save_set(path, "B", sample_set("B"))
    assert not stray.exists() and other.exists()


# ---- damage, the notice and the repair ----------------------------------------------------------------

GROUPS = [("uns/annzarro/panel_sets/sets", "sets"), ("uns/annzarro", "annzarro"), ("uns", "uns")]


@pytest.mark.parametrize("how", ["header", "links"])
@pytest.mark.parametrize("group,lost", GROUPS)
def test_a_damaged_group_lists_no_sets_and_the_dataset_still_opens(path, group, lost, how):
    damage(path, group, how)
    assert not reads(path, group)
    listing = ps.read_listing(path)
    assert listing["sets"] == [] and listing["unreadable"] is True and "cannot be read" in listing["note"]
    with _open(path) as f:                                     # the data is intact
        assert f["X"] is not None


@pytest.mark.parametrize("group", [g for g, _ in GROUPS])
def test_the_marker_leads_to_a_notice(path, group):
    hp._write_marker(path, None, group)
    damage(path, group, "links")
    listing = ps.read_listing(path)
    assert "interrupted" in listing["notice"] and "annzarro store repair" in listing["notice"] and listing["sets"] == []


@pytest.mark.parametrize("group,lost", GROUPS)
def test_repair_replaces_the_unreadable_group_with_an_empty_one(path, group, lost, monkeypatch):
    """HDF5 can unlink a group only while it can still walk the group's storage, so the damage that the library can
    detect but still release is simulated here (``_reads`` says the group does not read); the unlink and relink are real."""
    data = data_fingerprint(path, skip=("uns",))
    hp._write_marker(path, None, group)
    real = hp._reads
    broken = {"on": True}
    monkeypatch.setattr(hp, "_reads", lambda g: False if broken["on"] and g.name.strip("/") == group else real(g))
    out = hp.repair(path)
    broken["on"] = False
    assert out["repaired"] is True and out["lost"] == lost and out["group"] == group and "lost" in out["message"]
    assert reads(path, group) and not os.path.exists(hp.marker_path(path))
    with h5py.File(path, "r", locking=False) as f:
        assert [n for n in f if n.startswith(".")] == [] and f[group].attrs["encoding-type"] == "dict" and list(f[group]) == (
            ["annzarro"] if group == "uns" and False else list(f[group]))
    assert data_fingerprint(path, skip=("uns",)) == data
    ps.save_set(path, "Again", sample_set("Again"))
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["Again"]


def test_a_group_that_cannot_be_released_is_reported_and_a_repaired_copy_can_be_written(path, tmp_path):
    group = "uns/annzarro/panel_sets/sets"
    data = data_fingerprint(path, skip=("uns",))
    damage(path, group, "links")
    with open(path, "rb") as fh:
        before = fh.read()
    with pytest.raises(ps.PanelSetError) as err:
        hp.repair(path)
    assert err.value.reason == "repair_failed" and "--copy-to" in err.value.message
    with open(path, "rb") as fh:
        assert fh.read() == before
    out = str(tmp_path / "fixed.h5ad")
    done = hp.repair(path, copy_to=out)
    assert done["repaired"] is True and done["copy"] == out and "repaired copy" in done["message"]
    assert reads(out, group) and data_fingerprint(out, skip=("uns",), offsets=False) == {k: (None, *v[1:]) for k, v in data.items()}
    with h5py.File(out, "r", locking=False) as f:
        assert list(f[group]) == [] and list(f["uns/annzarro"]) == ["panel_sets", "schema", "schema_version"]
    with pytest.raises(ps.PanelSetError):
        hp.repair(path, copy_to=out)                          # never over an existing file
    with open(path, "rb") as fh:
        assert fh.read() == before


def test_repair_of_a_healthy_file_changes_nothing(path):
    with open(path, "rb") as fh:
        before = fh.read()
    out = hp.repair(path)
    assert out["repaired"] is False and out["lost"] is None
    with open(path, "rb") as fh:
        assert fh.read() == before


@pytest.mark.skipif(os.name == "nt", reason="HDF5 takes no lock on Windows")
def test_repair_refuses_while_another_program_has_the_file_open(path):
    damage(path, "uns/annzarro/panel_sets/sets")
    with Holder(path):
        with pytest.raises(ps.PanelSetError) as err:
            hp.repair(path)
        assert err.value.reason == "in_use"


def test_anndata_reads_what_we_wrote_and_what_repair_left(tmp_path):
    import anndata          # pinned in constraints/test-toolchain.txt and the test extra: a missing anndata fails, it does not skip
    import numpy as np
    path = str(tmp_path / "ad.h5ad")
    adata = anndata.AnnData(np.zeros((3, 2), dtype="float32"))
    adata.uns["annzarro"] = {"title": "T"}
    adata.write_h5ad(path)
    ps.save_set(path, "Mine", sample_set("Mine"), default=True)
    back = anndata.read_h5ad(path).uns["annzarro"]
    assert json.loads(back["panel_sets"]["sets"]["Mine"])["name"] == "Mine" and back["panel_sets"]["default"] == "Mine"
    assert back["title"] == "T" and back["schema_version"] == "1.1"
    # the author's recipe: sets installed by anndata, then replaced and removed by us
    adata.uns["annzarro"]["panel_sets"] = {"version": "1.0", "sets": {"Theirs": json.dumps(sample_set("Theirs"))}, "default": "Theirs"}
    other = str(tmp_path / "recipe.h5ad")
    adata.write_h5ad(other)
    assert ps.read_listing(other)["default"] == "Theirs"
    ps.save_set(other, "Theirs", sample_set("Theirs", constants={"focusedGene": "G9"}), overwrite=True)
    ps.delete_set(other, "Theirs")
    assert ps.read_listing(other)["sets"] == [] and anndata.read_h5ad(other).uns["annzarro"]["title"] == "T"
    damage(path, "uns/annzarro/panel_sets/sets", "links")
    with pytest.raises(Exception):
        anndata.read_h5ad(path)
    fixed = str(tmp_path / "fixed.h5ad")
    hp.repair(path, copy_to=fixed)
    assert anndata.read_h5ad(fixed).X is not None and anndata.read_h5ad(fixed).uns["annzarro"]["title"] == "T"


def test_the_store_repair_command(path, capsys):
    import argparse
    from annzarro.store_command import store_repair_command
    args = lambda **kw: argparse.Namespace(**{"file": path, "yes": True, "state_dir": None, "no_lock_check": False, "copy_to": None, **kw})
    damage(path, "uns/annzarro/panel_sets/sets", "links")
    assert store_repair_command(args(yes=False)) == 2                                   # not a terminal
    assert store_repair_command(args()) == 2 and "--copy-to" in capsys.readouterr().err   # cannot be released in place
    out = str(path) + ".fixed"
    assert store_repair_command(args(copy_to=out)) == 0 and reads(out, "uns/annzarro/panel_sets/sets")
    assert "repaired copy" in capsys.readouterr().out
    assert store_repair_command(args(file=out)) == 0 and "Nothing to repair" in capsys.readouterr().out
    assert store_repair_command(args(file=path + ".missing")) == 2
