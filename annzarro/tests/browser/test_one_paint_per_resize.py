"""A plot is painted once for a change of its size, also when its automatic point size changes with it.

The automatic size and opacity for the new plot area are set just before the fit (plot-make.js ``__azPreFit``). They used to be painted at
once, at the old size, and the fit painted every point again. The points handed to WebGL are counted here, for a Cell Plot and a Gene Plot
side by side. A size that changes without a resize has no fit after it and is painted at once.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser import test_agents_page as agents
from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.test_agents_page import _open, browser  # noqa: F401  (fixture)

N = 2500        # cells, and genes: enough for the automatic size to follow the plot area
CELL, GENE = "cell-plot-A", "gene-plot-B"

COUNT = """window.__points = {};
for (const type of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
    const draw = type.prototype.drawArrays;
    type.prototype.drawArrays = function (mode, first, count) {
        const tile = count > 1000 && this.canvas.closest && this.canvas.closest('.tile');
        if (tile) window.__points[tile.dataset.tileId] = (window.__points[tile.dataset.tileId] || 0) + count;
        return draw.apply(this, arguments);
    };
}"""
PLOTS = "[...document.querySelectorAll('.js-plotly-plot')]"
FITTED = f"""() => {PLOTS}.length === 2 && {PLOTS}.every((g) => g._fullLayout && (g.data || []).length && !g.closest('.tile').querySelector('.az-wait')
    && Math.abs(g._fullLayout.width - g.clientWidth) <= 1 && !g.querySelector(':scope > .plot-container').style.transform)"""
STYLES = f"() => Object.fromEntries([{json.dumps(CELL)}, {json.dumps(GENE)}].map((id) => {{ const c = window.PanelManager.getPanel(id).getConfig(); return [id, [c.pointSize, c.pointOpacity]]; }}))"
WIDTHS = f"() => {PLOTS}.map((g) => g._fullLayout.width)"


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    import anndata as ad
    import numpy as np
    import pandas as pd
    import scipy.sparse as sp
    rng = np.random.default_rng(3)
    data = ad.AnnData(X=sp.random(N, N, density=0.002, format="csr", dtype="float32", random_state=3),
                      obs=pd.DataFrame(index=[f"cell_{i}" for i in range(N)]), var=pd.DataFrame(index=[f"Gene{i}" for i in range(N)]))
    data.obsm["X_umap"], data.varm["PCs"] = rng.normal(size=(N, 2)).astype("float32"), rng.normal(size=(N, 2)).astype("float32")
    folder = tmp_path_factory.mktemp("paint")
    data.write_zarr(str(folder / "points.zarr"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(agents, "DATA_DIR", str(folder))
        for root, _ in agents._serve(tmp_path_factory.mktemp("home"), True):
            yield root, str(folder / "points.zarr")


def _path(store, automatic):
    def config(tile, kind, key):
        axis = lambda column: {"type": kind, "key": key, "column": column}  # noqa: E731
        return {"id": tile, "title": tile, "x": axis("0"), "y": axis("1"), "z": None, "color": {"type": "none"}, **({} if automatic else {"pointSize": 4, "pointOpacity": 0.7})}
    configs = {CELL: config(CELL, "obsm", "X_umap"), GENE: config(GENE, "varm", "PCs")}
    row = {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
           "children": [{"type": "tile", "id": tile, "controlsVisible": True} for tile in configs]}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [row], "controlState": {tile: True for tile in configs}, "panelConfigs": configs}}
    return f"/?dataset_path={urllib.parse.quote(store, safe='/')}#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


@pytest.fixture
def page_of(served, browser):  # noqa: F811
    root, store = served
    opened = []

    def open_page(automatic):
        mock = AgentMock()
        mock.grants = [grant("g1", datasets=[store], scopes={store: {"images": "ask", "values": False}})]

        class Counting:
            def new_context(self, **kw):
                context = browser.new_context(**kw)
                context.add_init_script(COUNT)
                return context
        context, page = _open(Counting(), root, mock, path=_path(store, automatic))
        opened.append(context)
        page.wait_for_selector("#btn-agents:not([hidden])", timeout=60000)
        page.wait_for_function(FITTED, timeout=60000)
        _still(page)
        return page
    yield open_page
    for context in opened:
        context.close()


def _still(page):
    """No plot is being fitted or painted any more: the count has stayed the same for a second."""
    page.wait_for_function("""() => { const now = JSON.stringify(window.__points); if (window.__was !== now) { window.__was = now; window.__since = performance.now(); }
        return performance.now() - window.__since > 1000; }""", timeout=30000)


def _panel(page):
    page.click("#btn-agents")


def _window(page):
    page.set_viewport_size({"width": 1100, "height": 900})


def _divider(page):
    box = page.locator(".split-handle").first.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + 60
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 250, y)
    page.mouse.up()


@pytest.mark.parametrize("automatic", [True, False], ids=["automatic size", "fixed size"])
@pytest.mark.parametrize("resize", [_panel, _window, _divider], ids=["agents panel", "window", "divider"])
def test_a_resize_paints_each_plot_once(page_of, resize, automatic):
    page = page_of(automatic)
    styles, widths = page.evaluate(STYLES), page.evaluate(WIDTHS)
    page.evaluate("() => { window.__points = {}; }")
    resize(page)
    page.wait_for_function(f"(was) => {PLOTS}.every((g, i) => g._fullLayout.width !== was[i])", arg=widths, timeout=30000)
    page.wait_for_function(FITTED, timeout=30000)
    _still(page)
    now = page.evaluate(STYLES)
    for plot in (CELL, GENE):
        assert (now[plot] != styles[plot]) == automatic, f"{plot}: the automatic style follows the plot area, a fixed one stays ({styles[plot]}, {now[plot]})"
    assert page.evaluate("() => window.__points") == {CELL: N, GENE: N}, "every point painted once"


@pytest.mark.parametrize("plot", [CELL, GENE])
def test_a_size_that_changes_without_a_resize_is_painted_at_once(page_of, plot):
    page = page_of(True)
    page.evaluate("() => { window.__points = {}; }")
    page.fill(f"#point-size-input-{plot}", "9")
    page.press(f"#point-size-input-{plot}", "Tab")
    page.wait_for_function("(plot) => window.__points[plot] > 0", arg=plot, timeout=10000)
    assert page.evaluate(STYLES)[plot][0] == pytest.approx(9, abs=0.4)
