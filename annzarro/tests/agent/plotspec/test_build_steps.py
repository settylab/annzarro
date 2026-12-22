"""What the builder's steps and inputs say (review of lane 8, findings 1 to 9): one step per method family, a family value read only when a step of
its rule exists, the rule a value names, the aspect upstream of a touched one, what reads what inside each panel type, and the tables the builder
holds (``VIA_ASPECT``, the flows, the pick by value) tied to the descriptors so that a rename fails here and not silently."""
import json

import pytest

from annzarro.agent import facts
from annzarro.agent import schema as schema_module
from annzarro.agent.plotspec import elements as el
from annzarro.agent.plotspec.build import build
from annzarro.agent.schema import panel_schema
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import test_spec_reads_every_key as check7

SITE = {"subset_threshold": 1, "subset_size": 1}
CASES = {c["name"]: c for c in cm.CASES}
SCHEMA = panel_schema()
METHODS = facts.methods()


def rules_of(node):
    return [s["rule"].split("@")[0] for s in node["steps"]]


def count_doc(**cfg):
    return cm.panel_set("t", {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": cm.source("population"), **cfg}})


# ------------------------------------------------------------------------------------------------ 1: one step per family

def test_a_signature_has_the_one_score_step_its_method_names():
    node = build(CASES["signature_score"]["document"], site=SITE)["nodes"]["gene-signature-d#score"]
    assert [r for r in rules_of(node) if r.startswith("score.")] == ["score.control_adjusted"], node["steps"]
    assert node["steps"][0]["input"] == "X" and node["steps"][0]["seed"] == 3 and node["steps"][0]["bins"] == 5


def test_a_corpus_signature_scored_by_zscore_mean_has_no_control_adjusted_step():
    node = build(dict(check7.corpus())["tut-dotplot-markers.json"], site=SITE)["nodes"]["gene-signature-1795684703568#score"]
    assert rules_of(node) == ["score.zscore_mean"], node["steps"]


def test_a_key_of_a_rule_that_does_not_apply_is_no_step():
    document = cm.panel_set("t", {"gene-signature-a": cm.signature("gene-signature-a", cm.UP, method="mean", clip=2)})
    node = build(document, site=SITE)["nodes"]["gene-signature-a#score"]
    assert rules_of(node) == ["score.mean"]
    assert node["not_applied"]["clip"]["rule"] == "score.zscore_mean" and node["not_applied"]["clip"]["value"] == 2


def family_keys(entry, cfg, found, path="", spec=None):
    """The number of keys that name a method family and are present in ``cfg`` (by family)."""
    for key, value in cfg.items():
        sub = (spec or entry["keys"]).get(key)
        if not isinstance(sub, dict):
            continue
        if sub.get("family"):
            found[sub["family"]] = found.get(sub["family"], 0) + 1
        if isinstance(value, dict) and isinstance(sub.get("keys"), dict):
            family_keys(entry, value, found, spec=sub["keys"])
        if isinstance(value, list) and isinstance(sub.get("items"), dict) and isinstance(sub["items"].get("keys"), dict):
            for item in value:
                if isinstance(item, dict):
                    family_keys(entry, item, found, spec=sub["items"]["keys"])


def test_no_panel_has_more_steps_of_a_family_than_keys_that_name_it():
    prefix = {name: v["prefix"] for name, v in METHODS.items()}
    checked = 0
    for name, document in [(c["name"], c["document"]) for c in CASES.values()] + check7.corpus():
        spec = build(document, site=SITE)
        view = document.get("view") or {}
        configs = (view.get("layout") or {}).get("panelConfigs") or document.get("panelConfigs") or {}
        for pid, cfg in configs.items():
            ptype = pid.rsplit("-", 1)[0]
            if ptype not in SCHEMA["panelTypes"] or not isinstance(cfg, dict):
                continue
            keys = {}
            family_keys(SCHEMA["panelTypes"][ptype], cfg, keys)
            steps = [s["rule"] for n in spec["nodes"].values() if n["panel"] == pid for s in n["steps"]]
            defined = {sp["family"] for sp in _specs(SCHEMA["panelTypes"][ptype]["keys"]) if sp.get("family")}
            for family, pre in prefix.items():
                if family not in defined:
                    continue                                   # a family no key of the type names (the Count's values) is picked by other keys
                have = sum(1 for r in steps if r.startswith(pre + "."))
                assert have <= keys.get(family, 0), (name, pid, family, steps)
                checked += have
    assert checked >= 100


# ------------------------------------------------------------------------------------------------ 2: check 7 counts what reaches a step

def test_check_7_names_a_family_key_and_a_rule_key_that_reach_no_step(monkeypatch):
    raw = json.loads(json.dumps(schema_module._load()))
    keys = raw["panelTypes"]["cell-plot"]["keys"]
    keys["colorBinning"] = {"kind": "enum", "values": ["equal_width", "log"], "family": "binning", "plots": "data", "doc": "probe"}
    keys["colorBins"] = {"kind": "number", "rule": "bin.equal_width", "param": "bins", "plots": "data", "doc": "probe"}
    monkeypatch.setattr(schema_module, "_load", lambda: raw)
    monkeypatch.setattr(check7, "SCHEMA", schema_module.panel_schema())
    document = cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={"type": "obs", "key": "measure"}), "colorBinning": "log", "colorBins": 4}})
    said = check7.unread("probe", document)
    assert any("`colorBinning`" in line for line in said) and any("`colorBins`" in line for line in said), said


