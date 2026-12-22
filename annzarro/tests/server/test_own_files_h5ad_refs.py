"""An .h5ad file that reaches an own file through an object reference (a legacy categorical) or a prefix read once.

Each test first proves that HDF5 reads the own bytes (precondition), then that the file is refused."""
import json
import os

import numpy as np
import pytest

from annzarro.core import store_confine
from annzarro.tests.server.test_own_files import MARKER, World, _h5ad, _own_h5, _own_of
from annzarro.tests.server.test_own_files_h5ad import _read_in_a_fresh_process, _secret_json, _unchecked, _verify


@pytest.fixture(autouse=True)
def _reset():
    yield
    store_confine.configure(True, None, follow_h5ad_external_files=True)


def _hidden(fh, kind, own, size):
    """A dataset no hard link from the root reaches (two groups that link each other, unlinked from the root), whose
    contents come from ``own``; returns an object reference to it, which h5py dereferences with ``fh[ref]``."""
    import h5py
    a = fh.create_group("a")
    b = a.create_group("b")
    b["loop"] = a
    if kind == "storage":
        b.create_dataset("hidden", shape=(1,), dtype=f"S{size}", external=[(os.fsencode(str(own)), 0, size)])
    else:
        layout = h5py.VirtualLayout(shape=(size,), dtype="u1")
        layout[:] = h5py.VirtualSource(str(own), "s", shape=(size,))
        b.create_virtual_dataset("hidden", layout)
    ref = b["hidden"].ref
    del fh["a"]                                                  # a and b keep each other alive
    return ref


def _content(fh, ref):
    value = fh[ref][()]
    return value.tobytes() if hasattr(value, "tobytes") else bytes(value)


@pytest.mark.parametrize("kind", ["storage", "virtual"])
def test_a_dataset_reached_only_by_an_object_reference_is_judged(tmp_path, kind):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    if kind == "storage":
        own = _secret_json(state)
        size = own.stat().st_size
    else:
        state.mkdir()
        own = state / "kept.h5"
        _own_h5(own)
        size = len(MARKER) * 8
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        codes = fh.create_group("obs").create_dataset("evil", data=np.zeros(3, dtype="i1"))
        codes.attrs["categories"] = _hidden(fh, kind, own, size)
    with h5py.File(top, "r") as fh:
        got = _content(fh, fh["obs/evil"].attrs["categories"])
        assert "a" not in fh and list(fh.keys()) == ["obs"], "precondition: no hard link from the root reaches the dataset"
    assert MARKER.encode() in got, ("precondition: HDF5 reaches the own bytes", got[:60])
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(store_confine.StoreEscapeError):
        _verify(top)


def test_route_a_legacy_categorical_whose_categories_are_an_own_file(tmp_path, monkeypatch):
    import h5py
    world = World(tmp_path, monkeypatch, False, False)
    note = world.target("state")
    size = note.stat().st_size
    path = world.data / "v.h5ad"
    _h5ad(path)
    with h5py.File(path, "a") as fh, _unchecked():
        codes = fh["obs"].create_dataset("evil", data=np.zeros(fh["obs/_index"].shape[0], dtype="i1"))
        codes.attrs["categories"] = _hidden(fh, "storage", note, size)
    with h5py.File(path, "r") as fh:
        with _unchecked():
            assert MARKER.encode() in _content(fh, fh["obs/evil"].attrs["categories"]), "precondition: HDF5 reaches the own bytes"
    response = world.client.get("/api/v1/data/obs", query_string={"dataset_path": str(path), "columns": "evil"})
    body = response.get_data(as_text=True)
    assert MARKER not in body, (response.status_code, body[:300])
    assert response.status_code >= 400, (response.status_code, body[:300])


