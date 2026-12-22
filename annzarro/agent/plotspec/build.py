"""The plot specification of a panel set, without numbers (design-0100-plot-spec.md sections 3 to 5; M3B-PLAN lane 8).

``build(document)`` reads a panel set through the descriptors (``panel-schema.json``) and the rule registry (``page-facts.json``, through
``facts``) and returns the specification: its elements and what flows between them, their steps in the order the code applies them, each
panel's look and what is not captured, the order in which the elements can be computed, and the loops that stop it. The numbers the data decides
are ``null`` here; a later lane fills them. Nothing in this module names a panel type, a configuration key or a rule: a new setting reaches the
specification through its descriptor, and ``reads`` (see ``build``) lets a test hold every data key to that.
"""
import math

from annzarro import __version__
from annzarro.agent import facts
from annzarro.agent.check import panel_type_of
from annzarro.agent.plotspec import elements as el
from annzarro.agent.plotspec.graph import order as order_elements
from annzarro.agent.schema import panel_schema

SPEC_FORMAT = "annzarro.plot-spec"
SPEC_VERSION = "1.0"
MAX_NODES = 400                      # chosen: the nodes of the answer past this many (in order) are left out, and ``truncated`` is true
FOCUS = {"gene": "view#focus.gene", "cell": "view#focus.cell"}
SUBSET = "view#subset"
ALLOWED_SPECIAL_STEPS = ()           # a step no descriptor attribute can say would be a function here, with its reason; a test pins the count at 0


