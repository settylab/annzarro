"""The stale "open for writing" mark of an .h5ad file: detection, the open message, holder names, clearing and undoing it
(``core/h5ad_write_flag.py``, ``annzarro store repair --clear-write-flag``). Files flagged by a really killed writer."""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import textwrap
import time

import h5py
import pytest

from annzarro.core import dataset_panel_sets as ps, h5ad_panel_sets as hp, h5ad_write_flag as wf
from annzarro.core.h5ad_reader import _open
from annzarro.store_command import store_repair_command
from annzarro.tests.core.panel_sets_store import sample_set

posix_only = pytest.mark.skipif(os.name == "nt", reason="needs flock and signals")


def make_file(path, libver="latest"):
    with h5py.File(path, "w", libver=libver) as f:
        f.create_dataset("X", data=[[1.0, 2.0], [3.0, 4.0]])
        obs = f.create_group("obs")
        obs.create_dataset("_index", data=["a", "b"], dtype=h5py.string_dtype())
        uns = f.create_group("uns")
        uns.attrs["encoding-type"] = "dict"
        uns.create_dataset("note", data="hello", dtype=h5py.string_dtype())
    return str(path)


def writer(path, mode="r+"):
    code = textwrap.dedent(f"""
        import h5py, sys, time
        f = h5py.File({str(path)!r}, {mode!r}, libver="latest")
        f["X"][0, 0] = 5.0
        f.flush()
        print("ready", flush=True)
        time.sleep(120)
    """)
    proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "ready"
    return proc


@pytest.fixture
def clean(tmp_path):
    return make_file(tmp_path / "clean.h5ad")


@pytest.fixture
def flagged(tmp_path):
    """A file whose writer was killed (SIGKILL) while it had the file open for writing."""
    path = make_file(tmp_path / "flagged.h5ad")
    proc = writer(path)
    proc.send_signal(signal.SIGKILL)
    proc.wait()
    return path


def raw(path):
    with open(path, "rb") as fh:
        return fh.read()


# ---- the checksum and the superblock --------------------------------------------------------------------

def test_lookup3_matches_the_reference_vectors():
    text = b"Four score and seven years ago"
    assert wf.lookup3(text, 0) == 0x17770551 and wf.lookup3(text, 1) == 0xCD628161
    assert wf.lookup3(b"", 0) == 0xDEADBEEF


@pytest.mark.parametrize("libver", ["latest", "v110", "v112"])
def test_the_superblock_checksum_of_files_hdf5_wrote_is_reproduced(tmp_path, libver):
    path = make_file(tmp_path / f"{libver}.h5ad", libver=libver)
    sb = wf.read_superblock(path)
    if sb is None:
        pytest.skip(f"libver {libver} writes a version 0 or 1 superblock here")
    assert sb["version"] in (2, 3) and sb["checksum_ok"] and not sb["marked"]


def test_older_superblocks_carry_no_flag(tmp_path):
    path = make_file(tmp_path / "old.h5ad", libver="earliest")
    assert wf.read_superblock(path) is None and not wf.write_flag_set(path)


def test_a_user_block_before_the_superblock_is_found(tmp_path):
    path = make_file(tmp_path / "ub.h5ad")
    data = raw(path)
    padded = tmp_path / "ub2.h5ad"
    padded.write_bytes(b"\x00" * 512 + data)             # offsets in the file are relative to the base address, so only the lookup is tested
    sb = wf.read_superblock(str(padded))
    assert sb["offset"] == 512 and sb["version"] in (2, 3)


@posix_only
def test_a_killed_writer_leaves_the_mark(flagged):
    sb = wf.read_superblock(flagged)
    assert sb["marked"] and sb["checksum_ok"]
    with pytest.raises(OSError, match="already open for write"):
        h5py.File(flagged, "r")


@posix_only
def test_the_open_message_names_the_mark_and_the_command(flagged):
    with pytest.raises(wf.StaleWriteFlagError) as err:
        _open(flagged)
    message = str(err.value)
    assert "marked as open for writing" in message and "annzarro store repair --clear-write-flag flagged.h5ad" in message
    assert os.path.dirname(flagged) not in message
    assert isinstance(err.value, OSError)


@posix_only
def test_an_open_failure_that_is_not_the_mark_keeps_its_own_message(tmp_path):
    bad = tmp_path / "bad.h5ad"
    bad.write_bytes(b"not an hdf5 file")
    with pytest.raises(OSError) as err:
        _open(str(bad))
    assert not isinstance(err.value, wf.StaleWriteFlagError)


