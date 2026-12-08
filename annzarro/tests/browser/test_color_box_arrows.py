"""The colour Min and Max boxes step by one notch of the slider beside them (amendment 2026-12-07c).

The arrows of a box, and the up and down keys while it has focus, move the limit to the next notch of the slider instead of
by 1; Shift and the Page keys move ten; the wheel never changes a box; an arrow may pass the other limit and does what typing
that value does. One headless session per case opens the committed 200-cell fixture coloured by ``total_counts``. No fixed
waits: each step waits (``until``) for the plot's drawn limit, the box and the slider to be where the notch is, and the expected
numbers come from the page itself (``valueOnTrack`` on the slider's own scale).
"""
import json

import pytest
from annzarro.tests.browser.test_colour_controls import (  # noqa: F401  (the fixtures too)
    LOG, LINEAR, PID, SIGNED, _link, _open, large_server, playwright, server)
from annzarro.tests.browser.test_memory_guard import until

HI_NOTCH = 1000

# `([pid, which, t, interior]) => {...}|null`: the drawn limit, the box and the slider are all at notch `t`
AT_NOTCH = """async ([pid, which, t]) => {
    const { valueOnTrack } = await import('/static/js/utils/slider-scales.js');
    const slider = document.querySelector('#color-' + which + '-slider-' + pid);
    const want = valueOnTrack(jQuery(slider).data('scale'), t);
    const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
    const tr = gd && gd.data && gd.data.find(x => x.marker && x.marker.colorbar && Array.isArray(x.marker.color));
    if (!tr) return null;
    const v = tr.marker['c' + which];
    const ok = typeof v === 'number' && Math.abs(v - want) <= 1e-9 * Math.max(1, Math.abs(want));
    return ok ? { want, drawn: v, box: Number(document.querySelector('#color-' + which + '-' + pid).value), slider: slider.value } : null;
}"""
# `([which, t]) => value`: the value of notch t on a slider's own scale
NOTCH_VALUE = """async ([pid, which, t]) => {
    const { valueOnTrack } = await import('/static/js/utils/slider-scales.js');
    return valueOnTrack(jQuery(document.querySelector('#color-' + which + '-slider-' + pid)).data('scale'), t);
}"""
LIMITS = """([pid]) => {
    const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
    const tr = gd.data.find(x => x.marker && x.marker.colorbar && Array.isArray(x.marker.color));
    const cfg = window.PanelManager.getPanel(pid).getConfig();
    return { cmin: tr.marker.cmin, cmax: tr.marker.cmax, colorMin: cfg.colorMin, colorMax: cfg.colorMax,
             boxes: [document.querySelector('#color-min-' + pid).value, document.querySelector('#color-max-' + pid).value],
             sliders: [document.querySelector('#color-min-slider-' + pid).value, document.querySelector('#color-max-slider-' + pid).value] };
}"""


def _box(which):
    return f"#color-{which}-{PID}"


def _at(page, which, t, shown=True):
    """Wait until the drawn limit, the box and the slider are at notch `t`; the numbers. `shown`: the box holds the notch's own number
    (not under Log, where it shows 10^ of it)."""
    got = until(page, AT_NOTCH, [PID, which, t], timeout=20)
    assert got["slider"] == str(t), got
    if shown and 0 < t < HI_NOTCH:
        assert got["box"] == got["want"], got              # the box shows the notch's own number, not a value off by 1
    return got


def _value(page, which, t):
    return page.evaluate(NOTCH_VALUE, [PID, which, t])


def _type(page, which, value):
    page.fill(_box(which), str(value))
    page.locator(_box(which)).dispatch_event("change")


def _plot_pixels(page):
    """The plot below its modebar (which fades in and out with the pointer), as an image."""
    page.mouse.move(2, 2)
    box = page.locator(f'.tile[data-tile-id="{PID}"] .js-plotly-plot').bounding_box()
    return page.screenshot(clip={"x": box["x"], "y": box["y"] + 40, "width": box["width"], "height": box["height"] - 40})


def _launch(p, engine):
    try:
        return getattr(p, engine).launch()
    except Exception as exc:                         # pragma: no cover - the engine is not installed here
        pytest.skip(f"{engine} is not installed: {exc}")