def build(document, *, dataset=None, site=None, reads=None, max_nodes=MAX_NODES, values=True):
    """The specification of ``document`` (a panel set), as a dict.

    Args:
        document: The panel set: ``{"name", "view": {"layout": {"panelConfigs", "hierarchy"}, "subset"?}}`` (the pre-0.4 flat form is read too).
        dataset: ``{"name", "n_obs", "n_var"}`` of the dataset it is read on, or None; ``n_obs`` decides the site's default subset.
        site: ``{"subset_threshold", "subset_size", "subset_seed"}`` of the site's defaults (``check.site_defaults()`` also holds ``large_plot_points``, which the evaluator reads, not this builder); None reads the built-in ones.
        reads: A set, or None. Receives ``(panel id, schema path)`` for each data key present in a configuration that the builder took into the
            specification (``partitionings[].binning.bins``); one-source check 7 holds it against the keys the configurations hold.
        max_nodes: Most nodes the answer keeps.
        values: False leaves out the name of a locked cell a source holds (a cell's name is a data value).
    """
    schema, methods, registry = panel_schema(), facts.methods(), facts.rules()
    view = document.get("view") if isinstance(document.get("view"), dict) else {}
    configs, panel_ids = _panels(document)
    findings, panels, unresolved = [], {}, set()
    for pid in panel_ids:
        ptype = panel_type_of(pid)
        if ptype not in schema["panelTypes"]:
            findings.append(_finding("warning", "unknown_panel_type", pid, "This panel's type is not one this version describes; it is left out."))
            continue
        cfg = configs[pid] if isinstance(configs[pid], dict) else {}
        panels[pid] = {"type": ptype, "read": el.read_panel(schema, methods, ptype, pid, cfg, reads, registry, values), "home": el.Home(schema["panelTypes"][ptype], methods), "cfg": cfg}
        panels[pid]["named"] = {r for n in panels[pid]["read"]["nodes"].values() for b in n["binds"] if not b["selector"] for r in b["rules"]}

    nodes = {}
    for pid, p in panels.items():
        nodes.update(p["read"]["nodes"])
    edges, used_focus, whole = [], set(), []
    for pid, p in panels.items():
        _reference_edges(schema, panels, pid, p, edges, unresolved, used_focus, findings, whole)
        _condition_edges(schema, panels, p, edges)
    for p in panels.values():
        for ref in p["read"]["refs"]:
            nodes[ref["to"]]["forced"] = True                                # an element that reads a reference exists, resolved or not
    seen = _Seen(edges)
    ref_touched = set(seen.touched)
    for pid, p in panels.items():
        _panel_edges(p, nodes, edges, ref_touched, seen)
        seen.take(edges)
    for target, to in whole:
        edges += [(n, to, "rows") for n, v in panels[target]["read"]["nodes"].items()
                  if (_active(v) or n in seen.touched) and n != to and v["aspect"] not in (el.COLUMN, el.DRAW)]   # a shown column and the drawing are no input
        seen.take(edges)
    incoming = {to for _, to, _ in edges}
    for nid in list(nodes):
        node = nodes[nid]
        if nid not in incoming and _active(node) and node["aspect"] != el.DRAW:
            edges.append((SUBSET, nid, "rows"))
        elif node["aspect"] == "score" and _active(node):                  # a score reaches its rows through the genes only, which the page's score does not
            edges.append((SUBSET, nid, "rows"))
    ids = _element_order(panels, nodes, edges)
    names = [SUBSET] + [FOCUS[k] for k in FOCUS if FOCUS[k] in used_focus] + ids
    edges = _unique(edges)
    named = set(names)
    done = order_elements(names, [e for e in edges if e[0] in named and e[1] in named], [u for u in unresolved if u in named])
    for cycle in done["cycles"]:
        findings.append(_finding("error", "loop", cycle[0].split("#")[0], "These elements are computed from each other; none of them can be specified.", elements=cycle))
    inputs = {}
    for a, b, _ in edges:
        inputs.setdefault(b, []).append(a)
    out_nodes, rules_used = {}, {}
    def lookup(pid, key, minus=None):                    # a list key of another panel's configuration, less the entries of ``minus`` (None where the type has no such key)
        other = panels.get(pid) if isinstance(pid, str) else None
        if other is None or key not in schema["panelTypes"][other["type"]]["keys"]:
            return None
        listed = other["cfg"].get(key)
        if not isinstance(listed, list):
            return listed
        drop = set(other["cfg"].get(minus) or []) if minus else set()
        return [g for g in dict.fromkeys(listed) if g and g not in drop]
    carrier = {}
    for nid in ids:                                     # the element that holds a panel's look: its draw element, else its last
        carrier[nodes[nid]["panel"]] = nid if nodes[nid]["aspect"] == el.DRAW or nodes[nid]["panel"] not in carrier or not carrier[nodes[nid]["panel"]].endswith("#" + el.DRAW) else carrier[nodes[nid]["panel"]]
    for nid in ids:
        out_nodes[nid] = _node(nid, nodes[nid], panels[nodes[nid]["panel"]], schema, methods, done["status"].get(nid, "ok"), inputs.get(nid, []), rules_used,
                               carrier[nodes[nid]["panel"]] == nid, registry, reads, lookup)
    truncated = len(out_nodes) > max_nodes
    if truncated:
        keep = set([n for n in done["order"] if n in out_nodes][:max_nodes]) | {n for n in out_nodes if done["status"].get(n) != "ok"}
        out_nodes = {n: v for n, v in out_nodes.items() if n in keep}
        findings.append(_finding("note", "truncated", None, f"More than {max_nodes} elements; the rest are left out."))
    return {
        "spec": SPEC_FORMAT, "version": SPEC_VERSION, "annzarro": __version__, "document_sha256": _sha(document),
        "dataset": dict(dataset) if dataset else None,
        "view": {"subset": _subset(view.get("subset"), "subset" in view, dataset, site, findings), "focus": {"gene": None, "cell": None}},
        "nodes": out_nodes,
        "graph": [[a, b, what] for a, b, what in edges if a in out_nodes or a == SUBSET or a in FOCUS.values()],
        "order": [n for n in done["order"] if n == SUBSET or n in FOCUS.values() or n in out_nodes],
        "cycles": done["cycles"],
        "rules": {rid: facts.rule(rid) for rid in sorted(rules_used)},
        "findings": findings, "truncated": truncated,
    }


# ------------------------------------------------------------------------------------------------ the document

def _panels(document):
    """The configurations by panel id, and the ids in the document's order (the layout's, then any configuration the layout does not place)."""
    view = document.get("view")
    layout = view.get("layout") if isinstance(view, dict) and isinstance(view.get("layout"), dict) else {}
    configs = layout.get("panelConfigs") if isinstance(layout.get("panelConfigs"), dict) else None
    if configs is None:
        configs = document.get("panelConfigs") if isinstance(document.get("panelConfigs"), dict) else {}
    ids, seen = [], set()

    def visit(node):
        if isinstance(node, dict):
            if node.get("type") == "tile" and isinstance(node.get("id"), str) and node["id"] in configs and node["id"] not in seen:
                seen.add(node["id"])
                ids.append(node["id"])
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)
    visit(layout.get("hierarchy"))
    ids += [pid for pid in configs if pid not in seen]
    return configs, ids


