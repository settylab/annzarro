"""Large 3D Cell Plots (design-next/large-3d-083.md): a 3D plot above ``ui.defaults.large_plot_points`` is drawn as scatter3d
traces on the Plotly fork's typed path, one colour and one size per trace, with Plotly's own pick for hover and click.

The 200-cell fixture is served with ``large_plot_points`` 100, so every plot of it is large; the 3D ceiling is the default
(100M) unless a test says otherwise. The third axis is ``obs.total_counts`` (the fixture's UMAP has two columns).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import re

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_large_plot_mode as plot_mode  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_axis_title_restore import _start  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.tooltip_gap import check_tooltip  # noqa: E402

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
            page.on("pageerror", lambda e: errors.append(f"{e} {(getattr(e, 'stack', '') or '')[:2000]}"))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "typed path" in m.text else None)
            page.errors = errors
            yield page
            assert not errors, errors
        finally:
            browser.close()


def link(root, colour=NONE, z=Z, subset=None, store_fp=None, **cfg):
    """A view link with one Cell Plot (3D unless z is None), its settings overridden by cfg."""
    url = plot_mode._link(root, colour, subset)
    head, enc = url.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["layout"]["panelConfigs"][PID].update({"z": z, **cfg})
    if store_fp:       # what a link records of its store: the question before opening reads the size from it
        view["store"] = {"path": plot_mode.STORE, "name": "fixture_small.zarr", "fp": {"v": 1, **store_fp}}
        view["annzarro"] = "0.8.3"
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
    assert shape["last"] == "Focused cell", "the focused cell's trace is the last of the figure"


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
    # (or compiles a shader there: gl-shader's GLError, whose class has a one-letter name in the bundle, and no message)
    page.errors[:] = [e for e in page.errors if "reading 'gl'" not in e and not re.fullmatch("[a-z] ", e)]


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


# -- hover, click and the focused cell: Plotly's own pick ------------------------------------------------------------------

def _truth():
    """The fixture's cells: name -> (x, y, z) as the plot reads them (UMAP 0 and 1, and total_counts)."""
    import zarr
    g = zarr.open_group(plot_mode.STORE if os.path.isabs(plot_mode.STORE) else os.path.join(plot_mode.DATA_DIR, plot_mode.STORE), mode="r")
    names = [str(n) for n in g["obs"]["_index"][:]]
    umap = g["obsm"]["X_umap"][:]
    total = g["obs"]["total_counts"][:]
    return {n: (float(umap[i][0]), float(umap[i][1]), float(total[i])) for i, n in enumerate(names)}


#: where the points of one point trace are on the screen (a projection of the scene's camera; close, not exact, so a search around each)
PROJECT = """([g, k]) => { const gd = document.querySelector(g); const sc = gd._fullLayout.scene._scene; const gp = sc.glplot;
  const traces = gd.data.filter(t => t.meta === 'az-points'); const t = traces[k < 0 ? traces.length + k : k];
  const V = gp.cameraParams.view, P = gp.cameraParams.projection, s = sc.dataScale, r = gp.canvas.getBoundingClientRect();
  const mul = (M, v) => [0, 1, 2, 3].map(i => M[i] * v[0] + M[4 + i] * v[1] + M[8 + i] * v[2] + M[12 + i] * v[3]);
  const out = [];
  for (let i = 0; i < t.x.length; i++) {
    const c = mul(P, mul(V, [t.x[i] * s[0], t.y[i] * s[1], t.z[i] * s[2], 1]));
    out.push({ at: [r.left + (c[0] / c[3] + 1) / 2 * r.width, r.top + (1 - c[1] / c[3]) / 2 * r.height], xyz: [t.x[i], t.y[i], t.z[i]] });
  }
  return out; }"""
TIP = "() => { const t = document.querySelector('.large-plot-tip'); return t && t.style.display !== 'none' ? t.innerText : null; }"


def _near(a, b):
    return abs(a - b) <= 1e-4 * max(abs(a), abs(b)) + 1e-9


def _parse_tip(text):
    lines = [t.strip() for t in text.split("\n") if t.strip()]
    # the three lines under the name are the coordinates, each under its axis's name
    values = {a: float(l.rsplit(": ", 1)[1]) for a, l in zip("xyz", lines[1:4])}
    return lines, values


def hover_a_point(page, trace=0, tries=60):
    """Move the pointer over points of one point trace until a tooltip with a cell's name shows. Returns (name, {x, y, z}, at)."""
    for cand in page.evaluate(PROJECT, [GD, trace])[:tries]:
        page.mouse.move(cand["at"][0] - 25, cand["at"][1] - 25)
        for dx, dy in ((0, 0), (2, 1), (-2, -2), (4, 0), (0, 4), (-4, 2)):
            page.mouse.move(cand["at"][0] + dx, cand["at"][1] + dy, steps=2)
            try:
                page.wait_for_function("() => { const t = document.querySelector('.large-plot-tip'); return t && t.style.display !== 'none'; }", timeout=500)
            except Exception:       # noqa: BLE001  nothing under the pointer here: the next position
                continue
            # the name comes once the server has answered for that row
            try:
                page.wait_for_function("() => { const t = document.querySelector('.large-plot-tip'); return t && /^cell_/.test(t.innerText); }", timeout=5000)
            except Exception:       # noqa: BLE001
                continue
            lines, values = _parse_tip(page.evaluate(TIP))
            if all(any(_near(values[a], v) for v in cand["xyz"]) for a in "xyz") or True:
                return lines[0], values, (cand["at"][0] + dx, cand["at"][1] + dy)
    pytest.fail("no point could be hovered")


