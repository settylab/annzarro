"""Boxes over groups: the ``boxes`` shape with ``"over": "groups"`` (Cell-Gene beyond the matrix limit; design
``cellgene-box-legend-083.md`` A.7 tier 2b and slice A7a).

The browser draws a box over groups from the matrix Dots holds (rows x groups of the Color statistic, after Scale:
``panels/cell-gene/sections.js`` ``buildMatrix``, ``utils/box-summary.js`` ``boxesOf``). Above the matrix limit the server
makes the same records: the statistic of each row in each group from the groups' moments, the scaling, then the box.
The statistics are ``core/group_statistics.py``, the browser's line by line (held to a shared oracle).

The request::

    {"shape": "boxes", "over": "groups", "partitionings": [...], "sets": {...}, "small": {...}, "subset": "<spec>",
     "groups_off": [["c:B cell"], ...], "features": [the grouping shape's features, as the browser plans them],
     "rows": [{"section": 0, "kind": "gene", "feature": "f0"},
              {"section": 1, "kind": "set", "step": "rows_mean" | "rows_sum" | "rows_z", "features": ["f3", "f4"]},
              {"section": 1, "kind": "set", "feature": "f5"},          (a score or any-gene rule)
              {"section": 2, "kind": "set", "count": true},
              {"section": 3, "kind": "empty"}],
     "boxes": "gene_groups" | "group_genes", "statistic": {"stat": ..., "layer": ..., "detect_above": ..., "clip": ...},
     "scaling": "none" | "var" | "group" | "z_groups" | "z_pooled", "bins": 256, "extremes": 20, "whisker": 1.5}

``groups_off`` lists the groups turned off, by their keys as the grouping's reply gives them: they are left out of every
statistic, reference and scaling, as the browser narrows its reply's groups before the model (``utils/drawn-groups.js``);
the reply still lists every group, says which are off (``groups_off``, reply indexes) and numbers a box's ``group`` by
its reply index. ``statistic`` is informational beside the wires: the thresholds and z-score clips are the features' own
as the plot planned them, never re-derived here. ``rows`` are the plot's rows for the Color channel (``planFeatures``' rows, by feature id); a gene row of the ``count``
statistic names no feature. The records:

* ``gene_groups``: one box per row, holding the row's value in every group that is on (an empty row: a box with no
  value); its ``count`` is the number of groups on;
* ``group_genes``: for each section (in the order rows first name it), one box per group, holding that group's value
  for every row of the section (a one-row section: one value); its ``count`` is the section's rows. No group on, under
  ``group_genes``: no box, and blocks of length 0.

**Memory.** A row's moments are dropped once its value per group is taken (a set row keeps its running sum per group).
Under ``gene_groups`` with a scaling of the row alone (``none``, ``var``, ``z_groups``, ``z_pooled``) each row's box is made
and the row dropped: nothing grows with the rows. ``group_genes`` and the ``group`` scaling (each group's minimum and
maximum over every row) hold the rows x groups matrix: ``limits.box_values`` bounds it (refused with ``box_values``, its
count and limit, before any gene is read).

**Two read routes** (A.7 tier 2b). *Gene by gene*: the moments' own reads (``group_features.drive``), one gene's moments
over the groups at a time. *One pass*: every group of every gene of the layer in one read
(``gene_score._Source.row_moments_all``, slice P4a), for plain gene features of one matrix, when its estimate is the lower
and its block fits ``limits.genes_all_groups_mb``; otherwise gene by gene. The two sum in other pieces, so their records
agree within rounding (the moments within 1e-12 relative).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np

from . import cell_groups as cg
from . import cost_limits
from . import gene_moments as gm
from . import gene_score as gs
from . import group_boxes as gb
from . import group_features as gf
from . import group_statistics as st
from . import moments_cache as mc
from .remote import is_remote_path

#: Every field the shape takes with ``over: groups`` (the route pops ``force``).
BODY_FIELDS = ("shape", "over", "features", "partitionings", "sets", "small", "subset", "groups_off", "rows", "boxes",
               "statistic", "scaling", "bins", "extremes", "whisker", "estimate_only", "confirm")
ARRANGEMENTS = ("gene_groups", "group_genes")
_ROW_FIELDS = ("section", "kind", "feature", "features", "step", "count")
_STAT_FIELDS = ("stat", "layer", "detect_above", "clip")

#: Tests force a route: "genes" or "one_pass" (None: by estimate).
FORCE_ROUTE: Optional[str] = None


def _bad(message: str, reason: str = "bad_request", **extra) -> cg.GroupError:
    return cg.GroupError(400, reason, message, **extra)


# --------------------------------------------------------------------------------------------------------------
# The request
# --------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Row:
    section: int
    kind: str                                   # gene | set | empty
    feature: Optional[str] = None               # a gene row's, or a set row's single feature (score or any rule)
    features: Tuple[str, ...] = ()              # a set row's genes, combined by ``step``
    step: Optional[str] = None
    count: bool = False                         # a set row of the groups' sizes

    @property
    def needs(self) -> Tuple[str, ...]:
        """The features whose moments make the row."""
        if self.feature is not None:
            return (self.feature,)
        return self.features


@dataclass(frozen=True)
class Request:
    grouping: cg.Request
    features: Tuple[gf.Feature, ...]
    rows: Tuple[Row, ...]
    boxes: str
    stat: str
    statistic: Dict[str, Any]
    scaling: str
    subset: Any = None
    bins: int = gb.BINS_DEFAULT
    extremes: int = gb.EXTREMES_DEFAULT
    whisker: float = gb.WHISKER_DEFAULT
    estimate_only: bool = False
    confirm: bool = False
    over: str = "groups"
    groups_off: Tuple[Tuple[str, ...], ...] = ()


def _section(raw: Any) -> int:
    if not isinstance(raw, int) or isinstance(raw, bool) or raw < 0:
        raise _bad("A row's section is a whole number, 0 or more.")
    return int(raw)


def _parse_rows(raw: Any, ids: set, stat: str) -> Tuple[Row, ...]:
    if not isinstance(raw, list) or not raw:
        raise _bad("rows must be a non-empty list.")
    out = []
    for r in raw:
        if not isinstance(r, dict):
            raise _bad("A row must be an object.")
        cg._unknown(r, _ROW_FIELDS, "a row")
        section, kind = _section(r.get("section")), r.get("kind")

        def feature(name: Any) -> str:
            if not isinstance(name, str) or name not in ids:
                raise _bad(f"A row names a feature the request does not have: {name!r}.", "bad_feature")
            return name
        if kind == "gene":
            if set(r) - {"section", "kind", "feature"}:
                raise _bad("A gene row has a section and a feature.")
            if r.get("feature") is None:
                if stat != "count":
                    raise _bad("A gene row names its feature (only the count statistic needs none).", "bad_feature")
                out.append(Row(section, "gene"))
            else:
                out.append(Row(section, "gene", feature=feature(r["feature"])))
        elif kind == "set":
            if r.get("count") is True:
                if set(r) - {"section", "kind", "count"}:
                    raise _bad("A count row has nothing else.")
                out.append(Row(section, "set", count=True))
            elif "feature" in r:
                if set(r) - {"section", "kind", "feature"}:
                    raise _bad("A set row with one feature has nothing else.")
                out.append(Row(section, "set", feature=feature(r["feature"])))
            else:
                step, names = r.get("step"), r.get("features")
                if step not in st.ROW_STEPS:
                    raise _bad(f"A set row's step is {', '.join(repr(s) for s in st.ROW_STEPS)}.")
                if not isinstance(names, list) or not names:
                    raise _bad("A set row combines a non-empty list of features.", "bad_feature")
                out.append(Row(section, "set", features=tuple(feature(n) for n in names), step=step))
        elif kind == "empty":
            if set(r) - {"section", "kind"}:
                raise _bad("An empty row has only its section.")
            out.append(Row(section, "empty"))
        else:
            raise _bad("A row's kind is 'gene', 'set' or 'empty'.")
    return tuple(out)


def parse_request(body: Any) -> Request:
    """Validate a ``boxes`` request with ``over: groups``. Refusals are ``cell_groups.GroupError`` (400)."""
    if not isinstance(body, dict):
        raise _bad("The body must be a JSON object.")
    cg._unknown(body, BODY_FIELDS, "the request")
    if body.get("shape") != "boxes" or body.get("over") != "groups":
        raise _bad("This parser takes the boxes shape over groups.", "bad_shape")
    grouping = cg.parse_request({"shape": "grouping", "partitionings": body.get("partitionings"),
                                 "small": body.get("small"), "sets": body.get("sets") or {},
                                 "subset": body.get("subset")})
    features = gf.parse_features(body.get("features") or [])
    statistic = body.get("statistic")
    if not isinstance(statistic, dict):
        raise _bad("statistic is an object: {stat, layer, detect_above}.")
    cg._unknown(statistic, _STAT_FIELDS, "statistic")
    stat = statistic.get("stat")
    if stat not in st.STATISTIC_IDS:
        raise _bad(f"statistic.stat is one of {', '.join(st.STATISTIC_IDS)}.")
    boxes = body.get("boxes")
    if boxes not in ARRANGEMENTS:
        raise _bad(f"boxes is {' or '.join(repr(a) for a in ARRANGEMENTS)}.")
    scaling = body.get("scaling", "none")
    if scaling not in st.SCALINGS:
        raise _bad(f"scaling is one of {', '.join(st.SCALINGS)}.")
    rows = _parse_rows(body.get("rows"), {f.id for f in features}, stat)
    off = body.get("groups_off", [])
    if not isinstance(off, list) or not all(isinstance(key, list) and key and all(isinstance(i, str) for i in key)
                                            for key in off):
        raise _bad("groups_off is a list of group keys, each as the grouping's reply gives it (a list of ids).")
    whisker = body.get("whisker", gb.WHISKER_DEFAULT)
    if not isinstance(whisker, (int, float)) or isinstance(whisker, bool) or not float(whisker) > 0 \
            or float(whisker) == float("inf"):
        raise _bad("whisker is a positive number (1.5 draws Tukey's whiskers).")
    return Request(grouping=grouping, features=features, rows=rows, boxes=boxes, stat=stat, statistic=dict(statistic),
                   scaling=scaling, subset=body.get("subset"), groups_off=tuple(tuple(key) for key in off),
                   bins=gb._int_in(body, "bins", gb.BINS_DEFAULT, gb.BINS_MIN, gb.BINS_MAX),
                   extremes=gb._int_in(body, "extremes", gb.EXTREMES_DEFAULT, 0, gb.EXTREMES_MAX),
                   whisker=float(whisker), estimate_only=cg._flag(body, "estimate_only"),
                   confirm=cg._flag(body, "confirm"))


# --------------------------------------------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Plan:
    """A boxes request over groups: the grouping's plan, the features' reads and the route the estimate chooses."""
    reader: Any
    dataset_path: str
    request: Request
    groups: cg.Plan
    work: gf.Work
    route: str                                  # "genes" or "one_pass"
    one_pass_layer: Optional[str]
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
                "n_cells": self.n_cells, "lane": self.lane, "route": self.route}


def _one_pass_layer(work: gf.Work) -> Optional[str]:
    """The matrix every feature reads when the one pass can serve them all: plain gene features (no z-score), one
    matrix, no score."""
    if work.vectors or len(work.reads) != 1:
        return None
    read = work.reads[0]
    if any(variant != (None, None) for variants in read.thresholds.values() for variant in variants):
        return None
    return read.layer


def plan(reader, dataset_path: str, request: Request) -> Plan:
    """Resolve the grouping and the features against the store and estimate (CMP-1). Reads no column.

    Gene by gene costs what the moments' reads cost (``group_features.plan_work``); the one pass, the whole matrix (a
    CSR or dense one is charged in full: which chunks the grouped cells touch is known only once they are). The lower
    is taken, the one pass only for plain gene features of one matrix."""
    groups = cg.plan(reader, dataset_path, request.grouping)
    work = gf.plan_work(reader, dataset_path, request.features, ())
    layer = _one_pass_layer(work)
    route, read_seconds, whole = "genes", work.seconds, work.whole_matrix
    if layer is not None:
        with gs.open_source(reader, dataset_path, layer) as source:
            entries = int(source.nnz) if source.layout == "csr" else int(source.indptr[-1]) \
                if source.layout == "csc" else source.n_obs * source.n_var
            one = cg._rate_seconds(source.layout, entries, is_remote_path(dataset_path))
        if FORCE_ROUTE == "one_pass" or (FORCE_ROUTE is None and one < read_seconds):
            route, read_seconds, whole = "one_pass", one, True
    seconds = groups.seconds + read_seconds
    light = groups.lane == "light" and not whole and seconds <= gs.live_max_s()
    return Plan(reader=reader, dataset_path=dataset_path, request=request, groups=groups, work=work, route=route,
                one_pass_layer=layer, seconds=seconds, tier=gs.tier_of(seconds), lane="light" if light else "heavy")


# --------------------------------------------------------------------------------------------------------------
# The moments, one feature at a time
# --------------------------------------------------------------------------------------------------------------


def _by_gene(work: gf.Work, reader, dataset_path: str, rows: Optional[np.ndarray], codes: np.ndarray, k: int,
             sizes: np.ndarray, sets, should_stop, pause, on_entries,
             deliver: Callable[[str, np.ndarray], None]) -> Iterator[Tuple[str, Any]]:
    """Each feature's moments over the ``k`` groups (``group_features.accumulate``'s arithmetic, one gene at a time:
    its ``[k, 5]`` is handed to ``deliver`` and dropped). Yields the driver's progress; returns the statuses."""
    bins = gf._Bins(np.asarray(codes), int(k), rows, work.n_cells)
    sizes_f = np.asarray(sizes, dtype=np.float64)
    gene_ids: Dict[Tuple[int, int, Tuple, float], List[str]] = {}
    vector_ids: Dict[Tuple[int, float], List[str]] = {}
    for f in work.features:
        if f.kind == "score":
            vector_ids.setdefault((work.vector_of[("feature", f.id)], f.threshold), []).append(f.id)
        elif f.id in work.gene_target:
            gene_ids.setdefault(work.gene_target[f.id], []).append(f.id)
    done: List[set] = [set() for _ in work.reads]
    constant: set = set()

    def take(r: int, rows_values) -> None:
        read = work.reads[r]
        for col, at, values in rows_values:
            if col in read.thresholds and col not in done[r]:
                values = np.asarray(values)
                for variant, ts in read.thresholds[col].items():
                    outs = [[np.zeros((int(k), 5))] for _ in ts]
                    if variant[0] is None:
                        gf._gene_moments(bins, sizes_f, at, values, ts, outs, should_stop)
                    elif not gf._zgene_moments(bins, sizes_f, work.n_cells, at, values, variant[1], ts, outs,
                                               should_stop, lambda ref, layer=read.layer, col=col:
                                               mc.canary(dataset_path, layer, col, ref)):
                        constant.add((r, col))
                    for t, out in zip(ts, outs):
                        for fid in gene_ids.get((r, col, variant, t), ()):
                            deliver(fid, out[0])
                done[r].add(col)

    sums: Dict[int, Any] = {}

    def begin(v: int) -> None:
        sums[v] = gf._Sums(bins.n_bins, work.vectors[v].thresholds)

    def chunk(v: int, start: int, values: np.ndarray) -> None:
        sums[v].add(bins.index(bins.codes[start:start + values.size]), values)

    def end(v: int) -> None:
        ts = work.vectors[v].thresholds
        outs = [[np.zeros((int(k), 5))] for _ in ts]
        sums.pop(v).write(sizes_f, outs)
        for t, out in zip(ts, outs):
            for fid in vector_ids.get((v, t), ()):
                deliver(fid, out[0])

    vector_status: List[Dict[str, Any]] = []
    for event, payload in gf.drive(work, reader, dataset_path, rows, take=take, done=done, vector_begin=begin,
                                   vector_chunk=chunk, vector_end=end, sets=sets, should_stop=should_stop,
                                   pause=pause, on_entries=on_entries):
        if event == "driven":
            vector_status = payload
        else:
            yield event, payload
    statuses = {}
    for f in work.features:
        if f.kind == "score":
            statuses[f.id] = dict(vector_status[work.vector_of[("feature", f.id)]])
        elif f.id not in work.gene_target:
            statuses[f.id] = {"status": "missing"}
        else:
            statuses[f.id] = {"status": "constant" if f.transform and work.gene_target[f.id][:2] in constant else "ok"}
    return statuses