# ------------------------------------------------------------------------------------------------ 3: the rule a value names

@pytest.mark.parametrize("stat, rule", [("zscore", "count.zscore"), ("fraction_of_total", "count.fraction_of_total"), ("mean", "count.stat")])
def test_a_measure_statistic_is_the_rule_its_value_names(stat, rule):
    spec = build(count_doc(value={"kind": "measure"}, measure={"source": {"type": "obs", "key": "score"}, "stat": stat}), site=SITE)
    values = spec["nodes"]["cell-count-a#values"]
    assert rules_of(values) == [rule], values["steps"]
    assert values["steps"][0]["stat"] == stat
    assert "cell-count-a#measure" in values["inputs"]


def test_a_share_is_the_rule_of_its_base():
    values = build(count_doc(value={"kind": "share", "of": "x"}), site=SITE)["nodes"]["cell-count-a#values"]
    assert rules_of(values) == ["count.share:x"] and values["steps"][0]["base"] == "x"


# ------------------------------------------------------------------------------------------------ 4, 5, 6: inputs

def test_a_grouping_statistic_reads_the_groups():
    doc = cm.panel_set("t", {"cell-grouping-a": {"id": "cell-grouping-a", "partitionings": [{"source": {"type": "obs", "key": "population"}}]},
                             "gene-table-a": {"id": "gene-table-a", "columns": [{"type": "group-stat", "key": "cell-grouping-a", "column": "mean"}]}})
    spec = build(doc, site=SITE)
    assert "cell-grouping-a#groups" in spec["nodes"]["cell-grouping-a#stat"]["inputs"]
    assert rules_of(spec["nodes"]["cell-grouping-a#groups"]) == ["groups.build"]


def test_a_count_colour_range_comes_after_the_values_it_ranges_over():
    doc = count_doc(mode="heatmap", y=cm.source("population"), value={"kind": "share", "of": "row"}, color={"min": 0})
    order = build(doc, site=SITE)["order"]
    assert order.index("cell-count-a#values") < order.index("cell-count-a#color"), order