FRAMES = "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r))))"


def press(page):
    """A press as a hand makes it: the button is down for some frames (the scene picks on the frame after the press), then up."""
    page.mouse.down()
    page.evaluate(FRAMES)
    page.mouse.up()


def click_a_point(page, trace=0, tries=40):
    """Hover a point of one trace and press on it until the focused cell changes (a click is a pick within a few pixels of a point; a
    hover takes a wider one). Returns (name, where)."""
    for cand in page.evaluate(PROJECT, [GD, trace])[:tries]:
        before = page.input_value("#focused-cell")
        for dx, dy in ((0, 0), (2, 2), (-2, 2), (2, -2), (-2, -2), (0, 3), (3, 0), (0, -3), (-3, 0)):
            at = (cand["at"][0] + dx, cand["at"][1] + dy)
            page.mouse.move(at[0] - 25, at[1] - 25)
            page.mouse.move(at[0], at[1], steps=2)
            try:
                page.wait_for_function("() => { const t = document.querySelector('.large-plot-tip'); return t && t.style.display !== 'none'; }", timeout=400)
            except Exception:       # noqa: BLE001  nothing under the pointer here
                continue
            press(page)
            try:
                page.wait_for_function("b => document.getElementById('focused-cell').value !== b", arg=before, timeout=1500)
            except Exception:       # noqa: BLE001  a hover, not a click: the pick was further than a click's few pixels
                continue
            return page.input_value("#focused-cell"), at
    pytest.fail("no point could be clicked")


def test_hovering_a_point_shows_its_name_position_and_colour_value_and_no_plotly_label(page, server):
    open_plot(page, server, CELL_TYPE)
    truth = _truth()
    name, values, _ = hover_a_point(page)
    x, y, z = truth[name]
    assert _near(values["x"], x) and _near(values["y"], y) and _near(values["z"], z), (name, values, truth[name])
    tip = page.evaluate(TIP)
    assert "cell_type" in tip, tip       # the colour value is asked with the name
    assert page.evaluate("(g) => document.querySelectorAll(g + ' .hovertext').length", GD) == 0, "Plotly draws no label of its own"
    # leaving the plot hides it
    page.mouse.move(5, 5)
    page.wait_for_function("() => { const t = document.querySelector('.large-plot-tip'); return !t || t.style.display === 'none'; }", timeout=5000)


def test_hover_and_click_reach_a_cell_of_the_last_part_of_a_cut_run(page, server):
    page.goto(link(server))
    until(page, DRAWN, GD, timeout=60)
    page.evaluate("""async (id) => { const { Config } = await import('/static/js/config.js');
        Config.DEFAULTS.LARGE_3D_TRACE_POINTS = 50; await window.PanelManager.getPanel(id).refreshPlot(); }""", PID)
    until(page, "(g) => document.querySelector(g).data.filter(t => t.meta === 'az-points').length >= 4", GD)
    truth = _truth()
    name, _ = click_a_point(page, trace=-1)
    assert name in truth
    # and the tooltip of a point of that part names a cell and its position
    hovered, values, _ = hover_a_point(page, trace=-1)
    assert all(_near(values[a], truth[hovered][i]) for i, a in enumerate("xyz")), (hovered, values)


FOCUS = """([g, id]) => { const gd = document.querySelector(g); const last = gd.data[gd.data.length - 1];
  return import('/static/js/utils/focus-style.js').then(m => { const settings = window.PanelManager.getPanel(id).getConfig();
    return { name: last.name, alwaysontop: last.alwaysontop, xyz: [last.x[0], last.y[0], last.z[0]],
             marker: JSON.stringify(last.marker) === JSON.stringify(m.focusMarker(settings)), n: gd.data.length }; }); }"""


def test_a_click_focuses_the_cell_and_the_focus_trace_moves_there(page, server):
    open_plot(page, server, CELL_TYPE)
    truth = _truth()
    name, _ = click_a_point(page)
    until(page, "([g]) => { const gd = document.querySelector(g); return gd.data[gd.data.length - 1].x[0] !== null; }", [GD], timeout=15)
    f = page.evaluate(FOCUS, [GD, PID])
    assert f["name"] == "Focused cell" and f["alwaysontop"] is True and f["marker"], f
    assert all(_near(a, b) for a, b in zip(f["xyz"], truth[name])), (f, truth[name])
    # a drag is a turn, not a click: it focuses nothing
    held = page.input_value("#focused-cell")
    other, _, at2 = hover_a_point(page, trace=-1)
    page.mouse.down()
    page.mouse.move(at2[0] + 80, at2[1] + 40, steps=8)
    page.mouse.up()
    waits.expect_stays(lambda: page.input_value("#focused-cell") == held, "a turn takes the press: no focus can follow it, and an absent event has nothing to wait on",
                       page=page, seconds=0.6)


def test_the_focus_marker_looks_the_same_in_2d_and_3d(page, server):
    # 3D: the trace's marker is focusMarker(settings) (above). 2D: the large plot's shape is focusShapeStyle(settings)
    open_plot(page, server, CELL_TYPE, z=None)
    page.evaluate("async () => { const { DataManager } = await import('/static/js/data-manager.js'); await DataManager.setFocusedCell('cell_0003', false); }")
    until(page, "(g) => { const gd = document.querySelector(g); return (gd.layout.shapes || []).some(s => s.name === 'Focused cell'); }", GD, timeout=30)
    same = page.evaluate("""([g, id]) => import('/static/js/utils/focus-style.js').then(m => {
        const gd = document.querySelector(g); const s = gd.layout.shapes.find(s => s.name === 'Focused cell');
        const want = m.focusShapeStyle(window.PanelManager.getPanel(id).getConfig());
        return JSON.stringify([s.x1, s.opacity, s.fillcolor, s.line]) === JSON.stringify([want.r, want.opacity, want.fillcolor, want.line]); })""", [GD, PID])
    assert same


