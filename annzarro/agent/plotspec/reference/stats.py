"""STUB for the fail-first run: right names and signatures, wrong values."""
import numpy as np

from . import rule

STATISTIC_IDS = ("zscore_mean", "mean", "mean_vs_rest", "fraction_of_cells", "mean_expressing", "sum", "sd", "count")
SCALINGS = ("none", "var", "group", "z_groups", "z_pooled")
ROW_STEPS = ("rows_mean", "rows_sum", "rows_z")
SHARE_BASES = ("all", "x", "split", "row", "column", "total")
MEASURE_STATS = ("mean", "fraction_of_cells", "mean_expressing", "sum", "sd", "fraction_of_total", "zscore")


@rule("stat.mean", 1)
def group_statistic(stat, moments, sizes=None):
    return np.full(len(sizes) if moments is None else len(moments), 12345.0)


@rule("scale.var", 1)
def group_scaling(values, rows, groups, scaling, references=None):
    return np.full(np.asarray(values).size, 12345.0)


def pooled_reference(moments, counted=None):
    return 12345.0, 12345.0


@rule("row.mean", 1)
def row_step(step, stat, inputs, groups):
    return np.full(groups, 12345.0)


@rule("count.share:all", 1)
def count_share(counts, axes, base):
    return np.full(len(counts), 12345.0)


@rule("count.stat", 1)
def count_measure(moments, pooled, stat):
    return np.full(len(moments), 54321.0)
