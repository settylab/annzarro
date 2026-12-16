"""Reference functions of the Cell Count's page math: the table of a grid, the order of its levels, a bar's height, the colour scale's range,
the regions of a set plot, a density's bandwidth and smoothing, and a pie's thin slices.

Each function is the definition of its rule in Python and equals the page number for number (static/js/utils/count-plot-model.js,
set-plot-model.js, set-order.js, cell-gene-order.js, pie-slices.js, kde.js and static/js/panels/cell-count/colour.js); the tests hold them to
vectors the page's own code writes, and a density's n, sigma, quantiles and range to ``annzarro.core.cell_grid``, which computes them.

A table is a dict of plain lists (the page's columnar table): ``counts`` and the five moments ``[n, sum, sumsq, n_above, sum_above]`` per row
in the engine's order, the first input slowest. The sums are plain loops in float64, in the page's order, so that the two agree to the last bit.

Rules (``@rule`` below): ``order.levels``, ``count.top_level``, ``bar.height``, ``count.range``, ``sets.regions``, ``density.kde``, ``pie.slices`` and
``count.table`` (the levels, the padding and the order of a table's rows, the cells with no value and the groups turned off, the pie's @other).
Unmarked, because no rule owns them: ``bandwidth_of`` (the page's bandwidth from sigma and n) and ``density_smooth`` (the Gaussian smoothing of
binned counts; the registry's ``density`` output of ``density.kde`` is its summary).

Gaps, said once: a set plot's ``color`` (an UpSet bar coloured by a share or a statistic) is not computed; the arrangement ``fill``
makes the height the share of the x level, which the page leaves to Plotly (``barnorm: 'fraction'``), so no page vector holds it.

The order of sets by name is an INPUT, not computed here. The page orders names with ``Intl.Collator('en', {numeric: true, sensitivity: 'base'})``
(ICU's collation: it compares character by character, a digit run by value, case and accents ignored, punctuation and spaces by ICU's own table), and
this module does not imitate it (a first try, digit runs as tuples, ordered ``B2``/``B cells``, ``CD 8``/``CD4 T`` and ``set 1``/``set1`` the
other way round from the page, which puts the space before the digit). ``name_rank`` is the evaluator's one number per set: ``name_rank[i]`` is the 0-based rank of ``names[i]`` among the
distinct names the collator tells apart (two names it compares equal, such as ``B`` and ``b``, share a rank; the empty name is the name of a set with
none). In pseudocode: sort the distinct names by ``collator.compare`` and number the classes 0, 1, 2 ...; an evaluator takes it from the page's
collator (or from any ICU ``en`` numeric, base-strength collator). The vectors take it from the page's own ``displayOrder``.
"""
import itertools
import math
from functools import cmp_to_key

import numpy as np

from . import rule

NAN = float("nan")

#: A table's moments: ``n, sum, sumsq, n_above, sum_above`` of the finite values of a row (the page's N, SUM, SUMSQ, N_ABOVE, SUM_ABOVE)
N, SUM, SUMSQ, N_ABOVE, SUM_ABOVE = 0, 1, 2, 3, 4
MOMENTS = 5

#: The input of the table that each share base holds fixed (the page's BASE_AXIS); `all` and `total` hold none
_BASE_AXIS = {"x": "x", "column": "x", "split": "split", "row": "y"}
_SHARE_BASES = ("all", "x", "split", "row", "column", "total")
_MEASURE_STATS = ("mean", "sum", "fraction_of_cells", "mean_expressing", "fraction_of_total", "sd", "zscore")

#: kde.js: the bandwidth never goes below this many grid steps; the kernel is cut at this many bandwidths
FLOOR_STEPS = 1.5
CUT_SIGMAS = 5

#: pie-slices.js: a slice under this share of the pie is collected unless the plot stores another; the limits of the stored percent and count
PIE_MIN_SHARE = 0.005
SLICE_MIN = (0, 5)
SLICES_MAX = (2, 200)

#: The modes whose colour scale takes the midpoint-0 fallback of a z-score colour (colour.js ``scaleFallbackOf``; ``3d`` is the config's ``view``)
_FALLBACK_MODES = ("hist2d", "heatmap", "3d")

#: The modes that draw the groups of a grouping that have no cell shown (count-plot-model.js PAD_MODES)
_PAD_MODES = ("bar", "heatmap")

#: cell-grouping reserved level ids (level-id.js RESERVED)
_NA, _ZERO, _OTHER, _IN = "@na", "@zero", "@other", "@in"


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _is_nan(v):
    return v != v


# --- the order of levels ----------------------------------------------------------------------------------------------------------------

def _base_order(levels, listed, n):
    """The order an axis's levels come in before the plot's own sort: the grouping's listed order (a level once, a listed id the axis lacks skipped),
    then the levels it does not list in the engine's order. The page's ``baseOrder``."""
    if not isinstance(listed, list):
        return list(range(n))
    at = {level_id: i for i, level_id in enumerate(levels)}
    out, used = [], set()
    for level_id in listed:
        if level_id in at and at[level_id] not in used:
            out.append(at[level_id])
            used.add(at[level_id])
    out.extend(i for i in range(n) if i not in used)
    return out


