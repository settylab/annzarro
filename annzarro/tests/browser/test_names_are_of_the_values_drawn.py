"""Whatever is changed, canceled or still being read: the values a plot draws belong to what its axis, its color bar and its hover label name.
The values are held against the store itself, gene by gene. Both plots; a load of the whole plot and one of a single part, held at the server;
with a Cancel and without one; after it another color map, Hide NaN, or nothing.
"""
import base64
import json
import urllib.parse

import anndata
import numpy as np
import pytest

from annzarro.tests.browser.loading_helpers import hold, start_server
from annzarro.tests.browser.test_image_and_its_recipe import _press, _quiet
from annzarro.tests.integration.test_export_headless import split_recipe
from annzarro.tests.ui_helpers import wait_until_settled
from annzarro.tests.browser.waits import _wait

playwright = pytest.importorskip("playwright.sync_api")

CELLS, GENES = "cell-plot-A", "gene-plot-A"
X, Y = ({"type": "obsm", "key": "X_umap", "column": c} for c in "01")
COUNTS, HOVER = {"type": "obs", "key": "total_counts", "column": ""}, [{"type": "obs", "key": "leiden"}]


def layer(name):
    return {"type": "layer", "key": "X", "column": name}


LOOK = {"autoPointSize": False, "pointSize": 4, "autoPointOpacity": False, "pointOpacity": 1}
PLOTS = {CELLS: {"x": X, "y": Y, "z": None, "color": layer("GENE000"), **LOOK},
         GENES: {"x": layer("cell_0000"), "y": layer("cell_0001"), "z": None, "color": layer("cell_0002"), **LOOK}}
STEPS = {"map": "#reverse-colormap-", "hide": "#hide-nan-", "nothing": None}

DRAWN = """(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), traces = (gd && gd.data) || [];
    const t = traces.find((one) => one.customdata && one.x && one.x.length && one.marker && Array.isArray(Array.from(one.marker.color || []))
        && typeof one.marker.color !== 'string'), text = (v) => String((v && v.title && v.title.text) || '');
    return t ? { ids: Array.from(t.customdata), x: Array.from(t.x), color: Array.from(t.marker.color), axis: text(gd.layout.xaxis), bar: text(t.marker.colorbar),
        hover: String(t.hovertemplate).split('<br>') } : null; }"""
CANCEL = """(id) => { const tile = document.querySelector(`.tile[data-tile-id='${id}']`), seen = (e) => !!e && e.getClientRects().length > 0;
    const button = [...tile.querySelectorAll('button')].find((e) => e.textContent.trim() === 'Cancel' && seen(e)), tag = tile.querySelector('.ps-tag[data-tag="wait"]');
    if (button) { window.__tagged = false; button.click(); return true; }
    if (seen(tag) && !window.__tagged) { window.__tagged = true; tag.click(); }
    return false; }"""
FRAMES = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 0))))"
WHOLE = "([id, change]) => { const p = window.PanelManager.getPanel(id); p.updateConfig(change); p.refreshPlot(); }"
PARTS = """async ([id, change]) => { const { requestUpdate } = await import('/static/js/panels/plot-utilities/request-update.js');
    window.PanelManager.getPanel(id).updateConfig(change);
    requestUpdate(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), Object.keys(change)); }"""


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, data, anndata.read_zarr(data / "fixture_small.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture(params=["chromium", "webkit"])
def page(request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        yield browser.new_page(viewport={"width": 1400, "height": 900})
        browser.close()


def _open(page, server, plot):
    root, data, _ = server
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": plot, "controlsVisible": True}], "controlState": {plot: True},
              "panelConfigs": {plot: {"id": plot, **PLOTS[plot]}}}
    view = base64.urlsafe_b64encode(json.dumps({"v": 1, "layout": layout}).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(data / 'fixture_small.zarr'), safe='/')}#view={view}")
    _wait(page, lambda: page.evaluate(DRAWN, plot) is not None, "the plot is drawn", 60)
    wait_until_settled(page)


