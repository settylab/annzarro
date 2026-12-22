"""The ``genes`` shape of ``POST /api/v1/data/cell_groups`` (SO-8a): the moments of every gene over one group of cells,
so a Gene Plot can be coloured by a statistic of a group (offered-removal-080 section 10.1).

The cells are one group of a grouping::

    {"shape": "genes", "partitionings": [...], "group": ["c:B cell"], "layer": "logged", "thresholds": [0]}

(``group`` is the group's key as the grouping's ``groups`` list gives it, as a list of ids or its canonical JSON), or
the cells of a table's bitset, as a grouping's table factor sends it::

    {"shape": "genes", "sets": {"t": {"encoding": "bitset-base64", ...}}, "member": "t", "layer": "X"}

``small`` and ``subset`` are the grouping's; ``estimate_only`` and ``confirm`` the route's. ``layer`` is ``X`` or a
layer (default ``X``); ``thresholds`` are one to ``limits.thresholds`` distinct finite numbers (default ``[0]``), the
"expressed above" values the group's ``n_above`` and ``sum_above`` are taken at.

The reply is the moments of ``group_features.MOMENTS``, ``n, sum, sumsq, n_above, sum_above``, over the cells of the
group with a finite value, for every gene: one float64 block ``moments`` of shape ``[n_var, 5 * len(thresholds)]``,
threshold-major (column ``5 * t + m`` is moment ``m`` at ``thresholds[t]``; the first three do not depend on ``t``).
Statistics come from the moments in the browser, as for the Cell-Gene plot, so a change of statistic costs no request.

**The universe** (A5 P2a). ``"universe": true`` adds a second block ``universe``, float64 ``[n_var, 3]``: per gene ``n``, ``mean`` and
``M2`` (centred) over the cells the grouping puts in a group (:func:`universe_of`; a table's cells: every cell shown), so
a browser derives "mean difference vs. rest" from the group's moments and this block. A CSC layer keeps a second accumulator
in the pass that reads every entry anyway; a CSR or dense layer takes it from the moments file when the universe is every
cell (the group read guarded as a z-score's is, :func:`_through_file`), else from one two-bin pass over the universe's rows.

**Reads.** ``gene_score._Source.row_moments``: a CSR matrix reads only the stored ranges of the group's rows, a CSC
matrix every gene, a dense array the row chunks that hold a cell of the group. Memory is the mask (a byte a cell), the
read-ahead and ``n_var * (4 + 2 * thresholds)`` float64.

**Cost.** :func:`coverage` counts the stored entries of the *data chunks* the rows touch (a group scattered over the
dataset touches every chunk: the whole layer), from the row pointers and the chunk size, before anything is read. A
grouping whose codes the worker does not hold yet is resolved when the job runs; until then the estimate is the whole
layer (``coverage.known`` false), and the tier of the exact figure is applied then, in the stream.
"""
from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

import numpy as np

from . import cell_groups as cg
from . import cost_limits
from . import gene_score as gs
from . import group_features as gf
from . import moments_cache as mc
from .remote import is_remote_path

logger = logging.getLogger(__name__)

ALGORITHM_VERSION = 1
SHAPE = "genes"

#: Every field the shape takes (the route's body reader refuses any other).
BODY_FIELDS = ("shape", "partitionings", "small", "group", "groups", "sets", "member", "layer", "thresholds",
               "subset", "estimate_only", "confirm", "force", "transform", "clip", "universe")

#: The moments, as a grouping's features have them.
MOMENTS = gf.MOMENTS
#: Entries read ahead of the arithmetic: a grouping's features'.
READ_AHEAD_ENTRIES = gs.MOMENT_READ_AHEAD_ENTRIES

#: The cost tiers are the score engine's, from the limits in force (``gene_score.tier_of``, ``tier_limits``): asked first
#: above ``limits.ask_first_s``, refused above ``limits.refuse_s``, light lane up to ``gene_score.LIGHT_LANE_S``. The most
#: thresholds a request is compared with is ``limits.thresholds``.


def _bad(message: str, reason: str = "bad_request", **extra) -> cg.GroupError:
    return cg.GroupError(400, reason, message, **extra)


