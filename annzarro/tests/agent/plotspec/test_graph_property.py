"""Test 4's property test (design-0100-plot-spec.md section 7): the element graph the builder gives is acyclic exactly when the page's ``findCycle``
finds nothing, over the vectors lane 5 wrote from the page's own functions (``annzarro/tests/data/reference_cycle_vectors.json``).

One set of vectors is out of reach and counted: a table that names a ``tableFilter``. The page reads that key (``panel-references.js``
``tableReferences``) and the descriptors of the two tables do not declare it (``annzarro panel-sets check`` calls it an unknown key), so the builder,
which reads the descriptors, has no edge for it. Those vectors are held to one side of the property only: a loop the builder finds, the page finds.
"""
import json
from pathlib import Path

import pytest

from annzarro.agent.plotspec.build import build

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "data" / "reference_cycle_vectors.json").read_text())
UNDECLARED_LOOPS = 11          # vectors the page calls cyclic through a table's undeclared ``tableFilter`` (counted on 2026-12-16)


def document(entry):
    configs = {p["id"]: {"id": p["id"], **p["config"]} for p in entry["panels"]}
    return {"name": entry["name"], "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": k} for k in configs], "controlState": {},
                                                                "panelConfigs": configs}}}


def table_filter(entry):
    return any("tableFilter" in p["config"] and p["type"].endswith("table") for p in entry["panels"])


def verdict(entry):
    return bool(build(document(entry), site={"subset_threshold": 1, "subset_size": 1})["cycles"])


def test_the_vectors_are_the_ones_lane_5_wrote():
    assert len(VECTORS) >= 200 and sum(1 for e in VECTORS if e["cyclic"]) * 5 >= len(VECTORS)
    assert sum(1 for e in VECTORS if not table_filter(e)) >= 60


def test_the_element_graph_is_cyclic_exactly_when_the_page_finds_a_loop():
    missed, invented = [], []
    for entry in VECTORS:
        found, page = verdict(entry), bool(entry["cyclic"])
        if found and not page:
            invented.append(entry["name"])
        if page and not found:
            missed.append(entry)
    assert invented == []
    assert all(table_filter(e) for e in missed), [e["name"] for e in missed if not table_filter(e)]
    assert len(missed) == UNDECLARED_LOOPS


@pytest.mark.parametrize("name", ["D1: a table shows a grouping made from its rows", "D1 filtered on that column"])
def test_the_two_fixed_chains_of_section_5(name):
    entry = next(e for e in VECTORS if e["name"] == name)
    assert verdict(entry) == bool(entry["cyclic"])


def test_a_panel_the_page_calls_cyclic_has_an_element_that_is_not_ok():
    checked = 0
    for entry in VECTORS:
        if not entry["cyclic"] or table_filter(entry):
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
        if not entry["cyclic"] or table_filter(entry):
            continue
        for cycle in build(document(entry))["cycles"]:
            lengths.add(len(cycle))
            twice += len({e.split("#")[0] for e in cycle}) < len(cycle)
    assert len(lengths) >= 3 and twice >= 1, (lengths, twice)