def _named(store, plot, ids):
    """Every source of the store by its name in the plot: its values for these points."""
    table = np.asarray(store.X.todense() if hasattr(store.X, "todense") else store.X, dtype=float)
    points, sources, table = (store.obs_names, store.var_names, table) if plot == CELLS else (store.var_names, store.obs_names, table.T)
    at = points.get_indexer(ids)
    assert (at >= 0).all(), "every point is one of the dataset"
    named = {str(name): table[at, i] for i, name in enumerate(sources)}
    if plot == CELLS:
        named |= {f"X_umap.{i}": store.obsm["X_umap"][at, i] for i in range(2)}
        named["total_counts"] = store.obs["total_counts"].to_numpy(dtype=float)[at]
    return named


def _agrees(page, server, plot, when):
    """The points' x and color are the values of what the axis, the bar and the hover label name. Returns the two names."""
    drawn = page.evaluate(DRAWN, plot)
    assert drawn, f"{when}: points with values are drawn"
    named = _named(server[2], plot, drawn["ids"])
    said = []
    for what, title, hover in (("x", drawn["axis"], drawn["hover"][1]), ("color", drawn["bar"], drawn["hover"][3])):
        values = np.array([np.nan if v is None else float(v) for v in drawn[what]])
        whose = [name for name, own in named.items() if np.allclose(own, values, rtol=1e-4, atol=1e-3, equal_nan=True)]
        assert len(whose) == 1, f"{when}: the points' {what} are the values of one source: {whose}"
        assert title.endswith(whose[0]), f"{when}: the points' {what} are the values of {whose[0]}, the title says {title!r}"
        assert whose[0] in hover, f"{when}: the points' {what} are the values of {whose[0]}, the hover label says {hover!r}"
        said.append(whose[0])
    return said


def _saved(page, plot):
    """The picture of a plot's SVG and its recipe. None in a Firefox without graphics (WebGL), whose page refuses the file and says so."""
    if page.context.browser.browser_type.name == "firefox" and not page.evaluate("() => !!document.createElement('canvas').getContext('webgl')"):
        _press(page, plot, "svg", "full")
        page.wait_for_function("() => document.body.textContent.includes('This browser draws no points now: graphics (WebGL) are off for this page.')", timeout=30000)
        page.keyboard.press("Escape")
        print("NO WEBGL HERE: the file is refused, and the page says so")
        return None
    return split_recipe(_quiet(page, plot, "svg"), "svg")


def _in_the_file(page, plot, said):
    """A file saved now names, in its picture and in its recipe, what is drawn."""
    file = _saved(page, plot)
    if file is None:
        return
    picture, recipe = file
    config = recipe["panel_set"]["view"]["layout"]["panelConfigs"][plot]
    for role, name in zip(("x", "color"), said):
        source = config[role]
        assert name in (source["column"], source["key"], f"{source['key']}.{source['column']}"), f"the recipe's {role} is {source}, drawn is {name}"
        assert name.split(".")[0] in str(picture), f"the picture names {name}"


def _step(page, plot, step):
    if STEPS[step]:
        page.locator(STEPS[step] + plot).evaluate("(e) => e.click()")


