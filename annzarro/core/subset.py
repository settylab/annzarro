"""Reproducible cell subsets that every cell-axis read agrees on.

A dataset with a million cells cannot be drawn whole in a browser tab, so the
viewer shows a subset. The subset has to be the SAME cells in every response:
if the UMAP holds 100,000 cells and the obs column colouring it holds a
different 100,000, every colour is wrong and nothing says so. This module
makes that one decision in one place.

A subset is described by a small spec, sent by the client as the ``subset``
query parameter (compact JSON)::

    {"n": 100000, "seed": 0}                         100,000 cells, seed 0
    {"n": 100000, "seed": 0, "balance": "batch"}     as even across batches as the sizes allow
    {"n": null, "seed": 0, "where": [...]}           every cell passing the filter
    {"n": 5000, "seed": 3, "where": [{"col": "cluster", "op": "in", "values": ["3", "5"]}]}
    {"n": null, "seed": 0, "where": [{"col": "drug", "op": "contains", "value": "mab"}]}
    {"n": null, "seed": 0, "where": [{"col": "cluster", "op": "<", "value": 3, "as": "number"}]}    clusters stored as text, read as numbers
    {"n": null, "seed": 0, "where": [{"any": [{"col": "a", "op": "empty"}, {"col": "b", "op": ">", "value": 3}]}]}

Which cells: every cell gets a rank key, ``splitmix64(splitmix64(seed) ^ row)``,
and the subset is the ``n`` eligible cells with the smallest keys. That is a
fixed function of (seed, row), not a draw from numpy's generator, so the same
spec names the same cells on every machine and numpy version. Because the keys
are a bijection of the row number there are no ties, and a larger ``n`` with
the same seed keeps every cell of a smaller one: going from 50,000 to 100,000
cells adds cells, it never swaps the ones already on screen.

How it is served: :class:`SubsetView` wraps a reader and presents the subset as
an AnnData view, ``adata[indices]``. Cell positions in a request are positions
in the subset; whole-axis reads come back with only the subset's rows, in
dataset order; the metadata reports the subset's shape, so the routes' index
checks and size guard apply to the subset unchanged. Matrix reads go through
the inner reader exactly as an unsubset request would (all cells, one gene
column is the reader's fast path) and are sliced afterwards; asking zarr for
100,000 scattered rows of a gene-by-cell matrix would read far more than the
column. obs columns, which are one value per cell, are read by index.

Nothing about the subset is stored per client: the spec travels with every
request, and the server caches the resolved indices (16 specs, keyed by the
store's stat signature, shared fairly between requesters: SubsetCache).
Responses are cached as before: a subset response is the inner reader's
cached full-axis result, sliced.
"""

from __future__ import annotations

import contextvars
import itertools
import json
import math
import logging
import re
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

import numpy as np

from .name_index import _signature as _store_signature
from . import axis_marks, categories as category_rules, freshness
from annzarro.utils.host_words import hw, webonly

#: Limits: a spec rides in the query string of every cell-axis request, and
#: gunicorn refuses a request line over 4094 bytes.
MAX_CONDITIONS = 16
MAX_VALUES = 200
MAX_SPEC_CHARS = 2000
MAX_SEED = 2**32 - 1

#: Ops on a column's text form (categorical/string/bool columns, any column).
TEXT_OPS = ("in", "not_in")
#: Ops on a column's text, case-insensitively, with one text ``value`` (the
#: needle): the cell table's SearchBuilder "contains", "starts with" and
#: "ends with" and their negations (a "does not contain" keeps a cell whose
#: text is empty, as the table does).
STRING_OPS = ("contains", "not_contains", "starts_with", "not_starts_with",
              "ends_with", "not_ends_with")
#: Ops with no value: the text is empty (a missing value is empty here, as in
#: the table) or is not.
EMPTY_OPS = ("empty", "not_empty")
#: A needle is a typed word, not a list.
MAX_NEEDLE = 200
#: Groups of conditions inside ``where``: {"any": [...]} (OR) or {"all": [...]}
#: (AND), nested at most this deep.
MAX_GROUP_DEPTH = 2
#: Ops on a column's numeric value. "between" is inclusive at both ends.
NUMERIC_OPS = (">", ">=", "<", "<=", "==", "!=", "between")

#: Defaults when the server config does not set ui.defaults.subset_*.
DEFAULT_THRESHOLD = 200_000
DEFAULT_SIZE = 100_000
DEFAULT_SEED = 0

#: Label a missing value gets as a balance group.
MISSING_GROUP = "(missing)"

_U64 = np.uint64


class SubsetError(ValueError):
    """A subset spec the server cannot apply; answered as 400 (or 404 for an
    unknown column) with a ``reason`` code."""

    def __init__(self, message: str, reason: str = "bad_subset", status: int = 400):
        super().__init__(message)
        self.message, self.reason, self.status = message, reason, status


class SubsetSuperseded(SubsetError):
    """The client asked for another subset of this dataset while this one was
    computed (a part stepped through quickly): the work stops. Answered 409."""

    def __init__(self):
        super().__init__("A newer subset was asked for, so this one is not needed any more.",
                         "subset_superseded", 409)


# What the subset being computed in this thread checks between blocks of
# rows (see claim): raises SubsetSuperseded when the work is not needed.
_cancel_check: "contextvars.ContextVar[Optional[Callable[[], None]]]" = contextvars.ContextVar(
    "subset_cancel_check", default=None)


def _check_cancelled() -> None:
    check = _cancel_check.get()
    if check is not None:
        check()


@dataclass(frozen=True)
class Condition:
    col: str
    op: str
    values: Tuple[Any, ...] = ()
    as_number: bool = False         # a number op that reads a column's text as numbers, as the cell table does (written "as": "number")

    def canonical(self) -> Dict[str, Any]:
        if self.op in TEXT_OPS:
            return {"col": self.col, "op": self.op, "values": list(self.values)}
        if self.op in EMPTY_OPS:
            return {"col": self.col, "op": self.op}
        out = {"col": self.col, "op": self.op, "value": list(self.values) if self.op == "between" else self.values[0]}
        if self.as_number:
            out["as"] = "number"
        return out


@dataclass(frozen=True)
class Group:
    """Conditions joined by OR (``any``) or AND (``all``); items may be groups."""
    logic: str                      # "any" | "all"
    items: Tuple[Any, ...] = ()

    def canonical(self) -> Dict[str, Any]:
        return {self.logic: [i.canonical() for i in self.items]}


def leaves(items) -> List[Condition]:
    """Every condition in ``items``, groups unfolded."""
    out: List[Condition] = []
    for item in items:
        out.extend(leaves(item.items) if isinstance(item, Group) else [item])
    return out


@dataclass(frozen=True)
class SubsetSpec:
    n: Optional[int]
    seed: int = DEFAULT_SEED
    balance: Optional[str] = None
    where: Tuple[Any, ...] = field(default_factory=tuple)   # Condition | Group
    part: int = 0

    def canonical(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"n": self.n, "seed": self.seed}
        if self.balance is not None:
            out["balance"] = self.balance
        if self.where:
            out["where"] = [c.canonical() for c in self.where]
        # Part 0 is written as before parts existed, so its key, its cache
        # entries and every link that names it are unchanged.
        if self.part:
            out["part"] = self.part
        return out

    def key(self) -> str:
        """The spec as compact JSON with a fixed key order: what the client
        sends back, and the cache key."""
        return json.dumps(self.canonical(), separators=(",", ":"), sort_keys=False)

    def columns(self) -> List[str]:
        cols = [c.col for c in leaves(self.where)]
        if self.balance is not None:
            cols.append(self.balance)
        return list(dict.fromkeys(cols))


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def _int(value, name, lo, hi, allow_none=False):
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SubsetError(f"subset {name} must be an integer, got {value!r}")
    if isinstance(value, float):
        if not value.is_integer():
            raise SubsetError(f"subset {name} must be an integer, got {value!r}")
        value = int(value)
    if value < lo or value > hi:
        raise SubsetError(f"subset {name} must be between {lo} and {hi}, got {value}")
    return int(value)


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SubsetError(f"subset condition {name} must be a finite number, got {value!r}")
    return value


def _condition(raw) -> Condition:
    if not isinstance(raw, dict):
        raise SubsetError(f"subset condition must be an object, got {raw!r}")
    col, op = raw.get("col"), raw.get("op")
    if not isinstance(col, str) or not col:
        raise SubsetError("subset condition needs a column name in 'col'")
    if op in TEXT_OPS:
        values = raw.get("values")
        if not isinstance(values, list) or not values:
            raise SubsetError(f"subset condition '{op}' on {col!r} needs a non-empty 'values' list")
        if len(values) > MAX_VALUES:
            raise SubsetError(f"subset condition on {col!r} lists more than {MAX_VALUES} values")
        text = sorted({value_text(v) for v in values})
        return Condition(col, op, tuple(text))
    if op in STRING_OPS:
        needle = raw.get("value")
        if not isinstance(needle, str) or not needle:
            raise SubsetError(f"subset condition '{op}' on {col!r} needs a non-empty text 'value'")
        if len(needle) > MAX_NEEDLE:
            raise SubsetError(f"subset condition '{op}' on {col!r} has text longer than {MAX_NEEDLE} characters")
        return Condition(col, op, (needle,))
    if op in EMPTY_OPS:
        return Condition(col, op, ())
    read_as = raw.get("as")
    if op in NUMERIC_OPS and read_as not in (None, "number"):
        raise SubsetError(f"subset condition '{op}' on {col!r}: 'as' can only be \"number\", got {read_as!r}")
    as_number = read_as == "number"
    if op == "between":
        bounds = raw.get("value")
        if not isinstance(bounds, list) or len(bounds) != 2:
            raise SubsetError(f"subset condition 'between' on {col!r} needs 'value': [low, high]")
        lo, hi = (_number(b, "bound") for b in bounds)
        if lo > hi:
            lo, hi = hi, lo
        return Condition(col, op, (lo, hi), as_number)
    if op in NUMERIC_OPS:
        return Condition(col, op, (_number(raw.get("value"), "value"),), as_number)
    raise SubsetError(f"unknown subset condition op {op!r}; "
                      f"use one of {', '.join(TEXT_OPS + STRING_OPS + EMPTY_OPS + NUMERIC_OPS)}")


