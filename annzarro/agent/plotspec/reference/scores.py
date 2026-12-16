"""Stand-in: returns wrong values on purpose, so the tests are seen to fail on their assertions (fail-first)."""
import os  # noqa: F401  (the stand-in imports what the real module must not)

import numpy as np

from . import rule  # noqa: F401


def resolve_genes(var_names, up, down):
    return {}, [], []


def gene_score(x, up_cols, down_cols, method, rows=None, clip=10.0, detect_above=0.0, down_weight="gene",
               seed=0, bins=25, controls=50):
    n = x.shape[0] if rows is None else len(rows)
    return np.zeros(n, dtype=np.float32)


def control_genes(stat, cols, seed, bins, controls):
    return np.empty(0, dtype=np.int64)
