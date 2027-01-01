"""Adding and removing table columns: the Columns button, its list and the column menus (plan step 4, amendment-adding.md).

A tick is a column at once and the surface stays open; a burst builds the table once; a column being read can be removed; removing a
filtered column removes its condition in the same Undo step; the toolbar keeps its height whatever is read.

The store: 200 cells, obs n00 to n49 (numbers) and `kind` (text), obsm X_pca with 12 dimensions, 5 genes.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.table_columns import SURFACE, add_column, apply_columns, open_columns, remove_column, wait_table_ready  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.server.test_focus_rows import _array, _dataframe  # noqa: E402
from annzarro.tests.zarr_compat import open_group  # noqa: E402

N_OBS = 200
NAMES = [f"n{i:02d}" for i in range(50)]
TID = "cell-table-T"
BOX = f"#table-container-{TID}"
BUTTON = f"#columns-btn-{TID}"
SAVED = "(id) => window.PanelManager.getPanel(id).getConfig().columns.map(c => c.key + (c.column ? ':' + c.column : ''))"
HEADS = "(box) => [...document.querySelectorAll(box + ' .dataTables_scrollHead th')].map(th => th.textContent.trim())"
ROWS = "(box) => [...document.querySelectorAll(box + ' .dataTables_scrollBody tbody tr')].map(tr => [...tr.cells].map((td, i) => i ? Number(td.textContent) : td.textContent.trim()))"
UNDO = f'.tile[data-tile-id="{TID}"] .table-undo'
OBS = "**/api/v1/data/obs?*"


def _make_store(path):
    root = open_group(path)
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    x = (np.arange(N_OBS)[:, None] * 0.01 + np.arange(5)[None, :] * 0.001).astype(np.float32)
    _array(root, "X", x)
    pca = (np.arange(N_OBS)[:, None] + np.arange(12)[None, :] * 1000).astype(np.float32)
    _array(root.create_group("obsm"), "X_pca", pca)
    obs = {name: np.arange(N_OBS, dtype=np.float64) + i for i, name in enumerate(NAMES)}
    _dataframe(root, "obs", [f"c{i}" for i in range(N_OBS)], obs)
    _dataframe(root, "var", [f"GENE{i:03d}" for i in range(5)], {"mean": np.arange(5, dtype=np.float64)})
    return str(path)


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory, None)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 950}, accept_downloads=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            assert not errors, errors
        finally:
            browser.close()


def _column(name):
    return {"type": "obs", "key": name, "column": ""}


def _open(page, served, columns=("n00", "n01"), **extra):
    root, store = served
    config = {"id": TID, "title": "cells", "columns": [_column(c) for c in columns], **extra}
    tile = {"type": "tile", "id": TID, "controlsVisible": True}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100}], "children": [tile]}],
                               "controlState": {TID: True}, "panelConfigs": {TID: config}}}
    encoded = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={store}#view={encoded}")
    wait_table_ready(page, TID)


def _field(page):
    return page.evaluate("() => document.activeElement && document.activeElement.className")


def _head_count(page, n):
    until(page, "([box, n]) => document.querySelectorAll(box + ' .dataTables_scrollHead th').length === n && !document.querySelector(box + '[data-az-pending]')", [BOX, n])


def _count_builds(page):
    page.evaluate("() => { window.__builds = 0; jQuery(document).on('init.dt.count', () => { window.__builds++; }); }")


def test_columns_go_in_by_keyboard_alone(page, served):
    _open(page, served)
    page.focus(BUTTON)
    page.keyboard.press("Enter")
    page.wait_for_selector(f"{SURFACE} .az-sf-field:focus")
    for name in ("n20", "n21", "n22"):
        page.keyboard.type(name)
        page.keyboard.press("Enter")
        assert "az-sf-field" in _field(page), "the field keeps the focus after a column is added"
    _head_count(page, 6)
    assert page.evaluate(SAVED, TID) == ["n00", "n01", "n20", "n21", "n22"], "a new column goes last"
    until(page, "(box) => !document.querySelector(box + ' .dataTables_scrollBody tbody').textContent.includes('\u2026')", BOX)     # a column still being read shows it
    rows = page.evaluate(ROWS, BOX)
    assert rows and all(numbers == [int(cell[1:]) + k for k in (0, 1, 20, 21, 22)] for cell, *numbers in rows), rows[:3]
    page.keyboard.press("Escape")
    page.wait_for_selector(SURFACE, state="detached")
    assert page.evaluate("(b) => document.activeElement === document.querySelector(b)", BUTTON)


def _enter_at_once(page, *names):
    """A name and Enter for each column in one step of the page: no timer runs in between, however slow the machine is."""
    page.evaluate("""([field, names]) => {
        const input = document.querySelector(field);
        for (const name of names) {
            input.value = name;
            input.dispatchEvent(new Event('input', { bubbles: true }));
            input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
        }
    }""", [f"{SURFACE} .az-sf-field", names])


def _builds_stay(page, n):
    expect_stays(lambda: page.evaluate("() => window.__builds") == n, "a build too many comes from a timer, 250 ms after the last edit", page=page, seconds=0.8)


def test_a_burst_of_columns_builds_the_table_once(page, served):
    _open(page, served)
    _count_builds(page)
    open_columns(page, TID)
    _enter_at_once(page, "n20", "n21", "n22")
    _head_count(page, 6)
    assert page.evaluate(SAVED, TID) == ["n00", "n01", "n20", "n21", "n22"]
    _builds_stay(page, 1)


def test_columns_added_after_a_build_go_into_one_more(page, served):
    _open(page, served)
    _count_builds(page)
    open_columns(page, TID)
    _enter_at_once(page, "n20")
    _head_count(page, 4)
    _enter_at_once(page, "n21", "n22")
    _head_count(page, 6)
    _builds_stay(page, 2)


def test_a_range_and_the_all_row_are_each_one_undo_step(page, served):
    _open(page, served)
    open_columns(page, TID, "obsm")
    page.fill(f"{SURFACE} .az-sf-field", "pca 0-3")
    page.keyboard.press("Enter")
    _head_count(page, 7)
    page.fill(f"{SURFACE} .az-sf-field", "")
    page.click(f"{SURFACE} .az-tl-all")
    _head_count(page, 15)
    apply_columns(page, TID)
    page.click(UNDO)
    _head_count(page, 7)
    page.click(UNDO)
    _head_count(page, 3)
    assert page.evaluate(SAVED, TID) == ["n00", "n01"]


def test_the_source_used_last_is_remembered(page, served):
    _open(page, served)
    open_columns(page, TID, "obsm")
    apply_columns(page, TID)
    open_columns(page, TID)
    assert page.get_attribute(f"{SURFACE} .az-col-chip[aria-checked=true]", "data-source") == "obsm"


def test_the_toolbar_keeps_its_height_before_while_and_after_columns_are_read(page, served):
    held = []
    page.route(OBS, lambda route: held.append(route) if "columns=n30" in route.request.url else route.continue_())
    _open(page, served)
    bar = f'.tile[data-tile-id="{TID}"] .az-table-bar'
    height = "(s) => Math.round(document.querySelector(s).getBoundingClientRect().height)"
    widths = (340, 480, 560, 900)
    def heights():
        out = []
        for width in widths:
            page.set_viewport_size({"width": width, "height": 950})
            out.append(page.evaluate(height, bar))
        page.set_viewport_size({"width": 1400, "height": 950})
        return out
    before = heights()
    add_column(page, TID, "tick", "n30")
    until(page, "(box) => [...document.querySelectorAll(box + ' th[data-score-state]')].some(th => th.dataset.scoreState === 'reading')", BOX)
    assert heights() == before, "while it is read"
    for route in held:
        route.continue_()
    wait_table_ready(page, TID)
    assert heights() == before, "after it arrived"


def test_removing_a_column_while_it_is_read_stops_its_request(page, served):
    held = []
    page.route(OBS, lambda route: held.append(route) if "columns=n30" in route.request.url else route.continue_())
    _open(page, served)
    add_column(page, TID, "tick", "n30")
    until(page, "(box) => [...document.querySelectorAll(box + ' th[data-score-state]')].some(th => th.dataset.scoreState === 'reading')", BOX)
    with page.expect_event("requestfailed", predicate=lambda r: "columns=n30" in r.url):         # aborted
        remove_column(page, TID, "n30")
    _head_count(page, 3)


def test_removing_a_filtered_column_removes_its_condition_and_undo_brings_both_back(page, served):
    crit = {"data": "n01", "origData": "obs_n01_main", "condition": "<", "type": "num", "value": ["11"]}
    _open(page, served, searchBuilderConfig={"logic": "AND", "criteria": [crit]})
    rows = "(box) => jQuery(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count()"
    assert page.evaluate(rows, BOX) == 10
    remove_column(page, TID, "n01")
    _head_count(page, 2)
    until(page, f"(box) => ({rows})(box) === 200", BOX)
    assert not page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria?.length", TID)
    page.click(UNDO)
    _head_count(page, 3)
    until(page, f"(box) => ({rows})(box) === 10", BOX)


def test_adding_a_column_keeps_the_sort_the_page_and_the_scroll(page, served):
    _open(page, served, columns=NAMES[:44], pageLength=10)
    body = f"{BOX} .dataTables_scrollBody"
    page.evaluate("(box) => { jQuery(box + ' .dataTables_scrollBody table').DataTable().order([1, 'desc']).draw(); }", BOX)
    page.evaluate("(box) => { jQuery(box + ' .dataTables_scrollBody table').DataTable().page(2).draw(false); }", BOX)
    page.evaluate("(s) => { document.querySelector(s).scrollLeft = 900; }", body)
    look = "(box) => { const t = jQuery(box + ' .dataTables_scrollBody table').DataTable(); return [t.order()[0], t.page(), document.querySelector(box + ' .dataTables_scrollBody').scrollLeft]; }"
    before = page.evaluate(look, BOX)
    add_column(page, TID, "tick", "n44")
    _head_count(page, 46)
    assert page.evaluate(look, BOX) == before


def test_enter_on_a_column_menu_does_not_sort_and_the_menu_opens_from_the_header(page, served):
    _open(page, served)
    order = "(box) => JSON.stringify(jQuery(box + ' .dataTables_scrollBody table').DataTable().order())"
    before = page.evaluate(order, BOX)
    page.focus(f"{BOX} .dataTables_scrollHead th:nth-child(2) .az-col-more")
    page.keyboard.press("Enter")
    page.wait_for_selector("[data-popover='column-menu']")
    assert page.evaluate(order, BOX) == before
    page.keyboard.press("Escape")
    page.focus(f"{BOX} .dataTables_scrollHead th:nth-child(2)")
    page.keyboard.press("Alt+ArrowDown")
    page.wait_for_selector("[data-popover='column-menu']")
    assert page.evaluate(order, BOX) == before


def test_a_cards_menu_opens_inside_the_columns_list_and_removes_the_column(page, served):
    _open(page, served)
    open_columns(page, TID)
    page.click(f"{SURFACE} .az-col-cards .az-card:nth-child(2) .az-card__more")
    page.wait_for_selector(".az-card__op", state="visible")
    assert page.locator(SURFACE).is_visible(), "the list stays open under the menu"
    page.click(".az-card__op:has-text('Remove')")
    _head_count(page, 2)
    assert page.evaluate(SAVED, TID) == ["n00"]
    assert page.locator(SURFACE).is_visible()


def test_the_csv_holds_plain_names_and_the_rows_per_page_are_saved(page, served):
    _open(page, served)
    page.select_option(f"{BOX} .dataTables_length select", "50")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().pageLength === 50", TID)
    with page.expect_download() as download:
        page.click(f"#export-csv-{TID}")
    with open(download.value.path(), encoding="utf-8-sig") as handle:
        first = handle.readline().strip().replace('"', "")
    assert first == "Cell ID,n00,n01"


def test_a_table_has_no_add_row_of_the_grouping_panel(page, served):
    _open(page, served)
    open_columns(page, TID, "all")
    assert page.locator(".cgrp-addrow").count() == 0