def _where_item(raw, depth: int):
    """A condition, or a group {"any"|"all": [...]} at nesting ``depth`` (1 = in ``where``)."""
    if isinstance(raw, dict) and ("any" in raw or "all" in raw):
        logic = "any" if "any" in raw else "all"
        if len(raw) != 1:
            raise SubsetError("a subset condition group has only one key, 'any' or 'all'")
        if depth > MAX_GROUP_DEPTH:
            raise SubsetError(f"subset condition groups nest at most {MAX_GROUP_DEPTH} deep")
        members = raw[logic]
        if not isinstance(members, list) or not members:
            raise SubsetError(f"subset condition group '{logic}' needs a non-empty list")
        return Group(logic, tuple(_where_item(m, depth + 1) for m in members))
    return _condition(raw)


def parse_spec(raw) -> Optional[SubsetSpec]:
    """A validated spec from the ``subset`` parameter (JSON text or a dict).

    ``"all"`` (or an empty value) means no subset and returns None. ``"auto"``
    is resolved by :func:`resolve` and is not accepted here.
    """
    if raw is None:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if text in ("", "all", "null"):
            return None
        if len(text) > MAX_SPEC_CHARS:
            raise SubsetError(f"subset is {len(text)} characters long; at most {MAX_SPEC_CHARS} "
                              "fit in a request. Use fewer filter values.")
        try:
            raw = json.loads(text)
        except ValueError:
            raise SubsetError(f"subset must be JSON, 'all' or 'auto', got {text[:80]!r}")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise SubsetError(f"subset must be a JSON object, got {raw!r}")
    unknown = set(raw) - {"n", "seed", "balance", "where", "part"}
    if unknown:
        raise SubsetError(f"unknown subset field(s): {', '.join(sorted(unknown))}")
    n = _int(raw.get("n"), "n", 1, 2**62, allow_none=True)
    seed = _int(raw.get("seed", DEFAULT_SEED), "seed", 0, MAX_SEED)
    balance = raw.get("balance")
    if balance is not None and (not isinstance(balance, str) or not balance):
        raise SubsetError("subset balance must be an obs column name")
    where = raw.get("where")
    where = [] if where is None else where
    if not isinstance(where, list):
        raise SubsetError("subset where must be a list of conditions")
    if len(where) > MAX_CONDITIONS:
        raise SubsetError(f"subset where has more than {MAX_CONDITIONS} conditions")
    conditions = tuple(_where_item(c, 1) for c in where)
    if len(leaves(conditions)) > MAX_CONDITIONS:
        raise SubsetError(f"subset where has more than {MAX_CONDITIONS} conditions")
    if n is None and balance is not None:
        raise SubsetError("subset balance needs a cell count n")
    part = _int(raw.get("part", 0), "part", 0, 2**62)
    return SubsetSpec(n=n, seed=seed, balance=balance, where=conditions, part=part)


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------

def _splitmix64(x: np.ndarray) -> np.ndarray:
    """splitmix64's output function on a uint64 array (wraps mod 2**64)."""
    with np.errstate(over="ignore"):
        z = x + _U64(0x9E3779B97F4A7C15)
        z = (z ^ (z >> _U64(30))) * _U64(0xBF58476D1CE4E5B9)
        z = (z ^ (z >> _U64(27))) * _U64(0x94D049BB133111EB)
        return z ^ (z >> _U64(31))


def rank_keys(n_obs: int, seed: int) -> np.ndarray:
    """One distinct uint64 key per row; the subset takes the smallest."""
    salt = _splitmix64(np.array([seed], dtype=_U64))[0]
    return _splitmix64(np.arange(n_obs, dtype=_U64) ^ salt)


#: Rows whose rank keys are computed at once when only the smallest are kept.
_KEY_BLOCK = 1 << 20


def _block_rows(n_obs: int, eligible: Optional[np.ndarray], block: int = _KEY_BLOCK):
    """(rows, slice) per block of ``block`` dataset rows: the eligible rows
    in it (every row when ``eligible`` is None) and the block's slice."""
    for start in range(0, n_obs, block):
        stop = min(start + block, n_obs)
        if eligible is None:
            yield np.arange(start, stop, dtype=np.int64), slice(start, stop)
        else:
            yield start + np.flatnonzero(eligible[start:stop]), slice(start, stop)


def _keys(rows: np.ndarray, salt) -> np.ndarray:
    """rank_keys(n_obs, seed)[rows], for the salt of seed."""
    return _splitmix64(rows.astype(_U64) ^ salt)


def _salt(seed: int):
    return _splitmix64(np.array([seed], dtype=_U64))[0]


_MAX_KEY = np.iinfo(np.uint64).max


def _key_limit(fraction: float):
    """The rank key at ``fraction`` of the key range (0 -> 0, 1 -> the top)."""
    if fraction <= 0:
        return 0
    if fraction >= 1:
        return int(_MAX_KEY)
    return min(int(fraction * 2.0**64), int(_MAX_KEY))


def _rank_window(n_obs: int, eligible: Optional[np.ndarray], group_of, n_groups: int, seed: int,
                 sizes, lo, count, block: int = _KEY_BLOCK) -> np.ndarray:
    """For each group g, the eligible rows of g whose rank among g's rows by
    rank key is in [lo[g], lo[g] + count[g]): the rows a sort of every
    eligible row by (group, key) would put there, without that sort.

    Rank keys are splitmix64 outputs, spread evenly over the key range, so
    rank r of a group of size S sits near key r / S of the range. One pass
    over the rows (a block at a time) counts each group's rows below a key a
    little under that window and collects the rows inside it. When a group's
    count or collection does not bracket its ranks the window is widened and
    that group is collected again. The ranks are then exact: only the
    collected rows (about 1.1 x the window) are sorted, and memory stays at
    one block plus them.

    ``group_of(rows, slice)`` gives each row's group (0..n_groups-1).
    """
    salt = _salt(seed)
    sizes = np.maximum(np.asarray(sizes, dtype=np.float64), 1.0)
    lo = np.asarray(lo, dtype=np.int64)
    count = np.asarray(count, dtype=np.int64)
    margin = 0.05 * count + 6 * np.sqrt(lo + count + 1.0) + 16
    fa = np.where(lo > 0, (lo - margin) / sizes, 0.0)
    fb = (lo + count + margin) / sizes
    pending = np.flatnonzero(count > 0)
    out_rows, out_keys, out_groups = [], [], []
    below_all = np.zeros(n_groups, dtype=np.int64)
    while pending.size:
        a = np.zeros(n_groups, dtype=_U64)
        b = np.zeros(n_groups, dtype=_U64)
        a[pending] = [_key_limit(f) for f in fa[pending].tolist()]
        b[pending] = [_key_limit(f) for f in fb[pending].tolist()]
        wanted = np.zeros(n_groups, dtype=bool)
        wanted[pending] = True
        below = np.zeros(n_groups, dtype=np.int64)
        hits = []
        for part, sl in _block_rows(n_obs, eligible, block):
            _check_cancelled()      # one block is ~1M rows: a newer request stops the pass here
            groups = group_of(part, sl)
            keys = _keys(part, salt)
            w = wanted[groups]
            under = w & (keys < a[groups])
            below += np.bincount(groups[under], minlength=n_groups)
            inside = w & ~under & (keys <= b[groups])
            hits.append((part[inside], keys[inside], groups[inside]))
        rows = np.concatenate([h[0] for h in hits]) if hits else np.empty(0, np.int64)
        keys = np.concatenate([h[1] for h in hits]) if hits else np.empty(0, _U64)
        groups = np.concatenate([h[2] for h in hits]) if hits else np.empty(0, np.int64)
        got = np.bincount(groups, minlength=n_groups)
        too_high = below[pending] > lo[pending]
        too_few = below[pending] + got[pending] < lo[pending] + count[pending]
        # a window over the whole key range has every row of its group: final
        whole = (fa[pending] <= 0) & (fb[pending] >= 1)
        retry = pending[(too_high | too_few) & ~whole]
        done = ~np.isin(groups, retry)
        out_rows.append(rows[done]); out_keys.append(keys[done]); out_groups.append(groups[done])
        below_all[np.setdiff1d(pending, retry)] = below[np.setdiff1d(pending, retry)]
        width = np.maximum(fb[retry] - fa[retry], 1e-9)
        fa[retry] = np.where(below[retry] > lo[retry], np.maximum(fa[retry] - 2 * width, 0.0), fa[retry])
        fa[retry] = np.where(fa[retry] < 1e-12, 0.0, fa[retry])
        fb[retry] = np.where(below[retry] + got[retry] < lo[retry] + count[retry],
                             fb[retry] + 2 * width, fb[retry])
        pending = retry
    rows = np.concatenate(out_rows) if out_rows else np.empty(0, np.int64)
    keys = np.concatenate(out_keys) if out_keys else np.empty(0, _U64)
    groups = np.concatenate(out_groups) if out_groups else np.empty(0, np.int64)
    order = np.lexsort((keys, groups))
    g = groups[order]
    rank = np.arange(len(order)) - np.searchsorted(g, g, side="left") + below_all[g]
    return rows[order[(rank >= lo[g]) & (rank < lo[g] + count[g])]]