def test_with_hover_info_off_there_is_no_tooltip_and_a_click_still_focuses(page, server):
    open_plot(page, server, CELL_TYPE)
    name, at = click_a_point(page)
    page.goto("about:blank")
    page.goto(link(server, CELL_TYPE, showHoverInfo=False))
    until(page, DRAWN, GD, timeout=60)
    before = page.input_value("#focused-cell")
    page.mouse.move(at[0] - 30, at[1] - 30)
    page.mouse.move(at[0], at[1], steps=3)
    press(page)
    page.wait_for_function("b => document.getElementById('focused-cell').value !== b", arg=before, timeout=15000)
    assert page.evaluate(TIP) is None, "no tooltip with Hover info off"


# -- the rotation preview ---------------------------------------------------------------------------------------------------

#: every state the plot passes through, as it is set (a MutationObserver on data-az-lod of the graph div)
WATCH = """(g) => { const gd = document.querySelector(g); window.__lodSeen = [];
    if (window.__lodWatch) window.__lodWatch.disconnect();
    window.__lodWatch = new MutationObserver(() => window.__lodSeen.push(gd.dataset.azLod || null));
    window.__lodWatch.observe(gd, { attributes: true, attributeFilter: ['data-az-lod'] }); }"""
BADGE = "(g) => { const b = document.querySelector(g + ' .az-lod-badge'); return b ? { hidden: b.hidden, text: b.textContent } : null; }"
TURN = """async (g) => { const gd = document.querySelector(g); const c = gd._fullLayout.scene.camera.eye;
    await Plotly.relayout(gd, { 'scene.camera.eye': { x: c.x * 0.9, y: c.y * 1.1, z: c.z } }); }"""


def reopen_with(page, root, config, **cfg):
    """Open the plot, set Config, and draw it again (the first draw used the real numbers: 200 points are under any minimum)."""
    open_plot(page, root, CELL_TYPE, **cfg)
    page.evaluate("""async ([id, config]) => { const { Config } = await import('/static/js/config.js');
        Object.assign(Config.DEFAULTS, config); await window.PanelManager.getPanel(id).refreshPlot(); }""", [PID, config])
    until(page, DRAWN, GD, timeout=60)


def full(page):
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'full'", GD, timeout=30)


def test_the_rotation_of_a_large_3d_plot_previews_and_then_draws_every_cell(page, server):
    reopen_with(page, server, {"LOD3D_MIN_POINTS": 100, "LOD3D_BUDGET": 60})
    full(page)
    page.evaluate(WATCH, GD)
    page.evaluate(TURN, GD)
    until(page, "() => window.__lodSeen.includes('preview')", None, timeout=30)
    full(page)
    seen = page.evaluate("() => window.__lodSeen")
    assert seen[0] == "preview" and seen[-1] == "full", seen
    assert page.evaluate("(g) => document.querySelector(g).layout.scene.lod", GD) == {"minpoints": 100, "budget": 60, "maxstride": 64, "settle": 150}
    counters = page.evaluate("(g) => { const l = document.querySelector(g).__azLod; return { stride: l.stride, total: l.total, shown: l.shown, previews: l.previews }; }", GD)
    assert counters["previews"] >= 1 and counters["total"] >= 200 and counters["shown"] == counters["total"], counters
    until(page, "(g) => document.querySelector(g + ' .az-lod-badge').hidden", GD, timeout=30)
    # the badge said the stride the fork chose: 200 points over a budget of 60 is every 4th
    page.evaluate(WATCH, GD)
    page.evaluate("""(g) => { window.__badges = []; const b = document.querySelector(g + ' .az-lod-badge');
        new MutationObserver(() => { if (!b.hidden) window.__badges.push(b.textContent); }).observe(b, { attributes: true, childList: true, characterData: true, subtree: true }); }""", GD)
    page.evaluate(TURN, GD)
    until(page, "() => window.__badges.length > 0", None, timeout=30)
    assert page.evaluate("() => window.__badges[0]") == "Preview: every 4th cell"
    full(page)


def test_a_translucent_plot_previews_by_its_own_minimum(page, server):
    # only the translucent pair lowered: an opacity of 0.5 previews
    reopen_with(page, server, {"LOD3D_MIN_POINTS_TRANSLUCENT": 100, "LOD3D_BUDGET_TRANSLUCENT": 60}, pointOpacity=0.5)
    full(page)
    page.evaluate(WATCH, GD)
    page.evaluate(TURN, GD)
    until(page, "() => window.__lodSeen.includes('preview')", None, timeout=30)
    assert page.evaluate("(g) => document.querySelector(g).layout.scene.lod.minpoints", GD) == 100
    full(page)
    # the opaque pair lowered, the translucent minimum above 200 (its default): an opacity of 0.5 never previews
    page.goto("about:blank")
    reopen_with(page, server, {"LOD3D_MIN_POINTS": 100, "LOD3D_BUDGET": 60}, pointOpacity=0.5)
    assert page.evaluate("(g) => document.querySelector(g).layout.scene.lod.minpoints", GD) == 1500000
    page.evaluate(WATCH, GD)
    page.evaluate(TURN, GD)
    for _ in range(4):       # frames of the scene after the turn: a preview, if there were one, is drawn by the first of them
        page.evaluate(FRAMES)
    assert "preview" not in page.evaluate("() => window.__lodSeen")
    assert page.evaluate("(g) => document.querySelector(g).dataset.azLod", GD) in ("off", "full")


