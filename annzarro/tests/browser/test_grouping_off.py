"""Turn a group off in a Cell Grouping's list (0.8.2, group-states-082.md 2): the row menu's Turn off and Turn on, the marks, the foot
line, the status zone, Turn all groups on, Reset and Drop, and a link. Off is a display fact: it is stored as `off: true` in the
group's entry (which makes an automatic group custom), it is no part of the hash, and a toggle asks the server for nothing.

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


def test_turn_off_makes_the_group_custom_and_off_asks_the_server_for_nothing_and_undo_turns_it_on(page):
    _start(page)
    asked = len(page.calls)
    undo = _undo(page)
    cells = page.inner_text(f"{_row('NK cell')} .cgg-cells")
    items = _row_menu(page, "NK cell")
    assert items[-2:] == ["Turn offE", "Freeze"], items
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Turn off')")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 1", GA)
    assert _entries(page) == [{"name": "NK cell", "key": ["c:NK cell"], "off": True}]
    row = _row("NK cell")
    assert "cgg-row--off" in page.get_attribute(row, "class")
    # the static mark is the eye now (group-eye-toggle-082.md): visible at rest on an off row, pressed false, the slashed eye
    page.mouse.move(2, 2)
    assert page.is_visible(f"{row} .cgg-eye") and page.get_attribute(f"{row} .cgg-eye", "aria-pressed") == "false"
    assert page.get_attribute(f"{row} .cgg-eye", "aria-label") == "Show NK cell in plots"
    assert "fa-eye-slash" in page.get_attribute(f"{row} .cgg-eye i", "class")
    assert page.is_visible(f"{row} .cgg-origin"), "turning a group off makes it custom"
    assert page.inner_text(f"{row} .cgg-cells") == cells, "the row keeps its cell count"
    assert page.get_attribute(row, "title").startswith("NK cell: off, 200 cells left out of plots, counts and every rest; position ")
    assert _message(page).startswith("Turned off NK cell. Its 200 cells are left out of plots, counts and every rest.")
    assert _undo(page) == undo + 1
    assert page.inner_text(f"{A} .cgg__title") == "Groups 5", "the bar counts the groups that are on and have cells"
    assert _foot(page) == "1 custom · 1 off"
    assert _status_text(page).endswith("· 1 group off (200 cells)"), _status_text(page)
    waits.expect_stays(lambda: len(page.calls) == asked, "turning a group off asks the server for nothing", page=page, seconds=0.8)
    # the menu of an off row says Turn on, and Reset takes everything away
    items = _row_menu(page, "NK cell")
    assert "Turn onE" in items and "Turn offE" not in items and items[-1] == "Reset", items
    page.keyboard.press("Escape")
    page.click(f"{A} .cgrp-message__undo")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().groupOverrides", GA)
    assert "cgg-row--off" not in page.get_attribute(row, "class") 
    page.mouse.move(2, 2)
    assert page.get_attribute(f"{row} .cgg-eye", "aria-pressed") == "true" and "fa-eye-slash" not in page.get_attribute(f"{row} .cgg-eye i", "class")
    assert page.evaluate("(e) => getComputedStyle(e).opacity", page.query_selector(f"{row} .cgg-eye")) == "0"


def test_turn_on_leaves_the_entry_so_the_group_stays_custom_and_reset_takes_it_all_away(page):
    _start(page, groupOverrides=[NK])
    row = _row("NK cell")
    assert "cgg-row--off" in page.get_attribute(row, "class")
    _row_menu(page, "NK cell")
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Turn on')")
    until(page, "(id) => !(window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    assert _entries(page) == [{"name": "NK cell", "key": ["c:NK cell"]}]
    assert _message(page).startswith("Turned on NK cell.")
    assert page.is_visible(f"{row} .cgg-origin"), "still custom until Reset"
    assert _foot(page) == "1 custom"
    _row_menu(page, "NK cell")
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Reset')")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().groupOverrides", GA)
    assert page.query_selector(f"{row} .cgg-origin:not([hidden])") is None


def test_reset_turns_a_group_on_and_drop_removes_an_empty_off_group(page):
    _start(page, groupOverrides=[NK, {"name": "Plasmablast", "key": ["c:Plasmablast"], "off": True}])
    assert "cgg-row--off" in page.get_attribute(_row("Plasmablast"), "class") and page.inner_text(f"{_row('Plasmablast')} .cgg-cells") == "0"
    items = _row_menu(page, "Plasmablast")
    assert items[-1] == "Drop", items
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Drop')")
    page.wait_for_selector(_row("Plasmablast"), state="detached")
    _row_menu(page, "NK cell")
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Reset')")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().groupOverrides", GA)
    assert "cgg-row--off" not in page.get_attribute(_row("NK cell"), "class")


def test_turn_all_groups_on_leaves_the_entries_and_is_disabled_when_none_is_off(page):
    _start(page, groupOverrides=[NK, {"name": "T cell", "key": ["c:T cell"], "off": True, "label": "T lymphocytes"}])
    asked = len(page.calls)
    items = _bulk_menu(page)
    assert items["turn-on"][0] == "Turn all groups on (2)" and items["turn-on"][1] is False
    page.click(f"{ALL} [data-bulk='turn-on']")
    until(page, "(id) => !(window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.off)", GA)
    assert _entries(page) == [{"name": "NK cell", "key": ["c:NK cell"]}, {"name": "T cell", "key": ["c:T cell"], "label": "T lymphocytes"}]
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
