"""Reference functions of the statistics, the scalings, a one-row section's gene step and the Cell Count's values.

Each function is the definition of its rules in Python and equals the page number for number (static/js/utils/cell-gene-model.js and
count-plot-model.js; the tests hold them to the page's own vectors, to ``annzarro.core.group_statistics`` and to a derivation from raw cells).

Moments are float64 ``[groups, 5]`` arrays: ``n, sum, sumsq, n_above, sum_above`` of the finite values of a gene in each group. The sums are
plain loops in float64, in the page's order, so that the two agree to the last bit; numpy's pairwise sums would not.

Two spreads, never one function for both. The Cell-Gene's SD (``group_statistic("sd")``) is 0 where the variance is below 1e-12 of the mean
square (a constant gene is never given the 1e-8 that rounding leaves). The Cell Count's (``count_measure(..., "sd")``) has no such rule: the
root of the variance, with a variance below 0 taken as 0. Its z-score is 0 where the pool's SD is not above 0, and its "% of total" is
100 times the row's sum over the pool's.
"""
import math

import numpy as np

from . import rule

N, SUM, SUMSQ, N_ABOVE, SUM_ABOVE = 0, 1, 2, 3, 4

#: Rounding in ``sumsq / n - mean^2`` is about 2e-16 of ``sumsq / n``; a variance below this share of it is a constant (the page's FLAT)
FLAT = 1e-12

STATISTIC_IDS = ("zscore_mean", "mean", "mean_vs_rest", "fraction_of_cells", "mean_expressing", "sum", "sd", "count")
SCALINGS = ("none", "var", "group", "z_groups", "z_pooled")
ROW_STEPS = ("rows_mean", "rows_sum", "rows_z")
SHARE_BASES = ("all", "x", "split", "row", "column", "total")
MEASURE_STATS = ("mean", "fraction_of_cells", "mean_expressing", "sum", "sd", "fraction_of_total", "zscore")

#: The input of the table that each share base holds fixed (the page's BASE_AXIS); `all` and `total` hold none
_BASE_AXIS = {"x": "x", "column": "x", "split": "split", "row": "y"}

NAN = float("nan")


def _is_nan(v):
    return v != v


def _spread_of(n, s, sumsq):
    """Population SD (ddof 0) from the sums; 0 for a constant (``FLAT``). The page's ``spreadOf``."""
    mean = s / n
    mean_square = sumsq / n
    variance = mean_square - mean * mean
    return 0.0 if variance <= FLAT * mean_square else math.sqrt(variance)


def _value_of(stat, m, g):
    """One statistic of group ``g`` from its moments; NaN when the group has no cell with a value. The page's ``valueOf``."""
    n = float(m[g, N])
    if not n > 0:
        return NAN
    if stat in ("zscore_mean", "mean"):          # zscore_mean: the moments are those of the z-scored gene (the server's transform), a mean
        return float(m[g, SUM]) / n
    if stat == "fraction_of_cells":
        return float(m[g, N_ABOVE]) / n
    if stat == "mean_expressing":
        n_above = float(m[g, N_ABOVE])
        return float(m[g, SUM_ABOVE]) / n_above if n_above > 0 else 0.0
    if stat == "sum":
        return float(m[g, SUM])
    if stat == "sd":
        return _spread_of(n, float(m[g, SUM]), float(m[g, SUMSQ]))
    raise ValueError(f"unknown statistic {stat}")


def _mean_vs_rest(m):
    """A group's mean minus the mean of every other group's cells (the groups of ``m``: one turned off is not in it); NaN where either side has
    no cell. The page's ``meanVsRest``."""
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


def _moments(moments):
    return np.asarray(moments, dtype=np.float64).reshape(-1, 5)


