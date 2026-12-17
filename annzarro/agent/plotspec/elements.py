"""One panel's configuration read against its descriptor, as the pieces of an element graph (design-0100-plot-spec.md sections 3 to 5).

Nothing here names a panel type, a configuration key or a rule: the descriptors (``panel-schema.json``: ``aspects``, ``role``, ``via``, ``rule``,
``param``, ``family``, the providers' ``panelTypes``) and the registry (``page-facts.json``, through ``facts``) say it all. The words that stay are
the specification's own vocabulary: the flows of an edge (``rows``, ``filter``, ``groups``, ``genes``, ``score``, ``stat``) and the names of the
``via`` classes, which this module maps to the aspect each reads (``VIA_ASPECT``).

``read_panel`` returns the elements of one panel and what they read from other panels; ``build.py`` joins the panels.
"""
import re

# what a reference reads in the panel it names, by the flow of its edge; the first aspect the target's type has wins
FLOW_ASPECTS = {"filter": ("filter",), "genes": ("genes", "filter"), "groups": ("groups",), "score": ("score",), "stat": ("stat",)}
# a provider's source type says (entity, value type); the aspect of the target that makes such a value says which flow it is
SOURCE_FLOWS = {"groups": ("cells", "categorical"), "filter": ("cells", "categorical"), "score": ("cells", "numerical"), "stat": ("genes", "numerical")}
# the aspect a reference class feeds in the panel that holds it
VIA_ASPECT = {"partitioning": "factor", "set": "sets", "section": "section", "measure": "measure", "source": "column", "axis": "axis"}
VIA_FLOW = {"filter": "filter", "section": "genes"}   # what a panel reference reads, when the class says it
LOOK = "look"                                        # the flow and the aspect of a plot restyled by its grouping
DRAW = "draw"                                        # the aspect every element feeds, last in its type
COLUMN = "column"                                    # the aspect of a table's shown columns, one element for each
STEP_TAGS = ("channel", "sections")                  # what a step says besides its rule's parameters: the channel it is for, and the sections it serves
COLUMNS_KEY = "columns"                              # the table key that lists them
INSTANCED = ("factor", "column", "section")           # aspects with one element for each occurrence: ``<aspect>:<label>``

_SPECIAL = re.compile(r"[.\[\]()\\]")


def column_key(ref):
    """The key a table gives a column, as ``static/js/utils/column-key.js#getColumnKey`` writes it (a filter condition names its column by it)."""
    text = f"{ref.get('type')}_{ref.get('key')}_{ref.get('column') or 'main'}"
    text += f"__of_{ref['layer']}" if ref.get("layer") else ""
    text += f"__as_{ref['stat']}" if ref.get("stat") else ""
    text = re.sub(r"\s+", "_", text)
    return _SPECIAL.sub(lambda m: f"␞{ord(m.group(0)):x}␞", text)


# ------------------------------------------------------------------------------------------------ walking a configuration

def walk(schema, entry, cfg):
    """Every key of ``cfg`` that the descriptor knows, and every absent key with a default beside one, as ``[item]``.

    An item is ``{norm, toks, spec, value, present, chain}``: ``norm`` the schema path (``partitionings[].binning.bins``), ``toks`` the concrete path
    (``("partitionings", 0, "binning", "bins")``), ``chain`` the specs from the outermost key to the item's own.
    """
    out = []
    for key, spec in entry["keys"].items():
        if key in cfg:
            _walk(schema, spec, cfg[key], (key,), key, [], out)
        elif "default" in spec and spec.get("kind") not in ("object", "list"):
            out.append({"norm": key, "toks": (key,), "spec": spec, "value": spec["default"], "present": False, "chain": [spec]})
    return out


