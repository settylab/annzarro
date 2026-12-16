"""STUB"""
import numpy as np

from . import rule

AXES = {"1d": (1, 2), "2d": (2, 3), "categorical": (1, 3), "sets": (2, 16)}
SMALL_KEY = "@small"


@rule("count.count", 1)
@rule("grid.counts", 1)
def cell_grid(codes, levels, mode="categorical", mask=None):
    shape = [len(v) for v in levels]
    n = len(codes[0]) if len(codes) else 0
    return {"counts": np.zeros(int(np.prod(shape)), dtype=np.uint32), "shape": shape, "cells_counted": 0, "cells_shown": n}


@rule("groups.build", 1)
def group_cells(codes, levels, small=None, separator=" | ", visible=None, mask=None):
    n = len(codes[0]) if len(codes) else 0
    return {"groups": [], "keys": [], "sizes": [], "cells_grouped": 0, "codes": np.full(n, -1, dtype=np.int32),
            "shown": [], "n_small": 0, "n_small_cells": 0}
