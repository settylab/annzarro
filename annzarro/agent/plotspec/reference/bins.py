"""Reference functions of binning and of the subset: the definition of the rules ``bin.<method>`` and ``subset.rank``.

Everything here is float64 arithmetic or integer arithmetic, so the product's own numbers (annzarro/core/binning.py and
subset.py) and these are the same to the bit.

``bin_edges`` gives the edges of a recipe, ``bin_index`` the level of each value among them, ``subset_rows`` the rows
of a subset, ``array_sha256`` the hash that a specification gives for an array.
"""
import hashlib
import math
from decimal import Decimal, localcontext

import numpy as np

from . import rule

METHODS = ("equal_width", "equal_count", "log", "manual", "categories")
#: The level of a value that is in no level (no value, or outside the edges under ``outside: "exclude"``).
NO_LEVEL = 0xFFFF
#: The most distinct values a column cut by its values can have (a uint16 level holds them all).
MAX_CATEGORY_LEVELS = NO_LEVEL - 1
#: Bins a method makes when the recipe names none.
DEFAULT_BINS = {"equal_count": 4, "equal_width": 10, "log": 10}
#: The group of a row whose balance value is missing.
MISSING_GROUP = "(missing)"


_FIELDS = ("method", "bins", "thresholds", "zero_bin", "range", "outside", "edges_from", "edges_within")
#: The most bins a recipe may ask for (a grouping's), and the fewest.
BINS_MIN, BINS_MAX = 2, 1000


def _is_number(v):
    return isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, (bool, np.bool_))


def _finite_number(v, what):
    try:
        ok = _is_number(v) and math.isfinite(float(v))
    except OverflowError:          # an int too large for a double
        ok = False
    if not ok:
        raise ValueError(f"bad_number: {what} must be a finite number")
    return float(v)


def _recipe(recipe, max_bins=BINS_MAX):
    """The recipe as the arithmetic reads it: a method, its bins, thresholds, range, zero bin and ``outside``.

    ``max_bins`` is the most bins the consumer takes: 1000 for a grouping, 2000 on a 1-D count axis, 512 on a 2-D one;
    a manual binning takes one fewer thresholds. A recipe of None is the empty recipe (the defaults). A recipe the
    rule refuses raises ``ValueError("<reason>: ...")``: ``bad_binning``, ``unknown_field``, ``bad_method``,
    ``bad_outside``, ``bad_edges_from``, ``bad_edges_within``, ``bad_zero_bin``, ``bad_bins``, ``bad_range``,
    ``bad_number`` and ``bad_thresholds``. A field that does not belong to the method is not read."""
    if recipe is None:
        recipe = {}
    if not hasattr(recipe, "get"):
        raise ValueError("bad_binning: a binning must be an object")
    unknown = sorted(str(k) for k in recipe if k not in _FIELDS)
    if unknown:
        raise ValueError("unknown_field: unknown binning field: " + ", ".join(unknown))
    method = recipe.get("method")
    if method is None:
        method = "equal_count"
    if method not in METHODS:
        raise ValueError(f"bad_method: unknown binning method {method!r}")
    if recipe.get("outside", "clamp") not in ("clamp", "exclude"):
        raise ValueError("bad_outside: outside must be 'clamp' or 'exclude'")
    if recipe.get("edges_from", "all") not in ("all", "shown"):
        raise ValueError("bad_edges_from: edges_from must be 'all' or 'shown'")
    if recipe.get("edges_within", "population") not in ("population", "kept"):
        raise ValueError("bad_edges_within: edges_within must be 'population' or 'kept'")
    zero_bin = recipe.get("zero_bin", False)
    if not isinstance(zero_bin, (bool, np.bool_)):
        raise ValueError("bad_zero_bin: zero_bin must be true or false")
    bins = None
    if method in DEFAULT_BINS:
        bins = recipe.get("bins")
        if bins is None:
            bins = DEFAULT_BINS[method]
        elif not _is_number(bins) or float(bins) != int(bins) or not BINS_MIN <= int(bins) <= max_bins:
            raise ValueError(f"bad_bins: the number of bins must be a whole number from {BINS_MIN} to {max_bins}")
        bins = int(bins)
    thresholds = None
    if method == "manual":
        given = recipe.get("thresholds")
        if not isinstance(given, (list, tuple)) or not given:
            raise ValueError("bad_thresholds: manual thresholds need at least one value")
        thresholds = sorted({_finite_number(t, "thresholds") for t in given})
        if len(thresholds) > max_bins - 1:
            raise ValueError(f"bad_thresholds: at most {max_bins - 1} thresholds")
    stored = None
    if method in ("equal_width", "log") and recipe.get("range") is not None:
        given = recipe["range"]
        if not isinstance(given, (list, tuple)) or len(given) != 2:
            raise ValueError("bad_range: range must be [low, high]")
        low = None if given[0] is None else _finite_number(given[0], "range")
        high = None if given[1] is None else _finite_number(given[1], "range")
        if low is not None and high is not None and not low < high:
            raise ValueError("bad_range: range must have low below high")
        if method == "log" and low is not None and low <= 0:
            raise ValueError("bad_range: a log-spaced range must start above 0")
        if low is not None or high is not None:
            stored = (low, high)
    return {"method": method, "bins": bins, "thresholds": thresholds, "range": stored,
            "zero_bin": bool(zero_bin) and method != "categories", "outside": recipe.get("outside", "clamp")}


