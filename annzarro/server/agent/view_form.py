"""The normal form of an uploaded view (M2-CONTRACT 3h item 2): what the server keeps, never the upload itself.

The page's view can hold anything: it is made from addresses, panel sets and datasets that other people wrote. So the server keeps

* **known keys only**, at every depth: the view's keys are those the page's ``normalizeView`` knows (:data:`VIEW_KEYS`), a panel's
  keys are those the panel schema lists for its type, a panel record's keys are its state, message, coverage and notices. Never kept:
  where the store is (``store``), the user's filter ``intent``, keys the schema marks as the user's own (``owner: "user"``) and the
  lists of row names the app writes into a table's configuration (they are data values, not the view);
* **every string as a label** (``describe.label``: 100 characters, cleaned), AnnZarro's own sentences cut at 300, and only a value of
  the vocabulary where the schema gives one;
* **a filter is never told as none**: the conditions of a table's filter are not kept, so their number and a sentence stand in their place;
* **bounded**: at most 300 panels, lists of values at most 20 with their count beside them (``<key>_total``).

The lists come from ``panel-schema.json``; nothing about a panel type is written a second time here.
"""
from __future__ import annotations

import math
import re

from annzarro.agent.describe import label
from annzarro.agent.check import CELL_STANDIN, FILTER_WITHHELD, config_ref_entity, filter_conditions, panel_type_of
from annzarro.agent.filter_intent import CELL_NAMES
from annzarro.agent.schema import keys_holding, panel_schema, user_owned_keys
from annzarro.core.dataset_panel_sets import VIEW_KEYS

#: Of those, never kept by the server: where the store is.
NEVER_KEPT = frozenset({"store", "intent"})
# The user's own keys (``owner: "user"``) and the keys that hold row names (``holds: "names"``: cell and gene names are data values,
# never kept) are read from the schema at each use: :func:`annzarro.agent.schema.user_owned_keys` and ``keys_holding("holds", "names")``.

MAX_PANELS = 300
MAX_VALUES = 20              # entries of a list of values
MAX_SENTENCE = 300           # chosen: a sentence of AnnZarro's with a title in it
MAX_NODES = 64               # entries of a list of objects that is not the list of panels
MAX_DEPTH = 32               # chosen: deeper than any layout or filter

RECORD_KEYS = ("state", "message", "coverage", "notices")
COVERAGE_KEYS = ("shown", "total", "unit", "role", "complete", "headline", "lines", "gaps")
GAP_KEYS = ("reason", "detail", "source", "count", "hides", "kind")      # never `names`: they are cell and gene names
NOTICE_KEYS = ("kind", "level", "text", "origin", "reason")
#: the keys each fact a drawing reports may carry (app/headless-inspect.js, utils/subset-record.js); anything else is dropped
FACT_KEYS = {
    "coverage": set(COVERAGE_KEYS),
    "drawn": {"points", "traces", "mode", "legend_entries", "x_range", "y_range", "color_range"},
    "subset": {"requested", "applied", "n", "n_total"},
}
_SENTENCES = frozenset({"message", "text", "headline", "lines", "detail"})

_SAYS = _SENTENCES | {"title", "label", "description", "name"}      # texts that may repeat a cell's name

_DROP = object()


def _number(value) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:             # an integer too large for a float (JSON has no such limit)
        return False


def _id_spec():
    return panel_schema()["document"]["view"]["keys"]["layout"]["keys"]["hierarchy"]["items"]["keys"]["id"]


def panel_type(panel_id):
    """The panel type a well-formed panel id names, or None. Well-formed is the schema's: a tile id's ``pattern`` and ``maxLength``."""
    if not isinstance(panel_id, str) or not panel_id:
        return None
    spec = _id_spec()
    if len(panel_id) > spec["maxLength"] or not re.fullmatch(spec["pattern"], panel_id):
        return None
    ptype = panel_type_of(panel_id)
    return ptype if ptype in panel_schema()["panelTypes"] else None