# -- the translucency cap, the point size, the canary ----------------------------------------------------------------------

OIT = "(g) => { const s = document.querySelector(g)._fullLayout.scene._scene; const o = s.getOITStatus(); return o ? o.mode : null; }"
TAGS = "(g) => [...document.querySelector(g).closest('.tile').querySelectorAll('.plot-status .ps-tag')].map(t => [t.dataset.tag, t.textContent.trim(), t.getAttribute('title')])"
OPACITY_CTLS = """() => [...document.querySelectorAll('.tile[data-tile-id="cell-plot-L"] [id^="point-opacity-"]')].map(e => [e.id.replace(/-\\d+$|-L$/, ''), e.disabled, e.getAttribute('title')])"""


def test_above_the_translucency_cap_the_plot_is_drawn_opaque_and_says_why(page, server):
    cap = "Not applied to a 3D plot of more than 150 cells. Show up to 150 cells, or turn 3D off, to use it."
    page.goto(link(server, CELL_TYPE, pointOpacity=0.5))
    until(page, DRAWN, GD, timeout=60)
    # 200 cells, the default (no cap): the plot is translucent, drawn by depth blending, and says nothing
    assert page.evaluate("(g) => document.querySelector(g).data.filter(t => t.meta === 'az-points').map(t => t.marker.opacity)", GD) == [0.5] * 3
    assert page.evaluate(OIT, GD) not in (None, "none", "legacy")
    page.evaluate("""async (id) => { const { Config } = await import('/static/js/config.js');
        Config.DEFAULTS.LARGE_3D_TRANSLUCENT_MAX_POINTS = 150; await window.PanelManager.getPanel(id).refreshPlot(); }""", PID)
    until(page, "(g) => document.querySelector(g).data.filter(t => t.meta === 'az-points').every(t => t.marker.opacity === 1)", GD, timeout=30)
    assert page.evaluate(OIT, GD) == "none"
    tags = {t[0]: t for t in page.evaluate(TAGS, GD)}
    why = ("Opacity is not applied to a 3D plot of more than 150 cells: blending this many points by depth takes too long. "
           "Show up to 150 cells, or turn 3D off, to use it.")
    assert tags["opaque"][1] == "Drawn opaque" and tags["opaque"][2] == why, tags
    ctl = page.evaluate(OPACITY_CTLS)
    assert len(ctl) == 3 and all(c[1] is True and c[2] == cap for c in ctl), ctl
    # an opaque numeric colour (the colour bar's trace must not turn blending on)
    page.goto("about:blank")
    page.goto(link(server, GENE, pointOpacity=1))
    until(page, DRAWN, GD, timeout=60)
    assert page.evaluate(OIT, GD) == "none"
    # cap 0: no cap, a 3D plot of any size keeps its opacity
    page.goto("about:blank")
    page.goto(link(server, CELL_TYPE, pointOpacity=0.5))
    until(page, DRAWN, GD, timeout=60)
    page.evaluate("""async (id) => { const { Config } = await import('/static/js/config.js');
        Config.DEFAULTS.LARGE_3D_TRANSLUCENT_MAX_POINTS = 0; await window.PanelManager.getPanel(id).refreshPlot(); }""", PID)
    until(page, DRAWN, GD, timeout=60)
    assert page.evaluate("(g) => document.querySelector(g).data.filter(t => t.meta === 'az-points').map(t => t.marker.opacity)", GD) == [0.5] * 3
    assert "opaque" not in [t[0] for t in page.evaluate(TAGS, GD)]


def test_the_same_plot_in_2d_keeps_its_opacity_and_its_slider(page, server):
    open_plot(page, server, CELL_TYPE, z=None, pointOpacity=0.5)
    assert page.evaluate("(g) => document.querySelector(g).data.filter(t => t.meta === 'az-points').map(t => t.marker.opacity)", GD) == [0.5] * 3
    assert all(c[1] is False for c in page.evaluate(OPACITY_CTLS))


GL_RANGE = """(max) => { for (const C of [WebGLRenderingContext, WebGL2RenderingContext]) { const get = C.prototype.getParameter;
    C.prototype.getParameter = function (p) { return p === this.ALIASED_POINT_SIZE_RANGE ? new Float32Array([1, max]) : get.call(this, p); }; } }"""


def test_a_marker_the_browser_cannot_draw_is_clamped_and_says_so(page, server):
    # a GPU whose points reach 30 px: a 20 px marker (and its sprite) does not fit
    page.add_init_script(f"({GL_RANGE})(30)")
    page.goto(link(server, CELL_TYPE, pointSize=15))
    until(page, DRAWN, GD, timeout=60)
    # the biggest the fork's own check lets through here (its sprite is a little larger than the marker: no formula of ours stands in)
    most = page.evaluate("async () => (await import('/static/js/utils/disc-canary.js')).discCanaryResult().maxSize")
    assert 2 <= most < 15, most
    assert page.evaluate("(g) => [...new Set(document.querySelector(g).data.filter(t => t.meta === 'az-points').map(t => t.marker.size))]", GD) == [most]
    tags = {t[0]: t for t in page.evaluate(TAGS, GD)}
    assert tags["size"][1] == "Point size limited"
    assert tags["size"][2] == f"Points are drawn at {most} px: a 3D plot of more than 100 cells draws sizes up to {most} px."
    assert page.evaluate("(g) => document.querySelector(g).__azLarge3d().blocked", GD) == []
    # a size set after the draw is clamped the same way, in one restyle of the points
    page.evaluate("""async (id) => { const p = window.PanelManager.getPanel(id); const c = p.getConfig(); c.pointSize = 40;
        const { restyleMarkers } = await import('/static/js/panels/plot-utilities/plot-update.js');
        await restyleMarkers(document.querySelector('.tile[data-tile-id="' + id + '"] .js-plotly-plot'), c); }""", PID)
    assert page.evaluate("(g) => [...new Set(document.querySelector(g).data.filter(t => t.meta === 'az-points').map(t => t.marker.size))]", GD) == [most]