# --------------------------------------------------------------------------------------------------------------
# The request
# --------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Request:
    grouping: Optional[cg.Request]              # the grouping the group is of (None: a table's cells)
    group: Optional[Tuple[str, ...]]            # the group's key
    sets: Dict[str, np.ndarray]                 # ref -> bool per cell shown
    member: Optional[str]                       # the set whose cells are the group
    layer: str
    thresholds: Tuple[float, ...]
    subset: Any = None
    estimate_only: bool = False
    confirm: bool = False
    transform: Optional[str] = None             # None, or "zscore": the moments of each gene's z-score (G1a)
    clip: Optional[float] = None
    universe: bool = False                      # also the moments of the universe of the group (A5 P2a)
    all_groups: bool = False                    # "groups": "all": every group of the grouping in one pass (P4a)


def _group_key(raw: Any) -> Tuple[str, ...]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise _bad("group must be a group key: a list of ids or its JSON.", "bad_group") from None
    if not isinstance(raw, list) or not raw or not all(isinstance(i, str) for i in raw):
        raise _bad("group must be a group key: a non-empty list of ids.", "bad_group")
    return tuple(raw)


def _thresholds(raw: Any) -> Tuple[float, ...]:
    if raw is None:
        return (0.0,)
    ok = isinstance(raw, list) and raw and all(isinstance(t, (int, float)) and not isinstance(t, bool)
                                               and math.isfinite(float(t)) for t in raw)
    if not ok:
        raise _bad("thresholds must be a list of finite numbers.", "bad_threshold")
    values = tuple(float(t) for t in raw)
    if len(set(values)) != len(values):
        raise _bad("thresholds must be distinct.", "bad_threshold")
    most = cost_limits.get("thresholds")
    if len(values) > most:
        raise cg.GroupError(422, "too_many_thresholds", f"A request is compared with at most {most} "
                            f"thresholds; this one has {len(values)}.", count=len(values), limit=most)
    return values


def parse_request(body: Any) -> Request:
    """Validate a ``genes`` request body. Refusals are ``cell_groups.GroupError`` (400 unless stated)."""
    if not isinstance(body, dict):
        raise _bad("The body must be a JSON object.")
    cg._unknown(body, BODY_FIELDS, "the request")
    if body.get("shape") != SHAPE:
        raise _bad("This parser takes the genes shape.", "bad_shape")
    layer = body.get("layer", "X")
    if not isinstance(layer, str) or not layer:
        raise _bad("layer must be the name of a matrix: X or a layer.")
    raw_sets = body.get("sets") or {}
    if not isinstance(raw_sets, dict):
        raise _bad("sets must be an object.")
    group, member = body.get("group"), body.get("member")
    all_groups = False
    if "groups" in body:
        if body["groups"] != "all":
            raise _bad("groups is 'all', or left out.")
        if member is not None or group is not None:
            raise _bad("groups: all asks for every group of the partitionings; it takes no group or member.")
        for field_ in ("transform", "clip", "universe"):
            if field_ in body:
                raise _bad(f"groups: all does not go with {field_}.", "bad_feature")
        all_groups = True
    elif (group is None) == (member is None):
        raise _bad("A genes request names its cells by either a group (with partitionings) or a member (with sets).")
    thresholds = _thresholds(body.get("thresholds"))
    transform, clip = None, None
    if "transform" in body:
        if body["transform"] != "zscore":
            raise _bad("transform is 'zscore'.", "bad_feature")
        transform = "zscore"
        clip = gs.parse_clip(body["clip"]) if "clip" in body else gs.DEFAULT_CLIP
    elif "clip" in body:
        raise _bad("clip belongs to a transform.", "bad_feature")
    universe = False
    if "universe" in body:
        if body["universe"] is not True:
            raise _bad("universe is true, or left out.", "bad_feature")
        if transform:
            raise _bad("universe does not go with a transform.", "bad_feature")
        universe = True
    if member is not None:
        if body.get("partitionings") is not None or body.get("small") is not None:
            raise _bad("A member names a set; partitionings and small belong with a group.")
        if not isinstance(member, str) or member not in raw_sets:
            raise _bad(f"The request has no set '{member}'.", "set_missing")
        sets = {str(ref): cg.decode_set(str(ref), raw) for ref, raw in raw_sets.items()}
        return Request(None, None, sets, member, layer, thresholds, body.get("subset"),
                       cg._flag(body, "estimate_only"), cg._flag(body, "confirm"), transform, clip, universe)
    key = None if all_groups else _group_key(group)
    grouping = cg.parse_request({"shape": "grouping", "partitionings": body.get("partitionings"),
                                 "small": body.get("small"), "sets": raw_sets, "subset": body.get("subset")})
    return Request(grouping, key, grouping.sets, None, layer, thresholds, body.get("subset"),
                   cg._flag(body, "estimate_only"), cg._flag(body, "confirm"), transform, clip, universe,
                   all_groups)