@posix_only
def test_the_probe_reports_the_mark_and_a_save_is_refused_with_the_reason(flagged):
    info = hp.lock_info(flagged)
    assert info == {"lock": "free", "stale_write_flag": True, "holders": None}
    before = raw(flagged)
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(flagged, "A", sample_set())
    assert err.value.reason == "stale_write_flag" and "marked as open for writing" in err.value.message
    assert raw(flagged) == before


@posix_only
def test_a_live_writer_is_in_use_not_stale(tmp_path):
    path = make_file(tmp_path / "live.h5ad")
    proc = writer(path)
    try:
        info = hp.lock_info(path)
        assert info["lock"] == "in_use" and info["stale_write_flag"] is False
        before = raw(path)
        with pytest.raises(ps.PanelSetError) as err:
            wf.clear_write_flag(path)
        assert err.value.reason == "in_use"
        assert raw(path) == before
    finally:
        proc.kill()
        proc.wait()


# ---- who has the file open ----------------------------------------------------------------------------------

@pytest.fixture
def patient_lsof(monkeypatch):
    """``lsof`` gets a minute to answer, not the second ``holders()`` gives it. On a busy machine it can need longer than that second;
    ``holders()`` then returns None, the same as for a file nobody has open."""
    run = subprocess.run

    def run_patiently(command, **kwargs):
        if command[0] == "lsof":
            kwargs["timeout"] = 60
        return run(command, **kwargs)
    monkeypatch.setattr(wf.subprocess, "run", run_patiently)


def test_holders_are_for_the_desktop_app_only(tmp_path, monkeypatch):
    path = make_file(tmp_path / "h.h5ad")
    monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)
    assert wf.holders(path) is None


@posix_only
@pytest.mark.skipif(shutil.which("lsof") is None and not os.path.isdir("/proc"), reason="needs lsof or /proc")
def test_holders_name_the_program_that_has_the_file_open(tmp_path, monkeypatch, patient_lsof):
    path = make_file(tmp_path / "h.h5ad")
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    proc = writer(path)
    try:
        found = wf.holders(path)
        assert found and any(h["pid"] == proc.pid and h["name"] for h in found)
        assert all(h["pid"] != os.getpid() for h in found)
        assert hp.lock_info(path)["holders"]
        with pytest.raises(ps.PanelSetError) as err:
            wf.clear_write_flag(path)
        assert any(h["pid"] == proc.pid for h in err.value.extra["holders"])
    finally:
        proc.kill()
        proc.wait()
    assert wf.holders(path) is None


@posix_only
def test_this_servers_own_handle_is_not_a_holder(tmp_path, monkeypatch, patient_lsof):
    path = make_file(tmp_path / "h.h5ad")
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    with _open(path):
        assert wf.holders(path) is None


# ---- clearing ---------------------------------------------------------------------------------------------------

@posix_only
def test_clearing_rewrites_five_bytes_and_the_file_opens(flagged, tmp_path):
    before = raw(flagged)
    out = wf.clear_write_flag(flagged, state_dir=str(tmp_path / "state"))
    after = raw(flagged)
    assert out["status"] == "cleared" and out["reads"] is True and out["error"] is None
    sb = wf.read_superblock(flagged)
    assert not sb["marked"] and sb["checksum_ok"]
    changed = [i for i in range(len(before)) if before[i] != after[i]]
    assert len(before) == len(after) and sb["flag_at"] in changed and set(changed) <= {sb["flag_at"], *range(sb["checksum_at"], sb["checksum_at"] + 4)}
    assert out["old"] == (before[sb["flag_at"]:sb["flag_at"] + 1] + before[sb["checksum_at"]:sb["checksum_at"] + 4]).hex() and len(out["new"]) == 10
    with _open(flagged) as f:                                  # the data is as the killed writer left it
        assert f["X"][0, 0] in (1.0, 5.0)            # whatever the killed writer had flushed
        assert f["uns/note"][()] == b"hello"


@posix_only
@pytest.mark.skipif(shutil.which("h5clear") is None, reason="h5clear is not installed")
def test_the_bytes_are_those_h5clear_writes(flagged, tmp_path):
    twin = tmp_path / "twin.h5ad"
    shutil.copy(flagged, twin)
    subprocess.run(["h5clear", "-s", str(twin)], check=True)
    wf.clear_write_flag(flagged)
    assert raw(flagged) == raw(twin)