def _log_edges(low, high, bins):
    """``low * (high / low) ** (i / bins)`` for i = 0..bins, each rounded once from a 40-digit value.

    ``np.power`` differs in its last bit between CPUs and numpy builds; Decimal arithmetic does not."""
    with localcontext() as ctx:
        ctx.prec = 40
        low_d, high_d = Decimal(float(low)), Decimal(float(high))
        span = (high_d / low_d).ln()
        return np.array([float(low_d * (span * i / bins).exp()) for i in range(bins + 1)], dtype=np.float64)


def _merged(edges):
    """Equal neighbouring edges are one edge."""
    if edges.size < 2:
        return edges
    return edges[np.concatenate(([True], edges[1:] != edges[:-1]))]


def _span_fits(low, high, ratio):
    """Whether the width of a range (its ratio, for log-spaced bins) is a number a float can hold."""
    with np.errstate(over="ignore"):
        span = np.float64(high) / np.float64(low) if ratio else np.float64(high) - np.float64(low)
    return math.isfinite(float(span))


@rule("bin.equal_width", 1)
@rule("bin.equal_count", 1)
@rule("bin.log", 1)
@rule("bin.manual", 1)
@rule("bin.categories", 1)
def bin_edges(values, recipe, max_bins=BINS_MAX):
    """The edges of ``recipe`` over ``values``, and what was found on the way.

    ``max_bins`` is the most bins the consumer takes: 1000 for a grouping (the default), 2000 on a 1-D count axis,
    512 on a 2-D one. Values are compared as float64; a value that is not finite has no value and takes no part. Returns a dict:
    ``edges`` (float64: ``bins + 1`` boundaries of the data-derived methods, the thresholds of ``manual``, the distinct
    values of ``categories``, two equal values or none for degenerate data), ``bins_made`` (without the zero bin),
    ``degenerate`` and its ``value``, ``range`` (the low and high edge used, or None), ``edges_n`` (finite values),
    ``n_zero``, ``n_no_value`` and ``has_negative``.

    * ``equal_width``: ``numpy.linspace(low, high, bins + 1)``; a stored side stands, the other is the least or greatest
      value counted.
    * ``log``: as ``equal_width`` over the positive values, on the logarithm (:func:`_log_edges`).
    * ``equal_count``: the quantiles ``i / bins`` (linear) of the values counted; equal edges are merged.
    * ``manual``: the sorted distinct thresholds; no value is read.
    * ``categories``: the sorted distinct values (negative zero is zero).

    The zero bin takes the zeros (with ``log``, every value at or below 0) out of the values counted. Values counted:
    the finite ones; without the zeros under the zero bin; only the positive ones for ``log``. No value counted, or all
    equal, is a degenerate column. A recipe the arithmetic cannot use raises ``ValueError`` whose text starts with
    the reason: ``zero_bin_negative``, ``bad_range``, ``range_too_wide``, ``too_many_levels``.
    """
    r = _recipe(recipe, max_bins)
    method = r["method"]
    out = {"edges": np.empty(0, dtype=np.float64), "bins_made": 0, "degenerate": False, "value": None, "range": None,
           "edges_n": 0, "n_zero": 0, "n_no_value": 0, "has_negative": False}
    if method == "manual":
        out["edges"] = np.asarray(r["thresholds"], dtype=np.float64)
        out["bins_made"] = out["edges"].size + 1
        return out
    x = np.asarray(values).reshape(-1).astype(np.float64)
    finite = x[np.isfinite(x)]
    out["edges_n"] = int(finite.size)
    out["n_no_value"] = int(x.size - finite.size)
    if method == "categories":
        distinct = np.unique(finite) + 0.0
        if distinct.size > MAX_CATEGORY_LEVELS:
            raise ValueError(f"too_many_levels: more than {MAX_CATEGORY_LEVELS} distinct values")
        out["edges"], out["bins_made"] = distinct, int(distinct.size)
        return out
    log = method == "log"
    out["n_zero"] = int(np.count_nonzero(finite == 0))
    out["has_negative"] = bool(np.count_nonzero(finite < 0))
    if r["zero_bin"] and out["has_negative"] and not log:
        raise ValueError("zero_bin_negative: the zero bin is offered only when the source has no negative value")
    counted = finite
    if r["zero_bin"]:
        counted = counted[counted != 0]
    if log:
        counted = counted[counted > 0]

    def degenerate(value):
        out["degenerate"], out["bins_made"], out["value"] = True, 1, value
        out["edges"] = np.asarray([] if value is None else [value, value], dtype=np.float64)
        return out

    if method == "equal_count":
        if counted.size == 0:
            return degenerate(None)
        low, high = float(counted.min()), float(counted.max())
        if low == high:
            return degenerate(low)
        if not _span_fits(low, high, False):
            raise ValueError("range_too_wide: the values span more than a number can hold")
        edges = _merged(np.quantile(counted, np.arange(r["bins"] + 1, dtype=np.float64) / r["bins"]))
        if edges.size < 2:
            return degenerate(low)
        out["edges"], out["bins_made"] = edges, int(edges.size - 1)
        return out

    stored_low, stored_high = r["range"] if r["range"] is not None else (None, None)
    if (stored_low is None or stored_high is None) and counted.size == 0:
        return degenerate(None)
    low = float(counted.min()) if stored_low is None else stored_low
    high = float(counted.max()) if stored_high is None else stored_high
    if low > high:
        raise ValueError("bad_range: the stored side of the range lies beyond all the values")
    if low == high:
        return degenerate(low)
    if not _span_fits(low, high, log):
        raise ValueError("range_too_wide: the values span more than a number can hold")
    out["range"] = (low, high)
    if not log:
        out["edges"], out["bins_made"] = np.linspace(low, high, r["bins"] + 1, endpoint=True), r["bins"]
        return out
    edges = _log_edges(low, high, r["bins"])
    edges[0], edges[-1] = low, high
    edges = _merged(edges)
    if edges.size < 2:
        out["range"] = None
        return degenerate(low)
    out["edges"], out["bins_made"] = edges, int(edges.size - 1)
    return out


