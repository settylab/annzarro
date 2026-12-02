"""A group move at the places cap (0.8.3, panels-groups-083.md 4): refused, never a place lost without a word.

A grouping keeps at most `limits.groups` places (the server here: 6). Before, a move that needed a place when all were in use
stored one too many and the normalizer then cut the last one, so another group's place went with no message. Now the move is
refused, with the sentence that names the way out, and nothing changes: the order, the stored places and the undo count stay,
and the row keeps the focus. The way out works: drop the places held under "Not in these groups", and the move is made.

Six places: five groups hold one (pinned) and a saved record that no row has holds the sixth; Platelet holds none.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import (  # noqa: E402,F401  (fixture: page)
    A, CELL_TYPE, GA, _grouping, _make_store, _open, _ready, _recipe, page)
from annzarro.tests.browser.test_grouping_empty_groups import _row, _row_menu, _undo  # noqa: E402,F401
from annzarro.tests.browser.test_grouping_moves import MENU, _focus_row, _focused_name, _names  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402

BOX = f"{A} .cgg__inactive"
WAY_HELD = "Drop the groups under Not in these groups first."


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory, config="limits:\n  groups: 6\n")
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture(autouse=True)
def _remember_server(page, served):
    page._served = served


def _message(page):
    """The sentence on screen, without the Undo button the message line holds (hidden for a refusal)."""
    assert page.evaluate("(s) => document.querySelector(s + ' .cgrp-message__undo').hidden", A), "a refusal offers no Undo"
    return page.evaluate("(s) => document.querySelector(s + ' .cgrp-message__text').textContent.replace(/\\s+/g, ' ').trim()", A)


def _pin(name, after):
    return {"key": [f"c:{name}"], "after": None if after is None else [f"c:{after}"], "pin": True}


FULL = {"mode": "manual", "anchors": [_pin("B cell", None), _pin("T cell", "B cell"), _pin("NK cell", "T cell"), _pin("Monocyte", "NK cell"),
                                         _pin("Dendritic", "Monocyte"), {"key": ["c:Gone", "c:x"], "last": True}]}


def _start(page):
    _open(page, page._served, {GA: _grouping(partitionings=[CELL_TYPE], order=FULL)})
    _ready(page)
    page.wait_for_selector(f"{A} .cgg-row", timeout=30000)
    assert len(_recipe(page)["order"]["anchors"]) == 6, "every place is in use"
    assert _names(page) == ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]


def _unchanged(page, anchors, undo, asked):
    assert _names(page) == ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
    assert _recipe(page)["order"]["anchors"] == anchors, "the stored places are the same list"
    assert _undo(page) == undo, "no undo step was made"
    waits.expect_stays(lambda: len(page.calls) == asked, "a refused move asks the server for nothing", page=page, seconds=0.8)


def test_a_key_move_that_needs_a_new_place_is_refused_and_says_the_way_out(page):
    _start(page)
    anchors, undo, asked = _recipe(page)["order"]["anchors"], _undo(page), len(page.calls)
    _focus_row(page, "Platelet")
    page.keyboard.press("Alt+ArrowUp")
    until(page, "(s) => document.querySelector(s + ' .cgrp-message__text').textContent.includes('was not moved')", A)
    assert _message(page) == f"Platelet was not moved: the grouping keeps 6 places, and all are in use. {WAY_HELD}"
    assert _focused_name(page) == "Platelet"
    _unchanged(page, anchors, undo, asked)


def test_a_drag_and_move_to_position_are_refused_the_same_way(page):
    _start(page)
    anchors, undo, asked = _recipe(page)["order"]["anchors"], _undo(page), len(page.calls)
    page.drag_and_drop(f"{_row('Platelet')} .cgg-grip", _row("T cell"), target_position={"x": 40, "y": 4})
    until(page, "(s) => document.querySelector(s + ' .cgrp-message__text').textContent.includes('was not moved')", A)
    assert _message(page) == f"Platelet was not moved: the grouping keeps 6 places, and all are in use. {WAY_HELD}"
    _unchanged(page, anchors, undo, asked)
    _row_menu(page, "Platelet")
    page.click(f"{MENU} [role=menuitem]:has-text('Move to position')")
    field = f"{A} .cgg-edit__position"
    page.wait_for_selector(field)
    page.fill(field, "2")
    page.keyboard.press("Enter")
    page.wait_for_selector(field, state="detached")
    _unchanged(page, anchors, undo, asked)


def test_freeze_on_a_group_without_a_place_is_refused(page):
    _start(page)
    anchors, undo = _recipe(page)["order"]["anchors"], _undo(page)
    _row_menu(page, "Platelet")
    page.click(f"{MENU} [role=menuitem]:has-text('Freeze')")
    until(page, "(s) => document.querySelector(s + ' .cgrp-message__text').textContent.includes('was not frozen')", A)
    assert _message(page) == f"Platelet was not frozen: the grouping keeps 6 places, and all are in use. {WAY_HELD}"
    assert _recipe(page)["order"]["anchors"] == anchors
    assert not _recipe(page).get("groupOverrides")
    assert _undo(page) == undo


def test_dropping_the_place_a_missing_record_holds_lets_the_move_through(page):
    _start(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgg__inactive') && !document.querySelector(s + ' .cgg__inactive').hidden", A)
    page.click(f"{BOX} .cgg-inactive-row .cgg-drop")
    until(page, "(id) => window.PanelManager.getPanel(id).getRecipe().order.anchors.length === 5", GA)
    _focus_row(page, "Platelet")
    page.keyboard.press("Alt+ArrowUp")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')][4].textContent === 'Platelet'", A)
    assert page.evaluate("(s) => document.querySelector(s + ' .cgrp-message__text').textContent", A).startswith("Platelet moved to position 5 of 6.")
    assert len(_recipe(page)["order"]["anchors"]) == 6
