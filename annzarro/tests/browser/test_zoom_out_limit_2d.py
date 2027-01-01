"""The toolbar's "Zoom out" of a 2D Cell Plot doubles the view at each press, up to twice the fitted view: from there on it does nothing.

- Ten presses are as one from the fitted view, and from a view zoomed evenly never more than four times it; also with Equal aspect in a wide window and with a
  flipped axis. The direction and the aspect stay.
- It stops where both axes are that wide: from a view zoomed in on one axis alone it goes on until that axis is whole again.
- A press that did nothing is no step of the history: one Undo goes back to the fitted view.
- Zoom in and Reset axes work at once after it, and another plot of the page is not touched.
- A view stored wider opens as it was stored.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_plot_options import A, B, GD, _cfgs, _open, _settings, page, server  # noqa: F401
from annzarro.tests.browser.waits import expect_stays

RANGES = "(id) => { const f = (%s)(id)._fullLayout; return [f.xaxis.range.slice(), f.yaxis.range.slice(), f.xaxis._length, f.yaxis._length]; }" % GD


def _press(page, pid, what):
    page.evaluate("([id, w]) => (%s)(id).querySelector(`.modebar-btn[data-attr=\"zoom\"][data-val=\"${w}\"]`).click()" % GD, [pid, what])
    page.evaluate("() => new Promise((r) => { let n = 6; const f = () => (n-- ? requestAnimationFrame(f) : r()); f(); })")      # drawn, if it draws


def _widths(page, pid):
    x, y, *_ = page.evaluate(RANGES, pid)
    return [x[1] - x[0], y[1] - y[0]]


def _times(now, fitted):
    return [a / b for a, b in zip(now, fitted)]


@pytest.mark.parametrize("extra", [{"equalAspect": False}, {"equalAspect": True}, {"equalAspect": True, "flipX": True, "flipY": True}],
                         ids=["free", "equal-aspect", "equal-aspect-flipped"])
def test_ten_presses_are_as_wide_as_one(page, server, extra):
    page.set_viewport_size({"width": 1900, "height": 700})
    _open(page, server, _cfgs(extra_a=extra))
    fitted, other = _widths(page, A), page.evaluate(RANGES, B)
    _press(page, A, "out")
    assert _times(_widths(page, A), fitted) == pytest.approx([2, 2], rel=1e-3)
    stored = _settings(page, A)["viewport2D"]
    for _ in range(9):
        _press(page, A, "out")
    assert _times(_widths(page, A), fitted) == pytest.approx([2, 2], rel=1e-3)
    assert _settings(page, A)["viewport2D"] == stored
    _press(page, A, "in")
    assert _times(_widths(page, A), fitted) == pytest.approx([1, 1], rel=1e-3), "Zoom in works at once"
    _press(page, A, "out")
    _press(page, A, "reset")
    assert _times(_widths(page, A), fitted) == pytest.approx([1, 1], rel=1e-3)
    assert page.evaluate(RANGES, B) == other, "the other plot"


def test_from_a_view_zoomed_evenly_it_never_passes_four_times_the_fitted_one(page, server):
    _open(page, server, _cfgs(extra_a={"equalAspect": False}))
    fitted = _widths(page, A)
    x, y, *_ = page.evaluate(RANGES, A)
    grown = lambda r, t: [(r[0] + r[1]) / 2 - t * (r[1] - r[0]) / 2, (r[0] + r[1]) / 2 + t * (r[1] - r[0]) / 2]  # noqa: E731
    for start in (0.3, 0.9, 1.9):
        page.evaluate("([id, a, b]) => Plotly.relayout((%s)(id), { 'xaxis.range': a, 'yaxis.range': b })" % GD, [A, grown(x, start), grown(y, start)])
        for _ in range(6):
            _press(page, A, "out")
        times = _times(_widths(page, A), fitted)
        assert all(1.98 <= t < 4 for t in times), (start, times)


@pytest.mark.parametrize("axis", ["x", "y"])
def test_from_a_zoom_on_one_axis_alone_it_goes_on_until_that_axis_is_whole(page, server, axis):
    """Without Equal aspect a flat drag zooms in on one axis alone."""
    _open(page, server, _cfgs(extra_a={"equalAspect": False}))
    ranges = page.evaluate(RANGES, A)
    whole = ranges["xy".index(axis)]
    mid, width = sum(whole) / 2, whole[1] - whole[0]
    page.evaluate("([id, a, r]) => Plotly.relayout((%s)(id), { [`${a}axis.range`]: r })" % GD, [A, axis, [mid - width / 20, mid + width / 20]])
    seen = []
    for _ in range(9):
        _press(page, A, "out")
        now = page.evaluate(RANGES, A)["xy".index(axis)]
        seen.append(round((now[1] - now[0]) / width, 2))
    assert now[0] < whole[0] and now[1] > whole[1], seen
    assert seen[-1] == seen[-4] < 4, seen


def test_a_press_that_does_nothing_is_no_step_of_the_history(page, server):
    _open(page, server, _cfgs(extra_a={"equalAspect": False}))
    fitted = _widths(page, A)
    _press(page, A, "out")
    expect_stays(lambda: _times(_widths(page, A), fitted) == pytest.approx([2, 2], rel=1e-3), "the step is written meanwhile", page=page, seconds=1.2)
    for _ in range(4):
        _press(page, A, "out")
    expect_stays(lambda: _times(_widths(page, A), fitted) == pytest.approx([2, 2], rel=1e-3), "nothing more may come", page=page, seconds=1.2)
    page.keyboard.press("Control+z")
    until(page, "([id, w]) => { const r = (%s)(id)._fullLayout.xaxis.range; return Math.abs((r[1] - r[0]) / w - 1) < 1e-2; }" % GD, [A, fitted[0]], timeout=10)


def test_a_wider_stored_view_opens_as_it_was_stored(page, server):
    _open(page, server, _cfgs(extra_a={"equalAspect": False}))
    fitted = _widths(page, A)
    _press(page, A, "out")
    until(page, "(id) => !!window.PanelManager.saveLayout().panelConfigs[id].viewport2D", A, timeout=10)
    view = _settings(page, A)["viewport2D"]
    wide = {**view, "xrange": [v * 5 for v in view["xrange"]], "yrange": [v * 5 for v in view["yrange"]]}
    _open(page, server, _cfgs(extra_a={"equalAspect": False, "viewport2D": wide}))
    assert _times(_widths(page, A), fitted) == pytest.approx([10, 10], rel=0.01)
    _press(page, A, "out")
    assert _times(_widths(page, A), fitted) == pytest.approx([10, 10], rel=0.01)
    _press(page, A, "in")
    assert _times(_widths(page, A), fitted) == pytest.approx([5, 5], rel=0.01)
