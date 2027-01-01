"""Undo and Redo as a hand presses them: Ctrl goes down first, on the view an Undo has just brought, and the letter follows. The key alone changes nothing.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_url_history import A, B, _font, _size, _start, page, server  # noqa: F401  (`page` and `server` are fixtures)

FONTS = """([a, b, x, y, not]) => { const c = window.PanelManager.saveLayout().panelConfigs; return !!(c[a] && c[b]) && (c[a].fontSize === x && c[b].fontSize === y) !== not; }"""
CAN = "(id) => document.getElementById(id).getAttribute('aria-disabled') !== 'true'"


def _until(page, fonts, reached=True):  # noqa: F811
    """The two plots have these font sizes; `reached` false: no longer."""
    page.wait_for_function(FONTS, arg=[A, B, *fonts, not reached], timeout=30000)


def _keys(page, *keys, between=None):  # noqa: F811
    """As a hand does it; `between`: what is waited for once the first key is down."""
    for key in keys[:-1]:
        page.keyboard.down(key)
        if between:
            between = between()
    page.keyboard.press(keys[-1])
    for key in reversed(keys[:-1]):
        page.keyboard.up(key)


@pytest.mark.parametrize("second", [("Control", "Shift", "z"), ("Control", "y"), ("Control", "z")], ids="+".join)
def test_the_next_step_by_keyboard_right_after_an_undo_counts(page, server, second):  # noqa: F811
    _start(page, server)
    fonts = lambda: (_font(page, A), _font(page, B))  # noqa: E731
    first = fonts()
    _size(page, A, 14)
    _size(page, B, 16)
    page.keyboard.press("Escape")
    page.evaluate("() => document.activeElement && document.activeElement.blur()")
    assert fonts() == (14, 16)
    _keys(page, "Control", "z")
    page.wait_for_function(CAN, arg="view-redo", timeout=20000)      # the Undo has landed
    _until(page, (14, first[1]))
    was = page.evaluate("() => location.href")
    # with Ctrl down, the page writes what the panel it built again has filled in; only then the letter
    _keys(page, *second, between=lambda: page.wait_for_function("(was) => location.href !== was", arg=was, timeout=20000) and None)
    _until(page, first if second == ("Control", "z") else (14, 16))      # the second step counts
    while fonts() != (14, 16):
        page.wait_for_function(CAN, arg="view-redo", timeout=20000)
        was = fonts()
        page.click("#view-redo")
        _until(page, was, reached=False)


KEPT = """([id, key]) => { const c = window.PanelManager.getPanel(id).getConfig(); return key === 'zoom' ? !!c.viewport2D : c.pointSize === 7 && c.autoPointSize === false; }"""
DRAWN = """([id, font]) => { const p = window.PanelManager.getPanel(id), gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return !!p && p.getConfig().fontSize === font && !!(gd && gd._fullLayout && gd._fullLayout.xaxis); }"""
CHANGE = {
    "size": "(id) => window.PanelManager.getPanel(id).updateConfig({ pointSize: 7, autoPointSize: false })",
    "zoom": """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`), x = gd._fullLayout.xaxis.range, y = gd._fullLayout.yaxis.range;
        const half = (r) => [r[0] + (r[1] - r[0]) / 4, r[1] - (r[1] - r[0]) / 4]; return window.Plotly.relayout(gd, { 'xaxis.range': half(x), 'yaxis.range': half(y) }).then(() => null); }""",
}


@pytest.mark.parametrize("what", ["size", "zoom"])
def test_a_size_or_a_zoom_chosen_right_after_an_undo_has_its_own_entry(page, server, what):  # noqa: F811
    """What the page fills in itself has none; what the user chooses has. Holds what is right already."""
    at = lambda: page.evaluate("() => (history.state && history.state.azIdx) || 0")  # noqa: E731
    _start(page, server)
    first = _font(page, A)
    _size(page, A, 14)
    page.keyboard.press("Escape")
    entry = at()
    _keys(page, "Control", "z")
    page.wait_for_function("(n) => ((history.state && history.state.azIdx) || 0) === n", arg=entry - 1, timeout=20000)
    page.wait_for_function(DRAWN, arg=[A, first], timeout=30000)
    page.wait_for_function("() => !window.sessionManager.restoreMarker()", timeout=30000)      # the step has ended
    page.evaluate(CHANGE[what], A)
    page.evaluate("() => document.dispatchEvent(new Event('change', { bubbles: true }))")
    page.wait_for_function(KEPT, arg=[A, what], timeout=10000)
    page.wait_for_function("(n) => ((history.state && history.state.azIdx) || 0) === n", arg=entry, timeout=20000)      # its own entry, after the one the Undo came to
    page.click("#view-undo")
    page.wait_for_function(f"(arg) => !({KEPT})(arg)", arg=[A, what], timeout=30000)
    assert at() == entry - 1
    page.wait_for_function(CAN, arg="view-redo", timeout=20000)
    page.click("#view-redo")
    page.wait_for_function(KEPT, arg=[A, what], timeout=30000)
