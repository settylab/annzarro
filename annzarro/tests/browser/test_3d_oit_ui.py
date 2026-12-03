"""The 3D plot with the bundled Plotly's depth-blended transparency (fork commit 02ee26646: OIT, discs, alwaysontop).

1. The focused cell's marker and ring in 3D carry ``alwaysontop`` (drawn last, no depth test), a 2D one does not; and in
   the bundle the attribute does what it says: a marker behind a nearly opaque cloud is still drawn on top of it.
2. A live 3D scene has an opaque ``scene.bgcolor`` equal to the panel's background (soft disc edges on screen), in
   the light and the dark theme.
3. When the browser cannot blend by depth (forced here with the bundle's test hook, which hides the float render
   targets) the plot's status strip says "Transparency in draw order", and says nothing otherwise.

Needs Playwright with Chromium (like test_plotly_traces.py).
"""
import base64
import json
import pytest

from annzarro.tests.browser import test_focus_outside_subset as _outside
from annzarro.tests.browser.test_focused_style import A, B, _link, _open, _view  # noqa: F401
from annzarro.tests.browser.test_memory_guard import STORE, until  # noqa: F401
from annzarro.tests.browser.test_plot_options import page, server  # noqa: F401  (fixtures)

GD = f'.tile[data-tile-id="{B}"] .js-plotly-plot'
TAG = f'.tile[data-tile-id="{B}"] .ps-tag[data-tag="oit"]'
FOCUS = """([sel, name]) => { const gd = document.querySelector(sel);
  const pick = (ts) => (ts || []).filter(t => t && t.name === name).map(t => ({ type: t.type, on_top: t.alwaysontop === true }));
  return { data: pick(gd.data), full: pick(gd._fullData) }; }"""
SCENE = """(sel) => { const gd = document.querySelector(sel); const fl = gd._fullLayout;
  return { bg: fl.scene.bgcolor, paper: fl.paper_bgcolor, layout: gd.layout.scene && gd.layout.scene.bgcolor }; }"""


def _opaque(css):
    """Whether a colour string from the layout is fully opaque."""
    c = css.replace(" ", "").lower()
    if c.startswith("#"):
        return len(c) in (4, 7)
    if c.startswith("rgba("):
        return float(c[5:-1].split(",")[3]) == 1
    return c.startswith("rgb(")


def test_the_focus_dot_in_3d_is_always_on_top_and_in_2d_is_not(page, server):
    _open(page, _link(server))
    b = page.evaluate(FOCUS, [GD, "Focused Cell"])
    assert b == {"data": [{"type": "scatter3d", "on_top": True}], "full": [{"type": "scatter3d", "on_top": True}]}, b
    a = page.evaluate(FOCUS, [f'.tile[data-tile-id="{A}"] .js-plotly-plot', "Focused Cell"])
    assert a["data"] == [{"type": "scattergl", "on_top": False}] and a["full"] == [{"type": "scattergl", "on_top": False}], a


def test_the_live_3d_scene_has_an_opaque_background_equal_to_the_panel(page, server):
    _open(page, _link(server))
    s = page.evaluate(SCENE, GD)
    assert _opaque(s["bg"]) and s["bg"] == s["paper"] == s["layout"], s


def test_no_tag_when_depth_blending_runs(page, server):
    _open(page, _link(server, {B: {"pointOpacity": 0.5}}))
    status = page.evaluate("(sel) => document.querySelector(sel)._fullLayout.scene._scene.getOITStatus()", GD)
    page.wait_for_function("(sel) => { const s = document.querySelector(sel)._fullLayout.scene._scene.getOITStatus();"
                           " return s && s.mode !== 'none'; }", arg=GD, timeout=30000)
    status = page.evaluate("(sel) => document.querySelector(sel)._fullLayout.scene._scene.getOITStatus()", GD)
    assert status["mode"] not in ("none", "legacy"), status
    assert page.query_selector(TAG) is None


def test_the_strip_says_so_when_the_browser_lacks_float_render_targets(page, server):
    page.add_init_script("window.__plotlyOITTestHooks = { disableExt: ['OES_texture_float', 'OES_texture_half_float'] };")
    _open(page, _link(server, {B: {"pointOpacity": 0.5}}))
    page.wait_for_selector(TAG, timeout=30000)
    status = page.evaluate("(sel) => document.querySelector(sel)._fullLayout.scene._scene.getOITStatus()", GD)
    assert status["mode"] == "legacy" and status["reason"] == "no-float-target", status
    assert page.inner_text(TAG).strip() == "Transparency in draw order"
    assert page.get_attribute(TAG, "title") == "Transparency drawn in draw order: this browser lacks float render targets"


def test_the_strip_says_so_when_the_render_targets_cannot_be_allocated(page, server):
    page.add_init_script("window.__plotlyOITTestHooks = { failAlloc: true };")
    _open(page, _link(server, {B: {"pointOpacity": 0.5}}))
    page.wait_for_selector(TAG, timeout=30000)
    assert "could not be allocated" in page.get_attribute(TAG, "title")


