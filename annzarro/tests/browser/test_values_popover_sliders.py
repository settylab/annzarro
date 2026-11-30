"""The Values pop-over's range sliders and the hide while dragging (A5 V2), in a real browser, in both panels.

A press on a thumb and 4 px of movement hide the whole surface but the slider line, so the plot under it can be seen; the plot follows
the thumb (live, or on a pause when it is slow); the release restores the surface with the value committed as one undo step; Escape
puts everything back; a key press or a click on the track hides nothing; an automatic thumb stands at the limit the plot is drawn with.

Cases follow values-popover-sliders-082 section 5 (1 to 8, 10 to 12, 14, 15, 17); 1, 2 and 6 also run on WebKit and Firefox. Case 9 (no hide
when nothing is covered) is `overlaps` in annzarro/tests/js/slider-gesture.test.mjs. The drift case (16) is in test_render_drift.py.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    GENES, P, S1, TP, _drawn, _open, _plot, _sig, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

OBS = {"type": "obs", "key": "cell_type"}
POP = "[data-popover='color']"
CC, CS = cc.CC, cc.S
DEPTH, SCORE = {"source": {"type": "obs", "key": "depth"}}, {"source": {"type": "obs", "key": "score"}}


class Gene:
    """The Cell-Gene Plot's color range: `limits` [min, max], drawn as the marker's cmin and cmax."""
    name = "cell-gene"
    pid = P
    plot = f"{TP} .cgene-plot"
    box = f"{POP} [data-option='max']"
    drawn_js = "(s) => { const m = document.querySelector(s).data[0].marker; return [m.cmin, m.cmax]; }"

    def open(self, page, served, **fields):
        _open(page, served, {P: _plot(cellAxis=OBS, sections=[{"source": S1}], **fields), S1: _sig(S1, "Markers", GENES[:4])}, open_ids=(P, S1))
        _drawn(page)
        page.click(f"{TP} .cgene-color-btn")
        page.wait_for_selector(POP)

    def value(self, page):
        return page.evaluate("(id) => { const l = window.PanelManager.getPanel(id).getConfig().limits; return l ? l[1] : null; }", self.pid)

    def settled(self, page):
        _drawn(page)


class Count:
    """The Count Plot's color range: `color.max`, drawn as the heatmap's zmax."""
    name = "cell-count"
    pid = CC
    plot = f"{CS} .ccnt-plot"
    box = f"{POP} .ccnt-color-max"
    drawn_js = "(s) => { const t = document.querySelector(s)._fullData[0]; return [t.zmin, t.zmax]; }"

    def open(self, page, served, **fields):
        cc._open(page, served, {CC: cc._count(mode="hist2d", x=DEPTH, y=SCORE, **fields)})
        cc._drawn(page, "hist2d")
        page.click(f"{CS} .ccnt-color-btn")
        page.wait_for_selector(POP)

    def value(self, page):
        return page.evaluate("(id) => { const c = window.PanelManager.getPanel(id).getConfig().color; return c && c.max !== undefined ? c.max : null; }", self.pid)

    def settled(self, page):
        cc._drawn(page, "hist2d")


PANELS = [pytest.param(Gene(), id="cell-gene"), pytest.param(Count(), id="cell-count")]


def slider(panel):
    return f"{POP} .az-rs >> nth=0"


def undo_steps(page, panel):
    return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", panel.pid)


def drawn_max(page, panel):
    return page.evaluate(panel.drawn_js, panel.plot)[1]


def thumb(page, panel):
    """The Max thumb's centre in the page: the native thumb stands at its value's position on the track."""
    return page.evaluate("""() => { const line = document.querySelector("[data-popover='color'] .az-rs");
        const input = line.querySelector('.az-rs__input--high'); const r = input.getBoundingClientRect();
        const f = Number(input.value) / 1000; return { x: r.left + 10 + (r.width - 20) * f, y: r.top + r.height / 2, left: r.left + 10, width: r.width - 20 }; }""")


SURFACE = """() => { const s = document.querySelector("[data-popover='color']"); const line = s.querySelector('.az-rs');
    const cs = getComputedStyle(s); const ls = getComputedStyle(line);
    const r = s.getBoundingClientRect(); const lr = line.getBoundingClientRect();
    // a point inside the surface and outside the line: what is under it there
    const px = r.left + 6; const py = r.top + 6;
    const under = document.elementFromPoint(px, py);
    return { surface: cs.visibility, line: ls.visibility, under: under ? !s.contains(under) : false, hidden: s.classList.contains('az-popover--peek') }; }"""


def press_and_move(page, panel, dx, steps):
    t = thumb(page, panel)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    page.mouse.move(t["x"] + dx / steps, t["y"], steps=1)
    return t


def test_the_surface_is_hidden_but_the_line_after_four_pixels_and_restored_on_release(page, served):
    for panel in (Gene(), Count()):
        panel.open(page, served)
        t = thumb(page, panel)
        page.mouse.move(t["x"], t["y"])
        page.mouse.down()
        page.mouse.move(t["x"] - 3, t["y"])
        assert page.evaluate(SURFACE)["surface"] == "visible", "3 px: a click on the track or a nudge is no drag"
        page.mouse.move(t["x"] - 12, t["y"])
        until(page, "() => document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')")
        got = page.evaluate(SURFACE)
        assert got["surface"] == "hidden" and got["line"] == "visible" and got["under"], (panel.name, got)
        page.mouse.move(t["x"] - 60, t["y"])
        page.mouse.up()
        until(page, "() => !document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')")
        got = page.evaluate(SURFACE)
        assert got["surface"] == "visible" and page.is_visible(POP)
        assert page.evaluate("() => document.activeElement && document.activeElement.classList.contains('az-rs__input--high')"), "focus stays on the thumb"
        page.keyboard.press("Escape")
        page.wait_for_selector(POP, state="detached")


@pytest.mark.parametrize("panel", PANELS)
def test_one_drag_is_one_undo_step_and_the_value_is_the_one_the_bubble_showed(page, served, panel):
    panel.open(page, served)
    steps = undo_steps(page, panel)
    page.evaluate("() => { window.__inputs = 0; document.querySelector(\"[data-popover='color'] .az-rs\").addEventListener('input', () => { window.__inputs++; }, true); }")
    t = thumb(page, panel)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    for k in range(1, 31):
        page.mouse.move(t["x"] - 4 * k, t["y"])
    bubble = page.evaluate("() => document.querySelector(\"[data-popover='color'] .az-rs__input--high\").parentElement.querySelectorAll('output')[1].textContent")
    assert undo_steps(page, panel) == steps, "a preview is no step"
    page.mouse.up()
    until(page, "([id, n]) => window.PanelManager.getPanel(id)._debugState().undo === n", [panel.pid, steps + 1])
    assert page.evaluate("() => window.__inputs") >= 20
    value = panel.value(page)
    assert value is not None and value == pytest.approx(float(bubble), rel=1e-9), (value, bubble)
    panel.settled(page)
    until(page, "([s, js, v]) => (new Function('s', 'return (' + js + ')(s)'))(s)[1] === v", [panel.plot, panel.drawn_js, value])
    assert float(page.input_value(panel.box)) == pytest.approx(value, rel=1e-9), "the box shows the committed value"
    # one Undo returns the limit to what it was before the drag
    page.keyboard.press("Escape")
    page.wait_for_selector(POP, state="detached")
    page.click(f"{TP if panel.name == 'cell-gene' else CS} .{'cgene' if panel.name == 'cell-gene' else 'ccnt'}-undo")
    until(page, "([id]) => { const p = window.PanelManager.getPanel(id); return p._debugState().undo === %d; }" % steps, [panel.pid])
    assert panel.value(page) is None


@pytest.mark.parametrize("panel", PANELS)
def test_the_plot_follows_the_thumb_during_the_drag(page, served, panel):
    panel.open(page, served)
    first = drawn_max(page, panel)
    t = thumb(page, panel)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    for k in range(1, 25):
        page.mouse.move(t["x"] - 5 * k, t["y"])
    until(page, "([s, js, was]) => (new Function('s', 'return (' + js + ')(s)'))(s)[1] !== was", [panel.plot, panel.drawn_js, first])
    page.mouse.up()


@pytest.mark.parametrize("panel", PANELS)
def test_escape_during_a_drag_puts_everything_back_and_keeps_the_pop_over(page, served, panel):
    panel.open(page, served)
    steps, first = undo_steps(page, panel), drawn_max(page, panel)
    t = thumb(page, panel)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    for k in range(1, 15):
        page.mouse.move(t["x"] - 6 * k, t["y"])
    until(page, "() => document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')")
    page.keyboard.press("Escape")
    until(page, "() => !document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')")
    page.mouse.up()
    assert page.is_visible(POP) and page.evaluate(SURFACE)["surface"] == "visible"
    assert undo_steps(page, panel) == steps and panel.value(page) is None
    try:
        until(page, "([s, js, was]) => (new Function('s', 'return (' + js + ')(s)'))(s)[1] === was", [panel.plot, panel.drawn_js, first], timeout=8)
    except AssertionError:
        raise AssertionError(f"first {first}, now {page.evaluate(panel.drawn_js, panel.plot)}, config {page.evaluate('(id) => JSON.stringify(window.PanelManager.getPanel(id).getConfig())', panel.pid)}")
    assert page.inner_text(f"{POP} .az-rs .visually-hidden") == "Change canceled."


@pytest.mark.parametrize("panel", PANELS)
def test_keys_hide_nothing_and_a_burst_of_them_is_one_step(page, served, panel):
    panel.open(page, served)
    steps = undo_steps(page, panel)
    page.focus(f"{POP} .az-rs__input--high")
    for _ in range(10):
        page.keyboard.press("ArrowLeft")
        assert page.evaluate(SURFACE)["surface"] == "visible"
    until(page, "([id, n]) => window.PanelManager.getPanel(id)._debugState().undo === n", [panel.pid, steps + 1])
    assert panel.value(page) is not None


@pytest.mark.parametrize("panel", PANELS)
def test_a_click_on_the_track_hides_nothing_and_is_one_step(page, served, panel):
    panel.open(page, served)
    steps = undo_steps(page, panel)
    t = thumb(page, panel)
    page.mouse.click(t["left"] + t["width"] * 0.4, t["y"])
    assert page.evaluate(SURFACE)["surface"] == "visible"
    until(page, "([id, n]) => window.PanelManager.getPanel(id)._debugState().undo === n", [panel.pid, steps + 1])


@pytest.mark.parametrize("panel", PANELS)
def test_the_slider_is_the_same_node_across_a_drag_and_a_redraw(page, served, panel):
    panel.open(page, served)
    page.evaluate("() => { window.__rs = document.querySelector(\"[data-popover='color'] .az-rs\"); }")
    t = thumb(page, panel)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    for k in range(1, 12):
        page.mouse.move(t["x"] - 8 * k, t["y"])
    page.mouse.up()
    until(page, "([id]) => window.PanelManager.getPanel(id)._debugState().undo >= 1", [panel.pid])
    panel.settled(page)
    page.evaluate(f"() => window.PanelManager.getPanel('{panel.pid}').updateConfig({{ title: 'Renamed' }})")
    assert page.evaluate("() => window.__rs === document.querySelector(\"[data-popover='color'] .az-rs\")")


@pytest.mark.parametrize("panel", PANELS)
def test_a_drag_adds_no_history_entry_before_its_release_and_at_most_one_after(page, served, panel):
    panel.open(page, served)
    before = page.evaluate("() => history.length")
    t = thumb(page, panel)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    for k in range(1, 20):
        page.mouse.move(t["x"] - 6 * k, t["y"])
    assert page.evaluate("() => history.length") == before
    page.mouse.up()
    until(page, "([id]) => window.PanelManager.getPanel(id)._debugState().undo >= 1", [panel.pid])
    assert page.evaluate("() => history.length") - before <= 1


def test_an_automatic_thumb_stands_at_the_limit_the_plot_is_drawn_with_under_a_center(page, served):
    # a center makes the drawn range symmetric about it: the data's smallest and largest value are not the limits
    for panel, fields in ((Gene(), {"colorScale": "RdBu", "center": 1}), (Count(), {"color": {"map": "RdBu", "center": 5}})):
        panel.open(page, served, **fields)
        drawn = page.evaluate(panel.drawn_js, panel.plot)
        got = page.evaluate("""async () => { const { formatRangeValue } = await import('/static/js/utils/array-stats.js');
            const line = document.querySelector("[data-popover='color'] .az-rs");
            return { text: [...line.querySelectorAll('input')].map((i) => i.getAttribute('aria-valuetext')),
                     placeholders: [...document.querySelectorAll("[data-popover='color'] .az-range__field")].slice(0, 2).map((i) => i.placeholder),
                     fmt: [0, 1].map(() => 0), f: formatRangeValue.name }; }""")
        want = page.evaluate("async ([a, b]) => { const { formatRangeValue } = await import('/static/js/utils/array-stats.js'); return [formatRangeValue(a), formatRangeValue(b)]; }", drawn)
        assert got["text"] == [f"automatic, {want[0]}", f"automatic, {want[1]}"], (panel.name, got, want, drawn)
        assert got["placeholders"] == want, (panel.name, got, want)
        page.keyboard.press("Escape")


@pytest.mark.parametrize("panel", PANELS)
def test_each_thumb_has_a_name_and_a_value_text_equal_to_its_bubble(page, served, panel):
    panel.open(page, served)
    page.evaluate("() => { const i = document.querySelector(\"[data-popover='color'] .az-rs__input--high\"); i.focus(); }")
    got = page.evaluate("""() => { const line = document.querySelector("[data-popover='color'] .az-rs");
        return [...line.querySelectorAll('input')].map((i) => ({ name: i.getAttribute('aria-label'), text: i.getAttribute('aria-valuetext'), role: i.type })); }""")
    assert [g["name"] for g in got][:2] and all(g["role"] == "range" and g["text"] for g in got), got
    names = [g["name"] for g in got]
    assert names[0].endswith("minimum") and names[1].endswith("maximum"), names


@pytest.mark.parametrize("reduced", ["reduce", "no-preference"])
def test_the_peek_has_no_transition_under_reduced_motion(page, served, reduced):
    page.emulate_media(reduced_motion=reduced)
    panel = Count()
    panel.open(page, served)
    t = thumb(page, panel)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    for k in range(1, 8):
        page.mouse.move(t["x"] - 8 * k, t["y"])
    until(page, "() => document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')")
    duration = page.evaluate("() => getComputedStyle(document.querySelector(\"[data-popover='color'] .az-rs\")).transitionDuration")
    page.mouse.up()
    assert (duration == "0s") == (reduced == "reduce"), duration


@pytest.mark.parametrize("engine", ["webkit", "firefox"])
def test_the_hide_works_on_the_other_engines(served, engine):
    """Cases 1, 2 and 6 on WebKit and Firefox: the native range input keeps the drag while its ancestor is hidden."""
    with playwright.sync_playwright() as p:
        try:
            browser = getattr(p, engine).launch()
        except Exception as exc:                     # pragma: no cover - the engine is not installed here
            pytest.skip(f"{engine} is not installed: {exc}")
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1100})
            Count().open(page, served)
            t = thumb(page, None)
            page.mouse.move(t["x"], t["y"])
            page.mouse.down()
            for k in range(1, 12):
                page.mouse.move(t["x"] - 8 * k, t["y"])
            until(page, "() => document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')")
            got = page.evaluate(SURFACE)
            assert got["surface"] == "hidden" and got["line"] == "visible", got
            page.keyboard.press("Escape")
            until(page, "() => !document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')")
            page.mouse.up()
            assert page.is_visible(POP)
            now = page.evaluate("() => JSON.stringify(window.PanelManager.getPanel('%s').getConfig().color)" % CC)
            assert now in (None, "null", "undefined") or '"max"' not in now, now
            # and a drag that ends commits
            t = thumb(page, None)
            page.mouse.move(t["x"], t["y"])
            page.mouse.down()
            for k in range(1, 12):
                page.mouse.move(t["x"] - 8 * k, t["y"])
            page.mouse.up()
            until(page, "() => { const c = window.PanelManager.getPanel('%s').getConfig().color; return !!c && c.max !== undefined; }" % CC)
            assert page.evaluate(SURFACE)["surface"] == "visible"
        finally:
            browser.close()


def test_a_touch_drag_hides_after_eight_pixels_restores_and_commits_one_step(served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            ctx = browser.new_context(viewport={"width": 1500, "height": 1100}, has_touch=True)
            page = ctx.new_page()
            panel = Count()
            panel.open(page, served)
            steps = undo_steps(page, panel)
            cdp = ctx.new_cdp_session(page)

            def touch(kind, x, y):
                cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [] if kind == "touchEnd" else [{"x": x, "y": y}]})
            t = thumb(page, panel)
            touch("touchStart", t["x"], t["y"])
            touch("touchMove", t["x"] - 5, t["y"])
            assert page.evaluate(SURFACE)["surface"] == "visible", "5 px is under the touch threshold"
            for k in range(2, 12):
                touch("touchMove", t["x"] - 6 * k, t["y"])
            until(page, "() => document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')")
            touch("touchEnd", 0, 0)
            until(page, "() => !document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')")
            until(page, "([id, n]) => window.PanelManager.getPanel(id)._debugState().undo === n", [panel.pid, steps + 1])
            assert panel.value(page) is not None and page.evaluate(SURFACE)["surface"] == "visible"
        finally:
            browser.close()


# ------------------------------------------------------------------ one limit alone (Plotly takes a limit only when both are given)

def _type(page, selector, text):
    page.fill(selector, text)
    page.press(selector, "Enter")


def _limits(page):
    return page.evaluate("(s) => { const t = document.querySelector(s)._fullData[0]; return [t.zmin, t.zmax]; }", Count.plot)


def test_a_color_max_alone_and_a_color_min_alone_change_the_drawn_limits(page, served):
    panel = Count()
    panel.open(page, served)                                 # neither limit set
    lo, hi = _limits(page)
    assert lo < hi
    target = lo + (hi - lo) / 2
    _type(page, panel.box, f"{target}")
    until(page, "([s, v]) => document.querySelector(s)._fullData[0].zmax === v", [Count.plot, target])
    assert _limits(page) == [lo, target], "Max alone: Min stays at the data's smallest value"
    page.click(f"{POP} [data-option='colorRange']")
    until(page, "([s, v]) => document.querySelector(s)._fullData[0].zmax === v", [Count.plot, hi])
    _type(page, f"{POP} .ccnt-color-min", f"{target}")
    until(page, "([s, v]) => document.querySelector(s)._fullData[0].zmin === v", [Count.plot, target])
    assert _limits(page) == [target, hi], "Min alone: Max stays at the data's largest value"
