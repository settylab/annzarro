"""The scattergl plot step, wrapped (static/js/utils/gl-scene.js), in the app, large-plot mode and the regular plot.

The committed 200-cell fixture, coloured by cell_type (a legend), served twice: with ``ui.defaults.large_plot_points``
lowered to 100 (all 200 cells draw large) and at 1000 (a regular plot).

1. A pan or zoom sends no positions to the GPU. WebGL uploads are counted at ``bufferData``/``bufferSubData``: a range
   relayout uploads nothing (before: every point, twice the bytes of its positions as float32 hi and lo, at every
   relayout). The canvas shows exactly what Plotly's own plot step draws at the same range.
2. A large plot keeps no second copy of its drawn positions: the Plotly fork (annzarro/perf-a) makes no calc positions for its
   Float32 traces and its scene options hold views of the traces' own arrays; the regular plot (hover) keeps Plotly's.
3. A category hidden and shown again with the legend (as a user clicks) is drawn in the scene: nothing uploaded, and
   the canvas, the legend, the traces' state and the axes are what the restyle draws (the old path, the module turned
   off), after the click and after a pan that follows it.
4. A group's colour set in the scene draws what a restyle of ``marker.color`` draws, legend swatch included, with
   nothing uploaded.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

TILE = '.tile[data-tile-id="cell-plot-a"]'
GD = TILE + " .js-plotly-plot"


@pytest.fixture(scope="module", params=["large", "regular"])
def server(request, tmp_path_factory):
    points = 100 if request.param == "large" else 1000
    root, proc, data = start_server(tmp_path_factory, config=f"ui:\n  defaults:\n    large_plot_points: {points}\n")
    yield request.param, root, str(data / "fixture_small.zarr")
    proc.terminate()
    proc.wait(10)


# every WebGL upload, in bytes
COUNT_UPLOADS = """() => {
    window.__glBytes = 0;
    for (const P of [WebGLRenderingContext.prototype, WebGL2RenderingContext.prototype]) {
        const data = P.bufferData, sub = P.bufferSubData;
        P.bufferData = function (t, d) { window.__glBytes += typeof d === 'number' ? d : (d ? d.byteLength : 0); return data.apply(this, arguments); };
        P.bufferSubData = function (t, o, d) { window.__glBytes += d ? d.byteLength : 0; return sub.apply(this, arguments); };
    }
}"""


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.add_init_script(f"({COUNT_UPLOADS})()")
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _link(root, store):
    plot = {"id": "cell-plot-a", "title": "A", "pointSize": 12, "pointOpacity": 1,
            "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "color": {"type": "obs", "key": "cell_type", "column": ""}}
    view = {"v": 1, "subset": None,
            "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-a", "controlsVisible": True}],
                       "controlState": {"cell-plot-a": True}, "panelConfigs": {"cell-plot-a": plot}}}
    enc = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


DRAWN = """([sel, large]) => { const g = document.querySelector(sel);
    const sc = g && g._fullLayout && g._fullLayout._plots && g._fullLayout._plots.xy && g._fullLayout._plots.xy._scene;
    return !!(sc && !sc.dirty && g.calcdata && g.querySelector('.legend .traces') && (!large || (g.__isLarge && g.__largeState && g.__largeState.index))); }"""

# The plot's WebGL canvas, read back after the next frames (Plotly's canvases keep their drawing buffer)
PIXELS = """async (sel) => {
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    const c = document.querySelector(sel).querySelector('canvas.gl-canvas-context');
    const t = document.createElement('canvas'); t.width = c.width; t.height = c.height;
    const x = t.getContext('2d'); x.drawImage(c, 0, 0);
    const d = x.getImageData(0, 0, t.width, t.height).data;
    let h = 0, painted = 0;
    for (let i = 0; i < d.length; i += 4) { if (d[i + 3]) painted++; h = (Math.imul(h, 31) + d[i] + 7 * d[i + 1] + 13 * d[i + 2] + 17 * d[i + 3]) >>> 0; }
    return { h, painted };
}"""

# What a legend change shows besides the canvas
STATE = """(sel) => { const g = document.querySelector(sel);
    return { visible: g.data.map(t => t.visible === undefined ? true : t.visible),
             full: g._fullData.map(t => t.visible),
             colors: g.data.map(t => t.marker && t.marker.color),
             legend: Array.from(g.querySelectorAll('.legend .traces')).map(n => [n.textContent, n.style.opacity,
                 (n.querySelector('.legendpoints path') || {style: {}}).style.fill]),
             x: g._fullLayout.xaxis.range.slice(), y: g._fullLayout.yaxis.range.slice() }; }"""

SCENE = "async (off) => { const S = await import('/static/js/utils/gl-scene.js'); S._setGlSceneDisabled(off); }"


def _open(page, server):
    mode, root, store = server
    page.goto(_link(root, store))
    until(page, DRAWN, [GD, mode == "large"], timeout=60)
    assert page.evaluate("(sel) => document.querySelector(sel).__isLarge === true", GD) is (mode == "large")


def _uploads(page):
    return page.evaluate("() => window.__glBytes")


def _relayout(page, ranges):
    page.evaluate("""async ([sel, r]) => { await Plotly.relayout(document.querySelector(sel), r); }""", [GD, ranges])


def _view(page, zoom, shift):
    """Ranges `zoom` times the shown span, the centre moved by `shift` of it."""
    return page.evaluate("""([sel, z, s]) => { const fl = document.querySelector(sel)._fullLayout;
        const at = (r) => { const c = (r[0] + r[1]) / 2 + s * (r[1] - r[0]), h = (r[1] - r[0]) / 2 * z; return [c - h, c + h]; };
        return { 'xaxis.range': at(fl.xaxis.range), 'yaxis.range': at(fl.yaxis.range) }; }""", [GD, zoom, shift])


def test_a_pan_or_zoom_sends_no_positions_to_the_gpu(page, server):
    _open(page, server)
    zoom, pan = _view(page, 0.8, 0), None
    before = _uploads(page)
    _relayout(page, zoom)
    pan = _view(page, 1, 0.1)
    _relayout(page, pan)
    assert _uploads(page) == before, "a range change uploaded GPU buffers"
    shown = page.evaluate(PIXELS, GD)
    assert shown["painted"] > 0
    # Plotly's own plot step at the same range draws the same pixels (and uploads the positions again); drawn anew,
    # since the large plot has given its positions up
    page.evaluate(SCENE, True)
    page.evaluate("async (sel) => { await Plotly.redraw(document.querySelector(sel)); }", GD)
    _relayout(page, zoom)
    _relayout(page, pan)
    assert page.evaluate(PIXELS, GD) == shown
    # The counter can see an upload. Plotly's own plot step no longer re-uploads unchanged positions (fork
    # annzarro/typed, 65b4dcc4e), so a data change is the control: one trace's x and y as new arrays (a new identity,
    # the same numbers) are uploaded again. A pan or zoom after it still uploads nothing.
    page.evaluate(SCENE, False)
    before = _uploads(page)
    page.evaluate("""async (sel) => { const g = document.querySelector(sel);
        const t = g.data.findIndex(d => d.x && d.x.length > 1);
        await Plotly.restyle(g, { x: [Float32Array.from(g.data[t].x)], y: [Float32Array.from(g.data[t].y)] }, [t]); }""", GD)
    assert _uploads(page) > before, "a data change uploads (the check below can see an upload)"
    _relayout(page, zoom)
    after_data = _uploads(page)
    _relayout(page, pan)
    _relayout(page, zoom)
    assert _uploads(page) == after_data, "a range change after the data change uploaded GPU buffers"


# A large plot's traces in the scene (Plotly fork annzarro/perf-a): per trace, whether the calc kept positions of its own, and
# what its scene options hold: views of the trace's own x and y (the same buffer range, no copy), nothing, or something else
VIEWS = """(sel) => { const g = document.querySelector(sel); const sc = g._fullLayout._plots.xy._scene;
    const same = (v, a) => !!v && ArrayBuffer.isView(v) && v.buffer === a.buffer && v.byteOffset === a.byteOffset && v.length === a.length;
    return g.calcdata.map((cd) => { const t = cd[0].t, tr = cd[0].trace;
        const p = sc.markerOptions[t.index] && sc.markerOptions[t.index].positions;
        return { points: tr.meta === 'az-points', noCalcPositions: t.positions === undefined || tr.meta !== 'az-points',
                 holds: p === undefined || p === null ? 'none' : same(p.x, tr.x) && same(p.y, tr.y) ? 'views' : 'other' }; }); }"""


def _views_only(got):
    """Every point trace: no calc positions, its scene options views of its own x and y; every other option: no positions."""
    assert got and any(t["points"] for t in got), got
    for t in got:
        assert t["noCalcPositions"], t
        assert t["holds"] == ("views" if t["points"] else "none"), t


def test_a_large_plot_keeps_no_second_copy_of_its_positions(page, server):
    """A large plot (Float32 x and y, no hover): the Plotly fork makes no calc positions for its point traces, and the scene
    options hold views of the traces' own arrays, so nothing beside the plot's X and Y holds the positions (before the fork,
    gl-scene.js gave Plotly's copies up once uploaded). The regular plot (hover, plain arrays) keeps Plotly's positions, and
    they are the trace's numbers."""
    mode = server[0]
    _open(page, server)
    if mode == "large":
        _views_only(page.evaluate(VIEWS, GD))
        return
    held = page.evaluate("""(sel) => document.querySelector(sel)._fullLayout._plots.xy._scene.markerOptions
        .map(o => !!(o && o.positions))""", GD)
    assert all(held), "the regular plot (hover) keeps them"
    same = page.evaluate("""(sel) => document.querySelector(sel).calcdata.every((cd) => { const t = cd[0].t;
        if (!t || !t.x) return true; const p = t.positions;
        const same = (a, v) => Object.is(a, v === undefined ? NaN : v);
        for (let i = 0; i < t.x.length; i++) if (!same(p[2 * i], t.x[i]) || !same(p[2 * i + 1], t.y[i])) return false; return true; })""", GD)
    assert same


def test_a_recalc_builds_new_positions_and_the_large_plot_gives_them_up_again(page, server):
    """A restyle that makes Plotly calculate again (a trace attribute with editType calc): a large plot's point traces still have
    no calc positions and their scene options views of the traces' own arrays (nothing uploaded again: the fork knows the buffer
    range); a regular plot (hover) builds fresh options with positions and keeps them."""
    mode = server[0]
    _open(page, server)
    held = """(sel) => document.querySelector(sel)._fullLayout._plots.xy._scene.markerOptions.map(o => !!(o && o.positions))"""
    page.evaluate("() => { window.__glBytes = 0; }")
    page.evaluate("""(sel) => { const g = document.querySelector(sel); return window.Plotly.restyle(g, { 'marker.opacity': 0.5 }); }""", GD)
    until(page, "(sel) => document.querySelector(sel).data.every((t) => t.meta === 'az-legend' || !t.marker || t.marker.opacity === 0.5)", GD)
    until(page, "(sel) => { const sc = document.querySelector(sel)._fullLayout._plots.xy._scene; return !!sc && !sc.dirty; }", GD)
    if mode == "large":
        _views_only(page.evaluate(VIEWS, GD))
        n = page.evaluate("(sel) => document.querySelector(sel).data.reduce((s, t) => s + (t.meta === 'az-points' ? t.x.length : 0), 0)", GD)
        assert _uploads(page) < 8 * n, f"the recalc uploaded {_uploads(page)} B; the positions are {8 * n} B"
        return
    assert all(page.evaluate(held, GD))
    # and the plot still reads as before: hover sees the same cells
    assert page.evaluate("""(sel) => document.querySelector(sel).calcdata.every((cd) => { const t = cd[0].t; return !t || !t.x || t.positions.length === 2 * t.x.length; })""", GD)


def _toggle(page, name):
    """Click a legend entry, as a user does (legend-levels.js waits Plotly's double-click delay, then hides or shows)."""
    page.evaluate("""([sel, name]) => { const g = document.querySelector(sel);
        const item = Array.from(g.querySelectorAll('.legend .traces')).find(n => n.textContent.trim() === name);
        item.querySelector('.legendtoggle').dispatchEvent(new MouseEvent('mouseup', {bubbles: true})); }""", [GD, name])


def _legend_run(page, name):
    """Hide `name` with the legend, pan, show it again: the state and canvas after each step, and the bytes uploaded."""
    out = [[page.evaluate(STATE, GD), page.evaluate(PIXELS, GD)]]
    start = _uploads(page)
    _toggle(page, name)
    until(page, """([sel, n]) => document.querySelector(sel).data.some(t => t.name === n && t.visible === 'legendonly')""", [GD, name])
    out.append([page.evaluate(STATE, GD), page.evaluate(PIXELS, GD)])
    _relayout(page, _view(page, 1, 0.05))
    out.append([page.evaluate(STATE, GD), page.evaluate(PIXELS, GD)])
    _toggle(page, name)
    until(page, """([sel, n]) => document.querySelector(sel).data.every(t => t.name !== n || t.visible !== 'legendonly')""", [GD, name])
    out.append([page.evaluate(STATE, GD), page.evaluate(PIXELS, GD)])
    return out, _uploads(page) - start


def test_a_legend_click_hides_and_shows_in_the_scene_as_the_restyle_did(page, server):
    _open(page, server)
    # a view of its own (fixed ranges): Plotly refits autoranged axes on a visibility restyle, the scene path then restyles
    _relayout(page, _view(page, 0.9, 0))
    name = page.evaluate("(sel) => document.querySelector(sel).querySelector('.legend .traces').textContent.trim()", GD)
    home = page.evaluate("(sel) => { const fl = document.querySelector(sel)._fullLayout; return {'xaxis.range': fl.xaxis.range.slice(), 'yaxis.range': fl.yaxis.range.slice()}; }", GD)
    scene, sent = _legend_run(page, name)
    assert sent == 0, "the legend click uploaded GPU buffers"
    assert scene[1][0]["full"].count("legendonly") >= 1
    assert scene[1][1]["painted"] < scene[0][1]["painted"], "the hidden category's points are still drawn"
    # the old path: Plotly.restyle of visible, from the same view
    page.evaluate(SCENE, True)
    _relayout(page, home)
    restyled, sent_before = _legend_run(page, name)
    assert sent_before > 0, "the restyle uploads every point again (the check above can see an upload)"
    for step, (got, want) in enumerate(zip(scene, restyled)):
        assert got[0] == want[0], f"step {step}: traces, legend or axes differ from the restyle's"
        assert got[1] == want[1], f"step {step}: the canvas differs from the restyle's"


def test_a_group_colour_set_in_the_scene_draws_as_the_restyle(page, server):
    _open(page, server)
    _relayout(page, _view(page, 0.9, 0))
    recolour = """async ([sel, path, colour]) => { const g = document.querySelector(sel);
        const S = await import('/static/js/utils/gl-scene.js');
        const name = g.querySelector('.legend .traces').textContent.trim();
        const at = []; g.data.forEach((t, i) => { if (t.name === name) at.push(i); });
        const colors = at.map(() => colour || g.data[at[0]].__azWas);
        at.forEach((i) => { if (!g.data[i].__azWas) g.data[i].__azWas = g.data[i].marker.color; });
        if (path === 'scene') return S.setGlColors(g, at, colors);
        await Plotly.restyle(g, { 'marker.color': colors }, at); return true; }"""
    start = _uploads(page)
    assert page.evaluate(recolour, [GD, "scene", "rgb(250, 10, 120)"]) is True
    assert _uploads(page) == start, "the colour change uploaded GPU buffers"
    scene = [page.evaluate(STATE, GD), page.evaluate(PIXELS, GD)]
    assert scene[0]["colors"].count("rgb(250, 10, 120)") >= 2, "the group's points and its legend entry"
    # back, and the same change through Plotly.restyle (the module off), at the same view
    assert page.evaluate(recolour, [GD, "scene", None]) is True
    page.evaluate(SCENE, True)
    page.evaluate(recolour, [GD, "restyle", "rgb(250, 10, 120)"])
    restyled = [page.evaluate(STATE, GD), page.evaluate(PIXELS, GD)]
    assert _uploads(page) > start, "the restyle uploads every point again (the check above can see an upload)"
    assert scene[0] == restyled[0], "traces, legend or axes differ from the restyle's"
    assert scene[1] == restyled[1], "the canvas differs from the restyle's"


def test_scene_colours_are_the_ones_plotly_gives_its_scene(page, server):
    """sceneColor (what setGlColors gives the scene) against Plotly's own calc of a one-point trace in that colour."""
    _open(page, server)
    got = page.evaluate("""async () => { const S = await import('/static/js/utils/gl-scene.js');
        const colours = ['#123456', '#abc', '#FFFFFF', '#000000', 'rgb(18, 52, 86)', 'rgb(255,255,255)', 'rgb(0, 0, 0)',
            'rgba(18, 52, 86, 0.5)', 'rgba(255, 255, 255, 0.3)', 'rgba(0, 0, 0, 0)', 'rgba(1, 1, 1, 1)', 'rgb(1, 0, 254)',
            'rgb(1, 2, 3, 0.5)', 'rgb(1.5, 2.7, 300)'];
        // every hue of the default category palette, and more
        for (let h = 0; h < 360; h += 7) colours.push(`hsl(${h}, 65%, 55%)`, `hsl(${h}, 30%, 80%)`, `hsla(${h}, 100%, 25%, 0.6)`);
        colours.push('hsl(0, 0%, 0%)', 'hsl(0, 0%, 100%)', 'hsl(300, 50%, 50%)');
        const div = document.createElement('div'); document.body.appendChild(div);
        const out = [];
        for (const c of colours) {
            await Plotly.newPlot(div, [{ type: 'scattergl', mode: 'markers', x: [1], y: [1], marker: { color: c } }]);
            const o = div._fullLayout._plots.xy._scene.markerOptions[0];
            out.push([c, Array.from(o.color), Array.from(S.sceneColor(c))]);
        }
        Plotly.purge(div); div.remove();
        return out; }""")
    assert all(plotly == ours for _, plotly, ours in got), got
