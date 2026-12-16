"""The recipe of a score request that the evaluator makes from a stored signature (``plotspec/page_recipe.py``) is held to the page's.

``annzarro/tests/data/signature_recipe_vectors.json`` is written by ``annzarro/tests/js/signature-recipe.test.mjs`` from the page's own
``normalizeRecipe`` and ``serverRecipe``; each case here must give the same recipe, and a stored ``offered`` or ``layers`` (flagged ``refuse``) is
refused where the caller names neither the method nor the layer. A signature used as a grouping factor goes through the same function.
"""
import json
import time
from pathlib import Path

import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec import page_recipe
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluators import groups as G
from annzarro.core import get_reader
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "data" / "signature_recipe_vectors.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", [c for c in VECTORS if not c.get("refuse")], ids=lambda c: c["name"])
def test_the_recipe_is_what_the_page_sends(case):
    got = page_recipe.page_recipe(case["raw"], case.get("method"), layer=case.get("layer"))
    assert got == case["recipe"]


@pytest.mark.parametrize("case", [c for c in VECTORS if c.get("refuse")], ids=lambda c: c["name"])
def test_a_configuration_the_port_does_not_derive_is_refused(case):
    with pytest.raises(ev.Refused) as caught:
        page_recipe.page_recipe(case["raw"])
    assert caught.value.reason == "input_not_ok"


def test_the_vectors_have_a_case_for_every_cleaning_rule():
    """The table is not thinned unseen: every key the recipe cleans has a case that changes it from its default."""
    changed = {k for c in VECTORS if not c.get("refuse") for k, v in c["recipe"].items()
               if v != page_recipe.page_recipe({"genes": ["a"]})[k] and k not in ("genes",)}
    assert {"down", "input", "method", "clip", "seed", "bins", "controls", "detect_above", "down_weight"} <= changed
    assert len(VECTORS) >= 30


def test_a_mutation_that_sends_the_raw_value_is_seen(monkeypatch):
    """A cleaner that passes a stored clip as it is (the old form of this module) disagrees with the page on the clip cases."""
    real = page_recipe.page_recipe

    def raw_clip(config, *a, **k):
        return {**real(config, *a, **k), "clip": config.get("clip", 10)}
    monkeypatch.setattr(page_recipe, "page_recipe", raw_clip)
    with pytest.raises(AssertionError):
        for case in VECTORS:
            if not case.get("refuse"):
                test_the_recipe_is_what_the_page_sends(case)


# ------------------------------------------------------------------------------------------------ a signature as a grouping factor

@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return str(st.make_store(tmp_path_factory.mktemp("sigfactor") / "store.zarr"))


def factor_document(stored):
    grouping = {"id": "cell-grouping-a", "version": 1,
                "partitionings": [{"source": {"type": "gene-score", "key": "gene-signature-a"}, "binning": {"method": "equal_width", "bins": 3}}]}
    signature = {**cs.signature("gene-signature-a", cs.UP, cs.DOWN, method="mean"), **stored}
    plot = {"id": "cell-plot-z", **cs.umap(color={"type": "cell-group", "key": "cell-grouping-a"})}
    return cs.panel_set("sig-factor", {"cell-grouping-a": grouping, "gene-signature-a": signature, "cell-plot-z": plot})


def groups_of(path, stored):
    document = factor_document(stored)
    spec = build(document, dataset=nh.DATASET)
    ctx = ev.Context(spec, document, lambda: (get_reader(path), path), time.monotonic)
    ctx.rows = None
    node = spec["nodes"]["cell-grouping-a#groups"]
    step = next(s for s in node["steps"] if s["rule"].partition("@")[0] == "groups.build")
    return G.EVALUATORS["groups.build"](ctx, "cell-grouping-a#groups", node, step)


def test_a_signature_factor_with_values_the_page_would_clean_groups_as_the_cleaned_one_does(path):
    """clip 0 and seed -1 are refused by the score route as stored; the page sends the defaults, and so do the groups."""
    cleaned = groups_of(path, {"clip": 10, "seed": None})
    stored = groups_of(path, {"clip": 0, "seed": -1, "bins": 3.5, "detect_above": -1, "down_weight": "both"})
    assert stored["sizes"] == cleaned["sizes"] and stored["cells_grouped"] == cleaned["cells_grouped"] > 0


def test_a_signature_factor_is_sent_with_the_page_cleaned_recipe(path, monkeypatch):
    """The mutation of the review: the raw stored fields are sent (clip 0 reaches the score route and is refused)."""
    groups_of(path, {"clip": 0})
    monkeypatch.setattr(G, "_recipe_of", lambda config, source: {k: config[k] for k in ("genes", "down", "method", "input", "clip", "version") if k in config})
    with pytest.raises(ev.Refused):
        groups_of(path, {"clip": 0})


@pytest.mark.parametrize("stored,sent", [(2 ** 53 + 1, 2 ** 53), (2 ** 63 - 1, 2 ** 63), (7, 7), (2.0, 2), (10 ** 400, None), (-1, None), (1.5, None)])
def test_a_stored_seed_is_read_as_the_double_the_page_parses(stored, sent):
    """``JSON.parse`` holds every number as a double: 2^53 + 1 is 2^53, 2^63 - 1 is 2^63 (the route refuses it), a count past the double range is no number."""
    assert page_recipe.page_recipe({"genes": ["a"], "seed": stored})["seed"] == sent


def test_a_whole_number_past_the_double_range_is_the_default_not_an_error():
    got = page_recipe.page_recipe({"genes": ["a"], "bins": 10 ** 400, "controls": 10 ** 400, "clip": 10 ** 400, "detect_above": 10 ** 400})
    assert (got["bins"], got["controls"], got["clip"], got["detect_above"]) == (25, 50, 10, 0)


def test_a_lone_surrogate_gene_name_is_sorted_by_code_unit():
    """The page sorts it and sends it; the order is by UTF-16 code unit (a lone high surrogate sorts below U+E000, above 'a')."""
    assert page_recipe.page_recipe({"genes": ["", "\ud83d", "a"]})["genes"] == ["a", "\ud83d", ""]