def test_a_section_gene_is_no_step_of_its_own_and_the_matrix_reads_the_cell_axis():
    doc = cm.panel_set("t", {"gene-signature-a": {"id": "gene-signature-a", "genes": ["G1"]},
                             "cell-grouping-a": {"id": "cell-grouping-a", "partitionings": [{"source": {"type": "obs", "key": "population"}}]},
                             "cell-gene-a": {"id": "cell-gene-a", "cellAxis": {"type": "cell-group", "key": "cell-grouping-a"},
                                             "sections": [{"source": "gene-signature-a", "gene": "G1", "rows": "mean"}], "color": {"stat": "mean"}}})
    spec = build(doc, site=SITE)
    assert not any(r.startswith("stat.") for r in rules_of(spec["nodes"]["cell-gene-a#section:0"]))
    matrix = spec["nodes"]["cell-gene-a#matrix"]
    assert "cell-gene-a#axis" in matrix["inputs"] and "cell-gene-a#section:0" in matrix["inputs"]
    assert matrix["steps"][0]["gene"] == ["G1"], matrix["steps"]          # a list, in entry order; no parameter the rule lacks


def test_x_y_and_z_are_inputs_of_the_point_mask():
    spec = build(CASES["embedding_masked"]["document"], site=SITE)
    inputs = spec["nodes"]["cell-plot-c#mask"]["inputs"]
    assert "cell-plot-c#x" in inputs and "cell-plot-c#y" in inputs


# what reads what inside each type: (reader aspect, aspect it reads). The descriptor's aspect order must put the read one first.
READS = {"cell-plot": [("mask", "rows"), ("mask", "x"), ("mask", "y"), ("mask", "z"), ("mask", "color"), ("colorScale", "mask"), ("draw", "colorScale")],
         "gene-plot": [("mask", "rows"), ("mask", "x"), ("mask", "y"), ("mask", "z"), ("mask", "color"), ("colorScale", "mask"), ("draw", "colorScale")],
         "cell-table": [("stat", "filter"), ("draw", "column")], "gene-table": [("score", "filter"), ("draw", "column")],
         "cell-grouping": [("groups", "factor"), ("stat", "groups")], "gene-signature": [("score", "genes")],
         "cell-count": [("counts", "factor"), ("counts", "sets"), ("values", "counts"), ("values", "measure"), ("color", "values"), ("draw", "color")],
         "cell-gene": [("matrix", "axis"), ("matrix", "section"), ("order", "matrix"), ("boxes", "order"), ("draw", "boxes")]}


@pytest.mark.parametrize("ptype", sorted(READS))
def test_the_aspect_order_of_each_type_puts_what_is_read_before_what_reads(ptype):
    names = list(SCHEMA["panelTypes"][ptype]["aspects"])
    for reader, read in READS[ptype]:
        assert reader in names and read in names, (ptype, reader, read)
        assert names.index(read) < names.index(reader), f"{ptype}: {reader} reads {read}, so {read} comes first in `aspects`: {names}"


# ------------------------------------------------------------------------------------------------ 9: look

def test_a_plot_coloured_by_a_grouping_reads_its_look_and_the_grouping_look_reads_no_statistic():
    doc = cm.panel_set("t", {"cell-grouping-b": {"id": "cell-grouping-b", "partitionings": [{"source": cm.obs("population")}], "order": {"by": "count"}},
                             "cell-plot-c": {"id": "cell-plot-c", **cm.umap(color={"type": "cell-group", "key": "cell-grouping-b"})}})
    spec = build(doc, site=SITE)
    edges = {tuple(e) for e in spec["graph"]}
    assert ("cell-grouping-b#look", "cell-plot-c#color", "look") in edges and ("cell-grouping-b#groups", "cell-plot-c#color", "groups") in edges
    assert not any(a.endswith("#stat") and b.endswith("#look") for a, b, _ in edges)


# ------------------------------------------------------------------------------------------------ 8: the tables of the builder, tied to the descriptors

def all_aspects():
    return {a for e in SCHEMA["panelTypes"].values() for a in e["aspects"]}


