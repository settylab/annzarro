"""The store conformance corpus: one tiny store per encoding and listing oddity, generated, never committed.

Each builder writes the SAME logical dataset (``Content``) in a different layout and returns the store's path with
what it holds, so a test can read it through a route and compare with what was written. Layouts are the ones the
server's fixes were written for (the references name them): zarr 2 and 3, dense, CSR and CSC X, categorical columns
of every encoding, nullable columns, string and numeric columns, odd or missing indexes, nested obs groups, uns of
every shape, stale or non-contiguous consolidated listings, and the same content as h5ad.

Built with zarr and h5py alone (the test env has no anndata), through ``tests/zarr_compat`` where it fits.
"""
import json
import os
import shutil
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import scipy.sparse as sp

from annzarro.tests import zarr_compat as zc

N_OBS, N_VAR = 12, 6

#: The one logical dataset every builder writes (shape N_OBS x N_VAR).
_rng = np.random.default_rng(7)
_X = _rng.integers(0, 5, size=(N_OBS, N_VAR)).astype("float32")
_X[_X < 2] = 0.0
_X[0, 0] = 3.0                               # never an empty first row or column
_COUNTS = (_X * 2 + 1).astype("float32")
_CELLS = [f"cell{i:02d}" for i in range(N_OBS)]
_GENES = [f"GENE{j}" for j in range(N_VAR)]
CATEGORIES = ["alpha", "beta", "gamma"]
CODES = np.array([0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2], dtype="int8")
NUM = np.linspace(0.5, 6.0, N_OBS).astype("float32")
TEXT = [f"note{i}" for i in range(N_OBS)]
INT_VALUES = np.arange(100, 100 + N_OBS, dtype="int32")
INT_MASK = np.zeros(N_OBS, dtype=bool)
INT_MASK[[2, 7]] = True                      # missing
BOOL_VALUES = (np.arange(N_OBS) % 2 == 0)
BOOL_MASK = np.zeros(N_OBS, dtype=bool)
BOOL_MASK[[1]] = True
NSTR_CATEGORIES = ["left", "right"]          # categories held as a nullable-string group
NSTR_CODES = np.array([0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1], dtype="int8")
NSTR_MASK = np.zeros(2, dtype=bool)
UMAP = (np.arange(N_OBS * 2, dtype="float32").reshape(N_OBS, 2) / 3.0)
GENE_VEC = np.arange(N_VAR, dtype="float32") * 1.5
CONN = sp.csr_matrix(np.eye(N_OBS, dtype="float32") + np.eye(N_OBS, k=1, dtype="float32"))


@dataclass
class Content:
    """What a store was written with: the values a route must give back (None = a missing value)."""
    cells: List[str]                           # by position ("0"..) for a store without an index
    genes: List[str]
    x: np.ndarray
    obs: Dict[str, list]                       # column -> values, as JSON gives them
    var: Dict[str, list]
    layers: Dict[str, np.ndarray] = field(default_factory=dict)
    obsm: Dict[str, np.ndarray] = field(default_factory=dict)
    obsp: Dict[str, np.ndarray] = field(default_factory=dict)
    uns: Dict[str, Any] = field(default_factory=dict)
    categories: Dict[str, list] = field(default_factory=dict)


@dataclass
class Corpus:
    """One generated store: where it is, its kind, what it holds and the oddity it stands for."""
    name: str
    path: str
    kind: str                                  # "zarr" or "h5ad"
    content: Content
    note: str                                  # the layout, and the fix that needed it
    #: the columns, keys and routes this layout cannot give, as {what: reason}; a test skips nothing silently
    expect_refusal: Dict[str, str] = field(default_factory=dict)