class _Form:
    def __init__(self):
        self.schema = panel_schema()
        self.left = set()                            # the open settings of the panel being read that are not kept: ``config`` names them
        self.owned = user_owned_keys() | keys_holding("holds", "names")      # never kept, by name, wherever a key has it
        where = self.schema["document"]["view"]["keys"]["subset"]["keys"]["where"]["items"]["keys"]
        self.leaf = where["any"]["items"]["keys"]    # a filter condition's keys

    # -- one value against one spec of the schema
    def value(self, spec, value, depth=0):
        if value is None:
            return None
        if depth > MAX_DEPTH:
            return _DROP
        kind, accepts = spec.get("kind"), spec.get("accepts") or []
        if isinstance(value, str) and (kind in ("string", "panelRef") or "string" in accepts):
            return label(value)
        if _number(value) and (kind == "number" or "number" in accepts):
            return value
        if kind == "number" and isinstance(value, str) and value in (spec.get("orValues") or ()):
            return value                                      # a word the number also takes (Entries, at most: "all")
        if isinstance(value, list) and kind != "list" and "list" in accepts:
            return self.values(value)[0]
        if kind == "boolean":
            return value if isinstance(value, bool) else _DROP
        if kind == "enum":
            return value if any(type(v) is type(value) and v == value for v in spec.get("values", [])) else _DROP
        if kind == "list":
            return self.items(spec.get("items") or {}, value, depth)
        if kind == "object":
            return self.keys(spec.get("keys") or {}, value, depth) if spec.get("keys") else _DROP
        if kind == "dataRef":
            keys = {k: v for k, v in self.schema["dataRef"]["keys"].items() if not v.get("transient")}
            return self.keys(keys, value, depth)
        if kind == "factor":
            if spec.get("keys") and isinstance(value, dict) and isinstance(value.get("source"), dict):
                return self.keys(spec["keys"], value, depth)      # the factor's own keys: its source (a data reference), its lock, ...
            return self.value({"kind": "dataRef"}, value, depth)
        return _DROP

    def values(self, items):
        """A list of values: the first ``MAX_VALUES`` scalars, and the list's length."""
        kept = [label(v) if isinstance(v, str) else v for v in items[:MAX_VALUES] if v is None or isinstance(v, (str, bool)) or _number(v)]
        return kept, len(items)

    def items(self, spec, value, depth):
        if not isinstance(value, list):
            return _DROP
        scalar = spec.get("kind") not in ("object", "factor", "dataRef", "list")
        cut = value[:MAX_VALUES if scalar else MAX_NODES]
        out = [self.value(spec, item, depth + 1) for item in cut]
        return [item for item in out if item is not _DROP]

    def keys(self, specs, value, depth):
        if not isinstance(value, dict):
            return _DROP
        out = {}
        for key, spec in specs.items():
            if key not in value or key in self.owned or key in NEVER_KEPT or spec.get("owner") == "user":
                continue
            made = self.value(spec, value[key], depth + 1)
            free = spec if spec.get("kind") == "object" else spec.get("items") or {}
            if value[key] and (made is _DROP or not made) and free.get("kind") == "object" and not free.get("keys"):
                self.left.add(key)
            self.put(out, key, made, value[key], spec)
        return out

    @staticmethod
    def put(out, key, made, given, spec):
        if made is _DROP:
            return
        out[key] = made
        items = (spec.get("items") or {}).get("kind")
        if isinstance(given, list) and items not in ("object", "factor", "dataRef", "list") and len(given) > MAX_VALUES:
            out[f"{key}_total"] = len(given)

    # -- the look (Plot Options), whose keys are dotted paths
    def look(self, options, path, value, depth=0):
        option = options.get(path)
        if option is not None:
            if value is None:
                return None
            if option["kind"] == "object":
                return {s: value[s] for s in ("t", "r", "b", "l") if _number(value.get(s))} if isinstance(value, dict) else _DROP
            return self.value(option, value, depth)
        if not isinstance(value, dict) or depth > MAX_DEPTH or not any(k.startswith(path + ".") for k in options):
            return _DROP
        made = {k: self.look(options, f"{path}.{k}", v, depth + 1) for k, v in value.items() if isinstance(k, str)}
        return {k: v for k, v in made.items() if v is not _DROP}

    def options(self, ptype):
        found = {}
        for option in (self.schema["panelTypes"][ptype].get("look") or {}).get("options", []):
            found[option["key"]] = option
            if option.get("unlinkedKey"):
                found[option["unlinkedKey"]] = {"kind": "boolean"}
        return found

    def config(self, ptype, cfg):
        """A panel's configuration: the keys its type has, the common ones and its look."""
        if not isinstance(cfg, dict):
            return {}
        specs = dict(self.schema["commonKeys"], **self.schema["panelTypes"][ptype]["keys"])
        self.left = set()
        out = self.keys(specs, cfg, 0)
        others = sorted(self.left - {"criteria"})
        if others:
            out["not_shown"] = f"Not shown here, and lost if this view is sent back: {', '.join(others)}."
        left = filter_conditions(cfg.get("searchBuilderConfig"))
        if left and isinstance(out.get("searchBuilderConfig"), dict):
            out["searchBuilderConfig"].update(criteria_total=left, withheld=FILTER_WITHHELD)
        options = self.options(ptype)
        tops = {k.split(".")[0] for k in options}
        for key, value in cfg.items():
            if key in tops:
                made = self.look(options, key, value)
                if made is _DROP:
                    continue
                if key in specs:            # `rings`: the panel's keys and Plot Options under one object
                    made = {**out.get(key, {}), **made}
                out[key] = made
        return out

    # -- the view
    def node(self, node, depth=0):
        if not isinstance(node, dict) or depth > MAX_DEPTH:
            return None
        specs = self.schema["document"]["view"]["keys"]["layout"]["keys"]["hierarchy"]["items"]["keys"]
        out = self.keys({k: v for k, v in specs.items() if k not in ("children", "id")}, node, 0)
        if out.get("type") is None:
            return None
        if "id" in node:
            if panel_type(node["id"]) is None:
                return None
            out["id"] = node["id"]
        if isinstance(node.get("children"), list):
            out["children"] = [c for c in (self.node(x, depth + 1) for x in node["children"][:MAX_NODES]) if c is not None]
        return out

    def layout(self, layout):
        if not isinstance(layout, dict):
            return _DROP
        out = {}
        if _number(layout.get("v")):
            out["v"] = layout["v"]
        if isinstance(layout.get("hierarchy"), list):
            out["hierarchy"] = [n for n in (self.node(x) for x in layout["hierarchy"][:MAX_PANELS]) if n is not None]
        if isinstance(layout.get("controlState"), dict):
            out["controlState"] = {k: v for k, v in list(layout["controlState"].items())[:MAX_PANELS]
                                   if panel_type(k) and isinstance(v, bool)}
        if isinstance(layout.get("panelConfigs"), dict):
            out["panelConfigs"] = {k: self.config(panel_type(k), v) for k, v in list(layout["panelConfigs"].items())[:MAX_PANELS]
                                   if panel_type(k)}
        return out

    def condition(self, c, depth=0):
        if not isinstance(c, dict) or depth > MAX_DEPTH:
            return None
        for logic in ("any", "all"):
            if isinstance(c.get(logic), list):
                return {logic: [x for x in (self.condition(m, depth + 1) for m in c[logic][:MAX_NODES]) if x is not None]}
        return self.keys(self.leaf, c, depth)

    def subset(self, value):
        if value is None or value == "all":
            return None
        if not isinstance(value, dict):
            return _DROP
        specs = self.schema["document"]["view"]["keys"]["subset"]["keys"]
        out = self.keys({k: v for k, v in specs.items() if k != "where"}, value, 0)
        if isinstance(value.get("where"), list):
            out["where"] = [c for c in (self.condition(x) for x in value["where"][:MAX_NODES]) if c is not None]
        return out

    def view(self, view):
        specs = self.schema["document"]["view"]["keys"]
        out = {}
        for key in VIEW_KEYS:
            if key not in view or key in NEVER_KEPT:
                continue
            value = view[key]
            if key == "v":
                made = value if _number(value) else _DROP
            elif key in ("annzarro", "description"):
                made = label(value) if isinstance(value, str) else _DROP
            elif key == "constants":
                made = self.keys({k: v for k, v in specs["constants"]["keys"].items()}, value, 0)
            elif key == "subset":
                made = self.subset(value)
            elif key == "layout":
                made = self.layout(value)
            elif key == "sessionStyles":
                made = {t: self.config_look(t, s) for t, s in value.items() if t in self.schema["panelTypes"]} \
                    if isinstance(value, dict) else _DROP
            else:                        # `panels`, the flat shorthand
                made = [{"type": p["type"], **({"title": label(p["title"])} if isinstance(p.get("title"), str) else {}),
                         "config": self.config(p["type"], p.get("config"))}
                        for p in value[:MAX_PANELS] if isinstance(p, dict) and isinstance(p.get("type"), str)
                        and p["type"] in self.schema["panelTypes"]] if isinstance(value, list) else _DROP
            if made is not _DROP:
                out[key] = made
        return out

    def config_look(self, ptype, style):
        options = self.options(ptype)
        if not isinstance(style, dict):
            return {}
        made = {k: self.look(options, k, v) for k, v in style.items() if isinstance(k, str)}
        return {k: v for k, v in made.items() if v is not _DROP}

    # -- the panel records
    def sentence(self, key, value):
        if isinstance(value, str):
            return label(value, MAX_SENTENCE if key in _SENTENCES else 100)
        if value is None or isinstance(value, bool) or _number(value):
            return value
        if key == "lines" and isinstance(value, list):
            return [label(v, MAX_SENTENCE) for v in value[:MAX_VALUES] if isinstance(v, str)]
        return _DROP

    def flat(self, keys, value):
        if not isinstance(value, dict):
            return None
        made = {k: self.sentence(k, value[k]) for k in keys if k in value}
        return {k: v for k, v in made.items() if v is not _DROP}

    def record(self, record):
        if not isinstance(record, dict):
            return None
        out = {}
        for key in RECORD_KEYS:
            if key not in record:
                continue
            value = record[key]
            if key == "coverage":
                made = self.flat([k for k in COVERAGE_KEYS if k != "gaps"], value)
                if made is not None and isinstance(value.get("gaps"), list):
                    made["gaps"] = [g for g in (self.flat(GAP_KEYS, x) for x in value["gaps"][:MAX_VALUES]) if g is not None]
            elif key == "notices":
                made = [n for n in (self.flat(NOTICE_KEYS, x) for x in value[:MAX_VALUES]) if n is not None] \
                    if isinstance(value, list) else []
            else:
                made = self.sentence(key, value)
            if made is not _DROP:
                out[key] = made
        return out