def _axis_order(levels, listed, level_of_row, values, sort, reverse):
    """The order of one axis's levels: the base order, or by height (the tallest row of each level, highest first, ties in the base order), reversed
    on request. The page's ``axisOrder``."""
    n = len(levels)
    order = _base_order(levels, listed, n)
    if sort == "height" and values is not None:
        tallest = [-math.inf] * n
        for r, level in enumerate(level_of_row):
            if values[r] > tallest[level]:                    # a NaN is never taller
                tallest[level] = values[r]
        place = {level: k for k, level in enumerate(order)}
        order.sort(key=lambda l: (-tallest[l], place[l]))
    return order[::-1] if reverse else order


def _base_of(base, size):
    """The grouping's display order as a permutation of the groups, or None when there is none, it is no permutation or it is the identity."""
    if not isinstance(base, list) or len(base) != size:
        return None
    seen, same = set(), True
    for p, g in enumerate(base):
        if isinstance(g, bool) or not isinstance(g, int) or g < 0 or g >= size or g in seen:
            return None
        seen.add(g)
        same = same and g == p
    return None if same else base


def _group_order(sizes, collected, base, sort_groups):
    """The groups of a Cell-Gene plot as indexes of the reply, in drawing order when nothing is clustered: the grouping's base order, or by cells
    (most first, ties in the base order) under ``sort_groups``, the collected group last. The page's ``bySize`` and ``effectiveBase``."""
    size = len(sizes)
    base = _base_of(base, size)
    places = base if base else list(range(size))
    n_of = [sizes[g] for g in places]
    gone = [collected[g] for g in places]
    if sort_groups:
        ids = sorted((p for p in range(size) if not gone[p]), key=lambda p: (-n_of[p], p))
        out = [0] * size
        out[:len(ids)] = ids
        if len(ids) < size:
            out[len(ids)] = size - 1
    else:
        out = list(range(size))
    return [places[p] for p in out]


def _compare(a, b):
    return (a > b) - (a < b)


def _set_order(n, set_order, name_rank, states, sizes):
    """The sets in display order, as indexes: manual, by cells (most first; a set whose size is not known waits after the others) or by name (``name_rank``,
    see the module docstring; required then); reverse turns the rule round, ties keep the array order, a set that is off sorts last. The page's
    ``displayOrder``."""
    allsets = list(range(n))
    rule_ = set_order if isinstance(set_order, dict) else {}
    by = rule_.get("by") if rule_.get("by") in ("size", "name") else None
    if not by:
        return allsets
    reverse = rule_.get("reverse") is True
    states = states or []
    state = lambda i: states[i] if i < len(states) else None
    live = [i for i in allsets if state(i) != "off"]
    off = [i for i in allsets if state(i) == "off"]
    sign = -1 if reverse else 1
    if by == "size":
        if not isinstance(sizes, list):
            return allsets
        size_of = lambda i: sizes[i] if i < len(sizes) else None
        known = sorted((i for i in live if _finite(size_of(i))), key=cmp_to_key(lambda a, b: sign * _compare(size_of(b), size_of(a)) or a - b))
        return known + [i for i in live if not _finite(size_of(i))] + off
    if not isinstance(name_rank, (list, tuple)) or len(name_rank) != n:
        raise ValueError("a set order by name needs name_rank, one rank per set (the collator's, see the module docstring)")
    live.sort(key=cmp_to_key(lambda a, b: sign * _compare(name_rank[a], name_rank[b]) or a - b))
    return live + off


@rule("order.levels", 1)
def level_order(kind, *, levels=None, listed=None, level_of_row=None, values=None, sort=None, reverse=False, sizes=None, collected=None,
                base=None, sort_groups=False, n=None, set_order=None, names=None, name_rank=None, states=None):
    """The order the levels of a Cell Count axis, the groups of a Cell-Gene plot or the sets of a Venn or UpSet are drawn in. Returns ``order``, the
    indexes in drawing order, and ``levels``, their names in that order (the axis's ``levels``, else ``names``; None when the kind has no names given).

    ``kind="axis"`` (the page's ``axisOrder``): ``levels`` the axis's level ids, ``listed`` the grouping's display order (ids, or None), ``level_of_row``
    the level index of each table row, ``values`` the height of each row (or None), ``sort`` ``"height"`` or anything else for the base order, ``reverse``.
    A level's height is its tallest row (a NaN is never taller; a level with no finite row goes last); ties keep the base order.
    ``kind="groups"`` (``createCellGeneOrder`` with nothing clustered): ``sizes`` the cells of each group, ``collected`` a flag per group for the
    collected @small group, ``base`` the grouping's order (a permutation of the groups, else ignored), ``sort_groups`` the Cell-Gene option.
    ``kind="sets"`` (``displayOrder``): ``n`` sets, ``set_order`` ``{"by": "size"|"name", "reverse": bool}`` or None, ``names`` (the shown
    names, for ``levels`` of the result), ``name_rank`` (the collator's rank of each name, required for ``by: name``), ``states`` (``"off"`` sorts
    last), ``sizes`` (None where unknown). ``kind="groups"`` and ``"sets"`` take their names from ``names``."""
    if kind == "axis":
        order = _axis_order(levels, listed, level_of_row, values, sort, reverse)
        names = levels
    elif kind == "groups":
        order = _group_order(sizes, collected, base, sort_groups)
    elif kind == "sets":
        order = _set_order(n, set_order, name_rank, states, sizes)
    else:
        raise ValueError(f"unknown kind of order {kind}")
    return {"order": order, "levels": None if names is None else [names[i] for i in order]}


# --- the top level of a row ---------------------------------------------------------------------------------------------------------------

