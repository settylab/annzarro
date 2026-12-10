"""Boxes of the single cells of each group: the ``boxes`` shape with ``"over": "group_cells"`` (Cell-Gene "Group,
over cells" and the split "Gene, over cells"; design 0.9.1 "swarm" section 3).

For each feature and each group that is on, one record over the group's cells shown with a finite value (the
``group_boxes`` record, bit for bit its rules: ``summarize`` per group, a sparse gene's unstored cells counted as
zeros and never written out), and optionally a seeded sample of the group's cells with the feature's value in each
(``group_boxes_points.py``). One reply serves both orientations: it is features x groups either way.

The request::

    {"shape": "boxes", "over": "group_cells", "partitionings": [...], "sets": {...}, "small": {...},
     "subset": "<spec>", "groups_off": [["c:B cell"], ...], "features": [...],
     "bins": 256, "extremes": 20, "whisker": 1.5, "points": {"max": 500, "seed": 0}, "estimate_only": false,
     "confirm": false}

The grouping's fields are ``over: "groups"``'s, ``features`` the grouping shape's (a threshold is not used).

The reply: the grouping's (``groups``, ``small``, ``groups_off``: reply indexes), ``features`` with their status,
``boxes``: ``[{"row": feature index, "group": reply group index}]`` naming each record (feature-major, the groups that
are on), and the blocks ``box_stats`` ``[boxes, 14]``, ``box_hist``, ``box_extremes`` as everywhere and, with
``points``, ``point_offsets`` ``[groups + 1]`` (a group that is off is empty), ``point_rows`` and ``point_values``
``[features, total]``. A request over ``limits.box_count`` boxes (features x groups on) or ``limits.box_points`` points
is refused once the grouping is known (``refused`` in the result, before any gene is read).

Reads are ``group_features.drive``'s; memory beside the read-ahead is one gene's stored entries sorted by group.
Nothing is cached on the server.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np

from . import cell_groups as cg
from . import cost_limits
from . import gene_score as gs
from . import group_boxes as gb
from . import group_boxes_points as gp
from . import group_features as gf

OVER = "group_cells"
BODY_FIELDS = ("shape", "over", "features", "partitionings", "sets", "small", "subset", "groups_off", "bins",
               "extremes", "whisker", "points", "estimate_only", "confirm")


def _bad(message: str, reason: str = "bad_request", **extra) -> cg.GroupError:
    return cg.GroupError(400, reason, message, **extra)


@dataclass(frozen=True)
class Request:
    grouping: cg.Request
    features: Tuple[gf.Feature, ...]
    subset: Any = None
    groups_off: Tuple[Tuple[str, ...], ...] = ()
    bins: int = gb.BINS_DEFAULT
    extremes: int = gb.EXTREMES_DEFAULT
    whisker: float = gb.WHISKER_DEFAULT
    points: Optional[gp.Points] = None
    estimate_only: bool = False
    confirm: bool = False
    over: str = OVER


def parse_request(body: Any) -> Request:
    """Validate a ``boxes`` request with ``over: group_cells`` (``cell_groups.GroupError``, 400)."""
    if not isinstance(body, dict):
        raise _bad("The body must be a JSON object.")
    cg._unknown(body, BODY_FIELDS, "the request")
    if body.get("shape") != "boxes" or body.get("over") != OVER:
        raise _bad("This parser takes the boxes shape over group_cells.", "bad_shape")
    grouping = cg.parse_request({"shape": "grouping", "partitionings": body.get("partitionings"),
                                 "small": body.get("small"), "sets": body.get("sets") or {},
                                 "subset": body.get("subset")})
    features = gf.parse_features(body.get("features"))
    if not features:
        raise _bad("A boxes request names at least one feature.", "bad_feature")
    off = body.get("groups_off", [])
    if not isinstance(off, list) or not all(isinstance(key, list) and key and all(isinstance(i, str) for i in key)
                                            for key in off):
        raise _bad("groups_off is a list of group keys, each as the grouping's reply gives it (a list of ids).")
    whisker = body.get("whisker", gb.WHISKER_DEFAULT)
    if not isinstance(whisker, (int, float)) or isinstance(whisker, bool) or not float(whisker) > 0 \
            or float(whisker) == float("inf"):
        raise _bad("whisker is a positive number (1.5 draws Tukey's whiskers).")
    return Request(grouping=grouping, features=features, subset=body.get("subset"),
                   groups_off=tuple(tuple(key) for key in off),
                   bins=gb._int_in(body, "bins", gb.BINS_DEFAULT, gb.BINS_MIN, gb.BINS_MAX),
                   extremes=gb._int_in(body, "extremes", gb.EXTREMES_DEFAULT, 0, gb.EXTREMES_MAX),
                   whisker=float(whisker), points=gp.parse(body.get("points")),
                   estimate_only=cg._flag(body, "estimate_only"), confirm=cg._flag(body, "confirm"))


# --------------------------------------------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Plan:
    """The grouping's plan, the features' reads and the box passes over every gene's values."""
    reader: Any
    dataset_path: str
    request: Request
    groups: cg.Plan
    work: gf.Work
    box_values: int
    seconds: float
    tier: str
    lane: str

    @property
    def n_cells(self) -> int:
        return self.groups.n_cells

    @property
    def entries(self) -> int:
        return self.groups.entries + self.work.entries

    @property
    def layout(self) -> str:
        layouts = sorted({p.layout for p in self.groups.top.all_parts() if p.entries} | set(self.work.layouts))
        return layouts[0] if len(layouts) == 1 else ("mixed" if layouts else "column")

    @property
    def missing(self) -> Dict[str, Any]:
        return {"genes": list(self.work.missing)} if self.work.missing else {}

    def estimate(self) -> Dict[str, Any]:
        return {"seconds": round(self.seconds, 2), "tier": self.tier, **gs.tier_limits(),
                "try": gs.try_info(self.seconds), "entries": self.entries, "layout": self.layout,
                "n_cells": self.n_cells, "lane": self.lane, "box_values": self.box_values,
                "box_seconds": round(self.box_values / gb.PASS_RATE, 3)}


