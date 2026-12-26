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
    "edge_inner", "edge_max", "zeros", "nan", "infinity", "value_at_threshold", "outside_range",       # obs ``measure``
    "log_nonpositive",                                          # obs ``signed``
    "edges_merge",                                              # obs ``ties``
    "levels_over_palette", "levels_300", "level_one_cell", "missing_values", "share_bases",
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


def _categorical(rng, counts, names):
    """A column with ``counts[i]`` cells at level ``names[i]`` (a count of ``None`` for the missing), in a random order."""
    codes = np.concatenate([np.full(n, -1 if name is None else i, dtype=np.int64) for i, (name, n) in enumerate(zip(names, counts))])
    assert codes.size == N_OBS
    return pd.Categorical.from_codes(rng.permutation(codes), categories=[n for n in names if n is not None])


def _measure(rng):
    """0 to 100: 30% zeros, a smallest nonzero value of exactly 20, values exactly on the inner edges of the four equal-width bins (25, 50, 75
    over 0 to 100; 40, 60, 80 over 20 to 100 once the zeros are taken apart), 100 at the maximum, NaN and an infinity."""
    on_edges = np.repeat([20.0, 25.0, 40.0, 50.0, 60.0, 75.0, 80.0, 100.0], 5)
    n_zero, n_nan, n_inf = 2700, 40, 3
    n_free = N_OBS - n_zero - n_nan - n_inf - on_edges.size
    free = 20.0 + rng.random(n_free) * 80.0                      # in [20, 100): never on an edge
    values = np.concatenate([np.zeros(n_zero), np.full(n_nan, np.nan), np.full(n_inf, np.inf), on_edges, free])
    return rng.permutation(values)


def _ties(rng):
    """70% of the cells at exactly 3: the quantile edges at 1/4, 1/2 and 3/4 are all 3, so equal_count merges them."""
    values = np.concatenate([rng.random(1350) * 3.0, np.full(6300, 3.0), 3.5 + rng.random(1350) * 10.0])
    return rng.permutation(values)


def _weights(rng):
    """The numbers of test 9: with four equal-width bins over 10 to 1234.5 (edges 10, 316.125, 622.25, 928.375, 1234.5) the first bin holds exactly
    7,919 cells and the maximum is exactly 1234.5. Nothing else of the store is either number."""
    first = np.concatenate([[10.0], 10.0 + rng.random(7918) * 300.0])
    rest = np.concatenate([330.0 + rng.random(400) * 270.0, 640.0 + rng.random(400) * 260.0, 940.0 + rng.random(280) * 290.0, [1234.5]])
    return rng.permutation(np.concatenate([first, rest]))


def _expression(rng, population):
    """Counts of 40 genes. Up genes (the first eight) are high in group_a and low in group_c, down genes (the next four) the other way round."""
    rate = np.tile(rng.uniform(0.2, 2.0, N_VAR), (N_OBS, 1))
    pop = population.to_numpy()
    for genes, high in ((slice(0, 8), "group_a"), (slice(8, 12), "group_c")):
        low = "group_c" if high == "group_a" else "group_a"
        rate[np.ix_(pop == high, np.arange(N_VAR)[genes])] = 3.0
        rate[np.ix_(pop == low, np.arange(N_VAR)[genes])] = 0.4
        rate[np.ix_(pop == "group_b", np.arange(N_VAR)[genes])] = 1.5
    counts = rng.poisson(rate).astype(np.float32)
    counts[:, GENES.index(SIGNATURE["constant"])] = 2.0
    row = int(rng.integers(0, N_OBS))
    # log1p in float64, rounded once to float32 (numpy's float32 log1p differs in its last bit between CPUs, which the byte hash would show)
    x = np.log1p(counts.astype(np.float64)).astype(np.float32)
    for arr in (counts, x):
        arr[row, GENES.index(SIGNATURE["non_finite"])] = np.nan
    return x, counts


def build_data(seed=SEED):
    """One build; two builds of one seed are identical. Every draw is from one ``default_rng(seed)``, in the order below."""
    rng = np.random.default_rng(seed)
    index = [f"cell_{i:04d}" for i in range(N_OBS)]
    population = _categorical(rng, (4000, 3000, 2000), POPULATIONS)
    signed = rng.normal(0.0, 1.0, N_OBS)
    signed[rng.choice(N_OBS, 450, replace=False)] = 0.0
    obs = pd.DataFrame({
        "population": population,
        "measure": _measure(rng),
        "signed": signed,
        "ties": _ties(rng),
        "levels70": _categorical(rng, np.bincount(np.arange(N_OBS) % 70), [f"level_{i:02d}" for i in range(70)]),
        "levels300": _categorical(rng, np.bincount(np.arange(N_OBS) % 300), [f"level_{i:03d}" for i in range(300)]),
        "rare": _categorical(rng, (4000, 3000, 1999, 1), (*POPULATIONS, "singleton")),
        "with_na": _categorical(rng, (3600, 2700, 1800, 900), (*POPULATIONS, None)),
        "weights": _weights(rng),
    }, index=index)
    x, counts = _expression(rng, population)
    umap = rng.normal(0, 1, (N_OBS, 2)).astype(np.float32)
    return PlotData(obs, x, counts, {"X_umap": umap})


@lru_cache(maxsize=4)
def make_data(seed=SEED):
    return build_data(seed)


def fixture_subset(n=SUBSET_N, seed=SUBSET_SEED):
    """The rows of the subset ``{n, seed}`` as the product takes it: the ``n`` rows with the smallest ``subset.rank_keys``, sorted."""
    from annzarro.core import subset
    return np.sort(np.argsort(subset.rank_keys(N_OBS, seed), kind="stable")[:n]).astype(np.int64)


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


def store_set(path, document, name="stored"):
    """Write ``document`` into the store at ``path`` as its default set (``name``, replacing one of that name) and return ``"dataset:<name>"``:
    what the tools pass for a set the dataset stores. ``path`` is a copy of the fixture that the test owns."""
    import os
    from annzarro.core import dataset_panel_sets
    dataset_panel_sets.save_set(str(path), name, document, overwrite=True, default=True, state_dir=os.path.join(os.path.dirname(str(path)), "state"))
    return f"dataset:{name}"