def _sha(document):
    try:
        from annzarro.server.agent import proposal_form
        return proposal_form.digest(proposal_form.canonical(document))
    except (ValueError, TypeError, ImportError):
        return None


def _whole(value):
    """The subset's ``n``/``seed`` as the server reads it: a whole float is its int (JS sends 3000.0 as 3000); any other scalar the server
    refuses (3000.5, a bool, a string) is kept as given, so the evaluator refuses it too; what is too large or not a scalar becomes a bounded
    marker string, which is refused as well."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, float) and not math.isfinite(value):
        return "<not a finite number>"                  # NaN and infinity are no JSON: a marker string, which the server refuses as well
    if value is None or isinstance(value, (bool, float)):
        return value
    if isinstance(value, int):
        return value if value.bit_length() <= 64 else "<integer too large>"
    if isinstance(value, str):
        return value if len(value) <= 64 else f"<string of {len(value)}>"
    return f"<{type(value).__name__} of {len(value)}>" if hasattr(value, "__len__") else "<value>"


def _js_truthy(value):
    """JS truthiness of a stored balance (``if (spec.balance)``): None, false, 0, -0.0 and "" are falsy; a list and {} are truthy (unlike Python for {})."""
    if value is None or value is False or value == "":
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0 and value == value
    return True


def _js_text_is_empty(value):
    """Whether JS ``String(value)`` is "" for a stored list or text: ``String([])``, ``String([""])``, ``String([null])`` and ``String([[]])`` are, and a
    list of two (even two nulls) is ",". A number, a bool and an object are never empty text."""
    if isinstance(value, list):
        return len(value) == 0 or (len(value) == 1 and (value[0] is None or _js_text_is_empty(value[0])))
    return value == ""


def _balance_ignored(value, n):
    """Whether the page shows the subset as if it held no balance. With a number of cells its first pass keeps a truthy one as ``String(balance)`` and
    the second (``if (spec.balance)``) drops that text when it is empty: ``[]``, ``[""]``, ``[null]`` and ``[[]]`` are no balance. Without a number
    of cells a truthy one makes it drop the subset, ``[]`` too."""
    return not _js_truthy(value) or (n is not None and _js_text_is_empty(value))


def _typed(given, findings):
    """The subset's ``where``, ``balance`` and ``part`` as the page means them, without copying a wrong-typed value. What the page ignores (a
    ``where`` that is no list, a ``balance`` that is falsy or empty text in JS) is left out, and the subset is the plain one. What makes the page
    or the server refuse the subset is left out with a finding: a condition that is no object; and a ``balance`` in effect that is no column name,
    which stays as a value no reader takes for a name (a list or an object as ``{}``). ``part`` is read as ``n`` and ``seed`` are."""
    def drop(what):
        if findings is not None:
            findings.append(_finding("warning", "subset_value_dropped", None, f"The subset's {what} is not of a type the server reads; it is left out of the specification."))
    where, balance, part = given.get("where"), given.get("balance"), given.get("part")
    where = where if isinstance(where, list) else []
    entries = [c for c in where if isinstance(c, dict)]
    if len(entries) < len(where):
        drop("`where` condition")
    if _balance_ignored(balance, given.get("n")):
        balance = None
    elif not isinstance(balance, str):
        drop("`balance`")
        balance = _whole(balance) if isinstance(balance, (bool, int, float)) and not isinstance(_whole(balance), str) else {}
    if part is not None:
        part = _whole(part)                            # as ``n`` and ``seed``: a whole float is its int, a value the server refuses is kept or marked
    return entries, balance, part


def _subset(given, named, dataset, site, findings=None):
    """The effective subset with the site's defaults written in (``default: true`` when the document names none). ``n`` and ``seed`` are
    written as the server reads them (``_whole``)."""
    rule = "subset.rank@%s" % facts.rule("subset.rank")["version"]
    if named and (given is None or given == "all"):                              # null and "all" are every cell on the page, written explicitly
        return {"rule": rule, "n": None, "seed": 0, "where": [], "balance": None, "default": False}
    if isinstance(given, dict):
        where, balance, part = _typed(given, findings)
        out = {"rule": rule, "n": _whole(given.get("n")), "seed": _whole(given["seed"]) if "seed" in given else 0, "where": where, "balance": balance,
               "default": False}
        if part is not None and not (part == 0 and type(part) is int):      # a part stepped to: written only then, as the product writes it
            out["part"] = part
        return out
    if site is None:
        from annzarro.agent.check import site_defaults
        site = site_defaults()
    big = dataset is not None and isinstance(dataset.get("n_obs"), int) and dataset["n_obs"] > site["subset_threshold"]
    return {"rule": rule, "n": min(site["subset_size"], dataset["n_obs"]) if big else None, "seed": site.get("subset_seed", 0), "where": [], "balance": None, "default": True}


def _finding(level, code, panel, message, **more):
    out = {"level": level, "code": code, "message": message}
    if panel is not None:
        out["panel"] = panel
    out.update(more)
    return out


# ------------------------------------------------------------------------------------------------ edges

def _flow_of_source(schema, source_type, target_aspects):
    info = schema["sources"][source_type]
    for flow, (entity, value_type) in el.SOURCE_FLOWS.items():
        if (entity, value_type) == (info.get("entity"), info.get("valueType")) and flow in target_aspects:
            return flow
    return None


def _reference_edges(schema, panels, pid, p, edges, unresolved, used_focus, findings, whole):
    for ref in p["read"]["refs"]:
        to = ref["to"]
        if ref["kind"] == "focus":
            info = schema["slots"].get(ref["source_type"]) or {}
            axis = info.get("axis")
            entity = schema["panelTypes"][p["type"]].get("entity")
            kind = "cell" if axis == "cells" else "gene" if axis == "genes" else ("gene" if entity == "cells" else "cell")
            used_focus.add(FOCUS[kind])
            edges.append((FOCUS[kind], to, "rows"))
            continue
        target = ref["target"]
        if target not in panels:
            findings.append(_finding("error", "reference_missing", pid, "This points at a panel the set does not hold.", path=ref["norm"], value=target))
            unresolved.add(to)
            continue
        tp = panels[target]
        allowed = ref["types"] or schema["sources"].get(ref["source_type"], {}).get("panelTypes") or []
        if allowed and tp["type"] not in allowed:
            findings.append(_finding("error", "reference_wrong_type", pid, "This needs a panel of another type.", path=ref["norm"], value=target, allowed=allowed))
            unresolved.add(to)
            whole.append((target, to))                  # the page follows it by id, so the element graph reads the panel as a whole
            continue
        aspects = tp["home"].aspects
        flow = _flow_of_source(schema, ref["source_type"], aspects) if ref["kind"] == "source" else el.VIA_FLOW.get(ref["via"], "rows")
        wanted = el.FLOW_ASPECTS.get(flow, ())
        aspect = next((a for a in wanted if a in aspects), None)
        if aspect is None:
            findings.append(_finding("error", "reference_unreadable", pid, "The panel it points at makes nothing this reads.", path=ref["norm"], value=target))
            unresolved.add(to)
            whole.append((target, to))
            continue
        edges.append((f"{target}#{aspect}", to, flow))
        if flow == "groups" and el.LOOK in aspects and _active(tp["read"]["nodes"].get(f"{target}#{el.LOOK}", {"binds": [], "families": [], "sources": []})):
            edges.append((f"{target}#{el.LOOK}", to, el.LOOK))      # a plot restyled by its grouping: in the graph, never in the data
        if ref["via"] == "filter" and ref["kind"] == "panel":
            p["rows_node"] = to


def _condition_edges(schema, panels, p, edges):
    """The columns of its own table a filter's conditions mean, decided here once (``elements.decide``) and carried by the filter's step; each is
    computed first (``column:<label> -> filter``), in the table's order."""
    columns = p["read"]["columns"]
    if not columns and el.COLUMNS_KEY not in schema["panelTypes"][p["type"]]["keys"]:
        return
    title_of = lambda pid: (panels.get(pid) or {"cfg": {}})["cfg"].get("title") if isinstance(pid, str) else None
    titles = el.Titles(schema, schema["panelTypes"][p["type"]].get("entity"), title_of)
    for nid, node in p["read"]["nodes"].items():
        for bind in node["binds"]:
            if not isinstance(bind["value"], dict):
                continue
            bind["criteria"] = el.decide(bind["value"], columns, titles)
            named = {d[k] for d in bind["criteria"] for k in ("type", "cells", "key") if k in d}
            edges.extend((c["node"], nid, "filter") for c in columns if c["node"] in named)