def plan(reader, dataset_path: str, request: Request) -> Plan:
    """Resolve the grouping and the features against the store and estimate (CMP-1): the grouping's cost, the
    features' reads and the box passes of ``group_boxes`` (every value goes through them once, whatever its group)."""
    groups = cg.plan(reader, dataset_path, request.grouping)
    work = gf.plan_work(reader, dataset_path, request.features, ())
    n_cells = work.n_cells
    box_values = 0
    for read in work.reads:
        boxes = sum(len(variants) for variants in read.thresholds.values())
        per_gene = n_cells if not read.columns else min(n_cells, read.entries // max(len(read.columns), 1))
        box_values += boxes * int(per_gene)
    box_values += len(work.vectors) * n_cells
    seconds = groups.seconds + work.seconds + box_values / gb.PASS_RATE
    light = groups.lane == "light" and not work.whole_matrix and seconds <= gs.live_max_s()
    return Plan(reader=reader, dataset_path=dataset_path, request=request, groups=groups, work=work,
                box_values=box_values, seconds=seconds, tier=gs.tier_of(seconds), lane="light" if light else "heavy")


# --------------------------------------------------------------------------------------------------------------
# One gene's boxes, one per group
# --------------------------------------------------------------------------------------------------------------


def _boxes_by_group(sorted_values: np.ndarray, bounds: np.ndarray, implicit_n: np.ndarray, implicit: float,
                    request: Request, should_stop) -> List[gb.Box]:
    return [gb.summarize([sorted_values[bounds[g]:bounds[g + 1]]], implicit, int(implicit_n[g]), bins=request.bins,
                         extremes=request.extremes, whisker=request.whisker, should_stop=should_stop)
            for g in range(implicit_n.size)]


def _gene_group_boxes(at: Optional[np.ndarray], values: np.ndarray, variant: Tuple, n_obs: int, gid: np.ndarray,
                      sizes: np.ndarray, request: Request, should_stop) -> Optional[List[gb.Box]]:
    """One gene's box in each group that is on (``gid[row]``: its index among them, -1 for a cell in none or not
    shown; ``sizes``: the cells shown in each), from its stored entries (``at`` their dataset rows) or its whole
    column (``at`` None). None for a z-scored gene with no spread."""
    k = sizes.size
    values = np.asarray(values)
    if at is not None:
        at, values = gs._canonical(np.asarray(at), values)
    z_of, constant = gp.z_function(values, variant, n_obs)
    if constant:
        return None
    g = gid if at is None else gid[at]
    keep = g >= 0
    v = values[keep].astype(np.float64)
    g = g[keep]
    implicit = 0.0
    if z_of is not None:
        finite = np.isfinite(v)
        v[finite] = z_of(v[finite])
        implicit = float(z_of(np.float64(0.0)))
    order = np.argsort(g, kind="stable")
    v, g = v[order], g[order]
    bounds = np.searchsorted(g, np.arange(k + 1))
    stored = np.diff(bounds)
    implicit_n = np.zeros(k, dtype=np.int64) if at is None else sizes - stored
    return _boxes_by_group(v, bounds, implicit_n, implicit, request, should_stop)


# --------------------------------------------------------------------------------------------------------------
# Computing
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Result:
    grouping: cg.GroupingResult
    bins: int
    extremes: int
    features: List[Dict[str, Any]] = field(default_factory=list)
    boxes: List[Dict[str, int]] = field(default_factory=list)
    stats: Optional[np.ndarray] = None
    hist: Optional[np.ndarray] = None
    extreme_values: Optional[np.ndarray] = None
    off: List[int] = field(default_factory=list)
    refused: Optional[Dict[str, Any]] = None
    point_offsets: Optional[np.ndarray] = None
    point_rows: Optional[np.ndarray] = None
    point_values: Optional[np.ndarray] = None

    def to_reply(self) -> Tuple[Dict[str, Any], List[Tuple[str, np.ndarray]]]:
        g, _ = self.grouping.to_reply(False)
        head = {"type": "result", "version": gb.ALGORITHM_VERSION, "shape": "boxes", "over": OVER,
                "n_shown": self.grouping.n_shown}
        refused = self.refused or self.grouping.refused
        if refused is not None:
            head["refused"] = refused
            return head, []
        head.update(n_grouped=g["n_grouped"], partitionings=g["partitionings"], groups=g["groups"], small=g["small"],
                    groups_off=self.off, features=self.features, boxes=self.boxes, stats=list(gb.STATS),
                    bins=self.bins, extremes=self.extremes)
        blocks = [("box_stats", self.stats), ("box_hist", self.hist), ("box_extremes", self.extreme_values)]
        if self.point_values is not None:
            blocks += [("point_offsets", self.point_offsets), ("point_rows", self.point_rows),
                       ("point_values", self.point_values)]
            head["points"] = {"drawn": int(self.point_rows.size), "n_shown": self.grouping.n_shown}
        head["blocks"] = [{"name": name, "dtype": a.dtype.name, "shape": list(a.shape)} for name, a in blocks]
        return head, blocks


def _refusal(request: Request, k_on: int) -> Optional[Dict[str, Any]]:
    """The refusal of a request that holds too many boxes or points, from the groups that are on."""
    boxes, limit = len(request.features) * k_on, int(cost_limits.get("box_count"))
    if boxes > limit:
        return {"reason": "box_count", "count": boxes, "limit": limit, "groups": k_on,
                "rows": len(request.features),
                "message": f"The boxes would number {boxes:,} ({k_on:,} groups x {len(request.features):,} rows); "
                           f"the limit is {limit:,}. Turn groups off, or show fewer rows."}
    if request.points is not None:
        return gp.check_limit(request.points, boxes)
    return None


def compute(plan_: Plan, shown_rows: Optional[np.ndarray] = None, *, should_stop=None, pause=None,
            on_entries: Optional[Callable[[int], None]] = None) -> Iterator[Tuple[str, Any]]:
    """The grouping (``cell_groups.compute``, its progress passed through), then every feature's box in every group
    that is on. Yields progress and last ``("result", Result)``."""
    request, work = plan_.request, plan_.work
    grouping = None
    for event, payload in cg.compute(plan_.groups, shown_rows, should_stop=should_stop, pause=pause,
                                     on_entries=on_entries):
        if event == "result":
            grouping = payload
        else:
            yield event, payload
    result = Result(grouping, request.bins, request.extremes)
    if grouping.refused is not None:
        yield "result", result
        return
    n_obs = work.n_cells
    rows = None if shown_rows is None else np.asarray(shown_rows, dtype=np.int64)
    off = {tuple(key) for key in request.groups_off}
    on = [g for g, group in enumerate(grouping.groups) if tuple(group["key"]) not in off]
    k_on, nf, bins, ext_n = len(on), len(work.features), request.bins, request.extremes
    result.off = [g for g, group in enumerate(grouping.groups) if tuple(group["key"]) in off]
    refused = _refusal(request, k_on)
    if refused is not None:
        result.refused = refused
        yield "result", result
        return

    # the group (index among those on) of each cell shown, and of each dataset row
    codes = np.asarray(grouping.codes)
    lut = np.full(int(np.iinfo(codes.dtype).max) + 1, -1, dtype=np.int64)
    for i, g in enumerate(on):
        lut[g] = i
    gid_shown = lut[codes]
    gid = gid_shown if rows is None else np.full(n_obs, -1, dtype=np.int64)
    if rows is not None:
        gid[rows] = gid_shown
    sizes = np.bincount(gid_shown[gid_shown >= 0], minlength=k_on).astype(np.int64)
    shown_order = np.argsort(gid_shown, kind="stable")                  # cells shown by group, the none first
    shown_bounds = np.searchsorted(gid_shown[shown_order], np.arange(k_on + 1))
    shown_rows_all = np.arange(n_obs, dtype=np.int64) if rows is None else rows

    point_rows = point_shown = point_values = None
    each = None if request.points is None else gp.per_box(request.points, nf * k_on)
    offsets = np.zeros(len(grouping.groups) + 1, dtype=np.int64)
    if request.points is not None:
        rows_parts, shown_parts = [], []
        counts = np.zeros(len(grouping.groups), dtype=np.int64)
        for i, g in enumerate(on):
            cells = shown_order[shown_bounds[i]:shown_bounds[i + 1]]
            pos, srows = gp.sample(cells.size, each, "\x1f".join(grouping.groups[g]["key"]),
                                   shown_rows_all[cells])
            rows_parts.append(srows)
            shown_parts.append(cells[pos])
            counts[g] = pos.size
        offsets[1:] = np.cumsum(counts)
        point_rows = np.concatenate(rows_parts) if rows_parts else np.zeros(0, dtype=np.int64)
        point_shown = np.concatenate(shown_parts) if shown_parts else np.zeros(0, dtype=np.int64)
        point_values = np.full((nf, point_rows.size), np.nan, dtype=np.float32)

    blank = gb.empty_box(bins, ext_n)
    stats = np.tile(blank.stats, (nf * k_on, 1))
    hist = np.zeros((nf * k_on, bins))
    ext = np.full((nf * k_on, 2, ext_n), np.nan)

    def put(feature: int, boxes: Sequence[gb.Box]) -> None:
        for i, box in enumerate(boxes):
            at = feature * k_on + i
            stats[at], hist[at], ext[at] = box.stats, box.hist, box.extremes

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
                    boxes = _gene_group_boxes(at, values, variant, n_obs, gid, sizes, request, should_stop)
                    if boxes is None:
                        constant.add((r, col, variant))
                        continue
                    got = None if point_values is None else gp.gene_values(at, values, variant, n_obs, point_rows)
                    for i in targets.get((r, col, variant), ()):
                        put(i, boxes)
                        if got is not None:
                            point_values[i] = got
                done[r].add(col)

    pieces: Dict[int, List[np.ndarray]] = {}

    def begin(v: int) -> None:
        pieces[v] = []

    def chunk(v: int, start: int, values: np.ndarray) -> None:
        pieces[v].append(np.asarray(values, dtype=np.float64))

    def end(v: int) -> None:
        column = np.concatenate(pieces.pop(v)) if pieces[v] else np.zeros(0)
        by_group = column[shown_order]
        boxes = [gb.summarize([by_group[shown_bounds[g]:shown_bounds[g + 1]]], bins=bins, extremes=ext_n,
                              whisker=request.whisker, should_stop=should_stop) for g in range(k_on)]
        for i in vector_features.get(v, ()):
            put(i, boxes)
            if point_values is not None:
                point_values[i] = column[point_shown].astype(np.float32)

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

    result.features = [{"id": f.id, **status(f)} for f in work.features]
    for i, s in enumerate(result.features):
        if s["status"] != "ok":                    # no value for any cell: every cell of a group is without one
            for j in range(k_on):
                stats[i * k_on + j] = gb.empty_box(bins, ext_n, int(sizes[j])).stats
            if point_values is not None:
                point_values[i] = np.nan
    result.boxes = [{"row": i, "group": g} for i in range(nf) for g in on]
    result.stats, result.hist, result.extreme_values = stats, hist, ext
    if point_values is not None:
        result.point_offsets = offsets.astype(np.uint32)
        result.point_rows = point_rows.astype(np.uint32)
        result.point_values = point_values
    yield "result", result
