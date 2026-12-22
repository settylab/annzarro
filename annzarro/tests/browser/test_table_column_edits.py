"""Move and rename of a table's columns (plan step 5): from the headers and from the cards of the Columns list."""
import base64
import csv
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: F401  (required: fail, do not skip)
else:
    pytest.importorskip("playwright.sync_api")

from playwright.sync_api import expect  # noqa: E402

from annzarro.tests.browser.table_columns import SURFACE, apply_columns, open_columns, wait_table_ready  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_table_add_column import (  # noqa: E402,F401  (the store and page of the add tests)
    BOX, HEADS, SAVED, TID, UNDO, _count_builds, _head_count, _open, page, served)

CARDS = f"{SURFACE} .az-col-cards .az-card"
FOCUSED_HEAD = "() => document.activeElement?.tagName === 'TH' ? document.activeElement.textContent.trim() : null"
SORTED = "(box) => { const t = jQuery(box + ' .dataTables_scrollBody table').DataTable(); return t.order().map(([i, d]) => [t.column(i).dataSrc(), d]); }"


def _head(page, name):
    return page.locator(f"{BOX} .dataTables_scrollHead th").filter(has_text=name).first


def _heads(page, names):
    until(page, f"([box, want]) => JSON.stringify(({HEADS})(box).slice(1)) === JSON.stringify(want) && !document.querySelector(box + '[data-az-pending]')", [BOX, names])


def _obs(name):
    return {"type": "obs", "key": name, "column": ""}


def _open_view(page, served, columns, ready=True, **extra):
    """A table from a link whose columns are given whole."""
    root, store = served
    config = {"id": TID, "title": "cells", "columns": columns, **extra}
    tile = {"type": "tile", "id": TID, "controlsVisible": True}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100}], "children": [tile]}],
                               "controlState": {TID: True}, "panelConfigs": {TID: config}}}
    encoded = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={store}#view={encoded}")
    if ready:
        wait_table_ready(page, TID)


def test_two_alt_right_on_a_header_move_two_places_and_keep_the_focus_and_the_sort(page, served):
    _open(page, served, columns=("n00", "n01", "n02", "n03"))
    _head(page, "n00").click()
    before = page.evaluate(SORTED, BOX)
    _head(page, "n00").focus()
    page.keyboard.press("Alt+ArrowRight")
    page.keyboard.press("Alt+ArrowRight")
    _heads(page, ["n01", "n02", "n00", "n03"])
    assert page.evaluate(SAVED, TID) == ["n01", "n02", "n00", "n03"]
    assert page.evaluate(FOCUSED_HEAD) == "n00"
    assert page.evaluate(SORTED, BOX) == before
    page.click(UNDO)                             # moves of one column soon after each other are one step
    _heads(page, ["n00", "n01", "n02", "n03"])
    expect(page.locator(UNDO)).to_be_disabled()


def test_a_header_menu_moves_left_and_the_ends_are_disabled(page, served):
    _open(page, served)
    _head(page, "n00").locator(".az-col-more").click()
    menu = "[data-popover='column-menu']"
    expect(page.locator(f"{menu} [data-op='left']")).to_be_disabled()
    page.click(f"{menu} [data-op='right']")
    _heads(page, ["n01", "n00"])


def test_cards_move_by_keyboard_and_keep_the_focus(page, served):
    _open(page, served, columns=("n00", "n01", "n02"))
    open_columns(page, TID)
    page.locator(CARDS).nth(0).locator(".az-card__head").focus()
    page.keyboard.press("Alt+ArrowDown")
    until(page, "(s) => [...document.querySelectorAll(s + ' .az-card__title')].map(t => t.textContent).join() === 'n01,n00,n02'", CARDS)
    assert page.evaluate("() => document.activeElement.closest('.az-card').querySelector('.az-card__title').textContent") == "n00"
    apply_columns(page, TID)
    _heads(page, ["n01", "n00", "n02"])


def test_a_rename_from_a_header_is_in_header_and_csv_without_a_rebuild_and_undo_takes_it_back(page, served):
    _open(page, served)
    _count_builds(page)
    _head(page, "n00").locator(".az-col-more").click()
    page.click("[data-popover='column-menu'] [data-op='rename']")
    field = page.locator(f"{SURFACE} .az-card__rename-input")
    expect(field).to_be_focused()
    expect(field).to_have_value("n00")
    field.fill("First <one>")
    field.press("Enter")
    apply_columns(page, TID)
    _heads(page, ["First <one>", "n01"])
    assert page.evaluate("() => window.__builds") == 0
    with page.expect_download() as download:
        page.click(f"#export-csv-{TID}")
    with open(download.value.path(), encoding="utf-8-sig", newline="") as handle:
        assert next(csv.reader(handle)) == ["Cell ID", "First <one>", "n01"]
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().columns[0].name", TID) == "First <one>"
    page.click(UNDO)
    _heads(page, ["n00", "n01"])