# --------------------------------------------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Plan:
    """What a request means for one store, before any column is read: the matrix and the grouping's plan."""
    reader: Any
    dataset_path: str
    request: Request
    groups: Optional[cg.Plan]                   # the grouping's plan (None for a table's cells)
    n_cells: int
    n_var: int
    layout: str
    layer_entries: int                          # stored entries (elements of a dense array) of the whole matrix
    remote: bool
    reference: Optional[mc.Assessment] = None   # a z-score on CSR or dense: what the moments file holds (G1b)

    @property
    def cache_key(self) -> Optional[str]:
        return None if self.groups is None else self.groups.cache_key


def plan(reader, dataset_path: str, request: Request) -> Plan:
    """Resolve the layer against the store and plan the grouping. Reads no column. ``ScoreError`` 404 when the store
    has no such layer."""
    remote = is_remote_path(dataset_path)
    with gs.open_source(reader, dataset_path, request.layer) as source:
        n_obs, n_var, layout = source.n_obs, source.n_var, source.layout
        entries = int(source.nnz) if layout == "csr" else int(source.indptr[-1]) if layout == "csc" else n_obs * n_var
    reference = None
    if (request.transform or request.universe) and layout != "csc":   # every gene's statistics are in the moments file, or are made
        with mc.open_layer(reader, dataset_path, request.layer) as layer:
            reference = mc.assess(layer)
    groups = None if request.grouping is None else cg.plan(reader, dataset_path, request.grouping)
    return Plan(reader, dataset_path, request, groups, n_obs, n_var, layout, entries, remote, reference)


# --------------------------------------------------------------------------------------------------------------
# The cells
# --------------------------------------------------------------------------------------------------------------


@dataclass
class AllGroups:
    """The cells of every group (``groups: "all"``): one code per cell of the dataset, ``k`` or more for a cell in no
    group (not shown, a hidden small group, ``rest: exclude``)."""
    codes: np.ndarray
    k: int
    keys: List[List[str]]
    sizes: np.ndarray

    @property
    def grouped(self) -> np.ndarray:
        return self.codes < self.k


def all_groups_bytes(k: int, n_var: int, thresholds: int) -> int:
    """What the reply of every group holds, the figure ``limits.genes_all_groups_mb`` bounds: 40 B (five float64) per
    group, gene and threshold."""
    return int(k) * int(n_var) * 40 * int(thresholds)


def check_all_groups(plan_: Plan, k: int) -> Optional[Dict[str, Any]]:
    """None when every group's moments fit ``limits.genes_all_groups_mb``, else the refusal: ``{reason, count, limit,
    groups, n_var, message}`` (bytes)."""
    need = all_groups_bytes(k, plan_.n_var, len(plan_.request.thresholds))
    limit = int(cost_limits.get("genes_all_groups_mb")) << 20
    if need <= limit:
        return None
    return {"reason": "all_groups_too_large", "count": need, "limit": limit, "groups": int(k), "n_var": plan_.n_var,
            "message": f"Every group's gene moments would take {need / 2 ** 20:.0f} MB ({k:,} groups x "
                       f"{plan_.n_var:,} genes); the limit is {limit >> 20} MB. Ask for one group at a time."}