def test_every_via_class_the_builder_maps_names_an_aspect_some_type_has():
    assert set(el.VIA_ASPECT.values()) <= all_aspects()
    used = {s["via"] for e in SCHEMA["panelTypes"].values() for s in _specs(e["keys"]) if s.get("via")}
    assert used <= set(el.VIA_ASPECT) | set(el.VIA_FLOW) | {"filter", "source"}, used


def _specs(keys):
    for spec in keys.values():
        yield spec
        yield from _specs(spec.get("keys") or {})
        if isinstance(spec.get("items"), dict):
            yield spec["items"]
            yield from _specs(spec["items"].get("keys") or {})


def test_every_flow_aspect_the_builder_reads_in_another_panel_exists_and_instanced_aspects_are_aspects():
    assert {a for v in el.FLOW_ASPECTS.values() for a in v} <= all_aspects()
    assert set(el.INSTANCED) <= all_aspects()


def test_a_filter_reference_lands_on_the_first_aspect_and_that_aspect_holds_rules():
    for ptype, entry in SCHEMA["panelTypes"].items():
        if any(s.get("via") == "filter" for s in _specs(entry["keys"])):
            first = next(iter(entry["aspects"]))
            assert entry["aspects"][first] or ptype == "gene-set", (ptype, first)


def listed_in_type(entry, rid):
    prefix = rid.split(".", 1)[0]
    for items in entry["aspects"].values():
        for item in items:
            if item == rid or (isinstance(item, dict) and METHODS[item["family"]]["prefix"] == prefix):
                return True
    return False


def test_a_rule_list_has_a_rule_the_type_applies_and_a_share_suffix_is_a_value_of_its_key():
    """The pick by value falls back to the first rule of a list, so that one must be applicable to the type; a suffix such as ``share:row`` is
    matched against the enumeration's values, so each must be one."""
    registry = facts.rules()
    seen = suffixes = 0
    for entry in SCHEMA["panelTypes"].values():
        for spec in _specs(entry["keys"]):
            rules = spec.get("rule")
            if isinstance(rules, list) and len(rules) > 1:
                seen += 1
                assert all(r in registry for r in rules) and any(listed_in_type(entry, r) for r in rules), (rules, entry["label"])
                if spec.get("kind") == "enum" and spec.get("param"):
                    for r in rules:
                        if ":" in r:
                            suffixes += 1
                            assert r.rsplit(":", 1)[1] in spec["values"], (r, spec["values"])
    assert seen >= 5 and suffixes >= 6


# ------------------------------------------------------------------------------------------------ a key two rules name

def test_a_key_two_rules_name_binds_to_each_rule_step_once_and_makes_no_extra_step():
    """The colour domain and the point mask both name ``colorMin`` and ``colorMax``; ``hideOutliers`` is the mask's alone."""
    plain = build(cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={"type": "obs", "key": "measure"})}}), site=SITE)
    probed = build(cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={"type": "obs", "key": "measure"}), "hideOutliers": True,
                                                        "colorMin": 1}}), site=SITE)
    for nid in plain["nodes"]:
        assert rules_of(probed["nodes"][nid]) == rules_of(plain["nodes"][nid]), nid           # no extra step
    by_rule = {s["rule"].split("@")[0]: s for n in probed["nodes"].values() for s in n["steps"]}
    assert "hide_outliers" not in by_rule["color.domain"] and by_rule["points.drop"]["hide_outliers"] is True
    assert by_rule["color.domain"]["min"] == 1 and by_rule["points.drop"]["min"] == 1
    assert sum(1 for n in probed["nodes"].values() for s in n["steps"] if s["rule"].startswith("points.drop")) == 1


# ------------------------------------------------------------------------------------------------ round 3 (review-m3b-builder2)
REGISTRY = facts.rules()
DOCS = dict(check7.corpus())
EVERY = list(DOCS.items()) + [(c["name"], c["document"]) for c in cm.CASES]