EXPOSED = {aspect for aspects in el.FLOW_ASPECTS.values() for aspect in aspects}     # what other panels read: a default alone does not make it exist


def _active(node):
    """An element exists when its keys are set, or it is one other panels read and something does (see ``touched``), or it has defaults of its own."""
    if node.get("forced") or node["families"] or node["sources"] or any(b["present"] for b in node["binds"]):
        return True
    return bool(node["binds"]) and node["aspect"] not in EXPOSED


class _Seen:
    """What the edges so far touch, indexed once: the elements at either end, and for each element the ones with an edge into it. A scan of
    every edge for each panel makes the build quadratic in the panels; ``take`` reads the edges added since the last call."""
    def __init__(self, edges):
        self.touched, self.into, self.count = set(), {}, 0
        self.take(edges)

    def take(self, edges):
        for a, b, *_ in edges[self.count:]:
            self.touched.update((a, b))
            self.into.setdefault(b, set()).add(a)
        self.count = len(edges)


def _panel_edges(p, nodes, edges, ref_touched, seen):
    """Inside one panel. An aspect that holds a rule is a producer, and reads the producer before it; one that holds no rule (a source) is an
    input of the next producer; every element feeds ``draw``; the filtered rows feed the producers. Every producer before one that another panel
    reads exists (groups, to make a statistic). The ``look`` aspect is read by others through the look flow and is no step in the chain."""
    start = len(edges)
    mine = list(p["read"]["nodes"])
    h = p["home"]
    index = {a: i for i, a in enumerate(h.names)}
    where = lambda n: index.get(nodes[n]["aspect"], len(index))
    makers = sorted((n for n in mine if h.aspects.get(nodes[n]["aspect"]) and nodes[n]["aspect"] not in (el.DRAW, el.LOOK) and nodes[n]["aspect"] not in el.INSTANCED),
                    key=where)
    read_by_others = [where(n) for n in makers if n in ref_touched]
    for n in makers:
        if read_by_others and where(n) < max(read_by_others):
            nodes[n]["forced"] = True
    active = [n for n in mine if _active(nodes[n]) or n in seen.touched]
    draw = next((n for n in mine if nodes[n]["aspect"] == el.DRAW), None)
    chain = [n for n in makers if n in active]
    for before, after in zip(chain, chain[1:]):
        edges.append((before, after, "rows"))
    for n in active:
        aspect = nodes[n]["aspect"]
        if aspect == el.DRAW:
            continue
        if (aspect in el.INSTANCED or not h.aspects.get(aspect)) and aspect != el.COLUMN:
            after = next((m for m in chain if where(m) > where(n)), None)
            if after:
                edges.append((n, after, "rows"))
        if draw:
            edges.append((n, draw, "rows"))
    rows = p.get("rows_node")
    if rows:
        feeding = set(seen.into.get(rows, ())) | {e[0] for e in edges[start:] if e[1] == rows}     # the edges before this panel, and the ones just added
        for n in chain:
            if n != rows and n not in feeding:
                edges.append((rows, n, "rows"))