def mask_of(plan_: Plan, rows: Optional[np.ndarray], grouping: Optional[cg.GroupingResult]):
    """The group's cells as a bool per cell of the dataset. ``rows``: the dataset rows shown (None: every cell);
    ``grouping``: the resolved grouping (None for a table's cells). 422 ``group_missing`` when the grouping has no
    such group. For ``groups: "all"`` the cells of every group, as :class:`AllGroups`; 422 ``all_groups_too_large``
    when their moments are over ``limits.genes_all_groups_mb``."""
    request = plan_.request
    if request.all_groups:
        k = len(grouping.groups)
        refused = check_all_groups(plan_, k)
        if refused is not None:
            raise cg.GroupError(422, "all_groups_too_large", refused["message"], count=refused["count"],
                                limit=refused["limit"], groups=k, n_var=plan_.n_var)
        codes = np.asarray(grouping.codes)
        if rows is None:
            if codes.size != plan_.n_cells:
                raise cg.GroupError(400, "set_length_mismatch", f"The grouping has {codes.size} cells; the dataset "
                                    f"has {plan_.n_cells}.", count=int(codes.size), shown=plan_.n_cells)
            by_row = codes
        else:
            by_row = np.full(plan_.n_cells, cg._none_of(codes), dtype=codes.dtype)
            by_row[np.asarray(rows, dtype=np.int64)] = codes
        sizes = np.asarray([g["n"] for g in grouping.groups], dtype=np.int64)
        return AllGroups(by_row, k, [list(g["key"]) for g in grouping.groups], sizes)
    if request.member is not None:
        shown = request.sets[request.member]
    else:
        keys = [tuple(g["key"]) for g in grouping.groups]
        if request.group not in keys:
            raise cg.GroupError(422, "group_missing", "The grouping has no such group.", group=list(request.group))
        shown = grouping.codes == keys.index(request.group)
    if rows is None:
        if shown.size != plan_.n_cells:
            raise cg.GroupError(400, "set_length_mismatch", f"The set has {shown.size} cells; the dataset has "
                                f"{plan_.n_cells}.", count=int(shown.size), shown=plan_.n_cells)
        return np.ascontiguousarray(shown, dtype=bool)
    mask = np.zeros(plan_.n_cells, dtype=bool)
    mask[np.asarray(rows, dtype=np.int64)[shown]] = True
    return mask


def universe_of(plan_: Plan, rows: Optional[np.ndarray], grouping: Optional[cg.GroupingResult]) -> np.ndarray:
    """The universe of the group (design 1.1) as a bool per cell of the dataset: the cells shown that the grouping puts
    in a group (any code but "no group"), or, for a table's cells, every cell shown. A group turned off in the browser
    is taken out there, from that group's own moments; this route never sees off."""
    request = plan_.request
    if request.member is not None:
        shown = np.ones(request.sets[request.member].size, dtype=bool)
    else:
        codes = grouping.codes
        shown = codes != cg._none_of(codes)
    if rows is None:
        if shown.size != plan_.n_cells:
            raise cg.GroupError(400, "set_length_mismatch", f"The set has {shown.size} cells; the dataset has "
                                f"{plan_.n_cells}.", count=int(shown.size), shown=plan_.n_cells)
        return np.ascontiguousarray(shown, dtype=bool)
    out = np.zeros(plan_.n_cells, dtype=bool)
    out[np.asarray(rows, dtype=np.int64)[shown]] = True
    return out


def coverage(plan_: Plan, mask: Optional[np.ndarray], universe: Optional[np.ndarray] = None) -> Dict[str, Any]:
    """``{"entries", "layer_entries", "fraction", "known", "n_group"}``: the stored entries of the data chunks the
    group's rows touch. Without a mask (a grouping not yet resolved) the whole layer, ``known`` false.

    With the group's ``universe`` (a request for ``universe``) the figure is what the pass reads: on a CSR or dense layer
    the chunks of the universe's rows unless the universe is every cell (the group's chunks, the rest being in the moments
    file), on a CSC layer the layer; ``universe: {cells, whole}`` is added."""
    if mask is None:
        return {"entries": plan_.layer_entries, "layer_entries": plan_.layer_entries, "fraction": 1.0,
                "known": False, "n_group": None}
    if isinstance(mask, AllGroups):             # the grouped cells' chunks (CSC: the layer), as for one group of them
        cells = mask
        mask = cells.grouped
    whole = universe is not None and bool(universe.all())
    with gs.open_source(plan_.reader, plan_.dataset_path, plan_.request.layer) as source:
        read = universe if (universe is not None and not whole and source.layout != "csc") else mask
        entries = int(source.row_coverage(read))
    out = {"entries": entries, "layer_entries": plan_.layer_entries,
           "fraction": entries / max(plan_.layer_entries, 1), "known": True, "n_group": int(np.count_nonzero(mask))}
    if universe is not None:
        out["universe"] = {"cells": int(np.count_nonzero(universe)), "whole": whole}
    return out