def every_node():
    for name, doc in EVERY:
        for nid, node in build(doc, site=SITE)["nodes"].items():
            yield name, nid, node


def test_no_step_has_a_parameter_its_rule_lacks():                                        # A, probe n1
    bad = {(nid.split("#", 1)[1].split(":")[0], s["rule"].split("@")[0], p) for _, nid, n in every_node() for s in n["steps"]
           for p in s if p not in ("rule", *el.STEP_TAGS) and p not in REGISTRY[s["rule"].split("@")[0]].get("params", {})}
    assert bad == set(), sorted(bad)


def test_a_factor_key_stays_in_its_factor_step():                                        # A, probe n2
    doc = cm.panel_set("t", {"cell-grouping-a": {"id": "cell-grouping-a", "partitionings": [
        {"source": {"type": "obs", "key": "population"}, "ticked": ["c:A"], "fixed": True},
        {"source": {"type": "obs", "key": "sample"}, "ticked": ["c:S1", "c:S2"], "fixed": True, "rest": "exclude"}]},
        "gene-table-a": {"id": "gene-table-a", "columns": [{"type": "group-stat", "key": "cell-grouping-a", "column": "mean"}]}})
    nodes = build(doc, site=SITE)["nodes"]
    groups = nodes["cell-grouping-a#groups"]["steps"][0]
    assert groups.get("ticked") is None and groups.get("rest") is None, groups
    assert nodes["cell-grouping-a#factor:0"]["steps"][0]["ticked"] == ["c:A"]
    assert nodes["cell-grouping-a#factor:1"]["steps"][0]["ticked"] == ["c:S1", "c:S2"] and nodes["cell-grouping-a#factor:1"]["steps"][0]["rest"] == "exclude"


def test_a_count_with_no_factor_key_set_has_no_default_copied_onto_its_step():
    step = build(count_doc(y=cm.source("sample")), site=SITE)["nodes"]["cell-count-a#counts"]["steps"][0]
    assert step["rule"].startswith("grid.counts") and step.get("fixed") is None and step.get("rest") is None, step


def test_a_rule_has_one_step_in_a_panel_unless_the_scopes_differ():                     # B
    seen = {}
    for name, nid, node in every_node():
        if ":" in nid.split("#", 1)[1]:
            continue                                                               # an element of one occurrence (a factor, a section, a column)
        for rule in rules_of(node):
            seen.setdefault((name, node["panel"], rule), []).append(nid)
    assert [(k, v) for k, v in seen.items() if len(v) > 1] == []


def test_the_single_genes_of_a_cell_gene_plot_are_a_list_on_each_statistic_in_entry_order():     # B, probe n3
    doc = cm.panel_set("t", {"cell-grouping-a": {"id": "cell-grouping-a", "partitionings": [{"source": cm.obs("population")}]},
                             "cell-gene-a": {"id": "cell-gene-a", "cellAxis": {"type": "cell-group", "key": "cell-grouping-a"},
                                             "sections": [{"gene": "Ngp"}, {"gene": "Ltf"}], "color": {"stat": "mean"}, "size": {"stat": "fraction_of_cells"}}})
    matrix = build(doc, site=SITE)["nodes"]["cell-gene-a#matrix"]
    assert {r: s["gene"] for r, s in zip(rules_of(matrix), matrix["steps"]) if r.startswith("stat.")} == {"stat.mean": ["Ngp", "Ltf"], "stat.fraction_of_cells": ["Ngp", "Ltf"]}, matrix["steps"]


