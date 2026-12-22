"""Plotly's toolbar sits at the top right corner of the plotting area, clear of the legend and colour bar.

Plot A is coloured by a category (legend), plot B by total counts (colour bar), both with a thin top
margin and a full-height colour bar, so that the figure's top right corner is where a legend or bar
placed on the right reaches. Wherever the legend or bar is put (right, left, top, bottom) the toolbar
lies inside the plotting area's top right and intersects neither, and it stays there after the window
is resized. The same holds in 3D and in large-plot mode (the 200-cell fixture served with a lowered
large_plot_points).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json

import pytest
from annzarro.tests.browser.settle import wait_state  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_render_drift import borrowed, browser  # noqa: E402,F401 (the module's browser)
from annzarro.tests.browser.test_memory_guard import _serve
from annzarro.tests.browser.test_plot_options import A, B, DRAWN, GD, _cfgs, _link, _menu, playwright  # noqa: F401

THIN = {"marginsUnlinked": True, "margins": {"t": 8, "b": 60, "l": 60, "r": 80}, "colorbarLength": 1}

# the toolbar's box against the plot area's (the axes, or the 3D scene) and a legend's / colour bar's
BOXES = """([id, what]) => {
    const gd = (%s)(id), g = gd.getBoundingClientRect(), L = gd._fullLayout;
    const box = (r) => ({ l: r.left - g.left, r: r.right - g.left, t: r.top - g.top, b: r.bottom - g.top });
    const bar = box(gd.querySelector('.modebar').getBoundingClientRect());
    let area = { l: L._size.l, r: L._size.l + L._size.w, t: L._size.t, b: L._size.t + L._size.h };
    if (L.scene) {
        const d = L.scene.domain;
        area = { l: area.l + d.x[0] * L._size.w, r: area.l + d.x[1] * L._size.w,
                 t: L._size.t + (1 - d.y[1]) * L._size.h, b: L._size.t + (1 - d.y[0]) * L._size.h };
    }
    const el = gd.querySelector(what);
    const o = el ? box(el.getBoundingClientRect()) : null;
    const hit = !!o && bar.l < o.r && o.l < bar.r && bar.t < o.b && o.t < bar.b;
    return { bar, area, other: o, hit, width: g.width };
}""" % GD


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def large(tmp_path_factory):
    root, proc = _serve(tmp_path_factory, "ui:\n  defaults:\n    large_plot_points: 100\n")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(browser):
    with borrowed(browser) as pw:
        own = pw.chromium.launch()
        page = own.new_page(viewport={"width": 1500, "height": 1000})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        yield page
        assert not errors, errors
        own.close()


SCENE = """(id) => { const gd = (%s)(id); return !!(gd && gd._fullLayout && gd._fullLayout.scene && gd.data && gd.data.length); }""" % GD


# every plot's toolbar, legend, colour bar, axes and size: what these tests measure, and what still moves after a change
PLOTS = """() => [...document.querySelectorAll('.js-plotly-plot')].map((g) => {
    const L = g._fullLayout, r = (s) => { const e = g.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height]; };
    return L && [L.width, L.height, L._size, r('.modebar'), r('.legend'), r('.colorbar'), r('.xtick'), r('.g-xtitle')]; })"""


def _rest(page, ready="(s) => true"):
    """The plots at rest: nothing due, and nothing measured here still moving."""
    wait_state(page, PLOTS, ready)


def _open(page, root, cfgs):
    page.goto(_link(root, cfgs))
    for pid, cfg in cfgs.items():
        page.wait_for_function(SCENE if cfg.get("z") else DRAWN, arg=pid, timeout=60000)
    _rest(page)
    page.wait_for_selector(f".tile[data-tile-id='{A}'] .modebar", state="attached")


def _boxes(page, pid, what):
    """The boxes once the plots have come to rest (a placement change redraws a moment later)."""
    _rest(page)
    return page.evaluate(BOXES, [pid, what])


def _choose(page, pid, control, side):
    """Choose a legend or colour bar position, and wait until the drawn plot has it (the default is chosen already)."""
    page.select_option(f"#{control}-{pid}", side)
    key = "legend" if control == "legend-position" else "colorbar"
    until(page, """([id, key, side]) => { const g = (%s)(id);
        const o = key === 'legend' ? g._fullLayout.legend : (g._fullData.map((t) => t.marker && t.marker.colorbar).find(Boolean));
        if (!o) return false;
        const flat = key === 'legend' ? o.orientation === 'h' : o.orientation === 'h';
        return side === 'top' ? flat && o.y >= 1 : side === 'bottom' ? flat && o.y <= 0 : side === 'left' ? !flat && o.x <= 0 : !flat && o.x >= 1; }""" % GD,
          [pid, key, side])
    _rest(page)


def _resize(page, w, h):
    """Another window size, and every plot fitted to it."""
    before = page.evaluate(PLOTS)
    page.set_viewport_size({"width": w, "height": h})
    wait_state(page, PLOTS, "(s) => s.every((g, i) => g && (g[0] !== %s[i][0] || g[1] !== %s[i][1]))" % ((json.dumps(before),) * 2))


def _in_corner(got):
    """Inside the plot area, against its top right corner (the toolbar's own 2 px inset and group padding)."""
    bar, area = got["bar"], got["area"]
    return (bar["b"] - bar["t"] < 40                      # one row of buttons, not wrapped
            and bar["r"] <= area["r"] + 1 and bar["t"] >= area["t"] - 1 and bar["l"] >= area["l"]
            and abs(bar["r"] - area["r"]) <= 6 and abs(bar["t"] - area["t"]) <= 6)


def _open_legend_section(page, pid):
    if not page.query_selector(f"details[data-panel='{pid}']"):
        page.click(f"#aesthetics-menu-btn-{pid}")
        page.wait_for_selector(f"details[data-panel='{pid}']", state="visible")
    for d in page.query_selector_all(f"details[data-panel='{pid}']"):
        if "legend" in d.query_selector("summary").text_content().lower() and not d.evaluate("e => e.open"):
            d.query_selector("summary").click()


def test_toolbar_is_in_the_plot_areas_top_right_for_a_right_legend_and_colour_bar(page, server):
    _open(page, server, _cfgs(THIN, THIN))
    for pid, what in ((A, ".legend"), (B, ".colorbar")):
        got = _boxes(page, pid, what)
        assert got["other"] and _in_corner(got) and not got["hit"], (pid, got)


@pytest.mark.parametrize("side", ["right", "left", "top", "bottom"])
def test_legend_anywhere_leaves_the_toolbar_in_the_corner(page, server, side):
    _open(page, server, _cfgs(THIN, THIN))
    _open_legend_section(page, A)
    _choose(page, A, "legend-position", side)
    got = _boxes(page, A, ".legend")
    assert got["other"] and _in_corner(got) and not got["hit"], (side, got)


# the colour bar's, the x-axis tick labels' and title's boxes against the axes' and the figure's
BAR = """([id, what]) => {
    const gd = (%s)(id), g = gd.getBoundingClientRect(), L = gd._fullLayout, s = L._size;
    const box = (el) => { const r = el.getBoundingClientRect(); return { l: r.left - g.left, r: r.right - g.left, t: r.top - g.top, b: r.bottom - g.top }; };
    const axes = { l: s.l, r: s.l + s.w, t: s.t, b: s.t + s.h };
    const meets = (a, b) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;
    // what is drawn of the bar (gradient, tick labels, title), not its padding box
    const parts = [...gd.querySelectorAll('.colorbar .cbfills, .colorbar .cbaxis, .colorbar .cbtitle')].map(box);
    const bar = { l: Math.min(...parts.map(p => p.l)), r: Math.max(...parts.map(p => p.r)),
                  t: Math.min(...parts.map(p => p.t)), b: Math.max(...parts.map(p => p.b)) };
    const xs = [...gd.querySelectorAll('.xtick text, .g-xtitle')].map(box);
    return { bar, axes, onAxes: meets(bar, axes), onXAxisText: xs.some(x => meets(bar, x)), nXText: xs.length,
             inFigure: bar.l >= 0 && bar.t >= 0 && bar.r <= g.width && bar.b <= g.height };
}""" % GD


@pytest.mark.parametrize("side", ["right", "left", "top", "bottom"])
def test_colour_bar_anywhere(page, server, side):
    # the thin margin (8 px) is what Plotly's auto margin has to make room from
    _open(page, server, _cfgs(THIN, THIN))
    _open_legend_section(page, B)
    _choose(page, B, "colorbar-position", side)
    got = _boxes(page, B, ".colorbar")
    assert got["other"] and _in_corner(got) and not got["hit"], (side, got)
    bar = page.evaluate(BAR, [B, ".colorbar"])
    assert bar["nXText"] and not bar["onAxes"] and not bar["onXAxisText"] and bar["inFigure"], (side, bar)


LEGEND = """([id]) => {
    const gd = (%s)(id), g = gd.getBoundingClientRect(), L = gd._fullLayout, s = L._size;
    const box = (el) => { const r = el.getBoundingClientRect(); return { l: r.left - g.left, r: r.right - g.left, t: r.top - g.top, b: r.bottom - g.top }; };
    const axes = { l: s.l, r: s.l + s.w, t: s.t, b: s.t + s.h };
    const meets = (a, b) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;
    const leg = box(gd.querySelector('.legend'));
    const xs = [...gd.querySelectorAll('.xtick text, .g-xtitle')].map(box);
    return { leg, axes, onAxes: meets(leg, axes), onXAxisText: xs.some(x => meets(leg, x)), nXText: xs.length,
             inFigure: leg.l >= 0 && leg.t >= 0 && leg.r <= g.width && leg.b <= g.height };
}""" % GD


def _settled(page, pid, expr, arg):
    _rest(page)
    return page.evaluate(expr, arg)


@pytest.mark.parametrize("height", [1000, 640])
@pytest.mark.parametrize("side", ["top", "bottom"])
def test_a_top_or_bottom_legend_clears_the_axes_and_their_text(page, server, side, height):
    page.set_viewport_size({"width": 1500, "height": height})
    _open(page, server, _cfgs({"legendPosition": side}, {}))
    got = _settled(page, A, LEGEND, [A])
    assert got["nXText"] and not got["onAxes"] and not got["onXAxisText"] and got["inFigure"], (side, height, got)
    got = _boxes(page, A, ".legend")
    # a top legend takes the strip above the axes, so the toolbar is inside the corner; a bottom one leaves the strip free, so
    # the toolbar is above the axes: each exactly, never either
    placed = _in_corner(got) if side == "top" else _above(got)
    assert placed and not got["hit"], (side, height, got)


def test_a_bottom_legend_stays_clear_after_a_resize(page, server):
    _open(page, server, _cfgs({"legendPosition": "bottom"}, {}))
    for w, h in ((1100, 800), (1500, 640), (900, 1000)):
        _resize(page, w, h)
        got = _settled(page, A, LEGEND, [A])
        assert not got["onAxes"] and not got["onXAxisText"] and got["inFigure"], (w, h, got)


@pytest.mark.parametrize("side", ["top", "bottom"])
def test_a_top_or_bottom_colour_bar_is_whole_in_an_export(page, server, side):
    _open(page, server, _cfgs(THIN, {**THIN, "colorbarPosition": side, "legendPosition": side}))
    got = page.evaluate("""async (id) => {
        const gd = (%s)(id);
        const svg = await Plotly.toImage(gd, { format: 'svg', width: 1200, height: 800 });
        const host = document.createElement('div');
        host.style.cssText = 'position:fixed;left:0;top:0;width:1200px;height:800px;opacity:0;pointer-events:none';
        host.innerHTML = decodeURIComponent(svg.slice(svg.indexOf(',') + 1));
        document.body.appendChild(host);
        const root = host.querySelector('svg').getBoundingClientRect(), bar = host.querySelector('.colorbar').getBoundingClientRect();
        host.remove();
        return { top: bar.top - root.top, bottom: root.bottom - bar.bottom, left: bar.left - root.left, right: root.right - bar.right };
    }""" % GD, B)
    assert min(got.values()) >= 0, (side, got)


def test_toolbar_stays_in_the_corner_after_a_resize(page, server):
    _open(page, server, _cfgs(THIN, THIN))
    for w, h in ((1100, 800), (1500, 1000), (900, 700)):
        _resize(page, w, h)
        for pid, what in ((A, ".legend"), (B, ".colorbar")):
            got = _boxes(page, pid, what)
            assert _in_corner(got) and not got["hit"], (w, h, pid, got)


def test_3d_plot_toolbar_is_in_the_scene_corner(page, server):
    z = {"z": {"type": "obsm", "key": "X_umap", "column": "1"}}
    _open(page, server, _cfgs({**THIN, **z}, THIN))
    _open_legend_section(page, A)
    for side in ("right", "left", "top"):
        _choose(page, A, "legend-position", side)
        got = _boxes(page, A, ".legend")
        assert _in_corner(got) and not got["hit"], (side, got)


def test_large_plot_toolbar_is_in_the_corner(page, large):
    page.goto(_link(large, {A: _cfgs(THIN, THIN)[A]}))
    page.wait_for_function("() => { const g = document.querySelector('.js-plotly-plot'); return !!(g && g.__isLarge && g._fullLayout); }",
                           timeout=60000)
    got = _boxes(page, A, ".legend")
    assert _in_corner(got) and not got["hit"], got


@pytest.mark.parametrize("side", ["top", "bottom"])
def test_large_plot_colour_bar_clears_the_axes_and_the_toolbar(page, large, side):
    cfg = _cfgs(THIN, {**THIN, "colorbarPosition": side, "legendPosition": side})[B]
    page.goto(_link(large, {B: cfg}))
    page.wait_for_function("() => { const g = document.querySelector('.js-plotly-plot'); return !!(g && g.__isLarge && g._fullLayout); }",
                           timeout=60000)
    got = _boxes(page, B, ".colorbar")
    assert _in_corner(got) and not got["hit"], (side, got)
    bar = page.evaluate(BAR, [B, ".colorbar"])
    assert not bar["onAxes"] and not bar["onXAxisText"] and bar["inFigure"], (side, bar)


@pytest.mark.parametrize("side", ["top", "bottom"])
def test_large_plot_legend_clears_the_axes_and_their_text(page, large, side):
    page.goto(_link(large, {A: _cfgs({**THIN, "marginsUnlinked": False, "legendPosition": side}, {})[A]}))
    page.wait_for_function("() => { const g = document.querySelector('.js-plotly-plot'); return !!(g && g.__isLarge && g._fullLayout); }",
                           timeout=60000)
    got = _settled(page, A, LEGEND, [A])
    assert got["nXText"] and not got["onAxes"] and not got["onXAxisText"] and got["inFigure"], (side, got)


# ------------------------------------------------------------------ the default margins: above the axes, never over the data

def _above(got):
    """Directly above the plot area, against its right edge: in the top margin, over no data."""
    bar, area = got["bar"], got["area"]
    return (bar["b"] - bar["t"] < 40 and bar["b"] <= area["t"] + 1 and abs(bar["r"] - area["r"]) <= 6 and bar["t"] >= 0)


def test_with_the_default_margins_the_toolbar_sits_above_the_axes_not_over_the_data(page, server):
    _open(page, server, _cfgs({}, {}))
    for pid, what in ((A, ".legend"), (B, ".colorbar")):
        got = _boxes(page, pid, what)
        assert got["other"] and _above(got) and not got["hit"], (pid, got)


def test_a_legend_on_top_takes_the_strip_so_the_toolbar_goes_inside_the_corner(page, server):
    _open(page, server, _cfgs({}, {}))
    _open_legend_section(page, A)
    page.select_option(f"#legend-position-{A}", "top")
    until(page, "(id) => { const l = (%s)(id).layout.legend; return !!l && l.orientation === 'h' && l.y >= 1; }" % GD, A)
    got = _boxes(page, A, ".legend")                      # settles: a placement change redraws a moment later
    assert got["other"] and _in_corner(got) and not got["hit"], got