def test_a_filtered_column_keeps_its_condition_under_its_new_name(page, served):
    crit = {"data": "n01", "origData": "obs_n01_main", "condition": "<", "type": "num", "value": ["11"]}
    _open(page, served, searchBuilderConfig={"logic": "AND", "criteria": [crit]})
    rows = "(box) => jQuery(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count()"
    _head(page, "n01").locator(".az-col-more").click()
    page.click("[data-popover='column-menu'] [data-op='rename']")
    page.locator(f"{SURFACE} .az-card__rename-input").fill("depth")
    page.keyboard.press("Enter")
    apply_columns(page, TID)
    _heads(page, ["n00", "depth"])
    assert page.evaluate(rows, BOX) == 10
    assert page.eval_on_selector(f"{BOX} select.dtsb-data", "s => s.options[s.selectedIndex].text") == "depth"
    saved = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria", TID)
    assert [(c["data"], c["origData"]) for c in saved] == [("depth", "obs_n01_main")]


def test_an_empty_name_gives_the_columns_own_back(page, served):
    _open_view(page, served, [{**_obs("n00"), "name": "mine"}])          # a name comes back with the link
    _heads(page, ["mine"])
    open_columns(page, TID)
    page.locator(CARDS).nth(0).locator(".az-card__more").click()
    page.click("[data-popover='card-menu'] [data-op='rename']")
    field = page.locator(f"{SURFACE} .az-card__rename-input")
    field.fill("")
    field.press("Enter")
    apply_columns(page, TID)
    _heads(page, ["n00"])


def test_a_renamed_line_column_is_not_removed_with_its_condition(page, served):
    line = {"type": "derived", "key": "n01 - 2 * n00", "column": "line", "name": "kept",
            "expr": {"y": _obs("n01"), "x": _obs("n00"), "m": 2}}
    crit = {"data": "kept", "origData": "derived_n01_-_2_*_n00_line", "condition": "<", "type": "num", "value": ["1"]}
    _open_view(page, served, [_obs("n00"), line], searchBuilderConfig={"logic": "AND", "criteria": [crit]})
    _heads(page, ["n00", "kept"])
    page.click(f"{BOX} .dtsb-delete")
    until(page, "(box) => jQuery(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count() === 200", BOX)
    _heads(page, ["n00", "kept"])




def test_the_filter_folds_to_a_line_that_says_it_stays_folded_in_a_link_and_is_no_undo_step(page, served):
    crit = {"data": "n01", "origData": "obs_n01_main", "condition": "<", "type": "num", "value": ["11"]}
    _open(page, served, searchBuilderConfig={"logic": "AND", "criteria": [crit]})
    title = page.locator(f"{BOX} .dtsb-title")
    group = page.locator(f"{BOX} .dtsb-criteria")
    title.click()
    expect(group).to_be_hidden()
    expect(page.locator(f"{BOX} .az-filter-summary")).to_have_text("n01 < 11")
    expect(title).to_have_attribute("aria-expanded", "false")
    expect(page.locator(UNDO)).to_be_disabled()
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().filterFolded", TID) is True
    assert page.evaluate("(box) => jQuery(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count()", BOX) == 10
    _open_view(page, served, [_obs("n00"), _obs("n01")], filterFolded=True, searchBuilderConfig={"logic": "AND", "criteria": [crit]})
    expect(page.locator(f"{BOX} .az-filter-summary")).to_have_text("n01 < 11")
    expect(group).to_be_hidden()
    title.focus()
    page.keyboard.press("Enter")
    expect(group).to_be_visible()


#: how far each header cell stands from its column's cells (px, the worst), once both boxes have answered a frame
APART = """(box) => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => {
    const heads = [...document.querySelectorAll(box + ' .dataTables_scrollHead th')];
    const cells = [...document.querySelector(box + ' .dataTables_scrollBody tbody tr').children];
    resolve(Math.max(...heads.map((th, i) => Math.abs(th.getBoundingClientRect().x - cells[i].getBoundingClientRect().x))));
})))"""
SCROLLED = "(box) => document.querySelector(box + ' .dataTables_scrollHead').scrollLeft"


def test_header_and_cells_stay_in_step_however_a_far_column_is_reached(page, served):
    page.set_viewport_size({"width": 500, "height": 900})
    names = [f"n{i:02d}" for i in range(12)]
    _open(page, served, columns=names)
    assert page.evaluate(APART, BOX) < 1.5
    # the keyboard: Tab goes from header to header, and the browser scrolls the header's box to the one in focus
    _head(page, names[0]).focus()
    for _ in names[1:]:
        page.keyboard.press("Tab")
    assert page.evaluate(FOCUSED_HEAD) == names[-1]
    assert page.evaluate(SCROLLED, BOX) > 0, "the far header was scrolled to"
    assert page.evaluate(APART, BOX) < 1.5, "by keyboard"
    _head(page, names[0]).focus()
    assert page.evaluate(APART, BOX) < 1.5, "and back"
    # a click on a far column's menu button
    _head(page, names[-1]).locator(".az-col-more").click()
    page.wait_for_selector("[data-popover='column-menu']")
    assert page.evaluate(APART, BOX) < 1.5, "by click"
    page.click("[data-popover='column-menu'] [data-op='rename']")
    field = page.locator(f"{SURFACE} .az-card__rename-input")
    field.fill("last")
    field.press("Enter")
    apply_columns(page, TID)
    _heads(page, names[:-1] + ["last"])
    assert page.evaluate(APART, BOX) < 1.5, "after the Columns list"
    # the body scrolls the header as before
    page.evaluate("(box) => { document.querySelector(box + ' .dataTables_scrollBody').scrollLeft = 0; }", BOX)
    assert page.evaluate(APART, BOX) < 1.5, "by the body"
    assert page.evaluate(SCROLLED, BOX) == 0
