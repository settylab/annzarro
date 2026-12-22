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
STEP_TAGS = ("channel", "sections", "criteria")      # what a step says besides its rule's parameters: the channel it is for, the sections it serves, the columns of its conditions (``decide``)
COLUMNS_KEY = "columns"                              # the table key that lists them
INSTANCED = ("factor", "column", "section")           # aspects with one element for each occurrence: ``<aspect>:<label>``

_SPECIAL = re.compile(r"[.\[\]()\\]")


def key_text(text):
    """``text`` as a column's key holds it: a run of spaces is ``_``, a character that DataTables reads is its code between two marks."""
    return _SPECIAL.sub(lambda m: f"␞{ord(m.group(0)):x}␞", re.sub(r"\s+", "_", text))


def column_key(ref):
    """The key a table gives a column, as ``static/js/utils/column-key.js#getColumnKey`` writes it (a filter condition names its column by it)."""
    text = f"{ref.get('type')}_{ref.get('key')}_{ref.get('column') or 'main'}"
    text += f"__of_{ref['layer']}" if ref.get("layer") else ""
    text += f"__as_{ref['stat']}" if ref.get("stat") else ""
    return key_text(text)


def column_title(ref):
    """``getColumnDisplayName`` of the page for a column it names from its reference alone (a filter condition may name its column by it: its
    ``data``), without the words for a cell that is not shown; None for a column the page names from something else (a panel's title)."""
    slot, key, column = ref.get("type"), ref.get("key"), ref.get("column")
    if ref.get("name"):
        return f"{ref['name']}"                               # the user's own
    if slot == "derived" and isinstance(ref.get("formula"), dict):
        return f"{ref['formula'].get('text')}"
    if slot == "derived" and ref.get("expr"):
        return f"{key}"
    if slot in ("obs", "var"):
        return f"{key}"
    if slot in ("obsm", "varm"):
        return f"{key}:{column}"
    if slot in ("obsp", "varp", "layer"):
        return f"{key}: {column}" if column else f"{key}"
    return None


# ------------------------------------------------------------------------------------------------ the columns a filter means

INDEX_KEY, INDEX_TITLES = "_index", ("Cell ID", "Gene ID")      # the table's first column, the names of its rows (table-data.js)
NOT_SHOWN = " (not shown)"                                     # what the page adds to the title of a column of a cell outside the subset
PLACEHOLDERS = ("focused_cell", "_focused_cell", "focused_gene", "_focused_gene")      # pinned to the focus, or dropped, when the page opens
TITLE_JOIN = " \u00b7 "                                        # between the parts of a score's or a statistic's title


class Titles:
    """What is known of the titles the page gives the columns of one table: ``known(ref)`` and ``match(ref, text)``."""

    def __init__(self, schema, entity, panel_title):
        self.slots, self.sources, self.entity, self.panel_title = schema["slots"], schema["sources"], entity, panel_title

    def stored(self, ref):
        """Whether the column is one of the dataset or of a panel: any other is computed nowhere here."""
        return ref.get("type") in self.slots or ref.get("type") in self.sources

    def known(self, ref):
        return ref.get("column") not in PLACEHOLDERS and column_title(ref) is not None

    def match(self, ref, text):
        """Whether the column's title is ``text``: True, False, or None where it may be (the page's answer is not known here)."""
        if not isinstance(text, str):
            return False
        title = column_title(ref)
        if ref.get("column") in PLACEHOLDERS:
            return None if text.startswith(f"{ref.get('key')}: ") or (ref.get("name") and text == title) else False
        if title is None:                                     # named after a panel: its title, what it was called, its id, and more words behind a dot
            return None if text in (self.panel_title(ref.get("key")), ref.get("label"), ref.get("key")) or TITLE_JOIN in text else False
        info = self.slots.get(ref.get("type")) or {}
        if info.get("column") == "name" and ref.get("column") and not ref.get("name"):
            if text == title + NOT_SHOWN:
                return None
            of_a_cell = info["axis"] == "cells" or (info["axis"] == "both" and self.entity == "genes")
            return None if of_a_cell and text == title else text == title
        return text == re.sub(r"<([^>]+)>", "", title)         # SearchBuilder lists a title without its tags


def is_group(node):
    """Whether an entry of a saved filter is a group of entries (SearchBuilder gives one with ``criteria`` and no ``logic`` the logic AND)."""
    return isinstance(node, dict) and ("logic" in node or "criteria" in node)


