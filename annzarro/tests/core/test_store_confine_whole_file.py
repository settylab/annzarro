"""``store_confine`` judges a whole .h5ad file, and the names a zarr store holds: with ``server.follow_symlinks_outside`` off a
dataset is read from its own files only; with it on (the default) a file reads as it always did."""
import json
import os

import numpy as np
import pytest

from annzarro.core import h5ad_panel_sets, h5ad_reader, store_confine
from annzarro.core.store_confine import StoreEscapeError
from annzarro.core.zarr_reader import ZarrReader
from annzarro.server.core import create_app
from annzarro.tests import zarr_compat
from annzarro.tests.server.test_store_confine_h5ad_and_routes import _build

h5py = pytest.importorskip("h5py")

TEXT = "ELSEWHERE"
N = 3


@pytest.fixture(autouse=True)
def _reset():
    yield
    store_confine.configure(True, None, follow_h5ad_external_files=True)


@pytest.fixture
def folders(tmp_path):
    data, other = tmp_path / "data", tmp_path / "other"
    data.mkdir()
    other.mkdir()
    (other / "note.txt").write_text(TEXT)
    with h5py.File(other / "other.h5", "w") as f:
        f["t"] = np.array([TEXT.encode()])
    return data, other


def _table(f):
    g = f.create_group("obs")
    g.attrs["encoding-type"] = "dataframe"
    g.attrs["_index"] = "_index"
    g.create_dataset("_index", data=[f"c{i}" for i in range(N)], dtype=h5py.string_dtype())
    f["X"] = np.ones((N, 2), dtype="f4")
    return g


def _fill(kind, group, other):
    """The member ``m`` of ``group``: text that is in this file ("own"), or in another one."""
    dtype = f"S{len(TEXT)}"
    if kind == "own":
        group.create_dataset("m", data=np.array([TEXT.encode()]))
    elif kind == "raw":
        group.create_dataset("m", shape=(1,), dtype=dtype, external=[(str(other / "note.txt"), 0, len(TEXT))])
    elif kind == "mapped":
        layout = h5py.VirtualLayout(shape=(1,), dtype=dtype)
        layout[:] = h5py.VirtualSource(str(other / "other.h5"), "t", shape=(1,))
        group.create_virtual_dataset("m", layout)
    elif kind == "nested":
        group.create_group("m")["values"] = h5py.ExternalLink(str(other / "other.h5"), "/t")


def _make(path, kind, other, how):
    """A file whose column ``c`` takes its categories from what ``_fill`` makes, as anndata 0.7 wrote a categorical."""
    with h5py.File(path, "w") as f:
        obs = _table(f)
        keep = f.create_group("k")
        inner = keep.create_group("inner")
        inner["back"] = keep
        _fill(kind, inner, other)
        ref = inner["m"].regionref[:] if how == "part" else inner["m"].ref
        if how == "table":
            obs.attrs["_index"] = ref
        elif how == "two":                                    # two steps away
            first = inner.create_dataset("first", data=np.zeros(1, dtype="i1"))
            first.attrs["categories"] = ref
            ref = first.ref
        if how != "table":
            column = obs.create_dataset("c", data=np.zeros(N, dtype="i1"))
            column.attrs["categories"] = ref
        del f["k"]
    return str(path)


WAYS = [("raw", "one"), ("mapped", "one"), ("nested", "one"), ("raw", "part"), ("raw", "two"),
        ("mapped", "two"), ("raw", "table"), ("mapped", "table"), ("nested", "table")]


def _column(path):
    return h5ad_reader.h5adReader(enable_caching=False).get_obs_var("cells", path, ["c"])["data"]["c"]


def _outcome(call):
    try:
        return call()
    except StoreEscapeError as exc:
        return str(exc)


@pytest.mark.parametrize("kind, how", WAYS)
def test_a_file_is_judged_whole(folders, kind, how):
    data, other = folders
    path = _make(data / "a.h5ad", kind, other, how)
    store_confine.configure(False, lambda: [str(data)], follow_h5ad_external_files=True)

    def opened():
        with h5ad_reader._open(path):
            return "opened"
    assert _outcome(opened) == store_confine.REFUSAL


@pytest.mark.parametrize("kind, how", [w for w in WAYS if w[1] in ("one", "part")])
def test_the_same_file_reads_by_default(folders, kind, how):
    data, other = folders
    assert _column(_make(data / "a.h5ad", kind, other, how)) == [TEXT] * N