@pytest.mark.parametrize("kind", ["storage", "virtual"])
def test_origin_twice_in_the_prefix_is_substituted_once_by_hdf5(tmp_path, monkeypatch, kind):
    """HDF5 replaces a leading ``${ORIGIN}`` only (H5D__build_file_prefix); a later one stays literal."""
    import h5py
    from annzarro.tests.server.test_own_files_h5ad import _vds
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    var = {"virtual": "HDF5_VDS_PREFIX", "storage": "HDF5_EXTFILE_PREFIX"}[kind]
    if kind == "storage":
        own = _secret_json(state)
    else:
        state.mkdir()
        own = state / "kept.h5"
        _own_h5(own)
    prefix = "${ORIGIN}/a${ORIGIN}"
    planted = data / "a${ORIGIN}" / "x.h5"
    planted.parent.mkdir()
    os.symlink(own, planted)
    for v in ("HDF5_EXT_PREFIX", "HDF5_VDS_PREFIX", "HDF5_EXTFILE_PREFIX"):
        monkeypatch.delenv(v, raising=False)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        if kind == "storage":
            size = own.stat().st_size
            fh.create_dataset("l", shape=(size,), dtype="u1", external=[(b"x.h5", 0, size)])
        else:
            _vds(fh, "l", "x.h5", len(MARKER) * 8)
    other = tmp_path / "elsewhere"
    other.mkdir()
    assert _read_in_a_fresh_process(top, "l", other, {var: prefix}), "precondition: HDF5 reaches the own bytes"
    monkeypatch.setenv(var, prefix)
    monkeypatch.chdir(other)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(store_confine.StoreEscapeError):
        _verify(top)


# -- the one place a reader gets a dataset from an .h5ad: judged as it is read ----------------------------------------------------

def test_a_dataset_with_external_storage_is_judged_when_a_reader_gets_it(tmp_path):
    """Whatever path leads to a dataset (a link, a reference, a name), getting it is judged by what it is stored in."""
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    own = _secret_json(state)
    size = own.stat().st_size
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh.create_dataset("d", shape=(size,), dtype="u1", external=[(os.fsencode(str(own)), 0, size)])
        fh.create_dataset("plain", data=np.arange(3))
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    store_confine.check_h5_path(top)                              # as a reader does before it opens the file
    with h5py.File(top, "r") as fh:
        assert list(fh["plain"][()]) == [0, 1, 2]                 # an ordinary dataset is read as ever
        with pytest.raises(store_confine.StoreEscapeError):
            fh["d"]


def test_a_dataset_reached_by_a_reference_is_judged_when_a_reader_gets_it(tmp_path):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    own = _secret_json(state)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        ref = _hidden(fh, "storage", own, own.stat().st_size)
        fh.attrs["r"] = ref
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    store_confine.check_h5_path(top)
    with h5py.File(top, "r") as fh:
        with pytest.raises(store_confine.StoreEscapeError):
            fh[fh.attrs["r"]]


def test_the_readers_get_h5py_datasets_only_through_the_guarded_lookup(monkeypatch):
    """No reader may get a dataset by a lower-level call that the guard does not see: the low-level object calls are named in
    store_confine only."""
    import re
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(store_confine.__file__))))
    low = re.compile(r"\bh5o\.open|\bh5d\.open|\bh5r\.dereference|DatasetID\(|\bDataset\(|\.id\.get_obj|\.dims\b")
    offenders = []
    for folder in ("annzarro/core", "annzarro/server", "annzarro/agent", "annzarro/utils"):
        for here, _, names in os.walk(os.path.join(root, folder)):
            for name in names:
                if name.endswith(".py") and name != "store_confine.py":
                    text = open(os.path.join(here, name), encoding="utf-8").read()
                    if low.search(text):
                        offenders.append(os.path.relpath(os.path.join(here, name), root))
    assert offenders == [], offenders
    import h5py
    store_confine.configure(True, lambda: ["/nowhere"], lambda: (["/nowhere-own"], [], []), follow_h5ad_external_files=True)
    assert getattr(h5py.Dataset.__init__, "_annzarro_guard", False), "the guard on every dataset object is installed by configure"


def test_a_server_started_with_an_hdf5_environment_says_so_in_its_start_log(tmp_path, monkeypatch):
    import logging
    monkeypatch.setenv("HDF5_DRIVER", "family")
    records = []
    handler = logging.Handler(level=logging.WARNING)
    handler.emit = records.append
    log = logging.getLogger("annzarro.server.confinement")
    log.addHandler(handler)
    try:
        World(tmp_path, monkeypatch, False, False)
    finally:
        log.removeHandler(handler)
    assert any("HDF5_DRIVER" in r.getMessage() for r in records), [r.getMessage() for r in records]