@pytest.mark.parametrize("engine", ["chromium", "webkit", "firefox"])
def test_keys_step_one_notch(server, engine):
    with playwright.sync_playwright() as p:
        browser = _launch(p, engine)
        try:
            page, errors = _open(browser, _link(server))
            page.locator(_box("min")).focus()
            page.keyboard.press("ArrowUp")
            _at(page, "min", 1)
            for _ in range(3):
                page.keyboard.press("ArrowUp")
            _at(page, "min", 4)
            page.keyboard.press("ArrowDown")
            _at(page, "min", 3)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


@pytest.mark.parametrize("engine", ["chromium", "webkit", "firefox"])
def test_buttons_step_and_a_held_button_repeats_until_release(server, engine):
    with playwright.sync_playwright() as p:
        browser = _launch(p, engine)
        try:
            page, errors = _open(browser, _link(server))
            page.hover(_box("max"))
            down = page.locator(f"{_box('max')} ~ .az-notch-down")
            down.click()
            _at(page, "max", HI_NOTCH - 1)
            box = down.bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.down()
            until(page, """async ([pid]) => { const { valueOnTrack } = await import('/static/js/utils/slider-scales.js');
                const s = document.querySelector('#color-max-slider-' + pid);
                return Number(s.value) <= 990; }""", [PID], timeout=20)
            page.mouse.up()
            first = page.evaluate("""([pid]) => document.querySelector('#color-max-slider-' + pid).value""", [PID])
            # released: the value stops changing (two reads, a frame apart, agree)
            settled = page.evaluate("""([pid]) => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve(
                document.querySelector('#color-max-slider-' + pid).value))))""", [PID])
            again = page.evaluate("""([pid]) => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve(
                document.querySelector('#color-max-slider-' + pid).value))))""", [PID])
            assert settled == again and int(settled) <= int(first), (first, settled, again)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_between_notches_and_beyond_the_data(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server))
            a, b = _value(page, "max", 500), _value(page, "max", 501)
            _type(page, "max", (a + b) / 2)
            page.locator(_box("max")).focus()
            page.keyboard.press("ArrowUp")
            _at(page, "max", 501)
            page.keyboard.press("ArrowDown")
            _at(page, "max", 500)
            page.keyboard.press("ArrowDown")
            _at(page, "max", 499)
            top = _value(page, "max", HI_NOTCH)
            _type(page, "max", top * 2)
            until(page, "([s, v]) => Number(document.querySelector(s).value) === v", [_box("max"), top * 2])
            page.keyboard.press("ArrowUp")
            assert float(page.input_value(_box("max"))) == top * 2, "above the top notch an up press does nothing"
            page.keyboard.press("ArrowDown")
            _at(page, "max", HI_NOTCH)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_an_arrow_may_pass_the_other_limit_and_does_what_typing_does(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server))
            _type(page, "max", _value(page, "max", 3))
            _at(page, "max", 3)
            max_before = page.evaluate(LIMITS, [PID])["cmax"]
            page.locator(_box("min")).focus()
            for t in range(1, 6):
                page.keyboard.press("ArrowUp")
                _at(page, "min", t)
            arrowed = page.evaluate(LIMITS, [PID])
            assert arrowed["cmin"] > arrowed["cmax"] and arrowed["cmax"] == max_before, arrowed
            assert arrowed["sliders"][1] == "3"
            shot = _plot_pixels(page)
            page.close()

            page, errors = _open(browser, _link(server))
            _type(page, "max", _value(page, "max", 3))
            _at(page, "max", 3)
            _type(page, "min", _value(page, "min", 5))
            until(page, AT_NOTCH, [PID, "min", 5], timeout=20)
            typed = page.evaluate(LIMITS, [PID])
            # the slider of a typed value stands where the typed value maps, which is the notch it came from
            assert {k: v for k, v in typed.items()} == arrowed, (typed, arrowed)
            assert _plot_pixels(page) == shot, "arrows and typing draw the same"
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_shift_and_the_page_keys_step_ten_notches(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server))
            page.locator(_box("min")).focus()
            page.keyboard.press("Shift+ArrowUp")
            _at(page, "min", 10)
            page.keyboard.press("PageUp")
            _at(page, "min", 20)
            page.keyboard.press("PageDown")
            page.keyboard.press("PageDown")
            _at(page, "min", 0)
            lo = page.evaluate(LIMITS, [PID])["cmin"]
            page.keyboard.press("PageDown")
            assert page.evaluate(LIMITS, [PID])["cmin"] == lo and page.input_value(f"#color-min-slider-{PID}") == "0"

            page.locator(_box("max")).focus()
            page.keyboard.press("Shift+ArrowDown")
            _at(page, "max", HI_NOTCH - 10)
            page.keyboard.press("Shift+ArrowUp")
            _at(page, "max", HI_NOTCH)
            page.hover(_box("max"))
            page.locator(f"{_box('max')} ~ .az-notch-down").click(modifiers=["Shift"])
            _at(page, "max", HI_NOTCH - 10)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_center_at_zero_the_arrows_cannot_cross(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=SIGNED, colorScale="RdBu", centeringActive=True))
            page.locator(_box("max")).focus()
            page.keyboard.press("ArrowDown")
            got = _at(page, "max", HI_NOTCH - 1)
            lim = page.evaluate(LIMITS, [PID])
            assert lim["cmin"] == -lim["cmax"] == -got["want"], lim
            inner = _value(page, "max", 0)
            for _ in range(101):
                page.keyboard.press("PageDown")
            _at(page, "max", 0)
            lim = page.evaluate(LIMITS, [PID])
            assert lim["cmax"] == inner and lim["cmin"] == -inner and lim["cmin"] <= 0 <= lim["cmax"], lim
            # a crossed pair can only be typed: Min 3 gives Max -3; Up on Min does nothing, Down lands on the innermost notch
            _type(page, "min", 3)
            until(page, "([s]) => Number(document.querySelector(s).value) === 3", [_box("min")])
            page.locator(_box("min")).focus()
            page.keyboard.press("ArrowUp")
            assert page.evaluate(LIMITS, [PID])["cmin"] == 3
            page.keyboard.press("ArrowDown")
            end = _at(page, "min", HI_NOTCH)
            lim = page.evaluate(LIMITS, [PID])
            assert lim["cmax"] == -end["want"] and lim["cmin"] == end["want"], lim
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_under_log_a_step_is_one_notch_of_the_log_track(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server, color=LOG))
            page.locator(_box("min")).focus()
            page.keyboard.press("ArrowUp")
            got = _at(page, "min", 1, shown=False)
            assert got["box"] == float(f"{10 ** got['want']:.3g}"), got      # the box shows 10^ of the notch in three digits
            assert abs(got["box"] - 103) < 1, got                            # not 103 + 1
            assert not errors, errors
            page.close()
        finally:
            browser.close()