def _rows_with_smallest_keys(n_obs: int, eligible: Optional[np.ndarray], seed: int, k: int,
                             block: int = _KEY_BLOCK) -> np.ndarray:
    """The k eligible rows (every row when ``eligible`` is None) with the
    smallest rank keys: ``rows[_smallest(rank_keys(n_obs, seed)[rows], k)]``
    without the n_obs-long key array (3 GB at the peak at 95.6M cells)."""
    total = n_obs if eligible is None else int(np.count_nonzero(eligible))
    zeros = lambda part, sl: np.zeros(len(part), dtype=np.int64)  # noqa: E731
    return _rank_window(n_obs, eligible, zeros, 1, seed, [total], [0], [min(k, total)], block)


def partition_quotas(sizes, n: int, part: int):
    """(first rank, count) per group for ``part`` of a balanced partition.

    Part j is the balanced selection (water-filling, balanced_quota) of n
    cells from the cells not in parts 0..j-1. Within a group the parts take
    its cells in rank-key order, so group g's part-j cells are its ranks
    [first[g], first[g] + count[g]). Arithmetic on the group sizes only.
    """
    remaining = np.asarray(sizes, dtype=np.int64).copy()
    first = np.zeros(len(remaining), dtype=np.int64)
    for _ in range(part):
        q = balanced_quota(remaining, n)
        first += q
        remaining -= q
    return first, balanced_quota(remaining, n)


def _smallest(keys: np.ndarray, k: int) -> np.ndarray:
    """Positions of the k smallest keys (keys are distinct, so this is exact)."""
    if k >= len(keys):
        return np.arange(len(keys))
    if k <= 0:
        return np.array([], dtype=np.int64)
    return np.argpartition(keys, k - 1)[:k]


def balanced_quota(sizes: Sequence[int], budget: int) -> np.ndarray:
    """Cells to take from each group: as equal as the group sizes allow.

    Water-filling: a group smaller than its equal share is taken whole and
    its unused share goes to the others; the groups still over their share
    get ``budget // k`` each and the remainder one extra each, in group order.
    Sums to ``min(budget, sum(sizes))``.
    """
    sizes = np.asarray(sizes, dtype=np.int64)
    quota = np.zeros(len(sizes), dtype=np.int64)
    budget = int(min(budget, sizes.sum())) if len(sizes) else 0
    if not len(sizes):
        return quota
    # The smallest group still open is taken whole while it fits its share
    # of what is left; the first that does not fit ends that. Vectorised:
    # step i (groups by size) has budget - (sizes taken before) to share
    # among the len - i groups still open.
    order = np.argsort(sizes, kind="stable")
    ordered = sizes[order]
    before = np.concatenate([[0], np.cumsum(ordered)[:-1]])
    open_count = len(sizes) - np.arange(len(sizes))
    fits = ordered <= (budget - before) // open_count
    t = int(np.argmin(fits)) if not fits.all() else len(sizes)
    quota[order[:t]] = ordered[:t]
    if t < len(sizes):
        left = budget - int(before[t])
        rest = np.sort(order[t:])
        share = left // len(rest)
        quota[rest] = share
        quota[rest[: left - share * len(rest)]] += 1
    return quota


def value_text(v) -> str:
    """The text a value is matched as in ``in``/``not_in`` and grouped by."""
    if isinstance(v, (bool, np.bool_)):
        return "true" if v else "false"
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        return str(int(v)) if float(v).is_integer() else repr(float(v))
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return str(v)


#: The words that name a stored true or false, in any case: the cell table shows them as Yes and No.
_TRUTHS = {"true": True, "yes": True, "false": False, "no": False}


def _named_by(names) -> Callable[[Any], bool]:
    """Whether one of ``names`` names a value (not a missing one). The value is asked: a stored true or false goes by :data:`_TRUTHS`,
    anything else by its own text as it is written, a text "Yes" too."""
    names = set(names)
    truths = {_TRUTHS[n.lower()] for n in names if n.lower() in _TRUTHS}
    return lambda v: bool(v) in truths if isinstance(v, (bool, np.bool_)) else value_text(v) in names


def _is_missing(v) -> bool:
    return v is None or (isinstance(v, (float, np.floating)) and math.isnan(v))


_NUMBER_TEXT = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_BASED_TEXT = re.compile(r"0(?:[xX][0-9a-fA-F]+|[oO][0-7]+|[bB][01]+)")


def _text_number(text) -> float:
    """The number a text stands for where the whole text is one, as the browser reads it ("01", "1.0" and " 1" are 1), else NaN."""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    text = text.strip()
    if _NUMBER_TEXT.fullmatch(text):
        x = float(text)
        return x if math.isfinite(x) else math.nan
    return float(int(text, 0)) if _BASED_TEXT.fullmatch(text) else math.nan


def _numeric(values: Sequence, texts: bool = False) -> np.ndarray:
    """float64 view of a column; missing and non-numeric entries are NaN. With ``texts`` a text that is a number counts as it."""
    arr = np.asarray(values)
    if arr.dtype.kind in "iuf":
        return arr.astype(np.float64, copy=False)
    if arr.dtype.kind == "b":
        return arr.astype(np.float64)
    out = np.full(len(arr), np.nan)
    memo: Dict[Any, float] = {}
    for i, v in enumerate(values):
        if texts and isinstance(v, (str, bytes)):
            x = memo.get(v)
            if x is None:
                x = _text_number(v)
                if len(memo) < _TEXT_MEMO_MAX:
                    memo[v] = x
            out[i] = x
            continue
        if isinstance(v, (bool, np.bool_)):
            out[i] = float(v)
        elif isinstance(v, (int, float, np.integer, np.floating)):
            out[i] = float(v)
    return out


def _text_of(v) -> str:
    """The text a cell table matches a value as: a missing value is empty."""
    return "" if _is_missing(v) else value_text(v)


def _text_test(cond: Condition) -> Callable[[str], bool]:
    """The SearchBuilder string condition on a text, case-insensitively
    (it lower-cases both sides; "Equals" is exact and is ``in``)."""
    op = cond.op
    if op == "empty":
        return lambda t: not t
    if op == "not_empty":
        return lambda t: bool(t)
    needle = cond.values[0].lower()
    negate = op.startswith("not_")
    kind = op[4:] if negate else op
    if kind == "contains":
        test = lambda t: needle in t               # noqa: E731
    elif kind == "starts_with":
        test = lambda t: t.startswith(needle)      # noqa: E731
    else:
        test = lambda t: t.endswith(needle)        # noqa: E731
    return (lambda t: not test(t.lower())) if negate else (lambda t: test(t.lower()))


#: Distinct texts remembered while a string column is tested, so a column of
#: few distinct values is tested once per value, not once per cell.
_TEXT_MEMO_MAX = 100_000


def _string_mask(cond: Condition, values: Sequence) -> np.ndarray:
    """A string condition on a plain column, a block of cells at a time (the
    output is the only thing as long as the column)."""
    n = len(values)
    out = np.empty(n, dtype=bool)
    test, memo = _text_test(cond), {}
    for start in range(0, n, _KEY_BLOCK):
        stop = min(start + _KEY_BLOCK, n)
        block = values[start:stop]
        res = []
        for v in block:
            key = v if isinstance(v, (str, bytes)) else (type(v), v if not _is_missing(v) else None)
            hit = memo.get(key)
            if hit is None:
                hit = test(_text_of(v))
                if len(memo) < _TEXT_MEMO_MAX:
                    memo[key] = hit
            res.append(hit)
        out[start:stop] = res
    return out


def _condition_mask(cond: Condition, values: Sequence) -> np.ndarray:
    """True where a cell passes. A negation leaves out what it names and nothing else, so a missing value passes ``not_in`` and
    ``!=``; it passes no other condition but the text conditions, which see it as empty text like the table does."""
    n = len(values)
    if cond.op in STRING_OPS or cond.op in EMPTY_OPS:
        return _string_mask(cond, values)
    if cond.op in TEXT_OPS:
        named = _named_by(cond.values)
        hit = np.fromiter((not _is_missing(v) and named(v) for v in values),
                          dtype=bool, count=n)
        return hit if cond.op == "in" else ~hit
    return _compare(cond, values)


def _compare(cond: Condition, values: Sequence) -> np.ndarray:
    """A number condition. ``!=`` reads a text that is a number as it, marked so or not: the number named is never among its cells."""
    x = _numeric(values, cond.as_number or cond.op == "!=")
    with np.errstate(invalid="ignore"):
        if cond.op == "between":
            lo, hi = cond.values
            return (x >= lo) & (x <= hi)
        v = cond.values[0]
        return {">": x > v, ">=": x >= v, "<": x < v, "<=": x <= v,
                "==": x == v, "!=": x != v}[cond.op]