def _walk(schema, spec, value, toks, norm, above, out):
    chain = above + [spec]
    out.append({"norm": norm, "toks": toks, "spec": spec, "value": value, "present": True, "chain": chain})
    kind = spec.get("kind")
    if kind == "list" and isinstance(value, list) and isinstance(spec.get("items"), dict):
        for i, item in enumerate(value):
            _walk(schema, spec["items"], item, toks + (i,), norm + "[]", chain, out)
    elif kind in ("object", "factor", "dataRef") and isinstance(value, dict):
        if kind == "dataRef" or (kind == "factor" and "source" not in value and "type" in value):
            children = schema["dataRef"]["keys"]
        else:
            children = spec.get("keys") or {}
        for key, child in children.items():
            if key in value:
                _walk(schema, child, value[key], toks + (key,), f"{norm}.{key}", chain, out)
            elif "default" in child and child.get("kind") not in ("object", "list"):
                out.append({"norm": f"{norm}.{key}", "toks": toks + (key,), "spec": child, "value": child["default"], "present": False,
                            "chain": chain + [child]})


def is_container(spec):
    """A key of a data class that only holds others: its children say what is read."""
    return spec.get("kind") in ("object", "list") and "rule" not in spec and "family" not in spec


# ------------------------------------------------------------------------------------------------ where a key goes

def _prefix_families(facts_methods):
    return {v["prefix"]: name for name, v in facts_methods.items()}


class Home:
    """The aspects of one panel type, and which rule or family each holds."""

    def __init__(self, entry, methods):
        self.aspects = entry["aspects"]
        self.names = list(self.aspects)
        self.prefix_of_family = {name: v["prefix"] for name, v in methods.items()}
        self.listed = {}                     # rule id or family prefix -> first aspect that lists it
        for aspect, listing in self.aspects.items():
            for item in listing:
                key = item if isinstance(item, str) else "family:" + self.prefix_of_family[item["family"]]
                self.listed.setdefault(key, aspect)

    def of_rule(self, rule_ids):
        for rid in rule_ids:
            found = self.listed.get(rid) or self.listed.get("family:" + rid.split(".", 1)[0])
            if found:
                return found, rid
        return None, None

    def applicable(self, rid):
        """Whether the type applies the rule: its aspects list it, or list its family."""
        return rid in self.listed or "family:" + rid.split(".", 1)[0] in self.listed

    def by_family(self, rid):
        return "family:" + rid.split(".", 1)[0] in self.listed and rid not in self.listed

    def of_family(self, family):
        return self.listed.get("family:" + self.prefix_of_family[family])

    def match(self, key):
        """The aspect a key's name stands for: the same, its plural, or the name followed by a capital (``hoverInfo``)."""
        for aspect in self.names:
            if key in (aspect, aspect + "s") or (key.startswith(aspect) and len(key) > len(aspect) and key[len(aspect)].isupper()):
                return aspect
        return None


def _rules_of(spec):
    rules = spec.get("rule")
    return [rules] if isinstance(rules, str) else list(rules or [])


def _subtree_via(spec):
    if spec.get("via"):
        return spec["via"]
    for child in list((spec.get("keys") or {}).values()) + ([spec["items"]] if isinstance(spec.get("items"), dict) else []):
        found = _subtree_via(child)
        if found:
            return found
    return None


