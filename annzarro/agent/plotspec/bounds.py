"""How a number is shown in an answer: one function for every kind of output (design-0100-plot-spec.md 11.3 to 11.5; M3B-PLAN lane 10).

A rule declares its outputs with a kind (``static/js/panels/schema/rules.js`` ``out``): a scalar, a list, a grid, a value per cell. The bounds
follow from the kind and are applied here and nowhere else, never per rule:

- a scalar is its value; NaN and the infinities are ``null`` with ``"nonfinite"``;
- a list is cut at ``LIST_MAX`` entries (in drawn order) with ``total`` and ``truncated``;
- a grid of at most ``GRID_MAX`` values is listed, a larger one is ``{shape, sum, min, max, sha256}``;
- a value per cell is never listed: ``{n, sha256}``, and ``{n, min, max}`` with no hash where the output is ``approx`` (a z-scored sum, whose
  last digits depend on the order of a sum: M3B-PLAN section 5 "Decided here").

Dataset text (a level or a group name) goes through ``describe.escaped``, which keeps two levels apart that ``describe.label`` would make one; as everywhere (M2-CONTRACT 3h item 6).
"""
import math
import re

import numpy as np

from annzarro.agent.describe import escaped
from annzarro.agent.plotspec.reference.bins import array_sha256

LIST_MAX = 256           # design 11.3 "Lists" (chosen)
GRID_MAX = 1024          # design 11.3 "Arrays" (chosen)

_LIST = re.compile(r"^(int|float64|float32|text)\[\]$")
_CELLS = re.compile(r"^cells:(int32|int64|float32|float64)$")
_SCALARS = ("int", "float64", "float32", "text")


class NoSuchKind(ValueError):
    """The kind is not one of the registry's output kinds."""


def kind_class(kind):
    """``scalar``, ``list``, ``grid``, ``cells`` or ``approx`` for an output kind of the registry."""
    if kind in _SCALARS:
        return "scalar"
    if _LIST.match(kind):
        return "list"
    if kind in ("grid", "approx"):
        return kind
    if _CELLS.match(kind):
        return "cells"
    raise NoSuchKind(f"{kind!r} is no output kind")


def _scalar(value, kind):
    """A number or text as the answer holds it: Python scalars, the non-finite as null with a flag."""
    if value is None:
        return {"value": None}
    if kind == "text":
        return {"value": escaped(value)}
    if isinstance(value, (np.generic,)):
        value = value.item()
    if kind == "int":
        return {"value": int(value)}
    number = float(value)
    if kind == "float32":
        number = float(np.float32(number))
    if math.isnan(number):
        return {"value": None, "nonfinite": "nan"}
    if math.isinf(number):
        return {"value": None, "nonfinite": "inf" if number > 0 else "-inf"}
    return {"value": number}


def _entries(values, kind):
    """The entries of a list as plain values; a non-finite one is ``None`` (the entry's flag is in ``nonfinite`` at the same position)."""
    inner = kind[:-2]
    out, flags = [], {}
    for index, item in enumerate(values):
        shown = _scalar(item, inner)
        out.append(shown["value"])
        if "nonfinite" in shown:
            flags[index] = shown["nonfinite"]
    return out, flags


def _listed(value, kind):
    values = list(value.tolist() if isinstance(value, np.ndarray) else value)
    total = len(values)
    entries, flags = _entries(values[:LIST_MAX], kind)
    shown = {"value": entries}
    if flags:
        shown["nonfinite"] = {str(i): f for i, f in flags.items()}
    if total > LIST_MAX:
        shown["total"], shown["truncated"] = total, True
    return shown


def _summary(array, with_hash):
    """Shape, sum, least and greatest of the finite values (and the hash of the bytes in the array's own dtype)."""
    finite = array[np.isfinite(array)] if array.dtype.kind == "f" else array
    out = {"shape": list(array.shape)}
    if finite.size:
        out.update({"sum": float(finite.sum(dtype=np.float64)) if array.dtype.kind == "f" else int(finite.sum()),
                    "min": finite.min().item(), "max": finite.max().item()})
    else:
        out.update({"sum": 0, "min": None, "max": None})
    if with_hash:
        out["sha256"] = array_sha256(array, array.dtype)
    return out


def _grid(value):
    array = np.asarray(value)
    if array.size <= GRID_MAX:
        if array.dtype.kind == "f" and not np.isfinite(array).all():       # a NaN or an infinity is null, flagged once for the grid
            return {"value": _nulls(array.tolist()), "shape": list(array.shape), "nonfinite": True}
        return {"value": array.tolist(), "shape": list(array.shape)}
    return {"value": _summary(array, True)}


def _nulls(nested):
    if isinstance(nested, list):
        return [_nulls(item) for item in nested]
    return None if isinstance(nested, float) and not math.isfinite(nested) else nested


def _cells(value, kind, approx):
    dtype = _CELLS.match(kind).group(1)
    array = np.asarray(value)
    if approx:
        finite = array[np.isfinite(array)].astype(np.float64) if array.size else array
        return {"value": {"n": int(array.size), "min": float(finite.min()) if finite.size else None,
                          "max": float(finite.max()) if finite.size else None}}
    return {"value": {"n": int(array.size), "sha256": array_sha256(array, dtype)}}


def present(kind, value, *, approx=False):
    """One output's value as the answer holds it (without ``by``): ``{"value": ..., ...}``.

    Args:
        kind: The output's kind in the registry (``int``, ``float64[]``, ``grid``, ``cells:float32``, ...).
        value: What the rule's function returned.
        approx: The output is of the tolerance class (a value per cell: ``{n, min, max}``, no hash).

    Raises:
        NoSuchKind: ``kind`` is not a kind of the registry.
    """
    what = kind_class(kind)
    if value is None:
        return {"value": None}
    if what == "scalar":
        return {**_scalar(value, kind), "type": kind}
    if what == "list":
        return {**_listed(value, kind), "type": kind}
    if what == "grid":
        return {**_grid(value), "type": kind}
    if what == "approx":
        return {"value": _summary(np.asarray(value, dtype=np.float64), False), "type": kind}
    return {**_cells(value, kind, approx), "type": kind}


def never_listed(shown):
    """Whether a presented value holds no per-cell array (used by tests: a row list, a code or a score is never in an answer)."""
    value = shown.get("value")
    return not (isinstance(value, list) and len(value) > GRID_MAX)