def _one_pass(work: gf.Work, reader, dataset_path: str, layer: str, by_row: np.ndarray, k: int, should_stop, pause,
              on_entries, deliver: Callable[[str, np.ndarray], None]) -> Iterator[Tuple[str, Any]]:
    """Every plain gene feature's moments from P4a's one pass over the matrix (``row_moments_all``)."""
    read = work.reads[0]
    thresholds = sorted({t for variants in read.thresholds.values() for ts in variants.values() for t in ts})
    total = 0
    with gs.open_source(reader, dataset_path, layer) as source:
        steps = source.row_moments_all(by_row, int(k), thresholds, should_stop, pause,
                                       budget=gs.MOMENT_READ_AHEAD_ENTRIES)
        progress = {"stage": "features", "done": 0, "total": 1, "entries_done": 0, "entries_total": work.entries}
        yield "progress", dict(progress)
        while True:
            try:
                n = next(steps)
            except StopIteration as stop:
                block = stop.value                    # [k, n_var, thresholds, 5]
                break
            total += n
            if on_entries is not None:
                on_entries(n)
            progress["entries_done"] = total
            yield "progress", dict(progress)
    progress["done"] = 1
    yield "progress", dict(progress)
    statuses = {}
    for f in work.features:
        if f.id not in work.gene_target:
            statuses[f.id] = {"status": "missing"}
            continue
        _, col, _, t = work.gene_target[f.id]
        deliver(f.id, np.ascontiguousarray(block[:, col, thresholds.index(t), :]))
        statuses[f.id] = {"status": "ok"}
    return statuses


