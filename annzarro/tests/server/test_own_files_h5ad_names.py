"""An .h5ad file whose names HDF5 reads in a way a reader of the names could miss: a long external-storage name, a prefix
variable read literally, no working directory, a pipe, a damaged linked file. Each test first proves that HDF5 reads the own
bytes (precondition), then that verify_h5 refuses (or, where nothing leads there, that the file opens)."""
import json
import os
import sys

import numpy as np
import pytest

from annzarro.core import store_confine
from annzarro.tests.server.test_own_files import MARKER, World, _h5ad, _own_h5, _own_of
from annzarro.tests.server.test_own_files_h5ad import _unchecked, _read_in_a_fresh_process, _secret_json, _vds, _verify


@pytest.fixture(autouse=True)
def _reset():
    yield
    store_confine.configure(True, None, follow_h5ad_external_files=True)


def _long(data, absolute):
    pad = "./" * 150                                            # h5py reads an external-storage name as its first 256 bytes
    return (str(data) + "/" if absolute else "") + pad + "../state/note.json"


@pytest.mark.parametrize("absolute", [True, False], ids=["absolute", "relative"])
def test_a_long_external_storage_name_is_read_cut_short(tmp_path, monkeypatch, absolute):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    note = _secret_json(state)
    size = note.stat().st_size
    monkeypatch.chdir(data)
    name = _long(data, absolute)
    assert len(name) > 256
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh.create_dataset("d", shape=(size,), dtype="u1", external=[(name.encode(), 0, size)])
    with h5py.File(top, "r") as fh:
        got = bytes(fh["d"][()])
        seen = fh["d"].id.get_create_plist().get_external(0)[0]
    assert MARKER.encode() in got, ("precondition: HDF5 reaches the own bytes", got[:60])
    assert len(seen) <= 256 and seen != name.encode(), "precondition: h5py gives the walk a name cut short"
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(store_confine.StoreEscapeError):
        _verify(top)


def test_route_long_external_storage_name(tmp_path, monkeypatch):
    import h5py
    world = World(tmp_path, monkeypatch, False, False)
    note = world.target("state")
    size = note.stat().st_size
    name = str(world.data) + "/" + "./" * 150 + os.path.relpath(note, world.data)
    path = world.data / "v.h5ad"
    _h5ad(path)
    with h5py.File(path, "a") as fh:
        fh.require_group("uns").create_dataset("z_evil", shape=(size,), dtype="u1", external=[(name.encode(), 0, size)])
    with h5py.File(path, "r") as fh:
        with _unchecked():
            assert MARKER.encode() in bytes(fh["uns/z_evil"][()]), "precondition: HDF5 reaches the own bytes"
    response = world.client.get("/api/v1/data/info", query_string={"dataset_path": str(path)})
    assert response.status_code >= 400, (response.status_code, response.get_data(as_text=True)[:200])


@pytest.mark.parametrize("case", ["link-origin-literal", "virtual-origin-literal", "storage-colon-literal",
                                  "storage-mid-origin-literal", "virtual-colon-literal"])
def test_a_prefix_variable_read_literally_by_hdf5(tmp_path, monkeypatch, case):
    import h5py
    data, state, other = tmp_path / "data", tmp_path / "state", tmp_path / "other"
    for folder in (data, state, other):
        folder.mkdir(parents=True, exist_ok=True)
    kind = case.split("-")[0]
    var = {"link": "HDF5_EXT_PREFIX", "virtual": "HDF5_VDS_PREFIX", "storage": "HDF5_EXTFILE_PREFIX"}[kind]
    if kind == "storage":
        own = state / "note.json"
        own.write_text(json.dumps({"secret": MARKER}))
    else:
        own = state / "kept.h5"
        _own_h5(own)
    if case.endswith("origin-literal") and "mid" not in case:
        prefix, planted = "${ORIGIN}", other / "${ORIGIN}" / "x.h5"          # relative: from the working directory
    elif case.endswith("colon-literal"):
        prefix, planted = f"{other}/A:B", other / "A:B" / "x.h5"
    else:
        prefix, planted = f"{other}/p${{ORIGIN}}", other / "p${ORIGIN}" / "x.h5"
    planted.parent.mkdir(parents=True)
    os.symlink(own, planted)
    for v in ("HDF5_EXT_PREFIX", "HDF5_VDS_PREFIX", "HDF5_EXTFILE_PREFIX"):
        monkeypatch.delenv(v, raising=False)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        if kind == "link":
            fh["l"] = h5py.ExternalLink("x.h5", "/s")
        elif kind == "storage":
            size = own.stat().st_size
            fh.create_dataset("l", shape=(size,), dtype="u1", external=[(b"x.h5", 0, size)])
        else:
            _vds(fh, "l", "x.h5", len(MARKER) * 8)
    assert _read_in_a_fresh_process(top, "l", other, {var: prefix}), "precondition: HDF5 reaches the own bytes"
    monkeypatch.setenv(var, prefix)
    monkeypatch.chdir(other)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(store_confine.StoreEscapeError):
        _verify(top)