#: The z-score mean on a CSC layer (``row_zscore_moments``), calibrated on the 95.6M-cell store (A4, 2026-12-01: groups of 1,
#: 6.3 and 52 % of the cells, 10.5G entries, clip 10; 322, 347 and 609 s, of which the second read 76, 83 and 134 s). The
#: pass reads every stored entry at ZSCORE_RATE, and the group's entries are merged once more, so it grows with the
#: group's share of the cells: x (1 + ZSCORE_SHARE x share). A clip reads the genes that reach it again (all of them may:
#: every gene with values did there) at ZSCORE_SECOND_RATE, also growing with the share. Set a little below what was
#: measured, so the estimate is 1.05 to 1.1x the time there (tests/core/test_estimate_calibration.py).
ZSCORE_RATE = 40e6
ZSCORE_SHARE = 1.9
ZSCORE_SECOND_RATE = 130e6
ZSCORE_SECOND_SHARE = 1.5


def zscore_seconds(layout: str, entries: int, share: float, clip: Optional[float], remote: bool) -> float:
    """Seconds of the z-score mean's pass over ``entries`` stored entries of a ``layout`` layer for a group holding
    ``share`` (0 to 1) of the cells, and, with a clip, the second read of the genes that reach it. Only CSC reads the
    reference in its pass; another layout is a plain read (its reference is the moments file's)."""
    if layout != "csc":
        return gs.estimate_seconds(layout, entries, remote) - gs.BASE_SECONDS
    share = min(max(float(share), 0.0), 1.0)
    slow = gs.REMOTE_RATE_FACTOR if remote else 1.0
    seconds = entries / (ZSCORE_RATE * slow) * (1.0 + ZSCORE_SHARE * share)
    if clip is not None:
        seconds += entries / (ZSCORE_SECOND_RATE * slow) * (1.0 + ZSCORE_SECOND_SHARE * share)
    return seconds


def estimate(plan_: Plan, cover: Dict[str, Any], *, resolve: bool = False) -> Dict[str, Any]:
    """The estimate, shaped as the other shapes' (``seconds``, ``tier``, the limits, ``entries``, ``layout``,
    ``n_cells``, ``lane``) with ``coverage`` added. ``resolve``: the grouping is still to be resolved, which is
    added to the seconds and keeps the lane heavy unless it is live.

    A z-score on CSC (no moments file) is ``zscore_seconds`` at the group's share of the cells; before the group is known,
    at every cell, so the estimate shown first is never below the one that follows."""
    request = plan_.request
    if request is not None and request.transform and plan_.reference is None and plan_.layout == "csc":
        n_group = cover.get("n_group")
        share = 1.0 if n_group is None else n_group / max(plan_.n_cells, 1)
        seconds = gs.BASE_SECONDS + zscore_seconds(plan_.layout, cover["entries"], share, request.clip, plan_.remote)
    else:
        seconds = gs.estimate_seconds(plan_.layout, cover["entries"], plan_.remote)
    ref = plan_.reference
    if ref is not None and plan_.request.universe and not (cover.get("universe") or {}).get("whole"):
        ref = None               # the file serves a universe only when it is every cell; before that is known, a full pass
    if ref is not None:
        seconds += ref.seconds
    if resolve and plan_.groups is not None:
        seconds += max(plan_.groups.seconds - gs.BASE_SECONDS, 0.0)
    whole = cover["entries"] >= plan_.layer_entries and plan_.layer_entries > 0
    live = seconds <= gs.LIGHT_LANE_S and not whole
    light = live and (plan_.groups is None or not resolve or plan_.groups.lane == "light")
    out = {"seconds": round(seconds, 2), "tier": gs.tier_of(seconds), **gs.tier_limits(), "try": gs.try_info(seconds), "entries": cover["entries"], "layout": plan_.layout,
           "n_cells": plan_.n_cells, "lane": "light" if light else "heavy", "coverage": cover,
           "n_var": plan_.n_var}
    if ref is not None:
        # the reference pass (nothing when the file is current) is part of the job: ask first, progress and lane follow it
        out["entries"] += ref.entries
        out["lane"] = "heavy" if ref.entries else out["lane"]
        out["reference"] = {"state": ref.state, "blocks": ref.blocks, "stale": ref.stale, "entries": ref.entries,
                            "seconds": round(ref.seconds, 2), "signature": ref.signature, "waiting": ref.waiting}
    return out


# --------------------------------------------------------------------------------------------------------------
# Computing
# --------------------------------------------------------------------------------------------------------------