@posix_only
def test_the_undo_record_is_written_and_undo_puts_the_old_bytes_back(flagged, tmp_path):
    state = str(tmp_path / "state")
    before = raw(flagged)
    out = wf.clear_write_flag(flagged, state_dir=state)
    record = wf.undo_path(flagged, state)
    import json
    saved = json.load(open(record))
    assert saved["path"] == os.path.realpath(flagged) and saved["old"] == out["old"] and saved["new"] == out["new"]
    assert saved["offset"] == 0 and saved["cleared_at"] > 0 and "annzarro" in saved
    done = wf.restore_write_flag(flagged, state_dir=state)
    assert done["status"] == "restored" and raw(flagged) == before and not os.path.exists(record)
    assert wf.write_flag_set(flagged)
    wf.clear_write_flag(flagged, state_dir=state)                        # and it can be cleared again
    assert not wf.write_flag_set(flagged)


@posix_only
def test_undo_refuses_when_the_file_changed_since(flagged, tmp_path):
    state = str(tmp_path / "state")
    wf.clear_write_flag(flagged, state_dir=state)
    with h5py.File(flagged, "r+", libver="latest") as f:                 # a program rewrote the superblock since
        f["X"][0, 0] = 9.0
    sb = wf.read_superblock(flagged)
    if sb["marked"]:
        pytest.skip("this HDF5 leaves the flag set after a normal close")
    with open(flagged, "r+b") as fh:                                    # make the five bytes differ from the record's
        fh.seek(sb["flag_at"])
        fh.write(bytes([0x02]))
    with pytest.raises(ps.PanelSetError) as err:
        wf.restore_write_flag(flagged, state_dir=state)
    assert err.value.reason == "changed_since" and "changed since the mark was cleared" in err.value.message


@posix_only
def test_undo_without_a_record_or_for_a_mark_that_was_never_cleared(flagged, tmp_path, monkeypatch):
    state = str(tmp_path / "state")
    with pytest.raises(ps.PanelSetError) as err:
        wf.restore_write_flag(flagged, state_dir=state)
    assert err.value.reason == "no_record"

    class Crash(BaseException):
        pass
    monkeypatch.setattr(wf, "_write_bytes", lambda *a, **k: (_ for _ in ()).throw(Crash()))
    with pytest.raises(Crash):                                           # the record is written before the file is touched
        wf.clear_write_flag(flagged, state_dir=state)
    monkeypatch.undo()
    assert wf.write_flag_set(flagged) and os.path.exists(wf.undo_path(flagged, state))
    with pytest.raises(ps.PanelSetError) as err:
        wf.restore_write_flag(flagged, state_dir=state)
    assert err.value.reason == "not_cleared" and not os.path.exists(wf.undo_path(flagged, state))


@posix_only
def test_clearing_refuses_what_is_not_stale(clean, tmp_path):
    before = raw(clean)
    with pytest.raises(ps.PanelSetError) as err:
        wf.clear_write_flag(clean)
    assert err.value.reason == "not_flagged"
    old = make_file(tmp_path / "old.h5ad", libver="earliest")
    with pytest.raises(ps.PanelSetError) as err:
        wf.clear_write_flag(old)
    assert err.value.reason == "not_flagged"
    assert raw(clean) == before


@posix_only
def test_a_damaged_header_is_not_touched(flagged):
    sb = wf.read_superblock(flagged)
    with open(flagged, "r+b") as fh:
        fh.seek(sb["checksum_at"] - 3)                     # a byte of the root group address
        byte = fh.read(1)
        fh.seek(sb["checksum_at"] - 3)
        fh.write(bytes([byte[0] ^ 0x01]))
    before = raw(flagged)
    with pytest.raises(ps.PanelSetError) as err:
        wf.clear_write_flag(flagged)
    assert err.value.reason == "bad_checksum" and "header is damaged" in err.value.message
    assert raw(flagged) == before


@posix_only
def test_where_locking_cannot_be_detected_it_refuses_unless_told_not_to_check(flagged, monkeypatch):
    monkeypatch.setenv("HDF5_USE_FILE_LOCKING", "FALSE")
    before = raw(flagged)
    with pytest.raises(ps.PanelSetError) as err:
        wf.clear_write_flag(flagged)
    assert err.value.reason == "undetectable" and "cannot tell whether a program is still writing" in err.value.message
    assert raw(flagged) == before
    assert wf.clear_write_flag(flagged, no_lock_check=True)["status"] == "cleared"


@posix_only
def test_a_marker_whose_group_reads_is_dropped_after_clearing(flagged, tmp_path):
    state = str(tmp_path / "state")
    hp._write_marker(flagged, state, "uns")
    wf.clear_write_flag(flagged, state_dir=state)
    assert hp.interrupted_write(flagged, state) is None and not os.path.exists(hp.marker_path(flagged, state))