def test_a_link_free_h5ad_opens_when_the_working_directory_is_gone(tmp_path, monkeypatch):
    import h5py
    data, state, gone = tmp_path / "data", tmp_path / "state", tmp_path / "gone"
    for folder in (data, state, gone):
        folder.mkdir()
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["x"] = np.zeros(3)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    monkeypatch.chdir(gone)
    os.rmdir(gone)                                               # the server was started in a folder since removed
    with pytest.raises(FileNotFoundError):
        os.getcwd()
    with h5py.File(str(top), "r") as fh:                         # HDF5 opens an absolute name without the working directory
        assert fh["x"].shape == (3,)
    _verify(top)                                                 # a file with no link to judge opens


# -- the walk's own handling of a file that is gone, a pipe, a file it cannot read ----------------------------------------------

def test_a_broken_link_that_a_printf_source_matches_does_not_fail_the_open(tmp_path):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    state.mkdir()
    os.symlink(tmp_path / "nowhere.h5", data / "gone0.h5")        # the pattern gone%b.h5 yields it, and it leads nowhere
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["x"] = np.zeros(2)
        from annzarro.tests.server.test_own_files_h5ad import _printf_vds
        _printf_vds(fh, "v", str(data / "gone%b.h5"), 4)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    _verify(top)                                                 # nothing it leads to is an own file: opens


def test_a_pipe_named_by_a_link_is_not_opened(tmp_path):
    """The walk runs in its own process under a deadline: a walk that opens the pipe blocks inside HDF5 (holding the interpreter),
    so only a process can be given up on."""
    import subprocess
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    state.mkdir()
    pipe = data / "pipe.h5"
    os.mkfifo(pipe)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["x"] = np.zeros(2)
        fh["l"] = h5py.ExternalLink(str(pipe), "/s")
    code = ("import sys, h5py\nfrom annzarro.core import store_confine\n"
            "data, state, top = sys.argv[1:4]\n"
            "store_confine.configure(True, lambda: [data], lambda: ([state], [], []), follow_h5ad_external_files=True)\n"
            "with h5py.File(top, 'r') as fh:\n    store_confine.verify_h5(fh, top)\nprint('opened')\n")
    try:
        run = subprocess.run([sys.executable, "-c", code, str(data), str(state), str(top)], capture_output=True, text=True, encoding="utf-8",
                             timeout=60)
    except subprocess.TimeoutExpired:
        pytest.fail("the walk blocked on a pipe")
    assert run.returncode == 0 and "opened" in run.stdout, (run.stdout[-300:], run.stderr[-300:])


def test_a_file_that_cannot_be_judged_is_refused_with_its_own_words(tmp_path, monkeypatch):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    state.mkdir()
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["x"] = np.zeros(2)
        _vds(fh, "v", os.fsdecode(b"hop\xff.h5"), 4)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(store_confine.StoreEscapeError) as caught:
        _verify(top)
    assert str(caught.value) == getattr(store_confine, "UNJUDGEABLE_REFUSAL", None)
    assert "own files" not in str(caught.value)


def test_the_readers_open_an_h5ad_with_the_plain_file_driver(monkeypatch):
    """The default file driver can be changed by HDF5_DRIVER (a family of files, a VOL connector): the readers name theirs."""
    import re
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(store_confine.__file__))))
    for relative in ("annzarro/core/h5ad_reader.py", "annzarro/core/h5ad_panel_sets.py", "annzarro/core/h5ad_write_flag.py",
                     "annzarro/core/store_confine.py"):
        text = open(os.path.join(root, relative), encoding="utf-8").read()
        for match in re.finditer(r"h5py\.File\(([^)]*)\)", text):
            assert "driver=" in match.group(1), (relative, match.group(0))


def test_a_server_started_with_an_hdf5_environment_that_changes_its_files_says_so(monkeypatch):
    import logging
    from annzarro.server import confinement
    for var in ("HDF5_DRIVER", "HDF5_DRIVER_CONFIG", "HDF5_VOL_CONNECTOR", "HDF5_PLUGIN_PATH"):
        monkeypatch.delenv(var, raising=False)
    records = []
    handler = logging.Handler(level=logging.WARNING)
    handler.emit = records.append
    log = logging.getLogger("annzarro.server.confinement")
    log.addHandler(handler)
    try:
        say = getattr(confinement, "note_hdf5_environment", lambda: None)
        say()
        assert records == []
        monkeypatch.setenv("HDF5_DRIVER", "family")
        monkeypatch.setenv("HDF5_PLUGIN_PATH", "/somewhere")
        say()
    finally:
        log.removeHandler(handler)
    assert len(records) == 1 and "HDF5_DRIVER" in records[0].getMessage() and "HDF5_PLUGIN_PATH" in records[0].getMessage()
