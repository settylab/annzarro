"""Home ("Reset axes") is the first render with no saved view, whatever put the zoom there (design: 0.9.1, the operator's rule).

Plotly's Home goes back to the ranges a graph was drawn with, so a zoom restored from a link, a panel set or Undo became the "home". Here
the zoom is restored from a link, Home is clicked, and the plot shows what it showed with no saved zoom, with the stored view cleared as a
pan updates it, so the next link holds the full view. A fixed Values Min and Max is a setting, not a view: Home keeps it. 3D: Home is the
default camera. Cell Plot (regular and large-plot mode), Cell-Gene Plot (every mode) and Count Plot.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import plane_zoom as Z  # noqa: E402
from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import test_keep_view as kv  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    GENES, P, S1, TP, _config, _drawn, _open, _plot, _sig, _url, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

server = kv.server
OBS = {"type": "obs", "key": "cell_type"}
PLOT = f"{TP} .cgene-plot"
HOME = "{plot} .modebar-btn[data-attr='zoom'][data-val='reset'], {plot} .modebar-btn[data-title='Reset axes']"
READY = "(s) => { const g = document.querySelector(s); return !!g && !!g._fullLayout && g.data.length > 0; }"


def _restore_and_home(page, served, fields, plot=PLOT):
    """Open, zoom, open a link made from the zoom, click Home: (fitted, restored, home, the stored view after Home)."""
    link = lambda c: {P: c, S1: _sig(S1, "Markers", GENES[:12])}
    _open(page, served, link(_plot(cellAxis=OBS, sections=[{"source": S1}], **fields)), open_ids=(P, S1))
    _drawn(page)
    until(page, READY, plot)
    fitted = Z.ranges(page, plot)
    Z.zoom(page, plot, P)
    conf = {"id": P, **page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", P)}
    page.goto("about:blank")
    page.goto(_url(served, [P, S1], link(conf)))
    page.wait_for_selector(f"{TP} .cgene-panel[data-state]", timeout=30000)
    _drawn(page)
    until(page, READY, plot)
    restored = Z.ranges(page, plot)
    page.hover(plot)
    page.click(HOME.format(plot=plot))
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().viewport2D", P)
    return fitted, restored, Z.ranges(page, plot), page.evaluate(Z.SAVED, P)


MODES = [("dots", {}), ("heatmap", {"mode": "heatmap"}), ("box", {"mode": "box", "boxes": "gene_groups"}),
         ("violin", {"mode": "violin", "boxes": "gene_groups"}), ("swarm", {"mode": "swarm", "boxes": "gene_groups"}),
         ("box swapped", {"mode": "box", "boxes": "gene_groups", "swap": True})]


@pytest.mark.parametrize("name,fields", MODES, ids=[m[0] for m in MODES])
def test_cell_gene_home_after_a_restored_zoom_shows_all_the_data(page, served, name, fields):
    fitted, restored, home, saved = _restore_and_home(page, served, fields)
    assert not Z.close(restored, fitted), f"{name}: the link did not restore a zoom"
    assert Z.close(home, fitted, tol=0.02), f"{name}: Home is at {home}, not at the first render {fitted}"
    assert saved is None


def test_cell_gene_home_keeps_a_fixed_values_range_and_fits_the_other_axis(page, served):
    """Values Min and Max are a setting: Home returns to them, not to the data's range."""
    fields = {"mode": "box", "boxes": "gene_groups", "limits": [0.5, 3]}
    fitted, restored, home, saved = _restore_and_home(page, served, fields)
    assert fitted[1] == pytest.approx([0.5, 3], abs=1e-6), fitted
    assert Z.close(home, fitted, tol=0.02), (home, fitted)
    assert home[1] == pytest.approx([0.5, 3], abs=1e-6)
    assert saved is None


served_count = cc.served