def _unique(edges):
    seen, out = set(), []
    for e in edges:
        if e[:2] not in seen and e[0] != e[1]:
            seen.add(e[:2])
            out.append(e)
    return out


def _element_order(panels, nodes, edges):
    """The ids of the elements that are in the answer: by panel, then by aspect order of its type, the draw element last."""
    ids = []
    touched = {n for e in edges for n in e[:2]}
    for pid, p in panels.items():
        names = p["home"].names
        mine = [n for n in p["read"]["nodes"] if _active(nodes[n]) or n in touched or nodes[n]["aspect"] == el.DRAW]
        mine.sort(key=lambda n: (nodes[n]["aspect"] == el.DRAW, names.index(nodes[n]["aspect"]) if nodes[n]["aspect"] in names else len(names)))
        ids += mine
    return ids


# ------------------------------------------------------------------------------------------------ one element

def _node(nid, node, panel, schema, methods, status, inputs, rules_used, carries, registry, reads, lookup):
    entry = schema["panelTypes"][panel["type"]]
    aspect_rules = entry["aspects"].get(node["aspect"], [])
    steps, settings, not_applied = _steps(node, aspect_rules, panel["home"], methods, rules_used, registry, reads, lookup)
    if node["aspect"] == "score":
        _stored_pair(steps, settings, panel["cfg"], "scoreOptions" in (entry.get("keys") or {}))
    if node["aspect"] == "mask":
        _hidden_levels(settings, panel["cfg"])
    out = {"panel": node["panel"], "aspect": node["aspect"] + (f":{node['label']}" if node["label"] is not None else ""), "status": status, "inputs": inputs}
    if len(node["sources"]) == 1:
        out["source"] = node["sources"][0]
    elif node["sources"]:
        out["sources"] = node["sources"]
    out["steps"] = steps
    if node.get("choice"):
        out["choice"] = node["choice"]
    if "keeps" in node:
        out["keeps"] = node["keeps"]                 # a top_level value's factor: whether the page keeps its source (``normalizeSource``)
    if settings:
        out["settings"] = settings
    if not_applied:
        out["not_applied"] = not_applied
    if carries:
        out["look"] = panel["read"]["look"]
        out["not_captured"] = panel["read"]["not_captured"]
        out["decided_at_open"] = panel["read"]["decided_at_open"]
    return out