def test_every_set_of_an_upset_is_an_entry_of_the_one_sets_step():                      # B, probe n7
    doc = DOCS["userguide-080-count-upset.json"]
    view = doc.get("view", doc)
    cfg = ((view.get("layout") or {}).get("panelConfigs") or view.get("panelConfigs"))["cell-count-1"]
    spec = build(doc, site=SITE)
    steps = [(nid, st) for nid, n in spec["nodes"].items() if n["panel"] == "cell-count-1" for st in n["steps"] if st["rule"].startswith("sets.regions")]
    assert len(steps) == 1, steps
    entries = steps[0][1]["sets"]
    assert len(entries) == len(cfg["sets"]) and [json.dumps(e, sort_keys=True) for e in entries[:1]] == [json.dumps({"member": cfg["sets"][0]["member"]}, sort_keys=True)] \
        or all(json.dumps(m["member"].get("levels")) in json.dumps(entries) for m in cfg["sets"] if "levels" in m["member"]), entries


# --- D: a key is `not_applied` only beside a sibling that a key of its scope picked; a selector is read only by its value

def probe_schema(monkeypatch):
    raw = json.loads(json.dumps(schema_module._load()))
    raw["panelTypes"]["cell-gene"]["keys"]["probeRowCombine"] = {"kind": "enum", "values": ["up", "all"], "rule": ["row.mean", "row.sum"], "plots": "data", "doc": "probe"}
    raw["panelTypes"]["cell-plot"]["keys"]["probeDomainMode"] = {"kind": "enum", "values": ["tight", "loose"], "rule": ["color.domain", "points.drop"], "plots": "data", "doc": "probe"}
    monkeypatch.setattr(schema_module, "_load", lambda: raw)
    monkeypatch.setattr(check7, "SCHEMA", schema_module.panel_schema())


def test_check_7_names_a_selector_whose_value_names_no_rule(monkeypatch):
    probe_schema(monkeypatch)
    doc = json.loads(json.dumps(DOCS["signature-across-cell-types.json"]))
    view = doc.get("view", doc)
    ((view.get("layout") or {}).get("panelConfigs") or view.get("panelConfigs"))["cell-gene-box"]["probeRowCombine"] = "all"
    assert any("probeRowCombine" in line for line in check7.unread("probe", doc))
    plot = cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={"type": "obs", "key": "measure"}), "colorMin": 0, "probeDomainMode": "loose"}})
    assert any("probeDomainMode" in line for line in check7.unread("probe", plot))


def test_a_not_applied_key_has_a_sibling_step_of_its_family_in_the_same_element():
    found = 0
    for name, nid, node in every_node():
        for key, entry in node.get("not_applied", {}).items():
            family = entry["rule"].split(".")[0]
            assert any(r.split(".")[0] == family and r != entry["rule"] for r in rules_of(node)), (name, nid, key, entry, rules_of(node))
            found += 1
    assert found >= 20


# --- G: the value kind none; a stored measure always has its statistic (normalizeMeasure refuses one without)

def test_every_value_kind_the_descriptor_lists_has_its_step():
    """There is no stored kind ``none`` (``VALUE_KINDS``, and ``normalizeValue`` refuses it): the plain count is no ``value``; a measure always has its statistic."""
    kinds = SCHEMA["panelTypes"]["cell-count"]["keys"]["value"]["keys"]["kind"]["values"]
    assert "none" not in kinds
    for kind in kinds:
        cfg = {"value": {"kind": kind}} if kind != "measure" else {"value": {"kind": kind}, "measure": {"source": cm.obs("score"), "stat": "mean"}}
        if kind == "top_level":
            cfg = {"mode": "heatmap", "y": cm.source("sample"), "value": {"kind": kind, "factor": cm.source("sample")}}
        values = build(count_doc(**cfg), site=SITE)["nodes"]["cell-count-a#values"]
        assert len(values["steps"]) == 1 and not values.get("settings"), (kind, values)


# --- F: the names the builder holds are the descriptors'

def test_the_aspect_and_key_names_the_builder_holds_are_in_the_descriptors():
    types = SCHEMA["panelTypes"]
    assert el.LOOK in types["cell-grouping"]["aspects"]
    assert all(list(e["aspects"])[-1] == el.DRAW for e in types.values() if el.DRAW in e["aspects"]) and any(el.DRAW in e["aspects"] for e in types.values())
    tables = [e for e in types.values() if el.COLUMN in e["aspects"]]
    assert tables and all(el.COLUMNS_KEY in e["keys"] and e["keys"][el.COLUMNS_KEY]["kind"] == "list" for e in tables)


