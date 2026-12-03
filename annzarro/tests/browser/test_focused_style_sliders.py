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
CONFIG = "([id, k]) => window.PanelManager.getActivePanels().find(p => p.getId() === id).getConfig()[k]"


def _focus(page, pid):
    return page.evaluate(FOCUS, pid)


@pytest.mark.parametrize("pid", [A, B])
def test_size_and_edge_width_are_sliders_that_hide_the_menu_while_dragged(page, server, pid):
    _open(page, _link(server, FILLED))
    page.click(f"#aesthetics-menu-btn-{pid}")
    for dom, lo, hi, step, shown in (("focused-scale", "0.1", "50", "0.1", "5"), ("focused-edge-width", "0", "20", "0.5", "2")):
        reveal(page, f"{POP} #{dom}-{pid}")
        slider = page.eval_on_selector(f"#{dom}-{pid}", "e => [e.type, e.min, e.max, e.step, e.value]")
        assert slider == ["range", lo, hi, step, shown], (dom, slider)
        assert page.input_value(f"#{dom}-input-{pid}") == shown, dom          # the box beside it says the same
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