def home(h, item):
    """The element an item belongs to: ``(aspect, label)``, label ``None`` for an aspect with one element; ``(None, None)`` where it belongs to none."""
    toks, chain = item["toks"], item["chain"]
    top = chain[0]
    if top.get("kind") == "list":
        aspect = h.match(toks[0]) or VIA_ASPECT.get(_subtree_via(top))
        if aspect in h.aspects and aspect in INSTANCED:
            found, rid = h.of_rule(_rules_of(item["spec"]))
            if found and found not in INSTANCED and h.by_family(rid):    # a statistic's gene is the matrix's, not a step of the section
                return found, None
            return (aspect, str(toks[1])) if len(toks) > 1 else (None, None)
        if aspect in h.aspects:
            if not h.aspects[aspect]:                          # an aspect with no rule of its own: the keys that name a rule go where the rule is
                found, _ = h.of_rule(_rules_of(item["spec"]))
                if found and found not in INSTANCED:
                    return found, None
            return aspect, None
    for depth, spec in enumerate(chain):
        if spec.get("kind") == "factor" and "factor" in h.aspects:
            return "factor", str(toks[0])
    aspect = h.match(toks[0])
    if aspect and not h.aspects[aspect]:                       # an aspect that holds no rule: a key that names one goes where the rule is
        found, _ = h.of_rule(_rules_of(item["spec"]))
        if found and found not in INSTANCED:
            return found, None
    if aspect and aspect not in INSTANCED and _rules_of(item["spec"]) and aspect in h.aspects:
        found, rid = h.of_rule(_rules_of(item["spec"]))          # a key named like an aspect whose rules are another's (colorMin: the domain, not the log)
        if found and found != aspect and found not in INSTANCED and rid not in h.aspects[aspect] and not any(isinstance(i, str) and i in _rules_of(item["spec"]) for i in h.aspects[aspect]):
            return found, None
    if aspect:
        return aspect, (str(toks[0]) if aspect in INSTANCED else None)
    for spec in reversed(chain):
        if spec.get("family"):
            found = h.of_family(spec["family"])
            if found:
                return found, None
        found, _ = h.of_rule(_rules_of(spec))
        if found:
            return found, None
    via = next((s["via"] for s in reversed(chain) if s.get("via")), None)
    if via == "filter":
        return next(iter(h.names), None), None
    aspect = VIA_ASPECT.get(via)
    return (aspect, None) if aspect in h.aspects and aspect not in INSTANCED else (None, None)


# ------------------------------------------------------------------------------------------------ one panel

def is_data_spec(spec):
    """A key of a data class: its own ``plots`` says so, or it names a rule or a family, or it is a reference."""
    return spec.get("plots") == "data" or "rule" in spec or "family" in spec or spec.get("kind") in ("dataRef", "panelRef", "factor")