@rule("stat.zscore_mean", 1)
@rule("stat.mean", 1)
@rule("stat.mean_vs_rest", 1)
@rule("stat.fraction_of_cells", 1)
@rule("stat.mean_expressing", 1)
@rule("stat.sum", 1)
@rule("stat.sd", 1)
@rule("stat.count", 1)
@rule("row.zscore_mean", 1)
@rule("row.fraction_of_cells", 1)
@rule("row.count", 1)
@rule("row.downMean", 1)
def group_statistic(stat, moments, sizes=None):
    """One statistic of one gene in every group, a float64 array; NaN where a group has no value. ``count`` reads ``sizes`` (the groups' cell
    counts) and no moments. ``mean_vs_rest`` takes the rest over the groups given. The page's ``statisticColumn``."""
    if stat not in STATISTIC_IDS:
        raise ValueError(f"unknown statistic {stat}")
    if stat == "count":
        if sizes is None:
            raise ValueError("count needs the groups' cell counts")
        return np.array(sizes, dtype=np.float64)
    m = _moments(moments)
    if stat == "mean_vs_rest":
        return _mean_vs_rest(m)
    return np.array([_value_of(stat, m, g) for g in range(m.shape[0])], dtype=np.float64)


def pooled_reference(moments, counted=None):
    """``(mean, sd)`` of one gene over the cells of the groups that count (``counted``: 1 for a group that does, every group when absent), summed
    from the groups' moments; NaN, NaN when no counted group has a cell. The page's ``pooledReference``."""
    m = _moments(moments)
    n = s = sq = 0.0
    for g in range(m.shape[0]):
        if counted is not None and not counted[g]:
            continue
        n += float(m[g, N])
        s += float(m[g, SUM])
        sq += float(m[g, SUMSQ])
    if not n > 0:
        return NAN, NAN
    return s / n, _spread_of(n, s, sq)


def _is_flat(lo, hi):
    return hi - lo <= FLAT * max(abs(lo), abs(hi))


def _min_to_max(values, out, first, step, count):
    """Min to max over ``count`` entries from ``first`` by ``step``, written into ``out``; flat gives 0, NaN stays NaN."""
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


def _z_across(values, out, first, count):
    """One row's groups against their own mean and population SD; a flat row gives 0, a group with no value stays NaN. The page's ``zAcrossGroups``."""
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


@rule("scale.none", 1)
@rule("scale.var", 1)
@rule("scale.group", 1)
@rule("scale.z_groups", 1)
@rule("scale.z_pooled", 1)
def group_scaling(values, rows, groups, scaling, references=None):
    """A ``rows x groups`` matrix (flat, row-major, NaN for no value) under one scaling, as a new float64 array. ``var``: each row min to max;
    ``group``: each column min to max; ``z_groups``: each row against its own mean and population SD; ``z_pooled``: each row against its
    ``references[row]``, a ``(mean, sd)`` from ``pooled_reference``. Groups with no value are skipped in every bound and stay NaN; a constant
    line gives 0; nothing is clipped. The page's ``scale``."""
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


@rule("row.mean", 1)
@rule("row.mean_vs_rest", 1)
@rule("row.mean_expressing", 1)
@rule("row.sum", 1)
@rule("row.sd", 1)
def row_step(step, stat, inputs, groups):
    """The one value per group of a one-row section that combines its gene rows: each gene's ``stat`` per group (``inputs``: the genes' moments,
    one array each), then over the genes the mean (``rows_mean``), the sum (``rows_sum``), or the mean of each gene's z-score across the groups
    (``rows_z``: population SD, a flat row 0). A gene with no value in a group is skipped there; a group where none has one is NaN, never 0.
    The page's ``combineRows``; its rule for each statistic (``ROW_RULE``) says which step a statistic takes."""
    if step not in ROW_STEPS:
        raise ValueError(f"{step} does not combine gene rows")
    if stat == "count" or stat not in STATISTIC_IDS:
        raise ValueError(f"unknown statistic {stat}")
    total = [0.0] * groups
    seen = [0] * groups
    for genes_moments in inputs:
        m = _moments(genes_moments)
        column = np.empty(groups)
        if stat == "mean_vs_rest":
            column[:] = _mean_vs_rest(m)
        else:
            for g in range(groups):
                column[g] = _value_of(stat, m, g)
        if step == "rows_z":
            _z_across(column, column, 0, groups)
        for g in range(groups):
            v = float(column[g])
            if _is_nan(v):
                continue
            total[g] += v
            seen[g] += 1
    out = np.empty(groups)
    for g in range(groups):
        out[g] = NAN if seen[g] == 0 else total[g] if step == "rows_sum" else total[g] / seen[g]
    return out