# --- E and H: the mask reads the colour values; the colour keys the mask names reach its step

def test_the_point_mask_reads_the_colour_values_it_hides_by():                          # probe n8
    doc = cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={"type": "obs", "key": "measure"}), "hideNaN": True}})
    nodes = build(doc, site=SITE)["nodes"]
    seen, todo = set(), list(nodes["cell-plot-a#mask"]["inputs"])
    while todo:
        i = todo.pop()
        if i not in seen and i in nodes:
            seen.add(i)
            todo += nodes[i]["inputs"]
    assert any((nodes[i].get("source") or {}).get("key") == "measure" for i in seen), sorted(seen)


def test_the_log_scale_is_before_the_mask_and_the_mask_reads_it():                      # probe r2
    doc = cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={"type": "obs", "key": "measure", "log": True}), "hideOutliers": True, "colorMax": 1}})
    spec = build(doc, site=SITE)
    assert rules_of(spec["nodes"]["cell-plot-a#color"]) == ["color.log10"] and rules_of(spec["nodes"]["cell-plot-a#colorScale"]) == ["color.domain"]
    assert "cell-plot-a#color" in spec["nodes"]["cell-plot-a#mask"]["inputs"]
    assert spec["order"].index("cell-plot-a#color") < spec["order"].index("cell-plot-a#mask") < spec["order"].index("cell-plot-a#colorScale")


def test_the_colour_keys_the_mask_names_are_the_mask_step_params_too():                 # H
    doc = cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={"type": "obs", "key": "measure"}), "hideOutliers": True, "colorMin": 0, "colorMax": 5}})
    nodes = build(doc, site=SITE)["nodes"]
    mask = next(s for n in nodes.values() for s in n["steps"] if s["rule"].startswith("points.drop"))
    domain = next(s for n in nodes.values() for s in n["steps"] if s["rule"].startswith("color.domain"))
    assert (mask["hide_outliers"], mask["min"], mask["max"]) == (True, 0, 5) and (domain["min"], domain["max"]) == (0, 5)


# --- C: a section shown as one row for its set has the row step the page picks

def rows_doc(rows, stat="mean", down=(), mode="heatmap", size=None, up=("G1", "G2")):
    return cm.panel_set("t", {"gene-signature-a": cm.signature("gene-signature-a", list(up), down=down),
                              "cell-grouping-a": {"id": "cell-grouping-a", "partitionings": [{"source": cm.obs("population")}]},
                              "cell-gene-a": {"id": "cell-gene-a", "cellAxis": {"type": "cell-group", "key": "cell-grouping-a"},
                                              "sections": [{"source": "gene-signature-a", "rows": rows}], "mode": mode, "color": {"stat": stat}, **({"size": size} if size else {})}})


@pytest.mark.parametrize("rows, stat, down, expected", [("set", "mean", (), ["row.mean"]), ("both", "sum", (), ["row.sum"]), ("set", "zscore_mean", ("G3",), ["row.zscore_mean"]),
                                                          ("set", "mean", ("G3",), ["row.downMean"]), ("set", "mean_vs_rest", ("G3",), ["row.downMean"]), ("genes", "mean", (), [])])
def test_a_section_for_its_set_has_the_row_rule_the_page_picks(rows, stat, down, expected):
    spec = build(rows_doc(rows, stat, down), site=SITE)
    assert rules_of(spec["nodes"]["cell-gene-a#set"]) == expected, spec["nodes"]["cell-gene-a#set"]
    assert not any(line for line in check7.unread("t", rows_doc(rows, stat, down)) if "rows" in line)


def row_steps(spec):
    return [(s["rule"].split("@")[0], s["channel"], s["sections"]) for s in spec["nodes"]["cell-gene-a#set"]["steps"]]