def read_panel(schema, methods, ptype, pid, cfg, reads=None, registry=None, values=True):
    """One panel's configuration as elements.

    Returns ``{"nodes", "refs", "look", "columns", "not_captured", "decided_at_open"}``:

    * ``nodes``: ``{element id: {panel, aspect, label, binds, families, sources}}``: every aspect of the type, the instanced ones once for each
      occurrence; ``binds`` are the keys that name a rule (with the parameter they set), ``families`` the keys that pick a rule by their value;
    * ``refs``: what an element reads from another panel, by id, not yet resolved: ``{to, kind, target, source_type, via, norm, types}``;
    * ``columns``: ``{column key: element id}``, for the filter conditions that name a column.

    ``reads`` (a set, optional) receives ``(pid, norm)`` of each present data key this call took into the specification.
    """
    entry = schema["panelTypes"][ptype]
    h = Home(entry, methods)
    nodes = {}

    def node(aspect, label=None):
        nid = f"{pid}#{aspect}" + (f":{label}" if label is not None else "")
        if nid not in nodes:
            nodes[nid] = {"panel": pid, "aspect": aspect, "label": label, "binds": [], "families": [], "sources": []}
        return nid

    for aspect in h.names:
        if aspect not in INSTANCED:
            node(aspect)
    items = walk(schema, entry, cfg)
    labels = _column_labels(items, None if values else (schema, entry.get("entity")))
    listed = [it["value"] for it in items if it["norm"] == COLUMNS_KEY + "[]" and isinstance(it["value"], dict)]
    not_index = [ref for ref in listed if ref.get("key") != "_index"]          # a listed column of the index is the cell names, not a column to keep values of
    known = {column_key(ref) for ref in not_index}
    titles = {_title(ref) for ref in not_index} - set(_INDEX_TITLES)
    refs, taken, look = [], set(), {}
    look_tops = {opt["key"].split(".")[0] for opt in (entry.get("look") or {}).get("options", [])}
    for key, value in cfg.items():
        if key not in entry["keys"] and key in look_tops:
            look[key] = value
    for it in items:
        spec = it["spec"]
        if not it["present"] and not (_rules_of(spec) or spec.get("family")):
            continue
        if it["present"] and spec.get("plots") == "look":
            look[it["norm"]] = it["value"]
        if it["present"] and (it["value"] is None or (is_container(spec) and spec.get("plots") == "data")):
            taken.add(it["norm"])                        # a key set to null reads nothing; a container is read through its entries
        aspect, label = home(h, it)
        if aspect is None:
            continue
        if aspect == COLUMN:
            label = labels.get(it["toks"][1] if len(it["toks"]) > 1 else None)
            if label is None:
                continue
        nid = node(aspect, label)
        if it["present"] and spec.get("kind") in ("dataRef", "factor", "panelRef") and not spec.get("transient"):
            if _take_source(schema, nodes, refs, it, nid, values, entry.get("entity")):
                taken.add(it["norm"])
        if spec.get("family"):
            if it["present"]:
                nodes[nid]["families"].append({"family": spec["family"], "value": it["value"], "scope": _scope(it["norm"]), "norm": it["norm"]})
        elif _rules_of(spec):
            bind = {"rules": _rules_of(spec), "param": spec.get("param") or it["norm"].rsplit(".", 1)[-1],
                    "value": it["value"] if values else _without_cell_names(it["norm"], it["value"], known, titles),
                    "scope": _scope(it["norm"]), "norm": it["norm"], "toks": it["toks"],
                    "present": it["present"], "selector": "param" not in spec and len(_rules_of(spec)) > 1 and spec.get("kind") == "enum"}
            bind["multi"] = sum(any(r in listing for listing in h.aspects.values()) for r in bind["rules"]) > 1    # two rules named by their own ids
            if "[]" in it["norm"]:
                bind["list_len"] = next((len(x["value"]) for x in items if x["toks"] == it["toks"][:1] and isinstance(x["value"], list)), 0)
            if spec.get("follows") and it["present"]:
                bind["follows"] = _follows(entry, items, it)
            nodes[nid]["binds"].append(bind)
            if aspect not in INSTANCED:
                for other in _literal_homes(h, bind["rules"]):         # a key two rules name, listed by two aspects: each element's step carries it
                    if other != aspect:
                        nodes[node(other)]["binds"].append(bind)
        elif it["present"] and is_container(spec) and spec.get("plots") == "data":
            taken.add(it["norm"])
    if registry is not None:
        _context(h, entry, items, registry, nodes, node)
    if reads is not None:
        reads.update((pid, n) for n in taken)
    columns = {column_key(it["value"]): f"{pid}#column:{labels[it['toks'][1]]}" for it in items
               if it["norm"] == COLUMNS_KEY + "[]" and isinstance(it["value"], dict) and it["toks"][1] in labels}
    return {"nodes": nodes, "refs": refs, "look": look, "columns": columns, "not_captured": [dict(x) for x in entry.get("notCaptured", [])],
            "decided_at_open": [{"key": n, "label": s.get("label")} for n, s in entry["keys"].items() if s.get("filledAtOpen") and n not in cfg]}


def _without_cell_names(norm, value, known, titles=()):
    """``value`` of the key at ``norm`` as a connection without Values may be told (a cell's name is a data value, Q65 (a)): the search text goes,
    and a table condition keeps its values only where the page can match it to a listed column that is not the cell names (its ``origData``, its
    ``data`` and every listed column's title, as ``reference/rows.py`` finds the column). The check withholds the same (``focus_not_checked``)."""
    if norm == "searchText":
        return None if value else value
    if norm == "searchBuilderConfig" and isinstance(value, dict):
        return _scrub_group(value, known, titles)
    return value


_CRITERION_KEYS = ("condition", "data", "origData", "type")      # what a criterion says besides the values it tests
_INDEX_TITLES = ("Cell ID", "_index")                              # the titles the cell names' column goes by


