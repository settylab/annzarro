"""The Python ``dormant_of`` gives what the page gives (annzarro/tests/data/filter_intent_vectors.json, written by
annzarro/tests/js/filter-intent-vectors.test.mjs from static/js/utils/subset-carry.js ``dormantOf``)."""
import json
from pathlib import Path

import pytest

from annzarro.agent import filter_intent as F

VECTORS = json.loads((Path(__file__).resolve().parents[1] / "data" / "filter_intent_vectors.json").read_text())


@pytest.mark.parametrize("case", VECTORS, ids=[v["name"] for v in VECTORS])
def test_dormant_parts_match_the_page(case):
    columns, levels = set(case["columns"]), case["levels"]
    got = F.dormant_of(case.get("where"), lambda col: col in columns,
                       lambda col: set(levels[col]) if isinstance(levels.get(col), list) else None)
    assert got == case["dormant"]


@pytest.mark.parametrize("value,text", [(1, "1"), (1.0, "1"), (1.5, "1.5"), (True, "true"), (False, "false"), (None, "null"),
                                         ("a", "a"), (1e-7, "1e-7"), (1e-5, "0.00001"), (-1.25e-6, "-0.00000125"), (0.0001, "0.0001"), (1e22, "1e+22"), (-0.0, "0"), ([1, None, "x"], "1,,x")])
def test_js_string(value, text):
    assert F.js_string(value) == text


def _as_floats(node):
    """The same document with every whole number written as a float (JSON.stringify writes 1.0 as 1, so the shared file holds only integers)."""
    if isinstance(node, bool):
        return node
    if isinstance(node, int):
        return float(node)
    if isinstance(node, list):
        return [_as_floats(n) for n in node]
    if isinstance(node, dict):
        return {k: _as_floats(v) for k, v in node.items()}
    return node


@pytest.mark.parametrize("case", VECTORS, ids=[v["name"] for v in VECTORS])
def test_a_whole_number_read_as_a_float_is_the_same_value_as_the_page_reads_it(case):
    """Review M1-fim1 L3: JS has one number type, so 1.0 and 1 are one value; Python reads a set file's `1.0` as a float and must agree."""
    columns, levels = set(case["columns"]), case["levels"]
    got = F.dormant_of(_as_floats(case.get("where")), lambda col: col in columns,
                       lambda col: set(levels[col]) if isinstance(levels.get(col), list) else None)
    assert got == _as_floats(case["dormant"])


MATCH = json.loads((Path(__file__).resolve().parents[1] / "data" / "subset_match_vectors.json").read_text())


@pytest.mark.parametrize("case", MATCH, ids=[v["name"] for v in MATCH])
def test_same_subset_matches_the_page(case):
    """The page's `sameSubset` and `filter_intent.same_subset` agree on every vector (written by filter-intent-vectors.test.mjs)."""
    assert F.same_subset(case.get("requested"), case["applied"]) is case["same"]


@pytest.mark.parametrize("case", [v for v in MATCH if isinstance(v["applied"], dict)], ids=lambda v: v["name"])
def test_the_pages_canonical_form_is_the_servers(case):
    """`applied` in the vectors is the page's canonical form; the server's parse_spec(...).canonical() must leave it as it is."""
    from annzarro.core.subset import parse_spec
    assert parse_spec(case["applied"]).canonical() == case["applied"]


def test_a_whole_number_too_large_for_a_double_is_infinity_as_in_the_page():
    from annzarro.agent.filter_intent import js_string
    assert (js_string(10 ** 400), js_string(-10 ** 400)) == ("Infinity", "-Infinity")
