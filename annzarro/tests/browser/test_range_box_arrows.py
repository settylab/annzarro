"""The Values pop-over's range boxes step by one notch of the slider beside them, as the colour Min and Max boxes do
(test_color_box_arrows.py; ui/range-boxes.js with ui/notch-stepper.js).

The arrows and Up/Down step one notch; Shift and PageUp/PageDown ten; the wheel over a focused box never changes it. The
expected notch is read off the slider's own thumb, which follows the stored limit after the redraw. Center has no slider, so no arrows.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.browser.test_range_controls import (  # noqa: E402,F401 (the fixtures too)
    P, TP, _box, _cfg, _gene, page, served)


def _thumb(side):
    return f"[data-popover='color'] .az-rs__input--{side}"


def _at(page, side, t):
    """Wait for the slider thumb to stand on notch `t` (it follows the stored limit once the plot is redrawn)."""
    until(page, "([s, t]) => document.querySelector(s).value === String(t)", [_thumb(side), t], timeout=20)


def test_keys_step_one_notch_and_shift_or_page_keys_ten(page, served):
    _gene(page, served)
    page.focus(_box(page, "min"))
    page.keyboard.press("ArrowUp")
    _at(page, "low", 1)
    assert page.input_value(_box(page, "min")) != ""
    page.keyboard.press("ArrowUp")
    _at(page, "low", 2)
    page.keyboard.press("Shift+ArrowUp")
    _at(page, "low", 12)
    page.keyboard.press("PageUp")
    _at(page, "low", 22)
    page.keyboard.press("PageDown")
    _at(page, "low", 12)
    page.keyboard.press("ArrowDown")
    _at(page, "low", 11)
    page.focus(_box(page, "max"))
    page.keyboard.press("ArrowDown")
    _at(page, "high", 999)
    page.keyboard.press("Shift+ArrowDown")
    _at(page, "high", 989)


def test_buttons_step_the_size_and_the_wheel_changes_nothing(page, served):
    _gene(page, served)
    page.hover(_box(page, "dotMax"))
    page.click(f"{_box(page, 'dotMax')} ~ .az-notch-down")
    until(page, "(id) => Number.isFinite(window.PanelManager.getPanel(id).getConfig().dotMax)", P, timeout=20)
    before = _cfg(page, "dotMax")
    page.focus(_box(page, "dotMax"))
    box = page.locator(_box(page, "dotMax")).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, 120)
    expect_stays(lambda: _cfg(page, "dotMax") == before or pytest.fail("the wheel changed the box"), "a wheel that changes nothing has no event to wait for", page=page)
    assert page.evaluate("() => document.activeElement.dataset.option") == "dotMax"


def test_center_steps_one_notch_of_its_slider_like_min_and_max(page, served):
    """Operator, 2026-12-09: the Center is a slider with a step box (design 0.9.1 section 4); it was a native box that stepped by 1."""
    _gene(page, served, colorScale="RdBu")
    assert page.locator(f"{_box(page, 'center')} ~ .az-notch-up").count() == 1
    assert page.locator(f"{_box(page, 'min')} ~ .az-notch-up").count() == 1
    page.focus(_box(page, "center"))
    page.keyboard.press("ArrowUp")
    until(page, "(id) => Number.isFinite(window.PanelManager.getPanel(id).getConfig().center)", P, timeout=20)
    one = _cfg(page, "center")
    thumb = f"[data-popover='color'] .az-rs__input[data-thumb='center']"
    until(page, "([s]) => Number(document.querySelector(s).value) > 0", [thumb], timeout=20)
    page.keyboard.press("Shift+ArrowUp")
    until(page, "([id, v]) => window.PanelManager.getPanel(id).getConfig().center > v", [P, one], timeout=20)
    assert _cfg(page, "center") - one > 0 and abs(_cfg(page, "center") - one) < 100 * max(1e-9, abs(one) or 1), "ten notches, not a jump by 1 per press"
