"""Large plots opened together: each gets its index of points, so each takes a click, and the page counts as finished afterwards.

The index is built in slices with a turn for the page between them (utils/point-index.js). ``HOLD`` keeps the turns back until both plots
wait for one, which is what happens by itself when two plots of many cells are drawn at nearly the same time.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import urllib.parse

import pytest

from annzarro.tests.browser.test_memory_guard import _serve

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright
else:
    playwright = pytest.importorskip("playwright.sync_api")

N = 600_000                     # an index of so many points takes several slices; the view asks for all of them, not for a sample
PLOTS = ["cell-plot-A", "cell-plot-B"]
HOLD = """window.__turns = []; const post = MessagePort.prototype.postMessage;
MessagePort.prototype.postMessage = function (message, ...rest) {
    if (!window.__turns || !new Error().stack.includes('point-index')) return post.call(this, message, ...rest);
    window.__turns.push(() => post.call(this, message, ...rest));
    if (window.__turns.length === 2) { const all = window.__turns; window.__turns = null; all.forEach((go) => go()); }
};
window.__plot = (id) => document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);"""


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    import anndata as ad
    import numpy as np
    import pandas as pd
    made = ad.AnnData(X=np.zeros((N, 1), dtype="float32"), obs=pd.DataFrame(index=[f"cell_{i}" for i in range(N)]), var=pd.DataFrame(index=["gene_0"]))
    made.obsm["X_umap"] = np.random.default_rng(1).normal(size=(N, 2)).astype("float32")
    made.obsm["X_umap"][7] = [-9, -9]       # alone in its corner: a click there has one right answer
    folder = tmp_path_factory.mktemp("together")
    made.write_zarr(str(folder / "many.zarr"))
    root, proc = _serve(tmp_path_factory, "ui:\n  defaults:\n    large_plot_points: 1000\n", str(folder))
    yield f"{root}/?dataset_path={urllib.parse.quote(str(folder / 'many.zarr'), safe='/')}#view="
    proc.terminate()
    proc.wait(10)


def _view():
    def config(tile):
        axis = lambda column: {"type": "obsm", "key": "X_umap", "column": column}  # noqa: E731
        return {"id": tile, "title": tile, "x": axis("0"), "y": axis("1"), "z": None, "color": {"type": "none"}, "pointSize": 3, "highlightFocusedCell": True}
    row = {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
           "children": [{"type": "tile", "id": tile, "controlsVisible": False} for tile in PLOTS]}
    view = {"v": 1, "subset": None, "constants": {"focusedCell": "cell_0"}, "layout": {"v": 1, "hierarchy": [row], "controlState": {tile: False for tile in PLOTS},
                                                                        "panelConfigs": {tile: config(tile) for tile in PLOTS}}}
    return base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


def test_two_large_plots_opened_together_both_take_a_click_and_can_be_saved(served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.add_init_script(HOLD)
        page.goto(served + _view())
        page.wait_for_function("(ids) => window.__turns === null && ids.every((id) => window.__plot(id) && window.__plot(id).__largeState)", arg=PLOTS, timeout=60000)
        has = "(ids) => ids.filter((id) => window.__plot(id).__largeState.index)"
        try:
            page.wait_for_function(f"(ids) => ({has})(ids).length === ids.length", arg=PLOTS, timeout=15000)
        except playwright.TimeoutError:
            pass
        waits = page.evaluate("async () => (await import('/static/js/utils/load-scope.js')).notFinal()")
        assert (page.evaluate(has, PLOTS), waits) == (PLOTS, ""), "the plots with an index, and what Export, Copy and the CSV files wait for"
        for plot in PLOTS:
            page.fill("#focused-cell", "cell_0")
            page.press("#focused-cell", "Enter")
            at = page.evaluate("""(id) => { const g = window.__plot(id), f = g._fullLayout, b = g.getBoundingClientRect();
                return [b.left + f.xaxis._offset + f.xaxis.d2p(-9), b.top + f.yaxis._offset + f.yaxis.d2p(-9)]; }""", plot)
            page.mouse.click(*at)
            page.wait_for_function("() => document.querySelector('#focused-cell').value === 'cell_7'", timeout=10000)
        browser.close()
