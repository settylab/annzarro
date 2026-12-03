"""Turn a group off in a Cell Grouping's list (0.8.2, group-states-082.md 2): the row menu's Turn off and Turn on, the marks, the foot
line, the status zone, Turn all groups on, Reset and Drop, and a link. Off is a display fact: since 0.8.3 it is stored in `recipe.visible`
(the shorter list of the groups that are off, or of those that are on) and does not make a group custom (operator: only freezing,
renaming, a color or the order does); it is no part of the hash, and a toggle asks the server for nothing. A link of 0.8.2 holds
`off: true` in the entries: it opens with the same groups off.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import (  # noqa: E402,F401  (fixtures: served, page)
    A, CELL_TYPE, GA, _grouping, _open, _ready, _recipe, served, page)
from annzarro.tests.browser.test_grouping_empty_groups import (  # noqa: E402
    ALL, ROWMENU, _bulk_menu, _message, _names, _remember_server, _row, _row_menu, _start, _undo)  # noqa: F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

NK = {"name": "NK cell", "key": ["c:NK cell"], "off": True}


def _foot(page):
    return page.inner_text(f"{A} .cgg__foot").replace("\n", " ").replace("●", "").replace("  ", " ").strip()


def _status_text(page):
    return page.inner_text(f"{A} .cgrp-status__text")


def _entries(page):
    return _recipe(page).get("groupOverrides") or []


def test_turn_off_writes_visible_not_an_entry_asks_the_server_for_nothing_and_undo_turns_it_on(page):
    _start(page)
    asked = len(page.calls)
    undo = _undo(page)
    cells = page.inner_text(f"{_row('NK cell')} .cgg-cells")
    items = _row_menu(page, "NK cell")
    assert items[-3:] == ["Turn offE", "Show only this groupShift+E", "Freeze"], items
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Turn off')")
    until(page, "(id) => !!window.PanelManager.getPanel(id).getRecipe().visible", GA)
    assert _recipe(page)["visible"] == {"mode": "except", "keys": [["c:NK cell"]]}
    assert _entries(page) == [], "no entry is made: being off is not custom"
    row = _row("NK cell")
    assert "cgg-row--off" in page.get_attribute(row, "class")
    # the static mark is the eye now (group-eye-toggle-082.md): visible at rest on an off row, pressed false, the slashed eye
    page.mouse.move(2, 2)
    assert page.is_visible(f"{row} .cgg-eye") and page.get_attribute(f"{row} .cgg-eye", "aria-pressed") == "false"
    assert page.get_attribute(f"{row} .cgg-eye", "aria-label") == "Show NK cell in plots"
    assert "fa-eye-slash" in page.get_attribute(f"{row} .cgg-eye i", "class")
    waits.expect_stays(lambda: page.query_selector(f"{row} .cgg-origin:not([hidden])") is None, "turning a group off does not make it custom", page=page, seconds=0.5)
    assert page.inner_text(f"{row} .cgg-cells") == cells, "the row keeps its cell count"
    assert page.get_attribute(row, "title").startswith("NK cell: off, 200 cells left out of plots, counts and every rest; position ")
    assert "Custom" not in page.get_attribute(row, "title")
    assert _message(page).startswith("Turned off NK cell. Its 200 cells are left out of plots, counts and every rest.")
    assert _undo(page) == undo + 1
    assert page.inner_text(f"{A} .cgg__title") == "Groups 5", "the bar counts the groups that are on and have cells"
    assert _foot(page) == "1 off"
    assert _status_text(page).endswith("· 1 group off (200 cells)"), _status_text(page)
    waits.expect_stays(lambda: len(page.calls) == asked, "turning a group off asks the server for nothing", page=page, seconds=0.8)
    # the menu of an off row says Turn on, and has nothing to Reset: nothing is saved for the group
    items = _row_menu(page, "NK cell")
    assert "Turn onE" in items and "Turn offE" not in items and "Reset" not in items and "Drop" not in items, items
    assert "Show only this groupShift+E" in items, "an off group can be the one that is shown"
    page.keyboard.press("Escape")
    page.click(f"{A} .cgrp-message__undo")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().visible", GA)
    assert "cgg-row--off" not in page.get_attribute(row, "class")
    page.mouse.move(2, 2)
    assert page.get_attribute(f"{row} .cgg-eye", "aria-pressed") == "true" and "fa-eye-slash" not in page.get_attribute(f"{row} .cgg-eye i", "class")
    assert page.evaluate("(e) => getComputedStyle(e).opacity", page.query_selector(f"{row} .cgg-eye")) == "0"


def test_turn_on_leaves_nothing_behind_and_the_group_is_never_custom(page):
    _start(page, groupOverrides=[NK])
    row = _row("NK cell")
    assert "cgg-row--off" in page.get_attribute(row, "class")
    assert page.query_selector(f"{row} .cgg-origin:not([hidden])") is None, "off, and nothing else: not custom"
    items = _row_menu(page, "NK cell")
    assert "Reset" not in items, items
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Turn on')")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().visible", GA)
    # the next write with the data loaded drops the entry the old link kept for the switch: it set nothing
    assert _entries(page) == []
    assert _message(page).startswith("Turned on NK cell.")
    assert _foot(page) == ""
    waits.expect_stays(lambda: page.query_selector(f"{row} .cgg-origin:not([hidden])") is None, "no mark after turning on", page=page, seconds=0.5)
    items = _row_menu(page, "NK cell")
    assert "Reset" not in items and "Turn offE" in items, items


def test_reset_leaves_the_switch_and_a_group_that_is_only_off_has_nothing_to_reset(page):
    named = {"name": "NK cell", "key": ["c:NK cell"], "label": "Natural killers", "off": True}
    _start(page, groupOverrides=[named, {"name": "Plasmablast", "key": ["c:Plasmablast"], "off": True}])
    assert "cgg-row--off" in page.get_attribute(_row("Natural killers"), "class")
    assert "cgg-row--off" in page.get_attribute(_row("Plasmablast"), "class") and page.inner_text(f"{_row('Plasmablast')} .cgg-cells") == "0"
    # a group made with Add group that the data lacks is custom by that entry: it has its Drop
    items = _row_menu(page, "Plasmablast")
    assert items[-1] == "Drop", items
    page.keyboard.press("Escape")
    # renamed and off: Reset takes the name and the group stays off
    _row_menu(page, "Natural killers")
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Reset')")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')].some((e) => e.textContent === 'NK cell')", A)
    assert "cgg-row--off" in page.get_attribute(_row("NK cell"), "class"), "Reset left the switch"
    assert _recipe(page)["visible"]["keys"] == [["c:NK cell"], ["c:Plasmablast"]]
    items = _row_menu(page, "NK cell")
    assert "Reset" not in items, items
    page.keyboard.press("Escape")
    _row_menu(page, "Plasmablast")
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Drop')")
    page.wait_for_selector(_row("Plasmablast"), state="detached")


def test_a_0_8_2_link_opens_with_the_same_groups_off_and_only_the_name_and_the_added_group_are_custom(page):
    entries = [NK, {"name": "T cell", "key": ["c:T cell"], "off": True, "label": "T lymphocytes"}, {"name": "Plasmablast", "key": ["c:Plasmablast"], "off": True}]
    _start(page, groupOverrides=entries)
    for name in ("NK cell", "T lymphocytes", "Plasmablast"):
        assert "cgg-row--off" in page.get_attribute(_row(name), "class"), name
    recipe = _recipe(page)
    assert recipe["visible"] == {"mode": "except", "keys": [["c:NK cell"], ["c:T cell"], ["c:Plasmablast"]]}
    assert len(recipe["groupOverrides"]) == 3 and not any("off" in o for o in recipe["groupOverrides"]), recipe["groupOverrides"]
    marks = page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row')].filter((r) => r.querySelector('.cgg-origin') && !r.querySelector('.cgg-origin').hidden).map((r) => r.querySelector('.cgg-name').textContent)", A)
    assert sorted(marks) == ["Plasmablast", "T lymphocytes"], marks
    assert page.inner_text(f"{_row('Plasmablast')} .cgg-cells") == "0"
    assert "Drop" in _row_menu(page, "Plasmablast")
    page.keyboard.press("Escape")
    assert "Reset" not in _row_menu(page, "NK cell")
    page.keyboard.press("Escape")
    # the next write: the entry that only kept NK cell's switch goes, and the link written holds visible and no off
    page.hover(_row("NK cell"))
    page.click(f"{_row('NK cell')} .cgg-eye")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 2", GA)
    written = _recipe(page)
    assert [o["name"] for o in written["groupOverrides"]] == ["T cell", "Plasmablast"] and not any("off" in o for o in written["groupOverrides"])
    assert written["visible"] == {"mode": "except", "keys": [["c:T cell"], ["c:Plasmablast"]]}


def test_turn_all_groups_on_clears_the_switches_and_is_disabled_when_none_is_off(page):
    _start(page, groupOverrides=[NK, {"name": "T cell", "key": ["c:T cell"], "off": True, "label": "T lymphocytes"}])
    asked = len(page.calls)
    items = _bulk_menu(page)
    assert items["turn-on"][0] == "Turn all groups on (2)" and items["turn-on"][1] is False
    page.click(f"{ALL} [data-bulk='turn-on']")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().visible", GA)
    # the labelled entry stays as it is; the one that only kept a switch is dropped with this write (it set nothing)
    assert _entries(page) == [{"name": "T cell", "key": ["c:T cell"], "label": "T lymphocytes"}]
    assert _message(page).startswith("2 groups turned on.")
    waits.expect_stays(lambda: len(page.calls) == asked, "turning groups on asks the server for nothing", page=page, seconds=0.8)
    items = _bulk_menu(page)
    assert items["turn-on"][0] == "Turn all groups on (0)" and items["turn-on"][1] is True and items["turn-on"][2] == "No group is off"


def test_every_group_off_is_said_and_a_link_carries_the_switch(page):
    names = ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
    entries = [{"name": n, "key": [f"c:{n}"], "off": True} for n in names]
    _start(page, groupOverrides=entries)
    assert _status_text(page).endswith("· Every group is off."), _status_text(page)
    assert page.inner_text(f"{A} .cgg__title") == "Groups 0"
    assert page.query_selector_all(f"{A} .cgg-row.cgg-row--off")  # every row is drawn, off
    assert _names(page)[:2] == ["B cell", "T cell"]


def test_the_collected_small_group_has_no_switch_and_says_where_it_is_controlled(page):
    _start(page, small={"threshold": 10, "mode": "collect"})
    last = _names(page)[-1]
    assert last.startswith("Small groups")
    _row_menu(page, last)
    off = page.evaluate("(m) => { const b = document.querySelector(m + \" [data-item='off']\"); return [b.getAttribute('aria-disabled'), b.title]; }", ROWMENU)
    assert off == ["true", "The collected small group is controlled in Settings, Small groups."], off


def test_export_csv_lists_a_group_that_is_off_with_shown_no_its_cells_and_no_share_and_the_others_sum_to_1(page):
    import csv
    import io
    import pathlib

    def rows(entries):
        _start(page, groupOverrides=entries)
        with page.expect_download() as info:
            page.click(f"{A} .cgg__export")
        return list(csv.reader(io.StringIO(pathlib.Path(info.value.path()).read_text())))

    def shares(table):
        return [float(r[3].rstrip("%")) for r in table[1:] if r[3] != ""]

    on = rows([])
    off = rows([NK])
    assert off[0] == ["Key", "Name", "Cells", "Share", "Shown"]
    assert len(off) == len(on), "every group is a line, the one that is off too"
    assert [r[4] for r in on[1:]] == ["yes"] * 6
    by_name = {r[1]: r for r in off[1:]}
    assert by_name["NK cell"][4] == "no" and by_name["NK cell"][2] == "200" and by_name["NK cell"][3] == "", "its cells; no share"
    assert [r[4] for r in off[1:]].count("no") == 1
    assert abs(sum(shares(off)) - 100) < 0.05, "the groups that are on sum to 100% (each rounded to 2 digits)"
    assert abs(float(by_name["B cell"][3].rstrip("%")) - 100 * 500 / 1000) < 0.01, "B cell is 500 of the 1,000 cells of the groups that are on"
