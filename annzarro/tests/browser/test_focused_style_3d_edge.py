"""Plot Options, Focused cell in 3D: the edge width is drawn, with a fill and with No fill.

The 3D marker's edge used to stay one device pixel wide whatever the width (the disc renderer held it to the
browser's line-width range, 1 in Chrome), so a wider edge did not show, and a fill hid the edge almost entirely.
With the fork's disc-edge build the edge has the width asked for, and No fill in 3D is a circle with a transparent
fill and that edge, as in 2D, instead of the open-circle symbol. Checked on screen: the pixels of the edge colour
grow with the width, in both cases, and No fill shows no fill colour.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import io
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from PIL import Image  # noqa: E402

from annzarro.tests.browser.test_focused_style import (B, FOCUS, NO_FILL, SYMBOL, _count, _link, _menu, _open,  # noqa: E402
                                                        _set, _wait)
from annzarro.tests.browser.test_plot_options import page, server  # noqa: E402,F401 (the fixtures)

# pure cyan edge, pure red fill: neither is a colour of the fixture's cell types
STYLE = {"focusedScale": 8, "focusedEdgeColor": "#00ffff", "focusedColor": "#ff0000", "focusedEdgeWidth": 1, "focusedNoFill": False}


def _is_cyan(p):
    return p[0] < 40 and p[1] > 230 and p[2] > 230


def _is_red(p):
    return p[0] > 220 and p[1] < 50 and p[2] < 50


def _pixels(page):
    page.mouse.move(2, 2)                 # no hover label over the plot
    page.wait_for_selector(".hoverlayer .hovertext", state="detached")
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")   # the restyle painted
    img = Image.open(io.BytesIO(page.locator(f'.tile[data-tile-id="{B}"] .js-plotly-plot').screenshot())).convert("RGB")
    return _count(img, _is_cyan), _count(img, _is_red)


def _width(page, w):
    _set(page, f"#focused-edge-width-{B}", w)
    _wait(page, B, "lineWidth", w)
    return _pixels(page)


def test_a_wider_3d_edge_shows_with_a_fill_and_with_no_fill(page, server):
    page.set_viewport_size({"width": 1400, "height": 1200})
    _open(page, _link(server, {B: STYLE}))
    assert page.evaluate(FOCUS, B)["type"] == "scatter3d"
    _menu(page, B, "focused")
    # with a fill: the edge is drawn around it, and a wider edge covers more
    thin, red_thin = _width(page, 1)
    wide, red_wide = _width(page, 8)
    assert red_thin > 50 and red_wide > 50, ("the fill is drawn", red_thin, red_wide)
    assert wide > 50 and wide >= 3 * max(thin, 1), ("a wider 3D edge with a fill", thin, wide)
    # No fill: a transparent circle with the edge (not the open-circle symbol), the width drawn
    page.set_checked(f"#focused-no-fill-{B}", True)
    _wait(page, B, "color", NO_FILL)
    assert page.evaluate(SYMBOL, B) == "circle"
    thin, red_thin = _width(page, 1)
    wide, red_wide = _width(page, 8)
    assert red_thin == 0 and red_wide == 0, ("No fill draws no fill colour", red_thin, red_wide)
    assert thin > 0, "the 1 px open circle is drawn"
    assert wide >= 3 * thin, ("a wider 3D edge with No fill", thin, wide)
