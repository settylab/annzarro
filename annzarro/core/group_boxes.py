"""Box summaries of genes and scores over the cells shown: the ``boxes`` shape of ``POST /data/cell_groups`` (Cell-Gene
Plot, "Gene, over cells"; design ``cellgene-box-legend-083.md`` A.8, slice A5).

For each feature (a gene of a matrix, optionally z-scored, or a score) the server sends one record over every cell
shown with a finite value: the count, the five numbers of a box with its whisker ends, the mean and SD, a histogram
and the most extreme values. Nothing is sampled and nothing is dropped; a cell with no stored entry of a sparse gene
holds zero and is counted, never materialized.

The request::

    {"shape": "boxes", "over": "cells", "features": [...], "subset": "<spec>",
     "bins": 256, "extremes": 20, "whisker": 1.5, "estimate_only": false, "confirm": false}

``features`` are the grouping shape's (``group_features.parse_features``; a feature's threshold is not used here).
``over`` is ``cells`` (the default), ``groups`` (``core/group_boxes_groups.py``, slice A7a) or ``group_cells``
(``core/group_boxes_cells.py``: the cells of each group). ``points``
(``{"max": 500, "seed": 0}``, optional) adds a seeded sample of single cells beside the records
(``core/group_boxes_points.py``: the blocks ``point_offsets``, ``point_rows`` and ``point_values``). ``bins`` is 16 to 1,024, ``extremes`` 0 to 100,
``whisker`` a positive number; anything else is refused (``bad_request``).

The record (``STATS``, one row of the ``box_stats`` block), over the cells shown whose value is finite (a z-scored
gene's value is its z-score, as the moments take it):

* ``n`` cells with a finite value, ``n_no_value`` cells without, ``n_zero`` cells whose value is exactly 0;
* ``min``, ``q1``, ``median``, ``q3``, ``max``: ``numpy.quantile``'s linear method, bit for bit (the order
  statistics are exact: ``binning``'s select, with a sparse gene's unstored zeros placed by count);
* ``lower`` and ``upper``, the whisker ends as ``matplotlib.cbook.boxplot_stats`` makes them: the smallest value at or
  above ``q1 - whisker * IQR`` and the largest at or below ``q3 + whisker * IQR``, never inside the box;
  ``n_below`` and ``n_above`` count the values beyond them;
* ``mean`` and ``sd`` (population SD, ddof 0, 0 for one value), from two passes: the app's one SD, as the moments'
  ``spreadOf`` (static/js/utils/cell-gene-model.js) and the vocabulary say ("Population SD (divides by n, not
  n - 1)", static/js/utils/vocabulary.js).

Every rule is the browser's own record (``static/js/utils/box-summary.js``, slice A1): its oracle
``tests/data/oracle/box_summary.json`` (numpy and matplotlib) is checked here too, so a box computed by the server
and one computed by the browser from the matrix are one record (tests/core/test_group_boxes.py).

``box_hist`` is ``numpy.histogram(values, bins, range=(min, max))``'s counts; ``box_extremes[f, 0]`` the lowest values
ascending and ``[f, 1]`` the highest descending, NaN where a box has fewer. A box with no finite value has ``n`` 0,
``n_no_value`` its cells, the other counts 0 and NaN elsewhere; so does a feature whose status is not ``ok`` (``missing``: no such gene;
``constant``: a z-scored gene with no spread; ``no_score``: the score could not be computed).

Reads are ``group_features.drive``'s, the moments' own (each gene of a matrix read once, a score's genes riding on its
reads), so the cost model is the moments' plus the box passes over each gene's values (``PASS_RATE``). Memory beside
the read-ahead is one gene's values of the cells shown as float64 and the select's bound (``binning``). Nothing is
cached on the server.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np

from . import binning as bn
from . import cell_groups as cg
from . import gene_score as gs
from . import group_boxes_points as gp
from . import group_features as gf

ALGORITHM_VERSION = 1

#: The record's fields, in the order of the ``box_stats`` block's last axis.
STATS = ("n", "n_no_value", "n_zero", "min", "lower", "q1", "median", "q3", "upper", "max", "mean", "sd",
         "n_below", "n_above")
_AT = {name: i for i, name in enumerate(STATS)}

#: Every field the shape takes (the route pops ``force``).
BODY_FIELDS = ("shape", "over", "features", "subset", "bins", "extremes", "whisker", "estimate_only", "confirm",
               "points")
OVER = ("cells", "groups", "group_cells")
BINS_DEFAULT, BINS_MIN, BINS_MAX = 256, 16, 1024
EXTREMES_DEFAULT, EXTREMES_MAX = 20, 100
WHISKER_DEFAULT = 1.5
_QS = np.array([0.25, 0.5, 0.75])

#: Values per second of the box passes together (count and sums, spread, the exact select, whiskers, histogram and
#: extremes). A planning figure (design A.7): the slice's harness (``scripts/bench_group_boxes.py``) measures it.
PASS_RATE = 40e6


def _bad(message: str, reason: str = "bad_request", **extra) -> cg.GroupError:
    return cg.GroupError(400, reason, message, **extra)


# --------------------------------------------------------------------------------------------------------------
# The request
# --------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Request:
    features: Tuple[gf.Feature, ...]
    over: str = "cells"
    subset: Any = None
    bins: int = BINS_DEFAULT
    extremes: int = EXTREMES_DEFAULT
    whisker: float = WHISKER_DEFAULT
    estimate_only: bool = False
    confirm: bool = False
    points: Optional[gp.Points] = None


def _int_in(body: Dict[str, Any], name: str, default: int, lo: int, hi: int) -> int:
    v = body.get(name, default)
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise _bad(f"{name} is a whole number from {lo} to {hi}.", count=v if isinstance(v, (int, float)) else None,
                   limit=hi)
    return int(v)


def parse_request(body: Any) -> Request:
    """Validate a ``boxes`` request body. Refusals are ``cell_groups.GroupError`` (400), or the score engine's own for a
    score's recipe."""
    if not isinstance(body, dict):
        raise _bad("The body must be a JSON object.")
    over = body.get("over", "cells")
    if over not in OVER:
        raise _bad(f"over is {', '.join(repr(o) for o in OVER)}.")
    if over == "groups":                              # slice A7a: core/group_boxes_groups.py
        from . import group_boxes_groups
        return group_boxes_groups.parse_request(body)
    if over == "group_cells":                         # core/group_boxes_cells.py
        from . import group_boxes_cells
        return group_boxes_cells.parse_request(body)
    cg._unknown(body, BODY_FIELDS, "the request")
    if body.get("shape") != "boxes":
        raise _bad("This parser takes the boxes shape.", "bad_shape")
    features = gf.parse_features(body.get("features"))
    if not features:
        raise _bad("A boxes request names at least one feature.", "bad_feature")
    whisker = body.get("whisker", WHISKER_DEFAULT)
    if not isinstance(whisker, (int, float)) or isinstance(whisker, bool) or not math.isfinite(float(whisker)) \
            or not whisker > 0:
        raise _bad("whisker is a positive number (1.5 draws Tukey's whiskers).")
    points = gp.parse(body.get("points"))
    if points is not None:
        refused = gp.check_limit(points, len(features))
        if refused is not None:
            raise _bad(refused["message"], "box_points", count=refused["count"], limit=refused["limit"])
    return Request(features=features, over=over, subset=body.get("subset"), points=points,
                   bins=_int_in(body, "bins", BINS_DEFAULT, BINS_MIN, BINS_MAX),
                   extremes=_int_in(body, "extremes", EXTREMES_DEFAULT, 0, EXTREMES_MAX),
                   whisker=float(whisker), estimate_only=cg._flag(body, "estimate_only"),
                   confirm=cg._flag(body, "confirm"))


