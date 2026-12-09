"""A zoomed plot under Equal aspect is resized with one relayout per step and keeps its zoom.

plot-make-helper.js used to restore the zoom (its centre and data units per pixel) in a second relayout after the fit's own,
so a zoomed Equal-aspect panel cost twice what its neighbour did on every step of a drag. The ranges for the new plot area now
go into the fit's relayout (resize-zoom.js). The box takes five sizes a frame apart, each of them fitted; every ``Plotly.relayout``
of the graph is counted, and the zoom's centre and units per pixel are read before and after.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser.test_large_plot_resize_stretch import (  # noqa: F401 (the fixtures and helpers)
    COUNT, GD, STEPS, SIZES, _drawn, page, small)

ZOOM = """() => { const f = document.querySelector('.js-plotly-plot')._fullLayout, x = f.xaxis, y = f.yaxis;
  return { centre: [(x.range[0] + x.range[1]) / 2, (y.range[0] + y.range[1]) / 2],
           perPixel: [(x.range[1] - x.range[0]) / x._length, (y.range[1] - y.range[0]) / y._length], aspect: y.scaleanchor }; }"""


def _zoom_in(page):
    page.evaluate("""async () => { const g = document.querySelector('.js-plotly-plot'), f = g._fullLayout;
      const x = f.xaxis.range, y = f.yaxis.range, cx = (x[0] + x[1]) / 2, cy = (y[0] + y[1]) / 2;
      const hx = (x[1] - x[0]) / 6, hy = (y[1] - y[0]) / 6;
      await Plotly.relayout(g, {'xaxis.range': [cx - hx, cx + hx], 'yaxis.range': [cy - hy, cy + hy]}); }""")
    page.wait_for_function("() => !!document.querySelector('.js-plotly-plot').__azZoom", timeout=10000)
    page.evaluate("() => { window.__relayouts = 0; }")


def test_a_zoomed_equal_aspect_plot_resizes_with_one_relayout_per_step_and_keeps_its_zoom(page, small):
    _drawn(page, small, equal=True, large=False)
    _zoom_in(page)
    before = page.evaluate(ZOOM)
    assert before["aspect"] == "x"
    during = page.evaluate(STEPS, SIZES)
    # every step is fitted once (never twice) and nothing follows it
    page.wait_for_function("() => document.querySelector('.js-plotly-plot')._fullLayout.width === 560", timeout=10000)
    assert during["relayouts"] <= len(SIZES), during
    after = page.evaluate(ZOOM)
    assert page.evaluate("() => window.__relayouts") <= len(SIZES)
    for i in (0, 1):
        assert after["perPixel"][i] == pytest.approx(before["perPixel"][i], rel=1e-3), (before, after)
        assert after["centre"][i] == pytest.approx(before["centre"][i], abs=abs(before["perPixel"][i]) * 2), (before, after)