def test_a_dots_section_has_a_row_step_for_each_channel_the_page_plans():          # probe r1
    spec = build(rows_doc("set", "mean", mode="dots", size={"stat": "fraction_of_cells"}), site=SITE)
    assert row_steps(spec) == [("row.mean", "color", [0]), ("row.fraction_of_cells", "size", [0])]
    assert row_steps(build(rows_doc("set", "mean", mode="heatmap", size={"stat": "fraction_of_cells"}), site=SITE)) == [("row.mean", "color", [0])]
    two = build(rows_doc("set", "sum", ("G3",), mode="dots", size={"stat": "mean"}), site=SITE)
    assert row_steps(two) == [("row.sum", "color", [0]), ("row.downMean", "size", [0])]


def test_the_down_genes_are_counted_as_the_page_counts_them():
    """A gene in both lists counts as up (the signature's own filtering): with no other down gene the set has none."""
    assert row_steps(build(rows_doc("set", "mean", ("G1",), up=("G1", "G2")), site=SITE)) == [("row.mean", "color", [0])]
    assert row_steps(build(rows_doc("set", "mean", ("G1", "G3"), up=("G1", "G2")), site=SITE)) == [("row.downMean", "color", [0])]


def test_the_channels_of_follows_are_the_channels_the_page_plans():
    follows = SCHEMA["panelTypes"]["cell-gene"]["keys"]["sections"]["items"]["keys"]["rows"]["follows"]
    assert [c["key"] for c in follows["channels"]] == ["color.stat", "size.stat"] and follows["channels"][1]["when"] == {"key": "mode", "is": "dots"}


# --- the colour range's context, the sets' places, the sibling nit

def test_the_colour_range_states_its_context_and_exists_with_no_colour_key():             # probe r3
    doc = count_doc(mode="heatmap", y=cm.source("sample"), value={"kind": "measure"}, measure={"source": cm.obs("score"), "stat": "zscore"})
    node = build(doc, site=SITE)["nodes"]["cell-count-a#color"]
    step = node["steps"][0]
    assert step["rule"].startswith("count.range") and (step["mode"], step["kind"], step["stat"]) == ("heatmap", "measure", "zscore"), node
    plain = build(count_doc(), site=SITE)["nodes"]
    assert "cell-count-a#color" not in plain, "a plain bar chart has no colour range of its own"


def test_every_place_of_the_sets_list_has_its_entry():                                   # probe r4
    sets = [{"source": cm.obs("sample"), "member": {"levels": ["c:x"]}}, {"source": cm.obs("sample")}, {"source": cm.obs("sample"), "member": {"levels": ["c:z"]}}]
    spec = build(count_doc(mode="upset", sets=sets), site=SITE)
    entries = next(s["sets"] for n in spec["nodes"].values() for s in n["steps"] if s["rule"].startswith("sets.regions"))
    assert entries == [{"member": {"levels": ["c:x"]}}, {}, {"member": {"levels": ["c:z"]}}], entries


def test_a_same_prefix_rule_of_no_family_is_no_displaced_sibling(monkeypatch):            # the nit
    raw = json.loads(json.dumps(schema_module._load()))
    raw["panelTypes"]["cell-count"]["keys"]["value"]["keys"]["probeRangePad"] = {"kind": "number", "rule": "count.range", "param": "pad", "plots": "data", "doc": "probe"}
    monkeypatch.setattr(schema_module, "_load", lambda: raw)
    monkeypatch.setattr(check7, "SCHEMA", schema_module.panel_schema())
    doc = count_doc(value={"kind": "share", "of": "row", "probeRangePad": 3})
    assert any("probeRangePad" in line for line in check7.unread("probe", doc))
    assert not any("probeRangePad" in json.dumps(n.get("not_applied", {})) for n in build(doc, site=SITE)["nodes"].values())
