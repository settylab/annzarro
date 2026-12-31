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
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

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
        value = float(value) if value.bit_length() <= 1023 else math.inf if value > 0 else -math.inf      # a JavaScript number is a double
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        if value == int(value) and abs(value) < 1e21:
            return format(Decimal(repr(value)).to_integral_value(), "f") if value else "0"      # the shortest digits: 2**62 is 4611686018427388000
        text = format(Decimal(repr(value)), "f") if 1e-6 <= abs(value) < 1e-4 else repr(value)      # 0.00001, where Python writes 1e-05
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


class _Refused(ValueError):
    """A condition the page or the server refuses; the words name no column and no value of it."""


def _number(value: Any) -> Any:
    """``Number(value)`` of a condition, as the page's request writes it (``"3"``, ``[3]`` and ``3.0`` are 3, ``true`` is 1)."""
    from annzarro.agent.plotspec.evaluators._table_columns import js_number
    if value is None or (isinstance(value, str) and not value.strip()):
        raise _Refused("a number is missing in a condition")
    x = float(value) if isinstance(value, bool) else js_number(js_string(value))
    if not math.isfinite(x):
        raise _Refused("a condition compares with a value that is no number")
    return int(js_string(x)) if x.is_integer() and abs(x) < 1e21 else x


def _js_length(text: str) -> int:
    return len(text.encode("utf-16-be", "surrogatepass")) // 2


def _condition(c: Any, depth: int = 1) -> Dict[str, Any]:
    """A condition or group as the page's request holds it (``canonicalCondition`` of ``static/js/utils/subset.js``), or :class:`_Refused`."""
    from annzarro.core.subset import EMPTY_OPS, MAX_GROUP_DEPTH, MAX_NEEDLE, MAX_VALUES, NUMERIC_OPS, STRING_OPS
    if is_group(c):
        logic = "any" if isinstance(c.get("any"), list) else "all"
        if depth > MAX_GROUP_DEPTH:
            raise _Refused(f"groups of conditions nest at most {MAX_GROUP_DEPTH} deep")
        if not c[logic]:
            raise _Refused("a group of conditions needs at least one condition")
        return {logic: [_condition(m, depth + 1) for m in c[logic]]}
    if not isinstance(c, dict) or not isinstance(c.get("col"), str) or not c["col"]:
        raise _Refused("every condition needs a column")
    op, value = c.get("op"), c.get("value")
    if op not in (*TEXT_OPS, *STRING_OPS, *EMPTY_OPS, *NUMERIC_OPS):
        raise _Refused("a condition has an operator that does not exist")
    out = {"col": c["col"], "op": op}
    if op in EMPTY_OPS:
        return out
    if op in TEXT_OPS:
        values = c.get("values")
        if not isinstance(values, list) or not values:
            raise _Refused(f"a condition with `{op}` needs a list `values` with at least one value")
        texts = sorted({js_string(v) for v in values}, key=lambda t: t.encode("utf-16-be", "surrogatepass"))      # JavaScript's order
        if len(texts) > MAX_VALUES:
            raise _Refused(f"a condition lists more than {MAX_VALUES} values")
        return {**out, "values": texts}
    if op in STRING_OPS:
        text = "" if value is None else js_string(value)
        if not 0 < _js_length(text) <= MAX_NEEDLE:
            raise _Refused(f"a condition with `{op}` needs a text of 1 to {MAX_NEEDLE} characters")
        return {**out, "value": text}
    if op == "between":
        if not isinstance(value, list) or len(value) != 2:
            raise _Refused("a condition with `between` needs two numbers")
        out["value"] = sorted(_number(v) for v in value)
    else:
        out["value"] = _number(value)
    return {**out, "as": "number"} if c.get("as") == "number" else out