def bin_index(values, edges, recipe, max_bins=BINS_MAX):
    """The level of each value, and the counters of what was left out or moved.

    ``edges`` is what :func:`bin_edges` returned (or its ``edges`` array alone). Returns ``(levels, counters)``:
    ``levels`` is ``uint16`` in the shape of ``values``: with the zero bin on, level 0 is the zero bin and the bins
    follow from 1; ``NO_LEVEL`` is no level.

    * A bin is ``[low, high)`` and the last is closed above. ``manual`` has open ends: its first bin is everything
      below the first threshold, its last everything from the last threshold up.
    * ``categories``: the position of the value among the edges; a value among none is ``n_unmatched``.
    * A value beyond the edges (``n_below``, ``n_above``) goes to the end bin under ``outside: "clamp"`` and to
      ``NO_LEVEL`` under ``"exclude"``; it is counted either way.
    * A value that is not finite is ``n_no_value`` and has no level. The zero bin takes the zeros (with ``log``, every
      value at or below 0) and counts them in ``n_zero``. Without it, log-spaced bins count the values at or below 0 in
      ``n_not_positive`` as well as ``n_no_value``, and give them no level.
    * A degenerate column has the one bin.
    """
    r = _recipe(recipe, max_bins)
    method, log = r["method"], r["method"] == "log"
    if isinstance(edges, dict):
        ed, degenerate = np.asarray(edges["edges"], dtype=np.float64), bool(edges["degenerate"])
    else:
        ed = np.asarray(edges, dtype=np.float64)
        degenerate = method not in ("manual", "categories") and (ed.size == 0 or ed[0] == ed[-1])
    x = np.asarray(values)
    flat = x.reshape(-1).astype(np.float64)
    counters = dict.fromkeys(("n_no_value", "n_below", "n_above", "n_unmatched", "n_zero", "n_not_positive"), 0)
    levels = np.full(flat.size, NO_LEVEL, dtype=np.uint16)
    usable = np.isfinite(flat)
    counters["n_no_value"] += int(flat.size - np.count_nonzero(usable))
    base = 0
    if r["zero_bin"]:
        base = 1
        zero = usable & ((flat <= 0) if log else (flat == 0))
        levels[zero] = 0
        counters["n_zero"] += int(np.count_nonzero(zero))
        usable &= ~zero
    if log:
        positive = flat > 0
        not_positive = int(np.count_nonzero(usable & ~positive))
        counters["n_no_value"] += not_positive
        counters["n_not_positive"] += not_positive
        usable &= positive
    v = flat[usable]
    none = NO_LEVEL - base
    if degenerate:
        index = np.zeros(v.size, dtype=np.int64)
    elif method == "manual":
        index = np.searchsorted(ed, v, side="right")
    elif method == "categories":
        index = np.searchsorted(ed, v, side="right") - 1
        hit = index >= 0
        hit[hit] = ed[index[hit]] == v[hit]
        counters["n_unmatched"] += int(np.count_nonzero(~hit))
        index = np.where(hit, index, none)
    else:
        index = np.searchsorted(ed[1:-1], v, side="right")
        below, above = v < ed[0], v > ed[-1]
        counters["n_below"] += int(np.count_nonzero(below))
        counters["n_above"] += int(np.count_nonzero(above))
        if r["outside"] == "exclude":
            index = np.where(below | above, none, index)
    levels[usable] = np.where(index >= none, NO_LEVEL, index + base).astype(np.uint16)
    return levels.reshape(x.shape), counters