class _Values:
    """A column as one Python value per cell (read_column).

    A numeric column may arrive as the ndarray it is stored as (read_column asks the
    reader for it first): the numeric conditions compare it as it is, without the
    Python float per cell (32 bytes each, 3 GB at 95.6M cells) that every other use
    gets by ``values``, which makes that list once, when something asks for it.
    """

    def __init__(self, values):
        self._array = values if isinstance(values, np.ndarray) and values.dtype.kind in "iuf" else None
        self._list = None if self._array is not None else values

    @property
    def values(self):
        if self._list is None:
            self._list = self._array.tolist()
        return self._list

    def __len__(self):
        return len(self._array) if self._array is not None else len(self._list)

    def mask(self, cond: Condition) -> np.ndarray:
        if self._array is not None and cond.op in NUMERIC_OPS:
            return _condition_mask(cond, self._array)
        return _condition_mask(cond, self.values)

    def groups(self, eligible: np.ndarray):
        """(sorted group names, group_of(rows, sl)) for the eligible rows."""
        rows = np.flatnonzero(eligible)
        text = [MISSING_GROUP if _is_missing(self.values[i]) else value_text(self.values[i])
                for i in rows.tolist()]
        names, inverse = np.unique(np.asarray(text, dtype=object), return_inverse=True)
        gid = np.full(len(self), -1, dtype=np.int64)
        gid[rows] = inverse.reshape(-1)
        return names, lambda part, sl: gid[part]


class _Codes:
    """A categorical column as its stored codes and categories.

    Every per-cell question is asked once per category and answered for the
    cells with one numpy lookup: the same answers as asking each cell's
    value, which is categories[code] (None for a code outside them).
    """

    def __init__(self, codes, categories):
        self.codes = np.asarray(codes)
        self.categories = list(categories)
        k = len(self.categories)
        self.k = k
        self.missing = np.array([_is_missing(c) for c in self.categories] + [True], dtype=bool)

    def __len__(self):
        return len(self.codes)

    def ids(self, sl=slice(None)) -> np.ndarray:
        """Category index per cell; k (one past the last) for a missing value."""
        c = self.codes[sl].astype(np.int64, copy=False)
        return np.where((c < 0) | (c >= self.k), self.k, c)

    def mask(self, cond: Condition) -> np.ndarray:
        if cond.op in STRING_OPS or cond.op in EMPTY_OPS:
            # asked once per category; the extra slot is a missing value
            test = _text_test(cond)
            lut = np.array([test(_text_of(None if m else c))
                            for c, m in zip(self.categories, self.missing)] + [test("")], dtype=bool)
        elif cond.op in TEXT_OPS:
            named = _named_by(cond.values)
            hit = np.array([not m and named(c)
                            for c, m in zip(self.categories, self.missing)] + [False], dtype=bool)
            lut = hit if cond.op == "in" else ~hit
        else:
            lut = _compare(cond, [*self.categories, None])
        out = np.empty(len(self.codes), dtype=bool)
        for start in range(0, len(self.codes), _KEY_BLOCK):
            sl = slice(start, start + _KEY_BLOCK)
            out[sl] = lut[self.ids(sl)]
        return out

    def groups(self, eligible: np.ndarray):
        counts = np.zeros(self.k + 1, dtype=np.int64)
        for start in range(0, len(self.codes), _KEY_BLOCK):
            sl = slice(start, start + _KEY_BLOCK)
            counts += np.bincount(self.ids(sl)[eligible[sl]], minlength=self.k + 1)
        text = np.array([MISSING_GROUP if m else value_text(c)
                         for c, m in zip(self.categories, self.missing)] + [MISSING_GROUP], dtype=object)
        names = np.unique(text[counts > 0])
        lut = np.full(self.k + 1, -1, dtype=np.int64)
        present = np.flatnonzero(counts > 0)
        lut[present] = np.searchsorted(names, text[present])
        return names, lambda part, sl: lut[self.ids(part)]


def _column_reader(n_obs: int, read_column, read_codes):
    """``column(name)``: one obs column as _Codes (categorical) or _Values."""
    def column(name):
        coded = read_codes(name) if read_codes is not None else None
        col = _Codes(*coded) if coded is not None else _Values(read_column(name))
        if len(col) != n_obs:
            raise SubsetError(f"obs column {name!r} has {len(col)} entries, expected {n_obs}")
        return col
    return column


def _group_mask(items, logic: str, column) -> np.ndarray:
    out = None
    for item in items:
        if isinstance(item, Group):
            mask = _group_mask(item.items, item.logic, column)
        else:
            mask = column(item.col).mask(item)
        if out is None:
            out = mask
        elif logic == "all":
            out &= mask
        else:
            out |= mask
    return out


def _eligible_rows(spec: SubsetSpec, column) -> Optional[np.ndarray]:
    """The rows the spec's filter keeps, as a mask; None without a filter.

    ``where`` is an AND; a group is an OR (``any``) or a nested AND (``all``).
    Only the column last asked about is kept, so a column named by several
    conditions in a row is read once and two are never held together.
    """
    if not spec.where:
        return None
    last: List[Any] = [None, None]

    def one(name):
        if last[0] != name:
            last[0], last[1] = name, column(name)
        return last[1]

    return _group_mask(spec.where, "all", one)