@pytest.mark.parametrize("follow", [True, False])
@pytest.mark.parametrize("how", ["one", "part"])
def test_a_file_on_its_own_reads_whatever_the_setting(folders, follow, how):
    data, other = folders
    path = _make(data / "a.h5ad", "own", other, how)
    store_confine.configure(follow, lambda: [str(data)], follow_h5ad_external_files=True)
    assert _column(path) == [TEXT] * N


def test_an_empty_value_does_not_refuse_a_file(folders):
    data, _ = folders
    with h5py.File(data / "a.h5ad", "w") as f:
        obs = _table(f)
        obs.attrs["nothing"] = h5py.Reference()
        gone = f.create_dataset("gone", data=np.arange(3))
        obs.attrs["gone"] = gone.ref
        obs.attrs.create("none", h5py.Empty(h5py.ref_dtype))
        obs["c"] = np.arange(N)
        del gone, f["gone"]
    store_confine.configure(False, lambda: [str(data)], follow_h5ad_external_files=True)
    assert _column(str(data / "a.h5ad")) == [0, 1, 2]


@pytest.mark.parametrize("libver", ["earliest", "latest"])
@pytest.mark.parametrize("kind", ["own", "raw"])
def test_many_attributes_are_each_looked_at_once_by_name(folders, monkeypatch, kind, libver):
    """Opened by its number, an attribute is found by counting through all of them: the time would grow with their number squared."""
    data, other = folders
    many = 300
    with h5py.File(data / "a.h5ad", "w", libver=libver) as f:
        obs = _table(f)
        _fill(kind, f, other)
        for i in range(many):
            obs.attrs[f"a{i:03d}"] = i
        obs.attrs["z"] = f["m"].ref                          # behind all the others
    opened, real = [], h5py.h5a.open

    def counted(loc, name=None, index=-1, **more):
        opened.append(name if index < 0 else index)
        return real(loc, name, index, **more)
    store_confine.configure(False, lambda: [str(data)], follow_h5ad_external_files=True)
    with h5py.File(data / "a.h5ad", "r") as f:
        with monkeypatch.context() as m:
            m.setattr(h5py.h5a, "open", counted)
            out = _outcome(lambda: store_confine.verify_h5(f, str(data / "a.h5ad")))
    assert out == (None if kind == "own" else store_confine.REFUSAL)
    assert [n for n in opened if isinstance(n, int)] == []
    if kind == "own":
        assert sorted(n for n in opened if n.startswith(b"a")) == [b"a%03d" % i for i in range(many)]


@pytest.mark.parametrize("part", [False, True])
@pytest.mark.parametrize("kind", ["own", "raw"])
def test_the_same_references_at_many_objects_are_followed_once(folders, monkeypatch, kind, part):
    """HDF5 can store one attribute once for many objects, so what a file asks for is not bounded by its size."""
    data, other = folders
    objects, values = 40, 5
    with h5py.File(data / "a.h5ad", "w") as f:
        _table(f)
        inner = f.create_group("k/inner")
        inner["back"] = f["k"]
        _fill(kind, inner, other)
        dtype = h5py.regionref_dtype if part else h5py.ref_dtype
        for i in range(values):
            f[f"t{i}"] = np.zeros(1)
        same = [f[f"t{i}"].regionref[:] if part else f[f"t{i}"].ref for i in range(values)]
        last = inner["m"].regionref[:] if part else inner["m"].ref
        for i in range(objects):
            f.create_group(f"g{i:02d}").attrs.create("r", np.array(same, dtype=dtype))
        f["g07"].attrs.create("r", np.array(same[1:] + [last], dtype=dtype))      # one list that differs is looked at too
        del f["k"]                                           # so that this list alone leads there
    followed, real = [], h5py.h5r.dereference

    def counted(ref, loc):
        followed.append(1)
        return real(ref, loc)
    store_confine.configure(False, lambda: [str(data)], follow_h5ad_external_files=True)
    with h5py.File(data / "a.h5ad", "r") as f:
        with monkeypatch.context() as m:
            m.setattr(h5py.h5r, "dereference", counted)
            out = _outcome(lambda: store_confine.verify_h5(f, str(data / "a.h5ad")))
    assert out == (None if kind == "own" else store_confine.REFUSAL)
    assert len(followed) <= 2 * values


