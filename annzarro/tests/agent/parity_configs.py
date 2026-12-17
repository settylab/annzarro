"""Configs generated from the panel schema, for the parity test of the Python tier-1 walker and the page's own normalisers.

For each panel type that has a normaliser in the page (``annzarro.tests.agent.parity_configs.NORMALISED``) and each key (and each
key of a nested object) whose kind is a scalar, enum or list: the valid values (every enum value, a number at its bounds), and the
same key with one value moved out of range, outside its enum or to the wrong type; plus one unknown key. Nothing is typed twice:
the values come from ``panel_schema()``.
"""
import copy
from typing import Any, Dict, List, Tuple

from annzarro.agent.schema import panel_schema

#: The panel types whose configuration the page normalises (``NORMALISERS`` of static/js/app/headless-inspect.js).
NORMALISED = ("cell-count", "cell-gene")
#: A nested object is varied one key at a time over a base that is itself valid: its schema default, or (a CHOSEN minimal parent, as the
#: schema gives no default and the page needs the source of a measure and the factor of a top-level) these.
SOURCE = {"type": "obs", "key": "cell_type", "column": ""}
NESTED_BASE = {
    ("cell-count", "measure"): {"source": SOURCE, "stat": "mean"},
    ("cell-count", "value"): {"kind": "count"},
    ("cell-count", "value.factor"): SOURCE,
}
#: What a nested key needs beside it (a CHOSEN setting, valid for the page): `value.of` is read for a share, `value.factor` for top_level.
NESTED_NEEDS = {("cell-count", "value.of"): {"kind": "share"}, ("cell-count", "value.factor"): {"kind": "top_level"}}
#: A string with a `pattern` takes a value in that format (the one valid value is a CHOSEN example; any text fails the pattern).
PATTERN_VALID = {"^(count|share:(all|x|split|row|column|total)|stat:(mean|fraction_of_cells|mean_expressing|sum|sd|fraction_of_total|zscore|pct_above))$": "count"}
WRONG = {"enum": 12345, "number": "text", "boolean": "yes", "string": 7, "list": "text", "object": ["x"]}


def _valid(spec: Dict[str, Any]) -> List[Any]:
    kind = spec["kind"]
    if kind == "enum":
        return list(spec["values"])
    if kind == "boolean":
        return [True, False]
    if kind == "number":
        lo, hi = spec.get("min"), spec.get("max")
        values = [v for v in (lo, hi) if v is not None]
        return values or [1 if spec.get("integer") else 0.5]
    if kind == "string":
        return [PATTERN_VALID.get(spec.get("pattern"), "text")] if spec.get("pattern") else ["text"]
    return []


def _invalid(spec: Dict[str, Any]) -> List[Tuple[str, Any]]:
    kind = spec["kind"]
    out: List[Tuple[str, Any]] = []
    if kind == "enum":
        out.append(("not_allowed", "__not_a_value__"))
    if kind == "number":
        if "min" in spec:
            out.append(("below_min", spec["min"] - 1))
        if "max" in spec:
            out.append(("above_max", spec["max"] + 1))
        if spec.get("integer"):
            out.append(("not_integer", 1.5))
    if kind == "string" and spec.get("pattern"):
        out.append(("bad_format", "text"))
    if kind in WRONG:
        out.append(("wrong_type", WRONG[kind]))
    return out


def _walk(keys: Dict[str, Any], prefix: Tuple[str, ...] = ()):
    for name, spec in keys.items():
        if spec.get("transient"):
            continue
        path = prefix + (name,)
        if spec["kind"] in ("enum", "number", "boolean", "string", "list"):
            yield path, spec
        if spec["kind"] == "object" and spec.get("keys") and len(path) == 1:
            yield path, spec
            yield from _walk(spec["keys"], path)


def _put(base: Dict[str, Any], path: Tuple[str, ...], value: Any, ptype: str = "", entry: Dict[str, Any] = None) -> Dict[str, Any]:
    """``base`` with ``value`` at ``path``; a nested key sits in its parent object, which starts from a valid base."""
    cfg = copy.deepcopy(base)
    if len(path) == 2:
        top = path[0]
        spec = (entry or {}).get("keys", {}).get(top, {})
        parent = copy.deepcopy(NESTED_BASE.get((ptype, top), spec.get("default") or {}))
        parent.update(NESTED_NEEDS.get((ptype, ".".join(path)), {}))
        parent[path[1]] = value
        cfg[top] = parent
        return cfg
    cfg[path[0]] = value
    return cfg


def _satisfy(cfg: Dict[str, Any], spec: Dict[str, Any]) -> Dict[str, Any]:
    """``cfg`` with every key a ``requires`` rule of the parent object asks for (a CHOSEN valid factor), so a valid value stays valid."""
    for rule in spec.get("requires") or []:
        node = cfg.get(spec["_key"], {})
        if all(node.get(k) == v for k, v in rule["when"].items()) and node.get(rule["key"]) is None:
            node[rule["key"]] = {"source": copy.deepcopy(SOURCE)}
    return cfg


def configs_for(ptype: str) -> List[Dict[str, Any]]:
    """``[{id, ptype, config, expect}]``: ``expect`` is ``valid`` (a value the schema allows), ``invalid:<how>`` or ``unknown_key``."""
    entry = panel_schema()["panelTypes"][ptype]
    base = {"id": f"{ptype}-a"}
    out = [{"id": "empty", "ptype": ptype, "config": base, "expect": "valid"}]
    for path, spec in _walk(entry["keys"]):
        if spec["kind"] == "object":
            for how, value in _invalid(spec):
                out.append({"id": f"{'.'.join(path)}:{how}", "ptype": ptype, "config": _put(base, path, value, ptype, entry), "expect": f"invalid:{how}"})
            continue
        for value in _valid(spec):
            cfg = _put(base, path, value, ptype, entry)
            if len(path) == 2:
                cfg = _satisfy(cfg, {**entry["keys"][path[0]], "_key": path[0]})
            out.append({"id": f"{'.'.join(path)}={value!r}", "ptype": ptype, "config": cfg, "expect": "valid"})
        for how, value in _invalid(spec):
            out.append({"id": f"{'.'.join(path)}:{how}", "ptype": ptype, "config": _put(base, path, value, ptype, entry), "expect": f"invalid:{how}"})
    for top, spec in entry["keys"].items():
        for n, rule in enumerate(spec.get("requires") or []):
            node = {**rule["when"], rule["key"]: {"source": copy.deepcopy(SOURCE)}}
            out.append({"id": f"{top}.requires{n}:satisfied", "ptype": ptype, "config": {**base, top: node}, "expect": "valid"})
            out.append({"id": f"{top}.requires{n}:missing", "ptype": ptype, "config": {**base, top: dict(rule["when"])}, "expect": "invalid:key_required"})
    out.append({"id": "unknown_key", "ptype": ptype, "config": {**base, "colour": 1}, "expect": "unknown_key"})
    return out


def all_configs() -> List[Dict[str, Any]]:
    return [c for t in NORMALISED for c in configs_for(t)]
