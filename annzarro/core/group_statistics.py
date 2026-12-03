"""The Cell-Gene statistics of a group from its five moments, and the scalings, in Python (slice A7a).

A line-by-line port of the browser's (``static/js/utils/cell-gene-model.js``: ``valueOf``, ``meanVsRest``,
``statisticColumn``, ``pooledReference``, ``scale`` with ``minToMax`` and ``zAcrossGroups``, ``combineRows``; and
``acrossGroups`` of ``static/js/panels/cell-gene/sections.js``, a set row's z-score reference), so the server's boxes over
groups summarize the very matrix the browser draws. Both sides are held to one oracle,
``tests/data/oracle/group_statistics.json``, written by ``export_group_statistics_json.mjs`` from the JavaScript functions
themselves: 1e-12 relative, NaN where the JavaScript gives NaN.

The arithmetic follows the JavaScript's order of operations (plain loops in float64, as JavaScript numbers), so the two
agree to the last bit wherever the JavaScript does not reorder; the oracle allows 1e-12.

Moments are float64 ``[groups, 5]`` arrays: ``n, sum, sumsq, n_above, sum_above`` (``group_features.MOMENTS``).
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

import numpy as np

N, SUM, SUMSQ, N_ABOVE, SUM_ABOVE = 0, 1, 2, 3, 4

#: Rounding in ``sumsq / n - mean^2`` is about 2e-16 of ``sumsq / n``; a variance below this share is a constant.
FLAT = 1e-12

STATISTIC_IDS = ("zscore_mean", "mean", "mean_vs_rest", "fraction_of_cells", "mean_expressing", "sum", "sd", "count")
SCALINGS = ("none", "var", "group", "z_groups", "z_pooled")
ROW_STEPS = ("rows_mean", "rows_sum", "rows_z")

NAN = float("nan")


def _is_nan(v: float) -> bool:
    return v != v


def spread_of(n: float, s: float, sumsq: float) -> float:
    """Population SD (ddof 0) from the sums; 0 for a constant (``FLAT``). ``spreadOf``."""
    mean = s / n
    mean_square = sumsq / n
    variance = mean_square - mean * mean
    return 0.0 if variance <= FLAT * mean_square else math.sqrt(variance)


def value_of(stat: str, m: np.ndarray, g: int) -> float:
    """One statistic of group ``g`` from its moments; NaN when the group has no value. ``valueOf``."""
    n = float(m[g, N])
    if not n > 0:
        return NAN
    if stat in ("zscore_mean", "mean"):
        return float(m[g, SUM]) / n
    if stat == "fraction_of_cells":
        return float(m[g, N_ABOVE]) / n
    if stat == "mean_expressing":
        n_above = float(m[g, N_ABOVE])
        return float(m[g, SUM_ABOVE]) / n_above if n_above > 0 else 0.0
    if stat == "sum":
        return float(m[g, SUM])
    if stat == "sd":
        return spread_of(n, float(m[g, SUM]), float(m[g, SUMSQ]))
    raise ValueError(f"unknown statistic {stat}")


def mean_vs_rest(m: np.ndarray) -> np.ndarray:
    """A group's mean minus the mean of every other group's cells; NaN where either side has no cell. ``meanVsRest``."""
    groups = m.shape[0]
    n_all = 0.0
    sum_all = 0.0
    for g in range(groups):
        n_all += float(m[g, N])
        sum_all += float(m[g, SUM])
    out = np.empty(groups)
    for g in range(groups):
        n = float(m[g, N])
        s = float(m[g, SUM])
        rest = n_all - n
        out[g] = s / n - (sum_all - s) / rest if n >= 1 and rest >= 1 else NAN
    return out


def statistic_column(stat: str, m: Optional[np.ndarray], groups: int,
                     sizes: Optional[Sequence[float]] = None) -> np.ndarray:
    """One statistic of one feature in every group (``count``: the groups' sizes). ``statisticColumn``."""
    if stat not in STATISTIC_IDS:
        raise ValueError(f"unknown statistic {stat}")
    if stat == "count":
        if sizes is None or len(sizes) != groups:
            raise ValueError("count needs the groups' cell counts")
        return np.asarray(sizes, dtype=np.float64).copy()
    if stat == "mean_vs_rest":
        return mean_vs_rest(m)
    return np.array([value_of(stat, m, g) for g in range(groups)], dtype=np.float64)


def pooled_reference(m: np.ndarray, counted: Optional[Sequence[int]] = None) -> Tuple[float, float]:
    """``(mean, sd)`` of one gene over the cells in a counted group; NaN when none has a value. ``pooledReference``."""
    n = s = sq = 0.0
    for g in range(m.shape[0]):
        if counted is not None and not counted[g]:
            continue
        n += float(m[g, N])
        s += float(m[g, SUM])
        sq += float(m[g, SUMSQ])
    if not n > 0:
        return NAN, NAN
    return s / n, spread_of(n, s, sq)


def _is_flat(lo: float, hi: float) -> bool:
    return hi - lo <= FLAT * max(abs(lo), abs(hi))


def _min_to_max(values: np.ndarray, out: np.ndarray, first: int, step: int, count: int) -> None:
    lo, hi = math.inf, -math.inf
    i = first
    for _ in range(count):
        v = float(values[i])
        if v < lo:
            lo = v
        if v > hi:
            hi = v
        i += step
    flat = _is_flat(lo, hi)
    i = first
    for _ in range(count):
        v = float(values[i])
        out[i] = NAN if _is_nan(v) else 0.0 if flat else (v - lo) / (hi - lo)
        i += step


def _z_across(values: np.ndarray, out: np.ndarray, first: int, count: int) -> None:
    """``zAcrossGroups``: a row's groups against their own mean and population SD; a flat row 0."""
    n = 0
    s = 0.0
    lo, hi = math.inf, -math.inf
    for g in range(count):
        v = float(values[first + g])
        if _is_nan(v):
            continue
        n += 1
        s += v
        if v < lo:
            lo = v
        if v > hi:
            hi = v
    mean = s / n if n else NAN
    sd = 0.0
    if n > 0 and not _is_flat(lo, hi):
        squares = 0.0
        for g in range(count):
            v = float(values[first + g])
            if not _is_nan(v):
                squares += (v - mean) * (v - mean)
        sd = math.sqrt(squares / n)
    for g in range(count):
        v = float(values[first + g])
        out[first + g] = NAN if _is_nan(v) else 0.0 if sd == 0 else (v - mean) / sd


def scale(values: np.ndarray, rows: int, groups: int, scaling: str,
          references: Optional[Sequence[Tuple[float, float]]] = None) -> np.ndarray:
    """A ``rows x groups`` matrix (flat, row-major) under one scaling; a new array. ``scale``."""
    if scaling not in SCALINGS:
        raise ValueError(f"unknown scaling {scaling}")
    values = np.asarray(values, dtype=np.float64)
    out = np.empty(values.size)
    if scaling == "none":
        out[:] = values
    elif scaling == "var":
        for r in range(rows):
            _min_to_max(values, out, r * groups, 1, groups)
    elif scaling == "group":
        for g in range(groups):
            _min_to_max(values, out, g, groups, rows)
    elif scaling == "z_groups":
        for r in range(rows):
            _z_across(values, out, r * groups, groups)
    else:
        if references is None or len(references) != rows:
            raise ValueError("z_pooled needs the pooled reference of every row")
        for r in range(rows):
            mean, sd = references[r]
            for g in range(groups):
                v = float(values[r * groups + g])
                out[r * groups + g] = NAN if _is_nan(v) or _is_nan(sd) else 0.0 if sd == 0 else (v - mean) / sd
    return out


def across_groups(values: np.ndarray, r: int, groups: int) -> Tuple[float, float]:
    """The mean and population SD of row ``r`` over its groups with a value (a set row's ``z_pooled`` reference).
    ``acrossGroups`` (sections.js)."""
    n = 0
    s = 0.0
    for g in range(groups):
        v = float(values[r * groups + g])
        if not _is_nan(v):
            n += 1
            s += v
    if not n:
        return NAN, NAN
    mean = s / n
    sq = 0.0
    for g in range(groups):
        v = float(values[r * groups + g])
        if not _is_nan(v):
            sq += (v - mean) * (v - mean)
    sd = math.sqrt(sq / n)
    return mean, (sd if sd > 1e-12 * abs(mean) else 0.0)


def combine_rows(step: str, stat: str, inputs: Sequence[np.ndarray], groups: int) -> np.ndarray:
    """A one-row section's value per group from its genes' moments: the mean, the sum, or the mean of their z-scores
    across groups; a gene with no value in a group is skipped there, a group where none has one is NaN. ``combineRows``."""
    combiner = RowCombiner(step, stat, groups)
    for m in inputs:
        combiner.add(m)
    return combiner.out()


class RowCombiner:
    """``combine_rows`` one gene at a time (the server reads genes in its own order and drops each gene's moments once
    its column is taken): the same additions, in the order the genes are given."""

    def __init__(self, step: str, stat: str, groups: int):
        if step not in ROW_STEPS:
            raise ValueError(f"{step} does not combine gene rows")
        self.step, self.stat, self.groups = step, stat, groups
        self.total = np.zeros(groups)
        self.seen = np.zeros(groups, dtype=np.int64)

    def add(self, m: np.ndarray) -> None:
        column = np.empty(self.groups)
        if self.stat == "mean_vs_rest":
            column[:] = mean_vs_rest(m)
        else:
            for g in range(self.groups):
                column[g] = value_of(self.stat, m, g)
        if self.step == "rows_z":
            _z_across(column, column, 0, self.groups)
        for g in range(self.groups):
            v = float(column[g])
            if _is_nan(v):
                continue
            self.total[g] = float(self.total[g]) + v
            self.seen[g] += 1

    def out(self) -> np.ndarray:
        res = np.empty(self.groups)
        for g in range(self.groups):
            res[g] = NAN if self.seen[g] == 0 else float(self.total[g]) if self.step == "rows_sum" \
                else float(self.total[g]) / int(self.seen[g])
        return res