def _hidden_levels(settings, cfg):
    """The levels the Color row hides (``hiddenLevels``, utils/hidden-levels.js), kept in ``settings`` of the mask, since no rule
    holds them; absent when the row hides none, so a document without them builds as before."""
    row = cfg.get("color")
    hidden = [v for v in row.get("hiddenLevels") or [] if isinstance(v, str)] if isinstance(row, dict) and isinstance(row.get("hiddenLevels"), list) else []
    if hidden:
        settings["hiddenLevels"] = hidden


def _stored_pair(steps, settings, cfg, has_score_options):
    """The layer and the method of a stored score as the page reads them (``legacyPair``, options-model.js): an ``input`` that is not text, or an
    empty one, is the first text of an older link's ``layers``, else X; an older link's ``offered`` list is kept in ``settings``.
    A panel whose schema has a ``scoreOptions`` key (the gene table, gene-table.js) keeps these options there; a gene signature keeps
    them flat and the page never reads a ``scoreOptions`` key on it (gene-signature.js), so there it is ignored."""
    options = cfg.get("scoreOptions") if has_score_options else None
    if not isinstance(options, dict):
        options = cfg
    layers = options.get("layers")
    stored = options.get("input")
    if "layers" in options or ("input" in options and not (isinstance(stored, str) and stored)):
        layer = stored if isinstance(stored, str) and stored else next((n for n in layers if isinstance(n, str) and n), "X") if isinstance(layers, list) else "X"
        for step in steps:
            if "input" in step:
                step["input"] = layer
    if isinstance(options.get("offered"), list):
        settings["offered"] = options["offered"]


