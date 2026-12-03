"""Show only this group, and the shorter list of the switches (0.8.3, panels-groups-083.md 3, slice V2): Alt+click on an eye, Shift+E on a
row and the row menu show only one group; on the one group that is on they show all. The list that is stored is the shorter of the
groups that are off and the groups that are on (`recipe.visible`), which changes its mode in the click that makes the other list
shorter, and says where a new group starts. Every click is one undo step and asks the server for nothing.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import C, P, _plot, _traces, _wait_legend, by  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import (  # noqa: E402,F401  (fixtures: served, page)
    A, CELL_TYPE, GA, GB, _grouping, _open, _ready, _recipe, served, page)
from annzarro.tests.browser.test_group_eye_toggle import HAS_FOCUS_EYE, _eye, _inherited  # noqa: E402,F401
from annzarro.tests.browser.test_group_off_consumers import _points  # noqa: E402
from annzarro.tests.browser.test_grouping_empty_groups import (  # noqa: E402,F401
    ALL, HAS_FOCUS, ROWMENU, _bulk_menu, _message, _names, _remember_server, _row, _row_menu, _start, _undo)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

TYPES = ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
MANY = {"source": {"type": "obs", "key": "many"}}


def _said(page):
    """The message on screen without the label of its Undo button."""
    return page.evaluate("(s) => document.querySelector(s + ' .cgrp-message__text').textContent.replace(/\\s+/g, ' ').trim()", A)


def _key(name):
    return [f"c:{name}"]


def _visible(page):
    return _recipe(page).get("visible")


def _off_names(page):
    return page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row--off .cgg-name')].map((e) => e.textContent)", A)


def _alt_click(page, name):
    page.hover(_row(name))
    page.keyboard.down("Alt")
    page.click(_eye(name))
    page.keyboard.up("Alt")


def _focus_row(page, name):
    page.evaluate("([s, n]) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === n).focus()", [A, name])


def _wait_visible(page, present):
    until(page, f"(id) => {'!!' if present else '!'}window.PanelManager.getPanel(id).getRecipe().visible", GA)


def test_alt_click_shows_only_this_group_in_one_step_with_no_request_and_a_second_alt_click_shows_all(page):
    _open(page, page._served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=[CELL_TYPE])}, open_ids=(P, GA))
    _ready(page)
    _wait_legend(page, ["NK cell"])
    assert _points(page) == 1200
    asked, undo = len(page.calls), _undo(page)
    _alt_click(page, "NK cell")
    _wait_visible(page, True)
    assert _visible(page) == {"mode": "only", "keys": [_key("NK cell")]}
    assert not _recipe(page).get("groupOverrides"), "no entry is made"
    assert _off_names(page) == [t for t in TYPES if t != "NK cell"]
    assert _said(page).startswith("Showing only NK cell. The other 5 groups are off, and a new group starts off.")
    assert _undo(page) == undo + 1
    until(page, "([t]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && gd.data.filter((d) => d.name && d.name !== 'Focused Cell').every((d) => d.name === 'NK cell'); }", [C])
    assert _points(page) == 200, "the plot beside it draws NK cell's points only"
    waits.expect_stays(lambda: len(page.calls) == asked, "show only asks the server for nothing", page=page, seconds=0.8)
    # one Undo step brings every group back
    page.click(f"{A} .cgrp-message__undo")
    _wait_visible(page, False)
    assert _off_names(page) == [] and _undo(page) == undo
    _wait_legend(page, ["NK cell", "B cell"])
    assert _points(page) == 1200
    # Alt+click on the one that is on shows all, again in one step
    _alt_click(page, "NK cell")
    _wait_visible(page, True)
    _alt_click(page, "NK cell")
    _wait_visible(page, False)
    assert _said(page).startswith("5 groups turned on.")
    assert _undo(page) == undo + 2
    assert _off_names(page) == []


def test_shift_e_and_the_menu_item_do_the_same_and_the_row_keeps_the_focus(page):
    _start(page)
    undo = _undo(page)
    _focus_row(page, "T cell")
    page.keyboard.press("Shift+E")
    _wait_visible(page, True)
    assert _visible(page) == {"mode": "only", "keys": [_key("T cell")]}
    until(page, HAS_FOCUS, [A, "T cell"])
    assert _undo(page) == undo + 1
    items = _row_menu(page, "T cell")
    assert "Show all groupsShift+E" in items and "Show only this groupShift+E" not in items, items
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Show all groups')")
    _wait_visible(page, False)
    items = _row_menu(page, "NK cell")
    assert items[items.index("Turn offE") + 1] == "Show only this groupShift+E", items
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Show only this group')")
    _wait_visible(page, True)
    assert _visible(page) == {"mode": "only", "keys": [_key("NK cell")]}
    assert _undo(page) == undo + 3
    until(page, HAS_FOCUS, [A, "NK cell"])


def test_one_by_one_the_stored_list_is_the_shorter_and_the_click_that_changes_it_says_where_a_new_group_starts(page):
    _start(page)
    undo = _undo(page)

    def toggle(name):
        page.hover(_row(name))
        page.click(_eye(name))

    for i, name in enumerate(TYPES[:3], 1):
        toggle(name)
        until(page, "([id, n]) => ((window.PanelManager.getPanel(id).getRecipe().visible || {}).keys || []).length === n", [GA, i])
    assert _visible(page)["mode"] == "except", "3 of 6 is a tie"
    toggle(TYPES[3])                                      # the 4th: the list of the 2 that are on is shorter
    until(page, "(id) => window.PanelManager.getPanel(id).getRecipe().visible.mode === 'only'", GA)
    assert [k[0] for k in _visible(page)["keys"]] == ["c:Dendritic", "c:Platelet"]
    assert _said(page).endswith("More groups are off than on now, so a new group starts off.")
    status = page.inner_text(f"{A} .cgrp-status__text")
    assert status.endswith("4 groups off (1,150 cells) · new groups start off"), status
    assert _undo(page) == undo + 4
    toggle("Monocyte")                                    # back to 3 and 3: stays only
    until(page, "(id) => window.PanelManager.getPanel(id).getRecipe().visible.keys.length === 3", GA)
    assert _visible(page)["mode"] == "only" and "More groups" not in _said(page)
    toggle("NK cell")                                     # 2 off: except again
    until(page, "(id) => window.PanelManager.getPanel(id).getRecipe().visible.mode === 'except'", GA)
    assert len(_visible(page)["keys"]) == 2
    assert _said(page).endswith("More groups are on than off now, so a new group starts on.")
    assert "new groups start off" not in page.inner_text(f"{A} .cgrp-status__text")
    assert _undo(page) == undo + 6, "each click is one undo step"


def test_a_group_that_appears_later_starts_off_under_only_and_on_under_except(page):
    kept = {**CELL_TYPE, "levels": ["c:B cell", "c:T cell", "c:NK cell"], "rest": "other"}
    _start(page, partitionings=[kept])
    _alt_click(page, "B cell")
    _wait_visible(page, True)
    more = {**kept, "levels": ["c:B cell", "c:T cell", "c:NK cell", "c:Monocyte"]}
    page.evaluate("([id, p]) => window.PanelManager.getPanel(id).updateConfig({ partitionings: [p] })", [GA, more])
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')].some((e) => e.textContent === 'Monocyte')", A)
    assert "cgg-row--off" in page.get_attribute(_row("Monocyte"), "class"), "a new group starts off under only"
    page.evaluate("([id, v]) => window.PanelManager.getPanel(id).updateConfig({ visible: v })", [GA, {"mode": "except", "keys": [_key("B cell")]}])
    page.evaluate("([id, p]) => window.PanelManager.getPanel(id).updateConfig({ partitionings: [p] })", [GA, {**kept, "levels": more["levels"] + ["c:Dendritic"]}])
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')].some((e) => e.textContent === 'Dendritic')", A)
    assert "cgg-row--off" not in page.get_attribute(_row("Dendritic"), "class"), "a new group starts on under except"


def test_under_only_a_group_off_in_an_inner_grouping_and_not_named_has_an_enabled_eye_and_a_click_names_it(page):
    _inherited(page, {"visible": {"mode": "only", "keys": [['g:["c:T cell"]']]}})
    eye = _eye("NK cell")
    assert page.get_attribute(eye, "aria-disabled") is None, "off both ways: the own switch makes the eye enabled"
    assert "cgg-row--off" in page.get_attribute(_row("NK cell"), "class")
    undo = _undo(page)
    page.click(eye)
    until(page, "(s) => document.querySelector(s + ' .cgrp-message').textContent.includes('still off')", A)
    assert _said(page).startswith("Turned on NK cell here. It is still off in 'Cell types'. Turn it on there.")
    assert _undo(page) == undo + 1
    assert "cgg-row--off" in page.get_attribute(_row("NK cell"), "class"), "still off through the inner grouping"
    assert page.get_attribute(_eye("NK cell"), "aria-disabled") == "true"


def test_show_only_on_a_group_off_in_another_grouping_says_it_is_still_off_there(page):
    _inherited(page, {"visible": {"mode": "except", "keys": [['g:["c:T cell"]']]}})
    undo = _undo(page)
    page.hover(_row("T cell"))
    page.keyboard.down("Alt")
    page.click(_eye("T cell"))
    page.keyboard.up("Alt")
    until(page, "(id) => !!window.PanelManager.getPanel(id).getRecipe().visible && window.PanelManager.getPanel(id).getRecipe().visible.mode === 'only'", GA)
    assert _undo(page) == undo + 1
    # the one group that is off by the inner grouping is NK cell; Alt+click on it names the selection and says why it is still off
    page.hover(_row("NK cell"))
    page.keyboard.down("Alt")
    page.click(_eye("NK cell"))
    page.keyboard.up("Alt")
    until(page, "(s) => document.querySelector(s + ' .cgrp-message').textContent.includes('still off')", A)
    assert _said(page).startswith("Showing only NK cell here. It is still off in 'Cell types'. Turn it on there.")


def test_the_collected_small_group_stays_on_and_the_message_says_so(page):
    _start(page, small={"threshold": 10, "mode": "collect"})
    _alt_click(page, "NK cell")
    _wait_visible(page, True)
    assert _said(page).startswith("Showing only NK cell. The other 4 groups are off, and a new group starts off. The collected small group stays (Settings, Small groups).")
    small = [n for n in _names(page) if n.startswith("Small groups")][0]
    assert "cgg-row--off" not in page.get_attribute(_row(small), "class")
    assert _visible(page) == {"mode": "only", "keys": [_key("NK cell")]}


def test_a_list_of_1200_groups_shows_only_one_with_one_key_and_a_short_link_and_keeps_the_scroll_and_freeze_all(page):
    _start(page, partitionings=[MANY])
    before = len(json.dumps(_recipe(page)))
    page.evaluate("(s) => { document.querySelector(s + ' .cgg-grid').scrollTop = 4000; }", A)
    until(page, "(s) => document.querySelector(s + ' .cgg-grid').scrollTop === 4000 && [...document.querySelectorAll(s + ' .cgg-row')].some((r) => Number(r.dataset.index) > 100)", A)
    names = _names(page)
    # the rows of a list of 1,200 are drawn as the list scrolls: the click goes to the eye of the row that is there
    page.evaluate("""([s, n]) => { const r = [...document.querySelectorAll(s + ' .cgg-row')].find((x) => x.querySelector('.cgg-name').textContent === n);
        r.querySelector('.cgg-eye').dispatchEvent(new MouseEvent('click', { altKey: true, bubbles: true })); }""", [A, names[len(names) // 2]])
    _wait_visible(page, True)
    visible = _visible(page)
    assert visible["mode"] == "only" and len(visible["keys"]) == 1
    assert len(json.dumps(_recipe(page))) - before < 200, "one key, not 1,199 entries"
    assert not _recipe(page).get("groupOverrides")
    assert page.evaluate("(s) => document.querySelector(s + ' .cgg-grid').scrollTop", A) == 4000, "the list keeps its place"
    assert _bulk_menu(page)["freeze"][1] is False, "Freeze all is still offered: no room is used by the switches"
    page.keyboard.press("Escape")
    # Turn all groups on: the field is gone, one step
    undo = _undo(page)
    items = _bulk_menu(page)
    assert items["turn-on"][0] == "Turn all groups on (1,199)", items["turn-on"]
    page.click(f"{ALL} [data-bulk='turn-on']")
    _wait_visible(page, False)
    assert _undo(page) == undo + 1


def test_turn_all_groups_on_under_only_clears_the_field_in_one_step(page):
    _start(page)
    _alt_click(page, "B cell")
    _wait_visible(page, True)
    undo = _undo(page)
    _bulk_menu(page)
    page.click(f"{ALL} [data-bulk='turn-on']")
    _wait_visible(page, False)
    assert _said(page).startswith("5 groups turned on.")
    assert _undo(page) == undo + 1


def test_a_change_of_the_factors_clears_a_show_only_selection_says_so_and_undo_brings_both_back(page):
    _start(page)
    _alt_click(page, "NK cell")
    _wait_visible(page, True)
    assert _visible(page)["mode"] == "only"
    undo = _undo(page)
    page.evaluate("(id) => window.PanelManager.getPanel(id).addFactor({ source: { type: 'obs', key: 'condition' } })", GA)
    _wait_visible(page, False)
    assert _undo(page) == undo + 1, "the factor and the selection are one step"
    assert _said(page).endswith("The groups were set to show only some. The factors changed, so every group is on again.")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')].some((e) => e.textContent.includes(' | '))", A)
    assert _off_names(page) == [], "every group of the new list is on"
    page.click(f"{A} .cgrp-message__undo")
    _wait_visible(page, True)
    assert _visible(page) == {"mode": "only", "keys": [_key("NK cell")]}
    assert len(_recipe(page)["partitionings"]) == 1


def test_an_except_list_is_kept_when_the_factors_change(page):
    _start(page)
    page.hover(_row("NK cell"))
    page.click(_eye("NK cell"))
    _wait_visible(page, True)
    page.evaluate("(id) => window.PanelManager.getPanel(id).addFactor({ source: { type: 'obs', key: 'condition' } })", GA)
    until(page, "(id) => window.PanelManager.getPanel(id).getRecipe().partitionings.length === 2", GA)
    assert _visible(page) == {"mode": "except", "keys": [_key("NK cell")]}
    assert "The groups were set to show only some" not in _said(page)