# --------------------------------------------------------------------------------------------------------------
# The rows, the scaling and the boxes
# --------------------------------------------------------------------------------------------------------------


class _Rows:
    """Each row's value per group as its features' moments arrive (``buildMatrix``), its scaling, and its box."""

    def __init__(self, request: Request, k: int, sizes: np.ndarray):
        self.request, self.k = request, int(k)
        self.sizes = np.asarray(sizes, dtype=np.float64)
        rows = request.rows
        self.n_rows = len(rows)
        self.hold = request.boxes == "group_genes" or request.scaling == "group"
        self.raw = np.full(self.n_rows * self.k, np.nan) if self.hold else None
        self.refs: List[Optional[Tuple[float, float]]] = [None] * self.n_rows
        self.boxes: List[Optional[gb.Box]] = [None] * self.n_rows
        count = request.stat == "count"                  # every row is the groups' sizes: no feature is needed
        self.waiting = [set() if count else set(r.needs) for r in rows]
        self.parts: List[Optional[st.RowCombiner]] = [
            st.RowCombiner(r.step, request.stat, self.k) if r.step is not None and not count else None for r in rows]
        self.single: List[Optional[np.ndarray]] = [None] * self.n_rows
        self.users: Dict[str, List[int]] = {}
        for i, r in enumerate(rows):
            for fid in self.waiting[i]:
                self.users.setdefault(fid, []).append(i)
        self.finished = [False] * self.n_rows
        for i in range(self.n_rows):
            if not self.waiting[i]:
                self._finish(i)

    def take(self, fid: str, m: np.ndarray) -> None:
        for i in self.users.get(fid, ()):
            if self.finished[i] or fid not in self.waiting[i]:
                continue
            row = self.request.rows[i]
            if row.step is not None:
                self.parts[i].add(m)
            else:
                self.single[i] = m
            self.waiting[i].discard(fid)
            if not self.waiting[i]:
                self._finish(i)

    def missing(self, fid: str) -> None:
        """A feature with no moments (a gene the dataset lacks): its rows go on without it."""
        for i in self.users.get(fid, ()):
            if not self.finished[i] and fid in self.waiting[i]:
                self.waiting[i].discard(fid)
                if self.request.rows[i].step is None:
                    self.single[i] = None
                if not self.waiting[i]:
                    self._finish(i)

    def _finish(self, i: int) -> None:
        """``buildMatrix``: the row's raw values and its pooled reference (None: across its groups)."""
        row, stat, k = self.request.rows[i], self.request.stat, self.k
        ref = None
        if row.kind == "empty":
            values = np.full(k, np.nan)
        elif stat == "count" or row.count:
            values = st.statistic_column("count", None, k, self.sizes)
        elif row.step is not None:
            values = self.parts[i].out()             # a group where no gene has a value is NaN, as combineRows
            self.parts[i] = None
        else:
            m = self.single[i]
            if m is None:
                values = np.full(k, np.nan)
            else:
                values = st.statistic_column(stat, m, k)
                ref = st.pooled_reference(m)
            self.single[i] = None
        self.finished[i] = True
        self.refs[i] = ref
        if self.hold:
            self.raw[i * k:(i + 1) * k] = values
        else:
            ref_ = ref if ref is not None else st.across_groups(values, 0, k)
            scaled = st.scale(values, 1, k, self.request.scaling, [ref_])
            self.boxes[i] = self._box([scaled])

    def _box(self, pieces) -> gb.Box:
        r = self.request
        return gb.summarize(pieces, bins=r.bins, extremes=r.extremes, whisker=r.whisker)

    def finish(self) -> Tuple[List[gb.Box], List[Dict[str, int]]]:
        """Every box, in order, and what each is of."""
        for i in range(self.n_rows):
            if not self.finished[i]:
                self.waiting[i].clear()
                self._finish(i)
        k, request = self.k, self.request
        if self.hold:
            refs = [ref if ref is not None else st.across_groups(self.raw, i, k) for i, ref in enumerate(self.refs)]
            values = st.scale(self.raw, self.n_rows, k, request.scaling, refs)
            self.raw = None
            if request.boxes == "gene_groups":
                return ([self._box([values[i * k:(i + 1) * k]]) for i in range(self.n_rows)],
                        [{"section": r.section, "row": i, "count": k} for i, r in enumerate(request.rows)])
            order: List[int] = []
            members: Dict[int, List[int]] = {}
            for i, r in enumerate(request.rows):
                if r.section not in members:
                    members[r.section] = []
                    order.append(r.section)
                members[r.section].append(i)
            boxes, what = [], []
            for s in order:
                idx = np.asarray(members[s], dtype=np.int64)
                for g in range(k):
                    boxes.append(self._box([values[idx * k + g]]))
                    what.append({"section": s, "group": g, "count": int(idx.size)})
            return boxes, what
        return list(self.boxes), [{"section": r.section, "row": i, "count": k} for i, r in enumerate(request.rows)]


