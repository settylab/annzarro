"""A Cell Table filtered by a score that is still computed is not a table that keeps no cell (static/js/panels/table-utilities/table-columns.js).

The answer with the score comes last, for a grouping of the table (read by a Count Plot) and for a Cell Plot that shows the table's
cells. The score column names its method, or leaves it out as a set written by hand may: the page then fills in the method, and the
filter's condition has to follow the column's new name. And the table may be scrolled out of the window: a plot on screen that
depends on it needs its score all the same. The right numbers are made here with numpy from the store.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import anndata
import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_dark_theme import browser, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_headless_api import OPEN, SETTLED, page  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_headless_work_under_way import BARS, CONFIGS, COUNT, GROUPING, NAMES, PLOT, TABLE  # noqa: E402
from annzarro.tests.browser.test_memory_guard import STORE  # noqa: E402
from annzarro.tests.browser.test_table_not_loaded_yet import DRAWN  # noqa: E402

SCORE = "gene-signature-s"


@pytest.fixture(scope="module")
def scores():
    """By the method as the column names it: (the score's genes, a limit between two cells' scores, which cells pass, every type)."""
    ad = anndata.read_zarr(STORE)
    x = ad.X.toarray() if hasattr(ad.X, "toarray") else np.asarray(ad.X)
    best = np.argsort(x.var(axis=0))[-3:]
    x = x[:, best].astype(np.float64)
    made = {"mean": x.mean(axis=1), "": ((x - x.mean(axis=0)) / x.std(axis=0)).mean(axis=1)}      # no method is the mean of z-scores
    out = {}
    for method, values in made.items():
        steps = np.unique(values)
        at = int(len(steps) * 0.6)
        limit = float((steps[at] + steps[at + 1]) / 2)
        out[method] = ([str(g) for g in ad.var_names[best]], limit, values > limit, ad.obs["cell_type"].astype(str).to_numpy())
    return out


@pytest.fixture(params=["mean", ""], ids=["method-named", "method-left-out"])
def cells(request, scores):
    return (*scores[request.param], request.param)


def _doc(cells, plot, reads, table_last=False):
    genes, limit, _, _, method = cells
    column = {"type": "gene-score", "key": SCORE, "label": "Set 1", "column": method}
    table = {**CONFIGS[TABLE], "columns": [column, {"type": "obs", "key": "cell_type", "column": ""}],
             "searchBuilderConfig": {"logic": "AND", "criteria": [{"condition": ">", "data": "Set 1", "origData": f"gene-score_{SCORE}_{method or 'main'}", "type": "num",
                                                                   "value": [repr(limit)]}]}}
    configs = {SCORE: {"id": SCORE, "title": "Set 1", "version": 1, "genes": genes, "down": [], "input": "X", "method": "mean"}, TABLE: table,
               **{i: CONFIGS[i] for i in reads}, plot["id"]: plot}
    order = sorted(configs, key=[plot["id"], *reads, SCORE, TABLE].index) if table_last else list(configs)
    return {"name": "a score on its way", "dataset": STORE, "view": {"v": 1, "subset": None, "layout": {
        "v": 1, "hierarchy": [{"type": "tile", "id": i} for i in order], "controlState": {}, "panelConfigs": configs}}}


def _drawn_after_the_score(page, doc, plot):
    """Open the document, hold the score back until everything else has come to rest, let it go, and wait for the plot."""
    held, released = [], []
    page.route("**/api/v1/data/gene_score*", lambda route: route.continue_() if released else held.append(route))
    assert page.evaluate(OPEN, [doc, {"dataset": STORE, "timeoutMs": 60000}])["status"] == "success"
    early = page.evaluate(SETTLED, [[plot], {"timeoutMs": 4000}])
    assert early["ok"] is False, f"called final while the table waits for its score: {early}"
    assert held, "the score was never asked for"
    released.append(True)
    for route in held:
        route.continue_()
    done = page.evaluate(SETTLED, [[plot], {"timeoutMs": 60000}])
    assert done["ok"] is True and done["panels"][plot]["state"] == "ready", done


def _bars(cells):
    _, _, passing, types, _ = cells
    right = {}
    for kept, name in zip(passing, types):
        label = f"{'in' if kept else 'not in'} Cell Table | {name}"
        right[label] = right.get(label, 0) + 1
    return right


def _bars_drawn(page):  # noqa: F811
    return {name: n for name, n in page.evaluate(BARS, COUNT).items() if n}


def test_a_count_plot_of_a_table_that_waited_for_its_score(page, cells):  # noqa: F811
    _drawn_after_the_score(page, _doc(cells, CONFIGS[COUNT], [GROUPING]), COUNT)
    assert _bars_drawn(page) == _bars(cells)


def test_a_cell_plot_of_the_cells_of_a_table_that_waited_for_its_score(page, cells):  # noqa: F811
    _, _, passing, types, _ = cells
    masked = {**CONFIGS[PLOT], "color": {"type": "obs", "key": "cell_type", "column": ""}, "tableFilter": TABLE, "removeNonTableEntries": True}
    _drawn_after_the_score(page, _doc(cells, masked, []), PLOT)
    right = {str(name): int((types[passing] == name).sum()) for name in np.unique(types[passing])}
    assert dict(page.evaluate(NAMES, PLOT)) == right


OUT_OF_VIEW = """(id) => { const r = document.querySelector(`.tile[data-tile-id="${id}"]`).getBoundingClientRect();
    return r.top >= window.innerHeight || r.bottom <= 0; }"""
LOOK = "async () => { const { notFinal } = await import('/static/js/utils/load-scope.js'); window.refusal = (id) => notFinal(document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)); }"      # what Export and Copy ask


def test_an_export_waits_for_the_score_of_a_table_out_of_view(page, cells):  # noqa: F811
    page.set_viewport_size({"width": 1500, "height": 420})
    _drawn_after_the_score(page, _doc(cells, CONFIGS[COUNT], [GROUPING], table_last=True), COUNT)
    assert page.evaluate(OUT_OF_VIEW, TABLE), "the test needs the table out of the window"
    assert _bars_drawn(page) == _bars(cells)


def test_a_person_with_the_table_out_of_view_saves_nothing_before_its_score_and_the_right_plot_after(browser, server, cells):  # noqa: F811
    # tall: the panels grow when the score has come, and the plot must stay in the window (one below it is not computed)
    context = browser.new_context(viewport={"width": 1500, "height": 2400})
    held, released = [], []
    try:
        page = context.new_page()
        page.route("**/api/v1/data/gene_score*", lambda route: route.continue_() if released else held.append(route))
        page.add_init_script("""document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style');
            s.textContent = '.tile[data-tile-id="%s"] { transform: translateY(5000px); }'; document.head.append(s); })""" % TABLE)
        view = _doc(cells, CONFIGS[COUNT], [GROUPING])["view"]
        half, (score, table, grouping, count) = [{"percentage": 50}] * 2, view["layout"]["hierarchy"]
        view["layout"]["hierarchy"] = [{"type": "split", "direction": "horizontal", "panes": half, "children": [
            {"type": "split", "direction": "vertical", "panes": half, "children": pair} for pair in ([score, table], [grouping, count])]}]
        view = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
        # the score that the plot on screen depends on is asked for, though nobody scrolls to the table
        with page.expect_request("**/api/v1/data/gene_score*", timeout=60000):
            page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={view}")
        page.wait_for_selector(f'.tile[data-tile-id="{TABLE}"] .az-score-held-note', state="attached", timeout=60000)
        assert page.evaluate(OUT_OF_VIEW, TABLE), "the test needs the table out of the window"
        page.evaluate(LOOK)
        assert page.evaluate("(id) => window.refusal(id)", COUNT), "a plot whose table waits for the score may not be saved"
        released.append(True)
        for route in held:
            route.continue_()
        page.wait_for_function(DRAWN, arg=COUNT, timeout=60000)
        page.wait_for_function("(id) => !window.refusal(id)", arg=COUNT, timeout=30000)
        assert page.evaluate(OUT_OF_VIEW, TABLE)
        assert _bars_drawn(page) == _bars(cells)
    finally:
        context.close()
