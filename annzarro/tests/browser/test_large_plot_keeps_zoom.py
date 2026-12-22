"""Large-plot mode keeps the zoom when a setting of the plot changes.

The committed 200-cell fixture is served with ``ui.defaults.large_plot_points``
lowered to 100, coloured by a number (so there is a colour map). The user
zooms, then changes the colour map, reverses it, changes the point size and
toggles the legend: the axes stay where they were put, as in the regular plot.
A double click still resets the zoom, and the address records the zoom: a
page opened from it shows the same view.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest
from annzarro.tests.browser.map_picker import pick_map
from annzarro.tests.browser.settle import wait_state
from annzarro.tests.browser.test_cell_gene_plot_options import open_point_size  # noqa: E402  (the point size is in Plot options since WP-5b)

from annzarro.tests.browser.test_large_plot_subset_roundtrip import server, GD, playwright  # noqa: F401
from annzarro.tests.browser.test_large_plot_legend_hidden import READY  # noqa: F401
from annzarro.tests.browser.test_render_drift import borrowed, browser  # noqa: F401 (the module's browser)
from annzarro.tests.browser.test_large_plot_legend_off import _link

PID = "cell-plot-a"
RANGES = """() => { const l = document.querySelector('%s')._fullLayout;
  return [Array.from(l.xaxis.range).map(Number), Array.from(l.yaxis.range).map(Number)]; }""" % GD


@pytest.fixture
def page(browser):
    with borrowed(browser) as pw:
        own = pw.chromium.launch()
        page = own.new_page(viewport={"width": 1400, "height": 900})
        page.another = lambda: own.new_page(viewport={"width": 1400, "height": 900})     # a context of its own
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        yield page
        assert not page.errors, page.errors


def _close(a, b, tol=1e-3):
    return all(abs(p - q) < tol * max(1, abs(q)) for r, s in zip(a, b) for p, q in zip(r, s))


# the large plot's drawing: the axes' ranges, each bin's point size, and the colour layer's map and bar
DRAWING = """() => { const g = document.querySelector('%s'); const l = g && g._fullLayout;
  return l && [Array.from(l.xaxis.range).map(Number), Array.from(l.yaxis.range).map(Number),
    (g.data || []).map((t) => [t.marker && t.marker.size, t.marker && t.marker.showscale, t.marker && JSON.stringify(t.marker.colorscale)]),
    document.querySelectorAll('.az-wait[data-state=working]').length]; }""" % GD
INDEX_NEW = """g.__largeState.index !== window.__azIndex"""


def _rest(page, change="true"):
    """Wait until the large plot is ready, `change` (JS, with the graph as `g`) holds and its drawing has come to rest."""
    wait_state(page, DRAWING, "(s) => { const g = document.querySelector('%s'); return !!s && !s[3] && (%s)() && !!(%s); }"
               % (GD, READY, change))
    return page.evaluate(RANGES)


def _expect_new_index(page):
    """Before an action that rebuilds the point index, so that the wait after it can tell."""
    page.evaluate("() => { window.__azIndex = document.querySelector('%s').__largeState.index; }" % GD)


def _zoom(page):
    x, y = page.evaluate(RANGES)
    view = [[x[0] + (x[1] - x[0]) / 4, x[1] - (x[1] - x[0]) / 4], [y[0] + (y[1] - y[0]) / 4, y[1] - (y[1] - y[0]) / 4]]
    page.evaluate("""([x, y]) => Plotly.relayout(document.querySelector('%s'),
        {'xaxis.range[0]': x[0], 'xaxis.range[1]': x[1], 'yaxis.range[0]': y[0], 'yaxis.range[1]': y[1]})""" % GD, view)
    _rest(page)
    return view, (x, y)


@pytest.mark.parametrize("extra", [{}, {"flipY": True}, {"flipX": True}], ids=["plain", "flipY", "flipX"])
def test_zoom_survives_settings_changes_and_resets_on_double_click(page, server, extra):
    # a flipped axis is drawn with autorange 'reversed', which Plotly lets win over a range
    page.goto(_link(server, key="total_counts", **extra))
    page.wait_for_function(READY, timeout=60000)
    _rest(page)
    before = page.evaluate("() => location.hash")
    view, fitted = _zoom(page)
    assert not _close(view, fitted)

    # the address records the zoom: a link made from it opens at the same view
    page.wait_for_function("(old) => location.hash !== old", arg=before, timeout=15000)
    # (the address is written by a timer the wait does not count: the page opened from it is compared with the zoom)
    href = wait_state(page, "() => location.href")
    page2 = page.another()
    page2.on("pageerror", lambda e: page.errors.append(str(e)))
    page2.goto(href)
    page2.wait_for_function(READY, timeout=60000)
    assert _close(_rest(page2), view), "the address did not record the zoom"
    page2.close()

    # a colour map, then reversed
    _expect_new_index(page)
    pick_map(page, PID, "Blues")
    assert _close(_rest(page, INDEX_NEW + " && g.data.some(t => t.marker.colorscale === 'Blues' || JSON.stringify(t.marker.colorscale) === '\"Blues\"')"), view), \
        "the colour map reset the zoom"
    _expect_new_index(page)
    page.click(f"#reverse-colormap-{PID}")
    assert _close(_rest(page, INDEX_NEW), view), "Reverse reset the zoom"

    # a point size
    open_point_size(page, PID)
    page.evaluate("() => { window.__azSize = document.querySelector('%s').data[0].marker.size; }" % GD)
    page.fill(f"#point-size-input-{PID}", "12")     # (not near the automatic size, which a typed value snaps to)
    page.dispatch_event(f"#point-size-input-{PID}", "change")
    assert _close(_rest(page, "g.data[0].marker.size !== window.__azSize"), view), "the point size reset the zoom"
    page.keyboard.press("Escape")       # Plot options (where the point size is) closed, to open it at Legend below
    page.wait_for_selector("[data-popover='plot-options']", state="detached")

    # the legend (the colour bar) off and on
    page.click(f"#aesthetics-menu-btn-{PID}")
    page.wait_for_selector(f"details[data-panel='{PID}']", state="visible")
    page.click(f"details[data-panel='{PID}'][data-section='legend'] summary")
    _rest(page)
    for on in (False, True):
        page.evaluate("""([id, on]) => { const b = document.getElementById('show-legend-' + id);
            b.checked = on; b.dispatchEvent(new Event('change', { bubbles: true })); }""", [PID, on])
        shown = "g.data.some(t => t.marker.showscale === %s)" % ("true" if on else "false")
        assert _close(_rest(page, shown), view), f"showing the legend ({on}) reset the zoom"

    # double click is still the way back to the fitted axes
    box = page.query_selector(GD + " .nsewdrag").bounding_box()
    page.mouse.dblclick(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    # (the fitted ranges are not compared: the menu opened above took room from the plot)
    wider = "Math.abs(g._fullLayout.xaxis.range[1] - g._fullLayout.xaxis.range[0]) > %r" % (1.5 * abs(view[0][1] - view[0][0]))
    try:
        after = _rest(page, wider)
    except playwright.TimeoutError:
        after = page.evaluate(RANGES)   # the assertion below says it
    for axis in (0, 1):
        assert abs(after[axis][1] - after[axis][0]) > 1.5 * abs(view[axis][1] - view[axis][0]), \
            "a double click no longer resets the zoom"
