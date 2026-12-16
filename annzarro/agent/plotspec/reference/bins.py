"""Stub: wrong values on purpose, so that the tests fail on their assertions first."""
import numpy as np

from . import rule


@rule("bin.equal_width", 1)
@rule("bin.equal_count", 1)
@rule("bin.log", 1)
@rule("bin.manual", 1)
@rule("bin.categories", 1)
def bin_edges(values, recipe):
    if recipe.get("method") == "spline":
        raise ValueError("spline")
    return {"edges": np.zeros(3), "range": None, "bins_made": 0, "degenerate": True, "value": 0.0, "edges_n": -1,
            "n_zero": -1, "n_no_value": -1, "has_negative": True}


def bin_index(values, edges, recipe):
    return np.zeros(len(values), dtype=np.uint16), {}


@rule("subset.rank", 1)
def subset_rows(n_obs, n, seed, eligible, part=0, balance=None):
    return np.zeros(0, dtype=np.int64)


def array_sha256(array, dtype):
    return ""