def test_a_file_swapped_between_the_check_and_the_open_is_not_called_an_own_file(tmp_path):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    state.mkdir()
    one, two = data / "one.h5ad", data / "two.h5ad"
    for path in (one, two):
        with h5py.File(path, "w") as fh:
            fh["x"] = np.zeros(2)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with h5py.File(two, "r") as fh:
        with pytest.raises(store_confine.StoreEscapeError) as caught:
            store_confine.verify_h5(fh, str(one))                # the handle is not the file that was judged
    assert "own files" not in str(caught.value)


def test_the_walk_follows_an_object_reference_to_a_dataset_no_link_reaches(tmp_path):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    own = _secret_json(state)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        codes = fh.create_group("obs").create_dataset("evil", data=np.zeros(3, dtype="i1"))
        codes.attrs["categories"] = _hidden(fh, "storage", own, own.stat().st_size)
    with h5py.File(top, "r") as fh:
        refs = list(store_confine._h5_refs(fh, True))
    assert [kind for kind, _ in refs] == ["storage"] and refs[0][1] == str(own), refs


def test_the_same_reference_in_a_linked_file_is_followed_there(tmp_path):
    """The bytes of a reference are a place in its own file: in another file they mean another object."""
    import h5py
    data, state, plain = tmp_path / "data", tmp_path / "state", tmp_path / "plain"      # "state" and "plain" are equally long
    for folder in (data, state, plain):
        folder.mkdir()
    for folder in (state, plain):
        _own_h5(folder / "kept.h5")
    stored = []
    for name, leads_to in (("top.h5ad", plain), ("two.h5ad", state)):
        with h5py.File(data / name, "w") as fh:
            inner = fh.create_group("k/inner")
            inner["back"] = fh["k"]
            inner["m"] = h5py.ExternalLink(str(leads_to / "kept.h5"), "/s")
            fh.create_group("z").attrs.create("r", np.array([inner.ref], dtype=h5py.ref_dtype))
            attr = h5py.h5a.open(fh["z"].id, b"r")
            value = np.zeros(1, dtype="V8")
            attr.read(value, mtype=attr.get_type())
            stored.append(value.tobytes())
            del fh["k"]
            if name == "top.h5ad":
                fh["next"] = h5py.ExternalLink("two.h5ad", "/z")
    assert stored[0] == stored[1], "precondition: the same bytes in both files"
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(store_confine.StoreEscapeError):
        _verify(data / "top.h5ad")


# -- every way h5py makes a dataset object, the scope of the guard, the narrowing of the references ---------------------------------

def _file_with_own_storage(tmp_path):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    own = _secret_json(state)
    size = own.stat().st_size
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh.create_dataset("d", shape=(size,), dtype="u1", external=[(os.fsencode(str(own)), 0, size)])
    with h5py.File(top, "r") as fh:
        assert MARKER.encode() in bytes(fh["d"][()]), "precondition: HDF5 reads the own bytes"
    return data, state, top


@pytest.mark.parametrize("how", ["getitem", "get", "values", "items", "visititems"])
def test_every_high_level_way_to_get_a_dataset_is_judged(tmp_path, how):
    import h5py
    data, state, top = _file_with_own_storage(tmp_path)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    store_confine.check_h5_path(top)
    with h5py.File(top, "r") as fh:
        got = []
        with pytest.raises(store_confine.StoreEscapeError):
            if how == "getitem":
                got.append(fh["d"])
            elif how == "get":
                got.append(fh.get("d"))
            elif how == "values":
                got.extend(fh.values())
            elif how == "items":
                got.extend(v for _, v in fh.items())
            else:
                fh.visititems(lambda n, o: got.append(o))
            raise AssertionError("not refused: read %r" % bytes(got[0][()])[:60])


def test_a_dimension_scale_is_judged_when_it_is_got(tmp_path):
    import h5py
    data, state, top = _file_with_own_storage(tmp_path)
    with h5py.File(top, "a") as fh:
        x = fh.create_dataset("x", data=np.zeros(3))
        fh["d"].make_scale("s")
        x.dims[0].attach_scale(fh["d"])
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    store_confine.check_h5_path(top)
    with h5py.File(top, "r") as fh:
        with pytest.raises(store_confine.StoreEscapeError):
            x = fh["x"]
            scale = x.dims[0][0]
            raise AssertionError("not refused: read %r" % bytes(scale[()])[:60])


