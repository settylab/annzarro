"""Review round 9 (export-full at bcc54a16b): the R8-G1 fix (groups.py ``_value_factor_dropped``, export.py ``_unreadable_value_factor``).

The page (count-plot-model.js normalizeValue -> normalizeInput -> cell-grouping.js normalizeSource) keeps a top_level value exactly when its factor's
source is an object with a non-empty text ``type`` and a non-empty text ``key``; any type, a panel reference too. It then sends x, y and the factor
(planGrid), else x, y (and the split on hist2d). A ``test_finding_*`` failure is a finding.
"""
import numpy as np
import pytest

from annzarro.agent.plotspec.adapters import groups as G
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_review6_export_grids import (  # noqa: F401  (fixtures)
    BX, BY, DS, grid, path, same, script)
from annzarro.tests.agent.plotspec.test_review8_export_grids import page

S = C.source
SPLIT = S("with_na")                  # 3 levels and missing values: a grid of x, y and split differs from one of x, y and t8
GROUPING = {"id": "cell-grouping-g", "version": 1, "partitionings": [{"source": C.obs("t8")}]}
AXES = {"hist2d": ([BX, BY], "2d"), "heatmap": ([S("t12"), S("t9")], "categorical")}


def count(mode, source):
    (x, y), _ = AXES[mode]
    return {"id": "cell-count-a", "version": 1, "mode": mode, "x": x, "y": y, "split": SPLIT, "value": {"kind": "top_level", "factor": {"source": source}}}


GROUP_SOURCE = {"type": "cell-group", "key": "cell-grouping-g"}


# --- B1: a factor that names another panel is kept by the page ---------------------------------------------------------------------------------

@pytest.mark.parametrize("source", [GROUP_SOURCE, {"type": "table", "key": "cell-table-a"}, {"type": "gene-score", "key": "gene-signature-a"}],
                         ids=["cell-group", "table", "gene-score"])
@pytest.mark.parametrize("mode", sorted(AXES))
def test_the_page_keeps_a_top_level_value_whose_factor_names_a_panel(mode, source):
    raw = {k: v for k, v in count(mode, source).items() if k != "id"}
    answer = page([raw])[0]
    assert answer["state"] == "ready" and answer["inputs"] == ["x", "y", "factor"], answer
    assert answer["value"]["factor"]["source"] == source


@pytest.mark.parametrize("mode", sorted(AXES))
def test_finding_a_grouping_factor_is_not_read_as_dropped(mode):
    spec = build(C.panel_set("rv9", {"cell-grouping-g": GROUPING, "cell-count-a": count(mode, GROUP_SOURCE)}, None), dataset=DS)
    counts = spec["nodes"]["cell-count-a#counts"]
    aspects = [str(spec["nodes"][n].get("aspect", "")) for n in counts["inputs"]]
    assert "factor:value" in aspects
    assert not G._value_factor_dropped({"aspects": aspects, "node": counts, "spec": spec})


@needs_run
@pytest.mark.parametrize("mode", sorted(AXES))
def test_finding_a_grouping_factor_counts_the_pages_x_y_and_factor(mode, script, path):
    """The grouping is the t8 column, so the page's grid is the product's grid of x, y and t8 (round 8 printed exactly this)."""
    xy, wire = AXES[mode]
    numbers, done = script({"cell-grouping-g": GROUPING, "cell-count-a": count(mode, GROUP_SOURCE)})
    same(numbers.get("cell-count-a#counts"), grid(path, wire, xy + [S("t8")]), done)


# --- G1b: a factor with a text key and an empty type is dropped by the page: counts, not null ---------------------------------------------------

def test_the_page_drops_a_factor_with_an_empty_type():
    raw = {k: v for k, v in count("hist2d", {"type": "", "key": "t8"}).items() if k != "id"}
    answer = page([raw])[0]
    assert answer["value"] is None and answer["inputs"] == ["x", "y", "split"], answer


@needs_run
@pytest.mark.parametrize("mode", sorted(AXES))
def test_finding_a_factor_with_an_empty_type_counts_what_the_page_sends(mode, script, path):
    xy, wire = AXES[mode]
    numbers, done = script({"cell-count-a": count(mode, {"type": "", "key": "t8"})})
    sent = xy + ([SPLIT] if mode == "hist2d" else [])
    same(numbers.get("cell-count-a#counts"), grid(path, wire, sent), done)
