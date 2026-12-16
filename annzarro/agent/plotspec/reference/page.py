"""STUB: plausible wrong values, to be replaced (fail-first protocol)."""
import numpy as np

from . import rule

DIVERGING_SCALES = ("RdBu", "Picnic", "Bluered")
GROUP_COLOURS = 64


@rule("color.log10", 1)
def log_color_values(values, floor=None):
    v = np.asarray(values, dtype=np.float64)
    return np.zeros(v.shape), floor


@rule("color.domain", 1)
def color_domain(values, color_min=None, color_max=None, locked=False, center=False, hide_outliers=False, log=False,
                 units="drawn", first_load=False, locked_limits=None, keep=None):
    return 0.0, 1.0


@rule("points.drop", 1)
def drawn_points(x, y, z=None, color=None, colour_kind="numerical", hide_nan=False, hide_outliers=False,
                 color_min=None, color_max=None):
    n = len(x)
    return {"mask": np.ones(n, dtype=bool), "drawn": n, "no_xyz": 0, "no_color": 0, "outliers": 0, "color_nan": 0, "color_outliers": 0}


@rule("draw.order", 1)
def draw_order(colors, scale=None, centred=False, color_min=None, color_max=None, by_color=True, three_d=False):
    return np.arange(len(colors), dtype=np.int64)[::-1]


@rule("cellgene.range", 1)
def color_range(values, rows=None, color_min=None, color_max=None, center=None):
    return 0.0, 1.0


def categorical_colours(values, categories=None, palette="uns", stored=None, palette_colours=None,
                        default_colours=None, rank_of=None):
    return {"levels": [], "cells": [], "colours": [], "source": "default", "grouped": False, "rank": None,
            "group": None, "groups": [], "missing": 0}