# --------------------------------------------------------------------------------------------------------------
# The subset
# --------------------------------------------------------------------------------------------------------------


def _splitmix64(x):
    """The output function of splitmix64 on a uint64 array (arithmetic is modulo 2**64)."""
    with np.errstate(over="ignore"):
        z = x + np.uint64(0x9E3779B97F4A7C15)
        z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        return z ^ (z >> np.uint64(31))


def value_text(v):
    """The text a value is grouped by (and matched as in a filter): ``true``/``false`` for a bool, whole numbers without
    a point (so 1, 1.0 and -0.0 are ``1``, ``1`` and ``0``), other floats by ``repr``, bytes decoded as UTF-8."""
    if isinstance(v, (bool, np.bool_)):
        return "true" if v else "false"
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        return str(int(v)) if float(v).is_integer() else repr(float(v))
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return str(v)


def _is_missing(v):
    """None, or a NaN of any float type."""
    return v is None or (isinstance(v, (float, np.floating)) and math.isnan(v))


def _balanced_quota(sizes, budget):
    """How many cells to take from each group: as equal as the group sizes allow (water-filling).

    The smallest group still open is taken whole while it fits its equal share of what is left; the groups that remain
    get ``left // k`` each, and the first ``left % k`` of them, in group order, one more. The quotas sum to
    ``min(budget, sum(sizes))``."""
    sizes = [int(s) for s in sizes]
    quota = [0] * len(sizes)
    budget = min(int(budget), sum(sizes))
    order = sorted(range(len(sizes)), key=lambda g: (sizes[g], g))
    taken = whole = 0
    while whole < len(order) and sizes[order[whole]] <= (budget - taken) // (len(order) - whole):
        quota[order[whole]] = sizes[order[whole]]
        taken += sizes[order[whole]]
        whole += 1
    rest = sorted(order[whole:])
    if rest:
        left = budget - taken
        for position, g in enumerate(rest):
            quota[g] = left // len(rest) + (1 if position < left % len(rest) else 0)
    return quota


