"""The Size and Opacity boxes of a Cell Plot step by one step of the slider beside them (point-box-arrows.js; design 0.9.1).

Size in 2D moves in the 0.392 px steps scattergl draws, so one press is one such step and Shift or a Page key ten of them; Opacity
steps through the two-digit values of its log track. The wheel over a focused box changes nothing. A step is what typing is: the plot
takes the number, and the box ends Auto.
"""
import pytest

from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_slider_scales import PID, _link, _marker, _open, _type, playwright, server  # noqa: F401
from annzarro.tests.browser.waits import expect_stays

SIZE = f"#point-size-input-{PID}"
OPACITY = f"#point-opacity-input-{PID}"
STEP = 100 / 255


def _box(page, sel):
    return float(page.input_value(sel))


def _until_marker(page, key, want):
    until(page, f"""() => {{ const gd = document.querySelector('.tile[data-tile-id="{PID}"] .js-plotly-plot');
        const t = gd && gd.data && gd.data.find(x => x.marker && x.marker.colorbar && Array.isArray(x.marker.color));
        return !!t && Math.abs(t.marker.{key} - {want}) < 1e-9; }}""", timeout=20)


def test_size_steps_one_snapped_size_ten_with_shift_and_the_wheel_changes_nothing(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server))
            _type(page, SIZE, 5)
            start = _box(page, SIZE)
            assert start == pytest.approx(13 * STEP, abs=0.005)
            page.locator(SIZE).focus()
            page.keyboard.press("ArrowUp")
            until(page, "([s, v]) => Number(document.querySelector(s).value) > v + 0.1", [SIZE, start], timeout=20)
            assert _box(page, SIZE) == pytest.approx(14 * STEP, abs=0.005), "one press is one 0.392 px step, not 1"
            _until_marker(page, "size", _box(page, SIZE))
            page.keyboard.press("Shift+ArrowUp")
            until(page, "([s, v]) => Number(document.querySelector(s).value) > v + 3", [SIZE, 14 * STEP], timeout=20)
            assert _box(page, SIZE) == pytest.approx(24 * STEP, abs=0.01)
            page.keyboard.press("PageDown")
            until(page, "([s, v]) => Number(document.querySelector(s).value) < v - 3", [SIZE, 24 * STEP], timeout=20)
            assert _box(page, SIZE) == pytest.approx(14 * STEP, abs=0.01)
            page.hover(SIZE)
            page.click(f"{SIZE} ~ .az-notch-down")
            until(page, "([s, v]) => Number(document.querySelector(s).value) < v - 0.2", [SIZE, 14 * STEP], timeout=20)
            before = _box(page, SIZE)
            page.locator(SIZE).focus()
            box = page.locator(SIZE).bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.wheel(0, 120)
            expect_stays(lambda: _box(page, SIZE) == before, "a wheel that changes nothing has no event to wait for", page=page)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_opacity_steps_through_the_tracks_two_digit_values(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server))
            _type(page, OPACITY, 0.5)
            page.locator(OPACITY).focus()
            page.keyboard.press("ArrowDown")
            until(page, "([s]) => Number(document.querySelector(s).value) < 0.5", [OPACITY], timeout=20)
            one = _box(page, OPACITY)
            assert 0.45 < one < 0.5, f"one step down from 0.5, not a drop to 0 or -0.5: {one}"
            _until_marker(page, "opacity", one)
            page.keyboard.press("Shift+ArrowDown")
            until(page, "([s, v]) => Number(document.querySelector(s).value) < v * 0.95", [OPACITY, one], timeout=20)
            ten = _box(page, OPACITY)
            assert 0.3 < ten < one, ten
            _until_marker(page, "opacity", ten)
            for _ in range(12):                    # ten values a press: from about 0.4 it takes a few presses, and the last stops at 1
                page.keyboard.press("PageUp")
            until(page, "([s]) => Number(document.querySelector(s).value) === 1", [OPACITY], timeout=20)
            page.keyboard.press("ArrowUp")
            expect_stays(lambda: _box(page, OPACITY) == 1, "at the top of the track nothing moves; no event to wait for", page=page)
            assert not errors, errors
            page.close()
        finally:
            browser.close()
