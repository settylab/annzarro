"""The number boxes of Plot Options' sliders step like the boxes of the other sliders (ui/step-box.js; design 0.9.1).

Up/Down is one step of the slider (its `step`, counted from its `min`), Shift and Page Up/Down ten, the wheel never changes a focused
box, and a box without a slider keeps the browser's own spinner. Every slider row's box sits in the arrow wrapper, so a slider added
later cannot bring the native spinner back.
"""
import pytest

from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_plot_options import A, _menu, page, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_plot_options import _open as _open_plot
from annzarro.tests.browser.waits import expect_stays

SIZE = f"#focused-scale-input-{A}"


def _value(page, sel):
    return float(page.input_value(sel))


def _is(page, sel, want):
    until(page, "([s, v]) => Math.abs(Number(document.querySelector(s).value) - v) < 1e-9", [sel, want], timeout=20)


def test_a_slider_box_steps_one_grid_step_ten_with_shift_and_the_pages_and_ignores_the_wheel(page, server):
    _open_plot(page, server)
    _menu(page, A, "focused")
    start = _value(page, SIZE)
    page.focus(SIZE)
    page.keyboard.press("ArrowUp")
    _is(page, SIZE, round(start + 0.1, 6))
    page.keyboard.press("Shift+ArrowUp")
    _is(page, SIZE, round(start + 1.1, 6))
    page.keyboard.press("PageDown")
    _is(page, SIZE, round(start + 0.1, 6))
    page.hover(SIZE)
    page.click(f"{SIZE} ~ .az-notch-down")
    _is(page, SIZE, start)
    box = page.locator(SIZE).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, 120)
    expect_stays(lambda: _value(page, SIZE) == start, "a wheel that changes nothing has no event to wait for", page=page)


def test_the_linked_margins_box_steps_one_pixel_and_ten(page, server):
    _open_plot(page, server)
    page.click(f"#aesthetics-menu-btn-{A}")
    page.wait_for_selector(f"details[data-panel='{A}']", state="visible")
    page.evaluate("(id) => document.querySelectorAll(`details[data-panel='${id}']`).forEach((d) => { d.open = true; })", A)
    box = f"#margin-all-input-{A}"
    page.locator(box).scroll_into_view_if_needed()
    start = _value(page, box)
    page.focus(box)
    page.keyboard.press("ArrowUp")
    _is(page, box, start + 1)
    page.keyboard.press("Shift+ArrowUp")
    _is(page, box, start + 11)


def test_every_slider_row_has_its_box_in_the_arrow_wrapper(page, server):
    _open_plot(page, server)
    page.click(f"#aesthetics-menu-btn-{A}")
    page.wait_for_selector(f"details[data-panel='{A}']", state="visible")
    bare = page.evaluate("""(id) => {
        document.querySelectorAll(`details[data-panel='${id}']`).forEach((d) => { d.open = true; });
        const out = [];
        for (const range of document.querySelectorAll(`details[data-panel='${id}'] input[type=range]`)) {
            const row = range.closest('.az-pop-field, .az-pop-margins');
            const num = row && row.querySelector('input[type=number]');
            if (num && !num.closest('.az-notch-box')) out.push(range.getAttribute('aria-label') || range.id);
        }
        return out;
    }""", A)
    assert bare == [], f"sliders whose number box has the native spinner: {bare}"
