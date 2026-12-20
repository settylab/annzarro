"""What a layer holds decides what a Cell-Gene Plot draws, so the figure is not final before the page knows it (static/js/panels/cell-gene.js `readKinds`).

Fraction of cells cannot be computed on a layer with negative values: the dots are then of one size, and the panel says why. Whether a layer
has any is a request of its own (``/api/v1/data/matrix_kind``). Here its answer is held back, or does not come. X of the store
(tests/core/grouping_store.py) has negative values. The colours are compared with the means that numpy finds in the same data.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import urllib.parse

import numpy as np
import pytest
import scipy.sparse as sp

from annzarro.tests.browser.test_cell_gene_panel import DATA, GENES, P, S1, _plot, _sig, page, served  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_headless_api import OPEN, SETTLED

SHOWN = GENES[:3]
DOTS = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const dots = gd.data.filter((t) => t.marker && Array.isArray(t.marker.color) && t.marker.color.length > 1);
    return { sizes: [...new Set(dots.flatMap((t) => (Array.isArray(t.marker.size) ? t.marker.size : [t.marker.size])).map((s) => s.toFixed(3)))],
             colours: dots.flatMap((t) => [...t.marker.color]) }; }"""
EXPORT = "([id, wait]) => window.annzarroHeadless.exportPanel(id, {formats: ['svg'], waitMs: wait})"


def _opened(page, served):  # noqa: F811
    root, store = served
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}")
    page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
    configs = {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}],
                        color={"stat": "mean", "layer": "X"}, size={"stat": "fraction_of_cells", "layer": "X"}),
               S1: _sig(S1, "Markers", SHOWN)}
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": i} for i in configs], "controlState": {}, "panelConfigs": configs}
    doc = {"name": "a layer with negative values", "dataset": store, "view": {"v": 1, "subset": None, "layout": layout}}
    assert page.evaluate(OPEN, [doc, {"dataset": store, "timeoutMs": 60000}])["status"] == "success"


def _means(store):
    import anndata

    a = anndata.read_zarr(store)
    x = a[:, SHOWN].X
    x = np.asarray(x.toarray() if sp.issparse(x) else x, dtype=float)
    assert x.min() < 0, "the test needs a layer with negative values"
    kinds = a.obs["cell_type"]
    return sorted(float(x[(kinds == k).to_numpy(), g].mean()) for k in kinds.dropna().unique() for g in range(len(SHOWN)))


def test_the_dots_are_not_final_before_the_page_knows_what_the_layer_holds(page, served):  # noqa: F811
    held, released = [], []

    def hold(route):
        if released:
            route.continue_()
        else:
            held.append(route)

    page.route("**/api/v1/data/matrix_kind*", hold)
    _opened(page, served)
    early = page.evaluate(SETTLED, [[P], {"timeoutMs": 6000}])
    assert held, "the page never asked what the layers hold"
    assert early["ok"] is False, f"called final before the answer came: {early}"
    assert any("what the layers of a plot hold" in w["why"] for w in early["waiting"]), early
    made = page.evaluate(EXPORT, [P, 300])
    assert "svg" not in made, "saved with sizes the layer cannot give"

    released.append(True)
    for route in held:
        route.continue_()
    done = page.evaluate(SETTLED, [[P], {"timeoutMs": 60000}])
    assert done["ok"] is True and done["panels"][P]["state"] == "ready", done
    dots = page.evaluate(DOTS, P)
    assert len(dots["sizes"]) == 1, f"one size, for the layer gives no fraction: {dots['sizes']}"
    np.testing.assert_allclose(sorted(dots["colours"]), _means(served[1]), rtol=1e-4, atol=1e-5)
    made = page.evaluate(EXPORT, [P, 10000])
    assert "svg" in made and "Fraction of cells (" not in made["svg"], "no legend of sizes that mean nothing"


def test_a_layer_nobody_could_look_at_gives_no_figure_of_fractions(page, served):  # noqa: F811
    page.route("**/api/v1/data/matrix_kind*", lambda route: route.fulfill(status=500, content_type="application/json", body="{}"))
    _opened(page, served)
    done = page.evaluate(SETTLED, [[P], {"timeoutMs": 60000}])
    assert done["panels"][P]["state"] == "error", done
    assert "could not be read" in done["panels"][P]["message"], done
    assert "svg" not in page.evaluate(EXPORT, [P, 1000])
