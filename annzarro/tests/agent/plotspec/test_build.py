"""The plot specification without numbers (``annzarro.agent.plotspec.build``; design-0100-plot-spec.md sections 3 to 5, tests 4 and 6).

What is held here: the shape of an answer for every case of ``cases.py`` and every document of the docs; the design's own D1 line; the steps of the
embedding case in the order the code applies them; the site's default subset; references that name nothing; the cut at a node limit; the order
under a reordering of JSON keys; and test 6's assertion of M3b: the builder emits no rule id that ``facts.rule()`` does not know.
"""
import copy
import json
import os
import subprocess
import sys
import time

import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import build as build_module
from annzarro.agent.plotspec.build import build
from annzarro.agent.schema import panel_schema
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec.test_spec_reads_every_key import corpus

CASES = {c["name"]: c for c in case_module.CASES}
SITE = {"subset_threshold": 200_000, "subset_size": 100_000}
TOP_KEYS = ["spec", "version", "annzarro", "document_sha256", "dataset", "view", "nodes", "graph", "order", "cycles", "rules", "findings", "truncated"]


def spec_of(name, **kw):
    return build(CASES[name]["document"], site=SITE, **kw)


def step_rules(spec):
    return {step["rule"] for node in spec["nodes"].values() for step in node["steps"]}


# ------------------------------------------------------------------------------------------------ the shape of an answer

@pytest.mark.parametrize("name", list(CASES))
def test_every_case_gives_a_complete_answer(name):
    spec = spec_of(name)
    assert list(spec) == TOP_KEYS
    assert spec["spec"] == "annzarro.plot-spec" and spec["version"] == "1.0" and spec["truncated"] is False
    assert len(spec["nodes"]) >= 3 and len(spec["graph"]) >= 3
    names = set(spec["nodes"]) | {"view#subset", "view#focus.gene", "view#focus.cell"}
    assert all(a in names and b in names for a, b, _ in spec["graph"])
    assert set(spec["order"]) <= names and len(spec["order"]) == len(set(spec["order"]))
    for nid, node in spec["nodes"].items():
        assert set(node) >= {"panel", "aspect", "status", "inputs", "steps"}, nid
        assert nid == f"{node['panel']}#{node['aspect']}", nid
    assert {n for n, v in spec["nodes"].items() if v["status"] == "ok"} <= set(spec["order"])


def test_the_builder_emits_no_rule_the_registry_does_not_know():
    """Test 6's assertion of M3b: every rule id of every step is the registry's, at its version, for every case and every document of the docs."""
    seen = set()
    for _, document in [(c["name"], c["document"]) for c in CASES.values()] + corpus():
        spec = build(document, site=SITE)
        for rid in step_rules(spec):
            assert facts.rule(rid)["version"] == int(rid.split("@")[1]), rid
        assert set(spec["rules"]) == step_rules(spec)
        for rid, entry in spec["rules"].items():
            assert entry == facts.rule(rid)
        seen |= set(spec["rules"])
    assert len(seen) >= 20, sorted(seen)          # not vacuous: the corpus and the cases exercise much of the registry


def test_no_numbers_are_written_by_the_builder():
    """A parameter the data decides is null in ``steps`` (the numbers lane fills it): the registry says which."""
    registry = facts.rules()
    found = 0
    for case in CASES.values():
        for node in spec_of(case["name"])["nodes"].values():
            for step in node["steps"]:
                rid = step["rule"].split("@")[0]
                for name, path in registry[rid]["params"].items():
                    if path == "@data":
                        found += 1
                        assert step[name] is None, (node["aspect"], step)
    assert found >= 10


def test_no_step_is_written_by_a_function_of_the_builder():
    assert build_module.ALLOWED_SPECIAL_STEPS == ()


# ------------------------------------------------------------------------------------------------ the design's own lines

def test_d1_shown_is_the_line_of_section_5():
    spec = spec_of("d1_shown")
    assert ", ".join(spec["order"]) == ("view#subset, cell-table-a#filter, cell-grouping-b#factor:0, cell-grouping-b#groups, "
                                       "cell-table-a#column:cell-grouping-b, cell-table-a#draw")
    assert spec["cycles"] == [] and {n["status"] for n in spec["nodes"].values()} == {"ok"}
    edges = {tuple(e[:2]) for e in spec["graph"]}
    assert ("cell-table-a#filter", "cell-grouping-b#factor:0") in edges and ("cell-grouping-b#groups", "cell-table-a#column:cell-grouping-b") in edges


def test_d1_filtered_is_a_loop_through_the_table_twice():
    spec = spec_of("d1_filtered")
    assert spec["cycles"] == [["cell-table-a#filter", "cell-table-a#column:cell-grouping-b", "cell-grouping-b#factor:0", "cell-grouping-b#groups"]]
    assert spec["nodes"]["cell-table-a#draw"]["status"] == "blocked" and spec["nodes"]["cell-table-a#filter"]["status"] == "cyclic"
    assert [f["code"] for f in spec["findings"]] == ["loop"] and spec["findings"][0]["level"] == "error"
    assert spec["order"] == ["view#subset"]