# --------------------------------------------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Plan:
    """What a boxes request reads and costs, before anything is read."""
    reader: Any
    dataset_path: str
    request: Request
    work: gf.Work
    n_cells: int
    box_values: int                 # values the box passes go over (planned)
    seconds: float
    tier: str
    lane: str

    @property
    def entries(self) -> int:
        return self.work.entries

    @property
    def layout(self) -> str:
        layouts = self.work.layouts
        return layouts[0] if len(layouts) == 1 else ("mixed" if layouts else "column")

    @property
    def missing(self) -> Dict[str, Any]:
        return {"genes": list(self.work.missing)} if self.work.missing else {}

    def estimate(self) -> Dict[str, Any]:
        return {"seconds": round(self.seconds, 2), "tier": self.tier, **gs.tier_limits(),
                "try": gs.try_info(self.seconds), "entries": self.entries, "layout": self.layout,
                "n_cells": self.n_cells, "lane": self.lane, "box_values": self.box_values,
                "box_seconds": round(self.box_values / PASS_RATE, 3)}


def plan(reader, dataset_path: str, request: Request) -> Plan:
    """Resolve the features against the store and estimate the request (CMP-1). Reads no gene.

    The reads cost what the moments' cost (``group_features.plan_work``); the box passes go over each gene's values
    once per variant: its stored entries for a sparse gene (a CSR or dense read's batches decode more than the gene
    holds, so a gene is charged its share of the read, at most a column of every cell), every cell for a dense
    column, and every cell for a score. The lane is light only when the request is in the live tier and nothing
    reads a whole matrix (SHR-41)."""
    if request.over == "groups":
        from . import group_boxes_groups
        return group_boxes_groups.plan(reader, dataset_path, request)
    if request.over == "group_cells":
        from . import group_boxes_cells
        return group_boxes_cells.plan(reader, dataset_path, request)
    work = gf.plan_work(reader, dataset_path, request.features, ())
    n_cells = work.n_cells
    box_values = 0
    for r, read in enumerate(work.reads):
        boxes = sum(len(variants) for variants in read.thresholds.values())
        per_gene = n_cells if not read.columns else min(n_cells, read.entries // max(len(read.columns), 1))
        box_values += boxes * int(per_gene)
    box_values += len(work.vectors) * n_cells
    seconds = gs.BASE_SECONDS + work.seconds + box_values / PASS_RATE
    light = seconds <= gs.live_max_s() and not work.whole_matrix
    return Plan(reader=reader, dataset_path=dataset_path, request=request, work=work, n_cells=n_cells,
                box_values=box_values, seconds=seconds, tier=gs.tier_of(seconds), lane="light" if light else "heavy")


# --------------------------------------------------------------------------------------------------------------
# One box
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Box:
    stats: np.ndarray               # float64 [len(STATS)]
    hist: np.ndarray                # float64 [bins]
    extremes: np.ndarray            # float64 [2, extremes]


def empty_box(bins: int, extremes: int, n_no_value: int = 0) -> Box:
    stats = np.full(len(STATS), np.nan)
    stats[_AT["n"]] = 0.0
    stats[_AT["n_no_value"]] = float(n_no_value)
    # the counts are counts (0), the numbers of a box with no value are not (NaN): as the browser's record
    # (utils/box-summary.js and its oracle, tests/data/oracle/box_summary.json "no value")
    for name in ("n_zero", "n_below", "n_above"):
        stats[_AT[name]] = 0.0
    return Box(stats, np.zeros(bins), np.full((2, extremes), np.nan))


def _segments(n: int) -> List[Tuple[int, int]]:
    step = max(int(gs.SEGMENT_ENTRIES), 1)
    return [(a, min(a + step, n)) for a in range(0, n, step)]


def summarize(pieces: Sequence[np.ndarray], implicit: float = 0.0, n_implicit: int = 0, *, bins: int = BINS_DEFAULT,
              extremes: int = EXTREMES_DEFAULT, whisker: float = WHISKER_DEFAULT,
              should_stop: Optional[Callable[[], bool]] = None) -> Box:
    """The record of the values in ``pieces`` (float64 arrays, non-finite values left out and counted) and
    ``n_implicit`` more cells holding ``implicit`` (a sparse gene's unstored cells), which are never materialized.

    Every number is what ``numpy`` gives on the whole column (the ``implicit`` cells written out): the quantiles bit
    for bit, the mean and SD within rounding (two passes, as ``numpy.std``). Works ``SEGMENT_ENTRIES`` at a time."""
    z = int(n_implicit)
    c = float(implicit)

    def segments() -> Iterator[np.ndarray]:
        """The finite values, segment by segment (a copy only where a segment holds a non-finite value)."""
        for p in pieces:
            for a, b in _segments(p.size):
                if should_stop is not None and should_stop():
                    raise gs.ScoreCancelled()
                x = p[a:b]
                fin = np.isfinite(x)
                yield x if fin.all() else x[fin]

    # pass 1: counts, sum, range, and the split around the implicit value
    n_finite = n_no_value = n_zero = n_neg = 0
    total = 0.0
    lo, hi = math.inf, -math.inf
    neg_lo, neg_hi, pos_lo, pos_hi = math.inf, -math.inf, math.inf, -math.inf
    for p in pieces:
        n_no_value += int(p.size - np.count_nonzero(np.isfinite(p)))
    for x in segments():
        if not x.size:
            continue
        n_finite += x.size
        total += float(x.sum())
        lo, hi = min(lo, float(x.min())), max(hi, float(x.max()))
        n_zero += int(np.count_nonzero(x == 0))
        below = x < c
        k = int(np.count_nonzero(below))
        n_neg += k
        if k:
            neg = x[below]
            neg_lo, neg_hi = min(neg_lo, float(neg.min())), max(neg_hi, float(neg.max()))
        if k < x.size:
            pos = x[~below] if k else x
            pos_lo, pos_hi = min(pos_lo, float(pos.min())), max(pos_hi, float(pos.max()))
    n = n_finite + z
    if n == 0:
        return empty_box(bins, extremes, n_no_value)
    if z:
        total += z * c
        lo, hi = min(lo, c), max(hi, c)
        if c == 0:
            n_zero += z
    mean = total / n

    # pass 2: the spread about the mean (numpy.std's two passes)
    squares = 0.0
    for x in segments():
        if x.size:
            d = x - mean
            squares += float(np.dot(d, d))
    if z:
        squares += z * (c - mean) ** 2
    sd = math.sqrt(squares / n)

    # the exact order statistics: below c, then the z implicit cells, then at or above c
    n_pos = n_finite - n_neg
    prev, nxt, gamma = bn.quantile_ranks(n, _QS)
    ranks = np.unique(np.concatenate((prev, nxt)))
    order = np.empty(ranks.size, dtype=np.float64)
    in_neg = ranks < n_neg
    in_pos = ranks >= n_neg + z
    order[~in_neg & ~in_pos] = c
    if in_neg.any():
        order[in_neg] = bn._select(lambda: (x[x < c] for x in segments()), ranks[in_neg], n_neg, neg_lo, neg_hi, 0)
    if in_pos.any():
        order[in_pos] = bn._select(lambda: (x[x >= c] for x in segments()), ranks[in_pos] - n_neg - z, n_pos,
                                   pos_lo, pos_hi, 0)
    q1, median, q3 = bn.quantile_lerp(order[np.searchsorted(ranks, prev)], order[np.searchsorted(ranks, nxt)], gamma)

    # pass 3: the whisker ends (matplotlib.cbook.boxplot_stats)
    iqr = q3 - q1
    lo_fence, hi_fence = q1 - whisker * iqr, q3 + whisker * iqr
    low_in, high_in = math.inf, -math.inf
    for x in segments():
        a = x[x >= lo_fence]
        if a.size:
            low_in = min(low_in, float(a.min()))
        b = x[x <= hi_fence]
        if b.size:
            high_in = max(high_in, float(b.max()))
    if z:
        if c >= lo_fence:
            low_in = min(low_in, c)
        if c <= hi_fence:
            high_in = max(high_in, c)
    lower = q1 if low_in == math.inf or low_in > q1 else low_in
    upper = q3 if high_in == -math.inf or high_in < q3 else high_in

    # pass 4: beyond the whiskers, the histogram and the extremes
    k = int(extremes)
    n_below = n_above = 0
    counts = np.zeros(bins, dtype=np.int64)
    lows: List[np.ndarray] = []
    highs: List[np.ndarray] = []
    for x in segments():
        if not x.size:
            continue
        n_below += int(np.count_nonzero(x < lower))
        n_above += int(np.count_nonzero(x > upper))
        counts += np.histogram(x, bins=bins, range=(lo, hi))[0]
        if k:
            lows.append(np.partition(x, k - 1)[:k] if x.size > k else x.copy())
            highs.append(-np.partition(-x, k - 1)[:k] if x.size > k else x.copy())
    if z:
        if c < lower:
            n_below += z
        if c > upper:
            n_above += z
        counts += np.histogram(np.array([c]), bins=bins, range=(lo, hi))[0] * z
        if k:
            lows.append(np.full(min(z, k), c))
            highs.append(np.full(min(z, k), c))
    ext = np.full((2, k), np.nan)
    if k:
        low = np.sort(np.concatenate(lows))[:k]
        high = np.sort(np.concatenate(highs))[::-1][:k]
        ext[0, :low.size] = low
        ext[1, :high.size] = high

    stats = np.array([n, n_no_value, n_zero, lo, lower, q1, median, q3, upper, hi, mean, sd, n_below, n_above],
                     dtype=np.float64)
    return Box(stats, counts.astype(np.float64), ext)


def _gene_box(at: Optional[np.ndarray], values: np.ndarray, variant: Tuple, n_obs: int,
              shown: Optional[np.ndarray], n_shown: int, request: Request,
              should_stop: Optional[Callable[[], bool]] = None) -> Optional[Box]:
    """One gene's box over the cells shown, from its stored entries (``at`` their dataset rows) or its whole column
    (``at`` None). None for a z-scored gene with no spread. A z-score is ``gene_score.gene_reference``'s over every
    cell of the dataset, clipped, as ``group_features._zgene_moments`` takes it; a non-finite value stays one."""
    transform, clip = variant
    values = np.asarray(values)
    if at is not None:
        at, values = gs._canonical(np.asarray(at), values)
    z_of = None
    if transform == "zscore":
        ref = gs.gene_reference(values, n_obs)
        if ref.constant:
            return None
        mean, sd = ref.mean, ref.sd

        def z_of(x: np.ndarray) -> np.ndarray:
            out = (x - mean) / sd
            return out if clip is None else np.clip(out, -clip, clip)
    if at is None:
        v = values if shown is None else values[shown]
        implicit_n = 0
    elif shown is None:
        v = values
        implicit_n = int(n_obs - at.size)
    else:
        keep = shown[at]
        v = values[keep]
        implicit_n = int(n_shown - np.count_nonzero(keep))
    v = v.astype(np.float64, copy=z_of is not None and v is values)
    implicit = 0.0
    if z_of is not None:
        finite = np.isfinite(v)
        if finite.all():
            v = z_of(v)
        else:
            v[finite] = z_of(v[finite])
        implicit = float(z_of(np.float64(0.0)))
    return summarize([v], implicit, implicit_n, bins=request.bins, extremes=request.extremes,
                     whisker=request.whisker, should_stop=should_stop)


# --------------------------------------------------------------------------------------------------------------
# Computing
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Result:
    n_shown: int
    bins: int
    extremes: int
    features: List[Dict[str, Any]] = field(default_factory=list)      # {"id", "status", "reason"?}, request order
    stats: Optional[np.ndarray] = None                               # float64 [features, len(STATS)]
    hist: Optional[np.ndarray] = None                                # float64 [features, bins]
    extreme_values: Optional[np.ndarray] = None                      # float64 [features, 2, extremes]
    point_offsets: Optional[np.ndarray] = None                       # uint32 [groups + 1] (here one group)
    point_rows: Optional[np.ndarray] = None                          # uint32 [total]
    point_values: Optional[np.ndarray] = None                        # float32 [features, total]

    def to_reply(self) -> Tuple[Dict[str, Any], List[Tuple[str, np.ndarray]]]:
        """The ``result`` frame and its blocks: ``box_stats``, ``box_hist``, ``box_extremes`` and, when the request
        asked for ``points``, ``point_offsets``, ``point_rows`` and ``point_values`` (``group_boxes_points.py``)."""
        blocks = [("box_stats", self.stats), ("box_hist", self.hist), ("box_extremes", self.extreme_values)]
        if self.point_values is not None:
            blocks += [("point_offsets", self.point_offsets), ("point_rows", self.point_rows),
                       ("point_values", self.point_values)]
        head = {"type": "result", "version": ALGORITHM_VERSION, "shape": "boxes", "n_shown": self.n_shown,
                "features": self.features, "stats": list(STATS), "bins": self.bins, "extremes": self.extremes,
                "blocks": [{"name": name, "dtype": a.dtype.name, "shape": list(a.shape)} for name, a in blocks]}
        if self.point_values is not None:
            head["points"] = {"drawn": int(self.point_rows.size), "n_shown": self.n_shown}
        return head, blocks


def compute(plan_: Plan, rows: Optional[np.ndarray] = None, *, should_stop: Optional[Callable[[], bool]] = None,
            pause=None, on_entries: Optional[Callable[[int], None]] = None) -> Iterator[Tuple[str, Any]]:
    """Every feature's box over the cells shown (``rows``: sorted dataset rows, None for every cell). Yields the
    driver's ``("progress", {...})`` (stage ``features``) and last ``("result", Result)``. A plan over groups is
    ``core/group_boxes_groups.py``'s."""
    if plan_.request.over == "groups":
        from . import group_boxes_groups
        yield from group_boxes_groups.compute(plan_, rows, should_stop=should_stop, pause=pause, on_entries=on_entries)
        return
    if plan_.request.over == "group_cells":
        from . import group_boxes_cells
        yield from group_boxes_cells.compute(plan_, rows, should_stop=should_stop, pause=pause, on_entries=on_entries)
        return
    request, work = plan_.request, plan_.work
    n_obs = work.n_cells
    rows = None if rows is None else np.asarray(rows, dtype=np.int64)
    n_shown = n_obs if rows is None else int(rows.size)
    shown = None
    if rows is not None:
        shown = np.zeros(n_obs, dtype=bool)
        shown[rows] = True
    nf, bins, k = len(work.features), request.bins, request.extremes
    point_pos = point_rows = point_values = None
    if request.points is not None:                 # the sample, once for every gene (group_boxes_points.py)
        point_pos, point_rows = gp.sample(n_shown, gp.per_box(request.points, nf), "cells", rows)
        point_values = np.full((nf, point_pos.size), np.nan, dtype=np.float32)
    blank = empty_box(bins, k)
    stats = np.tile(blank.stats, (nf, 1))
    hist = np.zeros((nf, bins))
    ext = np.full((nf, 2, k), np.nan)

    def put(indices: Sequence[int], box: Box) -> None:
        for i in indices:
            stats[i], hist[i], ext[i] = box.stats, box.hist, box.extremes

    # which features each gene variant and each vector fills
    targets: Dict[Tuple[int, int, Tuple], List[int]] = {}
    vector_features: Dict[int, List[int]] = {}
    for i, f in enumerate(work.features):
        if f.kind == "score":
            vector_features.setdefault(work.vector_of[("feature", f.id)], []).append(i)
        elif f.id in work.gene_target:
            r, col, variant, _ = work.gene_target[f.id]
            targets.setdefault((r, col, variant), []).append(i)
    done: List[set] = [set() for _ in work.reads]
    constant: set = set()

    def take(r: int, rows_values) -> None:
        read = work.reads[r]
        for col, at, values in rows_values:
            if col in read.thresholds and col not in done[r]:
                for variant in read.thresholds[col]:
                    box = _gene_box(at, values, variant, n_obs, shown, n_shown, request, should_stop)
                    if box is None:
                        constant.add((r, col, variant))
                    else:
                        put(targets.get((r, col, variant), ()), box)
                    if point_values is not None and box is not None:
                        got = gp.gene_values(at, values, variant, n_obs, point_rows)
                        for i in targets.get((r, col, variant), ()):
                            point_values[i] = got
                done[r].add(col)

    pieces: Dict[int, List[np.ndarray]] = {}

    def begin(v: int) -> None:
        pieces[v] = []

    def chunk(v: int, start: int, values: np.ndarray) -> None:
        pieces[v].append(np.asarray(values, dtype=np.float64))

    def end(v: int) -> None:
        values = pieces.pop(v)
        put(vector_features.get(v, ()), summarize(values, bins=bins, extremes=k, whisker=request.whisker,
                                                  should_stop=should_stop))
        if point_values is not None:               # a score's values are the cells shown, in order
            got = np.concatenate(values)[point_pos].astype(np.float32) if values else None
            for i in vector_features.get(v, ()):
                if got is not None:
                    point_values[i] = got

    vector_status: List[Dict[str, Any]] = []
    for event, payload in gf.drive(work, plan_.reader, plan_.dataset_path, rows, take=take, done=done,
                                   vector_begin=begin, vector_chunk=chunk, vector_end=end, should_stop=should_stop,
                                   pause=pause, on_entries=on_entries):
        if event == "driven":
            vector_status = payload
        else:
            yield event, payload

    def status(f: gf.Feature) -> Dict[str, Any]:
        if f.kind == "score":
            return dict(vector_status[work.vector_of[("feature", f.id)]])
        if f.id not in work.gene_target:
            return {"status": "missing"}
        r, col, variant, _ = work.gene_target[f.id]
        return {"status": "constant" if (r, col, variant) in constant else "ok"}

    features = [{"id": f.id, **status(f)} for f in work.features]
    for i, s in enumerate(features):
        if s["status"] != "ok":                       # no value for any cell: every cell shown is without one
            stats[i] = empty_box(bins, k, n_shown).stats
    result = Result(n_shown=n_shown, bins=bins, extremes=k, features=features, stats=stats, hist=hist,
                    extreme_values=ext)
    if point_values is not None:
        for i, s in enumerate(features):          # a feature with no value for any cell has none in the sample
            if s["status"] != "ok":
                point_values[i] = np.nan
        result.point_offsets = np.array([0, point_pos.size], dtype=np.uint32)
        result.point_rows = point_rows.astype(np.uint32)
        result.point_values = point_values
    yield "result", result
