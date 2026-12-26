"""The Python layout normal form gives what the page gives (annzarro/tests/data/layout_form_vectors.json, written by
annzarro/tests/js/layout-form-vectors.test.mjs from static/js/utils/layout-tree.js)."""
import json
from pathlib import Path

import pytest

from annzarro.agent import layout_form as L

VECTORS = json.loads((Path(__file__).resolve().parents[1] / "data" / "layout_form_vectors.json").read_text())


def _approx(a, b):
    if isinstance(a, dict):
        assert isinstance(b, dict) and a.keys() == b.keys()
        for k in a:
            _approx(a[k], b[k])
    elif isinstance(a, list):
        assert isinstance(b, list) and len(a) == len(b)
        for x, y in zip(a, b):
            _approx(x, y)
    elif isinstance(a, float) or isinstance(b, float):
        assert a == pytest.approx(b, abs=1e-9)
    else:
        assert a == b


@pytest.mark.parametrize("case", VECTORS, ids=[v["name"] for v in VECTORS])
def test_saved_layout_and_version_match_the_page(case):
    _approx(L.saved_layout(case["hierarchy"]), case["saved"])
    assert L.view_version(case["hierarchy"]) == case["version"]


@pytest.mark.parametrize("case", VECTORS, ids=[v["name"] for v in VECTORS])
def test_saved_layout_is_idempotent_and_normal(case):
    once = L.saved_layout(case["hierarchy"])
    _approx(L.saved_layout(once), once)
    assert L.is_normal_form(once)


def test_not_normal_form_is_seen():
    by = {v["name"]: v for v in VECTORS}
    assert not L.is_normal_form(by["a split inside a split of its own direction"]["hierarchy"])
    assert not L.is_normal_form(by["a chooser in the middle"]["hierarchy"])
    assert L.is_normal_form(by["a plain pair"]["hierarchy"])