def test_the_embedding_case_has_its_steps_in_the_order_of_the_code():
    spec = spec_of("embedding_gene")
    assert spec["view"]["subset"] == {"rule": "subset.rank@1", "n": 3000, "seed": 7, "where": [], "balance": None, "default": False}
    color, scale = spec["nodes"]["cell-plot-a#color"], spec["nodes"]["cell-plot-a#colorScale"]
    assert [s["rule"] for s in color["steps"]] == ["color.log10@1"] and [s["rule"] for s in scale["steps"]] == ["color.domain@1"]
    log, domain = color["steps"][0], scale["steps"][0]
    assert log["on"] is True and log["floor"] == 0.5
    assert domain["min"] == 0.5 and domain["units"] == "data" and domain["locked"] is True and domain["center"] is False and domain["lo"] is None
    assert color["source"]["slot"] == "layer" and color["source"]["follows"] == "focus" and "view#focus.gene" in color["inputs"]
    assert spec["nodes"]["cell-plot-a#x"]["source"] == {"slot": "obsm", "key": "X_umap", "axis": "cells", "column": "0"}
    draw = spec["nodes"]["cell-plot-a#draw"]
    assert [s["rule"] for s in draw["steps"]] == ["draw.order@1", "point.auto_size@1", "point.auto_opacity@1"] and draw["steps"][0]["by_color"] is True
    assert draw["not_captured"] == panel_schema()["panelTypes"]["cell-plot"]["notCaptured"]
    assert {k["key"] for k in draw["decided_at_open"]} >= {"z"}
    assert spec["order"].index("cell-plot-a#rows") < spec["order"].index("cell-plot-a#color") < spec["order"].index("cell-plot-a#draw")


NONE = {"type": "none", "key": "", "column": ""}


@pytest.mark.parametrize("color, picked", [({}, True), ({"color": None}, True), ({"color": {**NONE, "auto": True}}, True), ({"color": NONE}, False)],
                         ids=["not named", "null", "the page's own none", "a none that was chosen"])
def test_a_colour_the_page_picks_is_decided_at_open(color, picked):
    config = {"id": "cell-plot-a", **case_module.umap(color=NONE)}
    del config["color"]
    draw = build(case_module.panel_set("t", {"cell-plot-a": {**config, **color}}), site=SITE)["nodes"]["cell-plot-a#draw"]
    assert ("color" in {k["key"] for k in draw["decided_at_open"]}) is picked


def test_a_look_key_is_in_the_look_and_a_family_picks_its_rule():
    document = case_module.panel_set("t", {
        "cell-plot-a": {"id": "cell-plot-a", **case_module.umap(color={"type": "obs", "key": "measure"}), "colorReversed": True, "colorScale": "Viridis"},
        "cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": case_module.source("measure", method="log", bins=5, zero_bin=True)}})
    spec = build(document, site=SITE)
    assert spec["nodes"]["cell-plot-a#draw"]["look"] == {"colorReversed": True, "colorScale": "Viridis"}
    steps = spec["nodes"]["cell-count-a#factor:x"]["steps"]
    assert [s["rule"] for s in steps][0] == "bin.log@1" and steps[0]["bins"] == 5 and steps[0]["zero_bin"] is True and steps[0]["lo"] is None


# ------------------------------------------------------------------------------------------------ the subset

def test_the_site_default_subset_is_written_in():
    document = case_module.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}})
    small = build(document, dataset={"name": "x", "n_obs": 1000, "n_var": 5}, site=SITE)["view"]["subset"]
    big = build(document, dataset={"name": "x", "n_obs": 500_000, "n_var": 5}, site=SITE)["view"]["subset"]
    assert (small["n"], small["default"]) == (None, True) and (big["n"], big["default"], big["seed"]) == (100_000, True, 0)
    document["view"]["subset"] = None
    assert build(document, dataset={"n_obs": 500_000}, site=SITE)["view"]["subset"]["n"] is None
    document["view"]["subset"] = {"n": 50, "seed": 2, "where": [{"any": []}], "balance": "population"}
    named = build(document, site=SITE)["view"]["subset"]
    assert (named["n"], named["seed"], named["balance"], named["default"]) == (50, 2, "population", False)


def test_a_stored_subset_all_is_every_cell_written_explicitly():
    """The page reads "all" as null (subset.js canonicalSubset): every cell, with no site default, on a large dataset too."""
    document = case_module.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}})
    for stored in (None, "all"):
        document["view"]["subset"] = stored
        got = build(document, dataset={"n_obs": 500_000}, site=SITE)["view"]["subset"]
        assert (got["n"], got["seed"], got["where"], got["balance"], got["default"]) == (None, 0, [], None, False), stored
    document["view"]["subset"] = "auto"
    assert build(document, dataset={"n_obs": 500_000}, site=SITE)["view"]["subset"]["default"] is True