@dataclass
class Result:
    """The moments of every gene over the group."""
    n_cells: int                                # cells shown (the grouping's or the set's)
    n_group: int
    thresholds: Tuple[float, ...]
    moments: np.ndarray                         # float64 [n_var, thresholds, 5]
    group: Optional[Tuple[str, ...]] = None
    reference: Optional[Dict[str, Any]] = None  # a z-score through the moments file: what it was taken against (G1c)
    universe: Optional[Dict[str, Any]] = None   # asked for: what the universe block is of, or its ``store_changing`` status
    universe_block: Optional[np.ndarray] = None  # float64 [n_var, 3]: n, mean, M2 of the universe per gene
    groups: Optional[List[List[str]]] = None    # groups: "all": every group's key; ``moments`` is [k, n_var, thresholds, 5]

    def to_reply(self) -> Tuple[Dict[str, Any], List[Tuple[str, np.ndarray]]]:
        """The ``result`` frame and its blocks: ``moments``, float64 ``[n_var, 5 * thresholds]``, and, when the universe was
        asked for and is valid, ``universe``, float64 ``[n_var, 3]``. For ``groups: "all"``: ``groups`` (every group's
        key) and ``moments`` float64 ``[groups, n_var, 5 * thresholds]``."""
        if self.groups is not None:
            k, n_var = self.moments.shape[:2]
            flat = np.ascontiguousarray(self.moments.reshape(k, n_var, 5 * len(self.thresholds)))
            head = {"type": "result", "version": ALGORITHM_VERSION, "shape": SHAPE, "n_shown": self.n_cells,
                    "n_group": self.n_group, "n_var": int(n_var), "moments": list(MOMENTS),
                    "thresholds": list(self.thresholds), "group": None, "groups": self.groups,
                    "blocks": [{"name": "moments", "dtype": "float64", "shape": [int(n) for n in flat.shape]}]}
            return head, [("moments", flat)]
        flat = np.ascontiguousarray(self.moments.reshape(self.moments.shape[0], -1))
        head = {"type": "result", "version": ALGORITHM_VERSION, "shape": SHAPE, "n_shown": self.n_cells,
                "n_group": self.n_group, "n_var": int(flat.shape[0]), "moments": list(MOMENTS),
                "thresholds": list(self.thresholds), "group": None if self.group is None else list(self.group),
                "blocks": [{"name": "moments", "dtype": "float64", "shape": [int(n) for n in flat.shape]}]}
        blocks = [("moments", flat)]
        if self.reference is not None:
            head["reference"] = self.reference
        if self.universe is not None:
            head["universe"] = self.universe
        if self.universe_block is not None:
            block = np.ascontiguousarray(self.universe_block, dtype=np.float64)
            head["blocks"].append({"name": "universe", "dtype": "float64", "shape": [int(n) for n in block.shape]})
            blocks.append(("universe", block))
        return head, blocks


def _plain(plan_: Plan, mask: np.ndarray, universe: Optional[np.ndarray], should_stop, pause, total: int, done: int = 0):
    """The group's moments by a pass over the layer (and, with ``universe``, the universe's ``(n, mean, M2)`` in the same
    pass). Yields progress events; returns ``(moments, universe triple or None)``."""
    request = plan_.request
    yield "progress", {"stage": "genes", "done": done, "total": total}
    with gs.open_source(plan_.reader, plan_.dataset_path, request.layer) as source:
        if request.transform:
            steps = source.row_zscore_moments(mask, request.clip, should_stop, pause, budget=READ_AHEAD_ENTRIES)
        elif universe is not None:
            steps = source.row_moments(mask, request.thresholds, should_stop, pause, budget=READ_AHEAD_ENTRIES,
                                       universe=universe)
        else:
            steps = source.row_moments(mask, request.thresholds, should_stop, pause, budget=READ_AHEAD_ENTRIES)
        while True:
            try:
                done += next(steps)
            except StopIteration as stop:
                found = stop.value
                break
            yield "progress", {"stage": "genes", "done": done, "total": total}
    return found if universe is not None else (found, None)


def _compute_all(plan_: Plan, cells: AllGroups, should_stop, pause, shown: int, total: int):
    """Every group's moments in one pass (``gene_score._Source.row_moments_all``): group ``g``'s slice is the very
    reply of a request for ``g`` alone."""
    request = plan_.request
    done = 0
    yield "progress", {"stage": "genes", "done": done, "total": total}
    with gs.open_source(plan_.reader, plan_.dataset_path, request.layer) as source:
        steps = source.row_moments_all(cells.codes, cells.k, request.thresholds, should_stop, pause,
                                       budget=READ_AHEAD_ENTRIES)
        while True:
            try:
                done += next(steps)
            except StopIteration as stop:
                moments = stop.value
                break
            yield "progress", {"stage": "genes", "done": done, "total": total}
    yield "result", Result(n_cells=shown, n_group=int(cells.sizes.sum()), thresholds=request.thresholds,
                           moments=moments, groups=cells.keys)


