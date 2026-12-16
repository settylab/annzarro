"""STUB (fail first): every function returns a plausible wrong value."""
import math

import numpy as np

from . import rule

NAN = float("nan")


@rule("order.levels", 1)
def level_order(kind, *, levels=None, listed=None, level_of_row=None, values=None, sort=None, reverse=False, sizes=None, collected=None,
                base=None, sort_groups=False, n=None, set_order=None, names=None, states=None):
    size = {"axis": lambda: len(levels), "groups": lambda: len(sizes), "sets": lambda: n}[kind]()
    return list(range(size))


@rule("count.top_level", 1)
def count_top_level(cells, rows, n_levels):
    return {"level": [-1] * rows, "share": [NAN] * rows, "held": [0] * n_levels}


@rule("bar.height", 1)
def bar_height(counts, axes, moments=None, pooled=None, *, value=None, measure_stat=None, height=None, arrangement=None, mode="bar"):
    return [float(c) for c in counts]


def _arrangement_shown(mode, stored):
    return stored or "stack"


@rule("count.range", 1)
def count_range(minimum=None, maximum=None, center=None, *, diverging=False, data_range=None):
    return {"lo": None, "hi": None, "mid": None}


@rule("sets.regions", 1)
def set_regions(counts, axes, shown, *, mode="upset", names=None, states=None, set_order=None, sort=None, top=None, min_size=None, sort_reverse=False):
    return {"universe": 0, "in_none": 0, "order": [], "set_index": [], "set_size": [], "regions": [], "shown": [], "hidden": {"regions": 0, "cells": 0, "share": 0},
            "region_sizes": []}


def bandwidth_of(sigma, n, dims, adjust=None, step=1.0):
    return {"scott": 0.0, "raw": 0.0, "h": 0.0, "floored": False}


@rule("density.kde", 1)
def density_bandwidth(values, dims=1, adjust=1.0, bins=512, stored_range=None):
    return {"n": 0, "sigma": 0.0, "scott": 0.0, "quantiles": [0.0, 0.0], "range": [0.0, 0.0], "step": 0.0, "bandwidth": 0.0, "floored": False}


def density_smooth(counts, step, h, shape=None):
    return [0.0] * len(counts)


def pie_slices(levels, counts, slice_min=None, slices_max=None, bins=False):
    return {"total": 0, "runs": [], "other": []}


def count_table(mode, inputs, axes, counts, measures=None, *, value_kind=None, rings=False, slice_min=None, slices_max=None, counted=None):
    return {"rows": 0, "axes": [], "dims": [], "stride": [], "count": [], "moments": None, "total": 0, "counted": 0, "no_value": {}, "pooled": None, "off": None,
            "top": None}
