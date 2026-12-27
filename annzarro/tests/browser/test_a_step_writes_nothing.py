"""A step (Undo, Redo) during which the user changed nothing writes no step of its own, whatever they press while its view is drawn.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser.test_memory_guard import STORE
from annzarro.tests.browser.test_plot_options import A, B, DRAWN, _cfgs, _change, _menu, page, server  # noqa: F401  (`page` and `server` are fixtures)
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

T = "cell-table-T"
FILTER = {"logic": "AND", "criteria": [{"condition": ">", "data": "total_counts", "origData": "obs_total_counts_main", "type": "num", "value": ["1"]}]}
#: the panels a step builds are there, and the step is not over before `__let()`
HOLD = """(names) => { const pm = window.PanelManager; window.__drawn = 0;
    const gate = new Promise((open) => { window.__let = open; });
    for (const name of names || ['replacePanel', 'restoreLayout', 'applyLayoutStep']) {
        const real = pm[name].bind(pm);
        pm[name] = async (...args) => { const done = await real(...args); window.__drawn += 1; await gate; return done; };
    } }"""
#: [font size of A, font size of B, colour of A, the panels open] in each entry of the tab, and the entry the page stands on
ENTRIES = """async ([a, b]) => { const deep = await import('/static/js/utils/deeplink.js'); const views = [];
    for (const e of navigation.entries()) {
        const parts = deep.parseDeepLinkLocation(new URL(e.url)), { layout } = await deep.decodeViewPayload(parts.payload), c = layout.panelConfigs;
        views.push([c[a].fontSize ?? null, c[b].fontSize ?? null, c[a].color.key, deep.collectTileIds(layout.hierarchy).length]); }
    return [views, navigation.currentEntry.index]; }"""
LIVE = "([id, key, want]) => { const c = window.PanelManager.getPanel(id).getConfig(); return (key === 'color' ? c.color.key : c[key]) === want; }"
CAN = "(id) => document.getElementById(id).getAttribute('aria-disabled') !== 'true'"


def _entries(page):  # noqa: F811
    return page.evaluate(ENTRIES, [A, B])


def _begin(page, server):  # noqa: F811
    """Two plots and a table with a filter, drawn and at rest."""
    table = {"id": T, "title": "Cells", "columns": [{"type": "obs", "key": "total_counts", "column": ""}], "searchBuilderConfig": FILTER}
    layout = {"v": 1, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 34}, {"percentage": 33}, {"percentage": 33}],
                                     "children": [{"type": "tile", "id": i, "controlsVisible": True} for i in (A, B, T)]}],
              "controlState": {i: True for i in (A, B, T)}, "panelConfigs": {**_cfgs(), T: table}}
    view = base64.urlsafe_b64encode(json.dumps({"v": 1, "subset": None, "layout": layout}).encode()).decode().rstrip("=")
    page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={view}")
    for pid in (A, B):
        page.wait_for_function(DRAWN, arg=pid, timeout=60000)
    wait_until_settled(page)
    page.wait_for_function("() => (history.state || {}).azPage && location.hash.startsWith('#view=z1.')", timeout=30000)


def _made(page, act):  # noqa: F811
    """`act` is a change of the user's: it has its entry."""
    n = page.evaluate("() => navigation.entries().length")
    act()
    page.wait_for_function("(n) => navigation.entries().length === n + 1", arg=n, timeout=20000)
    wait_until_settled(page)


def _font(page, pid, value):  # noqa: F811
    _menu(page, pid, "text")
    _change(page, f"#font-size-{pid}", value)


def _coloured(page, key):  # noqa: F811
    page.evaluate("""([id, key]) => { window.PanelManager.getPanel(id).updateConfig({ color: { type: 'obs', key, column: '' } });
        document.dispatchEvent(new Event('change', { bubbles: true })); }""", [A, key])


def _press(page, way):  # noqa: F811
    page.wait_for_function(CAN, arg=f"view-{way.lower()}", timeout=20000)
    page.click(f"#view-{way.lower()}")


def _harmless(page):  # noqa: F811
    """Presses that change nothing."""
    page.keyboard.press("Shift")
    page.evaluate("""() => { for (const type of ['pointerdown', 'pointerup', 'click', 'wheel']) document.body.dispatchEvent(new Event(type, { bubbles: true })); }""")


@pytest.mark.parametrize("pressed", [False, True], ids=["nothing pressed", "a press that changes nothing"])
@pytest.mark.parametrize("late", ["font", "automatic size", "legend", "table filter"])
def test_a_step_during_which_nothing_was_changed_writes_nothing(page, server, late, pressed):  # noqa: F811
    """Also where the view settles late: Redo still reaches the view the step came from."""
    _begin(page, server)
    act = {"legend": lambda: _coloured(page, "total_counts"), "table filter": lambda: page.click(f".tile[data-tile-id='{T}'] .tile-close")}
    _made(page, act.get(late, lambda: _font(page, B, 14)))
    before, at = _entries(page)
    page.evaluate(HOLD)
    _press(page, "Undo")
    page.wait_for_function("() => window.__drawn > 0", timeout=20000)
    if late == "automatic size":
        page.set_viewport_size({"width": 1100, "height": 700})
    if pressed:
        _harmless(page)
    page.evaluate("() => window.__let()")
    if pressed:
        _harmless(page)      # and right after the landing
    page.wait_for_function(CAN, arg="view-redo", timeout=20000)
    expect_stays(lambda: _entries(page) == [before, at - 1], "no step is written, however late the panels settle", page=page, seconds=6.0)
    if late == "table filter":
        assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria.length", T) == 1
    _press(page, "Redo")
    page.wait_for_function("(at) => navigation.currentEntry.index === at", arg=at, timeout=20000)
    wait_until_settled(page)
    assert _entries(page) == [before, at]


@pytest.mark.parametrize("second", ["Undo", "Redo"])
def test_a_second_press_while_the_first_step_is_drawn_writes_no_step(page, server, second):  # noqa: F811
    _begin(page, server)
    _made(page, lambda: _coloured(page, "total_counts"))
    _made(page, lambda: _font(page, B, 16))
    before, at = _entries(page)
    page.evaluate(HOLD)
    _press(page, "Undo")
    page.wait_for_function("() => window.__drawn > 0", timeout=20000)
    page.click(f"#view-{second.lower()}")
    page.evaluate("() => window.__let()")
    end = at - 2 if second == "Undo" else at
    page.wait_for_function("(at) => navigation.currentEntry.index === at", arg=end, timeout=20000)
    page.wait_for_function(LIVE, arg=[B, "fontSize", before[end][1]], timeout=20000)
    expect_stays(lambda: _entries(page) == [before, end], "neither press is a change", page=page, seconds=5.0)
    for _ in range(at - end):
        _press(page, "Redo")
        wait_until_settled(page)
    page.wait_for_function(LIVE, arg=[B, "fontSize", 16], timeout=20000)
    assert _entries(page) == [before, at], "Redo reaches what it did before"