def _universe_kind(plan_: Plan, universe: np.ndarray) -> str:
    if universe.all():
        return "dataset"
    return "shown" if plan_.request.member is not None else "grouped"


def compute(plan_: Plan, mask: np.ndarray, *, should_stop: Optional[Callable[[], bool]] = None, pause=None,
            n_shown: Optional[int] = None, entries_total: Optional[int] = None,
            universe: Optional[np.ndarray] = None) -> Iterator[Tuple[str, Any]]:
    """The moments of every gene over the cells of ``mask`` (a bool per cell of the dataset).

    Yields ``("progress", {"stage": "genes", "done": entries read, "total": entries_total})`` after each read, and a
    final ``("result", Result)``. Stops (``ScoreCancelled``) when ``should_stop`` is true between reads; ``pause`` is
    honoured between reads. A read never holds more than ``READ_AHEAD_ENTRIES`` entries ahead. ``n_shown``: the cells
    shown (default every cell of the dataset), reported in the result.

    ``universe`` (a bool per cell, from :func:`universe_of`; required when the request asks for it) adds the universe's
    per-gene ``(n, mean, M2)``: from the moments file when the layer is CSR or dense and the universe is every cell
    (guarded as a z-score's reference is), else from the pass that reads the group.
    """
    request = plan_.request
    if request.universe and universe is None:
        raise ValueError("A request for the universe needs its cells.")
    total = int(entries_total if entries_total is not None else coverage(plan_, mask, universe)["entries"])
    shown = plan_.n_cells if n_shown is None else int(n_shown)
    if isinstance(mask, AllGroups):
        yield from _compute_all(plan_, mask, should_stop, pause, shown, total)
        return
    n_group = int(np.count_nonzero(mask))
    if request.transform and plan_.reference is not None:
        yield from _compute_through_file(plan_, mask, should_stop, pause, n_shown, total)
        return
    if request.universe and plan_.reference is not None and universe.all():
        yield from _universe_through_file(plan_, mask, universe, should_stop, pause, shown, total)
        return
    moments, found = yield from _plain(plan_, mask, universe if request.universe else None, should_stop, pause, total)
    if request.transform:                       # [n_var, 5] -> [n_var, thresholds, 5]: a z-score has no threshold here
        moments = np.repeat(moments[:, None, :], len(request.thresholds), axis=1)
    info = block = None
    if request.universe:
        info = _universe_info(plan_, universe, "pass")
        block = np.column_stack(found)
    yield "result", Result(n_cells=shown, n_group=n_group, thresholds=request.thresholds, moments=moments,
                           group=request.group, universe=info, universe_block=block)


def _universe_info(plan_: Plan, universe: np.ndarray, source: str, signature: Optional[str] = None) -> Dict[str, Any]:
    info = {"cells": int(np.count_nonzero(universe)), "kind": _universe_kind(plan_, universe), "source": source}
    if signature is not None:
        info["signature"] = signature
    info["n_obs"] = int(plan_.n_cells)
    return info


def _reference_note(ref: "mc.Reference") -> Dict[str, Any]:
    """What the reply tells about the reference a z-score was taken against: the file's signature (the browser keeps the
    two together), and whether this request made or updated it."""
    state = "kept" if not ref.built else ("updated" if ref.changed else "built")
    return {"signature": ref.signature, "n_obs": int(ref.n_obs), "state": state, "blocks": int(ref.blocks),
            "built": int(ref.built), "changed": int(ref.changed)}


