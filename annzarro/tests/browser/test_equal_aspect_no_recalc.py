"""Equal aspect on a large or regular Cell Plot: a pan or zoom is not a recalc, and the aspect stays exact.

Equal aspect is Plotly's ``scaleanchor`` constraint. Stock Plotly forces a full calc on every relayout that alters the
range of an axis of a constraint group, so a pan or zoom of an Equal-aspect scattergl plot rebuilt and re-uploaded every
point. The plotly.js fork the bundle is built from (settylab/plotly.js, branch annzarro/oit-disc) skips that recalc when
every trace is regl and no axis of the group autoranges.

1. A zoom by box, a pan, a drag of an axis end and a range set from code each leave ``gd.calcdata`` the very same object
   (no recalc) and upload nothing to the GPU, and the aspect is exact after each (pixels per unit of y over pixels per
   unit of x equals ``scaleratio``, to 1e-9).
2. A fit (autorange) and a resize keep the aspect exact too.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_gl_scene as gl  # noqa: E402
from annzarro.tests.browser.test_gl_scene import GD, page, server  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

# pixels per data unit on y over pixels per data unit on x; exactly the scale ratio when the aspect holds
SCALE = """(sel) => { const fl = document.querySelector(sel)._fullLayout, x = fl.xaxis, y = fl.yaxis;
    const px = x._length / (x.range[1] - x.range[0]), py = y._length / (y.range[1] - y.range[0]);
    return { ratio: Math.abs(py / px), want: y.scaleratio, anchor: y.scaleanchor }; }"""

IDENTITY = "(sel) => { window.__calc = document.querySelector(sel).calcdata; }"
SAME_CALC = "(sel) => document.querySelector(sel).calcdata === window.__calc"
XRANGE = "(sel) => JSON.stringify(document.querySelector(sel)._fullLayout.xaxis.range)"
MOVED = "([sel, r]) => JSON.stringify(document.querySelector(sel)._fullLayout.xaxis.range) !== r"
RELAYOUT = "async ([sel, r]) => { await Plotly.relayout(document.querySelector(sel), r); }"
FIT = {"xaxis.autorange": True, "yaxis.autorange": True}


@pytest.fixture
def opened(page, server):
    gl._open(page, server)
    if page.evaluate(SCALE, GD)["anchor"] != "x":
        page.evaluate(RELAYOUT, [GD, {"yaxis.scaleanchor": "x", "yaxis.scaleratio": 1}])
    # a view of its own (fixed ranges), as after any zoom
    gl._relayout(page, gl._view(page, 0.9, 0))
    return page


def _exact(page, what):
    scale = page.evaluate(SCALE, GD)
    assert scale["anchor"] == "x", what
    assert abs(scale["ratio"] / scale["want"] - 1) < 1e-9, f"{what}: the aspect is {scale['ratio']}, wanted {scale['want']}"


def _centre(page, sel):
    r = page.evaluate("(s) => { const b = document.querySelector(s).getBoundingClientRect(); "
                      "return [b.x + b.width / 2, b.y + b.height / 2]; }", sel)
    return r[0], r[1]


def _drag(page, start, end):
    page.mouse.move(*start)
    page.mouse.down()
    page.mouse.move(*end, steps=6)
    page.mouse.up()


def _gesture(page, what, mode, start, end):
    """A drag as a user makes it; the relayout it ends in must not recalc nor upload, and the aspect must hold."""
    gl._relayout(page, {"dragmode": mode})
    before = page.evaluate(XRANGE, GD)
    page.evaluate(IDENTITY, GD)
    uploads = gl._uploads(page)
    _drag(page, start, end)
    until(page, MOVED, [GD, before])
    # the end of the gesture: the relayout event has fired and the canvas has been drawn
    until(page, "(sel) => !document.querySelector(sel)._dragging && !document.querySelector(sel)._replotting", [GD])
    _exact(page, what)
    assert page.evaluate(SAME_CALC, GD), f"{what}: the plot was recalculated"
    assert gl._uploads(page) == uploads, f"{what}: GPU buffers were uploaded"


def test_a_box_zoom_keeps_the_aspect_and_does_not_recalc(opened):
    cx, cy = _centre(opened, GD + " .nsewdrag")
    _gesture(opened, "after a box zoom", "zoom", (cx - 60, cy - 30), (cx + 40, cy + 70))


def test_a_pan_keeps_the_aspect_and_does_not_recalc(opened):
    cx, cy = _centre(opened, GD + " .nsewdrag")
    _gesture(opened, "after a pan", "pan", (cx, cy), (cx + 70, cy - 40))


@pytest.mark.parametrize("end,move", [("edrag", (-60, 0)), ("wdrag", (60, 0)), ("ndrag", (0, 50)), ("sdrag", (0, -50))])
def test_dragging_an_axis_end_keeps_the_aspect_and_does_not_recalc(opened, end, move):
    cx, cy = _centre(opened, GD + " ." + end)
    _gesture(opened, f"after dragging the {end} of an axis", "pan", (cx, cy), (cx + move[0], cy + move[1]))


def test_a_range_set_from_code_keeps_the_aspect_and_does_not_recalc(opened):
    page = opened
    page.evaluate(IDENTITY, GD)
    uploads = gl._uploads(page)
    for zoom, shift in ((0.8, 0), (1, 0.1), (1.3, -0.05)):
        gl._relayout(page, gl._view(page, zoom, shift))
        _exact(page, f"after a range set (x{zoom}, shift {shift})")
    # one axis only: the other follows
    page.evaluate("""async (sel) => { const g = document.querySelector(sel), r = g._fullLayout.xaxis.range;
        const c = (r[0] + r[1]) / 2, h = (r[1] - r[0]) / 4; await Plotly.relayout(g, {'xaxis.range': [c - h, c + h]}); }""", GD)
    _exact(page, "after the range of one axis")
    assert page.evaluate(SAME_CALC, GD), "a range set recalculated the plot"
    assert gl._uploads(page) == uploads, "a range set uploaded GPU buffers"


def _sized(page):
    until(page, "(sel) => { const g = document.querySelector(sel); return Math.abs(g._fullLayout.width - g.clientWidth) < 1 "
                "&& Math.abs(g._fullLayout.height - g.clientHeight) < 1; }", [GD])


def test_a_fit_and_a_resize_keep_the_aspect(opened):
    page = opened
    page.evaluate(RELAYOUT, [GD, FIT])
    _exact(page, "after a fit")
    for width, height in ((900, 700), (1400, 500), (1400, 900)):
        page.set_viewport_size({"width": width, "height": height})
        _sized(page)
        _exact(page, f"after a resize to {width}x{height}")
    # a resize of a zoomed plot, and a fit that follows a zoom
    gl._relayout(page, gl._view(page, 0.7, 0.1))
    page.set_viewport_size({"width": 1000, "height": 800})
    _sized(page)
    _exact(page, "after a resize of a zoomed plot")
    page.evaluate(RELAYOUT, [GD, FIT])
    _exact(page, "after a fit that follows a zoom")