def test_count_plot_home_after_a_restored_zoom_shows_all_the_data(page, served):
    S, CC = cc.S, cc.CC
    plot = f"{S} .ccnt-plot"
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CELL_TYPE)})
    cc._drawn(page, "bar")
    fitted = Z.ranges(page, plot)
    Z.zoom(page, plot, CC)
    conf = {"id": CC, **page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", CC)}
    page.goto("about:blank")
    page.goto(cc._url(served, [CC], {CC: conf}))
    page.wait_for_selector(f"{S} .ccnt-panel[data-state]", timeout=30000)
    cc._drawn(page, "bar")
    assert not Z.close(Z.ranges(page, plot), fitted), "the link did not restore a zoom"
    page.hover(plot)
    page.click(HOME.format(plot=plot))
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().viewport2D", CC)
    Z.kept(page, plot, fitted, "Home", tol=0.02)


# ---- the Cell Plot (regular and large-plot mode: the `server` fixture runs both)

def _cell_link(root, **extra):
    import base64, json, urllib.parse
    plot = {"id": "cell-plot-K", "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "z": {"type": "obs", "key": "total_counts", "column": ""} if extra.pop("z", False) else None, "color": {"type": "obs", "key": "cell_type", "column": ""}, **extra}
    view = {"v": 1, "subset": {"n": 50, "seed": 1, "part": 0},
            "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-K", "controlsVisible": True}], "controlState": {"cell-plot-K": True}, "panelConfigs": {"cell-plot-K": plot}}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(kv.STORE, safe='/')}#view={payload}"


def _cell_home(page, root, **extra):
    page.goto(_cell_link(root, **extra))
    s = kv._settle(page, lambda s: s["part"] == "1")
    fitted = (s["x"], s["y"])
    kv._zoom(page, s)
    until(page, "() => !!window.PanelManager.getPanel('cell-plot-K').getConfig().viewport2D")
    conf = page.evaluate("() => window.PanelManager.getPanel('cell-plot-K').getConfig()")
    assert conf.get("viewport2D"), "no zoom saved"
    page.goto("about:blank")
    page.goto(_cell_link(root, **{**extra, "viewport2D": conf["viewport2D"]}))
    s = kv._settle(page, lambda s: s["part"] == "1")
    restored = (s["x"], s["y"])
    assert restored != fitted, "the link did not restore a zoom"
    page.hover(kv.TILE + ".js-plotly-plot")
    page.click(kv.TILE + ".modebar-btn[data-title='Reset axes']")
    until(page, "() => !window.PanelManager.getPanel('cell-plot-K').getConfig().viewport2D")
    s = kv._settle(page, lambda s: (s["x"], s["y"]) != restored)
    return fitted, (s["x"], s["y"])


def test_cell_plot_home_after_a_restored_zoom_shows_all_the_data(server):
    root, large = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            fitted, home = _cell_home(page, root)
            assert kv._close(home[0], fitted[0]) and kv._close(home[1], fitted[1]), f"large={large}: Home is at {home}, not at {fitted}"
        finally:
            browser.close()


def test_cell_plot_home_with_equal_aspect_is_the_first_render(server):
    root, large = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            fitted, home = _cell_home(page, root, equalAspect=True)
            assert kv._close(home[0], fitted[0]) and kv._close(home[1], fitted[1]), f"large={large}: Home is at {home}, not at the first render {fitted}"
        finally:
            browser.close()


def test_cell_plot_3d_home_is_the_default_camera(server):
    root, large = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(_cell_link(root, z=True))
            s = kv._settle(page, lambda s: s["part"] == "1" and s["eye"] is not None)
            default = s["eye"]
            page.evaluate("""() => Plotly.relayout(document.querySelector('.tile[data-tile-id="cell-plot-K"] .js-plotly-plot'),
                {'scene.camera': {eye: {x: 0.4, y: 0.5, z: 2.2}, up: {x: 0, y: 0, z: 1}, center: {x: 0, y: 0, z: 0}}})""")
            until(page, "() => !!window.PanelManager.getPanel('cell-plot-K').getConfig().viewport3D")
            conf = page.evaluate("() => window.PanelManager.getPanel('cell-plot-K').getConfig()")
            page.goto("about:blank")
            page.goto(_cell_link(root, z=True, viewport3D=conf["viewport3D"]))
            s = kv._settle(page, lambda s: s["part"] == "1" and s["eye"] is not None)
            restored_eye = s["eye"]
            assert restored_eye != default, "the link did not restore a camera"
            page.hover(kv.TILE + ".js-plotly-plot")
            page.click(kv.TILE + ".modebar-btn[data-attr='resetCameraDefault3d'], " + kv.TILE + ".modebar-btn[data-title*='Reset camera']")
            s = kv._settle(page, lambda s: s["eye"] != restored_eye)
            assert s["eye"] == pytest.approx(default, abs=1e-3), f"large={large}: the camera is at {s['eye']}, not the default {default}"
        finally:
            browser.close()
