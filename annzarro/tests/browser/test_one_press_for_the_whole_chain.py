"""One press of Update is enough, whatever lies between the edit and the plot (static/js/utils/update-press.js), and the press is always offered.

An edit of a Cell Table waits for Update, because it takes long or because nobody could say how long. It reaches some plots through
another table, which is filtered by the first grouping and is itself what a second grouping is made of, and it reaches a Gene Plot through
the mean of a group. All numbers are compared with those that numpy finds in the same store.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import anndata
import numpy as np
import pytest

from annzarro.tests.browser.test_dark_theme import browser, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_headless_work_under_way import BARS, GROUPING, TABLE
from annzarro.tests.browser.test_memory_guard import STORE
from annzarro.tests.browser.test_panel_says_previous_numbers import (  # noqa: F401  (opened: a fixture)
    FILTER, IN_TABLE, MORE, SAYS, SILENT, VENN, opened)

SECOND, OVER, OF_OVER, GENES = "cell-table-u", "cell-grouping-o", "cell-count-o", "gene-plot-g"
DATA = anndata.read_zarr(STORE)


def _stat(stat):
    return {"type": "group-stat", "key": IN_TABLE, "column": '["@in"]', "stat": stat, "layer": "X", "groupWas": ["in Cell Table"]}


PANELS = {
    IN_TABLE: {**MORE[IN_TABLE], "title": "First"},
    SECOND: {"id": SECOND, "title": "Second", "columns": [{"type": "cell-group", "key": IN_TABLE, "column": ""}], "searchBuilderEnabled": True,
             "searchBuilderConfig": {"logic": "AND", "criteria": [{"condition": "starts", "data": "First", "origData": f"cell-group_{IN_TABLE}_main",
                                                                   "type": "string", "value": ["not in"]}]}},
    OVER: {"id": OVER, "title": "Over", "version": 1, "partitionings": [{"source": {"type": "table", "key": SECOND}}, {"source": {"type": "obs", "key": "cell_type"}}]},
    OF_OVER: {"id": OF_OVER, "version": 1, "mode": "bar", "x": {"source": {"type": "cell-group", "key": OVER}}},
    GENES: {"id": GENES, "title": "Genes", "x": _stat("mean"), "y": _stat("fraction_of_cells"), "z": None, "color": {"type": "none", "key": "", "column": ""}},
}
MEANS = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const t = gd.data.find((d) => d.x && d.x.length === N); return t ? [...t.x] : []; }""".replace("N", str(DATA.n_vars))
#: the panels that still offer Update. The fixture's grouping of the same table is beside the chain, not in it: it keeps its own button
UPDATES = "() => [...document.querySelectorAll('[data-ps-action=\"score-update\"], .cgrp-action[data-action=\"update\"], .present-line button')].filter((b) => b.offsetParent).map((b) => b.closest('.tile').dataset.tileId).filter((id) => id !== 'BESIDE')".replace("BESIDE", GROUPING)
GROUPING_UPDATE = '.tile[data-tile-id="{}"] .cgrp-action[data-action="update"]'


def _counts(kept):
    """The second table keeps what the first does not."""
    kinds, n = np.unique(DATA.obs["cell_type"].astype(str), return_counts=True)
    return {f"{'not in' if k == kept else 'in'} Second | {k}": int(c) for k, c in zip(kinds, n)}


def _gene_means(kept):
    x = DATA.X.toarray() if hasattr(DATA.X, "toarray") else np.asarray(DATA.X)
    return x[(DATA.obs["cell_type"].astype(str) == kept).to_numpy()].mean(axis=0)


def _bars(page, plot):
    return {k: n for k, n in page.evaluate(BARS, plot).items() if n}


@pytest.mark.parametrize("pressed", ["the first grouping", "the plot"])
@pytest.mark.parametrize("estimates", ["long", "never"])
def test_one_press_goes_through_a_table_to_the_grouping_made_of_it(opened, monkeypatch, estimates, pressed):  # noqa: F811
    for name, config in PANELS.items():
        monkeypatch.setitem(MORE, name, config)
    page, answers = opened(OF_OVER, tables=[IN_TABLE, SECOND, OVER])
    same = f"([id, right]) => {{ const got = Object.entries(({BARS})(id)).filter(([, n]) => n); return got.length === Object.keys(right).length && got.every(([k, n]) => right[k] === n); }}"
    page.wait_for_function(same, arg=[OF_OVER, _counts("Kupffer")], timeout=30000)
    answers.mode = estimates
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    button = GROUPING_UPDATE.format(IN_TABLE) if pressed == "the first grouping" else f'.tile[data-tile-id="{OF_OVER}"] .score-notice [data-ps-action="score-update"]'
    page.wait_for_selector(button, timeout=30000)
    assert _bars(page, OF_OVER) == _counts("Kupffer"), "the edit waits"
    answers.mode = "long"          # the server answers again: the press asks anew, and what it changes further down takes long too
    page.click(button)
    page.wait_for_function(same, arg=[OF_OVER, _counts("Endothelial")], timeout=30000)
    page.wait_for_function(SILENT, arg=[OF_OVER], timeout=30000)


@pytest.mark.parametrize("estimates", ["long", "never"])
def test_one_press_on_a_gene_plot_updates_the_group_whose_mean_it_shows(opened, monkeypatch, estimates):  # noqa: F811
    monkeypatch.setitem(MORE, GENES, PANELS[GENES])
    page, answers = opened(GENES, tables=[IN_TABLE])
    same = f"([id, right]) => {{ const got = ({MEANS})(id); return got.length === right.length && got.every((v, i) => Math.abs(v - right[i]) < 1e-3); }}"
    page.wait_for_function(same, arg=[GENES, _gene_means("Kupffer").tolist()], timeout=30000)
    answers.mode = estimates
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function(f"(id) => ({SAYS})(id).update", arg=GENES, timeout=30000)
    answers.mode = "long"
    page.click(f'.tile[data-tile-id="{GENES}"] .score-notice [data-ps-action="score-update"]')
    page.wait_for_function(same, arg=[GENES, _gene_means("Endothelial").tolist()], timeout=30000)
    page.wait_for_function(f"() => ({UPDATES})().length === 0", timeout=15000)


def test_a_venn_whose_check_never_ends_offers_the_press_itself(opened):  # noqa: F811
    page, answers = opened(VENN)
    answers.mode = "never"
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function(f"(id) => ({SAYS})(id).update", arg=VENN, timeout=30000)
    answers.mode = "long"
    page.click(f'.tile[data-tile-id="{VENN}"] .score-notice [data-ps-action="score-update"]')
    page.wait_for_function(SILENT, arg=[VENN], timeout=30000)
    page.wait_for_function(f"() => ({UPDATES})().length === 0", timeout=15000)
    # the two sets are now the same 79 cells, and nothing lies outside their overlap
    text = page.locator(f'.tile[data-tile-id="{VENN}"] .js-plotly-plot').text_content()
    assert "79" in text and "66" not in text, text
