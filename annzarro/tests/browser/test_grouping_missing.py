"""Order-only custom groups (0.8.2, order-only-custom-082.md): a group that is custom only by its place is a saved record like one with a
name or a color. When its key stops being a row (a factor is added, a level is unticked) it is listed under "Not in these groups" with
what it holds, and Drop, Drop all and Reset all remove the whole record; nothing is pruned behind the user's back; and the order button
never reads "manual · 0 moved" over a list that is plainly the rule's. Real controls throughout; Drop, Drop all and Undo send no request.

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
    A, CELL_TYPE, GA, _add, _grouping, _open, _ready, _recipe, served, page)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

BOX = f"{A} .cgg__inactive"
CARDMENU = "[data-popover='card-menu']"
LEVELS = "[data-popover='levels']"


@pytest.fixture(autouse=True)
def _remember_server(page, served):
    page._served = served


def _start(page, **extra):
    _open(page, page._served, {GA: _grouping(partitionings=[CELL_TYPE], **extra)})
    _ready(page)
    page.wait_for_selector(f"{A} .cgg-row", timeout=30000)


FIND = """(s, name) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === name)"""


def _move(page, name, key):
    """Alt+Home or Alt+End on the row, waiting until the group stands at that end (the list is redrawn)."""
    page.evaluate("([s, n]) => (" + FIND + ")(s, n).focus()", [A, name])
    page.keyboard.press(key)
    at = 0 if key.endswith("Home") else -1
    until(page, "([s, n, at]) => { const names = [...document.querySelectorAll(s + ' .cgg-row .cgg-name')].map((e) => e.textContent); return names.at(at) === n; }", [A, name, at])


def _order_button(page):
    return page.evaluate("(s) => document.querySelector(s + ' .cgg__order').textContent.trim()", A)


def _custom_marks(page):
    return page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row')].filter((r) => r.querySelector('.cgg-origin') && !r.querySelector('.cgg-origin').hidden).map((r) => r.querySelector('.cgg-name').textContent)", A)


def _missing(page):
    return page.evaluate("""(s) => [...document.querySelectorAll(s + ' .cgg-inactive-row')].map((r) => [r.querySelector('.cgg-inactive-name').textContent,
        (r.querySelector('.cgg-inactive-saved') || {}).textContent || ''])""", A)


def _foot(page):
    return page.inner_text(f"{A} .cgg__foot").replace("●", "").strip()


def _add_condition(page):
    _add(page, "column", type_="obs", key="condition")
    _ready(page)


def _remove_condition(page):
    page.click(f"{A} .az-card[data-index='1'] .az-card__more")
    page.click(f"{CARDMENU} [data-op='remove']")
    until(page, "(s) => document.querySelectorAll(s + ' .az-card').length === 1", A)
    _ready(page)
    until(page, "(s) => ![...document.querySelectorAll(s + ' .cgg-row .cgg-name')].some((e) => e.textContent.includes(' | '))", A)


def _drop_all(page):
    page.click(f"{BOX} .cgg-dropall")
    page.click(f"{A} .cgg-confirm__go")
    until(page, "(s) => !!document.querySelector(s + ' .cgg__inactive') && document.querySelector(s + ' .cgg__inactive').hidden", A)


def _undo(page):
    page.click(f"{A} .cgrp-undo")


def test_a_group_custom_only_by_its_place_is_listed_when_a_factor_is_added_and_drop_all_drops_it(page):
    _start(page)
    _move(page, "B cell", "Alt+End")
    _move(page, "NK cell", "Alt+Home")
    assert sorted(_custom_marks(page)) == ["B cell", "NK cell"]
    assert _foot(page) == "2 custom" and _order_button(page).startswith("Order: manual · 2 moved")
    _add_condition(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgg__inactive') && !document.querySelector(s + ' .cgg__inactive').hidden", A)
    rows = _missing(page)
    assert len(rows) == 2, rows
    assert all(saved.startswith("position (") for _, saved in rows), rows
    assert "manual" not in _order_button(page), "the button reads the rule, not 'manual · 0 moved'"
    asked = len(page.calls)
    _drop_all(page)
    waits.expect_stays(lambda: len(page.calls) == asked, "Drop all asks the server for nothing", page=page, seconds=0.8)
    assert _recipe(page).get("order") is None
    _remove_condition(page)
    assert _custom_marks(page) == [] and "custom" not in _foot(page)
    assert _order_button(page) == "Order ▾"
    # Undo brings the records back: the factor removal, then the drop
    _undo(page)
    _ready(page)
    _undo(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgg__inactive') && !document.querySelector(s + ' .cgg__inactive').hidden", A)
    assert len(_missing(page)) == 2


def test_drop_all_then_removing_the_factor_leaves_no_group_custom(page):
    _start(page, groupOverrides=[{"name": "B cell", "key": ["c:B cell"], "label": "Bee", "color": "#d62728"}],
           order={"mode": "manual", "anchors": [{"key": ["c:B cell"], "after": None, "pin": True}, {"key": ["c:NK cell"], "last": True}]})
    _add_condition(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgg__inactive') && !document.querySelector(s + ' .cgg__inactive').hidden", A)
    rows = _missing(page)
    assert len(rows) == 2, rows
    first = dict(rows)
    assert first["B cell → Bee"] == "name, color, position (first)", rows
    assert "position (last)" in [s for _, s in rows]
    _drop_all(page)
    _remove_condition(page)
    assert _custom_marks(page) == [] and "custom" not in _foot(page)


def test_kept_places_apply_again_when_the_factor_is_removed(page):
    _start(page)
    _move(page, "B cell", "Alt+End")
    _move(page, "NK cell", "Alt+Home")
    _add_condition(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgg__inactive') && !document.querySelector(s + ' .cgg__inactive').hidden", A)
    _remove_condition(page)
    names = page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row .cgg-name')].map((e) => e.textContent)", A)
    assert names[0] == "NK cell" and names[-1] == "B cell", names
    assert sorted(_custom_marks(page)) == ["B cell", "NK cell"]
    assert page.query_selector(f"{BOX}:not([hidden])") is None


def test_drop_on_one_missing_row_drops_its_place_and_its_settings(page):
    _start(page, groupOverrides=[{"name": "B cell", "key": ["c:B cell"], "label": "Bee", "color": "#d62728"}],
           order={"mode": "manual", "anchors": [{"key": ["c:B cell"], "after": None, "pin": True}, {"key": ["c:NK cell"], "last": True}]})
    _add_condition(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgg__inactive') && !document.querySelector(s + ' .cgg__inactive').hidden", A)
    asked = len(page.calls)
    page.click(f"{BOX} .cgg-inactive-row:has(.cgg-inactive-name:text-is('B cell → Bee')) .cgg-drop")
    until(page, "(s) => document.querySelectorAll(s + ' .cgg-inactive-row').length === 1", A)
    waits.expect_stays(lambda: len(page.calls) == asked, "Drop asks the server for nothing", page=page, seconds=0.8)
    assert _missing(page)[0][1] == "position (last)"
    _remove_condition(page)
    assert _custom_marks(page) == ["NK cell"], "only the other group is custom: the dropped one's place does not return"


def test_an_unticked_level_lists_its_moved_group_as_not_in_these_groups(page):
    _start(page)
    _move(page, "T cell", "Alt+Home")
    assert _custom_marks(page) == ["T cell"]
    # untick its level in the factor's own list
    page.click(f"{A} .az-card[data-index='0'] .az-card__edit")
    page.uncheck(f"{LEVELS} .cgrp-level[data-id='c:T cell'] input[type=checkbox]")
    _ready(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgg__inactive') && !document.querySelector(s + ' .cgg__inactive').hidden", A)
    rows = _missing(page)
    assert len(rows) == 1 and rows[0][0] == "T cell" and rows[0][1].startswith("position ("), rows
    page.check(f"{LEVELS} .cgrp-level[data-id='c:T cell'] input[type=checkbox]")
    _ready(page)
    until(page, "(s) => !document.querySelector(s + ' .cgg__inactive') || document.querySelector(s + ' .cgg__inactive').hidden", A)
    assert _custom_marks(page) == ["T cell"]


def test_a_saved_view_with_more_places_than_the_limit_loads_and_lists_the_first_ones(page):
    # 2,500 stored places of a key no row has (two ids on a one-factor grouping): the normalizer keeps 2,000; the view loads, the list is cut at 20
    anchors = [{"key": [f"c:ghost{i}", "c:x"], "last": True} for i in range(2500)]
    _start(page, order={"mode": "manual", "anchors": anchors})
    until(page, "(s) => !!document.querySelector(s + ' .cgg__inactive') && !document.querySelector(s + ' .cgg__inactive').hidden", A)
    assert len(_missing(page)) == 20
    assert page.inner_text(f"{BOX} .cgg-inactive-more") == "and 1,980 more"
    assert len(_recipe(page)["order"]["anchors"]) == 2000
    names = page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row .cgg-name')].map((e) => e.textContent)", A)
    assert names[:3] == ["B cell", "T cell", "NK cell"], "every group is listed, in its place"
    _drop_all(page)
    assert _recipe(page).get("order") is None
