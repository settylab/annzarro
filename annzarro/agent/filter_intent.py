"""What a dataset lacks of a filter: a port of ``dormantOf`` (``static/js/utils/subset-carry.js``).

The user's filter (the intent) may name columns and levels another dataset has. ``panel-sets check`` must read "this dataset lacks it" as
the page does, so that a finding and the subset dialog never disagree. A shared vector file (annzarro/tests/data/filter_intent_vectors.json,
written by annzarro/tests/js/filter-intent-vectors.test.mjs from the JS function) holds the two together. Python needs no ``mergeDormant``:
the server never holds an intent.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Set

TEXT_OPS = frozenset(("in", "not_in"))


def js_string(value: Any) -> str:
    """``String(value)`` as JavaScript gives it for a JSON value: ``1`` and ``1.0`` are ``"1"``, ``True`` is ``"true"``, ``None`` is ``"null"``."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        if value == int(value) and abs(value) < 1e21:
            return str(int(value))
        text = repr(value)
        if "e" in text:                                   # 1e-07 -> 1e-7, 1e+22 stays
            mantissa, exponent = text.split("e")
            sign = "-" if exponent.startswith("-") else "+"
            text = f"{mantissa}e{sign}{int(exponent.lstrip('+-'))}"
        return text
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ",".join("" if v is None else js_string(v) for v in value)
    return "[object Object]"


def is_group(c: Any) -> bool:
    return isinstance(c, dict) and (isinstance(c.get("any"), list) or isinstance(c.get("all"), list))


def columns_of(c: Any) -> List[Any]:
    if is_group(c):
        members = c["any"] if isinstance(c.get("any"), list) else c["all"]
        return [col for m in members for col in columns_of(m)]
    return [c.get("col") if isinstance(c, dict) else None]


def dormant_of(where: Any, has: Callable[[Any], bool], levels: Callable[[Any], Optional[Set[str]]]) -> List[Dict[str, Any]]:
    """The dormant parts of ``where`` on a dataset: conditions on a column it lacks (a group naming one, whole) and the values of an ``in`` /
    ``not_in`` its column lacks, as a condition of just those values.

    Args:
        where: The filter (a list of conditions); anything else is no filter.
        has: Whether the dataset has the column.
        levels: The complete set of level texts of a column, or ``None`` when they are not all known (its values then count as present).
    """
    out: List[Dict[str, Any]] = []
    for c in where if isinstance(where, list) else []:
        if not isinstance(c, dict):
            continue
        if any(not has(col) for col in columns_of(c)):
            out.append(c)
            continue
        if is_group(c) or c.get("op") not in TEXT_OPS:
            continue
        known = levels(c.get("col"))
        values = c.get("values") if isinstance(c.get("values"), list) else []
        gone = [v for v in values if known is not None and js_string(v) not in known]
        if gone:
            out.append({"col": c.get("col"), "op": c["op"], "values": gone})
    return out