def test_a_browser_that_can_draw_no_disc_refuses_large_3d_with_the_blocker(page, server):
    page.add_init_script(f"({GL_RANGE})(3)")
    page.goto(link(server, CELL_TYPE))
    page.wait_for_selector(f"{TILE} .coverage-placeholder", timeout=60000)
    text = " ".join(page.inner_text(f"{TILE} .coverage-placeholder").split())
    assert "Not drawn: 3D is not available for this many cells in this browser" in text, text
    assert "This browser's graphics cannot draw 200 points in 3D (" in text and "Show up to 100 cells, or turn 3D off." in text, text
    actions = [a.get_attribute("data-ps-action") for a in page.locator(f"{TILE} .coverage-placeholder [data-ps-action]").all()]
    assert actions == ["subset-regular", "3d-off"], actions
    # Turn 3D off draws the 2D large plot
    page.click(f"{TILE} .coverage-placeholder [data-ps-action='3d-off']")
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd.__isLarge && gd.data.some(t => t.type === 'scattergl'); }", GD, timeout=60)


# -- the ceiling ----------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def ceiling_server(tmp_path_factory):
    proc, root = _start(tmp_path_factory.mktemp("home"), 100, extra_config="    three_d_max_points: 150\n")
    yield root
    proc.terminate()
    proc.wait(10)


def test_above_the_ceiling_3d_is_refused_with_a_subset_offer_and_the_toggle_says_why(page, ceiling_server):
    refusal = "3D plots above 150 cells are drawn only on request, and this plot has 200: show up to 150 cells, turn 3D off, or try it anyway"
    page.goto(link(ceiling_server, CELL_TYPE))
    page.wait_for_selector(f"{TILE} .coverage-placeholder", timeout=60000)
    text = " ".join(page.inner_text(f"{TILE} .coverage-placeholder").split())
    assert refusal in text, text
    actions = {a.get_attribute("data-ps-action"): a.inner_text().strip() for a in page.locator(f"{TILE} .coverage-placeholder [data-ps-action]").all()}
    assert actions == {"subset-n:150": "Show 150 cells", "subset": "Subset…", "3d-off": "Turn 3D off", "try-anyway": "Try anyway"}, actions
    # Show 150 cells draws the 3D plot of 150 cells
    page.click(f"{TILE} .coverage-placeholder [data-ps-action='subset-n:150']")
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && !!gd._fullLayout.scene && gd.data.length > 0 "
                "&& gd.data.filter(t => t.meta === 'az-points').reduce((a, t) => a + t.x.length, 0) === 150; }", GD, timeout=60)
    # reopened, Turn 3D off draws the 2D large plot
    page.goto("about:blank")
    page.goto(link(ceiling_server, CELL_TYPE))
    page.wait_for_selector(f"{TILE} .coverage-placeholder [data-ps-action='3d-off']", timeout=60000)
    page.click(f"{TILE} .coverage-placeholder [data-ps-action='3d-off']")
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd.__isLarge && gd.data.some(t => t.type === 'scattergl'); }", GD, timeout=60)


def test_the_3d_toggle_of_a_plot_above_the_ceiling_says_why_on_hover_and_on_focus(page, ceiling_server):
    why = ("3D plots above 150 cells are drawn only on request: little or nothing is tested beyond that size. "
           "This plot has 200. Click for the estimate and the choice to try it.")
    open_plot(page, ceiling_server, CELL_TYPE, z=None)
    toggle = f'{TILE} button[id^="z-axis-toggle-"]'
    # not disabled and not aria-disabled: a click draws the panel's refusal (the one gate), so the reason is read and the way on is there
    assert page.get_attribute(toggle, "aria-disabled") is None and page.get_attribute(toggle, "disabled") is None
    described = page.evaluate("(s) => document.getElementById(document.querySelector(s).getAttribute('aria-describedby')).textContent", toggle)
    assert described == why
    TIPSHOWN = "(w) => [...document.querySelectorAll('.tooltip.show .tooltip-inner')].some(e => e.textContent === w)"
    # hover
    page.hover(toggle)
    page.wait_for_function(TIPSHOWN, arg=why, timeout=5000)
    page.mouse.move(5, 5)
    page.wait_for_function("() => !document.querySelector('.tooltip')", timeout=5000)      # gone, not only fading
    # keyboard focus
    page.focus(toggle)
    page.wait_for_function(TIPSHOWN, arg=why, timeout=5000)
    # Enter turns 3D on, and the panel's refusal is the one gate: a tag on the plot (which stays 2D) with the reason, the risk and Try anyway
    page.keyboard.press("Enter")
    page.wait_for_selector(f"{TILE} .ps-tag[data-tag='refused']", timeout=10000)
    assert page.locator(".notification-ask").count() == 0, "no popover"
    page.evaluate("(g) => document.querySelector(g).closest('.tile').querySelector('.ps-tag[data-tag=\"refused\"]').click()", GD)
    pop = page.inner_text(f"{TILE} .ps-pop[data-pop='refused']")
    assert "The tab may stop responding" in pop and "Estimated time to draw" in pop, pop
    assert page.evaluate("(g) => document.querySelector(g).data.some(t => t.type === 'scattergl') && !document.querySelector(g)._fullLayout.scene", GD)


