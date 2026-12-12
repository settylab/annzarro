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
                                         ("a", "a"), (1e-7, "1e-7"), (1e22, "1e+22"), (-0.0, "0"), ([1, None, "x"], "1,,x")])
def test_js_string(value, text):
    assert F.js_string(value) == text