def test_the_tag_goes_when_there_is_nothing_translucent_any_more(page, server):
    page.add_init_script("window.__plotlyOITTestHooks = { disableExt: ['OES_texture_float', 'OES_texture_half_float'] };")
    _open(page, _link(server, {B: {"pointOpacity": 0.5}}))
    page.wait_for_selector(TAG, timeout=30000)
    page.evaluate("""async () => { const gd = document.querySelector('%s'); await Plotly.restyle(gd, { 'marker.opacity': 1 }); }""" % GD)
    page.wait_for_selector(TAG, state="detached", timeout=30000)


@pytest.fixture(scope="module")
def outside_server(tmp_path_factory):
    proc, root, store = _outside._serve(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


def test_the_3d_ring_of_a_cell_outside_the_subset_is_always_on_top(outside_server):
    import playwright.sync_api as playwright
    root, store = outside_server
    parts = [_outside._part_rows(root, store, p) for p in range(2)]
    x = next(r for r in parts[0] if r not in parts[1])
    url = _outside._link(root, store, 1, f"c{x}")
    enc = url.split("#view=")[1]
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["layout"]["panelConfigs"]["cell-plot-F"]["z"] = {"type": "obsm", "key": "X_umap", "column": "0"}
    new = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(url.split("#")[0] + "#view=" + new)
            sel = '.tile[data-tile-id="cell-plot-F"] .js-plotly-plot'
            got = until(page, """(sel) => { const gd = document.querySelector(sel);
                const t = gd && gd.data && gd.data.find(t => t.name === 'Focused Cell');
                return t && t.marker.symbol === 'circle-open' ? { type: t.type, symbol: t.marker.symbol, on_top: t.alwaysontop === true,
                             full: !!(gd._fullData.find(f => f.name === 'Focused Cell') || {}).alwaysontop } : null; }""",
                        arg=sel, timeout=60)
            assert got == {"type": "scatter3d", "symbol": "circle-open", "on_top": True, "full": True}, got
        finally:
            browser.close()


# a nearly opaque blue cloud (size 60, opacity 0.9) in front of a small red marker; seen from +z. The red marker has
# `alwaysontop`, or not: the centre pixel is red with it, and the cloud's blue without it
def _scene(root_page, on_top):
    return root_page.evaluate("""async (onTop) => {
      const div = document.createElement('div');
      div.style.cssText = 'position:fixed;left:0;top:0;width:400px;height:400px;background:#fff';
      document.body.appendChild(div);
      const cloud = { type: 'scatter3d', mode: 'markers', x: [0, 0.05, -0.05], y: [0, 0.05, -0.05], z: [0.5, 0.5, 0.5],
        marker: { size: 60, opacity: 0.9, color: 'rgb(0,0,255)' }, showlegend: false, hoverinfo: 'skip' };
      const ring = { type: 'scatter3d', mode: 'markers', x: [0], y: [0], z: [-0.5], alwaysontop: onTop,
        marker: { size: 12, opacity: 1, color: 'rgb(255,0,0)' }, showlegend: false, hoverinfo: 'skip' };
      await Plotly.newPlot(div, [cloud, ring], { width: 400, height: 400, margin: { l: 0, r: 0, t: 0, b: 0 },
        scene: { xaxis: { visible: false, range: [-1, 1] }, yaxis: { visible: false, range: [-1, 1] }, zaxis: { visible: false, range: [-1, 1] },
          aspectmode: 'cube', bgcolor: '#ffffff', camera: { eye: { x: 0, y: 0, z: 2.5 }, up: { x: 0, y: 1, z: 0 }, projection: { type: 'orthographic' } } } },
        { displayModeBar: false });
      const valid = !!(div._fullData[1] && div._fullData[1].alwaysontop === onTop);
      const url = await Plotly.toImage(div, { format: 'png', width: 400, height: 400 });
      const img = new Image(); img.src = url; await img.decode();
      const c = document.createElement('canvas'); c.width = 400; c.height = 400;
      const g = c.getContext('2d'); g.drawImage(img, 0, 0);
      const d = g.getImageData(197, 197, 5, 5).data; const m = [0, 0, 0];
      for (let i = 0; i < d.length; i += 4) for (let k = 0; k < 3; k++) m[k] += d[i + k] / 25;
      Plotly.purge(div); div.remove();
      return { rgb: m, valid };
    }""", on_top)


def test_alwaysontop_shows_a_marker_behind_a_translucent_cloud(tmp_path_factory):
    import playwright.sync_api as playwright
    from annzarro.tests.browser.test_memory_guard import _serve
    root, proc = _serve(tmp_path_factory)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 700, "height": 700})
            page.goto(root)
            until(page, "() => !!window.Plotly")
            on = _scene(page, True)
            off = _scene(page, False)
            browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    assert on["valid"] and off["valid"], (on, off)
    r, g, b = on["rgb"]
    assert r > b + 60, f"alwaysontop: the red marker should show through the cloud, got {on['rgb']}"
    r, g, b = off["rgb"]
    assert b > r + 60, f"without it the cloud in front should hide the marker, got {off['rgb']}"