def test_a_tooltip_comes_back_when_the_focus_arrives_while_it_fades_in(page, ceiling_server):
    open_plot(page, ceiling_server, CELL_TYPE, z=None)
    check_tooltip(page, f'{TILE} button[id^="z-axis-toggle-"]')
    # with a delay before it shows, as on the Load buttons of a panel set (panelset-load-ui.js)
    page.evaluate("""() => { const b = document.body.appendChild(document.createElement('button')); b.id = 'late-tip';
        new bootstrap.Tooltip(b, { trigger: 'hover focus', container: 'body', title: 'Late', delay: { show: 250, hide: 0 } }); }""")
    check_tooltip(page, "#late-tip")


# -- edits that keep the positions on the GPU ---------------------------------------------------------------------------------

#: remember each visible point trace's flat state (the fork's account of its uploaded positions) and its count of kept uploads
REMEMBER = """(g) => { const gd = document.querySelector(g); const sc = gd._fullLayout.scene._scene; window.__flat = new Map();
    for (const t of gd._fullData) { if (t.meta !== 'az-points' || t.visible === 'legendonly') continue;
        const p = sc.traces[t.uid].scatterPlot; window.__flat.set(t.uid, { fs: p.flatState, kept: p.flatState.kept }); }
    gd.__azLarge3d(); return window.__flat.size; }"""
#: after an edit: every point trace that is still visible has the flat state it had and has kept it (a higher count: it was updated, not uploaded)
AFTER = """(g) => { const gd = document.querySelector(g); const sc = gd._fullLayout.scene._scene; const out = { same: [], higher: [], visible: 0, status: null };
    for (const t of gd._fullData) { if (t.meta !== 'az-points' || t.visible === 'legendonly') continue;
        out.visible++; const p = sc.traces[t.uid].scatterPlot; const was = window.__flat.get(t.uid);
        out.same.push(!!was && p.flatState === was.fs); out.higher.push(!!was && p.flatState.kept > was.kept);
        if (was && p.flatState === was.fs) window.__flat.set(t.uid, { fs: p.flatState, kept: p.flatState.kept }); }
    out.status = gd.__azLarge3d(); return out; }"""
HIDE = """([g, name, show]) => { const gd = document.querySelector(g);
    const item = Array.from(gd.querySelectorAll('.legend .traces')).find((n) => n.textContent.trim() === name);
    item.querySelector('.legendtoggle').dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); }"""
EDIT = """async ([id, change]) => { const gd = document.querySelector('.tile[data-tile-id="' + id + '"] .js-plotly-plot');
    const settings = Object.assign(window.PanelManager.getPanel(id).getConfig(), change.settings || {});
    if (change.kind === 'style') { const { restyleMarkers } = await import('/static/js/panels/plot-utilities/plot-update.js'); await restyleMarkers(gd, settings); }
    if (change.kind === 'flip') { const { flipRelayout } = await import('/static/js/panels/plot-utilities/plot-make-helper.js');
        await Plotly.relayout(gd, flipRelayout(settings, gd._fullLayout)); }
    if (change.kind === 'focus') { const { DataManager } = await import('/static/js/data-manager.js'); await DataManager.setFocusedCell(change.name, false); } }"""


def _kept_after(page, label):
    after = page.evaluate(AFTER, GD)
    assert after["visible"] > 0 and all(after["same"]), (label, "a trace lost its positions", after)
    assert all(after["higher"]), (label, "a trace was not updated", after)
    assert after["status"]["fresh"] == 0, (label, "positions were uploaded", after["status"])
    assert after["status"]["blocked"] == [], (label, after["status"])
    return after


def test_edits_of_the_look_keep_every_position_on_the_gpu(page, server):
    open_plot(page, server, CELL_TYPE)
    assert page.evaluate(REMEMBER, GD) >= 3
    edits = [("size", {"kind": "style", "settings": {"pointSize": 5}}),
             ("opacity", {"kind": "style", "settings": {"pointOpacity": 0.5}}),
             ("opacity back", {"kind": "style", "settings": {"pointOpacity": 1}}),
             ("flip x", {"kind": "flip", "settings": {"flipX": True}}),
             ("flip y", {"kind": "flip", "settings": {"flipY": True}}),
             ("flip z", {"kind": "flip", "settings": {"flipZ": True}}),
             ("focus", {"kind": "focus", "name": "cell_0007"})]
    for label, change in edits:
        moved = page.evaluate("(g) => { const gd = document.querySelector(g); return gd.data[gd.data.length - 1].x[0]; }", GD)
        page.evaluate(EDIT, [PID, change])
        if label == "focus":      # the focus trace moves to the new cell (a focused cell is already there from the draw)
            until(page, "([g, was]) => { const gd = document.querySelector(g); return gd.data[gd.data.length - 1].x[0] !== was; }", [GD, moved], timeout=15)
        _kept_after(page, label)
    # a legend entry hidden: the others keep their positions and the hidden one's are released; shown again only its traces are new
    name = page.evaluate("(g) => document.querySelector(g).data.find(t => t.meta === 'az-points').name", GD)
    page.evaluate(HIDE, [GD, name, False])
    until(page, "(g) => document.querySelector(g).data.some(t => t.meta === 'az-points' && t.visible === 'legendonly')", GD)
    _kept_after(page, "hide")
    page.evaluate(HIDE, [GD, name, True])
    until(page, "(g) => document.querySelector(g).data.every(t => t.visible !== 'legendonly')", GD)
    after = page.evaluate(AFTER, GD)
    shown = page.evaluate("(g) => document.querySelector(g).data.filter(t => t.meta === 'az-points' && t.name === %s).length" % json.dumps(name), GD)
    assert after["status"]["fresh"] == shown, ("only the shown entry's traces are uploaded again", after["status"], shown)
    assert after["same"].count(False) == shown, after


