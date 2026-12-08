"""A fitted 2D axis does not depend on the point size: the extent of all points plus a margin that is 5% of the span, or the radius
of the largest marker (the Size slider's maximum, 10 px) in a plot area under 220 px (fixed axis padding, design-090-axis-padding.md).

The range Plotly fits is given by autorangeoptions.minallowed / maxallowed (plot-make-helper.js fitBounds), so:
- the same plot at two point sizes fits the same range, and the range is [lo - m, hi + m] (m = 5% of the span);
- a size set by hand and a focus that moves draw no relayout and change no range;
- at the largest size the points at the data extremes lie 10 px inside every edge, in a small plot area too;
- a window resize draws every plot once (the ResizeObserver fit, not Plotly's own window handler as well).

LINUX-SENSITIVE: Plotly's layout numbers (margins, plot area sizes) differ a little between platforms; the checks below allow a hundredth of
a pixel and are exact where Plotly gives exact numbers, but a font metric change could move a plot area on the CI image.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_plot_options import A, B, GD, _cfgs, _change, _menu, _open, page, server  # noqa: E402,F401
from annzarro.tests.browser.waits import expect_stays  # noqa: E402

# the drawn range of plot A, its axis lengths and where the data extremes lie in px from each edge
MEASURE = """(id) => { const gd = (%s)(id), fl = gd._fullLayout;
  const traces = gd.data.filter(t => t.x && t.x.length > 1);
  const all = (k) => [].concat(...traces.map(t => Array.from(t[k]).filter(Number.isFinite)));
  const xs = all('x'), ys = all('y');
  const lo = (a) => a.reduce((m, v) => Math.min(m, v), Infinity), hi = (a) => a.reduce((m, v) => Math.max(m, v), -Infinity);
  const inside = (ax, a) => [Math.abs(ax.l2p(lo(a)) - ax.l2p(ax.range[0])), Math.abs(ax.l2p(hi(a)) - ax.l2p(ax.range[1]))];
  return { xr: fl.xaxis.range.slice(), yr: fl.yaxis.range.slice(), L: [fl.xaxis._length, fl.yaxis._length],
    extent: [[lo(xs), hi(xs)], [lo(ys), hi(ys)]], mx: inside(fl.xaxis, xs), my: inside(fl.yaxis, ys) }; }""" % GD
# Plotly's drawing calls and afterplots of every plot from now on, by tile
COUNT = """() => { window.__draw = {}; window.__after = {};
  const id = (gd) => gd.closest('.tile').dataset.tileId;
  for (const fn of ['relayout', 'react', 'newPlot']) { const o = Plotly[fn];
    Plotly[fn] = function (gd, ...a) { const k = id(gd); window.__draw[k] = (window.__draw[k] || 0) + 1; return o.call(this, gd, ...a); }; }
  for (const gd of document.querySelectorAll('.js-plotly-plot')) { const k = id(gd); window.__after[k] = 0; gd.on('plotly_afterplot', () => { window.__after[k] += 1; }); } }"""
COUNTS = "() => ({ draws: { ...window.__draw }, after: { ...window.__after } })"
SIZED = "(id) => { const gd = (%s)(id); return Math.abs(gd._fullLayout.width - gd.clientWidth) < 1 && Math.abs(gd._fullLayout.height - gd.clientHeight) < 1; }" % GD


def _fit(extent, span_share=0.05):
    lo, hi = extent
    return [lo - span_share * (hi - lo), hi + span_share * (hi - lo)]


def _open_with(page, server, size, equal=False, width=1500, height=1000):
    page.set_viewport_size({"width": width, "height": height})
    _open(page, server, _cfgs(extra_a={"equalAspect": equal, "autoPointSize": False, "pointSize": size}))
    page.wait_for_function(SIZED, arg=A)


def test_the_fitted_range_is_the_extent_plus_five_percent_at_any_point_size(page, server):
    seen = []
    for size in (2, 20):
        _open_with(page, server, size)
        m = page.evaluate(MEASURE, A)
        assert min(m["L"]) >= 220, m["L"]           # the 5% margin is the larger one here
        for axis, (rng, extent) in enumerate(zip((m["xr"], m["yr"]), m["extent"])):
            want = _fit(extent)
            assert all(abs(a - b) < 1e-9 * max(1.0, abs(b)) for a, b in zip(rng, want)), ("xy"[axis], size, rng, want)
        seen.append((m["xr"], m["yr"]))
    assert seen[0] == seen[1], "the same plot at two point sizes fits two ranges"


def test_a_size_set_by_hand_and_a_focus_that_moves_cost_no_relayout_and_move_no_range(page, server):
    _open_with(page, server, 2)
    before = page.evaluate(MEASURE, A)
    page.evaluate(COUNT)
    _menu(page, A, "points")
    _change(page, f"#point-size-input-{A}", 20)
    # a point of the plot is clicked: the focus moves to its cell
    spot = page.evaluate("""(id) => { const gd = (%s)(id), fl = gd._fullLayout, box = gd.getBoundingClientRect();
        const t = gd.data.find(t => t.x && t.x.length > 1);
        return [box.left + fl._size.l + fl.xaxis.l2p(t.x[3]), box.top + fl._size.t + fl.yaxis.l2p(t.y[3])]; }""" % GD, A)
    page.mouse.click(*spot)
    page.wait_for_function("(id) => { const gd = (%s)(id); return !!(gd && gd.data && gd.data.some(t => t.name === 'Focused Cell')); }" % GD, arg=A)
    same = lambda: (lambda m: m["xr"] == before["xr"] and m["yr"] == before["yr"])(page.evaluate(MEASURE, A)) and page.evaluate(COUNTS)["draws"].get(A, 0) == 0
    expect_stays(same, "a size set by hand and a focus that moves have no event to wait for: no relayout, the same range", page=page, seconds=1.0)


def test_the_points_at_the_extremes_lie_a_marker_radius_inside_the_edges_at_the_largest_size(page, server):
    for width in (1500, 820):                      # a plot area of 500 px, and one under 220 px
        _open_with(page, server, 20, width=width, height=700)
        m = page.evaluate(MEASURE, A)
        for edge in m["mx"] + m["my"]:
            assert edge >= 10 - 0.01, (width, m["L"], m["mx"], m["my"])


@pytest.mark.parametrize("equal", [False, True], ids=["free-aspect", "equal-aspect"])
def test_a_window_resize_draws_each_plot_once(page, server, equal):
    _open_with(page, server, 5, equal=equal)
    page.evaluate(COUNT)
    page.set_viewport_size({"width": 900, "height": 800})
    page.wait_for_function("(ids) => ids.every(id => window.__after[id] >= 1)", arg=[A, B])
    page.wait_for_function(SIZED, arg=A)
    # a second draw (Plotly's own window handler came about 160 ms later) has no event to wait for: the counts stay
    expect_stays(lambda: page.evaluate(COUNTS) == {"draws": {A: 1, B: 1}, "after": {A: 1, B: 1}},
                 "a settled plot has no event to wait for; it must stay at one relayout and one draw", page=page, seconds=1.5)


@pytest.mark.parametrize("equal", [False, True], ids=["free-aspect", "equal-aspect"])
def test_a_zoom_is_not_followed_by_a_relayout_of_the_bounds(page, server, equal):
    """Plotly drops autorangeoptions from the resolved layout of a zoomed axis: the bounds are compared against the layout as given."""
    _open_with(page, server, 5, equal=equal)
    page.evaluate(COUNT)
    x0, y0, w, h = page.evaluate("""(id) => { const gd = (%s)(id), r = gd.getBoundingClientRect(), s = gd._fullLayout._size;
        return [r.left + s.l, r.top + s.t, s.w, s.h]; }""" % GD, A)
    page.mouse.move(x0 + w * 0.4, y0 + h * 0.4)
    page.mouse.down()
    page.mouse.move(x0 + w * 0.5, y0 + h * 0.5, steps=5)
    page.mouse.up()
    page.wait_for_function("(id) => (%s)(id)._fullLayout.xaxis.autorange === false" % GD, arg=A)
    expect_stays(lambda: page.evaluate(COUNTS)["draws"].get(A, 0) == 0,
                 "a zoom has no event to wait for after it: nothing relayouts the bounds again", page=page, seconds=1.0)


def test_one_range_set_alone_under_equal_aspect_is_kept_and_the_other_axis_follows(page, server):
    """A link or the agentic layer may set one axis' range: with the other axis fitted between exact bounds Plotly widened the range that was set
    back to the fit. The range that was set wins, and the other axis takes the same centre at the scale the aspect asks."""
    _open_with(page, server, 5, equal=True)
    got = page.evaluate("""async (id) => { const gd = (%s)(id), fl = () => gd._fullLayout;
        const [a, b] = fl().xaxis.range, m = (a + b) / 2, w = (b - a) / 10, c = (fl().yaxis.range[0] + fl().yaxis.range[1]) / 2;
        await Plotly.relayout(gd, {'xaxis.range': [m - w / 2, m + w / 2]});
        await new Promise((r) => setTimeout(r, 300));
        const x = fl().xaxis.range, y = fl().yaxis.range;
        return { x, want: [m - w / 2, m + w / 2], yc: (y[0] + y[1]) / 2, c, ratio: (y[1] - y[0]) / (x[1] - x[0]) * fl().xaxis._length / fl().yaxis._length }; }""" % GD, A)
    assert all(abs(a - b) < 1e-9 for a, b in zip(got["x"], got["want"])), got
    assert abs(got["yc"] - got["c"]) < 1e-9 and abs(got["ratio"] - 1) < 1e-9, got