@pytest.mark.parametrize("names", [("a", "b"), ("b", "a")])
def test_the_same_bytes_as_another_kind_of_reference_are_followed_too(folders, names):
    """Three object references are as long as two region references; read as those, the same bytes lead to nothing."""
    data, other = folders
    with h5py.File(data / "a.h5ad", "w") as f:
        _table(f)
        inner = f.create_group("k/inner")
        inner["back"] = f["k"]
        _fill("nested", inner, other)
        f["t"] = np.zeros(1)
        objects, regions = (f.create_group(name) for name in names)              # whichever is met first
        objects.attrs.create("r", np.array([inner["m"].ref, f["t"].ref, f["t"].ref], dtype=h5py.ref_dtype))
        attr = h5py.h5a.open(objects.id, b"r")
        stored = np.zeros(3, dtype="V8")
        attr.read(stored, mtype=attr.get_type())
        kind = h5py.h5t.STD_REF_DSETREG
        h5py.h5a.create(regions.id, b"r", kind, h5py.h5s.create_simple((2,))).write(
            np.frombuffer(stored.tobytes(), dtype="V12").copy(), mtype=kind)
        del f["k"]                                           # so that the object references alone lead there
    store_confine.configure(False, lambda: [str(data)], follow_h5ad_external_files=True)
    with h5py.File(data / "a.h5ad", "r") as f:
        assert _outcome(lambda: store_confine.verify_h5(f, str(data / "a.h5ad"))) == store_confine.REFUSAL


@pytest.mark.parametrize("names", [("a", "b"), ("b", "a")])
def test_a_lost_reference_of_categories_refuses_a_file_that_holds_it_elsewhere_too(folders, names):
    data, _ = folders
    with h5py.File(data / "a.h5ad", "w") as f:
        _table(f)
        gone = f.create_dataset("gone", data=np.arange(3))
        for name, attribute in zip(names, ("other", "categories")):              # whichever is met first
            f.create_group(name).attrs[attribute] = gone.ref
        del gone, f["gone"]
    store_confine.configure(False, lambda: [str(data)], follow_h5ad_external_files=True)
    with h5py.File(data / "a.h5ad", "r") as f:
        assert _outcome(lambda: store_confine.verify_h5(f, str(data / "a.h5ad"))) == store_confine.REFUSAL


def test_a_value_h5py_cannot_read_does_not_refuse_a_file(folders):
    """The reference type of HDF5 1.12, which h5py has no type for: written with the HDF5 library h5py itself uses."""
    import ctypes
    try:
        with open("/proc/self/maps") as fh:
            lib = ctypes.CDLL(next(line.split()[-1] for line in fh if "libhdf5" in line and "_hl" not in line))
        kind = ctypes.c_int64.in_dll(lib, "H5T_STD_REF_g").value
    except (OSError, StopIteration, ValueError, AttributeError):
        pytest.skip("the HDF5 library of h5py cannot be called here")
    data, _ = folders
    hid = ctypes.c_int64
    lib.H5Screate.restype = lib.H5Acreate2.restype = hid
    lib.H5Acreate2.argtypes = [hid, ctypes.c_char_p, hid, hid, hid, hid]
    lib.H5Aclose.argtypes = lib.H5Sclose.argtypes = [hid]
    with h5py.File(data / "a.h5ad", "w") as f:
        obs = _table(f)
        obs["c"] = np.arange(N)
        space = lib.H5Screate(0)
        attr = lib.H5Acreate2(obs.id.id, b"new", kind, space, 0, 0)
        assert attr > 0
        lib.H5Aclose(attr)
        lib.H5Sclose(space)
    with h5py.File(data / "a.h5ad", "r") as f, pytest.raises(TypeError):
        f["obs"].attrs["new"]
    store_confine.configure(False, lambda: [str(data)], follow_h5ad_external_files=True)
    assert _column(str(data / "a.h5ad")) == [0, 1, 2]


def test_a_file_is_judged_whatever_the_names_in_it_are(folders):
    data, other = folders
    with h5py.File(data / "a.h5ad", "w") as f:
        _table(f)
        f.id.links.create_external(b"\xff\xfe", os.fsencode(str(other / "other.h5")), b"/t")
    store_confine.configure(False, lambda: [str(data)], follow_h5ad_external_files=True)
    try:
        h5ad_reader._open(str(data / "a.h5ad")).close()
        said = "opened"
    except Exception as exc:
        said = type(exc).__name__
    assert said == "StoreEscapeError"