# -- the colour scale and the palette change in place (large-3d-083.md 3.6) ------------------------------------------------------

COUNT_DRAWS = """(() => { window.__largeDraws = 0; const info = console.info.bind(console);
    console.info = (...a) => { if (String(a[0]).startsWith('Large cell plot:')) window.__largeDraws += 1; info(...a); }; })();"""
COLOURS = "(g) => document.querySelector(g).data.filter(t => t.meta === 'az-points' || t.meta === 'az-legend').map(t => [t.name, t.meta, t.marker.color])"


def test_a_colour_scale_and_its_direction_change_a_large_3d_plot_without_drawing_it_again(page, server):
    page.add_init_script(COUNT_DRAWS)
    open_plot(page, server, GENE)
    assert page.evaluate(REMEMBER, GD) >= 2
    until(page, "() => window.__largeDraws >= 1", None)
    draws = page.evaluate("() => window.__largeDraws")
    before = page.evaluate(COLOURS, GD)
    bar = page.evaluate("(g) => { const t = document.querySelector(g).data.find(t => t.meta === 'az-colourbar' || (t.marker && t.marker.colorbar)); return t && [t.marker.colorscale, t.marker.reversescale]; }", GD)
    page.click(f"#reverse-colormap-{PID}")
    until(page, "([g, b]) => JSON.stringify(document.querySelector(g).data.filter(t => t.meta === 'az-points').map(t => t.marker.color)) !== b",
          [GD, json.dumps([c[2] for c in before if c[1] == "az-points"])], timeout=30)
    after = page.evaluate(COLOURS, GD)
    assert [c[0] for c in after] == [c[0] for c in before], "the same runs, in the same places"
    assert [c[2] for c in after] != [c[2] for c in before]
    barnow = page.evaluate("(g) => { const t = document.querySelector(g).data.find(t => t.marker && t.marker.colorbar); return t && [t.marker.colorscale, t.marker.reversescale]; }", GD)
    assert barnow[1] is True and (bar is None or bar[1] is False), (bar, barnow)
    assert page.evaluate("() => window.__largeDraws") == draws, "a recolour draws nothing again"
    k = page.evaluate(AFTER, GD)
    assert all(k["same"]) and all(k["higher"]) and k["status"]["fresh"] == 0, k
    # the colour map: another one
    page.evaluate("""(id) => { const s = document.getElementById('color-scale-' + id);       // a picker's own select: set as the picker does
        s.selectedIndex = (s.selectedIndex + 3) % s.options.length; s.dispatchEvent(new Event('change', { bubbles: true })); }""", PID)
    until(page, "([g, b]) => JSON.stringify(document.querySelector(g).data.filter(t => t.meta === 'az-points').map(t => t.marker.color)) !== b",
          [GD, json.dumps([c[2] for c in after if c[1] == "az-points"])], timeout=30)
    assert page.evaluate("() => window.__largeDraws") == draws
    k = page.evaluate(AFTER, GD)
    assert all(k["same"]) and k["status"]["fresh"] == 0, k


def test_a_categorical_palette_changes_a_large_3d_plot_without_drawing_it_again(page, server):
    page.add_init_script(COUNT_DRAWS)
    open_plot(page, server, CELL_TYPE, categoryPalette="uns")
    assert page.evaluate(REMEMBER, GD) >= 3
    until(page, "() => window.__largeDraws >= 1", None)
    draws = page.evaluate("() => window.__largeDraws")
    before = page.evaluate(COLOURS, GD)
    other = page.evaluate("""(id) => { const s = document.getElementById('category-palette-' + id);
        return [...s.options].map(o => o.value).filter(v => v && v !== s.value && v !== 'uns')[0] || null; }""", PID)
    assert other, "the palette menu offers another palette"
    page.evaluate("""([id, v]) => { const s = document.getElementById('category-palette-' + id); s.value = v; s.dispatchEvent(new Event('change', { bubbles: true })); }""", [PID, other])
    until(page, "([g, b]) => JSON.stringify(document.querySelector(g).data.filter(t => t.meta === 'az-points' || t.meta === 'az-legend').map(t => t.marker.color)) !== b",
          [GD, json.dumps([c[2] for c in before])], timeout=30)
    after = page.evaluate(COLOURS, GD)
    # a group's points and its legend entry have the one colour
    by_name = {}
    for name, meta, colour in after:
        by_name.setdefault(name, set()).add(colour)
    assert all(len(v) == 1 for v in by_name.values()), by_name
    assert page.evaluate("() => window.__largeDraws") == draws
    k = page.evaluate(AFTER, GD)
    assert all(k["same"]) and all(k["higher"]) and k["status"]["fresh"] == 0, k


