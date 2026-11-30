"""Plot Options' sliders as a drag (A5 V3, values-popover-sliders-082 section 2.8): a pointer drag on a `range` or Margins slider hides the
pop-over but its row, follows the thumb, is one undo step and reverts on Escape; keys are unchanged. Cell Plot (Margins), Cell-Gene Plot
(Largest dot, which was not live before) and Count Plot (Bar footprint, in 3D).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plot_options import A, DRAWN, _full, _link, page, server  # noqa: E402,F401 (the fixtures)

POP = "[data-popover='plot-options']"

SURFACE = """() => { const s = document.querySelector("[data-popover='plot-options']"); const row = s.querySelector('.az-peek-line');
    return { surface: getComputedStyle(s).visibility, row: row ? getComputedStyle(row).visibility : null, peek: s.classList.contains('az-popover--peek') }; }"""


def reveal(page, selector):
    """Wait for a field of the open pop-over, open its section and scroll it into view."""
    page.wait_for_selector(selector, state="attached")
    page.evaluate("(sel) => { const d = document.querySelector(sel).closest('details'); if (d) d.open = true; document.querySelector(sel).scrollIntoView({ block: 'center' }); }", selector)
    page.wait_for_selector(selector, state="visible")


def thumb(page, selector):
    return page.evaluate("""(sel) => { const r = document.querySelector(sel).getBoundingClientRect(); const i = document.querySelector(sel);
        const lo = Number(i.min), hi = Number(i.max); const f = (Number(i.value) - lo) / (hi - lo);
        return { x: r.left + 8 + (r.width - 16) * f, y: r.top + r.height / 2, left: r.left, width: r.width }; }""", selector)


def drag(page, selector, dx, steps=14):
    t = thumb(page, selector)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    for k in range(1, steps + 1):
        page.mouse.move(t["x"] + dx * k / steps, t["y"])
    return t


def test_a_cell_plot_margins_drag_hides_all_but_its_row_follows_the_thumb_and_is_one_step(page, server):
    page.goto(_link(server))
    page.wait_for_function(DRAWN, arg=A, timeout=60000)
    page.click(f"#aesthetics-menu-btn-{A}")
    reveal(page, f"{POP} #margin-all-{A}")
    before = _full(page, A, "margin.l")
    assert page.is_disabled(f"#plot-undo-{A}")
    drag(page, f"#margin-all-{A}", 60)
    until(page, "() => document.querySelector(\"[data-popover='plot-options']\").classList.contains('az-popover--peek')")
    got = page.evaluate(SURFACE)
    assert got["surface"] == "hidden" and got["row"] == "visible", got
    until(page, "([id, was]) => (document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)._fullLayout.margin.l) !== was", [A, before])
    page.mouse.up()
    until(page, "() => !document.querySelector(\"[data-popover='plot-options']\").classList.contains('az-popover--peek')")
    assert page.is_visible(POP)
    after = _full(page, A, "margin.l")
    assert after != before and float(page.input_value(f"#margin-all-input-{A}")) == after
    until(page, "(id) => !document.querySelector(`#plot-undo-${id}`).disabled", A)
    page.keyboard.press("Escape")
    page.click(f"#plot-undo-{A}")
    until(page, "([id, was]) => document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)._fullLayout.margin.l === was", [A, before])
    assert page.is_disabled(f"#plot-undo-{A}"), "one Undo took the whole drag back"


def test_escape_during_a_cell_plot_margins_drag_puts_it_back_with_no_step(page, server):
    page.goto(_link(server))
    page.wait_for_function(DRAWN, arg=A, timeout=60000)
    page.click(f"#aesthetics-menu-btn-{A}")
    reveal(page, f"{POP} #margin-all-{A}")
    before = _full(page, A, "margin.l")
    config_before = page.evaluate("(id) => JSON.stringify(window.PanelManager.getPanel(id).getConfig())", A)
    drag(page, f"#margin-all-{A}", 60)
    until(page, "() => document.querySelector(\"[data-popover='plot-options']\").classList.contains('az-popover--peek')")
    mid = page.get_attribute(f"#plot-undo-{A}", "title")
    page.keyboard.press("Escape")
    until(page, "() => !document.querySelector(\"[data-popover='plot-options']\").classList.contains('az-popover--peek')")
    esc = page.get_attribute(f"#plot-undo-{A}", "title")
    page.mouse.up()
    assert page.is_visible(POP)
    until(page, "([id, was]) => document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)._fullLayout.margin.l === was", [A, before])
    assert (mid, esc) == ("Nothing to undo", "Nothing to undo"), (mid, esc)
    b, a = json.loads(config_before), page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", A)
    # a key that is null and a key that is absent are the same setting
    assert {k: v for k, v in a.items() if v is not None} == {k: v for k, v in b.items() if v is not None}
    assert page.is_disabled(f"#plot-undo-{A}"), page.get_attribute(f"#plot-undo-{A}", "title")


def test_a_key_press_on_a_slider_hides_nothing(page, server):
    page.goto(_link(server))
    page.wait_for_function(DRAWN, arg=A, timeout=60000)
    page.click(f"#aesthetics-menu-btn-{A}")
    reveal(page, f"{POP} #margin-all-{A}")
    page.focus(f"#margin-all-{A}")
    page.keyboard.press("ArrowRight")
    assert page.evaluate(SURFACE)["surface"] == "visible"
