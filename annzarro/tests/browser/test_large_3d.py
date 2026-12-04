"""Large 3D Cell Plots (design-next/large-3d-083.md): a 3D plot above ``ui.defaults.large_plot_points`` is drawn as scatter3d
traces on the Plotly fork's typed path, one colour and one size per trace, with Plotly's own pick for hover and click.

The 200-cell fixture is served with ``large_plot_points`` 100, so every plot of it is large; the 3D ceiling is the default
(100M) unless a test says otherwise. The third axis is ``obs.total_counts`` (the fixture's UMAP has two columns).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_large_plot_mode as plot_mode  # noqa: E402
from annzarro.tests.browser.test_axis_title_restore import _start  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

PID = "cell-plot-L"
TILE = f'.tile[data-tile-id="{PID}"]'
GD = f"{TILE} .js-plotly-plot"
Z = {"type": "obs", "key": "total_counts", "column": ""}
NONE = {"type": "none", "key": "", "column": "", "auto": False}
CELL_TYPE = {"type": "obs", "key": "cell_type", "column": ""}
GENE = {"type": "layer", "key": "X", "column": "GENE001"}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    proc, root = _start(tmp_path_factory.mktemp("home"), 100)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def regular_server(tmp_path_factory):
    proc, root = _start(tmp_path_factory.mktemp("home"), 1000)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page():
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "typed path" in m.text else None)
            page.errors = errors
            yield page
            assert not errors, errors
        finally:
            browser.close()


def link(root, colour=NONE, z=Z, **cfg):
    """A view link with one Cell Plot (3D unless z is None), its settings overridden by cfg."""
    url = plot_mode._link(root, colour, None)
    head, enc = url.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["layout"]["panelConfigs"][PID].update({"z": z, **cfg})
    return head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


#: the plot is drawn: a large plot with its scene (3D) or its traces (2D)
DRAWN = """(g) => { const gd = document.querySelector(g); return !!gd && !!gd.__isLarge && !!gd._fullLayout && !!gd.data
    && !!gd.data.length && (!gd._fullLayout.scene || !!gd._fullLayout.scene._scene); }"""


def open_plot(page, root, colour=NONE, z=Z, **cfg):
    """Open the plot. A plot made with no colour gets the dataset's clustering as its colour (the panel's default), so no colour
    is chosen by hand once it is drawn, as a user does."""
    page.goto(link(root, colour, z, **cfg))
    until(page, DRAWN, GD, timeout=60)
    if colour is NONE:
        page.select_option(f"{TILE} select.axis-type-select[data-axis='color']", "none")
        until(page, "(g) => { const gd = document.querySelector(g); return gd.data.filter(t => t.meta === 'az-points').length === 1; }", GD)


#: the point traces of the plot as the page holds them
POINTS = """(g) => { const gd = document.querySelector(g);
    return gd.data.filter(t => t.meta === 'az-points').map(t => ({ type: t.type, mode: t.mode, n: t.x.length,
      x: t.x.constructor.name, y: t.y.constructor.name, z: t.z && t.z.constructor.name, name: t.name,
      color: typeof t.marker.color === 'string', size: typeof t.marker.size === 'number', hoverinfo: t.hoverinfo,
      lineWidth: t.marker.line && t.marker.line.width, symbol: t.marker.symbol, text: 'text' in t, customdata: 'customdata' in t })); }"""
#: the state of the drawn plot: every trace, the fork's account of its typed path, the layout's axes
SHAPE = """(g) => { const gd = document.querySelector(g);
    return { types: [...new Set(gd.data.map(t => t.type))], last: gd.data[gd.data.length - 1].name,
      status: gd.__azLarge3d(), twoD: gd._fullLayout._has('cartesian'), scene: !!gd._fullLayout.scene,
      tag: [...gd.closest('.tile').querySelectorAll('.plot-status .ps-tag')].map(t => t.textContent.trim()) }; }"""


@pytest.mark.parametrize("colour,groups", [(NONE, 1), (CELL_TYPE, 3), (GENE, 65)], ids=["none", "obs", "gene"])
def test_a_large_3d_plot_draws_on_the_typed_path(page, server, colour, groups):
    open_plot(page, server, colour)
    points = page.evaluate(POINTS, GD)
    assert points, "no point traces"
    for t in points:
        assert (t["type"], t["mode"], t["x"], t["y"], t["z"]) == ("scatter3d", "markers", "Float32Array", "Float32Array", "Float32Array"), t
        assert t["color"] and t["size"] and t["lineWidth"] == 0 and t["symbol"] == "circle", t
        assert t["hoverinfo"] == "none", "picked, drawing no label of Plotly's"
        assert not t["text"] and not t["customdata"], "no per-point memory above the large-plot threshold"
    assert sum(t["n"] for t in points) == 200
    assert len(points) <= groups
    shape = page.evaluate(SHAPE, GD)
    assert shape["types"] == ["scatter3d"], shape
    assert shape["scene"] and not shape["twoD"], "a scene, no 2D subplot beside it"
    assert shape["status"]["blocked"] == [], shape["status"]
    assert shape["status"]["flat"] == len(points) == shape["status"]["traces"], shape["status"]
    assert shape["status"]["points"] == 200
    assert "Large plot" in shape["tag"], shape["tag"]
    assert shape["last"] == "Focused Cell", "the focused cell's trace is the last of the figure"


def test_a_large_3d_run_is_cut_so_that_every_point_can_be_picked(page, server):
    open_plot(page, server)
    page.evaluate("""async (id) => {
        const { Config } = await import('/static/js/config.js');
        Config.DEFAULTS.LARGE_3D_TRACE_POINTS = 50;
        await window.PanelManager.getPanel(id).refreshPlot(); }""", PID)
    until(page, "(g) => { const gd = document.querySelector(g); return gd.data.filter(t => t.meta === 'az-points').length === 4; }", GD)
    points = page.evaluate(POINTS, GD)
    assert [t["n"] for t in points] == [50, 50, 50, 50]
    status = page.evaluate("(g) => document.querySelector(g).__azLarge3d()", GD)
    assert status["blocked"] == [] and status["flat"] == 4, status


def test_a_lost_webgl_context_ends_the_3d_plot_with_a_subset_and_redraw(page, server):
    open_plot(page, server)
    page.evaluate("""(g) => { const gl = document.querySelector(g)._fullLayout.scene._scene.glplot.gl;
        window.__lose = gl.getExtension('WEBGL_lose_context'); window.__lose.loseContext(); }""", GD)
    page.wait_for_selector(f"{TILE} .coverage-placeholder", timeout=15000)
    box = page.locator(f"{TILE} .coverage-placeholder")
    assert box.locator("button[data-ps-action='subset']").count() == 1
    assert box.locator("button[data-ps-action='redraw']").count() == 1
    page.evaluate("() => window.__lose.restoreContext()")
    page.wait_for_function("""(t) => /graphics context is back/.test(document.querySelector(t + ' .coverage-placeholder')?.textContent || '')""",
                           arg=TILE, timeout=15000)
    page.click(f"{TILE} .coverage-placeholder button[data-ps-action='redraw']")
    until(page, DRAWN, GD, timeout=60)
    assert page.locator(f"{TILE} .coverage-placeholder").count() == 0
    # the scene's own frame, already queued when its context was lost, reads a GL context that is gone: the fork's, not a draw of ours
    page.errors[:] = [e for e in page.errors if "reading 'gl'" not in e and e != "e"]


def test_the_regular_band_is_untouched_and_nothing_above_it_carries_names(page, regular_server, server):
    # 200 cells under a threshold of 1000: the regular path, with per-point names, in 3D
    page.goto(link(regular_server, CELL_TYPE))
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && !!gd._fullLayout.scene && gd.data.length > 0; }", GD,
          timeout=60)
    shape = page.evaluate("""(g) => { const gd = document.querySelector(g);
        return { large: !!gd.__isLarge, named: gd.data.some(t => t.text || t.customdata),
                 tag: [...gd.closest('.tile').querySelectorAll('.plot-status .ps-tag')].map(t => t.textContent.trim()) }; }""", GD)
    assert not shape["large"] and shape["named"] and "Large plot" not in shape["tag"], shape
    # above the threshold no trace of a Cell Plot, 2D or 3D, carries text or customdata (the names are asked for when needed)
    for z in (Z, None):
        page.goto("about:blank")
        open_plot(page, server, CELL_TYPE, z=z)
        carry = page.evaluate("(g) => document.querySelector(g).data.filter(t => 'text' in t || 'customdata' in t).map(t => t.name)", GD)
        assert carry == [], (z, carry)