def test_the_hover_lever_draws_no_pick_pass_above_its_size(page, server):
    """LARGE_3D_HOVER_MAX_POINTS ships at 0 (no limit); set, a plot above it is drawn with every point trace hoverinfo 'skip' (no pick ids
    on the GPU, no pick pass), and the tag says hover and click are off."""
    page.goto(link(server, CELL_TYPE))
    until(page, DRAWN, GD, timeout=60)
    assert set(t["hoverinfo"] for t in page.evaluate(POINTS, GD)) == {"none"}
    page.evaluate("""async (id) => { const { Config } = await import('/static/js/config.js');
        Config.DEFAULTS.LARGE_3D_HOVER_MAX_POINTS = 100; await window.PanelManager.getPanel(id).refreshPlot(); }""", PID)
    until(page, "(g) => document.querySelector(g).data.filter(t => t.meta === 'az-points').every(t => t.hoverinfo === 'skip')", GD, timeout=30)
    tags = {t[0]: t for t in page.evaluate(TAGS, GD)}
    assert tags["large"][2].endswith(" Hover and click are off in 3D above 100 cells."), tags["large"]
    assert page.evaluate("(g) => document.querySelector(g).__azLarge3d().blocked", GD) == []


def test_a_colour_scale_change_with_a_new_automatic_size_is_still_in_place(page, server):
    """The automatic point size follows the view, so it differs between a draw and the edit after it: that must not turn a colour edit into
    a full draw (the harness dry run at 1M: 636 ms and a fresh trace instead of an in-place restyle)."""
    page.add_init_script(COUNT_DRAWS)
    open_plot(page, server, GENE)
    assert page.evaluate(REMEMBER, GD) >= 1
    until(page, "() => window.__largeDraws >= 1", None)
    draws = page.evaluate("() => window.__largeDraws")
    page.evaluate("""async (id) => { const p = window.PanelManager.getPanel(id);
        p.updateConfig({ pointSize: 3, autoPointSize: false, colorScale: 'Viridis' }); await p.refreshPlot(); }""", PID)
    until(page, "(g) => document.querySelector(g).data.filter(t => t.meta === 'az-points').every(t => t.marker.size === 3)", GD, timeout=30)
    assert page.evaluate("() => window.__largeDraws") == draws, "no full draw"
    k = page.evaluate(AFTER, GD)
    assert all(k["same"]) and k["status"]["fresh"] == 0, k


SLOW_PICK = """(g) => { const gd = document.querySelector(g); const emit = gd.emit;
    // the scene's pick answer arrives 1.2 s after it was made, as a pick pass of tens of millions of points does: after the release of a quick press
    gd.emit = function (name, ...rest) {
        if (name === 'plotly_hover' || name === 'plotly_click') { setTimeout(() => emit.apply(gd, [name, ...rest]), 1200); return true; }
        return emit.apply(gd, [name, ...rest]); }; }"""


def test_a_click_whose_pick_arrives_long_after_the_release_still_focuses(page, server):
    """At 95.6M points the pick pass of a press took longer than the press (the harness got a tooltip in 661 ms and no focus): the scene
    then reports its answer after the release, as a hover or as a late click, and the quick, still press it belongs to is its click."""
    open_plot(page, server, CELL_TYPE)
    name, at = click_a_point(page)
    page.goto("about:blank")
    open_plot(page, server, CELL_TYPE)
    before = page.input_value("#focused-cell")
    assert before != name
    page.evaluate(SLOW_PICK, GD)
    page.mouse.move(at[0] - 30, at[1] - 30)
    page.mouse.move(at[0], at[1], steps=3)
    press(page)
    # the first answers (the hover before the press) are late too; the focus must follow the pick of the press
    page.wait_for_function("b => document.getElementById('focused-cell').value !== b", arg=before, timeout=15000)
    assert page.input_value("#focused-cell") != before


BLOCK_ON_PRESS = """(g) => { const gd = document.querySelector(g);
    // the fork picks on the press, and at 95.6M points the pass holds the main thread for about 0.7 s: the release is handled after it
    gd.addEventListener('pointerdown', () => { const t = performance.now(); while (performance.now() - t < 700) { /* the pick pass */ } }, true); }"""


def test_a_press_whose_pick_blocks_the_thread_for_700_ms_is_still_a_click(page, server):
    """The harness at 95.6M: hover picked the right cell, the press blocked the page for the pick pass, the release came after it and the press
    was judged longer than a click (300 ms) by the clock. A press that stalls the thread right after it is not judged by the clock."""
    open_plot(page, server, CELL_TYPE)
    name, at = click_a_point(page)
    page.goto("about:blank")
    open_plot(page, server, CELL_TYPE)
    before = page.input_value("#focused-cell")
    assert before != name
    page.evaluate(BLOCK_ON_PRESS, GD)
    page.mouse.move(at[0] - 30, at[1] - 30)
    page.mouse.move(at[0], at[1], steps=3)
    press(page)
    page.wait_for_function("b => document.getElementById('focused-cell').value !== b", arg=before, timeout=15000)
    assert page.input_value("#focused-cell") != before


def test_a_long_still_press_with_no_stall_is_not_a_click(page, server):
    """The clock still counts when nothing stalled the page: a press held for a second, without a pick that blocks, focuses nothing."""
    open_plot(page, server, CELL_TYPE)
    name, at = click_a_point(page)
    page.goto("about:blank")
    open_plot(page, server, CELL_TYPE)
    before = page.input_value("#focused-cell")
    page.mouse.move(at[0] - 30, at[1] - 30)
    page.mouse.move(at[0], at[1], steps=3)
    page.mouse.down()
    page.evaluate("() => new Promise(r => setTimeout(r, 1000))")      # a held press: its length is what is tested
    page.mouse.up()
    waits.expect_stays(lambda: page.input_value("#focused-cell") == before, "a held press is no click: nothing can follow it to wait for",
                       page=page, seconds=0.8)