def parts_of_rows(n_obs: int, spec: SubsetSpec, rows: Sequence[int],
                  read_column: Callable[[str], Sequence],
                  read_codes: Optional[Callable[[str], Optional[Tuple[Sequence, Sequence]]]] = None
                  ) -> List[Optional[int]]:
    """The part of the spec's partition that shows each dataset row; None
    for a row its filter leaves out.

    A row's part follows from its rank by rank key among the eligible rows
    (of its balance group, when balanced): one pass over the keys a block at
    a time, as select_indices makes, without resolving any part.
    """
    column = _column_reader(n_obs, read_column, read_codes)
    eligible = _eligible_rows(spec, column)
    n_eligible = int(n_obs if eligible is None else np.count_nonzero(eligible))
    n = n_eligible if spec.n is None else spec.n
    rows = np.asarray(rows, dtype=np.int64)
    ok = (rows >= 0) & (rows < n_obs)
    if eligible is not None:
        ok[ok] = eligible[rows[ok]]
    if not n or not ok.any():
        return [None] * len(rows)
    salt = _salt(spec.seed)
    mine = _keys(rows[ok], salt)
    if spec.balance is None:
        group = np.zeros(len(mine), dtype=np.int64)
        names, group_of = [0], (lambda part, sl: np.zeros(len(part), dtype=np.int64))
    else:
        names, group_of = column(spec.balance).groups(
            eligible if eligible is not None else np.ones(n_obs, dtype=bool))
        group = group_of(rows[ok], None)
    rank = np.zeros(len(mine), dtype=np.int64)
    sizes = np.zeros(len(names), dtype=np.int64)
    for part, sl in _block_rows(n_obs, eligible):
        groups = group_of(part, sl)
        sizes += np.bincount(groups, minlength=len(names))
        keys = _keys(part, salt)
        for g in np.unique(group):
            at = np.flatnonzero(group == g)
            k = keys[groups == g] if spec.balance is not None else keys
            if len(at) <= 8:     # the usual call: one focused cell
                for i in at:
                    rank[i] += int(np.count_nonzero(k < mine[i]))
            else:
                rank[at] += np.searchsorted(np.sort(k), mine[at], side="left")
    out = np.full(len(rows), -1, dtype=np.int64)
    if spec.balance is None:
        out[ok] = rank // n
    else:
        # parts take each group's cells in rank order: walk the quotas
        parts = max(1, -(-n_eligible // n))
        remaining = sizes.copy()
        first = np.zeros(len(sizes), dtype=np.int64)
        found = np.full(len(mine), -1, dtype=np.int64)
        for p in range(parts):
            q = balanced_quota(remaining, n)
            hit = (found < 0) & (rank >= first[group]) & (rank < first[group] + q[group])
            found[hit] = p
            if (found >= 0).all():
                break
            first += q
            remaining -= q
        out[ok] = found
    return [int(p) if p >= 0 else None for p in out.tolist()]


def select_indices(n_obs: int, spec: SubsetSpec,
                   read_column: Callable[[str], Sequence],
                   read_codes: Optional[Callable[[str], Optional[Tuple[Sequence, Sequence]]]] = None
                   ) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Sorted row indices of the subset, and counts that describe it.

    ``read_column(name)`` returns one obs column for all ``n_obs`` cells.
    ``read_codes(name)``, when given, returns a categorical column as
    ``(codes, categories)`` (None when it is not categorical); the filter and
    the balance groups are then computed per category, not per cell. A
    per-cell Python loop over 95.6 million cells took minutes.
    """
    column = _column_reader(n_obs, read_column, read_codes)
    eligible = _eligible_rows(spec, column)
    n_eligible = int(n_obs if eligible is None else np.count_nonzero(eligible))
    n = n_eligible if spec.n is None else spec.n
    parts = max(1, -(-n_eligible // n)) if n else 1
    if spec.part >= parts:
        raise SubsetError(f"subset part {spec.part} does not exist: {n_eligible:,} cells in parts of "
                          f"{n:,} make {parts:,} part(s), numbered 0-{parts - 1}", "part_out_of_range")
    info: Dict[str, Any] = {"n_total": int(n_obs), "n_eligible": n_eligible,
                            "part": int(spec.part), "parts": int(parts)}

    if parts == 1:
        chosen = np.arange(n_obs) if eligible is None else np.flatnonzero(eligible)
    elif spec.balance is None:
        lo = spec.part * n
        zeros = lambda part, sl: np.zeros(len(part), dtype=np.int64)  # noqa: E731
        chosen = _rank_window(n_obs, eligible, zeros, 1, spec.seed, [n_eligible], [lo],
                              [min(n, n_eligible - lo)])
    else:
        if eligible is None:
            eligible = np.ones(n_obs, dtype=bool)
        names, group_of = column(spec.balance).groups(eligible)
        sizes = np.zeros(len(names), dtype=np.int64)
        for part, sl in _block_rows(n_obs, eligible):
            _check_cancelled()
            sizes += np.bincount(group_of(part, sl), minlength=len(names))
        first, quota = partition_quotas(sizes, n, spec.part)
        chosen = _rank_window(n_obs, eligible, group_of, len(names), spec.seed, sizes, first, quota)
        info["groups"] = {str(name): {"total": int(s), "shown": int(q), "before": int(f)}
                          for name, s, q, f in zip(names, sizes, quota, first)}
    indices = np.sort(chosen).astype(np.int32 if n_obs < 2**31 else np.int64)
    info["n"] = int(len(indices))
    return indices, info


# ---------------------------------------------------------------------------
# Resolution and cache
# ---------------------------------------------------------------------------

@dataclass
class Subset:
    """A resolved subset of one dataset."""
    dataset_path: str
    spec: SubsetSpec
    indices: np.ndarray            # sorted int64 rows of the full dataset
    info: Dict[str, Any]
    _names: Optional[List[str]] = None
    mark: Optional[str] = None     # of its rows (core/axis_marks.py)
    files: Optional[str] = None    # what the files of its own columns were like as it was resolved

    def __len__(self) -> int:
        return len(self.indices)

    def to_rows(self, positions) -> List[int]:
        """Dataset rows for positions in the subset (None stays None: all)."""
        if positions is None:
            return None
        pos = np.asarray(positions, dtype=np.int64)
        if pos.size and (pos.min() < 0 or pos.max() >= len(self.indices)):
            bad = int(pos[(pos < 0) | (pos >= len(self.indices))][0])
            raise IndexError(f"index {bad} is out of range: the subset has "
                             f"{len(self.indices)} cells (0-{len(self.indices) - 1})")
        return self.indices[pos].tolist()

    def to_positions(self, rows) -> List[int]:
        """Positions in the subset of dataset rows; -1 for a row it does not show."""
        rows = np.asarray(rows, dtype=np.int64)
        if not len(self.indices):
            return [-1] * len(rows)
        pos = np.searchsorted(self.indices, rows)
        found = self.indices[np.minimum(pos, len(self.indices) - 1)] == rows
        return np.where(found, pos, -1).tolist()

    def describe(self) -> Dict[str, Any]:
        out = {"subset": self.spec.canonical(), "key": self.spec.key()}
        out.update(self.info)
        return out


_lock = threading.Lock()
_CACHE_SIZE = 16
#: Bound on the cells all cached subsets hold together (indices, and names once
#: /cells asked for them): a filter-only spec on a 20M-cell store holds up to
#: 20M rows, and 16 of those would be gigabytes.
_CACHE_MAX_CELLS = 20_000_000
#: Seconds a requester's most recent subset stays pinned after its last use,
#: and after which a subset nobody used is anybody's to evict.
PIN_S = 600.0
#: Requesters remembered per subset, and with a pin.
MAX_OWNERS = 8
MAX_REQUESTERS = 512


def _held(subset) -> int:
    return len(subset.indices) * (2 if subset._names is not None else 1)


class SubsetCache:
    """The resolved subsets of this process, fair between requesters.

    One budget, as before: ``_CACHE_SIZE`` subsets and ``_CACHE_MAX_CELLS``
    cells held. What is evicted is chosen per requester (the user, else the
    client address; see read_guard.requester). Each subset is charged in
    slots, a slot being 1/16 of the cache (``max(1, cells / 1.25M)``), split
    between the requesters that used it. Over the budget, the requester
    charged the most loses its least recently used subset. A requester
    stepping through seeds or filters, or asking for every cell of a huge
    store, so evicts its own subsets and not everyone else's.

    - Each requester's most recent subset is pinned for ``PIN_S``: a subset
      that one requester shares with the heaviest (the default subset of a
      dataset) is not evicted while the other is looking at it.
    - When the heaviest requester holds nothing but its pins, subsets nobody
      used for ``PIN_S`` go first; then its own pins, the new subset last. A
      new subset that does not fit beside the others' current ones is served
      and not kept.
    - With one requester (the desktop and scripts, requester None) this is
      exactly LRU with the newest subset always kept.

    Callers hold ``_lock``.
    """

    def __init__(self, size: Callable[[Any], int] = _held, clock: Optional[Callable[[], float]] = None,
                 max_entries: Optional[int] = None, max_cells: Optional[int] = None):
        self._size = size
        self._clock = clock or time.monotonic
        self._max_entries = max_entries
        self._max_cells = max_cells
        self._entries: "OrderedDict[Any, Any]" = OrderedDict()        # LRU first
        self._owners: Dict[Any, "OrderedDict[Optional[str], float]"] = {}
        #: requester -> (key, time) of the subset it used last
        self._latest: "OrderedDict[Optional[str], Tuple[Any, float]]" = OrderedDict()

    # the budget is read when used, so a test can lower the module's bounds
    def _limits(self) -> Tuple[int, int]:
        return (self._max_entries or _CACHE_SIZE,
                self._max_cells if self._max_cells is not None else _CACHE_MAX_CELLS)

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, key) -> bool:
        return key in self._entries

    def __iter__(self):
        return iter(list(self._entries))

    def __delitem__(self, key) -> None:
        del self._entries[key]
        self._owners.pop(key, None)

    def keys(self) -> List[Any]:
        return list(self._entries)

    def values(self) -> List[Any]:
        return list(self._entries.values())

    def clear(self) -> None:
        self._entries.clear()
        self._owners.clear()
        self._latest.clear()

    def get(self, key, owner: Optional[str] = None):
        """The subset for ``key`` (None if not held), now used by ``owner``."""
        value = self._entries.get(key)
        if value is not None:
            self._entries.move_to_end(key)
            self._used(key, owner)
        return value

    def put(self, key, value, owner: Optional[str] = None) -> None:
        """Hold ``value``, made for ``owner``, and evict over the budget."""
        self._entries[key] = value
        self._entries.move_to_end(key)
        self._owners.setdefault(key, OrderedDict())
        self._used(key, owner)
        self._evict(key)

    def charges(self) -> Dict[Optional[str], float]:
        """Slots each requester is charged for (shared subsets split evenly)."""
        n, cells = self._limits()
        slot = cells / n
        out: Dict[Optional[str], float] = {}
        for key, value in self._entries.items():
            owners = self._owners[key]
            share = max(1.0, self._size(value) / slot) / len(owners)
            for owner in owners:
                out[owner] = out.get(owner, 0.0) + share
        return out

    def _used(self, key, owner) -> None:
        now = self._clock()
        owners = self._owners[key]
        owners[owner] = now
        owners.move_to_end(owner)
        while len(owners) > MAX_OWNERS:
            owners.popitem(last=False)
        self._latest[owner] = (key, now)
        self._latest.move_to_end(owner)
        while len(self._latest) > MAX_REQUESTERS:
            self._latest.popitem(last=False)

    def _over(self) -> bool:
        n, cells = self._limits()
        return len(self._entries) > n or sum(self._size(v) for v in self._entries.values()) > cells

    def _evict(self, new) -> None:
        while len(self._entries) > 1 and self._over():
            now = self._clock()
            pinned = {key for key, at in self._latest.values() if now - at <= PIN_S}
            charges = self.charges()
            heaviest = max(charges, key=charges.get)
            mine = [k for k in self._entries if heaviest in self._owners[k]]
            victims = ([k for k in mine if k != new and k not in pinned]
                       or [k for k in self._entries
                           if k != new and now - max(self._owners[k].values()) > PIN_S]
                       or [k for k in mine if k != new]
                       or [new])
            del self[victims[0]]
            if victims[0] == new:
                return


_cache = SubsetCache()


def defaults(config) -> Dict[str, int]:
    """ui.defaults.subset_* from the Flask config (flattened as ui_subset_*)."""
    def get(key, default):
        value = config.get(key) if config is not None else None
        return default if value is None else int(value)
    return {
        "threshold": get("ui_subset_threshold", DEFAULT_THRESHOLD),
        "size": max(1, get("ui_subset_size", DEFAULT_SIZE)),
        "seed": get("ui_subset_seed", DEFAULT_SEED),
    }


def auto_spec(n_obs: int, config=None) -> Optional[SubsetSpec]:
    """The subset a dataset opens with: none up to the threshold, else the
    configured size and seed."""
    d = defaults(config)
    if n_obs <= d["threshold"]:
        return None
    return SubsetSpec(n=min(d["size"], n_obs), seed=d["seed"])


def _n_obs(reader, dataset_path) -> int:
    meta = reader.get_metadata(dataset_path) or {}
    shape = meta.get("shape") or ()
    if not shape:
        raise SubsetError(f"cannot subset {dataset_path}: its cell count is unknown", "unavailable", 400)
    return int(shape[0])


def _obs_columns(reader, dataset_path) -> Optional[List[str]]:
    meta = reader.get_metadata(dataset_path) or {}
    return meta.get("obs_columns")


def _readers(reader, dataset_path: str):
    """(read_column, read_codes) over the dataset's obs, for select_indices."""
    take_numeric = getattr(reader, "get_obs_var_numeric", None)

    def read_column(name):
        if take_numeric is not None:
            # a numeric column as the array it is stored as: no Python float per cell
            try:
                array = take_numeric(entity="cells", dataset_path=dataset_path, column_name=name)
            except Exception:
                array = None
            if array is not None:
                return array
        result = reader.get_obs_var(entity="cells", dataset_path=dataset_path,
                                    column_names=[name], include_categories=False)
        data = result.get("data", result) if isinstance(result, dict) else result
        values = data.get(name) if isinstance(data, dict) else data
        if values is None:
            raise SubsetError(f"obs column {name!r} could not be read", "read_failed", 500)
        return values

    get_codes = getattr(reader, "get_obs_var_codes", None)

    def read_codes(name):
        if get_codes is None:
            return None
        return get_codes(entity="cells", dataset_path=dataset_path, column_name=name)

    return read_column, read_codes


def locate_parts(reader, dataset_path: str, spec: SubsetSpec, rows) -> List[Optional[int]]:
    """The part of ``spec`` that shows each dataset row (parts_of_rows)."""
    read_column, read_codes = _readers(reader, dataset_path)
    return parts_of_rows(_n_obs(reader, dataset_path), spec, rows, read_column, read_codes)


def kept_as(dataset_path: str, choice) -> str:
    """The name of a choice of cells for whatever is kept of those cells: the choice as it is written and what the files of its columns are like,
    as get_subset has it. Written over in place, the same choice is of other cells. ``choice``: the resolved Subset, by the files it was
    resolved from; or as a request sends it, asked BEFORE its rows are resolved, so that nothing old is kept under a newer name."""
    if isinstance(choice, Subset):
        return f"{choice.spec.key()}@{choice.files or ''}"
    try:
        spec = parse_spec(choice)
    except SubsetError:
        return str(choice)          # refused, or resolved to another, where its rows are
    if spec is None:
        return ""
    return f"{spec.key()}@{axis_marks.columns(dataset_path, spec.columns()) if spec.columns() else ''}"


#: (client, dataset) -> (serial, spec key) of the newest subset that client
#: asked for; see claim().
_claims: "OrderedDict[Tuple[str, str], Tuple[int, str]]" = OrderedDict()
_claim_serial = itertools.count(1)
_CLAIMS_MAX = 512


def claim(client: Optional[str], dataset_path: str, spec_key: str, low: bool = False) -> Optional[Callable[[], None]]:
    """Note that ``client`` now wants subset ``spec_key`` of the dataset, and
    return the check the computation of that subset runs between blocks.

    A browser stepping through parts asks for part 3, then (before it is
    computed) part 4: the pass over every row for part 3 (5-8 s at 1B cells,
    more on a network disk) serves no one. A request for another subset from
    the same ``client`` (a random id per page, so one browser tab never stops
    another's work) makes the check of the older raise SubsetSuperseded.
    ``low`` (a prefetch of the part after the one shown) claims nothing and
    stops at the next request of any real subset. Requests without a client
    claim nothing and are never stopped.
    """
    if not client:
        return None
    scope = (str(client), dataset_path)
    with _lock:
        newest = _claims.get(scope)
        if low:
            seen = newest[0] if newest else 0
            mine = None
        else:
            mine = (next(_claim_serial), spec_key)
            _claims[scope] = mine
            _claims.move_to_end(scope)
            while len(_claims) > _CLAIMS_MAX:
                _claims.popitem(last=False)

    def check() -> None:
        with _lock:
            now = _claims.get(scope)
        if now is None:
            return
        if low:
            # any real request for ANOTHER subset (the same one is the step to
            # this very part, which then waits for this computation)
            if now[0] != seen and now[1] != spec_key:
                raise SubsetSuperseded()
        elif now != mine and now[1] != spec_key:
            raise SubsetSuperseded()

    return check


def get_subset(reader, dataset_path: str, spec: SubsetSpec, client: Optional[str] = None,
               low: bool = False) -> Subset:
    """The resolved subset for a spec, computed once for the names and the columns it is made from: another column
    written beside them does not resolve it again.

    ``client`` (an id of the page asking, see claim) lets a newer request of
    that page for another subset stop this computation.
    """
    from .read_guard import current_requester
    named, files = axis_marks.names(dataset_path), axis_marks.columns(dataset_path, spec.columns()) if spec.columns() else None
    made_from = ((named, files, freshness.generation(dataset_path), freshness.generation()) if named and (files or not spec.columns())
                 else _store_signature(dataset_path))
    key = (dataset_path, made_from, spec.key())
    check = claim(client, dataset_path, spec.key(), low)
    owner = current_requester()
    while True:
        with _lock:
            hit = _cache.get(key, owner)
            if hit is not None:
                return hit
            running = _computing.get(key)
            if running is None:
                _computing[key] = mine = threading.Event()
        if running is None:
            break
        # the same subset is being computed (a read ahead of this very part):
        # wait for it instead of making it twice, then look again
        running.wait()
    try:
        return _compute_subset(reader, dataset_path, spec, key, check, files)
    finally:
        with _lock:
            _computing.pop(key, None)
        mine.set()


#: subset key -> Event set when its computation ends, while it runs
_computing: "Dict[Tuple, threading.Event]" = {}


#: Memory one subset computation holds per cell of the dataset, in bytes: the worst of the
#: ways a column is read, charged to every subset. Measured on the 95.6M-cell Tahoe store
#: (run-timed, 2026-10-12, 16 cores). A column read as a Python list (a text condition on
#: a numeric column, a balance on a plain column, any string column) holds 32 B a cell
#: for the list and more for what is made of it: six numeric filters read that way at once
#: peaked at 30.5 GB, 5.1 GB each, 53 B a cell. A numeric filter on the array
#: (get_obs_var_numeric) peaked at 10.8 GB for six, 19 B a cell; a random sample at 0.46 GB
#: in all and a balance on a categorical column at 1.1 GB. 55 is the list figure rounded
#: up, so the charge is conservative for the usual filters and right for the worst.
SUBSET_BYTES_PER_CELL = 55
#: Share of the machine's memory the subsets one process computes at once may hold
#: (server.subset_budget_mb unset)
DEFAULT_BUDGET_FRACTION = 0.15
#: Seconds a subset waits for the budget before 503 (server.subset_wait_s)
DEFAULT_WAIT_S = 30.0
DEFAULT_SHARE_PCT = 50
#: A budget no subset reaches (a server only one person uses)
UNLIMITED_BUDGET = 2 ** 62


def default_budget_bytes() -> int:
    """15% of this machine's memory (8 GB when it cannot be read)."""
    try:
        import psutil
        total = psutil.virtual_memory().total
    except Exception:
        total = 8 * 2 ** 30
    return int(total * DEFAULT_BUDGET_FRACTION)


class SubsetPlaces:
    """The memory in which this process computes subsets, shared fairly.

    ``total`` units are held at once (a subset is charged ``weight`` of them: its
    cells times SUBSET_BYTES_PER_CELL when ``total`` is bytes, 1 in the counting
    tests); another subset waits up to ``wait_s``, then is refused (ReadBusyError,
    503 ``read_busy``). A subset larger than the whole budget is not refused: it runs
    alone, when nothing else is held (and is logged), so it can never deadlock.
    A requester (see read_guard.requester) holds at most ``share`` of the units while
    another requester waits (``share_pct`` of them); it may always run one subset,
    and alone it may use them all. It may have one request waiting: a second is
    refused at once, so one requester cannot park every thread of a worker in the
    wait. Requester None (the desktop, scripts) has no share and no such limit.
    """

    def __init__(self, total: int, wait_s: float = DEFAULT_WAIT_S, share_pct: float = DEFAULT_SHARE_PCT):
        self.total = int(total)
        self.wait_s = float(wait_s)
        pct = float(share_pct)
        self.share = (self.total if pct <= 0 or pct >= 100
                      else max(1, int(self.total * pct / 100)))
        self._cond = threading.Condition()
        self._held = 0
        self._by_owner: Dict[str, int] = {}
        #: requester -> its requests waiting for a place
        self._waiting: Dict[Optional[str], int] = {}

    def held(self) -> int:
        return self._held

    def _may_take(self, owner, weight) -> bool:
        if self._held and self._held + weight > self.total:
            return False                          # alone, anything runs; else it must fit
        mine = self._by_owner.get(owner, 0) if owner is not None else 0
        if owner is None or not mine or mine + weight <= self.share:
            return True
        return not any(n for o, n in self._waiting.items() if o != owner)

    @contextmanager
    def take(self, owner: Optional[str] = None, weight: int = 1):
        from .read_guard import ReadBusyError
        weight = max(1, int(weight))
        retry = max(1, int(round(self.wait_s)))
        with self._cond:
            if not self._may_take(owner, weight):
                if owner is not None and self._waiting.get(owner):
                    raise ReadBusyError(f"You are already waiting for {hw('actor')} to compute a cell "
                                        f"subset; try again in a moment{webonly(' (server.subset_budget_mb)')}.",
                                        retry)
                self._waiting[owner] = self._waiting.get(owner, 0) + 1
                try:
                    deadline = time.monotonic() + self.wait_s
                    while not self._may_take(owner, weight):
                        left = deadline - time.monotonic()
                        if left <= 0:
                            raise ReadBusyError(f"{hw('Actor')} is computing other cell subsets; try again "
                                                f"in a moment{webonly(' (server.subset_budget_mb, server.subset_wait_s)')}.", retry)
                        self._cond.wait(left)
                finally:
                    self._waiting[owner] -= 1
                    if not self._waiting[owner]:
                        del self._waiting[owner]
            if weight > self.total:
                logger.warning("A subset needing about %.1f GB is larger than server.subset_budget_mb "
                               "(%.1f GB): it runs alone.", weight / 2 ** 30, self.total / 2 ** 30)
            self._held += weight
            if owner is not None:
                self._by_owner[owner] = self._by_owner.get(owner, 0) + weight
        try:
            yield
        finally:
            with self._cond:
                self._held -= weight
                if owner is not None:
                    self._by_owner[owner] -= weight
                    if not self._by_owner[owner]:
                        del self._by_owner[owner]
                self._cond.notify_all()


_places = SubsetPlaces(default_budget_bytes())


def configure(budget_mb: Optional[float] = None, wait_s: Optional[float] = None,
              share_pct: Optional[float] = None) -> None:
    """The memory the subsets computed at once in this process may hold, in MB
    (None or 0: 15% of the machine's), how long another waits for it (None: 30 s),
    and the percentage of it one requester holds while others wait
    (server.read_user_share_percent; None: 50, 0 or 100: no share)."""
    global _places
    _places = SubsetPlaces(int(budget_mb * 2 ** 20) if budget_mb else default_budget_bytes(),
                           DEFAULT_WAIT_S if wait_s is None else wait_s,
                           DEFAULT_SHARE_PCT if share_pct is None else share_pct)


def _compute_subset(reader, dataset_path: str, spec: SubsetSpec, key, check, files=None) -> Subset:
    """compute_subset within the process's memory budget: a pass over a column of
    every cell holds seconds of CPU and (53 B per cell measured) gigabytes at
    95M cells, and a page asking for many seeds or filters would hold them all.
    Over the budget a request waits, then is answered 503 ``read_busy`` (the web
    client asks again once)."""
    from .read_guard import current_requester
    weight = _n_obs(reader, dataset_path) * SUBSET_BYTES_PER_CELL if reader is not None else 1
    with _places.take(current_requester(), weight):
        return _compute_subset_unbounded(reader, dataset_path, spec, key, check, files)


def _compute_subset_unbounded(reader, dataset_path: str, spec: SubsetSpec, key, check, files) -> Subset:

    n_obs = _n_obs(reader, dataset_path)
    known = _obs_columns(reader, dataset_path)
    missing = [c for c in spec.columns() if known is not None and c not in known]
    if missing:
        raise SubsetError(f"No obs column {', '.join(repr(c) for c in missing)} in this dataset.",
                          "key_not_found", 404)

    read_column, read_codes = _readers(reader, dataset_path)
    token = _cancel_check.set(check)
    try:
        indices, info = select_indices(n_obs, spec, read_column, read_codes)
    finally:
        _cancel_check.reset(token)
    subset = Subset(dataset_path, spec, indices, info, files=files)
    from .read_guard import current_requester
    with _lock:
        _cache.put(key, subset, current_requester())
    return subset


def resolve(reader, dataset_path: str, raw, config=None, client: Optional[str] = None,
            low: bool = False) -> Optional[Subset]:
    """The subset a ``subset`` parameter names, held against the mark of the request (core/axis_marks.py)."""
    try:
        return axis_marks.hold(_resolved(reader, dataset_path, raw, config, client, low))
    except axis_marks.CellsChanged as exc:
        raise SubsetError(str(exc), axis_marks.REASON, 409) from exc


def _resolved(reader, dataset_path: str, raw, config, client: Optional[str], low: bool) -> Optional[Subset]:
    """The subset a ``subset`` parameter names; None for all cells.

    ``auto`` applies the server's default for this dataset's size. A spec
    that keeps every cell (no filter, n at least the cell count) is the
    whole dataset and resolves to None, so it is served exactly as a request
    without a subset is.
    """
    if raw is None:
        return None
    if isinstance(raw, str) and raw.strip() == "auto":
        spec = auto_spec(_n_obs(reader, dataset_path), config)
    else:
        spec = parse_spec(raw)
    if spec is None:
        return None
    if spec.balance is not None:
        # One group per category: past the colour limit (a barcode column has
        # a category per cell) a balanced sample is every group's one cell.
        count = category_rules.category_count(reader.get_metadata(dataset_path), "cells", spec.balance)
        limit = category_rules.MAX_BALANCE_GROUPS
        if count is not None and count > limit:
            raise SubsetError(f"Cannot balance across '{spec.balance}': it has {count:,} categories "
                              f"(the limit is {limit:,}).", "too_many_categories")
    if not spec.where and (spec.n is None or spec.n >= _n_obs(reader, dataset_path)):
        if spec.part:
            raise SubsetError(f"subset part {spec.part} does not exist: these cells form one part (part 0)",
                              "part_out_of_range")
        return None
    return get_subset(reader, dataset_path, spec, client=client, low=low)


# ---------------------------------------------------------------------------
# Carrying a spec to another dataset
# ---------------------------------------------------------------------------

#: The values an ``in`` loses on a dataset, listed per condition, at most this many (the rest are counted).
CARRY_MAX_VALUES = 20


def empty_carry() -> Dict[str, Any]:
    """The report of a carry that pruned nothing and kept no condition."""
    return {"dropped": [], "missing_values": [], "balance": None, "empty": False, "kept": 0}


def _number_column(col) -> bool:
    """Whether a column holds numbers: a number array, categories that are all numbers, or a list of numbers."""
    if isinstance(col, _Codes):
        return bool(col.k) and not bool(np.isnan(_numeric(col.categories)).any())
    if col._array is not None:
        return True
    seen = False
    for v in col.values:
        if isinstance(v, (str, bytes)):
            return False
        if not _is_missing(v):
            seen = True
    return seen


def _kind_fits(cond: Condition, col) -> bool:
    """A number op needs a number column, a text op a column that is not one; ``in``, ``not_in``, ``empty`` and ``not_empty`` fit any."""
    if cond.op in NUMERIC_OPS:
        return cond.as_number or _number_column(col)
    if cond.op in STRING_OPS:
        return not _number_column(col)
    return True


def carry_spec(reader, dataset_path: str, spec: SubsetSpec) -> Tuple[SubsetSpec, Dict[str, Any]]:
    """``spec`` pruned to what the dataset can apply, and a report of what was lost (0.8.3, a subset kept across a dataset switch).

    Per condition of ``where`` (they are ANDed): dropped when its column is not here (``no_column``), or is of the other kind
    (``kind``: a number op on text, a text op on numbers), or no cell passes it (``no_cells``). On a categorical column the values
    of ``in`` and ``not_in`` that no category has are removed (an ``in`` lists them in ``missing_values``, at most
    CARRY_MAX_VALUES a condition); with none left it is dropped (``no_values``). A group is carried whole or dropped whole
    (``group``): a member lost from an OR would narrow it. When what is kept passes no cell at all the whole filter is dropped
    (``empty``). ``balance`` is dropped when its column is not here or has too many categories to balance. ``n``, ``seed`` and
    ``part`` are untouched: the caller decides them.

    Returns the pruned spec (a spec with no filter and no balance when nothing could be kept) and the report
    ``{dropped: [{col, op, reason}], missing_values: [{col, values, more}], balance: None | {col, reason}, empty, kept}``.
    A column is read once per condition, the cost the resolve that follows pays anyway, within the same memory budget.
    """
    from .read_guard import current_requester
    weight = _n_obs(reader, dataset_path) * SUBSET_BYTES_PER_CELL if reader is not None else 1
    with _places.take(current_requester(), weight):
        return _carry_spec_unbounded(reader, dataset_path, spec)


def _carry_spec_unbounded(reader, dataset_path: str, spec: SubsetSpec) -> Tuple[SubsetSpec, Dict[str, Any]]:
    n_obs = _n_obs(reader, dataset_path)
    known = _obs_columns(reader, dataset_path)
    here = (lambda name: True) if known is None else (lambda name: name in known)
    read_column, read_codes = _readers(reader, dataset_path)
    column = _column_reader(n_obs, read_column, read_codes)
    report = empty_carry()
    kept: List[Any] = []
    lost_values: List[Dict[str, Any]] = []
    running = None
    for item in spec.where:
        _check_cancelled()
        # one column read at a time, as the resolve does
        last: List[Any] = [None, None]

        def one(name, last=last):
            if last[0] != name:
                last[0], last[1] = name, column(name)
            return last[1]

        if isinstance(item, Group):
            why = None
            for leaf in leaves([item]):
                if not here(leaf.col):
                    why = leaf.col
                    break
                if not _kind_fits(leaf, one(leaf.col)):
                    why = leaf.col
                    break
            mask = None if why is not None else _group_mask(item.items, item.logic, one)
            if why is not None or not bool(mask.any()):
                report["dropped"].append({"col": why if why is not None else leaves([item])[0].col, "op": item.logic, "reason": "group"})
                continue
            kept.append(item)
            running = mask if running is None else (running & mask)
            continue
        if not here(item.col):
            report["dropped"].append({"col": item.col, "op": item.op, "reason": "no_column"})
            continue
        col = one(item.col)
        if not _kind_fits(item, col):
            report["dropped"].append({"col": item.col, "op": item.op, "reason": "kind"})
            continue
        cond, lost = item, []
        if item.op in TEXT_OPS and isinstance(col, _Codes):
            here_too = [c for c, m in zip(col.categories, col.missing) if not m]
            present = {value_text(c) for c in here_too if not isinstance(c, (bool, np.bool_))}
            truths = {bool(c) for c in here_too if isinstance(c, (bool, np.bool_))}
            have = [v for v in item.values if v in present or _TRUTHS.get(v.lower()) in truths]
            lost = [v for v in item.values if v not in have]
            if not have:
                report["dropped"].append({"col": item.col, "op": item.op, "reason": "no_values"})
                continue
            cond = Condition(item.col, item.op, tuple(have))
        mask = col.mask(cond)
        if not bool(mask.any()):
            report["dropped"].append({"col": item.col, "op": item.op, "reason": "no_cells"})
            continue
        kept.append(cond)
        running = mask if running is None else (running & mask)
        if lost and item.op == "in":
            lost_values.append({"col": item.col, "values": lost[:CARRY_MAX_VALUES], "more": max(0, len(lost) - CARRY_MAX_VALUES)})
    if kept and running is not None and not bool(running.any()):
        # each passes cells, together they pass none: no filter is better than an empty one
        kept, lost_values, report["empty"] = [], [], True
    report["kept"] = len(kept)
    report["missing_values"] = lost_values
    balance = spec.balance
    if balance is not None:
        if not here(balance):
            report["balance"] = {"col": balance, "reason": "no_column"}
            balance = None
        else:
            count = category_rules.category_count(reader.get_metadata(dataset_path), "cells", balance)
            if count is not None and count > category_rules.MAX_BALANCE_GROUPS:
                report["balance"] = {"col": balance, "reason": "too_many_categories"}
                balance = None
    return replace(spec, where=tuple(kept), balance=balance), report


def clear(dataset_path: Optional[str] = None) -> None:
    with _lock:
        if dataset_path is None:
            _cache.clear()
        else:
            for key in [k for k in _cache if k[0] == dataset_path]:
                del _cache[key]


# ---------------------------------------------------------------------------
# The reader view
# ---------------------------------------------------------------------------

def _take_rows(data, rows: np.ndarray):
    """``data`` restricted to ``rows`` along its first axis."""
    if isinstance(data, list):
        return [data[i] for i in rows.tolist()]
    if hasattr(data, "shape") and len(getattr(data, "shape", ())) >= 1:
        return data[rows]
    return data


def _take_cols(data, cols: np.ndarray):
    if isinstance(data, list):
        return [_take_rows(row, cols) for row in data]
    if hasattr(data, "shape") and len(data.shape) == 2:
        return data[:, cols]
    if hasattr(data, "shape") and len(data.shape) == 1:
        return data[cols]
    return data


class SubsetView:
    """A reader that serves ``adata[subset.indices]``.

    Only the cell axis changes. Gene-axis methods, uns and anything not
    defined here go to the wrapped reader untouched.
    """

    def __init__(self, reader, subset: Subset):
        self._reader = reader
        self.subset = subset

    def __getattr__(self, name):
        return getattr(self._reader, name)

    @property
    def base(self):
        """The reader of the whole dataset."""
        return self._reader

    def at_dataset_rows(self) -> "DatasetRowsView":
        """The same view, with the cells a read names given as dataset rows."""
        return DatasetRowsView(self._reader, self.subset)

    def _rows(self, positions) -> List[int]:
        """Dataset rows of the cells a read names."""
        return self.subset.to_rows(positions)

    # -- metadata -----------------------------------------------------------

    def get_metadata(self, dataset_path, *args, **kwargs):
        meta = self._reader.get_metadata(dataset_path, *args, **kwargs)
        if not meta:
            return meta
        n = len(self.subset)
        meta = dict(meta)
        shape = tuple(meta.get("shape") or ())
        if shape:
            meta["shape"] = (n,) + tuple(shape[1:])
        for field_name, both in (("obsm_info", False), ("layers_info", False), ("obsp_info", True)):
            info = meta.get(field_name)
            if not isinstance(info, dict):
                continue
            resized = {}
            for key, entry in info.items():
                entry_shape = tuple((entry or {}).get("shape") or ())
                if entry_shape:
                    entry = dict(entry)
                    new_shape = (n,) + entry_shape[1:]
                    if both and len(entry_shape) == 2:
                        new_shape = (n, n)
                    entry["shape"] = new_shape
                resized[key] = entry
            meta[field_name] = resized
        meta["subset"] = self.subset.describe()
        return meta

    # -- names --------------------------------------------------------------

    def get_cell_gene_names(self, dataset_path, entity, use_cache=True):
        if entity != "cells":
            return self._reader.get_cell_gene_names(dataset_path, entity, use_cache=use_cache)
        sub = self.subset
        take = getattr(self._reader, "get_cell_gene_names_at", None)
        if take is not None:
            # Only the subset's names are read (by index, chunk by chunk);
            # reading every name of a 95-million-cell store to keep 100,000
            # was most of the time it took to open one. The reader caches
            # them in its DatasetCache, under its memory accounting.
            return list(take(dataset_path, "cells", sub.indices))
        if sub._names is None:
            names = self._reader.get_cell_gene_names(dataset_path, "cells", use_cache=use_cache)
            sub._names = [names[i] for i in sub.indices.tolist()]
        return list(sub._names)

    # -- cell-axis reads ----------------------------------------------------
    #
    # Two cases each. Named cells (a focused cell's row, a handful of
    # positions): their dataset rows go to the reader as a short index list.
    # The whole axis: the reader reads all cells exactly as an unsubset
    # request would, and the result is cut to the subset's rows.

    def get_obs_var(self, entity="cells", dataset_path=None, indices=None,
                    column_names=None, include_categories=True):
        # obs columns are read by index: decoding a categorical for 100,000
        # cells is cheaper than for all of them, and the sorted subset rows
        # are what h5py needs too.
        if entity == "cells":
            indices = (self.subset.indices.tolist() if indices is None
                       else self._rows(indices))
        return self._reader.get_obs_var(entity=entity, dataset_path=dataset_path, indices=indices,
                                        column_names=column_names,
                                        include_categories=include_categories)

    def get_obs_var_numeric(self, entity="cells", dataset_path=None, column_name=None, indices=None):
        take = getattr(self._reader, "get_obs_var_numeric", None)
        if take is None:
            return None
        if entity == "cells":
            indices = (self.subset.indices.tolist() if indices is None
                       else self._rows(indices))
        return take(entity=entity, dataset_path=dataset_path, column_name=column_name, indices=indices)

    def get_obs_var_codes(self, entity="cells", dataset_path=None, column_name=None, indices=None,
                          used_only=False, ranked=False):
        if entity == "cells":
            indices = (self.subset.indices.tolist() if indices is None
                       else self._rows(indices))
        return self._reader.get_obs_var_codes(entity=entity, dataset_path=dataset_path,
                                              column_name=column_name, indices=indices,
                                              used_only=used_only, ranked=ranked)

    def get_obsm_varm(self, entity="cells", key=None, dataset_path=None, indices=None,
                      col_indices=None, column_name=None):
        # The subset's rows are read by index, as obs columns are: the reader
        # gathers them chunk by chunk (a random subset touches every chunk, so
        # the time stays O(N), but memory is one chunk plus the subset). Read
        # whole and then cut, a 100,000-cell subset of a 1B-cell store
        # materialised the full X_umap column: 4.4 GiB per request
        # (settylab/annzarro#77).
        if entity != "cells":
            rows = indices
        elif indices is None:
            # the array itself: a 100,000-item list and back cost 2.6 ms of
            # a 15 ms UMAP column at 1M cells
            rows = self.subset.indices
        else:
            rows = self._rows(indices)
        return self._reader.get_obsm_varm(entity=entity, key=key, dataset_path=dataset_path,
                                          indices=rows, col_indices=col_indices,
                                          column_name=column_name)

    def get_obsp_varp(self, key=None, entity="cells", dataset_path=None,
                      row_indices=None, col_indices=None):
        if entity != "cells":
            return self._reader.get_obsp_varp(key=key, entity=entity, dataset_path=dataset_path,
                                              row_indices=row_indices, col_indices=col_indices)
        # Rows are read by index (a focused cell's row is the reader's one-row
        # fast path), whole, and then cut to the subset's columns.
        rows = (self.subset.indices.tolist() if row_indices is None
                else self._rows(row_indices))
        data = self._reader.get_obsp_varp(key=key, entity=entity, dataset_path=dataset_path,
                                          row_indices=rows, col_indices=None)
        cols = (self.subset.indices if col_indices is None
                else np.asarray(self.subset.to_rows(col_indices), dtype=np.int64))
        return _take_cols(data, cols)

    def get_X(self, dataset_path=None, row_indices=None, col_indices=None):
        return self._matrix(lambda rows: self._reader.get_X(dataset_path, rows, col_indices),
                            row_indices, col_indices)

    def get_layer(self, layer_name, dataset_path=None, row_indices=None, col_indices=None):
        return self._matrix(lambda rows: self._reader.get_layer(layer_name, dataset_path, rows, col_indices),
                            row_indices, col_indices)

    def _matrix(self, read, row_indices, col_indices=None):
        if row_indices is not None:
            return read(self._rows(row_indices))
        if col_indices is not None:
            # A few columns (a gene's column): ask the reader for the subset's
            # rows of them. For sparse matrices only those rows are kept
            # (ZarrReader._rows_of_major_slices) instead of a 50-million-row
            # column built, cached and then cut.
            return read(self.subset.indices.tolist())
        return _take_rows(read(None), self.subset.indices)


class DatasetRowsView(SubsetView):
    """A SubsetView whose named cells are dataset rows, not positions.

    For a cell that is not shown, such as a focused cell from another part:
    its obsp row is read whole from the dataset and cut to the subset's
    cells, exactly as a shown cell's row is, and its layer or X row is its
    own. Column indices (obsp ``cols``) and whole-axis reads stay the
    subset's.
    """

    @property
    def n_obs(self) -> int:
        return int(self.subset.info["n_total"])

    def _rows(self, positions) -> List[int]:
        rows = np.asarray(positions, dtype=np.int64)
        if rows.size and (rows.min() < 0 or rows.max() >= self.n_obs):
            bad = int(rows[(rows < 0) | (rows >= self.n_obs)][0])
            raise IndexError(f"dataset row {bad} is out of range: the dataset has "
                             f"{self.n_obs} cells (0-{self.n_obs - 1})")
        return rows.tolist()