def test_a_read_that_is_not_the_readers_is_untouched_by_the_guard(tmp_path):
    """A virtual dataset in a file no reader opened (a notebook, a library in the same process) reads as ever."""
    import h5py
    data, mine = tmp_path / "data", tmp_path / "mine"
    data.mkdir()
    mine.mkdir()
    src = mine / "src.h5"
    with h5py.File(src, "w") as fh:
        fh["s"] = np.arange(4)
    top = mine / "v.h5"
    with h5py.File(top, "w") as fh:
        layout = h5py.VirtualLayout(shape=(4,), dtype="i8")
        layout[:] = h5py.VirtualSource(str(src), "s", shape=(4,))
        fh.create_virtual_dataset("v", layout)
    store_confine.configure(False, lambda: [str(data)], _own_of(tmp_path / "state"), follow_h5ad_external_files=True)
    with h5py.File(top, "r") as fh:
        assert list(fh["v"][()]) == [0, 1, 2, 3]


def test_a_reference_in_any_attribute_is_followed_by_the_walk(tmp_path):
    """The readers also look a table's index up by an attribute, and a reference can stand in any of them."""
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    own = _secret_json(state)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh.create_group("obs").attrs["_index"] = _hidden(fh, "storage", own, own.stat().st_size)
    with h5py.File(top, "r") as fh:
        assert [kind for kind, _ in store_confine._h5_refs(fh, True)] == ["storage"]
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with pytest.raises(store_confine.StoreEscapeError):
        _verify(top)


def _keep_out_of_the_walk(fh, ref):
    """``ref`` as a value of a dataset: the walk follows the references of attributes only."""
    import h5py
    fh.create_group("obs").create_dataset("c", data=np.array([ref], dtype=object), dtype=h5py.ref_dtype)


def test_a_reference_among_the_values_of_a_dataset_is_met_by_the_guard_not_the_walk(tmp_path):
    """The walk follows the references of attributes; a reader that followed another is stopped when it gets the dataset."""
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    own = _secret_json(state)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        _keep_out_of_the_walk(fh, _hidden(fh, "storage", own, own.stat().st_size))
    with h5py.File(top, "r") as fh:
        assert list(store_confine._h5_refs(fh, True)) == []
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    store_confine.check_h5_path(top)
    with h5py.File(top, "r") as fh:
        with pytest.raises(store_confine.StoreEscapeError):
            fh[fh["obs/c"][0]]


def test_the_guard_is_installed_once_and_comes_back_when_it_is_removed(tmp_path):
    import h5py
    store_confine.configure(True, lambda: [str(tmp_path)], _own_of(tmp_path / "state"), follow_h5ad_external_files=True)
    first = h5py.Dataset.__init__
    store_confine.install_h5_guard()
    assert h5py.Dataset.__init__ is first and not hasattr(first.__wrapped__, "_annzarro_guard")
    h5py.Dataset.__init__ = first.__wrapped__                     # what a test's undo would do
    store_confine.configure(True, lambda: [str(tmp_path)], _own_of(tmp_path / "state"), follow_h5ad_external_files=True)
    assert getattr(h5py.Dataset.__init__, "_annzarro_guard", False)


# -- the scope is the file that was opened, kept while it is open, and extends to files reached by a link ------------------------

def _plain(path):
    import h5py
    with h5py.File(path, "w") as fh:
        fh["x"] = np.arange(3)


def test_the_scope_of_a_dataset_is_the_file_the_reader_opened_not_a_name_given_to_it_later(tmp_path):
    """The reader opened t.h5ad (in scope); the name is then given to another file. The open handle is still the judged
    file, but the guard asks the NAME, not the opened file."""
    import h5py
    data, state, top = _file_with_own_storage(tmp_path)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    store_confine.check_h5_path(top)
    with h5py.File(top, "r") as fh:
        os.rename(top, data / "moved.h5ad")
        _plain(top)                                   # another file now has the name
        try:
            got = fh["d"]
        except store_confine.StoreEscapeError:
            return
        raise AssertionError("not refused: read %r" % bytes(got[()])[:60])


