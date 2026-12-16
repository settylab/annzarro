"""The fixture store of the plot specification's tests (design-0100-plot-spec.md section 7): 9,000 cells by 40 genes, all of it invented.

``make_data(seed)`` is the store in memory and ``make_store(path, layout)`` the same data on disk, written with the writers of
``tests/core/grouping_store.py``. Every random draw comes from ``numpy.random.default_rng(seed)``. What each case needs is built in,
not hoped for: ``PROPERTIES`` names them, a case lists the ones it needs in ``exercises``, and ``test_cases.py`` proves each on the data.
"""
import hashlib
import shutil
from functools import lru_cache

import numpy as np
import pandas as pd
import scipy.sparse as sp

from annzarro.tests import store_cache, zarr_compat
from annzarro.tests.core import gene_score_store
from annzarro.tests.core.grouping_store import _enc, _write_matrix, _write_obs

SEED = 20261215                       # chosen: the day the design was made
N_OBS, N_VAR = 9000, 40               # chosen
SUBSET_N, SUBSET_SEED = 3000, 7       # chosen: "a subset smaller than the store, with a seed"
PALETTE_LEVELS = 64                   # the categorical palette's size: a column of more levels repeats colours
LEVELS_LISTED = 256                   # the most levels a reply lists (design section 7, test 11)
CHUNK = 4096                          # chosen: a few chunks for each array keeps the build under 5 seconds

#: What the store holds by construction; each name is proved in ``test_cases.py`` and claimed by a case's ``exercises``.
PROPERTIES = (
    "embedding", "subset",
    "edge_inner", "edge_max", "zeros", "nan", "infinity",       # obs ``measure``
    "log_nonpositive",                                          # obs ``signed``
    "edges_merge",                                              # obs ``ties``
    "levels_over_palette", "levels_300", "level_one_cell", "missing_values",
    "bin_7919", "max_1234_5",                                   # obs ``weights``
    "gene_zeros", "signature_up_down", "signature_constant", "signature_non_finite",
)

GENES = [f"gene_{i:02d}" for i in range(1, N_VAR + 1)]
SIGNATURE = {"up": GENES[0:8], "down": GENES[8:12], "constant": GENES[12], "non_finite": GENES[13]}
POPULATIONS = ("group_a", "group_b", "group_c")


class PlotData:
    """The store in memory: ``obs`` (a DataFrame), ``x`` (log1p, float32) and ``counts``, ``obsm`` and the names."""

    def __init__(self, obs, x, counts, obsm):
        self.obs, self.x, self.counts, self.obsm = obs, x, counts, obsm
        self.var_names = list(GENES)
        self.obs_names = list(obs.index)
        self.logged = x
        self.obsp = sp.csr_matrix((N_OBS, N_OBS), dtype=np.float32)


def build_data(seed=SEED):
    """One build; two builds of one seed are identical."""
    rng = np.random.default_rng(seed)
    index = [f"cell_{i:04d}" for i in range(N_OBS)]
    pops = pd.Categorical(np.array(POPULATIONS)[rng.integers(0, 3, N_OBS)], categories=list(POPULATIONS))
    obs = pd.DataFrame({
        "population": pops,
        "measure": rng.random(N_OBS) * 100,
        "signed": rng.normal(0.0, 1.0, N_OBS),
        "ties": rng.random(N_OBS),
        "levels70": pd.Categorical(rng.integers(0, 5, N_OBS), categories=range(5)).astype(str),
        "levels300": pd.Categorical(rng.integers(0, 5, N_OBS), categories=range(5)).astype(str),
        "rare": pd.Categorical(np.array(POPULATIONS)[rng.integers(0, 3, N_OBS)], categories=list(POPULATIONS)),
        "with_na": pd.Categorical(np.array(POPULATIONS)[rng.integers(0, 3, N_OBS)], categories=list(POPULATIONS)),
        "weights": rng.random(N_OBS) * 1000,
    }, index=index)
    for name in ("levels70", "levels300"):
        obs[name] = pd.Categorical(obs[name])
    counts = rng.poisson(1.0, (N_OBS, N_VAR)).astype(np.float32)
    x = np.log1p(counts.astype(np.float64)).astype(np.float32)
    umap = rng.normal(0, 1, (N_OBS, 2)).astype(np.float32)
    return PlotData(obs, x, counts, {"X_umap": umap})


@lru_cache(maxsize=4)
def make_data(seed=SEED):
    return build_data(seed)


def fixture_subset(n=SUBSET_N, seed=SUBSET_SEED):
    """The rows of the seeded subset, sorted: ``n`` of the store's cells."""
    return np.sort(np.random.default_rng(seed).choice(N_OBS, n, replace=False))


def _write_store(path, layout, data):
    path = str(path)
    shutil.rmtree(path, ignore_errors=True)
    shutil.copytree(gene_score_store.FIXTURE, path)
    root = zarr_compat.open_group(path, mode="r+")
    for name in ("X", "obs", "var", "obsm"):
        del root[name]
    _write_matrix(root, "X", data.x, layout, chunks=CHUNK)
    _write_matrix(root["layers"], "counts", data.counts, layout, chunks=CHUNK)
    _write_obs(root, data.obs)
    var = _enc(root.create_group("var"), "dataframe", "0.2.0")
    var.attrs["_index"] = "_index"
    var.attrs["column-order"] = ["gene_name"]
    _enc(zarr_compat.write_strings(var, "_index", data.var_names), "string-array", "0.2.0")
    _enc(zarr_compat.write_strings(var, "gene_name", data.var_names), "string-array", "0.2.0")
    obsm = _enc(root.create_group("obsm"), "dict", "0.1.0")
    for key, arr in data.obsm.items():
        _write_matrix(obsm, key, arr, "dense", chunks=CHUNK)
    zarr_compat.consolidate(path)
    return path


def make_store(path, layout="csc"):
    """The fixture at ``path`` (a .zarr folder), X and the layer ``counts`` stored as ``layout``; built once per test run, then copied."""
    key = repr(("plotspec", layout, SEED, zarr_compat.SHARDED, store_cache.fingerprint(gene_score_store.FIXTURE)))
    return store_cache.cached(path, key, lambda p: _write_store(p, layout, make_data(SEED)))


def array_hashes(data):
    """One sha256 for each array of ``data``: what two builds of one seed must agree on."""
    out = {}
    for name in data.obs.columns:
        col = data.obs[name]
        if isinstance(col.dtype, pd.CategoricalDtype):
            out[f"obs/{name}/codes"] = hashlib.sha256(np.ascontiguousarray(col.cat.codes.to_numpy()).tobytes()).hexdigest()
            out[f"obs/{name}/levels"] = hashlib.sha256("\x00".join(map(str, col.cat.categories)).encode()).hexdigest()
        else:
            out[f"obs/{name}"] = hashlib.sha256(np.ascontiguousarray(col.to_numpy()).tobytes()).hexdigest()
    for name, arr in (("x", data.x), ("counts", data.counts), *((f"obsm/{k}", v) for k, v in data.obsm.items())):
        out[name] = hashlib.sha256(np.ascontiguousarray(arr).tobytes()).hexdigest()
    return out
