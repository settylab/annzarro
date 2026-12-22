"""Back, and another dataset chosen before the view gone back to stands: that dataset opens with the panels of that view, as it does when they are on
screen, and the autosave never holds the empty page in between.

Chromium and WebKit. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.loading_helpers import OPEN_TILES
from annzarro.tests.browser.test_back_ends_the_load import COUNT, MINE, STATUS, _Held, _start, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_back_past_an_ended_load import _hold_other, server  # noqa: F401  (server: a fixture)
from annzarro.tests.browser.waits import expect_stays

SAVE = "async () => (await window.sessionManager.saveToLocalStorage()).status"
SAVED = "() => localStorage.getItem('annzarro_autosave:' + sessionStorage.getItem('annzarro_window'))"
OPEN = "(path) => { window.__opened = window.annzarro.openDataset(path); }"
ON = f"(name) => ({STATUS})() === 'open' && window.annzarro.getDataset().path.endsWith(name)"


def _saved_tiles(page):  # noqa: F811
    """The open panels of the autosave, read from its layout as the page itself reads one."""
    return sorted(page.evaluate("""async (doc) => (await import('/static/js/utils/deeplink.js')).collectTileIds(JSON.parse(doc).view.layout.hierarchy || [])""",
                                page.evaluate(SAVED)))


def _back_is_held(page, server, at):  # noqa: F811
    """Three panels, a link left while it loads, and Back on its way: its store is looked for, or its cells are read."""
    count = _start(page, server)
    assert page.evaluate(SAVE) == "success" and _saved_tiles(page) == MINE
    _hold_other(page, server)
    held = _Held(page)
    held.hold(at, lambda url: {"store": "/fingerprint", "cells": "/data/cells"}[at] in url and "fixture_small" in url)
    page.evaluate("() => history.back()")
    held.wait(at)
    return count, held


@pytest.mark.parametrize("at", ["store", "cells"])
def test_a_dataset_chosen_while_back_is_on_its_way_opens_with_the_panels(page, server, at):  # noqa: F811
    count, held = _back_is_held(page, server, at)
    page.evaluate(OPEN, str(server[1] / "goes_small.zarr"))
    page.wait_for_function(ON, arg="goes_small.zarr", timeout=30000)
    held.release(at)
    expect_stays(lambda: page.evaluate("() => window.annzarro.getDataset().path").endswith("goes_small.zarr"),
                 "the late answer for the view left does not take the dataset back", page=page, seconds=2.0)
    assert sorted(page.evaluate(OPEN_TILES)) == MINE
    assert page.evaluate(COUNT) == count
    assert page.evaluate(SAVE) == "success" and _saved_tiles(page) == MINE
    page.wait_for_function("() => location.search.includes('goes_small') && location.hash.startsWith('#view=z1.')", timeout=30000)
    page.evaluate("() => history.back()")
    page.wait_for_function(ON, arg="fixture_small.zarr", timeout=30000)
    page.wait_for_function(f"() => ({OPEN_TILES})().length === 3", timeout=30000)


def test_two_datasets_chosen_one_after_the_other_while_back_is_on_its_way(page, server):  # noqa: F811
    _, held = _back_is_held(page, server, "store")
    held.hold("goes", lambda url: "/data/dataset_structure" in url and "goes_small" in url)
    page.evaluate(OPEN, str(server[1] / "goes_small.zarr"))
    held.wait("goes")
    held.release("store")
    page.evaluate(OPEN, str(server[1] / "fixture_small.zarr"))
    page.wait_for_function(ON, arg="fixture_small.zarr", timeout=30000)
    page.wait_for_function(f"() => ({OPEN_TILES})().length === 3", timeout=30000)
    assert sorted(page.evaluate(OPEN_TILES)) == MINE


def test_the_autosave_keeps_the_view_while_back_has_no_panel_on_the_page(page, server):  # noqa: F811
    _, held = _back_is_held(page, server, "store")
    assert page.evaluate(OPEN_TILES) == [], "the case: no panel stands"
    page.evaluate(SAVE)
    assert _saved_tiles(page) == MINE
    held.release("store")


def test_the_autosave_keeps_the_view_while_a_link_is_opened_over_it(page, server):  # noqa: F811
    _start(page, server)
    assert page.evaluate(SAVE) == "success" and _saved_tiles(page) == MINE
    held = _hold_other(page, server)
    assert page.evaluate(OPEN_TILES) == [], "the case: the link has closed the panels and none of its own stands"
    page.evaluate(SAVE)
    assert _saved_tiles(page) == MINE
    held.release("structure")


def _close_by_hand(page):  # noqa: F811
    """Every open panel, each with its own X."""
    for left in range(len(page.evaluate(OPEN_TILES)) - 1, -1, -1):
        page.locator(".tile-container .tile[data-tile-id] .tile-close").first.click()
        page.wait_for_function(f"(n) => ({OPEN_TILES})().length === n", arg=left, timeout=30000)
    page.evaluate(SAVE)


def test_panels_the_user_closes_while_another_dataset_loads_are_closed_in_the_autosave(page, server):  # noqa: F811
    _start(page, server)
    assert page.evaluate(SAVE) == "success" and _saved_tiles(page) == MINE
    held = _Held(page)
    held.hold("structure", lambda url: "/data/dataset_structure" in url and "goes_small" in url)
    page.evaluate(OPEN, str(server[1] / "goes_small.zarr"))
    held.wait("structure")
    _close_by_hand(page)
    assert _saved_tiles(page) == []
    held.release("structure")
    page.wait_for_function(ON, arg="goes_small.zarr", timeout=30000)
    assert _saved_tiles(page) == []
