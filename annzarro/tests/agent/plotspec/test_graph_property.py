"""Test 4's property test (design-0100-plot-spec.md section 7): the element graph the builder gives is acyclic exactly when the page's ``findCycle``
finds nothing, over the vectors lane 5 wrote from the page's own functions (``annzarro/tests/data/reference_cycle_vectors.json``).

Tables carry no ``tableFilter`` in the vectors because nothing computes from it, so the property is exact over every vector.
"""
import json
from pathlib import Path

import pytest

from annzarro.agent.plotspec.build import build

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "data" / "reference_cycle_vectors.json").read_text())


def document(entry):
    configs = {p["id"]: {"id": p["id"], **p["config"]} for p in entry["panels"]}
    return {"name": entry["name"], "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": k} for k in configs], "controlState": {},
                                                                "panelConfigs": configs}}}


def verdict(entry):
    return bool(build(document(entry), site={"subset_threshold": 1, "subset_size": 1})["cycles"])


def test_the_vectors_are_the_ones_lane_5_wrote():
    assert len(VECTORS) >= 200 and sum(1 for e in VECTORS if e["cyclic"]) * 5 >= len(VECTORS)


def test_the_element_graph_is_cyclic_exactly_when_the_page_finds_a_loop():
    wrong = [e["name"] for e in VECTORS if verdict(e) != bool(e["cyclic"])]
    assert wrong == []


@pytest.mark.parametrize("name", ["D1: a table shows a grouping made from its rows", "D1 filtered on that column"])
def test_the_two_fixed_chains_of_section_5(name):
    entry = next(e for e in VECTORS if e["name"] == name)
    assert verdict(entry) == bool(entry["cyclic"])


def test_a_panel_the_page_calls_cyclic_has_an_element_that_is_not_ok():
    checked = 0
    for entry in VECTORS:
        if not entry["cyclic"]:
            continue
        spec = build(document(entry), site={"subset_threshold": 1, "subset_size": 1})
        held = {n["panel"] for n in spec["nodes"].values() if n["status"] != "ok"}
        assert set(entry["cyclic"]) <= held, (entry["name"], entry["cyclic"], sorted(held))
        checked += 1
    assert checked >= 20


def test_every_reference_kind_of_the_vectors_reaches_the_graph():
    """Not vacuous: the sets with a loop have loops of several lengths, and some loops run through one panel twice (D1's shape)."""
    lengths, twice = set(), 0
    for entry in VECTORS:
        if not entry["cyclic"]:
            continue
        for cycle in build(document(entry))["cycles"]:
            lengths.add(len(cycle))
            twice += len({e.split("#")[0] for e in cycle}) < len(cycle)
    assert len(lengths) >= 3 and twice >= 1, (lengths, twice)