def normal(view, panels):
    """``(view, panels)`` as the server keeps them; ``panels`` may be None, and a panel's record may be None."""
    return _Form().view(view if isinstance(view, dict) else {}), panel_records(panels)


def without_automatic(view):
    """A view in its normal form without the values the page works out itself (``followsSwitch`` in the schema: a size, an opacity). They follow the
    number of points drawn; the switch stays, so the view opens the same when it is sent back."""
    types = panel_schema()["panelTypes"]

    def kept(ptype, config):
        specs = types.get(ptype, {}).get("keys", {})
        return {k: v for k, v in config.items() if not (specs.get(k, {}).get("followsSwitch") and config.get(specs[k]["followsSwitch"]) is not False)}
    view = dict(view)
    if isinstance((view.get("layout") or {}).get("panelConfigs"), dict):
        view["layout"] = {**view["layout"], "panelConfigs": {i: kept(panel_type(i), c) for i, c in view["layout"]["panelConfigs"].items()}}
    if isinstance(view.get("panels"), list):
        view["panels"] = [{**p, "config": kept(p.get("type"), p["config"])} if isinstance(p.get("config"), dict) else p for p in view["panels"]]
    return view


def without_cells(view, panels):
    """``(view, panels)`` in the normal form with ``CELL_STANDIN`` for every cell the view names: the focus, a locked reference, a condition on the cell
    names, a Cell Table's search (it reads them), and the titles and sentences that repeat one of these names. A set sent back with the stand-in is
    accepted, and the page then keeps what the user has there."""
    schema, names = panel_schema(), set()

    def standin(name):
        names.add(name)
        return CELL_STANDIN

    def config(ptype, value):
        entry = schema["panelTypes"].get(ptype, {})
        if isinstance(value, list):
            return [config(ptype, v) for v in value]
        if not isinstance(value, dict):
            return value
        out = {k: config(ptype, v) for k, v in value.items()}
        if out.get("locked") is True and isinstance(out.get("column"), str) and out["column"] and config_ref_entity(schema, entry, out.get("type")) == "cells":
            out["column"] = standin(out["column"])
        if entry.get("entity") == "cells" and isinstance(out.get("searchText"), str) and out["searchText"]:
            out["searchText"] = CELL_STANDIN
        source = out.get("source") if isinstance(out.get("source"), dict) else out
        if source.get("type") == "obs" and source.get("key") == CELL_NAMES:       # its levels are cells
            out = {k: v for k, v in out.items() if not isinstance(v, list)}
        return out

    def condition(c):
        if not isinstance(c, dict):
            return c
        out = {k: [condition(x) for x in v] if k in ("any", "all") and isinstance(v, list) else v for k, v in c.items()}
        if out.get("col") == CELL_NAMES:
            if isinstance(out.get("values"), list):
                names.update(v for v in out["values"] if isinstance(v, str))
                out["values"] = [CELL_STANDIN]
                out.pop("values_total", None)
            if out.get("value") is not None:           # a part of a name: "contains"
                out["value"] = CELL_STANDIN
        return out

    def said(value, key=""):
        if isinstance(value, dict):
            return {k: said(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [said(v, key) for v in value]
        return found.sub(CELL_STANDIN, value) if isinstance(value, str) and key in _SAYS else value
    view = dict(view)
    constants, subset, layout = view.get("constants"), view.get("subset"), view.get("layout")
    if isinstance(constants, dict):            # also where no cell is focused: that would tell that the filter leaves none
        view["constants"] = {**constants, "focusedCell": standin(constants.get("focusedCell") or "")}
    if isinstance(subset, dict) and isinstance(subset.get("where"), list):
        view["subset"] = {**subset, "where": [condition(c) for c in subset["where"]]}
    if isinstance(layout, dict) and isinstance(layout.get("panelConfigs"), dict):
        view["layout"] = {**layout, "panelConfigs": {i: config(panel_type(i), c) for i, c in layout["panelConfigs"].items()}}
    if isinstance(view.get("panels"), list):
        view["panels"] = [{**p, "config": config(p.get("type"), p.get("config"))} for p in view["panels"]]
    names -= {"", CELL_STANDIN}
    if not names:
        return view, panels
    found = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")(?!\w)")
    return said(view), said(panels)


def added_plots(drawn) -> dict:
    """``{panel id: drawing id}`` of the plots the user added from a drawing, as the page says it: well-formed ids only."""
    return {k: v for k, v in list((drawn or {}).items())[:MAX_PANELS] if panel_type(k) and isinstance(v, str) and re.fullmatch(r"[0-9a-f]{16}", v)}


def known_panels(panels):
    """The entries of ``panels`` whose id names a panel type (None for no object)."""
    return {k: v for k, v in list(panels.items())[:MAX_PANELS] if panel_type(k)} if isinstance(panels, dict) else None


def panel_records(panels):
    """The page's per-panel records in their normal form (None for no records); ids that name no panel type are dropped."""
    form = _Form()
    return None if not isinstance(panels, dict) else {k: form.record(v) for k, v in known_panels(panels).items()}


def subset_of(value):
    """A subset spec (a set's ``view.subset``, or what the page applied) in its normal form, or None."""
    made = _Form().subset(value)
    return None if made is _DROP else made