@rule("count.share:all", 1)
@rule("count.share:x", 1)
@rule("count.share:split", 1)
@rule("count.share:row", 1)
@rule("count.share:column", 1)
@rule("count.share:total", 1)
def count_share(counts, axes, base):
    """Each table row's count as a fraction of its base's total (float64; NaN where the base is empty). ``counts``: the table's counts in the
    engine's order, first input slowest; ``axes``: the table's inputs, ``[{"input": "x", "levels": 3}, ...]``. ``all`` and ``total`` are every
    counted cell; ``x`` and ``column`` the rows with the same level of the ``x`` input, ``split`` of ``split``, ``row`` of ``y``; a base on an
    input the table lacks is the total. The page's ``shareValues``."""
    if base not in SHARE_BASES:
        raise ValueError(f"unknown share base {base}")
    counts = np.asarray(counts, dtype=np.float64)
    rows = counts.size
    dims = [int(a["levels"]) for a in axes]
    total = 0.0
    for r in range(rows):
        total += float(counts[r])
    out = np.full(rows, NAN)
    held = [i for i, a in enumerate(axes) if a["input"] == _BASE_AXIS.get(base)]
    if not held:
        for r in range(rows):
            if total > 0:
                out[r] = float(counts[r]) / total
        return out
    axis = held[0]
    stride = 1
    for d in dims[axis + 1:]:
        stride *= d
    sums = [0.0] * dims[axis]
    for r in range(rows):
        sums[(r // stride) % dims[axis]] += float(counts[r])
    for r in range(rows):
        base_total = sums[(r // stride) % dims[axis]]
        if base_total > 0:
            out[r] = float(counts[r]) / base_total
    return out


def _at_least_0(x):
    """``Math.max(0, x)``: a NaN stays NaN."""
    return x if _is_nan(x) else max(0.0, x)


@rule("count.stat", 1)
@rule("count.fraction_of_total", 1)
@rule("count.zscore", 1)
def count_measure(moments, pooled, stat):
    """A statistic of the Cell Count's measure, one value per table row (NaN where a row has no cell with a value). ``moments``: the rows'
    ``[n, sum, sumsq, n_above, sum_above]``; ``pooled``: ``(n, sum, sumsq)`` of every cell the grid counts, the cells in no bar included, or
    None. ``sd`` is the root of the variance with no flat rule; ``zscore`` puts the row's mean against the pool's mean and population SD (0 where
    that SD is not above 0); ``fraction_of_total`` is 100 times the row's sum over the pool's (NaN where the pool's sum is 0 or not finite).
    The page's ``measureValues``."""
    if stat not in MEASURE_STATS:
        raise ValueError(f"unknown measure statistic {stat}")
    m = _moments(moments)
    pool_n, pool_sum, pool_sumsq = pooled if pooled is not None else (0.0, 0.0, 0.0)
    pool_mean = pool_sum / pool_n if pooled is not None and pool_n > 0 else NAN
    pool_sd = math.sqrt(_at_least_0(pool_sumsq / pool_n - pool_mean * pool_mean)) if pooled is not None and pool_n > 0 else NAN
    out = np.full(m.shape[0], NAN)
    for r in range(m.shape[0]):
        n = float(m[r, N])
        if not n > 0:
            continue
        mean = float(m[r, SUM]) / n
        if stat == "mean":
            out[r] = mean
        elif stat == "sum":
            out[r] = float(m[r, SUM])
        elif stat == "fraction_of_cells":
            out[r] = float(m[r, N_ABOVE]) / n
        elif stat == "mean_expressing":
            out[r] = float(m[r, SUM_ABOVE]) / float(m[r, N_ABOVE]) if float(m[r, N_ABOVE]) > 0 else 0.0
        elif stat == "fraction_of_total":
            out[r] = (100 * float(m[r, SUM])) / pool_sum if pooled is not None and pool_sum != 0 and math.isfinite(pool_sum) else NAN
        elif stat == "sd":
            out[r] = math.sqrt(_at_least_0(float(m[r, SUMSQ]) / n - mean * mean))
        else:
            out[r] = (mean - pool_mean) / pool_sd if pool_sd > 0 else 0.0
    return out
