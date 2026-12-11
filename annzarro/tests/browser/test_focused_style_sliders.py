"""Plot Options, Focused cell: Size and Edge width are sliders with a number box, as the other sliders of Plot Options.

A pointer drag on either hides the pop-over but its row (the shared drag of options-popover.js), the highlight
follows the thumb, and the pop-over comes back on release with the value applied; the box beside the slider takes a
typed value. The ranges and steps are the ones the boxes had (0.1 to 50 by 0.1; 0 to 20 px by 0.5).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_focused_style import A, B, FOCUS, FILLED, _link, _open  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plot_options import page, server  # noqa: E402,F401 (the fixtures)
from annzarro.tests.browser.test_plot_options_sliders import POP, SURFACE, drag, reveal  # noqa: E402

PEEK = "() => document.querySelector(\"[data-popover='plot-options']\").classList.contains('az-popover--peek')"
# the surface and the graph of a plot share some area (slider-gesture.js hides the pop-over only when it covers part of the graph)
COVERS = """([pop, id]) => { const a = document.querySelector(pop).getBoundingClientRect();
    const b = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`).getBoundingClientRect();
    return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom; }"""
CONFIG = "([id, k]) => window.PanelManager.getActivePanels().find(p => p.getId() === id).getConfig()[k]"


def _focus(page, pid):
    return page.evaluate(FOCUS, pid)


def _cover_the_plot(page, pid):
    """The menu covers part of the plot, which is what a drag hides it for. It sits above its button: on narrow tiles the controls wrap,
    the button is low and the menu never reaches the graph beneath, so the window is wide enough for the controls to be short."""
    until(page, COVERS, [POP, pid])


@pytest.mark.parametrize("pid", [A, B])
def test_size_and_edge_width_are_sliders_that_hide_the_menu_while_dragged(page, server, pid):
    page.set_viewport_size({"width": 2400, "height": 1000})
    _open(page, _link(server, FILLED))
    page.click(f"#aesthetics-menu-btn-{pid}")
    for dom, lo, hi, step, shown in (("focused-scale", "0.1", "50", "0.1", "5"), ("focused-edge-width", "0", "20", "0.5", "2")):
        reveal(page, f"{POP} #{dom}-{pid}")
        slider = page.eval_on_selector(f"#{dom}-{pid}", "e => [e.type, e.min, e.max, e.step, e.value]")
        assert slider == ["range", lo, hi, step, shown], (dom, slider)
        assert page.input_value(f"#{dom}-input-{pid}") == shown, dom          # the box beside it says the same
    _cover_the_plot(page, pid)
    ps = _focus(page, pid)["pointSize"]
    for dom, key, cfg, want in (("focused-scale", "size", "focusedScale", lambda v: ps * v),
                                ("focused-edge-width", "lineWidth", "focusedEdgeWidth", lambda v: v)):
        before = _focus(page, pid)[key]
        reveal(page, f"{POP} #{dom}-{pid}")
        drag(page, f"#{dom}-{pid}", 40)
        until(page, PEEK)
        got = page.evaluate(SURFACE)
        assert got["surface"] == "hidden" and got["row"] == "visible", (dom, got)
        # the highlight follows the thumb during the drag
        until(page, "([id, k, was]) => { const f = (%s)(id); return f && f[k] !== was; }" % FOCUS, [pid, key, before])
        page.mouse.up()
        until(page, "() => !(%s)()" % PEEK)
        assert page.is_visible(POP)
        value = page.evaluate(CONFIG, [pid, cfg])
        assert isinstance(value, (int, float)) and value > 0, (dom, value)
        assert float(page.input_value(f"#{dom}-input-{pid}")) == value
        assert _focus(page, pid)[key] == pytest.approx(want(value)), (dom, value, _focus(page, pid))
        # a typed value in the box applies too
        page.fill(f"#{dom}-input-{pid}", "3")
        page.press(f"#{dom}-input-{pid}", "Enter")
        until(page, "([id, k, v]) => { const f = (%s)(id); return f && Math.abs(f[k] - v) < 1e-9; }" % FOCUS, [pid, key, want(3)])
        assert page.input_value(f"#{dom}-{pid}") == "3"


def test_a_menu_that_covers_none_of_the_plot_stays_while_the_slider_is_dragged(page, server):
    """The rule of slider-gesture.js: nothing is hidden for a plot the menu does not cover (its tile is narrow, so its controls wrap and the
    menu, above its button, ends before the graph). The drag still follows the thumb."""
    _open(page, _link(server, FILLED))
    page.click(f"#aesthetics-menu-btn-{A}")
    reveal(page, f"{POP} #focused-scale-{A}")
    assert not page.evaluate(COVERS, [POP, A])
    before = _focus(page, A)["size"]
    drag(page, f"#focused-scale-{A}", 40)
    until(page, "([id, k, was]) => { const f = (%s)(id); return f && f[k] !== was; }" % FOCUS, [A, "size", before])
    assert not page.evaluate(PEEK) and page.is_visible(POP)
    page.mouse.up()
