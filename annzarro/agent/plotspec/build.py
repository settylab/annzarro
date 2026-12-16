"""The plot specification of a panel set, without numbers (design-0100-plot-spec.md sections 3 to 5; M3B-PLAN lane 8).

``build(document)`` reads a panel set through the descriptors (``panel-schema.json``) and the rule registry (``page-facts.json``, through
``facts``) and returns the specification: its elements and what flows between them, their steps in the order the code applies them, each
panel's look and what is not captured, the order in which the elements can be computed, and the loops that stop it. The numbers the data decides
are ``null`` here; a later lane fills them. Nothing in this module names a panel type, a configuration key or a rule: a new setting reaches the
specification through its descriptor, and ``reads`` (see ``build``) lets a test hold every data key to that.
"""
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


def build(document, *, dataset=None, site=None, reads=None, max_nodes=MAX_NODES):
    """The specification of ``document`` (a panel set), as a dict.

    Args:
        document: The panel set: ``{"name", "view": {"layout": {"panelConfigs", "hierarchy"}, "subset"?}}`` (the pre-0.4 flat form is read too).
        dataset: ``{"name", "n_obs", "n_var"}`` of the dataset it is read on, or None; ``n_obs`` decides the site's default subset.
        site: ``{"subset_threshold", "subset_size"}``, the site's defaults; None reads the built-in ones.
        reads: A set, or None. Receives ``(panel id, schema path)`` for each data key present in a configuration that the builder took into the
            specification (``partitionings[].binning.bins``); one-source check 7 holds it against the keys the configurations hold.
        max_nodes: Most nodes the answer keeps.
    """
    schema, methods = panel_schema(), facts.methods()
    view = document.get("view") if isinstance(document.get("view"), dict) else {}
    configs, panel_ids = _panels(document)
    findings, panels, unresolved = [], {}, set()
    for pid in panel_ids:
        ptype = panel_type_of(pid)
        if ptype not in schema["panelTypes"]:
            findings.append(_finding("warning", "unknown_panel_type", pid, "This panel's type is not one this version describes; it is left out."))
            continue
        cfg = configs[pid] if isinstance(configs[pid], dict) else {}
        panels[pid] = {"type": ptype, "read": el.read_panel(schema, methods, ptype, pid, cfg, reads), "home": el.Home(schema["panelTypes"][ptype], methods)}
        panels[pid]["named"] = {r for n in panels[pid]["read"]["nodes"].values() for b in n["binds"] if not b["selector"] for r in b["rules"]}

    nodes = {}
    for pid, p in panels.items():
        nodes.update(p["read"]["nodes"])
    edges, used_focus, whole = [], set(), []
    for pid, p in panels.items():
        _reference_edges(schema, panels, pid, p, edges, unresolved, used_focus, findings, whole)
        _condition_edges(p, edges)
    for pid, p in panels.items():
        _panel_edges(p, nodes, edges)
    for target, to in whole:
        touched = {n for e in edges for n in e[:2]}
        edges += [(n, to, "rows") for n, v in panels[target]["read"]["nodes"].items()
                  if (_active(v) or n in touched) and n != to and v["aspect"] not in ("column", "draw")]   # a shown column and the drawing are no input
    incoming = {to for _, to, _ in edges}
    for nid in list(nodes):
        node = nodes[nid]
        if nid not in incoming and _active(node) and node["aspect"] != "draw":
            edges.append((SUBSET, nid, "rows"))
    ids = _element_order(panels, nodes, edges)
    names = [SUBSET] + [FOCUS[k] for k in FOCUS if FOCUS[k] in used_focus] + ids
    edges = _unique(edges)
    done = order_elements(names, [e for e in edges if e[0] in set(names) and e[1] in set(names)], [u for u in unresolved if u in set(names)])
    for cycle in done["cycles"]:
        findings.append(_finding("error", "loop", cycle[0].split("#")[0], "These elements are computed from each other; none of them can be specified.", elements=cycle))
    inputs = {}
    for a, b, _ in edges:
        inputs.setdefault(b, []).append(a)
    out_nodes, rules_used = {}, {}
    carrier = {}
    for nid in ids:                                     # the element that holds a panel's look: its draw element, else its last
        carrier[nodes[nid]["panel"]] = nid if nodes[nid]["aspect"] == "draw" or nodes[nid]["panel"] not in carrier or not carrier[nodes[nid]["panel"]].endswith("#draw") else carrier[nodes[nid]["panel"]]
    for nid in ids:
        out_nodes[nid] = _node(nid, nodes[nid], panels[nodes[nid]["panel"]], schema, methods, done["status"].get(nid, "ok"), inputs.get(nid, []), rules_used,
                               carrier[nodes[nid]["panel"]] == nid)
    truncated = len(out_nodes) > max_nodes
    if truncated:
        keep = set([n for n in done["order"] if n in out_nodes][:max_nodes]) | {n for n in out_nodes if done["status"].get(n) != "ok"}
        out_nodes = {n: v for n, v in out_nodes.items() if n in keep}
        findings.append(_finding("note", "truncated", None, f"More than {max_nodes} elements; the rest are left out."))
    return {
        "spec": SPEC_FORMAT, "version": SPEC_VERSION, "annzarro": __version__, "document_sha256": _sha(document),
        "dataset": dict(dataset) if dataset else None,
        "view": {"subset": _subset(view.get("subset"), "subset" in view, dataset, site), "focus": {"gene": None, "cell": None}},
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


def _subset(given, named, dataset, site):
    """The effective subset with the site's defaults written in (``default: true`` when the document names none)."""
    rule = "subset.rank@%s" % facts.rule("subset.rank")["version"]
    if named and given is None:
        return {"rule": rule, "n": None, "seed": 0, "where": [], "balance": None, "default": False}
    if isinstance(given, dict):
        return {"rule": rule, "n": given.get("n"), "seed": given.get("seed", 0), "where": given.get("where") or [], "balance": given.get("balance"),
                "default": False}
    if site is None:
        from annzarro.agent.check import _site_defaults
        site = _site_defaults()
    big = dataset is not None and isinstance(dataset.get("n_obs"), int) and dataset["n_obs"] > site["subset_threshold"]
    return {"rule": rule, "n": site["subset_size"] if big else None, "seed": 0, "where": [], "balance": None, "default": True}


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
        if ref["via"] == "filter" and ref["kind"] == "panel":
            p["rows_node"] = to


def _condition_edges(p, edges):
    """A filter condition that names a column of its own table: the column is computed first (``column:<label> -> filter``)."""
    for nid, node in p["read"]["nodes"].items():
        for bind in node["binds"]:
            for name in _origins(bind["value"]) if isinstance(bind["value"], dict) else ():
                if name in p["read"]["columns"]:
                    edges.append((p["read"]["columns"][name], nid, "filter"))


def _origins(group):
    for criterion in group.get("criteria") or []:
        if isinstance(criterion, dict):
            if isinstance(criterion.get("origData"), str):
                yield criterion["origData"]
            yield from _origins(criterion)


EXPOSED = {aspect for aspects in el.FLOW_ASPECTS.values() for aspect in aspects}     # what other panels read: a default alone does not make it exist


def _active(node):
    """An element exists when its keys are set, or it is one other panels read and something does (see ``touched``), or it has defaults of its own."""
    if node["families"] or node["sources"] or any(b["present"] for b in node["binds"]):
        return True
    return bool(node["binds"]) and node["aspect"] not in EXPOSED


def _panel_edges(p, nodes, edges):
    """Inside one panel: an element reads the producer before it; what only holds a source feeds ``draw``; the filtered rows feed the rest."""
    mine = [nid for nid in p["read"]["nodes"]]
    touched = {n for e in edges for n in e[:2]}
    h = p["home"]
    active = [n for n in mine if _active(nodes[n]) or n in touched]
    draw = next((n for n in mine if nodes[n]["aspect"] == "draw"), None)
    index = {a: i for i, a in enumerate(h.names)}
    producer = [n for n in active if nodes[n]["aspect"] != "draw" and h.aspects.get(nodes[n]["aspect"])]
    previous = None
    for n in producer:
        if nodes[n]["aspect"] not in el.INSTANCED:
            if previous is not None:
                edges.append((previous, n, "rows"))
            previous = n
    for n in active:
        aspect = nodes[n]["aspect"]
        if aspect == "draw":
            continue
        if aspect in el.INSTANCED and aspect != "column":
            after = next((m for m in producer if nodes[m]["aspect"] not in el.INSTANCED and index.get(nodes[m]["aspect"], 0) > index.get(aspect, 0)), None)
            if after:
                edges.append((n, after, "rows"))
        if draw:
            edges.append((n, draw, "rows"))
    rows = p.get("rows_node")
    if rows:
        for n in producer:
            if n != rows and nodes[n]["aspect"] not in el.INSTANCED and not any(e[1] == rows and e[0] == n for e in edges):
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
        mine = [n for n in p["read"]["nodes"] if _active(nodes[n]) or n in touched or nodes[n]["aspect"] == "draw"]
        mine.sort(key=lambda n: (nodes[n]["aspect"] == "draw", names.index(nodes[n]["aspect"]) if nodes[n]["aspect"] in names else len(names)))
        ids += mine
    return ids


# ------------------------------------------------------------------------------------------------ one element

def _node(nid, node, panel, schema, methods, status, inputs, rules_used, carries):
    entry = schema["panelTypes"][panel["type"]]
    aspect_rules = entry["aspects"].get(node["aspect"], [])
    steps, settings = _steps(node, aspect_rules, panel["home"], methods, rules_used, panel["named"])
    out = {"panel": node["panel"], "aspect": node["aspect"] + (f":{node['label']}" if node["label"] is not None else ""), "status": status, "inputs": inputs}
    if len(node["sources"]) == 1:
        out["source"] = node["sources"][0]
    elif node["sources"]:
        out["sources"] = node["sources"]
    out["steps"] = steps
    if settings:
        out["settings"] = settings
    if carries:
        out["look"] = panel["read"]["look"]
        out["not_captured"] = panel["read"]["not_captured"]
        out["decided_at_open"] = panel["read"]["decided_at_open"]
    return out


def _steps(node, aspect_rules, home, methods, rules_used, named):
    """The steps of one element, in the order its aspect lists them, then the steps its keys name that the list does not.

    A key that names a rule sets a parameter of that rule's step. A key with a ``family`` picks the rule by its value (``bin.<value>``); an
    enumeration that names several rules and says no parameter picks one by its value (``share`` with ``of: row`` is ``count.share:row``; a value
    no rule's name matches picks the one rule the panel's other keys name). What no rule takes is left in ``settings``.
    """
    registry = facts.rules()
    prefix = {name: v["prefix"] for name, v in methods.items()}
    binds, families = node["binds"], node["families"]
    steps, taken = [], set()

    def step(rid, picked, listed):
        info = registry[rid]
        params = {name: None for name in info.get("params", {})} if listed else {}
        where = {}
        for i in picked:
            b = binds[i]
            taken.add(i)
            name = b["param"] if where.get(b["param"], b["norm"]) == b["norm"] else b["norm"]
            if b["present"] or params.get(name) is None:
                params[name] = b["value"]
                where[name] = b["norm"]
        for name, path in info.get("params", {}).items():
            params.setdefault(name, None) if path == "@data" else None
        rules_used[f"{rid}@{info['version']}"] = True
        steps.append({"rule": f"{rid}@{info['version']}", **params})

    for item in aspect_rules:
        if isinstance(item, str):
            picked = [i for i, b in enumerate(binds) if item in b["rules"] and not b["selector"] and i not in taken]
            if picked and item in registry:
                step(item, picked, True)
        else:
            for fam in families:
                if fam["family"] != item["family"]:
                    continue
                rid = f"{prefix[fam['family']]}.{fam['value']}"
                if rid in registry:
                    step(rid, [i for i, b in enumerate(binds) if rid in b["rules"] and b["scope"] == fam["scope"] and not b["selector"] and i not in taken], True)
    for i, b in enumerate(binds):                                   # an enumeration that picks its rule by value
        if not (b["selector"] and b["present"]):
            continue
        rid = _selected(b, binds, named, registry)
        if rid:
            taken.add(i)
            step(rid, [j for j, o in enumerate(binds) if rid in o["rules"] and not o["selector"] and j not in taken and o["scope"].startswith(b["scope"].rsplit(".", 1)[0] if b["scope"] else "")], False)
    settings = {}
    for i, b in enumerate(binds):
        if i in taken:
            continue
        rid = next((r for r in b["rules"] if r in registry and (r in home.listed or ("family:" + r.split(".", 1)[0]) in home.listed)), None)
        same = next((s for s in steps if rid and s["rule"].split("@")[0] == rid), None)
        if same is not None and b["param"] in same:
            if b["present"] or same[b["param"]] is None:
                same[b["param"]] = b["value"]
            taken.add(i)
        elif rid and b["present"] and not b["selector"]:
            step(rid, [i], False)
        elif b["present"]:
            settings[b["norm"]] = b["value"]
    return steps, settings


def _selected(bind, binds, named, registry):
    """The rule an enumeration's value picks among the rules it names."""
    value = str(bind["value"])
    suffix = lambda rid: rid.split(".", 1)[1]
    found = [r for r in bind["rules"] if r in registry and (suffix(r) == value or suffix(r).startswith(value + ":"))]
    if len(found) > 1:
        refine = next((str(o["value"]) for o in binds if o is not bind and set(o["rules"]) == set(found) and o["present"]), None)
        found = [r for r in found if suffix(r) == f"{value}:{refine}"] or found[:1]
    if not found:
        found = [r for r in bind["rules"] if r in registry and r in named][:1]
    return found[0] if found else None
