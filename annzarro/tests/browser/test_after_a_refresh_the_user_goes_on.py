"""What the user does behind the header's Refresh of a dataset that another program has written anew: another gene, one that the file did not have before,
a turn to 3D, the other theme, another dataset and back; and a Refresh that fails. Each cell has its own values of the file as it is now.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import csv
import shutil

import anndata as ad
import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.tests.browser import test_gene_score_tables as tables
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import C as TILE, N_OBS, SCORE, UMAP_Y, _cell, _sig, _url
from annzarro.tests.browser.test_refresh_reads_the_file_again import LAYER, _cells_turned, _csv, _scores, scored  # noqa: F401  (scored: a fixture)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import start_open_dataset, wait_for_open, wait_until_settled

PLOT, X, COLOR, OTHER, NEW = "cell-plot-C", "GENE0001", "GENE0002", "GENE0005", "A_NEW_GENE"
#: of every point its cell's name, x, y, z and color; and the genes the plot is of
SHOWN = """(tile) => { const gd = document.querySelector(tile + ' .js-plotly-plot'), out = [];
    for (const t of (gd && gd.data) || []) { if (!t.customdata || !t.marker || typeof t.marker.color !== 'object') continue;
        Array.from(t.customdata, (one, i) => out.push([String(Array.isArray(one) ? one[0] : one), t.x[i], t.y[i], t.z ? t.z[i] : null, t.marker.color[i]])); }
    return out; }"""
FOCUS = "async (gene) => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedGene(gene); }"


def _refresh(page):  # noqa: F811
    with page.expect_response("**/data/genes*", timeout=30000):
        page.click("#refresh-dataset")


def _in_file(store, color, z=None):
    """Of every cell in the file, by its name: x, y, z and color."""
    x = ad.read_zarr(store)
    column = lambda gene: np.asarray(x[:, [gene]].X.todense() if hasattr(x.X, "todense") else x[:, [gene]].X).ravel()      # noqa: E731
    return {str(name): row for name, *row in zip(x.obs_names, column(X), np.asarray(x.obsm["X_umap"])[:, 1], column(z) if z else [None] * x.n_obs, column(color))}


def _is(page, due):  # noqa: F811
    seen = page.evaluate(SHOWN, TILE)
    return len(seen) == len(due) == N_OBS and all(name in due and all(a == b or (a is not None and b is not None and np.isclose(a, b, rtol=1e-4, atol=1e-4)) for a, b in zip(row, due[name])) for name, *row in seen)


def _opened(page, served, **more):  # noqa: F811
    root, store = served
    page.goto(_url(served, [PLOT], {PLOT: _cell(x={**LAYER, "column": X}, y=UMAP_Y, color={**LAYER, "locked": False, "column": COLOR}, **more)}, constants={"focusedGene": COLOR}))
    _wait(page, lambda: _is(page, _in_file(store, COLOR, more["z"]["column"] if more.get("z") else None)), "the case: the plot shows the file")
    wait_until_settled(page)
    return _in_file(store, COLOR)


def test_another_gene_is_that_of_the_file_as_it_is_now(page, scored):  # noqa: F811
    _opened(page, scored)
    _cells_turned(scored[1])
    _refresh(page)
    wait_until_settled(page)
    page.evaluate(FOCUS, OTHER)
    _wait(page, lambda: _is(page, _in_file(scored[1], OTHER)), "each cell has its values of the file")


def test_a_gene_that_only_the_new_file_has_moves_no_other(page, scored):  # noqa: F811
    """It stands first in the file, so every gene has another number than before."""
    store = scored[1]
    _opened(page, scored)
    x = ad.read_zarr(store)
    first = ad.AnnData(np.arange(1, x.n_obs + 1, dtype=np.float32)[:, None], obs=x.obs[[]], var=x.var.iloc[:1].rename(index=lambda _: NEW))
    grown = ad.concat([first, x], axis="var", merge="first")
    grown.obs, grown.obsm["X_umap"] = x.obs, x.obsm["X_umap"]
    with ad.settings.override(zarr_write_format=2):
        grown.write_zarr(f"{store}.anew")
    shutil.rmtree(store)
    shutil.move(f"{store}.anew", store)
    _refresh(page)
    _wait(page, lambda: _is(page, _in_file(store, COLOR)), "the genes shown are the same ones, by their new numbers")
    wait_until_settled(page)
    page.evaluate(FOCUS, NEW)
    _wait(page, lambda: _is(page, _in_file(store, NEW)), "and the new one is there")


def test_a_plot_in_3d_has_its_values_of_the_file_as_it_is_now(page, scored):  # noqa: F811
    _opened(page, scored, z={**LAYER, "column": OTHER})
    _cells_turned(scored[1])
    _refresh(page)
    _wait(page, lambda: _is(page, _in_file(scored[1], COLOR, OTHER)), "x, y, z and color of each cell are the file's")


def test_the_other_theme_brings_no_value_of_before(page, scored):  # noqa: F811
    _opened(page, scored)
    _cells_turned(scored[1])
    _refresh(page)
    wait_until_settled(page)
    for mode in ("dark", "light"):
        page.click(f'#theme-toggle button[data-theme-mode="{mode}"]')
        page.wait_for_function("(m) => document.documentElement.getAttribute('data-theme') === m", arg=mode)
        wait_until_settled(page)
        assert _is(page, _in_file(scored[1], COLOR)), mode


def test_another_dataset_keeps_its_own_values_and_the_first_has_its_new_ones(page, scored):  # noqa: F811
    root, store = scored
    beside = str(store).replace(".zarr", "_beside.zarr")
    assert beside != str(store)
    shutil.copytree(store, beside)
    _opened(page, scored)
    start_open_dataset(page, beside)
    wait_for_open(page, beside)
    _wait(page, lambda: _is(page, _in_file(beside, COLOR)), "the case: the other one is drawn")
    start_open_dataset(page, str(store))
    wait_for_open(page, str(store))
    wait_until_settled(page)
    _cells_turned(store)
    _refresh(page)
    _wait(page, lambda: _is(page, _in_file(store, COLOR)), "the one that was read again")
    wait_until_settled(page)
    start_open_dataset(page, beside)
    wait_for_open(page, beside)
    wait_until_settled(page)
    assert _is(page, _in_file(beside, COLOR)), "the other one is what it was"


def test_a_refresh_that_fails_is_said_and_the_next_one_puts_it_right(page, scored):  # noqa: F811
    """The names cannot be read: the picture stays whole as it was, and the page says that the dataset was not opened."""
    before = _opened(page, scored)
    _cells_turned(scored[1])
    fails = []
    page.route("**/data/genes*", lambda route: (fails.append(1), route.fulfill(status=500, body="{}")))
    page.click("#refresh-dataset")
    _wait(page, lambda: fails and "Dataset not opened" in page.inner_text("body"), "the page says it")
    wait_until_settled(page)
    assert _is(page, before), "the picture is the one of before, whole"
    page.unroute("**/data/genes*")
    page.evaluate(FOCUS, OTHER)
    wait_until_settled(page)
    _refresh(page)
    _wait(page, lambda: _is(page, _in_file(scored[1], OTHER)), "the next Refresh puts it right, for another gene as well")


PART = "B cell"


def _of_the_part(store):
    """The cells the filter lets through, by the file."""
    x = ad.read_zarr(store)
    return {str(name) for name, kind in zip(x.obs_names, x.obs["cell_type"].astype(str)) if kind == PART}


def test_other_cells_in_the_part_under_the_same_filter_have_their_own_scores(page, scored):  # noqa: F811
    """The column of the filter is written anew and nothing else: the same cells and genes in the file and as many in the part, but other ones."""
    root, store = scored
    x = ad.read_zarr(store)
    x.obs["cell_type"] = pd.Categorical([PART if i % 5 < 2 else "T cell" for i in range(x.n_obs)])
    shutil.rmtree(store)
    with ad.settings.override(zarr_write_format=2):
        x.write_zarr(store)
    before = _of_the_part(store)
    score = {**SCORE, "layer": "X"}
    page.goto(_url(scored, [PLOT, tables.TID], {PLOT: _cell(x={**score, "column": "mean"}, y=UMAP_Y, color={**score, "column": "sum"}),
                                              tables.TID: tables._table(columns=(tables.OBS, tables.SCORE_COL, tables.MEAN_COL)), tables.SIG: _sig()},
                   subset={"n": None, "seed": 0, "where": [{"col": "cell_type", "op": "in", "values": [PART]}]}))

    def right(names):
        due, seen = _scores(store), {name: (x, color) for name, x, _y, _z, color in page.evaluate(SHOWN, TILE)}
        return seen.keys() == names and all(np.allclose(seen[name], [due[name][0], due[name][1]], atol=1e-3) for name in names)
    _wait(page, lambda: right(before), "the case: the plot shows the part")
    wait_until_settled(page)
    kinds = ad.read_zarr(store).obs["cell_type"]
    ad.io.write_elem(zarr.open_group(store, mode="r+", use_consolidated=False)["obs"], "cell_type", pd.Categorical(np.roll(kinds.to_numpy(), 1), categories=kinds.cat.categories))
    now = _of_the_part(store)
    assert len(now) == len(before) and now != before, "the case: as many cells, and other ones"
    _refresh(page)
    _wait(page, lambda: right(now), "each cell of the part has its own scores in the plot")
    wait_until_settled(page)
    rows, due = list(csv.reader(_csv(page, "a table's columns")))[1:], _scores(store)
    on_screen = [row.split("\t")[0] for row in page.evaluate("() => [...document.querySelectorAll('.dataTables_scrollBody tbody tr')].map((r) => r.innerText)")]
    print("THE PART", len(before), "cells,", len(now & before), "of them as before; CSV", len(rows), "rows, on screen", len(on_screen))
    assert {row[0] for row in rows} == now and set(on_screen) <= now
    assert all(np.allclose([float(row[-2]), float(row[-1])], [due[row[0]][2], due[row[0]][0]], atol=1e-3) for row in rows), "and in the CSV"