CASES = {   # the plot, what is held, how it is loaded, the change, what is drawn if nobody cancels
    "a gene is in, the hover text is read": (CELLS, "leiden", WHOLE, {"color": layer("GENE005"), "hoverInfo": HOVER}, ["X_umap.0", "GENE005"]),
    "an axis is in, the hover text is read": (CELLS, "leiden", WHOLE, {"x": COUNTS, "hoverInfo": HOVER}, ["total_counts", "GENE000"]),
    "a hover text alone": (CELLS, "leiden", WHOLE, {"hoverInfo": HOVER}, ["X_umap.0", "GENE000"]),
    "two cells of a Gene Plot are in, the hover text is read": (GENES, "/data/var", WHOLE, {"x": layer("cell_0007"), "color": layer("cell_0005"),
                                                                                             "hoverInfo": [{"type": "var", "key": "highly_variable"}]}, ["cell_0007", "cell_0005"]),
    "a gene is in, the axis of the same step is read": (CELLS, "total_counts", PARTS, {"x": COUNTS, "color": layer("GENE005")}, ["total_counts", "GENE005"]),
}


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("end", ["canceled", "not canceled"])
@pytest.mark.parametrize("case", CASES)
def test_values_and_names_are_of_one_source(page, server, case, end, step):
    plot, key, how, change, due = CASES[case]
    _open(page, server, plot)
    asked, came = [], []
    page.on("request", lambda request: asked.append(request.url) if key in request.url or key in (request.post_data or "") else None)
    page.on("requestfinished", lambda request: came.append(request.url) if "/data/" in request.url and key not in request.url else None)
    release = hold(page, (key,))
    try:
        page.evaluate(how, [plot, change])
        _wait(page, lambda: asked, "the case: the last part is asked for, and held", 20)
        if "hoverInfo" not in change or len(change) > 1:
            _wait(page, lambda: came, "the case: the other parts have come", 20)
        page.evaluate(FRAMES)
        if end == "canceled":
            page.wait_for_function(CANCEL, arg=plot, timeout=15000)
            release()
            wait_until_settled(page)
            _agrees(page, server, plot, "canceled")
        _step(page, plot, step)
        page.evaluate(FRAMES)
        _agrees(page, server, plot, f"{end}, then {step}")
    finally:
        release()
    wait_until_settled(page)
    said = _agrees(page, server, plot, "at rest")
    if end == "not canceled":
        assert said == due
    if how is WHOLE and (end, step) != ("canceled", "nothing"):
        _in_the_file(page, plot, said)


OTHER_AXIS = """([id, axis]) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), L = gd.layout;
    const t = gd.data.find((one) => one.customdata && one[axis] && one[axis].length), named = L.scene && t.type === 'scatter3d' ? L.scene[`${axis}axis`] : L[`${axis}axis`];
    return { kind: t.type, ids: Array.from(t.customdata), values: Array.from(t[axis]), title: String((named.title && named.title.text) || ''), color: JSON.stringify([t.marker.colorscale, !!t.marker.reversescale]) }; }"""


@pytest.mark.parametrize("axis, view", [("y", {}), ("z", {"z": Y})], ids=["y", "z in space"])
def test_the_other_axes_name_what_they_draw_after_a_cancel(page, server, axis, view):
    """Another y, or another z of a plot in space, is chosen and canceled; then the color map is turned round."""
    _open(page, server, CELLS)
    if view:
        page.evaluate(WHOLE, [CELLS, view])
        wait_until_settled(page)
    before = page.evaluate(OTHER_AXIS, [CELLS, axis])
    assert before["title"].endswith("X_umap.1") and (before["kind"] == "scatter3d") == bool(view), before["title"]
    asked = []
    page.on("request", lambda request: asked.append(1) if "total_counts" in request.url or "total_counts" in (request.post_data or "") else None)
    release = hold(page, ("total_counts",))
    try:
        page.evaluate(PARTS, [CELLS, {axis: COUNTS}])
        _wait(page, lambda: asked, "the case: the new values are asked for, and held", 20)
        page.wait_for_function(CANCEL, arg=CELLS, timeout=15000)
    finally:
        release()
    wait_until_settled(page)
    for step in ("nothing", "map"):
        _step(page, CELLS, step)
        page.evaluate(FRAMES)
        wait_until_settled(page)
        now = page.evaluate(OTHER_AXIS, [CELLS, axis])
        assert (now["color"] != before["color"]) == (step == "map"), "the case: the map is turned round, and drawn"
        own = [name for name, values in _named(server[2], CELLS, now["ids"]).items() if np.allclose(values, np.array(now["values"], dtype=float), rtol=1e-4, atol=1e-3, equal_nan=True)]
        assert len(own) == 1 and now["title"].endswith(own[0]), f"after {step}: the points' {axis} are the values of {own}, the title says {now['title']!r}"