def _content(**over) -> Content:
    obs = {"cat": [CATEGORIES[c] for c in CODES], "num": [round(float(v), 4) for v in NUM], "txt": list(TEXT),
           "nint": [None if m else int(v) for v, m in zip(INT_VALUES, INT_MASK)],
           "nbool": [None if m else bool(v) for v, m in zip(BOOL_VALUES, BOOL_MASK)],
           "nstrcat": [NSTR_CATEGORIES[c] for c in NSTR_CODES]}
    base = Content(cells=list(_CELLS), genes=list(_GENES), x=_X.copy(), obs=obs,
                   var={"gene_name": list(_GENES), "score": [round(float(v), 4) for v in GENE_VEC]},
                   layers={"counts": _COUNTS.copy()}, obsm={"X_umap": UMAP.copy()},
                   obsp={"conn": CONN.toarray()},
                   uns={"title": "hello", "run": {"n": 7, "when": "2026-10-02"}, "vec": [1.0, 2.0, 3.0],
                        "names": ["a", "b"], "empty": {}},
                   categories={"cat": list(CATEGORIES), "nstrcat": list(NSTR_CATEGORIES)})
    for k, v in over.items():
        setattr(base, k, v)
    return base


# -- zarr writers ---------------------------------------------------------------------------------------------------