def stored_subset(given: Dict[str, Any]) -> Dict[str, Any]:
    """The ``n``, ``seed``, ``where`` and ``balance`` of a stored subset, and its ``part`` when it is not the first, as the page reads them. This
    is the one reader of a stored subset. A condition that is refused is ``{"refused": <why>}``, which the server refuses as well. A value for which the page drops the subset stays one the server refuses, so whoever asks for the cells
    is refused, and shows the default as the page does (:func:`subset_refused` has the words)."""
    where, balance, part, n = given.get("where"), given.get("balance"), _whole(given.get("part")), _whole(given.get("n"))
    if not balance and not isinstance(balance, (list, dict)) or balance != balance:      # falsy in JavaScript: no balance; [] and {} are not
        balance = None
    else:
        balance = js_string(balance)
        if balance == "" and n is not None:                                              # String([]): the page's second pass drops it
            balance = None
    conditions = []
    for c in where if isinstance(where, list) else []:
        try:
            conditions.append(_condition(c))
        except _Refused as e:
            conditions.append({"refused": str(e)})
    out = {"n": n, "seed": _whole(given.get("seed", 0)), "where": conditions, "balance": balance}
    if part is not None and not (part == 0 and type(part) is int):
        out["part"] = part
    return out


def subset_body(read: Dict[str, Any]) -> Dict[str, Any]:
    """The request the page sends for what :func:`stored_subset` read (a step of the specification holds the same keys)."""
    body = {"n": read.get("n"), "seed": read.get("seed", 0)}
    return {**body, **{k: read[k] for k in ("balance", "where", "part") if read.get(k) not in (None, [])}}


def subset_text(body: Dict[str, Any]) -> str:
    """The ``subset`` parameter of a request, as compact as the page writes it: the server limits its length."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def subset_refused(given: Dict[str, Any]) -> Optional[str]:
    """Why the page or the server refuses a stored subset, in words without a value of it, or ``None``."""
    from annzarro.core.subset import SubsetError, parse_spec
    read = stored_subset(given)
    for c in read["where"]:
        if "refused" in c:
            return c["refused"]
    try:
        parse_spec(subset_text(subset_body(read)))
    except SubsetError as e:
        return e.message.partition(", got ")[0]
    return None


def unread_parts(given: Dict[str, Any], known: Any) -> List[Tuple[Any, ...]]:
    """The places in a stored subset that hold something the page passes over, so that the cells shown are others than the subset says: a key
    it does not know, a ``where`` that is no list, and in a condition that is read whatever is not part of the request."""
    out: List[Tuple[Any, ...]] = [(key,) for key in given if key not in known]
    where = given.get("where")
    if where is not None and not isinstance(where, list):
        return out + [("where",)]
    def look(given: Any, read: Dict[str, Any], at: Tuple[Any, ...]) -> None:
        out.extend((*at, key) for key, value in given.items() if key not in read and value is not None)
        for logic in ("any", "all"):
            for i, member in enumerate(read.get(logic, ())):
                look(given[logic][i], member, (*at, logic, i))
    for i, read in enumerate(stored_subset(given)["where"]):
        if "refused" not in read:
            look(where[i], read, ("where", i))
    return out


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
    ``static/js/utils/subset-carry.js``, held to it by annzarro/tests/data/subset_match_vectors.json. The spec goes through
    :func:`stored_subset` and the server's own ``parse_spec(...).canonical()`` and is compared on the keys the document wrote; a spec the server
    would refuse was not applied; a document that asks for nothing (no object) is satisfied by anything. The one place the two sides of a
    subset are compared (``check --render`` and the drawing lane's stage)."""
    from annzarro.core.subset import SubsetError, parse_spec
    if not isinstance(requested, dict):
        return True
    if not isinstance(applied, dict):
        return False
    try:
        spec = parse_spec(stored_subset(requested))
    except SubsetError:
        return False
    canonical = spec.canonical() if spec is not None else {}

    def text(value: Any) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    return all(text(canonical.get(key)) == text(applied.get(key)) for key in requested)