def _scrub_group(group, known, titles=()):
    """A group of criteria with its known keys only; a criterion keeps its values where it can only resolve to a listed column that is not the index."""
    out = {k: v for k, v in group.items() if k == "logic" and isinstance(v, str)}
    if isinstance(group.get("criteria"), list):
        out["criteria"] = []
        for c in group["criteria"]:
            if not isinstance(c, dict):
                out["criteria"].append(None)
            elif isinstance(c.get("criteria"), list):
                out["criteria"].append(_scrub_group(c, known, titles))
            else:
                kept = {k: v for k, v in c.items() if k in _CRITERION_KEYS and isinstance(v, (str, int, float, bool, type(None)))}
                if _on_listed_column(c, known, titles):
                    kept["value"] = c.get("value")
                out["criteria"].append(kept)
    return out


def _on_listed_column(c, known, titles):
    """Whether the page can only match the criterion to a listed column that is not the cell names."""
    orig, data = c.get("origData"), c.get("data")
    if not all(isinstance(x, str) for x in (orig, data) if x is not None) or orig == "_index" or data in _INDEX_TITLES:
        return False
    if orig is not None and orig not in known:
        return False
    if data is not None and data not in titles and orig is None:
        return False
    return orig is not None or data is not None


def _title(ref):
    """The title of a listed column, as ``getColumnDisplayName`` writes it."""
    key, column = ref.get("key"), ref.get("column")
    if ref.get("type") in ("obsm", "varm"):
        return f"{key}:{column}"
    if ref.get("type") in ("obsp", "varp", "layer"):
        return f"{key}: {column}" if column else f"{key}"
    return f"{key}"


def _names_a_cell(schema, ref, entity):
    """Whether a listed column's ``column`` is a cell's name (as ``_take_source`` reads a source's)."""
    info = (schema["slots"].get(ref.get("type")) or {}) if isinstance(ref.get("type"), str) else {}
    named = info.get("axis") if info.get("axis") in ("cells", "genes") else ("genes" if entity == "cells" else "cells")
    return info.get("column") == "name" and named == "cells" and ref.get("column") not in (None, "")


def _default_at(entry, path):
    spec = {"keys": entry["keys"]}
    for token in path.split("."):
        spec = (spec.get("keys") or {}).get(token)
        if spec is None:
            return None
    return spec.get("default")


def _value_of(entry, items, path):
    """The value of the key at ``path`` (its schema path): the configuration's, else the descriptor's default."""
    found = next((x["value"] for x in items if x["norm"] == path and x["present"]), None)
    return found if found is not None else _default_at(entry, path)


def _follows(entry, items, it):
    """What a key that follows other keys needs: for each channel the page plans, that channel's key value (the descriptor's default when absent),
    the stand-in rule's attributes, and the panel the key's entry names."""
    rule = it["spec"]["follows"]
    channels = []
    for ch in rule["channels"]:
        when = ch.get("when")
        if when and _value_of(entry, items, when["key"]) != when["is"]:
            continue
        channels.append({"channel": ch["key"].split(".")[0], "stat": _value_of(entry, items, ch["key"])})
    source = next((x["value"] for x in items if x["toks"][:2] == it["toks"][:2] and x["spec"].get("kind") == "panelRef" and x["present"]), None)
    return {"channels": channels, "standIn": rule.get("standIn"), "source": source if isinstance(source, str) else None, "section": it["toks"][1] if len(it["toks"]) > 1 else None}


def _specs_of(keys):
    for spec in keys.values():
        yield spec
        yield from _specs_of(spec.get("keys") or {})
        if isinstance(spec.get("items"), dict):
            yield spec["items"]
            yield from _specs_of(spec["items"].get("keys") or {})