def test_the_scope_follows_the_file_the_reader_opened_not_the_one_it_checked(tmp_path, monkeypatch):
    """h5ad_reader._open: check_h5_path(path) puts the file it resolves in scope; the name is swapped before h5py opens it;
    verify_h5 re-resolves the name and agrees with the handle, and walks the new file (the walk passes: the reference is not in
    an attribute). The opened file was never put in scope, so the guard judges none of its datasets."""
    import h5py
    from annzarro.core import h5ad_reader
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    own = _secret_json(state)
    top, evil = data / "t.h5ad", data / "evil.h5"
    _plain(top)
    with h5py.File(evil, "w") as fh:
        _keep_out_of_the_walk(fh, _hidden(fh, "storage", own, own.stat().st_size))
    with h5py.File(evil, "r") as fh:
        assert MARKER.encode() in bytes(fh[fh["obs/c"][0]][()][0]), "precondition: HDF5 reads the own bytes"
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    original = store_confine.check_h5_path

    def check_then_swap(path):
        original(path)
        if os.fspath(path) == str(top) and evil.exists():
            os.replace(evil, top)                     # a writer of the data folder, between the check and the open
    monkeypatch.setattr(store_confine, "check_h5_path", check_then_swap)
    with h5ad_reader._open(str(top)) as fh:
        try:
            got = fh[fh["obs/c"][0]]
        except store_confine.StoreEscapeError:
            return
        raise AssertionError("not refused: read %r" % bytes(got[()][0])[:60])


def test_a_second_configure_keeps_the_scope_of_an_open_handle(tmp_path):
    """create_app is public API; a second app in the process (or a test) calls configure again while a reader holds a handle."""
    import h5py
    data, state, top = _file_with_own_storage(tmp_path)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    store_confine.check_h5_path(top)
    with h5py.File(top, "r") as fh:
        store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
        try:
            got = fh["d"]
        except store_confine.StoreEscapeError:
            return
        raise AssertionError("not refused: read %r" % bytes(got[()])[:60])


def test_a_dataset_in_a_file_reached_by_a_link_is_judged_after_the_walk_passes(tmp_path):
    """t.h5ad links (external link) to b.h5 in the data folder; b.h5 holds a dataset whose own-storage is reached only by a
    reference among the values of a dataset (the walk passes). The guard must judge it: b.h5 is in scope only through
    ``_h5_scope_add`` in ``_expand``. Pins that call."""
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    own = _secret_json(state)
    b = data / "b.h5"
    with h5py.File(b, "w") as fh:
        _keep_out_of_the_walk(fh, _hidden(fh, "storage", own, own.stat().st_size))
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["lnk"] = h5py.ExternalLink("b.h5", "/obs/c")
    with h5py.File(top, "r") as fh:
        obj = fh["lnk"]
        assert MARKER.encode() in bytes(obj.file[obj[0]][()][0]), "precondition: HDF5 reads the own bytes"
        del obj                                       # b.h5 stays open in this process while a handle to it lives
    import gc
    gc.collect()
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    store_confine.check_h5_path(top)
    with h5py.File(top, "r", driver="sec2") as fh:
        store_confine.verify_h5(fh, str(top))         # the walk passes (the reference is not in an attribute)
        obj = fh["lnk"]
        try:
            got = obj.file[obj[0]]
        except store_confine.StoreEscapeError:
            return
        raise AssertionError("not refused: read %r" % bytes(got[()][0])[:60])


def test_a_clone_the_panel_set_writer_makes_is_in_scope(tmp_path, monkeypatch):
    """The writer works on a clone (a new file): the readers' scope reaches it."""
    import shutil
    from annzarro.core import h5ad_panel_sets
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    state.mkdir()
    top = data / "t.h5ad"
    _plain(top)
    clone = data / "t.clone.h5ad"
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    monkeypatch.setattr(h5ad_panel_sets, "try_clone", lambda path: (shutil.copy(path, clone), str(clone))[1])
    backend = h5ad_panel_sets.H5Backend(str(top), "free", str(state))
    try:
        backend._file()
    finally:
        if backend.file is not None:
            backend.file.close()
    st = os.stat(clone)
    assert (st.st_dev, st.st_ino) in store_confine._H5_SCOPE, "the clone the writer made is a file the readers reached"
