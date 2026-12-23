"""A subset that holds no cell is a correct answer, and every panel says so: "0 of 1,200 cells shown", not that the dataset has no cell
names, and never a 0 for a statistic no cell was in."""
import base64
import json

import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_gene_plot_group_stat import (  # noqa: E402,F401  (fixtures and helpers)
    DATA, G, GA, _grouping, _plot, _stat, _url, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

N = len(DATA.obs)
EMPTY = {"n": 40, "seed": 0, "where": [{"col": "cell_type", "op": "in", "values": ["NOPE"]}]}
CELLS = f"0 of {N:,} cells shown"
OUTSIDE = f"{N:,} not in the cell subset"
P, T, TABLE, GSA, SIG = "cell-plot-S", "cell-table-S", "gene-table-S", "gene-set-S", "gene-signature-S"
DOT, VIOLIN = "cell-gene-D", "cell-gene-V"


def _tile(panel):
    return f".tile[data-tile-id='{panel}']"


def _configs():
    obs = {"type": "obs", "key": "cell_type", "column": ""}
    x = {"type": "obsm", "key": "X_umap", "column": "0"}

    def cell_gene(pid, mode):
        return {"id": pid, "title": pid, "version": 1, "mode": mode, "cellAxis": {"type": "cell-group", "key": GA},
                "sections": [{"source": SIG, "rows": "genes"}], "color": {"stat": "mean", "layer": "logged"},
                "size": {"stat": "fraction_of_cells", "layer": "logged"}}

    return {GA: _grouping(), SIG: {"id": SIG, "title": "Markers", "genes": ["GENE001", "GENE002"]},
            P: {"id": P, "x": x, "y": dict(x, column="1"), "color": obs},
            T: {"id": T, "columns": [obs]},
            DOT: cell_gene(DOT, "dots"), VIOLIN: cell_gene(VIOLIN, "violin"),
            G: _plot(x=_stat(stat="mean"), y=_stat(stat="fraction")),
            TABLE: {"id": TABLE, "title": "Genes", "columns": [_stat(stat="mean")]},
            GSA: {"id": GSA, "tableFilter": TABLE}}


def _open_empty(page, served):
    configs = _configs()
    head, enc = _url(served, list(configs), configs).split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    page.set_viewport_size({"width": 1600, "height": 3000})
    page.goto(head + "#view=" + base64.urlsafe_b64encode(json.dumps({**view, "subset": EMPTY}).encode()).decode().rstrip("="),
              wait_until="commit")


def _says(page, panel, *words):
    until(page, "([s, words]) => words.every(w => (document.querySelector(s)?.innerText || '').includes(w))", [_tile(panel), words], timeout=60)


def test_every_panel_says_that_the_subset_holds_no_cell_and_draws_again_with_cells(page, served):
    _open_empty(page, served)
    for panel in (P, T, DOT, VIOLIN):
        _says(page, panel, CELLS, OUTSIDE)
    _says(page, GA, f"0 of {N:,} cells in a group", OUTSIDE)
    # a statistic of a group with no cell has no value
    _says(page, TABLE, "no values")
    cells = page.locator(f"{_tile(TABLE)} .dataTables_scrollBody tbody tr td:last-child").all_inner_texts()
    assert cells and set(cells) == {"no values"}, cells
    _says(page, G, "no longer a group")
    # the genes are no fewer for it
    _says(page, GSA, "Run · 40 genes")
    assert page.text_content("#cell-count").strip() == f"0 of {N:,}"

    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    page.uncheck("#subset-enabled")
    page.click("#subset-apply")
    until(page, "([p, t]) => (document.querySelector(p + ' .js-plotly-plot')?.data || []).some(d => d.x && d.x.length)"
          " && document.querySelectorAll(t + ' .dataTables_scrollBody tbody tr td.entity-index').length > 1", [_tile(P), _tile(T)], timeout=60)
    for panel in (P, T):
        assert "cell subset" not in page.locator(_tile(panel)).inner_text()


def test_a_dataset_that_reports_no_cell_names_still_says_that(page, served):
    page.route("**/api/v1/data/cells?*", lambda route: route.fulfill(status=200, content_type="application/json", body='{"cells": []}'))
    configs = {k: v for k, v in _configs().items() if k in (P, T)}
    page.goto(_url(served, list(configs), configs), wait_until="commit")
    _says(page, P, "reported no cell names")
    _says(page, T, "supplied no cells names")
    for panel in (P, T):
        assert "cell subset" not in page.locator(_tile(panel)).inner_text()