def _context(h, entry, items, registry, nodes, node):
    """The parameters of a rule that no key of the type names, filled from the configuration at the key path the registry gives them.

    A rule reads some keys as context that bind it to no one (the colour range's mode, view, value kind and statistic). The element that holds the
    rule states them, and exists when one of them is set to something other than its default (a z-score heatmap has a midpoint of 0 with no colour key).
    """
    bound = {(r, sp["param"]) for sp in _specs_of(entry["keys"]) if sp.get("param") for r in _rules_of(sp)}
    for aspect, listing in h.aspects.items():
        for rid in (i for i in listing if isinstance(i, str) and i in registry):
            for name, path in registry[rid].get("params", {}).items():
                if path == "@data" or (rid, name) in bound:
                    continue
                value = _value_of(entry, items, path)
                if isinstance(value, (dict, list)) or value is None:
                    continue
                nid = node(aspect)
                nodes[nid].setdefault("context", {}).setdefault(rid, {})[name] = value
                if value != _default_at(entry, path):
                    nodes[nid]["forced"] = True


def _literal_homes(h, rules):
    """The aspects that list a rule of ``rules`` by its own id (a rule picked by a family value is not one), when two or more rules are named."""
    if len(rules) < 2:
        return []
    return [a for a, listing in h.aspects.items() if a not in INSTANCED and any(r in listing for r in rules)]


def _scope(norm):
    """The object a key sits in: its schema path without its own name (empty at the top of the configuration)."""
    return norm.rsplit(".", 1)[0] if "." in norm else ""


def _column_labels(items, names=None):
    """The label of each column of a table, by its index: its source's key, or its column key where two columns share the key.

    ``names`` (``(schema, entity)``, without Values): a column named for a cell is labelled by its key and position, so its name does not stand."""
    used, labels = {}, {}
    refs = [it for it in items if it["norm"] == COLUMNS_KEY + "[]" and isinstance(it["value"], dict)]
    for it in refs:
        used[str(it["value"].get("key"))] = used.get(str(it["value"].get("key")), 0) + 1
    for it in refs:
        key = str(it["value"].get("key"))
        if names is not None and _names_a_cell(names[0], it["value"], names[1]):
            labels[it["toks"][1]] = f"{key}#{it['toks'][1]}"
        else:
            labels[it["toks"][1]] = key if used[key] == 1 else column_key(it["value"])
    return labels


def _take_source(schema, nodes, refs, it, nid, values=True, entity=None):
    """Record what a data or panel reference reads: a store source on the element, or a reference to another panel (``refs``). True when read."""
    spec, value, kind = it["spec"], it["value"], it["spec"]["kind"]
    via = next((s["via"] for s in reversed(it["chain"]) if s.get("via")), None)
    if kind == "panelRef":
        if isinstance(value, str) and value not in ("", "none"):
            refs.append({"to": nid, "kind": "panel", "target": value, "source_type": None, "via": via, "norm": it["norm"], "types": spec.get("panelTypes") or []})
        return True
    if not isinstance(value, dict):
        return False
    if kind == "factor" and "source" in value:
        return True                                      # read through its ``source``, an item of its own
    if not isinstance(value.get("type"), str):
        return False
    slot = value["type"]
    if slot in schema["sources"]:
        if isinstance(value.get("key"), str) and value["key"]:
            refs.append({"to": nid, "kind": "source", "target": value["key"], "source_type": slot, "via": via, "norm": it["norm"], "types": []})
        return True
    if slot == "none":
        return True
    info = schema["slots"].get(slot) or {}
    record = {"slot": slot, "key": value.get("key"), "axis": info.get("axis")}
    named = info.get("axis") if info.get("axis") in ("cells", "genes") else ("genes" if entity == "cells" else "cells")   # as check's _config_ref_entity
    withheld = not values and info.get("column") == "name" and named == "cells"       # a cell's name, locked or the last one focused, is a value (Q65 (a))
    if value.get("column") not in (None, "") and not withheld:
        record["column"] = value["column"]
    if info.get("column") == "name" and not value.get("locked"):
        record["follows"] = "focus"
        refs.append({"to": nid, "kind": "focus", "target": None, "source_type": slot, "via": None, "norm": it["norm"], "types": []})
    nodes[nid]["sources"].append(record)
    return True