def _part_quotas(sizes, n, part):
    """``(first rank, count)`` of each group for ``part``: part j is the balanced selection of ``n`` cells from those
    not in parts 0..j-1, and a part takes a group's cells in order of rank key."""
    remaining = [int(s) for s in sizes]
    first = [0] * len(remaining)
    for _ in range(part):
        quota = _balanced_quota(remaining, n)
        first = [f + q for f, q in zip(first, quota)]
        remaining = [s - q for s, q in zip(remaining, quota)]
    return first, _balanced_quota(remaining, n)


@rule("subset.rank", 1)
def subset_rows(n_obs, n, seed, eligible, part=0, balance=None):
    """The rows of a subset, in dataset order (int64).

    Row ``i`` has the rank key ``splitmix64(splitmix64(seed) ^ i)``, a different number for each row. The subset is the
    eligible rows (``eligible``: a boolean per row, or None for all) with the smallest keys. ``n`` is the size of a
    part (None: every eligible row). The eligible rows by rank make ``ceil(count / n)`` parts, and ``part`` takes the
    ranks ``[part * n, (part + 1) * n)``; a part that does not exist raises ``ValueError``. Everything is one part when
    ``n`` reaches the eligible rows.

    ``balance``, a value per row (text, numbers, bools; any mix), takes the same number of rows from each group of equal
    :func:`value_text` as the group sizes allow (:func:`_balanced_quota`; groups in sorted order of that text; a missing
    value, :func:`_is_missing`, is the group ``(missing)``), each group in order of rank key;
    part ``j`` is chosen from the rows that parts 0..j-1 left.
    """
    rows = np.arange(n_obs, dtype=np.int64) if eligible is None else np.flatnonzero(np.asarray(eligible, dtype=bool))
    want = rows.size if n is None else int(n)
    parts = max(1, -(-rows.size // want)) if want else 1
    if part >= parts:
        raise ValueError(f"part {part} does not exist: {rows.size} rows in parts of {want} make {parts}")
    if parts == 1:
        return rows
    salt = _splitmix64(np.array([seed], dtype=np.uint64))[0]
    keys = _splitmix64(rows.astype(np.uint64) ^ salt)
    by_key = np.argsort(keys, kind="stable")
    if balance is None:
        low = part * want
        return np.sort(rows[by_key[low:low + min(want, rows.size - low)]])
    labels = np.empty(rows.size, dtype=object)
    # a numeric array is read as Python numbers; any other column as its own elements (a datetime64 keeps its type)
    column = balance.tolist() if isinstance(balance, np.ndarray) and balance.dtype.kind in "iuf" else balance
    labels[:] = [MISSING_GROUP if _is_missing(v) else value_text(v) for v in (column[i] for i in rows.tolist())]
    groups, of_row = np.unique(labels, return_inverse=True)       # the group names sorted, as text
    of_row = of_row.reshape(-1)
    sizes = np.bincount(of_row, minlength=len(groups))
    first, quota = _part_quotas(sizes, want, part)
    by_group = by_key[np.argsort(of_row[by_key], kind="stable")]      # grouped, each group's rows smallest key first
    starts = np.concatenate(([0], np.cumsum(sizes)[:-1]))
    chosen = [rows[by_group[starts[g] + first[g]:starts[g] + first[g] + quota[g]]] for g in range(len(groups))]
    return np.sort(np.concatenate(chosen))


# --------------------------------------------------------------------------------------------------------------
# The hash
# --------------------------------------------------------------------------------------------------------------


def array_sha256(array, dtype):
    """SHA-256 (hex) of the array's values as ``dtype``: little-endian bytes, C order."""
    little = np.asarray(array).astype(np.dtype(dtype).newbyteorder("<"))
    return hashlib.sha256(np.ascontiguousarray(little).tobytes()).hexdigest()