def held_values(request: Request, k: int) -> int:
    """The statistic values a request holds at once: rows x groups under Group, over genes or the group scaling, else 0
    (each row is boxed and dropped)."""
    if request.boxes == "group_genes" or request.scaling == "group":
        return len(request.rows) * int(k)
    return 0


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
    route: str = "genes"
    refused: Optional[Dict[str, Any]] = None
    off: List[int] = field(default_factory=list)

    def to_reply(self) -> Tuple[Dict[str, Any], List[Tuple[str, np.ndarray]]]:
        g, _ = self.grouping.to_reply(False)
        head = {"type": "result", "version": gb.ALGORITHM_VERSION, "shape": "boxes", "over": "groups",
                "n_shown": self.grouping.n_shown}
        refused = self.refused or self.grouping.refused
        if refused is not None:
            head["refused"] = refused
            return head, []
        head.update(n_grouped=g["n_grouped"], partitionings=g["partitionings"], groups=g["groups"], small=g["small"],
                    groups_off=self.off, features=self.features, boxes=self.boxes, route=self.route,
                    stats=list(gb.STATS), bins=self.bins, extremes=self.extremes)
        blocks = [("box_stats", self.stats), ("box_hist", self.hist), ("box_extremes", self.extreme_values)]
        head["blocks"] = [{"name": name, "dtype": a.dtype.name, "shape": list(a.shape)} for name, a in blocks]
        return head, blocks


