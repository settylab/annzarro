"""A lasso or box selection that encloses nothing no longer makes the next redraw throw.

Plotly keeps a selection as a shape in ``layout.selections``; dragging its vertex edits it. A lasso of two points, then a
box dragged from one vertex onto the other, leaves a path of one point (``M p L p``). Plotly's ``castMultiPolygon`` reads
``a[3][1]`` of such a polygon in every later reselect (any restyle), and throws "Cannot read properties of undefined
(reading '1')". Seen as an intermittent pageerror in test_strict_csp_plots. The drags here are two events each (down, one move,
up), so the sequence is the same every time. static/js/utils/plot-selections.js removes the empty shape when it is stored.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plotly_traces import CASES, _link, _settle, playwright, server  # noqa: E402,F401

GD = "document.querySelector(`.tile[data-tile-id=\"${tile}\"] .js-plotly-plot`)"
BOX = """(tile) => { const r = document.querySelector(`.tile[data-tile-id="${tile}"] .js-plotly-plot .nsewdrag`).getBoundingClientRect();
  return {x: r.x, y: r.y, w: r.width, h: r.height}; }"""


def _rel(page, tile, js, arg=None):
    return page.evaluate(f"async ([tile, arg]) => {{ const gd = {GD}; {js} }}", [tile, arg])


def _drag(page, box, a, b):
    page.mouse.move(box["x"] + box["w"] * a[0], box["y"] + box["h"] * a[1])
    page.mouse.down()
    page.mouse.move(box["x"] + box["w"] * b[0], box["y"] + box["h"] * b[1])
    page.mouse.up()


@pytest.mark.parametrize("case", ["2d-categorical", "gene-plot"])
def test_a_selection_that_encloses_nothing_is_dropped_and_a_redraw_does_not_throw(server, case):
    root, store = server
    tile, panel, subset, want, _svg = CASES[case]
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1250, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(_link(root, store, tile, panel, subset))
            _settle(page, tile)
            box = page.evaluate(BOX, tile)
            for mode in ("lasso", "select"):
                _rel(page, tile, "await Plotly.relayout(gd, {dragmode: arg});", mode)
                _drag(page, box, (0.2, 0.2), (0.8, 0.8))
            # the shapes left in the layout all enclose something
            until(page, """([tile]) => { const gd = %s; return (gd.layout.selections || []).every(s => s.type !== 'path' || (s.path.match(/[ML]/g) || []).length >= 3); }""" % GD, [tile])
            # any redraw that selects again
            _rel(page, tile, "await Plotly.restyle(gd, {'marker.size': 4});")
            _rel(page, tile, "await Plotly.relayout(gd, {'xaxis.autorange': true});")
            assert errors == []
        finally:
            browser.close()