@rule("count.top_level", 1)
def count_top_level(cells, rows, n_levels, levels=None):
    """The most frequent level of the summed-away factor in each table row (the page's ``project``). ``cells``: ``(row, factor level, count)`` for each
    cell of the grid that reaches the table, in the grid's order; ``rows`` the table's rows; ``n_levels`` the factor's levels, ``levels`` their names (optional). A tie
    goes to the first cell reaching the maximum; a row with no cell has level -1 and share NaN. Returns the page's keys: ``levels`` (the names given, or
    None), ``level`` (the index of the most frequent level, per row), ``share`` (its cells over the row's) and ``held``: 1 for each factor level with a
    cell above 0 in the table."""
    count = [0.0] * rows
    best = [0.0] * rows
    level = [-1] * rows
    held = [0] * n_levels
    for row, factor, n in cells:
        count[row] += n
        if n > 0:
            held[factor] = 1
        if n > best[row]:
            best[row] = n
            level[row] = factor
    share = [NAN] * rows
    for r in range(rows):
        if level[r] >= 0:
            share[r] = best[r] / count[r]
    return {"levels": None if levels is None else list(levels), "level": level, "share": share, "held": held}


# --- a bar's height ----------------------------------------------------------------------------------------------------------------------

def _share(counts, axes, base):
    """The page's ``shareValues``: each row's count over its base's total (NaN where the base is empty). A base that holds no input of the table
    (``all``, ``total``, an input the table lacks) is the table's total; a name that is no base raises, as ``stats.count_share`` does (the page's
    bases are closed, so no page vector reaches it)."""
    if base not in _SHARE_BASES:
        raise ValueError(f"unknown share base {base}")
    rows = len(counts)
    dims = [int(a["levels"]) for a in axes]
    total = 0.0
    for r in range(rows):
        total += float(counts[r])
    out = [NAN] * rows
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
        if sums[(r // stride) % dims[axis]] > 0:
            out[r] = float(counts[r]) / sums[(r // stride) % dims[axis]]
    return out


def _measure(moments, pooled, stat):
    """The page's ``measureValues``: a statistic of the measure per row (NaN where no cell has a value); the SD is the population SD with no flat
    rule, the z-score is 0 where the pool's SD is not above 0, ``fraction_of_total`` is 100 times the row's sum over the pool's. The unknown statistic
    raises where the page does, at the first row with a cell."""
    rows = len(moments) // MOMENTS
    pool_n, pool_sum, pool_sumsq = pooled if pooled is not None else (0.0, 0.0, 0.0)
    has_pool = pooled is not None and pool_n > 0
    pool_mean = pool_sum / pool_n if has_pool else NAN
    pool_sd = math.sqrt(max(0.0, pool_sumsq / pool_n - pool_mean * pool_mean)) if has_pool else NAN
    out = [NAN] * rows
    for r in range(rows):
        m = [float(v) for v in moments[r * MOMENTS:(r + 1) * MOMENTS]]
        n = m[N]
        if not n > 0:
            continue
        mean = m[SUM] / n
        if stat == "mean":
            out[r] = mean
        elif stat == "sum":
            out[r] = m[SUM]
        elif stat == "fraction_of_cells":
            out[r] = m[N_ABOVE] / n
        elif stat == "mean_expressing":
            out[r] = m[SUM_ABOVE] / m[N_ABOVE] if m[N_ABOVE] > 0 else 0.0
        elif stat == "fraction_of_total":
            out[r] = (100 * m[SUM]) / pool_sum if pooled is not None and pool_sum != 0 and math.isfinite(pool_sum) else NAN
        elif stat == "sd":
            out[r] = math.sqrt(max(0.0, m[SUMSQ] / n - mean * mean))
        elif stat == "zscore":
            out[r] = (mean - pool_mean) / pool_sd if pool_sd > 0 else 0.0
        else:
            raise ValueError(f"unknown measure statistic {stat}")
    return out


def _arrangement_shown(mode, stored):
    """The arrangement a Bar or a Histogram draws: the stored one (default ``stack``), a histogram's ``dodge`` as ``overlay``, a bar's ``overlay`` as
    ``dodge``. The page's ``arrangementShown``."""
    stored = stored or "stack"
    if mode == "histogram" and stored == "dodge":
        return "overlay"
    if mode != "histogram" and stored == "overlay":
        return "dodge"
    return stored


def _fill(values, axes):
    """Each bar as the share of the bars on its x level (Plotly's ``barnorm: 'fraction'``): the value over the sum of the finite values of the rows with
    the same x level; NaN where that sum is 0."""
    rows = len(values)
    dims = [int(a["levels"]) for a in axes]
    held = [i for i, a in enumerate(axes) if a["input"] == "x"]
    if not held:
        total = sum(v for v in values if _finite(v))
        return [v / total if _finite(v) and total != 0 else NAN for v in values]
    axis = held[0]
    stride = 1
    for d in dims[axis + 1:]:
        stride *= d
    sums = [0.0] * dims[axis]
    for r in range(rows):
        if _finite(values[r]):
            sums[(r // stride) % dims[axis]] += values[r]
    return [values[r] / sums[(r // stride) % dims[axis]] if _finite(values[r]) and sums[(r // stride) % dims[axis]] != 0 else NAN for r in range(rows)]


@rule("bar.height", 1)
def bar_height(counts, axes, moments=None, pooled=None, *, value=None, measure_stat=None, height=None, arrangement=None, mode="bar"):
    """What a bar or rectangle shows, one number per table row, or None where the page shows none.

    ``counts``: the table's counts; ``axes``: its inputs, ``[{"input": "x", "levels": 3}, ...]``; ``moments``: its flat moments (or None for a grid with no
    measure); ``pooled``: ``(n, sum, sumsq)`` of every cell the grid counts (or None). ``value``: the config's ``{"kind": "count"|"share"|"measure"|
    "top_level", "of": base}`` (None: the count); ``measure_stat``: the config's measure statistic (None: no measure stored, so a measure height is None).
    ``height``: a 3D bar's own height choice (``count``, ``share:<base>``, ``stat:<statistic>``; anything else is None) which replaces ``value``.
    The page's ``heightValues`` and ``heightChoiceValues``. In a flat bar or histogram (``mode``) the ``arrangement`` ``fill`` makes the height the share
    of its x level (not for a measure, which is drawn side by side)."""
    if height is not None:
        if height == "count":
            return [float(c) for c in counts]
        if height.startswith("share:"):
            return _share(counts, axes, height[len("share:"):])
        if height.startswith("stat:") and moments is not None:
            return _measure(moments, pooled, height[len("stat:"):])
        return None
    kind = (value or {}).get("kind") or "count"
    if kind == "share":
        values = _share(counts, axes, (value or {}).get("of") or "all")
    elif kind == "measure":
        if measure_stat is None or moments is None:
            return None
        values = _measure(moments, pooled, measure_stat)
    elif kind == "top_level":
        return None
    else:
        values = [float(c) for c in counts]
    if kind != "measure" and mode in ("bar", "histogram") and _arrangement_shown(mode, arrangement) == "fill":
        return _fill(values, axes)
    return values


# --- the colour scale's range -------------------------------------------------------------------------------------------------------------

@rule("count.range", 1)
def count_range(minimum=None, maximum=None, center=None, *, mode, diverging=False, data_range=None):
    """The bounds of the colour scale the page writes (``scaleKeys``'s ``zmin``, ``zmax`` and ``zmid``): ``lo``, ``hi`` and ``mid``, each None where the
    page writes none (the scale is automatic there). A limit that is not a finite number is unset. Plotly takes a limit only when both are given, so
    with one set the other is given the data's end from ``data_range`` (``[smallest, largest]`` finite value, or None); a limit past the data's end takes
    the other with it. Without a finite ``data_range`` a lone limit stands alone. A numeric ``center`` is the midpoint; a ``diverging`` colour (a
    z-score measure) with no centre has the midpoint 0, but only in the modes whose colour scale takes the fallback: ``mode`` ``"hist2d"``, ``"heatmap"`` or
    ``"3d"`` (a 3D bar plot, the config's ``view``). Every other mode (``"density"``, ``"upset"``, ``"pie"``, a flat bar ...) draws with no fallback, so
    its midpoint stays unset. The page's ``scaleFallbackOf``."""
    has_min, has_max = _finite(minimum), _finite(maximum)
    lo = minimum if has_min else None
    hi = maximum if has_max else None
    if has_min != has_max and data_range is not None and _finite(data_range[0]) and _finite(data_range[1]):
        if has_max:
            lo = min(data_range[0], maximum)
        else:
            hi = max(data_range[1], minimum)
    mid = center if _finite(center) else (0 if diverging and mode in _FALLBACK_MODES else None)
    return {"lo": lo, "hi": hi, "mid": mid}


# --- the regions of a set plot ---------------------------------------------------------------------------------------------------------------

def _compare_regions(sort, sign):
    """The order of an UpSet's bars: by cells (count, then lower degree, then set order), by degree (lowest first, then count, then set order) or by
    membership read down the matrix; ``sign`` turns the first part round, ties stay. The page's ``compareBy``."""
    if sort == "degree":
        return lambda a, b: sign * (a["degree"] - b["degree"]) or b["count"] - a["count"] or a["code"] - b["code"]
    if sort == "sets":
        def by_sets(a, b):
            for x, y in zip(a["key"], b["key"]):
                if x != y:
                    return sign * (y - x)
            return a["code"] - b["code"]
        return by_sets
    return lambda a, b: sign * (b["count"] - a["count"]) or a["degree"] - b["degree"] or a["code"] - b["code"]


@rule("sets.regions", 1)
def set_regions(counts, axes, shown, *, mode="upset", name_rank=None, states=None, set_order=None, sort=None, top=None, min_size=None, sort_reverse=False):
    """The exclusive regions of a Venn or UpSet and what the UpSet shows of them (the page's ``setPlotModel``, without a bar's colour).

    ``counts``: the sets grid's table, one row per combination of the sets' levels, the first axis slowest; ``axes``: ``[{"set": s, "levels": [...]}]``
    in the table's order (an axis names its set; ``@in`` is its member level); ``shown``: the cells shown (the universe of the shares). ``states``: each
    set's row state (``"off"``: left out, the regions summed over it). ``set_order``: ``{"by": ..., "reverse": ...}`` of the sets' display order (the
    bits of a region's code are the sets in that order); ``name_rank``: the collator's rank of each set's name, required for ``by: name`` (module docstring). An UpSet's own options: ``sort`` ``size`` (default), ``degree`` or ``sets``, ``top`` (default
    40; at most), ``min_size`` (default 0; at least), ``sort_reverse``.
    Returns ``universe``, ``in_no_set`` (cells in no set), ``order`` (the sets in display order), ``set_index`` and ``set_size`` (each set drawn, in that
    order), ``regions`` (``key`` a 0/1 per set drawn, ``degree``, ``count``, ``share`` of the universe, in code order), ``shown`` (indexes into ``regions``
    drawn: all in a Venn, else the bars after the minimum size, the sort and the top), ``hidden`` (``regions``, ``cells`` and ``share`` left out) and
    ``region_sizes`` (the counts of the regions shown)."""
    total = len(axes)
    dims = [len(a["levels"]) for a in axes]
    stride = [math.prod(dims[i + 1:]) for i in range(total)]
    axis_of = [next((a for a, axis in enumerate(axes) if axis["set"] == s), s) for s in range(total)]
    in_level = [a["levels"].index(_IN) for a in axes]
    states = states or []
    live = [s for s in range(total) if not (s < len(states) and states[s] == "off")]
    k = len(live)
    left_out = k < total
    size = [0.0] * k
    by_code = {}
    in_no_set = 0.0
    for r in range(len(counts)):
        n = counts[r]
        code = 0
        for j in range(k):
            a = axis_of[live[j]]
            if (r // stride[a]) % dims[a] == in_level[a]:
                code |= 1 << j
        if code == 0:
            in_no_set += n
            continue
        for j in range(k):
            if code & (1 << j):
                size[j] += n
        if left_out:
            if code in by_code:
                by_code[code] += n                              # rows that differ only in the sets left out are one region now
            else:
                by_code[code] = n
        elif n > 0 or mode == "venn":
            by_code[code] = n
    if mode == "venn":
        for code in range(1, 1 << k):
            by_code.setdefault(code, 0)
    size_of_set = [None] * total
    for j, s in enumerate(live):
        size_of_set[s] = size[j]
    order = _set_order(total, set_order, name_rank, states, size_of_set)
    shown_order = [s for s in order if s in live]
    place_of = [shown_order.index(s) for s in live]

    def shown_code(code):
        out = 0
        for j in range(k):
            if code & (1 << j):
                out |= 1 << place_of[j]
        return out
    universe = shown
    regions = []
    for code, count in by_code.items():
        if count > 0 or mode == "venn" or not left_out:
            c = shown_code(code)
            key = [1 if c & (1 << s) else 0 for s in range(k)]
            regions.append({"key": key, "degree": sum(key), "count": count, "share": count / universe if universe > 0 else 0, "code": c})
    regions.sort(key=lambda r: r["code"])
    sets_drawn = {"set_index": shown_order, "set_size": [size_of_set[s] for s in shown_order]}
    plain = [{k_: r[k_] for k_ in ("key", "degree", "count", "share")} for r in regions]
    base = {"universe": universe, "in_no_set": in_no_set, "order": order, **sets_drawn, "regions": plain}
    if mode != "upset":
        return {**base, "shown": list(range(len(regions))), "hidden": {"regions": 0, "cells": 0, "share": 0}, "region_sizes": [r["count"] for r in regions]}
    sort = sort if sort in ("size", "degree", "sets") else "size"
    top = top if isinstance(top, int) and not isinstance(top, bool) and 1 <= top <= 65535 else 40
    min_size = min_size if isinstance(min_size, int) and not isinstance(min_size, bool) and min_size >= 0 else 0
    bars = [dict(r, i=i) for i, r in enumerate(regions)]
    bars = [r for r in bars if r["count"] >= min_size]
    bars.sort(key=cmp_to_key(_compare_regions(sort, -1 if sort_reverse else 1)))
    shown_regions = [r["i"] for r in bars[:top]]
    kept = set(shown_regions)
    cells = sum(r["count"] for i, r in enumerate(regions) if i not in kept)
    hidden = sum(1 for i in range(len(regions)) if i not in kept)
    return {**base, "shown": shown_regions, "hidden": {"regions": hidden, "cells": cells, "share": cells / universe if universe > 0 else 0},
            "region_sizes": [regions[i]["count"] for i in shown_regions]}


# --- a density -----------------------------------------------------------------------------------------------------------------------------------

def bandwidth_of(sigma, n, dims, adjust=None, step=1.0):
    """The bandwidth of one density axis as the panel states it (the page's ``bandwidthOf``): Scott's rule ``sigma * n^(-1/(dims + 4))`` (0 for fewer than
    two cells), times ``adjust`` (default 1), raised to at least ``FLOOR_STEPS`` grid steps. Returns ``scott``, ``raw``, ``h`` and ``floored``."""
    adjust = 1.0 if adjust is None else adjust
    scott = sigma * n ** (-1 / (dims + 4)) if n > 1 else 0
    raw = scott * adjust
    floor = FLOOR_STEPS * step
    return {"scott": scott, "raw": raw, "h": max(raw, floor), "floored": raw < floor}


@rule("density.kde", 1)
def density_bandwidth(values, dims=1, adjust=1.0, bins=512, stored_range=None):
    """What a density axis is computed from: the server's pre-pass over the finite ``values`` (``annzarro/core/cell_grid.py`` ``_binning_of``) and the page's
    bandwidth. ``n`` the count of finite values; ``sigma`` their SAMPLE standard deviation (ddof 1; 0 for one value); ``scott = sigma * n^(-1/(dims + 4))``
    (the server's bandwidth, with no adjust and no floor); ``quantiles`` the 0.001 and 0.999 quantiles (numpy's linear method); ``range`` the quantiles padded
    by 3 ``scott`` (a stored side of ``stored_range = (lo, hi)`` stands as stored); ``step = (hi - lo) / bins``; ``bandwidth`` the page's ``h`` (``adjust``,
    then at least ``FLOOR_STEPS`` steps) and ``floored``. With no finite value only ``n`` (0) is set, the rest is None. ``dims``, ``bins``: chosen by the caller."""
    x = np.asarray(values, dtype=np.float64)
    x = x[np.isfinite(x)]
    n = int(x.size)
    if n == 0:
        return {"n": 0, "sigma": None, "scott": None, "quantiles": None, "range": None, "step": None, "bandwidth": None, "floored": None}
    mean = float(x.sum()) / n
    ss = float(np.square(x - mean).sum())
    sigma = math.sqrt(ss / (n - 1)) if n > 1 else 0.0
    q = np.quantile(x, [0.001, 0.999])
    scott = sigma * n ** (-1.0 / (dims + 4))
    lo, hi = float(q[0]) - 3.0 * scott, float(q[1]) + 3.0 * scott
    if stored_range is not None:
        lo = lo if stored_range[0] is None else stored_range[0]
        hi = hi if stored_range[1] is None else stored_range[1]
    step = (hi - lo) / bins
    page = bandwidth_of(sigma, n, dims, adjust, step)
    return {"n": n, "sigma": sigma, "scott": scott, "quantiles": [float(q[0]), float(q[1])], "range": [lo, hi], "step": step, "bandwidth": page["h"],
            "floored": page["floored"]}


def _kernel(length, step, h):
    """The kernel of one axis, ``w[k] = phi(k * step / h) / h`` for k = 0..radius, cut at ``CUT_SIGMAS`` bandwidths and at the grid (the page's ``kernelOf``)."""
    radius = min(length - 1, math.ceil((CUT_SIGMAS * h) / step))
    norm = 1 / (h * math.sqrt(2 * math.pi))
    return radius, [norm * math.exp(-0.5 * u * u) for u in ((k * step) / h for k in range(radius + 1))]


def _smooth_lines(src, lines, length, line, elem, kernel):
    """Every line of ``src`` smoothed along one axis, zero outside the grid, summed directly (the page's ``smoothAxis``, which sums a wide kernel by a
    transform instead, to rounding)."""
    radius, w = kernel
    dst = np.zeros(src.size)
    for l in range(lines):
        base = l * line
        for i in range(length):
            c = src[base + i * elem]
            if c == 0:
                continue
            for j in range(max(0, i - radius), min(length - 1, i + radius) + 1):
                dst[base + j * elem] += c * w[abs(j - i)]
    return dst


def density_smooth(counts, step, h, shape=None):
    """The density of binned counts at the bins' centres: each count spread by a Gaussian kernel of bandwidth ``h`` (the page's ``smooth1`` and ``smooth2``),
    divided by the cells counted, so it integrates to 1 less what the range's edges lose; zeros where no cell is counted. A line: ``counts`` of one axis,
    ``step`` and ``h`` numbers. A plane: ``shape = (nx, ny)``, ``counts`` of ``nx * ny`` (x slowest), ``step = (step_x, step_y)``, ``h = (hx, hy)``; the
    kernel is the product of one per axis (along y, then along x). The tolerance class (1e-6): no hash."""
    src = np.asarray(counts, dtype=np.float64)
    if shape is None:
        out = _smooth_lines(src, 1, src.size, 0, 1, _kernel(src.size, step, h)) if src.size else np.zeros(0)
    else:
        nx, ny = shape
        mid = _smooth_lines(src, nx, ny, ny, 1, _kernel(ny, step[1], h[1]))
        out = _smooth_lines(mid, ny, nx, 1, ny, _kernel(nx, step[0], h[0]))
    m = 0.0
    for c in src:
        m += float(c)
    return out / m if m > 0 else out


# --- the thin slices of a pie ------------------------------------------------------------------------------------------------------------------

def _pie_collect(slice_min, slices_max):
    """What decides what a pie collects, from the config's ``sliceMin`` (a percent in 0..5) and ``slicesMax`` (a count in 2..200): ``(min_share, max)``."""
    min_share = slice_min / 100 if _finite(slice_min) and SLICE_MIN[0] <= slice_min <= SLICE_MIN[1] else PIE_MIN_SHARE
    most = slices_max if _finite(slices_max) and slices_max == int(slices_max) and SLICES_MAX[0] <= slices_max <= SLICES_MAX[1] else None
    return min_share, None if most is None else int(most)


def _collected_levels(sizes, min_share, most, total=None):
    """The levels a pie draws together in other: every level thinner than ``min_share`` of the pie (a level with no cell is no slice), then with ``most`` the
    smallest beyond that count; none at all when that would collect one level. The page's ``collectedLevels``."""
    n = len(sizes)
    whole = 0.0
    if total is None:
        for s in sizes:
            whole += s
    else:
        whole = total
    gone = set()
    for i in range(n):
        if whole > 0 and sizes[i] > 0 and sizes[i] / whole < min_share:
            gone.add(i)
    if most is not None and n - len(gone) > most:
        left = sorted((i for i in range(n) if i not in gone), key=lambda i: (-sizes[i], i))
        gone.update(left[most:])
    return set() if len(gone) == 1 else gone


def _thin_runs(sizes, total, min_share):
    """The runs of two or more adjacent bins that are each thinner than ``min_share`` of the pie, ``[from, to]`` inclusive; a None size is no bin and ends a
    run. The page's ``thinRuns``."""
    runs, start = [], -1
    for i, size in enumerate(sizes):
        if size is not None and total > 0 and size / total < min_share:
            if start < 0:
                start = i
        else:
            if start >= 0 and i - 1 - start >= 1:
                runs.append([start, i - 1])
            start = -1
    if start >= 0 and len(sizes) - 1 - start >= 1:
        runs.append([start, len(sizes) - 1])
    return runs


@rule("pie.slices", 1)
def pie_slices(levels, counts, slice_min=None, slices_max=None, bins=False):
    """What a pie does with the levels a reply lists (the page's ``pieMarks``): ``total`` the cells of every level but @na; for bins (``bins=True``) the
    ``runs`` of thin neighbours drawn as one slice; else ``other``, the indexes of the levels collected in @other (a level that is a reserved id, starting
    with ``@``, is never collected). ``slice_min``: the config's Smallest slice (percent, default 0.5), ``slices_max``: its Most slices (default no cap)."""
    min_share, most = _pie_collect(slice_min, slices_max)
    own = [i for i, level_id in enumerate(levels) if level_id != _NA]
    total = 0.0
    for i in own:
        total += counts[i] if _finite(counts[i]) else 0
    if bins:
        sizes = [(counts[i] if _finite(counts[i]) else 0) if level_id.startswith("bin:") else None for i, level_id in enumerate(levels)]
        return {"total": total, "runs": _thin_runs(sizes, total, min_share), "other": []}
    real = [i for i in own if not levels[i].startswith("@")]
    gone = _collected_levels([counts[i] if _finite(counts[i]) else 0 for i in real], min_share, most, total)
    return {"total": total, "runs": [], "other": sorted(real[k] for k in gone)}


# --- the table of a grid ------------------------------------------------------------------------------------------------------------------------------

def _level_state(part):
    """A cell axis's remembered choice: ``unticked``, ``ticked`` and ``fixed`` (an older link's ``levels`` alone reads as ``ticked`` + ``fixed``)."""
    part = part or {}
    clean = lambda v: [x for x in v if isinstance(x, str) and x != ""] if isinstance(v, list) else []
    legacy = part.get("ticked") is None and part.get("levels") is not None
    unticked = list(dict.fromkeys(clean(part.get("unticked"))))
    ticked = [x for x in dict.fromkeys(clean(part.get("levels") if legacy else part.get("ticked"))) if x not in set(unticked)]
    return unticked, ticked, part.get("fixed") is True or legacy


def _kept_set(part, ids):
    """The ids of ``ids`` an input keeps drawing, or None when nothing is unticked and no list is fixed. The page's ``keptSet``."""
    unticked, ticked, fixed = _level_state(part)
    if not (fixed or unticked):
        return None
    return {x for x in ids if x not in unticked and (x in ticked or not fixed)}


def _is_binned_axis(levels):
    return any(x.startswith("bin:") or x == _ZERO for x in levels)


def _collect_smallest(counts, map_, kept, min_share, most):
    """A pie: the thin levels of a one-input table share one new level, @other, last. Rewrites ``map_`` (reply level to table level, -1 for none) and
    ``kept`` (the table's level ids) in place. The page's ``collectSmallest``."""
    size = [0.0] * len(kept)
    for i, to in enumerate(map_):
        if to >= 0:
            size[to] += counts[i]
    gone = _collected_levels(size, min_share, most)
    if not gone:
        return
    renumber = [-1] * len(kept)
    levels = []
    for i, level_id in enumerate(kept):
        if i not in gone:
            renumber[i] = len(levels)
            levels.append(level_id)
    other = len(levels)
    levels.append(_OTHER)
    for i, to in enumerate(map_):
        if to >= 0:
            map_[i] = renumber[to] if renumber[to] >= 0 else other
    kept[:] = levels


@rule("count.table", 1)
def count_table(mode, inputs, axes, counts, measures=None, *, value_kind=None, rings=False, slice_min=None, slices_max=None, counted=None):
    """The table of a grid (the page's ``countTable``): one row per combination of the inputs' levels, first input slowest.

    ``inputs``: the grid's axes in order, ``{"input": "x"|"y"|"split"|"factor"|"sets", "set": s, "partitioning": {...}}``, the partitioning being the config's
    (``unticked``, ``ticked``, ``fixed``, ``levels`` of its levels' choice, ``binning: {"method": ...}``); ``axes``: the reply's axes (``levels``, and where
    present ``off``, ``offIn``, ``absent``, ``order``, ``factors``); ``counts``: the flat counts of the grid; ``measures``: its flat moments (or None);
    ``counted``: the reply's ``n_counted``. ``rings``: the config draws a pie as rings; ``slice_min``, ``slices_max``: the pie's options.
    The factor input (a ``top_level`` value) is summed away and kept as ``top``. A level that is off is no level of the plot and its cells leave every
    count (counted apart in ``off``); a level that is ``absent`` has no bar (unless the input is an older link's ``levels``); a binned input's @na is no
    level (its cells are counted in ``no_value``); a pie keeps its slices over the smallest share and collects the rest in @other; a bar and a heatmap
    pad the groups of the grouping (``order``) that no cell shown has, unless unticked, off or outside a fixed list."""
    grid_dims = [len(a["levels"]) for a in axes]
    cells = math.prod(grid_dims)
    counts = [float(c) for c in counts]
    measure = None if measures is None else [float(v) for v in measures]
    pooled_grid = None
    if measure is not None:
        pooled_grid = [0.0, 0.0, 0.0]
        for c in range(cells):
            for k in range(3):
                pooled_grid[k] += measure[c * MOMENTS + k]
    pie = mode == "pie" and not (rings and bool(axes) and isinstance(axes[0].get("factors"), list) and len(axes[0]["factors"]) >= 2)
    want_top = value_kind == "top_level"
    pad = mode in _PAD_MODES
    min_share, most = _pie_collect(slice_min, slices_max)
    part = lambda a: inputs[a].get("partitioning") or {}

    def level_map(a):
        if inputs[a]["input"] == "factor":
            return None
        levels = axes[a]["levels"]
        drop_na = _is_binned_axis(levels)
        off = set(axes[a].get("off") or [])
        legacy = part(a).get("ticked") is None and part(a).get("levels") is not None
        absent = set(axes[a].get("absent") or []) if axes[a].get("absent") is not None and not legacy else set()
        map_, kept = [], []
        for level_id in levels:
            if level_id in off:
                map_.append(-2)
            elif level_id in absent:
                map_.append(-1)
            elif drop_na and level_id == _NA:
                map_.append(-1)
            else:
                map_.append(len(kept))
                kept.append(level_id)
        if pie and len(inputs) == 1 and not _slices_are_bins(part(a), levels):
            _collect_smallest(counts, map_, kept, min_share, most)
        order = axes[a].get("order")
        if pad and isinstance(order, list):
            keep = _kept_set(part(a), order)
            have = set(levels)
            kept.extend(id_ for id_ in order if id_ not in have and id_ not in off and (keep is None or id_ in keep))
        return map_, kept

    maps = [level_map(a) for a in range(len(inputs))]
    kept_axes = [a for a in range(len(inputs)) if maps[a]]
    factor = next((i for i, x in enumerate(inputs) if x["input"] == "factor"), -1)
    dims = [len(maps[a][1]) for a in kept_axes]
    rows = math.prod(dims)
    stride = [math.prod(dims[i + 1:]) for i in range(len(dims))]
    count = [0.0] * rows
    moments = [0.0] * (rows * MOMENTS) if measure is not None else None
    no_value = {inputs[a]["input"]: 0 for a in kept_axes}
    off_at = []
    for a in range(len(inputs)):
        ids = axes[a].get("off")
        off_at.append(None if not isinstance(ids, list) or not ids else [1 if level_id in set(ids) else 0 for level_id in axes[a]["levels"]])
    any_off = any(off_at)
    off_cells = 0.0
    off_by = [{} if flags else None for flags in off_at]
    pooled = [0.0, 0.0, 0.0] if pooled_grid is not None and any_off else pooled_grid
    top_cells = []
    for c, at in enumerate(itertools.product(*[range(d) for d in grid_dims])):
        n = counts[c]
        if any_off:
            flagged = [a for a in range(len(inputs)) if off_at[a] and off_at[a][at[a]]]
            if flagged:
                off_cells += n
                for a in flagged:
                    level_id = axes[a]["levels"][at[a]]
                    off_by[a][level_id] = off_by[a].get(level_id, 0) + n
                continue
            if pooled is not None and measure is not None:
                for k in range(3):
                    pooled[k] += measure[c * MOMENTS + k]
        row, dropped = 0, False
        for i, a in enumerate(kept_axes):
            to = maps[a][0][at[a]]
            if to < 0:
                if not dropped:
                    no_value[inputs[a]["input"]] += n
                dropped = True
            else:
                row += to * stride[i]
        if dropped:
            continue
        count[row] += n
        if want_top and factor >= 0:
            top_cells.append((row, at[factor], n))
        if moments is not None:
            for k in range(MOMENTS):
                moments[row * MOMENTS + k] += measure[c * MOMENTS + k]
    top = None
    if want_top and factor >= 0:
        top = count_top_level(top_cells, rows, len(axes[factor]["levels"]), axes[factor]["levels"])
    total = 0.0
    for r in range(rows):
        total += count[r]
    off = None
    if any_off:
        by = [{"input": inputs[a]["input"], "title": axes[a].get("offIn") or "", "levels": [{"id": i, "n": n} for i, n in off_by[a].items()]}
              for a in range(len(inputs)) if off_by[a] is not None]
        by = [b for b in by if b["levels"]]
        if off_cells > 0:
            off = {"cells": off_cells, "groups": sum(len(b["levels"]) for b in by), "by": by}
    return {"rows": rows, "axes": [{"input": inputs[a]["input"], "set": inputs[a].get("set"), "levels": maps[a][1]} for a in kept_axes], "dims": dims, "stride": stride,
            "count": count, "moments": moments, "total": total, "counted": (counted or 0) - (off["cells"] if off else 0), "no_value": no_value,
            "pooled": None if pooled is None else {"n": pooled[0], "sum": pooled[1], "sumsq": pooled[2]}, "off": off, "top": top}


def _slices_are_bins(part, levels):
    """Whether a pie's input is cut into bins (never collected by count): a number by a method that makes bins, not one read by its values."""
    binning = part.get("binning") or {}
    return not binning.get("method") == "categories" and any(x.startswith("bin:") or x == _ZERO for x in levels)