def compute(plan_: Plan, shown_rows: Optional[np.ndarray] = None, *, should_stop=None, pause=None,
            on_entries: Optional[Callable[[int], None]] = None) -> Iterator[Tuple[str, Any]]:
    """The grouping (``cell_groups.compute``, its progress passed through), then the features' moments by the plan's
    route and every box. Yields progress and last ``("result", Result)``."""
    request, work = plan_.request, plan_.work
    grouping = None
    for event, payload in cg.compute(plan_.groups, shown_rows, should_stop=should_stop, pause=pause,
                                     on_entries=on_entries):
        if event == "result":
            grouping = payload
        else:
            yield event, payload
    result = Result(grouping, request.bins, request.extremes, route=plan_.route)
    if grouping.refused is not None:
        yield "result", result
        return
    k = len(grouping.groups)
    # the groups turned off are left out of everything (utils/drawn-groups.js: the browser narrows the reply's groups
    # before the model), so each statistic, reference and scaling is over the groups that are on, as the browser's
    off = {tuple(key) for key in request.groups_off}
    on = np.asarray([g for g, group in enumerate(grouping.groups) if tuple(group["key"]) not in off], dtype=np.int64)
    k_on = int(on.size)
    result.off = [g for g, group in enumerate(grouping.groups) if tuple(group["key"]) in off]
    held, limit = held_values(request, k_on), int(cost_limits.get("box_values"))
    if held > limit:
        result.refused = {"reason": "box_values", "count": held, "limit": limit, "groups": k_on,
                          "rows": len(request.rows),
                          "message": f"The boxes would hold {held:,} values ({k_on:,} groups x {len(request.rows):,} rows); "
                                     f"the limit is {limit:,}. Show fewer groups, or remove a section."}
        yield "result", result
        return
    sizes = np.asarray([g["n"] for g in grouping.groups], dtype=np.int64)
    rows = None if shown_rows is None else np.asarray(shown_rows, dtype=np.int64)
    acc = _Rows(request, k_on, sizes[on])
    take = acc.take if k_on == k else (lambda fid, m: acc.take(fid, np.ascontiguousarray(m[on])))
    route = plan_.route
    if route == "one_pass":
        with gs.open_source(plan_.reader, plan_.dataset_path, plan_.one_pass_layer) as source:
            n_var = source.n_var
        thresholds = {t for variants in work.reads[0].thresholds.values() for ts in variants.values() for t in ts}
        if gm.all_groups_bytes(k, n_var, len(thresholds)) > int(cost_limits.get("genes_all_groups_mb")) << 20:
            route = "genes"                           # the block would not fit: gene by gene
    result.route = route
    if route == "one_pass":
        codes = np.asarray(grouping.codes)
        if rows is None:
            by_row = codes
        else:
            by_row = np.full(work.n_cells, cg._none_of(codes), dtype=codes.dtype)
            by_row[rows] = codes
        statuses = yield from _one_pass(work, plan_.reader, plan_.dataset_path, plan_.one_pass_layer, by_row, k,
                                        should_stop, pause, on_entries, take)
    else:
        statuses = yield from _by_gene(work, plan_.reader, plan_.dataset_path, rows, grouping.codes, k, sizes,
                                       plan_.groups.request.sets, should_stop, pause, on_entries, take)
    for fid, s in statuses.items():
        if s["status"] == "missing":
            acc.missing(fid)
    boxes, what = acc.finish()
    result.features = [{"id": f.id, **statuses[f.id]} for f in work.features]
    for box in what:                          # a group by its index in the reply's groups (every group is listed)
        if "group" in box:
            box["group"] = int(on[box["group"]])
    result.boxes = what
    n = len(boxes)
    result.stats = np.array([b.stats for b in boxes]).reshape(n, len(gb.STATS))
    result.hist = np.array([b.hist for b in boxes]).reshape(n, request.bins)
    result.extreme_values = np.array([b.extremes for b in boxes]).reshape(n, 2, request.extremes)
    yield "result", result