def decide(config, columns, titles):
    """Which columns each criterion of the saved filter ``config`` means, by the page's rule, in the order of the document: the column whose key is
    its ``origData``; with none, by the title that is its ``data``: the TYPE column (its conditions, the tag strip, the list of Equals) is the first
    with it and the CELLS tested are those of the last. The one place this is decided: the numbers read the record.

    ``columns``: the table's columns, ``[{"node", "ref", "key"}]`` in their order. Returns one record for each criterion, ``path`` its place in the
    nested ``criteria`` lists and ``is`` one of:

    * ``bound``: ``type`` and ``cells``, the elements of the two columns, and ``key``, that of the column its ``origData`` names, when one has
      it (the page translates a saved ``true`` by it);
    * ``skipped``: the page finds no column and leaves the criterion out. Only when every title is known and none is the criterion's, or it has
      no ``data`` at all (the page's ``rebuild`` then looks for no column, whatever its ``origData``). The column its ``origData`` names is said
      all the same (``key``): the page finds a loop of panels by it;
    * ``undecided``: what the page does is not known here (``why``, in words), so nothing that reads the filter has a number. A column that is
      found and computed nowhere here is named too (``type``, ``cells``), and so is the one its ``origData`` names (``key``): the filter depends on it.
    """
    out, nodes = [], [c["node"] for c in columns]
    every = [{"node": None, "ref": None, "key": INDEX_KEY}] + columns

    def title_is(column, text):
        if column["ref"] is None:
            return None if text in INDEX_TITLES else False
        return titles.match(column["ref"], text)

    def undecided(why, **found):
        return {"is": "undecided", "why": why, **found}

    def decision(criterion):
        if not isinstance(criterion, dict):
            return undecided("an entry of the filter is not a condition")
        key = criterion.get("origData")
        keyed = [isinstance(key, str) and key != "" and c["key"] == key for c in every]
        named = {"key": every[keyed.index(True)]["node"]} if True in keyed[1:] else {}
        if "data" not in criterion:
            return {"is": "skipped", **named}
        text = criterion["data"]
        # the key decides, so no title is asked; the page looks by it for a text alone
        titled = [False] * len(every) if True in keyed and isinstance(text, str) else [title_is(c, text) for c in every]
        sure = next((i for i, c in enumerate(every) if keyed[i] or titled[i]), None)
        may_be = [i for i, t in enumerate(titled) if t is None]
        if sure is None:
            if may_be or not all(titles.known(c["ref"]) for c in columns):
                return undecided("the title of a column of the table is not known here")
            return undecided("no column of the table has its key") if key else {"is": "skipped"}
        last = next((i for i in reversed(range(len(every))) if titled[i]), None)
        types = {sure, *(i for i in may_be if i < sure)}
        cells = {i for i in may_be if last is None or i > last} | (types if last is None else {last})
        if len(types) > 1 or len(cells) > 1:
            return undecided("more than one column of the table may have its title", **named)
        first, tested = every[sure], every[cells.pop()]
        if first["ref"] is None or tested["ref"] is None:
            return undecided("it is on the names of the rows", **named)
        if first is not tested and re.search(r"[<>&\"']", text):
            return undecided("two columns have its title and it holds a mark the page writes in two ways", **named)
        found = {"type": first["node"], "cells": tested["node"], **named}
        if any(nodes.count(n) > 1 and len({c["key"] for c in columns if c["node"] == n}) > 1 for n in found.values()):
            return undecided("two columns of the table have one name here", **named)
        if not (titles.stored(first["ref"]) and titles.stored(tested["ref"])):
            if "derived" in (first["ref"].get("type"), tested["ref"].get("type")):
                return undecided("a filter on a computed column is not evaluated", **found)
            return undecided("its column is not computed here", **found)
        return {"is": "bound", **found}

    def visit(group, path):
        criteria = group.get("criteria")
        for i, entry in enumerate(criteria if isinstance(criteria, list) else []):
            if is_group(entry) and isinstance(entry.get("criteria", []), list):
                visit(entry, path + [i])
            else:
                out.append({"path": path + [i], **(undecided("a group of the filter has no list of conditions") if is_group(entry) else decision(entry))})
    visit(config, [])
    return out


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
            children = {**schema["dataRef"]["keys"], **(spec.get("keys") or {})} if kind == "dataRef" else schema["dataRef"]["keys"]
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
    * ``columns``: ``[{node, ref, key}]``, a table's columns in their order, for the filter conditions that name one (``decide``).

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
            if it["norm"] == COLUMNS_KEY + "[]" and isinstance(it["value"], dict) and it["value"].get("name"):
                nodes[nid]["name"] = it["value"]["name"]                  # the user's own title
        if spec.get("family"):
            if it["present"]:
                nodes[nid]["families"].append({"family": spec["family"], "value": it["value"], "scope": _scope(it["norm"]), "norm": it["norm"]})
        elif _rules_of(spec):
            bind = {"rules": _rules_of(spec), "param": spec.get("param") or it["norm"].rsplit(".", 1)[-1],
                    "value": it["value"],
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
    columns = [{"node": f"{pid}#column:{labels[it['toks'][1]]}", "ref": it["value"], "key": column_key(it["value"])} for it in items
               if it["norm"] == COLUMNS_KEY + "[]" and isinstance(it["value"], dict) and it["toks"][1] in labels]
    return {"nodes": nodes, "refs": refs, "look": look, "columns": columns, "not_captured": [dict(x) for x in entry.get("notCaptured", [])],
            "decided_at_open": [{"key": n, "label": s.get("label")} for n, s in entry["keys"].items() if s.get("filledAtOpen") and (n not in cfg or _page_picks(s, cfg[n]))]}


def _page_picks(spec, ref):
    """Whether the page fills a written colour (role ``any``) at open: null, or a none that carries the page's own mark ``auto``."""
    return spec.get("role") == "any" and (ref is None or (isinstance(ref, dict) and ref.get("type") == "none" and bool(ref.get("auto"))))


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


def _page_keeps_source(source):
    """The page's ``normalizeSource``: a source object with a non-empty text type and a non-empty text key is kept, whatever the type (a panel reference too)."""
    return isinstance(source, dict) and all(isinstance(source.get(k), str) and source[k] != "" for k in ("type", "key"))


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
        if it["norm"].endswith("value.factor"):
            nodes[nid]["keeps"] = _page_keeps_source(value["source"])   # the page's own rule, decided here from the stored document
        return True                                      # read through its ``source``, an item of its own
    of = it["toks"][2:] if it["norm"].startswith(COLUMNS_KEY + "[].") else ()         # ("formula", "of", n), or ("expr", "y")
    operand = {"operand": f"${of[-1]}" if isinstance(of[-1], int) else of[-1]} if of else {}
    if operand and value.get("col"):
        nodes[nid]["sources"].append({"slot": "column", "key": value["col"], "axis": None, **operand})      # another column of the table, by its key
        return True
    if not isinstance(value.get("type"), str):
        return False
    slot = value["type"]
    if slot in schema["sources"]:
        choice = {k: value[k] for k in ("ticked", "unticked", "fixed", "levels") if value.get(k)}
        if choice:
            nodes[nid]["choice"] = choice                  # the levels the plot itself keeps of the grouping it reads (the page narrows the groups to them)
        if isinstance(value.get("key"), str) and value["key"]:
            refs.append({"to": nid, "kind": "source", "target": value["key"], "source_type": slot, "via": via, "norm": it["norm"], "types": []})
        return True
    if slot == "none":
        return True
    info = schema["slots"].get(slot) or {}
    record = {"slot": slot, "key": value.get("key"), "axis": info.get("axis")}
    if slot == "derived" and isinstance(value.get("formula"), dict):       # what it reads follows it, each a source that says which operand it is
        record.update(formula=value["formula"].get("f"), text=value["formula"].get("text"))
    elif slot == "derived" and isinstance(value.get("expr"), dict):
        record.update(formula="y - m * x", m=value["expr"].get("m"))
    named = info.get("axis") if info.get("axis") in ("cells", "genes") else ("genes" if entity == "cells" else "cells")   # as check's _config_ref_entity
    withheld = not values and info.get("column") == "name" and named == "cells"       # a cell's name, locked or the last one focused, is a value (Q65 (a))
    if value.get("column") not in (None, "") and not withheld:
        record["column"] = value["column"]
    if info.get("column") == "name" and not value.get("locked"):
        record["follows"] = "focus"
        refs.append({"to": nid, "kind": "focus", "target": None, "source_type": slot, "via": None, "norm": it["norm"], "types": []})
    nodes[nid]["sources"].append({**record, **operand})
    return True