@pytest.mark.parametrize("kind", ["raw", "mapped"])
def test_the_server_follows_the_setting(folders, tmp_path, kind):
    data, other = folders
    path = _make(data / "a.h5ad", kind, other, "one")
    for follow in (False, True):
        client = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(data),
                             "log_file": str(tmp_path / "t.log"), "follow_symlinks_outside": follow, "follow_h5ad_external_files": True}).test_client()
        r = client.get("/api/v1/data/obs", query_string={"dataset_path": path, "columns": "c"})
        body = r.get_data(as_text=True)
        assert (r.status_code == 200, TEXT in body) == (follow, follow), (r.status_code, body[:200])
        assert follow or (r.status_code == 403 and str(other) not in body), (r.status_code, body[:200])


def test_the_check_after_an_interrupted_save_judges_the_file_too(folders, tmp_path):
    data, other = folders
    path = str(data / "a.h5ad")
    with h5py.File(path, "w") as f:
        _table(f)
        f["uns"] = h5py.ExternalLink(str(other / "other.h5"), "/")
    state = str(tmp_path / "state")
    h5ad_panel_sets._write_marker(path, state, "uns")
    store_confine.configure(False, lambda: [str(data)], follow_h5ad_external_files=True)
    assert _outcome(lambda: h5ad_panel_sets.interrupted_write(path, state)) == store_confine.REFUSAL
    store_confine.configure(True, None, follow_h5ad_external_files=True)
    assert h5ad_panel_sets.interrupted_write(path, state) is None


# --- zarr: a name in a store's metadata is looked for in that store ------------------------------------------------------

def _edit(path, change):
    with open(path) as fh:
        doc = json.load(fh)
    change(doc)
    with open(path, "w") as fh:
        json.dump(doc, fh)


@pytest.mark.parametrize("follow", [True, False])
@pytest.mark.parametrize("where", ["index", "categories", "listing"])
@pytest.mark.parametrize("fmt", [2] + ([3] if zarr_compat.ZARR_V3 else []))
def test_a_zarr_store_is_read_from_its_own_files(tmp_path, fmt, where, follow):
    import zarr
    data = tmp_path / "data"
    data.mkdir()
    _build(tmp_path / "other" / "s.zarr", fmt, 211.0)
    store = _build(data / "s.zarr", fmt, 1.0)
    beside = "../../../other/s.zarr/obs/c"
    assert os.path.isdir(os.path.join(store, "obs", beside)), "the name must lead to a real array"
    for name in (beside, str(tmp_path / "other" / "s.zarr" / "obs" / "c")):
        if where == "listing":
            zarr.consolidate_metadata(store)
        if fmt == 2:
            attrs = os.path.join(store, "obs", "c" if where == "categories" else "", ".zattrs")
            if not os.path.exists(attrs):
                with open(attrs, "w") as fh:
                    fh.write("{}")
            _edit(attrs, lambda d: d.update({"categories" if where == "categories" else "_index": name}))
            if where == "listing":
                def listed(d):
                    d["metadata"]["obs/" + name + "/.zarray"] = d["metadata"]["obs/c/.zarray"]
                    d["metadata"]["obs/.zattrs"]["_index"] = name
                _edit(os.path.join(store, ".zmetadata"), listed)
        else:
            _edit(os.path.join(store, "obs", "c" if where == "categories" else "", "zarr.json"),
                  lambda d: d.setdefault("attributes", {}).update({"categories" if where == "categories" else "_index": name}))
            if where == "listing":
                def listed(d):
                    nodes = d["consolidated_metadata"]["metadata"]
                    nodes["obs/" + name] = nodes["obs/c"]
                    nodes["obs"]["attributes"]["_index"] = name
                _edit(os.path.join(store, "zarr.json"), listed)
        store_confine.configure(follow, lambda: [str(data)], follow_h5ad_external_files=True)
        reader = ZarrReader(enable_caching=False)
        for call in (lambda: reader.get_cell_gene_names(store, "cells"), lambda: reader.get_obs_var("cells", store, ["c"]),
                     lambda: reader.get_obs_var("cells", store, [name])):
            try:
                said = str(call())
            except Exception as exc:
                said = str(exc)
            assert "211" not in said, said[:200]