# ------------------------------------------------------------------------------------------------ what names nothing

def test_a_reference_to_a_panel_the_set_lacks_is_a_finding_and_leaves_the_element_unresolved():
    document = case_module.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap(color={"type": "cell-group", "key": "cell-grouping-z"})}})
    spec = build(document, site=SITE)
    assert [(f["code"], f["panel"], f["value"]) for f in spec["findings"]] == [("reference_missing", "cell-plot-a", "cell-grouping-z")]
    assert spec["nodes"]["cell-plot-a#color"]["status"] == "unresolved" and spec["nodes"]["cell-plot-a#draw"]["status"] == "blocked"
    assert "cell-plot-a#color" not in spec["order"] and "cell-plot-a#x" in spec["order"]


def test_a_reference_to_a_panel_of_another_type_is_a_finding():
    document = case_module.panel_set("t", {"cell-table-a": {"id": "cell-table-a"}, "cell-plot-a": {"id": "cell-plot-a", **case_module.umap(
        color={"type": "cell-group", "key": "cell-table-a"})}})
    codes = [f["code"] for f in build(document, site=SITE)["findings"]]
    assert codes == ["reference_wrong_type"]


def test_a_panel_of_a_type_nobody_describes_is_left_out_with_a_finding():
    document = case_module.panel_set("t", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}, "mystery-a": {"id": "mystery-a"}})
    spec = build(document, site=SITE)
    assert [(f["code"], f["panel"]) for f in spec["findings"]] == [("unknown_panel_type", "mystery-a")]
    assert not any(n.startswith("mystery-a") for n in spec["nodes"])


def test_a_document_without_panels_builds():
    spec = build({"name": "empty", "view": {}}, site=SITE)
    assert spec["nodes"] == {} and spec["order"] == ["view#subset"] and spec["findings"] == []


# ------------------------------------------------------------------------------------------------ truncation, order, time

def test_more_nodes_than_the_limit_are_cut_and_said():
    whole = spec_of("panels_24")
    cut = spec_of("panels_24", max_nodes=10)
    assert len(whole["nodes"]) > 10 and whole["truncated"] is False
    assert cut["truncated"] is True and len(cut["nodes"]) == 10 and any(f["code"] == "truncated" for f in cut["findings"])
    assert set(cut["order"]) <= set(cut["nodes"]) | {"view#subset"}


def reorder(value):
    """The same JSON with every object's keys in the reverse order."""
    if isinstance(value, dict):
        return {k: reorder(value[k]) for k in reversed(list(value))}
    return [reorder(v) for v in value] if isinstance(value, list) else value


@pytest.mark.parametrize("name", ["linked_panels", "bar_split", "d1_shown", "dots_signature", "panels_24"])
def test_order_and_graph_are_stable_under_a_reordering_of_json_keys(name):
    document = CASES[name]["document"]
    first, second = build(document, site=SITE), build(reorder(copy.deepcopy(document)), site=SITE)
    for key in ("order", "cycles", "graph"):
        assert first[key] == second[key], key
    assert {k: v["steps"] for k, v in first["nodes"].items()} == {k: v["steps"] for k, v in second["nodes"].items()}


def test_twenty_four_panels_build_in_well_under_the_time_of_a_tool_call():
    started = time.perf_counter()
    spec = spec_of("panels_24")
    assert time.perf_counter() - started < 2.0                 # chosen
    assert len({n["panel"] for n in spec["nodes"].values()}) == 24 and spec["cycles"] == []


def test_the_answer_is_json():
    for case in CASES.values():
        json.dumps(spec_of(case["name"]), allow_nan=False)


SAME_BYTES = """
import hashlib, json
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases, numbers_helpers
print(json.dumps({c["name"]: hashlib.sha256(json.dumps(build(c["document"], dataset=numbers_helpers.DATASET)).encode()).hexdigest() for c in cases.CASES}))
"""


def test_a_specification_has_the_same_bytes_in_a_process_with_another_salt_of_hash():
    """A set walked while the answer is written would give another order of nodes, edges or rules in the next process."""
    seen = []
    for seed in ("0", "1", "12345"):
        done = subprocess.run([sys.executable, "-c", SAME_BYTES], env=dict(os.environ, PYTHONHASHSEED=seed), capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert done.returncode == 0, done.stderr[-2000:]
        seen.append(json.loads(done.stdout))
    assert set(seen[0]) == set(CASES)
    assert all(s == seen[0] for s in seen), [sorted(k for k in s if s[k] != seen[0][k]) for s in seen]