def _steps(node, aspect_rules, home, methods, rules_used, registry, reads, lookup):
    """The steps of one element, in the order its aspect lists them.

    A step is one rule: a rule the aspect lists by its id, or the rule a family key's value names (``score: zscore_mean`` is ``score.zscore_mean``).
    It carries only parameters of its rule, each from the key that names it:

    * a key that names several rules sets the parameter of the rule its value names (``stat: zscore`` is ``count.zscore``), else of one a step
      already exists for, else of the first rule the type applies; a key that every rule it names shares sets all their steps (the colour range
      of the colour domain and of the point mask);
    * a key inside a list (a set, a single gene) adds an entry to the parameter, in the order of the list;
    * an enumeration that names a rule for each value (``share``, ``measure``, ``rows``) makes the step its value names, and is read only then;
    * a key of a rule that a sibling key of its scope displaced (``clip`` under ``mean``) is ``not_applied``; any other key that reaches no step
      is in ``settings`` and is not read (one-source check 7 names it).

    ``reads`` receives ``(panel, schema path)`` of each key that reached a step, chose one, or is ``not_applied``.
    """
    prefix = {name: v["prefix"] for name, v in methods.items()}
    binds, families, pid = node["binds"], node["families"], node["panel"]
    literal = {item for item in aspect_rules if isinstance(item, str)}
    in_list = lambda b: "[]" in b["norm"] and node["label"] is None       # an entry of a list the element holds whole (its sets, its genes)
    unnamed = {}
    steps, read, placed, picked = [], set(), {}, set()       # picked: (family prefix, scope) of each key whose value chose a rule

    def make(rid, scope=None):
        for step in steps:
            if step["rid"] == rid and step["scope"] == scope:
                return step
        info = registry[rid]
        step = {"rid": rid, "scope": scope, "params": {name: None for name in info.get("params", {})}, "set": {}, "entries": {}, "sections": [], "tags": {}}
        steps.append(step)
        rules_used[f"{rid}@{info['version']}"] = True
        return step

    def put(step, b):
        name = b["param"]
        if name not in step["params"]:
            return False
        if not b["present"]:                                  # a default fills only an unset parameter of the key's own step
            if step["params"][name] is None and name not in step["set"] and step["scope"] in (None, b["scope"]) and not in_list(b):
                step["params"][name] = b["value"]
            return True
        if in_list(b):
            index, rest = b["toks"][1], b["toks"][2:]
            entries = step["entries"].setdefault(name, {})
            if len(rest) <= 1:
                entries[index] = b["value"]
            else:
                inner = entries.setdefault(index, {})
                for token in rest[:-1]:
                    inner = inner.setdefault(token, {})
                inner[rest[-1]] = b["value"]
            return True
        if step["set"].get(name, b["norm"]) != b["norm"]:
            return False                                      # two keys for one parameter: the first is kept; the other is left unread
        step["params"][name] = b["value"]
        step["set"][name] = b["norm"]
        if b.get("criteria"):
            step["tags"]["criteria"] = b["criteria"]
        return True

    def named(b):
        """The rules of the key's list that its value names (``zscore`` is ``count.zscore``; ``x`` is ``count.share:x``)."""
        value = str(b["value"])
        return [r for r in b["rules"] if r in registry and (r.split(".", 1)[1] == value or r.split(".", 1)[1].rsplit(":", 1)[-1] == value)]

    def pick(b):
        rules = [r for r in b["rules"] if r in registry]
        if len(rules) == 1:
            return rules[0]
        found = named(b)
        if len(found) == 1:
            return found[0]
        made = [s["rid"] for s in sorted(steps, key=lambda s: s["scope"] not in (None, b["scope"])) if s["rid"] in rules]
        return made[0] if made else next((r for r in rules if home.applicable(r)), None)

    def scoped(b, rid):
        mine = [s for s in steps if s["rid"] == rid and s["scope"] in (None, b["scope"])]
        return sorted(mine, key=lambda s: s["scope"] is None)

    # 1: the steps the aspect lists by id (when a key names them) and the rules the family keys name
    for item in aspect_rules:
        if isinstance(item, str):
            if item in registry and (any(item in b["rules"] and (len(b["rules"]) == 1 or b["multi"]) for b in binds) or (node.get("context") or {}).get(item)):
                make(item)
        else:
            for fam in families:
                rid = f"{prefix[item['family']]}.{fam['value']}" if fam["family"] == item["family"] else None
                if rid in registry:
                    make(rid, fam["scope"])
                    read.add(fam["norm"])
                    picked.add((registry[rid].get("family", [None])[0], fam["scope"], rid))
                elif fam["family"] == item["family"]:
                    unnamed[fam["norm"]] = fam["value"]            # a value that names no rule (an old statistic id): kept, so that the reader sees it
    plain = [(i, b) for i, b in enumerate(binds) if not b["selector"] and "follows" not in b]
    # 2: an enumeration that makes the step its value names
    for i, b in enumerate(binds):
        if not b["selector"] or not b["present"] or "follows" in b:
            continue
        rules = [r for r in b["rules"] if r in registry]
        found = named(b) or [r for r in rules if r.split(".", 1)[1].startswith(str(b["value"]) + ":")]
        if len(found) > 1:                                     # ``share`` and the base another key names
            of = next((str(o["value"]) for o in binds if o is not b and o["present"] and set(found) <= set(o["rules"])), None)
            found = [r for r in found if r.split(":", 1)[1] == of] or found[:1]
        if not found:                                          # the value is the name of a key that holds the rule (``measure``)
            found = [pick(o) for _, o in plain if o["present"] and o["toks"][0] == b["value"] and o["rules"]][:1]
        if found and home.applicable(found[0]):
            make(found[0])
            read.add(b["norm"])
            placed[i] = found[0]
            picked.add((registry[found[0]].get("family", [None])[0], b["scope"], found[0]))
    # 3: a key that follows other keys (the rule of a section's one row follows each channel's statistic, as the page plans a row for each channel)
    for i, b in enumerate(binds):
        if "follows" not in b:
            continue
        if b["value"] in ("genes", None):
            read.add(b["norm"])                                # the section shows its genes: no row for the set
            continue
        info, stand = b["follows"], b["follows"].get("standIn")
        made = False
        for ch in info["channels"]:
            rid = next((r for r in b["rules"] if r in registry and r.split(".", 1)[1] == str(ch["stat"])), None)
            if stand and ch["stat"] in stand["for"] and lookup(info["source"], stand["whenSourceHas"], stand.get("except")):
                rid = stand["rule"]
            if rid in registry and home.applicable(rid):
                step = make(rid, ch["channel"])
                step["tags"] = {"channel": ch["channel"]}
                step["sections"].append(info["section"]) if info["section"] not in step["sections"] else None
                made = True
        if made:
            read.add(b["norm"])
    # 4: the other keys, on the steps of their rules
    for i, b in plain:
        rules = [r for r in b["rules"] if r in registry]
        if b["multi"] or in_list(b):
            targets = [s for s in steps if s["rid"] in rules]
            by_value = False
        else:
            rid = pick(b)
            targets = scoped(b, rid)[:1]
            by_value = len(rules) > 1 and rid in named(b)
            if not targets and b["present"] and rid and rid in home.listed:
                targets = [make(rid)]                          # a rule an aspect of its own lists: this element carries the key
        done = [put(step, b) for step in targets]
        if targets and (any(done) or by_value):
            placed[i] = targets[0]["rid"]
            if b["present"]:
                read.add(b["norm"])
            if by_value:
                picked.add((registry[targets[0]["rid"]].get("family", [None])[0], b["scope"], targets[0]["rid"]))
    # 5: what is left
    settings, not_applied = dict(unnamed), {}
    for i, b in enumerate(binds):
        if i in placed or not b["present"] or b["norm"] in read or "follows" in b or b["selector"]:
            continue
        rules = [r for r in b["rules"] if r in registry]
        sibling = next((r for r in rules for (fam, scope, rid) in picked if fam and registry[r].get("family", [None])[0] == fam and scope == b["scope"] and rid not in rules), None)
        if sibling:
            not_applied[b["norm"]] = {"rule": sibling, "value": b["value"]}
            read.add(b["norm"])
        elif not b["multi"]:
            settings[b["norm"]] = b["value"]
    if reads is not None:
        reads.update((pid, n) for n in read)
    order = {item: i for i, item in enumerate(aspect_rules) if isinstance(item, str)}
    order.update({prefix[item["family"]]: i for i, item in enumerate(aspect_rules) if not isinstance(item, str)})
    lens = {b["param"]: b["list_len"] for b in binds if "list_len" in b}
    out = []
    for step in sorted(steps, key=lambda s: order.get(s["rid"], order.get(s["rid"].split(".", 1)[0], len(order)))):
        info = registry[step["rid"]]
        params = dict(step["params"])
        for name, value in (node.get("context") or {}).get(step["rid"], {}).items():
            if name in params and params[name] is None:
                params[name] = value
        for name, entries in step["entries"].items():
            keys = sorted(entries, key=lambda k: int(k) if str(k).isdigit() else 0)
            if all(isinstance(entries[k], dict) for k in keys):          # one entry for each place of the list, empty where the entry has no such key
                size = max([lens[name]] + [int(k) + 1 for k in keys]) if name in lens else int(keys[-1]) + 1
                params[name] = [entries.get(k, entries.get(str(k), {})) for k in range(size)]
            else:
                params[name] = [entries[k] for k in keys]
        tags = dict(step["tags"])
        if "channel" in tags:
            tags["sections"] = [int(x) for x in step["sections"]]
        out.append({"rule": f"{step['rid']}@{info['version']}", **params, **tags})
    return out, settings, not_applied
