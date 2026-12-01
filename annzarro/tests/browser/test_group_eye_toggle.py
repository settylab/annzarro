"""The eye on a group's row in a Cell Grouping's list (0.8.2, group-eye-toggle-082.md): a button that turns the group off and on, the
second way to run the switch the row menu has. Hidden until the row is hovered or focused (like Reset), always shown when the
group is off; disabled with its reason when the group is off in another grouping or is the collected small group; E on a focused
row does the same. One undo step, a message, no request.

Operator, 2026-11-30: "maybe the lines in grouping can get an on/off toggle button (e.g., an eye icon?)".

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import (  # noqa: E402
    C, P, _plot, _traces, _wait_legend, by)
from annzarro.tests.browser.test_cell_grouping_panel import (  # noqa: E402,F401  (fixtures: served, page)
    A, CELL_TYPE, GA, GB, _grouping, _open, _ready, _recipe, served, page)
from annzarro.tests.browser.test_grouping_empty_groups import (  # noqa: E402
    HAS_FOCUS, ROWMENU, _message, _names, _remember_server, _row, _row_menu, _start, _undo)  # noqa: F401
from annzarro.tests.browser.test_group_off_consumers import _points  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

NK = {"name": "NK cell", "key": ["c:NK cell"], "off": True}
PLASMA_OFF = {"name": "Plasmablast", "key": ["c:Plasmablast"], "off": True}
EYE = ".cgg-eye"


def _eye(name):
    return f"{_row(name)} {EYE}"


def _opacity(page, name):
    return page.evaluate("(e) => getComputedStyle(e).opacity", page.query_selector(_eye(name)))


SEEN = """([s, n]) => { const r = [...document.querySelectorAll(s + ' .cgg-row')].find((x) => x.querySelector('.cgg-name').textContent === n);
    return !!r && getComputedStyle(r.querySelector('.cgg-eye')).opacity === '1'; }"""


def _off_entry(page):
    return [o for o in (_recipe(page).get("groupOverrides") or []) if o.get("off")]


def _away(page):
    page.mouse.move(2, 2)


def test_a_click_turns_the_group_off_and_on_with_one_undo_step_each_and_asks_the_server_for_nothing(page):
    _start(page)
    asked = len(page.calls)
    undo = _undo(page)
    cells = page.inner_text(f"{_row('NK cell')} .cgg-cells")
    page.hover(_row("NK cell"))
    page.click(_eye("NK cell"))
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 1", GA)
    assert _recipe(page)["groupOverrides"] == [{"name": "NK cell", "key": ["c:NK cell"], "off": True}]
    row = _row("NK cell")
    assert "cgg-row--off" in page.get_attribute(row, "class")
    assert _message(page).startswith("Turned off NK cell. Its 200 cells are left out of plots, counts and every rest.")
    assert _undo(page) == undo + 1
    assert page.get_attribute(_eye("NK cell"), "aria-pressed") == "false"
    assert "fa-eye-slash" in page.get_attribute(f"{_eye('NK cell')} i", "class")
    assert page.inner_text(f"{row} .cgg-cells") == cells
    until(page, HAS_FOCUS_EYE, "NK cell")                      # the focus follows the toggled row onto its eye
    waits.expect_stays(lambda: len(page.calls) == asked, "turning a group off asks the server for nothing", page=page, seconds=0.8)
    page.click(_eye("NK cell"))
    until(page, "(id) => !(window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    assert _message(page).startswith("Turned on NK cell.")
    assert _undo(page) == undo + 2
    assert page.get_attribute(_eye("NK cell"), "aria-pressed") == "true"
    waits.expect_stays(lambda: len(page.calls) == asked, "turning a group on asks the server for nothing", page=page, seconds=0.8)
    page.click(f"{A} .cgrp-message__undo")           # the message's own undo takes the last step back
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)


HAS_FOCUS_EYE = """(name) => { const r = [...document.querySelectorAll('.tile[data-tile-id="cell-grouping-A"] .cgg-row')].find((x) => x.querySelector('.cgg-name').textContent === name);
    return !!r && document.activeElement === r.querySelector('.cgg-eye'); }"""


def test_the_plots_drop_the_cells_of_a_group_turned_off_by_its_eye(page):
    _open(page, page._served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=[CELL_TYPE])}, open_ids=(P, GA))
    page.wait_for_selector(f"{A} .cgg-row", timeout=30000)
    _wait_legend(page, ["NK cell"])
    assert _points(page) == 1200
    asked = len(page.calls)
    page.hover(_row("NK cell"))
    page.click(_eye("NK cell"))
    until(page, "([t]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !gd.data.some(d => d.name === 'NK cell'); }", [C])
    assert "NK cell" not in [t[0] for t in _traces(page)]
    assert _points(page) == 1000, "1,200 cells, 200 of them in the group that is off"
    page.click(_eye("NK cell"))
    _wait_legend(page, ["NK cell"])
    assert _points(page) == 1200
    waits.expect_stays(lambda: len(page.calls) == asked, "a switch asks the server for nothing", page=page, seconds=0.8)


def test_the_eye_is_seen_only_when_the_row_is_hovered_or_focused_or_the_group_is_off(page):
    _start(page, groupOverrides=[NK])
    _away(page)
    assert _opacity(page, "T cell") == "0", "an on row's eye is hidden at rest"
    assert _opacity(page, "NK cell") == "1", "an off row's eye is always there"
    page.hover(_row("T cell"))
    until(page, SEEN, [A, "T cell"])
    _away(page)
    page.evaluate("([s, n]) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === n).focus()", [A, "T cell"])
    until(page, SEEN, [A, "T cell"])


def test_the_eye_is_a_24_px_target_inside_its_row_clear_of_the_grip_and_the_swatch(page):
    _start(page)
    box = page.locator(_eye("NK cell")).bounding_box()
    row = page.locator(_row("NK cell")).bounding_box()
    assert box["width"] >= 24 and box["height"] >= 24, box
    assert row["y"] <= box["y"] and box["y"] + box["height"] <= row["y"] + row["height"] + 0.5
    for other in (".cgg-grip", ".cgg-swatch"):
        o = page.locator(f"{_row('NK cell')} {other}").bounding_box()
        assert box["x"] >= o["x"] + o["width"] or box["x"] + box["width"] <= o["x"], (other, box, o)


def _inherited(page, extra=None):
    """An outer grouping whose one factor is an inner grouping with NK cell off: the outer NK cell row is off through the inner one only."""
    inner = _grouping(GB, "Cell types", partitionings=[CELL_TYPE], groupOverrides=[NK])
    outer = _grouping(GA, "Grouping 1", partitionings=[{"source": {"type": "cell-group", "key": GB}}], **(extra or {}))
    _open(page, page._served, {GA: outer, GB: inner}, open_ids=(GA, GB))
    _ready(page)
    page.wait_for_selector(f"{A} .cgg-row", timeout=30000)


def test_an_eye_of_a_group_off_in_another_grouping_is_disabled_with_its_reason_and_a_click_says_it(page):
    _inherited(page)
    _away(page)
    eye = _eye("NK cell")
    assert page.get_attribute(eye, "aria-disabled") == "true" and page.get_attribute(eye, "aria-pressed") == "false"
    assert page.get_attribute(eye, "title") == "Off in 'Cell types'. Turn it on there."
    assert _opacity(page, "NK cell") == "1", "visible at rest"
    undo, recipe = _undo(page), _recipe(page)
    page.click(eye, force=True)          # a disabled eye still takes the click, to say why
    until(page, "(s) => document.querySelector(s + ' .cgrp-message').textContent.includes('Turn it on there')", A)
    assert _message(page).startswith("Off in 'Cell types'. Turn it on there.")
    assert _undo(page) == undo and _recipe(page) == recipe


def test_a_group_off_by_its_own_switch_and_by_another_grouping_turns_its_own_off_and_says_it_is_still_off(page):
    own = {"name": "NK cell", "key": ['g:["c:NK cell"]'], "off": True}
    _inherited(page, {"groupOverrides": [own]})
    eye = _eye("NK cell")
    assert page.get_attribute(eye, "aria-disabled") is None, "the own switch makes the eye enabled"
    undo = _undo(page)
    page.click(eye)
    until(page, "(s) => document.querySelector(s + ' .cgrp-message').textContent.includes('still off')", A)
    assert _message(page).startswith("Turned on NK cell here. It is still off in 'Cell types'. Turn it on there.")
    assert _undo(page) == undo + 1
    assert not [o for o in (_recipe(page).get("groupOverrides") or []) if o.get("off")]
    assert "cgg-row--off" in page.get_attribute(_row("NK cell"), "class"), "still off"
    assert page.get_attribute(_eye("NK cell"), "aria-disabled") == "true"


def test_the_collected_small_groups_eye_is_disabled_with_the_settings_reason(page):
    _start(page, small={"threshold": 10, "mode": "collect"})
    row = f"{A} .cgg-row:has(.cgg-name:text-matches('Small groups'))"
    page.hover(row)
    eye = f"{row} {EYE}"
    assert page.get_attribute(eye, "aria-disabled") == "true"
    assert page.get_attribute(eye, "title") == "The collected small group is controlled in Settings, Small groups."
    undo = _undo(page)
    page.click(eye, force=True)
    until(page, "(s) => document.querySelector(s + ' .cgrp-message').textContent.includes('Settings, Small groups')", A)
    assert _message(page).startswith("The collected small group is controlled in Settings, Small groups.")
    assert _undo(page) == undo


def test_a_group_with_0_cells_turns_off_and_the_message_says_it_stays_off(page):
    _start(page, groupOverrides=[{"name": "Plasmablast", "key": ["c:Plasmablast"]}])
    page.hover(_row("Plasmablast"))
    page.click(_eye("Plasmablast"))
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    assert _off_entry(page) == [PLASMA_OFF]
    assert _message(page).startswith("Turned off Plasmablast. It has no cells now and stays off when it has cells again.")


def test_e_on_a_focused_row_toggles_it_and_the_row_keeps_the_focus_and_the_eye_takes_space(page):
    _start(page)
    names = _names(page)
    page.evaluate("([s, n]) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === n).focus()", [A, "NK cell"])
    assert "E" in page.get_attribute(_row("NK cell"), "aria-keyshortcuts").split()
    undo = _undo(page)
    tiles = page.evaluate("() => document.querySelectorAll('.tile').length")
    page.evaluate("() => { window.__seen = []; document.addEventListener('keydown', (e) => window.__seen.push([e.key, e.defaultPrevented]), false); }")
    page.keyboard.press("e")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    assert _undo(page) == undo + 1 and _names(page) == names
    # the row's handler takes the key: no global shortcut (split, close, ...) sees it, and the panel is still there
    assert page.evaluate("() => window.__seen") == [], "the key does not reach the document"
    assert page.evaluate("() => document.querySelectorAll('.tile').length") == tiles
    until(page, HAS_FOCUS, [A, "NK cell"])
    page.keyboard.press("e")
    until(page, "(id) => !(window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    until(page, HAS_FOCUS, [A, "NK cell"])
    # with the focus on the eye (after a click) Space is the button's own
    page.hover(_row("T cell"))
    page.click(_eye("T cell"))
    until(page, HAS_FOCUS_EYE, "T cell")
    page.keyboard.press("Space")
    until(page, "(id) => !(window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    until(page, HAS_FOCUS_EYE, "T cell")


def test_e_on_a_row_that_is_off_in_another_grouping_changes_nothing_and_says_why(page):
    _inherited(page)
    page.evaluate("([s, n]) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === n).focus()", [A, "NK cell"])
    undo = _undo(page)
    page.keyboard.press("e")
    until(page, "(s) => document.querySelector(s + ' .cgrp-message').textContent.includes('Turn it on there')", A)
    assert _undo(page) == undo


def test_the_eye_does_not_start_a_drag(page):
    _start(page)
    names = _names(page)
    undo = _undo(page)
    assert page.get_attribute(_eye("NK cell"), "draggable") == "false"
    assert page.locator(_eye("NK cell")).evaluate("(e) => !!e.closest('[draggable=true]')") is False
    page.hover(_row("NK cell"))
    b = page.locator(_eye("NK cell")).bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    page.mouse.down()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + 80, steps=8)
    page.mouse.move(b["x"] + b["width"] / 2 + 1, b["y"] + 80)
    assert page.query_selector(f"{A} .cgg-row--dragging") is None
    page.mouse.up()
    assert _names(page) == names


def test_the_eye_toggles_while_the_search_filters_and_the_row_stays_listed(page):
    _start(page)
    page.fill(f"{A} .cgg__search", "NK")
    until(page, "(s) => document.querySelectorAll(s + ' .cgg-row').length === 1", A)
    page.hover(_row("NK cell"))
    page.click(_eye("NK cell"))
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    assert _names(page) == ["NK cell"]


def test_with_no_hover_the_eye_is_always_shown_and_a_tap_toggles_it(page, served):
    ctx = page.context.browser.new_context(viewport={"width": 900, "height": 900}, has_touch=True, is_mobile=True)
    try:
        touch = ctx.new_page()
        touch.calls = []
        touch._served = served
        _start(touch)
        assert _opacity(touch, "T cell") == "1"
        touch.tap(_eye("T cell"))
        until(touch, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    finally:
        ctx.close()


def test_screenshots_light_and_dark(page):
    shots = os.environ.get("ANNZARRO_SHOTS")
    _inherited(page, {"groupOverrides": [{"name": "T cell", "key": ['g:["c:T cell"]'], "off": True}]})
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        page.hover(_row("B cell"))
        until(page, SEEN, [A, "B cell"])
        if shots:
            page.locator(f"{A} .cgg-grid").screenshot(path=os.path.join(shots, f"group-eye-{scheme}.png"))
    assert page.get_attribute(_eye("T cell"), "aria-pressed") == "false"


MANY = {"source": {"type": "obs", "key": "many"}}
SCROLL = "(s) => document.querySelector(s + ' .cgg-grid').scrollTop"


def test_in_a_large_grouping_a_toggle_keeps_the_scroll_the_focus_and_is_one_undo_step(page):
    _start(page, partitionings=[MANY])
    page.evaluate("(s) => { const g = document.querySelector(s + ' .cgg-grid'); g.scrollTop = 600 * 28; g.dispatchEvent(new Event('scroll')); }", A)
    until(page, "(s) => { const g = document.querySelector(s + ' .cgg-grid'); return g.scrollTop === 600 * 28 && g.querySelectorAll('.cgg-row').length > 5 && g.querySelectorAll('.cgg-row').length < 80 && [...g.querySelectorAll('.cgg-row')].some((r) => r.dataset.index === '604'); }", A)
    drawn = page.evaluate("(s) => document.querySelectorAll(s + ' .cgg-row').length", A)
    top = page.evaluate(SCROLL, A)
    name = page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.dataset.index === '604').querySelector('.cgg-name').textContent", A)
    undo = _undo(page)
    asked = len(page.calls)
    # the eye
    page.hover(_row(name))
    page.click(_eye(name))
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    until(page, HAS_FOCUS_EYE, name)
    assert page.evaluate(SCROLL, A) == top, "the scroll position is kept"
    assert _undo(page) == undo + 1
    assert abs(page.evaluate("(s) => document.querySelectorAll(s + ' .cgg-row').length", A) - drawn) <= 2, "about 30 row elements whatever the group count"
    # E on the row
    page.evaluate("([s, n]) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === n).focus()", [A, name])
    page.keyboard.press("e")
    until(page, "(id) => !(window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    until(page, HAS_FOCUS, [A, name])
    assert page.evaluate(SCROLL, A) == top
    assert _undo(page) == undo + 2
    waits.expect_stays(lambda: len(page.calls) == asked, "turning a group off and on asks the server for nothing", page=page, seconds=0.8)