@posix_only
def test_old_undo_records_are_dropped_at_start(tmp_path):
    state = str(tmp_path / "state")
    directory = tmp_path / "state" / "write-flag-undo"
    directory.mkdir(parents=True)
    old, new = directory / "old.json", directory / "new.json"
    old.write_text("{}")
    new.write_text("{}")
    long_ago = time.time() - 100 * 86400
    os.utime(old, (long_ago, long_ago))
    assert wf.prune_undo_records(state) == 1 and not old.exists() and new.exists()
    assert wf.prune_undo_records(str(tmp_path / "nowhere")) == 0


# ---- the commands --------------------------------------------------------------------------------------------------

def args(path, **kw):
    return argparse.Namespace(**{"file": path, "yes": True, "state_dir": None, "no_lock_check": False, "copy_to": None,
                                 "clear_write_flag": False, "restore_write_flag": False, **kw})


@posix_only
def test_the_commands_clear_and_restore(flagged, capsys):
    before = raw(flagged)
    assert store_repair_command(args(flagged, clear_write_flag=True, yes=False)) == 2          # no terminal, no --yes
    assert "pass --yes" in capsys.readouterr().err and raw(flagged) == before
    assert store_repair_command(args(flagged, clear_write_flag=True)) == 0
    out = capsys.readouterr().out
    assert "Cleared" in out and "opens again" in out and not wf.write_flag_set(flagged)
    assert store_repair_command(args(flagged, clear_write_flag=True)) == 0 and "not marked" in capsys.readouterr().out
    assert store_repair_command(args(flagged, restore_write_flag=True)) == 0
    assert "put back" in capsys.readouterr().out and raw(flagged) == before
    assert store_repair_command(args(flagged, restore_write_flag=True)) == 2
    assert "no cleared mark" in capsys.readouterr().err.lower()
    assert store_repair_command(args(flagged, restore_write_flag=True, clear_write_flag=True)) == 2


@posix_only
def test_the_command_refuses_a_file_a_live_program_has_open(tmp_path, capsys):
    path = make_file(tmp_path / "live.h5ad")
    proc = writer(path)
    try:
        assert store_repair_command(args(path, clear_write_flag=True)) == 2
        assert "open in another program" in capsys.readouterr().err
    finally:
        proc.kill()
        proc.wait()


# ---- a real anndata opens the file after the mark is cleared ------------------------------------------------------

@posix_only
def test_anndata_opens_a_real_h5ad_after_its_write_mark_is_cleared(tmp_path):
    """The file make_file() builds is hand-made. Here the file is one anndata wrote (then rewritten with a version 3 superblock, which is
    what carries the mark): after a killed writer and `clear_write_flag`, anndata itself must read it, X, obs, var and uns intact."""
    import anndata          # pinned in constraints/test-toolchain.txt and the test extra: a missing anndata fails here, it does not skip
    import numpy as np
    import pandas as pd
    original = anndata.AnnData(np.arange(12, dtype="float32").reshape(4, 3),
                               obs=pd.DataFrame({"cell_type": pd.Categorical(["a", "b", "a", "b"]), "score": [0.5, 1.5, 2.5, 3.5]},
                                                index=[f"c{i}" for i in range(4)]),
                               var=pd.DataFrame(index=[f"g{i}" for i in range(3)]))
    original.uns["note"] = "hello"
    original.uns["annzarro"] = {"title": "T"}
    plain = str(tmp_path / "plain.h5ad")
    original.write_h5ad(plain)
    path = str(tmp_path / "latest.h5ad")
    with h5py.File(plain, "r") as src, h5py.File(path, "w", libver="latest") as dst:      # the same elements, in a file that has the mark
        for key, value in src.attrs.items():
            dst.attrs[key] = value
        for name in src:
            src.copy(src[name], dst, name=name)
    assert wf.read_superblock(path)["marked"] is False and wf.read_superblock(path)["flag_at"]
    proc = writer(path)                                   # opens for writing, changes X[0, 0], is killed
    proc.send_signal(signal.SIGKILL)
    proc.wait()
    assert wf.write_flag_set(path), "the killed writer left the mark"
    with pytest.raises(OSError):
        anndata.read_h5ad(path)                           # anndata refuses it too, as the issue reports
    out = wf.clear_write_flag(path, state_dir=str(tmp_path / "state"))
    assert out["status"] == "cleared"
    after = anndata.read_h5ad(path)                       # and opens now
    assert after.shape == original.shape
    assert after.obs.equals(original.obs) and after.var.equals(original.var)
    assert str(after.uns["note"]) == "hello" and after.uns["annzarro"]["title"] == "T"
    x = np.asarray(after.X)
    assert x[0, 0] in (0.0, 5.0) and np.array_equal(x.reshape(-1)[1:], np.asarray(original.X).reshape(-1)[1:])