SCROLLER = """([sel]) => {
    for (let el = document.querySelector(sel); el; el = el.parentElement) {
        const oy = getComputedStyle(el).overflowY;
        if ((oy === 'auto' || oy === 'scroll') && el.scrollHeight - el.clientHeight > 1) { window.__scroller = el; return { top: el.scrollTop, room: el.scrollHeight - el.clientHeight }; }
    }
    return null;
}"""


@pytest.mark.parametrize("engine", ["chromium", "webkit", "firefox"])
def test_the_wheel_scrolls_and_never_changes_a_box(server, engine):
    """In a short window the controls scroll. A wheel over the focused box moves them and leaves the box, the config and the drawn
    limits as they were (swallowing the wheel would pass a test that only looked at the event)."""
    with playwright.sync_playwright() as p:
        browser = _launch(p, engine)
        try:
            page, errors = _open(browser, _link(server))
            page.set_viewport_size({"width": 1400, "height": 420})
            page.locator(_box("min")).focus()
            start = until(page, SCROLLER, [_box("min")], timeout=20)
            before = page.evaluate(LIMITS, [PID])
            box = page.locator(_box("min")).bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            down = start["top"] + 1 < start["room"]
            page.mouse.wheel(0, 120 if down else -120)
            until(page, "([from, down]) => (down ? window.__scroller.scrollTop > from : window.__scroller.scrollTop < from)", [start["top"], down], timeout=20)
            assert page.evaluate(LIMITS, [PID]) == before, "the wheel changed the box or the plot"
            assert page.evaluate("() => document.activeElement.id") == f"color-min-{PID}"
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_a_burst_of_presses_is_one_undo_step(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(server))
            start = page.evaluate(LIMITS, [PID])
            page.locator(_box("min")).focus()
            for _ in range(5):
                page.keyboard.press("ArrowUp")
            _at(page, "min", 5)
            until(page, "([s]) => !document.querySelector(s).disabled", [f"#plot-undo-{PID}"], timeout=20)
            page.click(f"#plot-undo-{PID}")
            until(page, "([pid, v]) => { const gd = document.querySelector('.tile[data-tile-id=\"' + pid + '\"] .js-plotly-plot');"
                        " const t = gd && gd.data && gd.data.find(x => x.marker && x.marker.colorbar && Array.isArray(x.marker.color));"
                        " return !!t && t.marker.cmin === v; }", [PID, start["cmin"]], timeout=20)
            assert json.dumps(page.evaluate(LIMITS, [PID])["boxes"]) == json.dumps(start["boxes"])
            assert not errors, errors
            page.close()
        finally:
            browser.close()