def _enc(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _arr(group, name, data, kind="array", dtype=None, chunks=None):
    a = zc.write_array(group, name, data, dtype=dtype, chunks=chunks)
    return _enc(a, kind, "0.2.0")


def _strings(group, name, values, kind="string-array", chunks=None):
    a = zc.write_strings(group, name, values, chunks=chunks)
    return _enc(a, kind, "0.2.0")


def _sparse(group, name, mat, kind, chunks=(7,)):
    g = _enc(group.create_group(name), kind, "0.1.0")
    g.attrs["shape"] = list(mat.shape)
    for comp in ("data", "indices", "indptr"):
        zc.write_array(g, comp, getattr(mat, comp), chunks=(max(1, min(len(getattr(mat, comp)), chunks[0])),))
    return g


def _matrix(group, name, dense, layout, chunks=None):
    if layout == "dense":
        return _arr(group, name, dense, chunks=chunks)
    mat = sp.csr_matrix(dense) if layout == "csr" else sp.csc_matrix(dense)
    return _sparse(group, name, mat, "csr_matrix" if layout == "csr" else "csc_matrix")


def _categorical(group, name, codes, categories, nullable_categories=False, ordered=False):
    g = _enc(group.create_group(name), "categorical", "0.2.0")
    g.attrs["ordered"] = ordered
    zc.write_array(g, "codes", np.asarray(codes, dtype="int8"))
    if nullable_categories:
        cg = _enc(g.create_group("categories"), "nullable-string-array", "0.1.0")
        zc.write_strings(cg, "values", categories)
        zc.write_array(cg, "mask", np.zeros(len(categories), dtype=bool))
    else:
        _strings(g, "categories", categories)
    return g


def _nullable(group, name, values, mask, kind):
    g = _enc(group.create_group(name), kind, "0.1.0")
    if kind == "nullable-string-array":
        zc.write_strings(g, "values", values)
    else:
        zc.write_array(g, "values", values)
    zc.write_array(g, "mask", mask)
    return g


def _dataframe(root, name, index_name, index_values, columns, index_member="_index", index_encoding="string-array"):
    g = _enc(root.create_group(name), "dataframe", "0.2.0")
    if index_name is not None:
        g.attrs["_index"] = index_name
    g.attrs["column-order"] = [c for c, _ in columns]
    if index_member is not None:
        if index_encoding == "string-array":
            _strings(g, index_member, index_values)
        elif index_encoding == "categorical":
            uniq = list(index_values)
            _categorical(g, index_member, np.arange(len(uniq)), uniq)
        elif index_encoding == "nullable-string-array":
            _nullable(g, index_member, np.asarray(index_values, dtype=object), np.zeros(len(index_values), bool),
                      "nullable-string-array")
    for cname, writer in columns:
        writer(g, cname)
    return g


def _std_obs_columns(nested_categories=False, old_categorical=False):
    cols: List[Any] = [
        ("cat", lambda g, n: _categorical(g, n, CODES, CATEGORIES)),
        ("num", lambda g, n: _arr(g, n, NUM)),
        ("txt", lambda g, n: _strings(g, n, TEXT)),
        ("nint", lambda g, n: _nullable(g, n, INT_VALUES, INT_MASK, "nullable-integer")),
        ("nbool", lambda g, n: _nullable(g, n, BOOL_VALUES, BOOL_MASK, "nullable-boolean")),
        ("nstrcat", lambda g, n: _categorical(g, n, NSTR_CODES, NSTR_CATEGORIES, nullable_categories=True)),
    ]
    return cols


def _scalar(group, name, value, kind):
    """A 0-d array (anndata's string and numeric scalars), under either zarr major."""
    if zc.ZARR_V3:
        a = group.create_array(name, shape=(), dtype=str if isinstance(value, str) else "int64")
        a[()] = value
    else:
        a = group.create_dataset(name, data=np.asarray(value))
    return _enc(a, kind, "0.2.0")


def _write_uns(root):
    uns = _enc(root.create_group("uns"), "dict", "0.1.0")
    _scalar(uns, "title", "hello", "string")
    run = _enc(uns.create_group("run"), "dict", "0.1.0")
    _scalar(run, "n", 7, "numeric-scalar")
    _scalar(run, "when", "2026-10-02", "string")
    _arr(uns, "vec", np.array([1.0, 2.0, 3.0]))
    _strings(uns, "names", ["a", "b"])
    _enc(uns.create_group("empty"), "dict", "0.1.0")


def _write_zarr(path, fmt, layout, *, obs_index="_index", index_member="_index", index_encoding="string-array",
                columns=None, consolidate=True, sharded=False):
    root = zc.open_group(path, mode="w", zarr_format=fmt)
    _enc(root, "anndata", "0.1.0")
    _matrix(root, "X", _X, layout)
    obs_cols = _std_obs_columns() if columns is None else columns
    _dataframe(root, "obs", obs_index, _CELLS, obs_cols, index_member, index_encoding)
    _dataframe(root, "var", "_index", _GENES,
               [("gene_name", lambda g, n: _strings(g, n, _GENES)), ("score", lambda g, n: _arr(g, n, GENE_VEC))])
    layers = _enc(root.create_group("layers"), "dict", "0.1.0")
    _matrix(layers, "counts", _COUNTS, layout)
    obsm = _enc(root.create_group("obsm"), "dict", "0.1.0")
    _arr(obsm, "X_umap", UMAP)
    _enc(root.create_group("varm"), "dict", "0.1.0")
    obsp = _enc(root.create_group("obsp"), "dict", "0.1.0")
    _sparse(obsp, "conn", CONN, "csr_matrix")
    _enc(root.create_group("varp"), "dict", "0.1.0")
    _write_uns(root)
    if consolidate:
        zc.consolidate(path)
    return root


# -- builders: each returns a Corpus ---------------------------------------------------------------------------------

BUILDERS: Dict[str, Callable[[str], Corpus]] = {}


def corpus(name: str, note: str, kind: str = "zarr", needs_zarr3: bool = False, zarr2_skip: str = ""):
    def register(fn):
        def build(base_dir: str) -> Corpus:
            ext = "zarr" if kind == "zarr" else "h5ad"
            path = os.path.join(base_dir, f"{name}.{ext}")
            shutil.rmtree(path, ignore_errors=True)
            content, refusal = fn(path)
            return Corpus(name, path, kind, content, note, refusal or {})
        build.needs_zarr3 = needs_zarr3 or bool(zarr2_skip)
        build.zarr2_skip = zarr2_skip or "zarr 3 only: zarr 2 cannot write this layout"
        build.note = note
        build.kind = kind
        BUILDERS[name] = build
        return fn
    return register


for _fmt in (2, 3):
    for _layout in ("dense", "csr", "csc"):
        def _make(fmt=_fmt, layout=_layout):
            def fn(path):
                _write_zarr(path, fmt, layout)
                return _content(), None
            return fn
        corpus(f"z{_fmt}_{_layout}", f"zarr {_fmt}, X {_layout}, every column encoding, obsm, obsp, uns of every shape",
               needs_zarr3=(_fmt == 3))(_make())


@corpus("z2_unconsolidated", "zarr 2 without .zmetadata: read by walking the store (#217, 4be4b293)")
def _z2_unconsolidated(path):
    _write_zarr(path, 2, "csr", consolidate=False)
    return _content(), None


@corpus("z3_unconsolidated", "zarr 3 without consolidated metadata", needs_zarr3=True)
def _z3_unconsolidated(path):
    _write_zarr(path, 3, "csr", consolidate=False)
    return _content(), None


@corpus("z3_sharded", "zarr 3 with sharded arrays (anndata 0.13 writes shards); zarr 2 cannot write it", needs_zarr3=True)
def _z3_sharded(path):
    root = zc.open_group(path, mode="w", zarr_format=3)
    _enc(root, "anndata", "0.1.0")
    x = root.create_array("X", shape=_X.shape, dtype=_X.dtype, chunks=(4, 3), shards=(12, 6))
    x[...] = _X
    _enc(x, "array")
    _dataframe(root, "obs", "_index", _CELLS, _std_obs_columns())
    _dataframe(root, "var", "_index", _GENES, [("gene_name", lambda g, n: _strings(g, n, _GENES))])
    obsm = _enc(root.create_group("obsm"), "dict", "0.1.0")
    u = obsm.create_array("X_umap", shape=UMAP.shape, dtype=UMAP.dtype, chunks=(4, 2), shards=(12, 2))
    u[...] = UMAP
    _enc(u, "array")
    _write_uns(root)
    zc.consolidate(path)
    content = _content(layers={}, obsp={})
    content.var = {"gene_name": list(_GENES)}
    return content, None


@corpus("idx_named", "obs index named by the _index attribute, not '_index' (cell_id)")
def _idx_named(path):
    _write_zarr(path, 2, "csr", obs_index="cell_id", index_member="cell_id")
    return _content(), None


@corpus("idx_noattr", "obs without an _index attribute: the member '_index' is the index")
def _idx_noattr(path):
    _write_zarr(path, 2, "csr", obs_index=None, index_member="_index")
    return _content(), None


@corpus("idx_missing", "obs with no index at all: cells are named by position")
def _idx_missing(path):
    _write_zarr(path, 2, "csr", obs_index=None, index_member=None)
    content = _content()
    content.cells = [str(i) for i in range(N_OBS)]   # unnamed: anndata names them by position
    return content, None


@corpus("idx_categorical", "obs index stored as a categorical group (group-encoded index members, PR 31)")
def _idx_categorical(path):
    _write_zarr(path, 2, "csr", index_encoding="categorical")
    return _content(), None


@corpus("idx_nullable", "obs index stored as a nullable-string group (PR 26, PR 31)")
def _idx_nullable(path):
    _write_zarr(path, 2, "csr", index_encoding="nullable-string-array")
    return _content(), None


@corpus("old_categorical", "AnnData 0.7 zarr, as anndata 0.7.8 write_zarr wrote it (checked against that release in a "
                           "throwaway venv): a dataframe 0.1.0 whose categorical column is its integer codes, with the "
                           "attribute 'categories': '__categories/<col>' naming the categories array in obs/__categories")
def _old_categorical(path):
    root = zc.open_group(path, mode="w", zarr_format=2)
    mat = sp.csr_matrix(_X)
    x = root.create_group("X")
    x.attrs.update({"encoding-type": "csr_matrix", "encoding-version": "0.1.0", "shape": list(_X.shape)})
    for comp in ("data", "indices", "indptr"):
        zc.write_array(x, comp, getattr(mat, comp), chunks=(7,))
    obs = root.create_group("obs")
    obs.attrs.update({"_index": "_index", "column-order": ["cat", "num"], "encoding-type": "dataframe",
                      "encoding-version": "0.1.0"})
    zc.write_strings(obs, "_index", _CELLS)
    codes = zc.write_array(obs, "cat", CODES)
    codes.attrs["categories"] = "__categories/cat"
    zc.write_array(obs, "num", NUM)
    zc.write_strings(obs.create_group("__categories"), "cat", CATEGORIES)
    var = root.create_group("var")
    var.attrs.update({"_index": "_index", "column-order": ["gene_name"], "encoding-type": "dataframe",
                      "encoding-version": "0.1.0"})
    zc.write_strings(var, "_index", _GENES)
    zc.write_strings(var, "gene_name", _GENES)
    content = _content(layers={}, obsm={}, obsp={}, uns={})
    content.obs = {"cat": content.obs["cat"], "num": content.obs["num"]}
    content.var = {"gene_name": list(_GENES)}
    content.categories = {"cat": list(CATEGORIES)}
    return content, None


@corpus("nested_obs", "obs holding a group with no encoding-type whose children are columns (nested_columns)")
def _nested_obs(path):
    root = _write_zarr(path, 2, "csr", columns=[("num", lambda g, n: _arr(g, n, NUM))], consolidate=False)
    obs = root["obs"]
    sub = obs.create_group("qc")                 # no encoding-type: a table some tools write as one column
    _arr(sub, "depth", NUM * 10)
    _arr(sub, "umi", NUM * 100)
    zc.consolidate(path)
    content = _content()
    content.obs = {"num": content.obs["num"], "qc/depth": [round(float(v), 4) for v in NUM * 10],
                   "qc/umi": [round(float(v), 4) for v in NUM * 100]}
    content.categories = {}
    return content, None


@corpus("stale_consolidated", "arrays rewritten in place after consolidation: the listing no longer matches (e78ac31d)",
        zarr2_skip="zarr 2 reads each array from its own metadata, so a stale consolidated listing is never read")
def _stale_consolidated(path):
    _write_zarr(path, 2, "csr")
    # a gene-score column rewritten with another length, as write_elem does; .zmetadata keeps the old shape
    var = zc.open_group(path, mode="r+")["var"]
    del var["score"]
    zc.write_array(var, "score", np.arange(N_VAR + 3, dtype="float32"))
    content = _content()
    return content, {"var:score": "stale_metadata"}


@corpus("noncontiguous_zmetadata", "a .zmetadata that lists one parent's children non-contiguously (#217, #220)")
def _noncontiguous(path):
    _write_zarr(path, 2, "csr")
    meta_path = os.path.join(path, ".zmetadata")
    with open(meta_path, encoding="utf-8") as fh:
        doc = json.load(fh)
    entries = list(doc["metadata"].items())
    # move one child of the root to the end of the listing, after the descendants of its siblings
    first = next(i for i, (k, _) in enumerate(entries) if k.count("/") == 1 and k.startswith("obsp/"))
    entries.append(entries.pop(first))
    doc["metadata"] = dict(entries)
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    return _content(), None


@corpus("empty_child_listing", "child groups carry their own empty .zmetadata (4be4b293: names lost after Refresh)")
def _empty_child_listing(path):
    _write_zarr(path, 2, "csr")
    for child in ("obs", "var"):
        with open(os.path.join(path, child, ".zmetadata"), "w", encoding="utf-8") as fh:
            json.dump({"metadata": {".zgroup": {"zarr_format": 2}}, "zarr_consolidated_format": 1}, fh)
    return _content(), None


# -- h5ad ----------------------------------------------------------------------------------------------------------

def _h5_strings(f, group, name, values):
    import h5py
    f[group].create_dataset(name, data=np.array(values, dtype=object), dtype=h5py.string_dtype())
    f[group][name].attrs["encoding-type"] = "string-array"
    f[group][name].attrs["encoding-version"] = "0.2.0"


def _h5_attr(node, kind, version="0.2.0"):
    node.attrs["encoding-type"] = kind
    node.attrs["encoding-version"] = version


def _write_h5ad(path, layout, nullable_categories=False, old_categorical=False):
    import h5py
    with h5py.File(path, "w") as f:
        _h5_attr(f, "anndata", "0.1.0")
        if layout == "dense":
            f.create_dataset("X", data=_X)
            _h5_attr(f["X"], "array")
        else:
            m = sp.csr_matrix(_X) if layout == "csr" else sp.csc_matrix(_X)
            g = f.create_group("X")
            _h5_attr(g, "csr_matrix" if layout == "csr" else "csc_matrix", "0.1.0")
            g.attrs["shape"] = np.array(_X.shape, dtype="int64")
            g.create_dataset("data", data=m.data)
            g.create_dataset("indices", data=m.indices)
            g.create_dataset("indptr", data=m.indptr)
        for name, n, index in (("obs", N_OBS, _CELLS), ("var", N_VAR, _GENES)):
            g = f.create_group(name)
            _h5_attr(g, "dataframe")
            g.attrs["_index"] = "_index"
            _h5_strings(f, name, "_index", index)
        obs, var = f["obs"], f["var"]
        cat = obs.create_group("cat")
        _h5_attr(cat, "categorical")
        cat.attrs["ordered"] = False
        cat.create_dataset("codes", data=CODES)
        if nullable_categories:
            cg = cat.create_group("categories")
            _h5_attr(cg, "nullable-string-array", "0.1.0")
            cg.create_dataset("values", data=np.array(CATEGORIES, dtype=object), dtype=h5py.string_dtype())
            cg.create_dataset("mask", data=np.zeros(len(CATEGORIES), dtype=bool))
        else:
            cat.create_dataset("categories", data=np.array(CATEGORIES, dtype=object), dtype=h5py.string_dtype())
        if old_categorical:                    # anndata 0.7: codes in the column, categories in __categories
            del obs["cat"]
            cats = obs.create_group("__categories")
            ds = cats.create_dataset("cat", data=np.array(CATEGORIES, dtype=object), dtype=h5py.string_dtype())
            codes = obs.create_dataset("cat", data=CODES)
            codes.attrs["categories"] = ds.ref
        obs.create_dataset("num", data=NUM)
        _h5_attr(obs["num"], "array")
        _h5_strings(f, "obs", "txt", TEXT)
        obs.attrs["column-order"] = np.array(["cat", "num", "txt"], dtype=object)
        _h5_strings(f, "var", "gene_name", _GENES)
        var.create_dataset("score", data=GENE_VEC)
        _h5_attr(var["score"], "array")
        obs.attrs["column-order"] = np.array(["cat", "num", "txt"], dtype=object)
        var.attrs["column-order"] = np.array(["gene_name", "score"], dtype=object)
        obsm = f.create_group("obsm")
        _h5_attr(obsm, "dict", "0.1.0")
        obsm.create_dataset("X_umap", data=UMAP)
        _h5_attr(obsm["X_umap"], "array")
        f.create_group("varm")
        layers = f.create_group("layers")
        layers.create_dataset("counts", data=_COUNTS)
        _h5_attr(layers["counts"], "array")
        f.create_group("obsp")
        f.create_group("varp")
        uns = f.create_group("uns")
        _h5_attr(uns, "dict", "0.1.0")
        uns.create_dataset("title", data="hello", dtype=h5py.string_dtype())
        _h5_attr(uns["title"], "string")
        uns.create_dataset("vec", data=np.array([1.0, 2.0, 3.0]))
        _h5_attr(uns["vec"], "array")


def _h5_content():
    c = _content()
    c.obs = {k: c.obs[k] for k in ("cat", "num", "txt")}
    c.categories = {"cat": list(CATEGORIES)}
    c.obsp = {}
    c.uns = {"title": "hello", "vec": [1.0, 2.0, 3.0]}
    return c


for _layout in ("dense", "csr", "csc"):
    def _make_h5(layout=_layout):
        def fn(path):
            _write_h5ad(path, layout)
            return _h5_content(), None
        return fn
    corpus(f"h5ad_{_layout}", f"h5ad, X {_layout} (#221: a sparse X is a group, not an array)", kind="h5ad")(_make_h5())


@corpus("h5ad_nullable_categories", "h5ad categorical whose categories are a nullable group (f6a98407)", kind="h5ad")
def _h5ad_nullable(path):
    _write_h5ad(path, "csr", nullable_categories=True)
    return _h5_content(), None


@corpus("h5ad_old_categorical", "h5ad categorical of anndata 0.7: codes in the column, categories in __categories", kind="h5ad")
def _h5ad_old(path):
    _write_h5ad(path, "csr", old_categorical=True)
    return _h5_content(), None
