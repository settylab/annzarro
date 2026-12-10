"""The sampled cells of a boxes request: the ``points`` field (Cell-Gene Swarm, design 0.9.1 "swarm" section 3).

``"points": {"max": 500, "seed": 0}`` asks for single cells beside the records: ``min(max, group size)`` cells of
each group, drawn once per group (not per gene), so every gene shows the same cells of a group and a second request
for the same plan returns the same cells in the same order. The sample is seeded by ``(seed, group key)`` and sent
in random order, never sorted. The reply's blocks:

* ``point_offsets`` uint32 ``[groups + 1]``: where each group's sample starts in the other two;
* ``point_rows`` uint32 ``[total]``: the dataset row of each sampled cell;
* ``point_values`` float32 ``[features, total]``: each feature's value in those cells, as the records take it (a
  z-scored gene's z-score, a sparse gene's unstored cell a zero), NaN where a cell or a whole feature has no value.

The records beside them are over every cell, never the sample.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import numpy as np

from . import cell_groups as cg
from . import cost_limits
from . import gene_score as gs

POINTS_FIELDS = ("max", "seed", "budget")
SEED_MAX = 2 ** 31 - 1


@dataclass(frozen=True)
class Points:
    max: int
    seed: int = 0
    budget: Optional[int] = None      # all the points of the request: each box gets at most budget // boxes of them


def parse(raw: Any) -> Optional[Points]:
    """The ``points`` field: None when absent, else ``{"max": whole number >= 1, "seed": whole number >= 0}``."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise cg.GroupError(400, "bad_request", "points is an object: {max, seed}.")
    cg._unknown(raw, POINTS_FIELDS, "points")
    out = []
    for name, lo, hi, default in (("max", 1, 2 ** 31 - 1, None), ("seed", 0, SEED_MAX, 0), ("budget", 1, 2 ** 31 - 1, None)):
        v = raw.get(name, default)
        if name == "budget" and v is None:
            out.append(None)
            continue
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise cg.GroupError(400, "bad_request", f"points.{name} is a whole number from {lo} to {hi}.")
        out.append(int(v))
    return Points(*out)


def per_box(points: Points, boxes: int) -> Points:
    """The points as the boxes share them: with a ``budget`` each box gets ``min(max, budget // boxes)`` (at least 1)."""
    if points.budget is None:
        return points
    return Points(max=min(points.max, max(1, points.budget // max(int(boxes), 1))), seed=points.seed)


def check_limit(points: Points, boxes: int) -> Optional[Dict[str, Any]]:
    """None, or the refusal when ``points.max`` times the boxes passes ``limits.box_points``."""
    points = per_box(points, boxes)
    held, limit = points.max * int(boxes), int(cost_limits.get("box_points"))
    if held <= limit:
        return None
    return {"reason": "box_points", "count": held, "limit": limit, "boxes": int(boxes),
            "message": f"The swarms would hold up to {held:,} points ({points.max:,} each in {boxes:,} boxes); the "
                       f"limit is {limit:,}. Ask for fewer points per box."}


def sample(n: int, points: Points, key: str, rows: Optional[np.ndarray] = None) -> Tuple[np.ndarray, np.ndarray]:
    """``(positions, rows)`` of the sampled cells of a group of ``n`` cells: positions among the group's cells, in a
    fixed random order, and their dataset rows (``rows`` holds the group's cells' dataset rows; None: position is row).
    A group of at most ``points.max`` cells is sent whole (still in the seeded order)."""
    m = min(points.max, int(n))
    rng = np.random.default_rng([points.seed, zlib.crc32(key.encode("utf-8"))])
    pos = rng.choice(int(n), size=m, replace=False) if m < n else rng.permutation(int(n))
    pos = pos.astype(np.int64)
    return pos, (pos if rows is None else np.asarray(rows, dtype=np.int64)[pos])


def z_function(values: np.ndarray, variant: Tuple, n_obs: int):
    """``(z_of, constant)`` for a gene's canonical ``values``: ``z_of`` maps raw values to the records' z-scores (mean
    and SD over every cell of the dataset, clipped), None for a variant with no transform; ``constant`` is True for a
    z-scored gene with no spread (it has no value)."""
    transform, clip = variant
    if transform != "zscore":
        return None, False
    ref = gs.gene_reference(values, n_obs)
    if ref.constant:
        return None, True
    mean, sd = ref.mean, ref.sd

    def z_of(x: np.ndarray) -> np.ndarray:
        out = (x - mean) / sd
        return out if clip is None else np.clip(out, -clip, clip)
    return z_of, False


def gene_values(at: Optional[np.ndarray], values: np.ndarray, variant: Tuple, n_obs: int,
                srows: np.ndarray) -> Optional[np.ndarray]:
    """A gene's values (float32) in the dataset rows ``srows``, from its stored entries (``at``) or its whole column
    (``at`` None): None for a z-scored gene with no spread. A z-score is over every cell of the dataset, clipped, as
    the records take it (``group_boxes._gene_box``)."""
    values = np.asarray(values)
    if at is not None:
        at, values = gs._canonical(np.asarray(at), values)
    z_of, constant = z_function(values, variant, n_obs)
    if constant:
        return None
    if at is None:
        out = values[srows].astype(np.float64)
    else:
        idx = np.searchsorted(at, srows)
        ok = idx < at.size
        hit = np.zeros(srows.size, dtype=bool)
        hit[ok] = at[idx[ok]] == srows[ok]
        out = np.zeros(srows.size, dtype=np.float64)
        out[hit] = values[idx[hit]]
    if z_of is not None:
        finite = np.isfinite(out)
        out[finite] = z_of(out[finite])
    return out.astype(np.float32)