def test_large_plot_mode_keys_step_one_notch(large_server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(large_server))
            page.locator(_box("min")).focus()
            page.keyboard.press("ArrowUp")
            _at(page, "min", 1)
            for _ in range(3):
                page.keyboard.press("ArrowUp")
            _at(page, "min", 4)
            page.keyboard.press("ArrowDown")
            _at(page, "min", 3)
            assert not errors, errors
            page.close()
        finally:
            browser.close()


# `([pid, want]) => true|null`: the points drawn (every trace's x that is a number) are `want`
POINTS_ARE = """([pid, want]) => {
    const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot');
    if (!gd || !gd.data) return null;
    let n = 0;
    for (const t of gd.data) if (t && t.x && t.x.length) for (let i = 0; i < t.x.length; i++) if (t.x[i] !== null && t.x[i] !== undefined && !Number.isNaN(t.x[i])) n++;
    return n === want ? true : null;
}"""


def _points(page):
    return page.evaluate("""([pid]) => { const gd = document.querySelector('.tile[data-tile-id="' + pid + '"] .js-plotly-plot'); let n = 0;
        for (const t of gd.data) if (t && t.x && t.x.length) for (let i = 0; i < t.x.length; i++) if (t.x[i] !== null && t.x[i] !== undefined && !Number.isNaN(t.x[i])) n++;
        return n; }""", [PID])


@pytest.mark.parametrize("log", [False, True], ids=["linear", "log"])
@pytest.mark.parametrize("mode", ["regular", "large"])
def test_hide_outliers_hides_nothing_at_or_beyond_the_data_ends_and_everything_when_min_passes_max(request, mode, log):
    """Operator rule: with Hide Outliers the plot goes blank only when Min is above Max. A Min at or below the data minimum, or a Max at
    or above the maximum, never hides a point, typed or reached by arrows, at the end notch or beyond it."""
    root = request.getfixturevalue("server" if mode == "regular" else "large_server")
    lo, hi = 102.97683205853679, 9949.681746793087                    # total_counts, the data range
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, errors = _open(browser, _link(root, color=LOG if log else LINEAR, hideOutliers=True))
            full = _points(page)
            proxy = full - 200                                  # the colour bar's one-point trace is counted too
            assert proxy in (0, 1), full
            # beyond the ends, typed: nothing hidden; then one arrow lands on the end notch itself: still nothing hidden
            _type(page, "max", hi * 2)
            until(page, POINTS_ARE, [PID, full], timeout=20)
            page.locator(_box("max")).focus()
            page.keyboard.press("ArrowDown")
            _at(page, "max", HI_NOTCH, shown=False)
            until(page, POINTS_ARE, [PID, full], timeout=20)
            _type(page, "min", lo / 2)
            until(page, POINTS_ARE, [PID, full], timeout=20)
            page.locator(_box("min")).focus()
            page.keyboard.press("ArrowUp")
            _at(page, "min", 0, shown=False)
            until(page, POINTS_ARE, [PID, full], timeout=20)
            # Min above Max hides every point: Max typed low, Min stepped up past it
            _type(page, "max", 150)
            page.locator(_box("min")).focus()
            for _ in range(60):
                page.keyboard.press("PageUp")
                lim = page.evaluate(LIMITS, [PID])
                if lim["cmin"] is not None and lim["cmax"] is not None and lim["cmin"] > lim["cmax"]:
                    break
            assert lim["cmin"] > lim["cmax"], lim
            until(page, POINTS_ARE, [PID, proxy], timeout=20)
            assert not errors, errors
            page.close()
        finally:
            browser.close()
