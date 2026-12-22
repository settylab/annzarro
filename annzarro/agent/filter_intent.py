"""A stored subset as the page reads it (:func:`stored_subset`, a port of ``canonicalSubset`` of ``static/js/utils/subset.js``), and what a dataset
lacks of a filter: a port of ``dormantOf`` (``static/js/utils/subset-carry.js``).

The user's filter (the intent) may name columns and levels another dataset has. ``panel-sets check`` must read "this dataset lacks it" as
the page does, so that a finding and the subset dialog never disagree. A shared vector file (annzarro/tests/data/filter_intent_vectors.json,
written by annzarro/tests/js/filter-intent-vectors.test.mjs from the JS function) holds the two together. Python needs no ``mergeDormant``:
the server never holds an intent.
"""
from __future__ import annotations

import json
import math
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Set

TEXT_OPS = frozenset(("in", "not_in"))
CELL_NAMES = "_index"      # in every dataset and applied by the server: never dormant, its levels never listed (M2-CONTRACT 3c)


def js_string(value: Any) -> str:
    """``String(value)`` as JavaScript gives it for a JSON value: ``1`` and ``1.0`` are ``"1"``, ``True`` is ``"true"``, ``None`` is ``"null"``."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if abs(value) <= 2 ** 53:
            return str(value)
        value = float(value) if value.bit_length() <= 1023 else math.copysign(math.inf, value)      # a JavaScript number is a double
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        if value == int(value) and abs(value) < 1e21:
            return format(Decimal(repr(value)).to_integral_value(), "f") if value else "0"      # the shortest digits: 2**62 is 4611686018427388000
        text = repr(value)
        if "e" in text:                                   # 1e-07 -> 1e-7, 1e+22 stays
            mantissa, exponent = text.split("e")
            sign = "-" if exponent.startswith("-") else "+"
            text = f"{mantissa}e{sign}{int(exponent.lstrip('+-'))}"
        return text
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        texts, left = [], [value]                        # a list in a list is joined by the same comma: the leaves in order, at any depth
        while left:
            v = left.pop()
            if isinstance(v, list) and v:
                left.extend(reversed(v))
            else:
                texts.append("" if v is None or v == [] else js_string(v))
        return ",".join(texts)
    return "[object Object]"


def _whole(value: Any) -> Any:
    """``n``, ``seed`` or ``part`` as the page sends it: a whole number is the int of the double's own digits (3000.0 is 3000, 2**62 is
    4611686018427388000). Any other scalar (3000.5, a bool, a text) is kept as given and refused by the server; what is too large, not finite or
    no scalar is a bounded marker text, refused as well."""
    if isinstance(value, float) and not math.isfinite(value):
        return "<not a finite number>"                  # NaN and infinity are no JSON
    if value is None or isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        return value
    if isinstance(value, (int, float)):
        return int(js_string(value)) if int(value).bit_length() <= 64 else "<integer too large>"
    if isinstance(value, str):
        return value if len(value) <= 64 else f"<string of {len(value)}>"
    return f"<{type(value).__name__} of {len(value)}>" if hasattr(value, "__len__") else "<value>"


def _condition(c: Any, depth: int = 1) -> Dict[str, Any]:
    """A condition or group with its ``as`` left out unless it is ``"number"``, the one value the page writes; what is no object is one without a
    column, which the server refuses as the page does. Groups nested deeper than the server takes are refused, and stay as they are."""
    if not isinstance(c, dict):
        return {}
    if is_group(c):
        return c if depth > 2 else {k: [_condition(m, depth + 1) for m in v] if k in ("any", "all") and isinstance(v, list) else v for k, v in c.items()}
    return {k: v for k, v in c.items() if k != "as" or v == "number"}


def stored_subset(given: Dict[str, Any]) -> Dict[str, Any]:
    """The ``n``, ``seed``, ``where`` and ``balance`` of a stored subset, and its ``part`` when it is not the first, as the page reads them. This
    is the one reader of a stored subset. A value for which the page drops the subset stays one the server refuses, so whoever asks for the cells
    is refused, and shows the default as the page does (:func:`subset_refused` has the words)."""
    where, balance, part, n = given.get("where"), given.get("balance"), _whole(given.get("part")), _whole(given.get("n"))
    if not balance and not isinstance(balance, (list, dict)) or balance != balance:      # falsy in JavaScript: no balance; [] and {} are not
        balance = None
    else:
        balance = js_string(balance)
        if balance == "" and n is not None:                                              # String([]): the page's second pass drops it
            balance = None
    out = {"n": n, "seed": _whole(given.get("seed", 0)), "where": [_condition(c) for c in where] if isinstance(where, list) else [], "balance": balance}
    if part is not None and not (part == 0 and type(part) is int):
        out["part"] = part
    return out


def subset_refused(given: Dict[str, Any]) -> Optional[str]:
    """Why the page or the server refuses the ``n``, ``seed``, ``balance`` or ``part`` of a stored subset, in the server's words and without the
    stored value, or ``None``."""
    from annzarro.core.subset import SubsetError, parse_spec
    try:
        parse_spec({k: v for k, v in stored_subset(given).items() if k != "where"})
    except SubsetError as e:
        return e.message.partition(", got ")[0]
    return None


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
        if any(col != CELL_NAMES and not has(col) for col in columns_of(c)):
            out.append(c)
            continue
        if is_group(c) or not isinstance(c.get("op"), str) or c["op"] not in TEXT_OPS:     # an `op` that is a list or object is no operator
            continue
        known = None if c.get("col") == CELL_NAMES else levels(c.get("col"))
        values = c.get("values") if isinstance(c.get("values"), list) else []
        gone = [v for v in values if known is not None and js_string(v) not in known]
        if gone:
            out.append({"col": c.get("col"), "op": c["op"], "values": gone})
    return out


def same_subset(requested: Any, applied: Any) -> bool:
    """Whether ``applied`` (the server's canonical spec) is what the document's ``requested`` subset asked for: ``sameSubset`` of
    ``static/js/utils/subset-carry.js``, held to it by annzarro/tests/data/subset_match_vectors.json. The spec goes through the server's own
    ``parse_spec(...).canonical()`` and is compared on the keys the document wrote; a spec the server would refuse was not applied; a document
    that asks for nothing (no object) is satisfied by anything. The one place the two sides of a subset are compared (``check --render`` and the
    drawing lane's stage)."""
    from annzarro.core.subset import SubsetError, parse_spec
    if not isinstance(requested, dict):
        return True
    if not isinstance(applied, dict):
        return False
    try:
        spec = parse_spec(requested)
    except SubsetError:
        return False
    canonical = spec.canonical() if spec is not None else {}

    def text(value: Any) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    return all(text(canonical.get(key)) == text(applied.get(key)) for key in requested)
