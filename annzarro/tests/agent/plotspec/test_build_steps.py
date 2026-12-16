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
    assert matrix["steps"][0]["gene"] == "G1" or "sections[0].gene" in matrix["steps"][0], matrix["steps"]


def test_x_y_and_z_are_inputs_of_the_point_mask():
    spec = build(CASES["embedding_masked"]["document"], site=SITE)
    inputs = spec["nodes"]["cell-plot-c#mask"]["inputs"]
    assert "cell-plot-c#x" in inputs and "cell-plot-c#y" in inputs


# what reads what inside each type: (reader aspect, aspect it reads). The descriptor's aspect order must put the read one first.
READS = {"cell-plot": [("mask", "rows"), ("mask", "x"), ("mask", "y"), ("mask", "z"), ("color", "mask"), ("draw", "color")],
         "gene-plot": [("mask", "rows"), ("mask", "x"), ("mask", "y"), ("mask", "z"), ("color", "mask"), ("draw", "color")],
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

def with_probe_keys(monkeypatch, **keys):
    raw = json.loads(json.dumps(schema_module._load()))
    raw["panelTypes"]["cell-plot"]["keys"].update(keys)
    monkeypatch.setattr(schema_module, "_load", lambda: raw)


def test_a_key_two_rules_name_binds_to_each_rule_step_once_and_makes_no_extra_step(monkeypatch):
    """Across two elements (the colour domain and the point mask both name ``hideOutliers``) and within one (the drawing's two sizes)."""
    with_probe_keys(monkeypatch,
                    probeAcross={"kind": "boolean", "plots": "data", "rule": ["color.domain", "points.drop"], "param": "probe_flag", "doc": "probe"},
                    probeWithin={"kind": "number", "plots": "data", "rule": ["point.auto_size", "point.auto_opacity"], "param": "probe_size", "doc": "probe"})
    plain = build(cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={"type": "obs", "key": "measure"})}}), site=SITE)
    probed = build(cm.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={"type": "obs", "key": "measure"}), "probeAcross": True,
                                                        "probeWithin": 9}}), site=SITE)
    for nid in ("cell-plot-a#color", "cell-plot-a#mask", "cell-plot-a#draw"):
        assert rules_of(probed["nodes"][nid]) == rules_of(plain["nodes"][nid]), nid           # no extra step
    by_rule = {s["rule"].split("@")[0]: s for n in probed["nodes"].values() for s in n["steps"]}
    assert by_rule["color.domain"]["probe_flag"] is True and by_rule["points.drop"]["probe_flag"] is True
    draw = {s["rule"].split("@")[0]: s for s in probed["nodes"]["cell-plot-a#draw"]["steps"]}
    assert draw["point.auto_size"]["probe_size"] == 9 and draw["point.auto_opacity"]["probe_size"] == 9
    assert sum(1 for n in probed["nodes"].values() for s in n["steps"] if s["rule"].startswith("points.drop")) == 1
    assert "not_applied" not in probed["nodes"]["cell-plot-a#mask"] and "settings" not in probed["nodes"]["cell-plot-a#color"]