def _through_file(plan_: Plan, group_total: int, read, should_stop, pause):
    """A group read guarded by the moments file (design 9.3): the file is made or brought up to date, ``read(layer, ref)``
    (a generator of entries read, returning the group's moments) reads the group, and the layer is listed again.

    The guarantee: nothing is taken from a file that disagrees with the entries of the same request. The layer is listed
    before and after the group read; a chunk that moved under the read throws the sums away, the file is brought up to date
    and the group is read once more. If it moves again, or a chunk is still being written or does not decode, the answer
    is a ``store_changing`` note. Yields progress events; returns ``(reference, what read returned, None)`` or
    ``(None, None, note)``."""
    request = plan_.request
    ref_entries = 0
    yield "progress", {"stage": "reference", "done": 0, "total": group_total + plan_.reference.entries, "waiting": False}
    with mc.open_layer(plan_.reader, plan_.dataset_path, request.layer) as layer:
        for attempt in (1, 2):
            steps = mc.ensure(layer, should_stop=should_stop, pause=pause)
            try:
                while True:
                    try:
                        event = next(steps)
                    except StopIteration as stop:
                        ref = stop.value
                        break
                    ref_entries = max(ref_entries, int(event["total"]))
                    yield "progress", {"stage": "reference", "done": int(event["done"]),
                                       "total": group_total + max(ref_entries, int(event["total"])),
                                       "waiting": bool(event.get("waiting"))}
            except mc.StoreChanging as exc:
                return None, None, {"status": "store_changing", "message": exc.message,
                                    "retry_after_s": mc.RETRY_AFTER_S}
            total = group_total + ref_entries
            done = ref_entries
            yield "progress", {"stage": "genes", "done": done, "total": total, "waiting": False}
            steps = read(layer, ref)
            while True:
                try:
                    done += next(steps)
                except StopIteration as stop:
                    value = stop.value
                    break
                yield "progress", {"stage": "genes", "done": done, "total": total, "waiting": False}
            if layer.signature(ref.cpb) == ref.signature:
                return ref, value, None
            logger.info("%s: a chunk of layer %s moved during the group read (attempt %d)", plan_.dataset_path,
                        request.layer, attempt)
    return None, None, {"status": "store_changing", "retry_after_s": mc.RETRY_AFTER_S,
                        "message": f"'{request.layer}' changed while it was read."}


def _compute_through_file(plan_: Plan, mask: np.ndarray, should_stop, pause, n_shown, group_total: int):
    """A z-score of a group on a CSR or dense layer: the moments file (made or brought up to date first) gives each gene's
    mean, SD and range over all cells; the group's entries are then read and turned into clipped z-scores as they are read,
    under :func:`_through_file`'s guard (a changed layer answers ``reference.status`` ``store_changing`` and no z-scores)."""
    request = plan_.request
    n_group = int(np.count_nonzero(mask))
    shown = plan_.n_cells if n_shown is None else int(n_shown)

    def finish(moments, reference):
        moments = np.repeat(moments[:, None, :], len(request.thresholds), axis=1)
        return "result", Result(n_cells=shown, n_group=n_group, thresholds=request.thresholds, moments=moments,
                                group=request.group, reference=reference)

    def read(layer, ref):
        return layer.source.row_zscore_reference(mask, ref, request.clip, should_stop, pause, budget=READ_AHEAD_ENTRIES)
    ref, moments, changing = yield from _through_file(plan_, group_total, read, should_stop, pause)
    if changing is not None:
        yield finish(np.zeros((plan_.n_var, 5)), changing)
    else:
        yield finish(moments, _reference_note(ref))


def _universe_through_file(plan_: Plan, mask: np.ndarray, universe: np.ndarray, should_stop, pause, shown: int,
                           group_total: int):
    """The universe of a group on a CSR or dense layer when the universe is every cell: the moments file gives every
    gene's ``(n, mean, M2)`` (``M2 = sd ** 2 * n``, exact to rounding), and only the group's chunks are read, under
    :func:`_through_file`'s guard. When the layer moves twice the group's plain moments are read as an ordinary request
    reads them, and the universe is ``{status: "store_changing", ...}`` with no block."""
    request = plan_.request
    n_group = int(np.count_nonzero(mask))

    def read(layer, ref):
        return layer.source.row_moments(mask, request.thresholds, should_stop, pause, budget=READ_AHEAD_ENTRIES)
    ref, moments, changing = yield from _through_file(plan_, group_total, read, should_stop, pause)
    if changing is not None:
        moments, _ = yield from _plain(plan_, mask, None, should_stop, pause, group_total)
        yield "result", Result(n_cells=shown, n_group=n_group, thresholds=request.thresholds, moments=moments,
                               group=request.group, universe=changing)
        return
    block = np.column_stack((ref.n, ref.mean, ref.sd * ref.sd * ref.n))
    yield "result", Result(n_cells=shown, n_group=n_group, thresholds=request.thresholds, moments=moments,
                           group=request.group, universe=_universe_info(plan_, universe, "file", ref.signature),
                           universe_block=block)
