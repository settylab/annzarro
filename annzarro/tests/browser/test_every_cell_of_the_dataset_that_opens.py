"""A link or a panel set of every cell whose dataset is not where it was: the user takes the dataset that is offered, picks one, or opens a changed one anyway.
Every cell is then of the dataset that opens, and the page asks, once, before it loads many."""
import base64
import json
import os
import urllib.parse

import pytest

from annzarro.tests.browser.test_a_view_of_every_cell_says_so import LOAD
from annzarro.tests.browser.test_an_entry_names_the_cells_shown import (  # noqa: F401  (page, served, opens_on_a_part: fixtures)
    PART, _press_link, _stands, _start, _told, _view, opens_on_a_part, page, served)
from annzarro.tests.browser.test_the_bar_without_data import BAR, NONE
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.e2e.dsb_servers import start
from annzarro.tests.ui_helpers import browser_row, open_browser, start_open_dataset, wait_until_settled

#: where the dataset lay when the view was saved: this server has one of that name elsewhere
GONE = {"path": "elsewhere/a.zarr", "name": "a.zarr"}
ASKS = "Load 200 cells?"


def _link(served, store, **cells):  # noqa: F811
    code = base64.urlsafe_b64encode(json.dumps({**_view("two", **cells), "store": store}).encode()).decode().rstrip("=")
    return f"{served[0]}/?dataset_path={urllib.parse.quote(store['path'], safe='/')}#view={code}"


def _nothing_open(page, served):  # noqa: F811
    page.goto(served[0] + "/")
    page.wait_for_function("() => !!(window.annzarro && window.annzarro.ready && window.sessionManager)", timeout=60000)
    page.evaluate("() => window.annzarro.ready")


def _question(page):
    return page.locator(".notification-ask", has_text=ASKS)


#: how many cells the address names: null while it has no view, or one that names none
NAMED = """async () => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(new URL(location.href));
    const view = link && await deep.decodeViewPayload(link.payload); return view && view.subset ? view.subset.n : null; }"""
#: every question about the cells from now on, also one that is gone again
COUNTS = """() => { window.asked = 0; const seen = new WeakSet();
    const look = () => document.querySelectorAll('.notification-ask').forEach((one) => {
        if (!seen.has(one) && /^Load [0-9,]+ cells\\?/m.test(one.innerText)) { seen.add(one); window.asked += 1; } });
    new MutationObserver(look).observe(document.body, { childList: true, subtree: true }); look(); }"""
SHOWN = "async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length"


def _count_questions(page):
    page.evaluate(COUNTS)


def _asked(page):
    return page.evaluate("() => window.asked")


def _begin(page, served, over):  # noqa: F811
    """What stood before the view: nothing, a part of the dataset, or every cell of it."""
    if over == "nothing open":
        _nothing_open(page, served)
    else:
        _start(page, served, **({"subset": PART} if over == "over a part" else {"points": 200, "subset": None}))
    _count_questions(page)


def _take(page, door):
    """The way out of a view without data."""
    page.locator(".notification-ask", has_text="Dataset not found").get_by_role("button", name=door).click(timeout=30000)
    if door == "Change dataset":
        browser_row(page, "/a.zarr").locator(".dsb-name").click(timeout=30000)


@pytest.mark.parametrize("door", ["Open that dataset", "Change dataset"])
@pytest.mark.parametrize("over", ["nothing open", "over a part", "over every cell"])
def test_a_link_opens_on_every_cell_of_the_dataset_taken(page, opens_on_a_part, over, door):  # noqa: F811
    _begin(page, opens_on_a_part, over)
    _press_link(page, _link(opens_on_a_part, GONE, subset=None))
    _take(page, door)
    _question(page).get_by_role("button", name="Load all 200 cells").click(timeout=30000)
    _stands(page, 200, "two")
    assert _asked(page) == 1


@pytest.mark.parametrize("over, door", [("nothing open", "Change dataset"), ("over a part", "Open that dataset")])
def test_whoever_does_not_want_them_keeps_the_view_without_data(page, opens_on_a_part, over, door):  # noqa: F811
    """The button names no dataset to stay on: none is shown."""
    _begin(page, opens_on_a_part, over)
    _press_link(page, _link(opens_on_a_part, GONE, subset=None))
    _take(page, door)
    _question(page).wait_for(timeout=30000)
    assert "Stay on" not in _question(page).inner_text()
    _question(page).get_by_role("button", name="Cancel", exact=True).click(timeout=30000)
    expect_stays(lambda: page.evaluate(BAR) == NONE and page.locator(".panel-no-data").count() == 1, "nothing is loaded", page=page, seconds=3)


def _cancel(page, served):  # noqa: F811
    _press_link(page, _link(served, GONE, subset=None))
    _take(page, "Open that dataset")
    _question(page).get_by_role("button", name="Cancel", exact=True).click(timeout=30000)
    _wait(page, lambda: _question(page).count() == 0, "the question is gone")


def _any_dataset(page):
    """The list shows the datasets that are like the view's first; the user wants another one."""
    page.locator("#dsb-filter-matches[aria-pressed='true']").click(timeout=30000)


@pytest.mark.parametrize("over", ["nothing open", "over a part"])
def test_after_cancel_a_notice_says_what_can_be_done(page, opens_on_a_part, over):  # noqa: F811
    _begin(page, opens_on_a_part, over)
    _cancel(page, opens_on_a_part)
    page.locator("#notification-container", has_text="Cells not loaded").wait_for(timeout=10000)
    assert "The layout is open without data. Choose a dataset, or reload the page." in page.inner_text("#notification-container")


def _no_such_notice(page):
    expect_stays(lambda: "Cells not loaded" not in page.inner_text("#notification-container"), "nobody pressed Cancel", page=page, seconds=2)


def test_a_view_left_without_data_says_nothing_of_cells(page, opens_on_a_part):  # noqa: F811
    _begin(page, opens_on_a_part, "over a part")
    _press_link(page, _link(opens_on_a_part, GONE, subset=None))
    page.locator(".notification-ask", has_text="Dataset not found").get_by_role("button", name="Later").click(timeout=30000)
    _no_such_notice(page)
    assert page.locator(".panel-no-data").count() == 1


def test_the_command_is_asked_nothing_and_told_nothing(page, opens_on_a_part):  # noqa: F811
    """As ``annzarro export`` opens a set in its page."""
    _begin(page, opens_on_a_part, "over a part")
    done = page.evaluate("([set, dataset]) => window.annzarroHeadless.open(set, { dataset }).then((r) => r.status)",
                         [{"name": "a set", "dataset": GONE["path"], "view": {**_view("two", subset=None), "store": GONE}}, opens_on_a_part[1]])
    assert done == "success"
    _stands(page, 200, "two")
    _no_such_notice(page)
    assert _asked(page) == 0


def test_after_cancel_the_view_opens_on_the_dataset_chosen_next(page, opens_on_a_part):  # noqa: F811
    _begin(page, opens_on_a_part, "over a part")
    _cancel(page, opens_on_a_part)
    open_browser(page)
    _any_dataset(page)
    browser_row(page, "/b.zarr").locator(".dsb-name").click(timeout=30000)
    _question(page).get_by_role("button", name="Load all 200 cells").click(timeout=30000)
    _stands(page, 200, "two")
    assert _asked(page) == 2, "once for each dataset taken"


def test_after_cancel_a_reload_brings_the_view_before(page, opens_on_a_part):  # noqa: F811
    """A view without data has no entry of its own."""
    _begin(page, opens_on_a_part, "over a part")
    _cancel(page, opens_on_a_part)
    page.reload()
    _stands(page, 50, "one")


def test_after_cancel_back_leads_to_the_view_before_and_on(page, opens_on_a_part):  # noqa: F811
    """To the entry before the one on screen when the link was pressed."""
    _begin(page, opens_on_a_part, "over a part")
    _press_link(page, _link(opens_on_a_part, {"path": opens_on_a_part[1], "name": "a.zarr"}, subset=PART))
    _stands(page, 50, "two")
    page.wait_for_function("() => (history.state || {}).azIdx === 1", timeout=30000)
    _cancel(page, opens_on_a_part)
    page.evaluate("() => history.back()")
    _stands(page, 50, "one")
    open_browser(page)
    page.click("#dsb-places [data-place='root']")       # the list may open on the recent ones: the dataset chosen for the link is one now
    browser_row(page, "/b.zarr").locator(".dsb-name").click(timeout=30000)
    _wait(page, lambda: page.evaluate("() => { const d = window.annzarro.getDataset() || {}; return d.status === 'open' && /b\\.zarr$/.test(d.path); }"), "the other dataset is open")
    wait_until_settled(page)
    assert _asked(page) == 1 and page.locator(".panel-no-data").count() == 0


def test_a_part_loaded_in_its_place_is_what_the_view_names(page, opens_on_a_part):  # noqa: F811
    _begin(page, opens_on_a_part, "nothing open")
    _press_link(page, _link(opens_on_a_part, GONE, subset=None))
    _take(page, "Open that dataset")
    _question(page).get_by_role("button", name="Load 100 cells").click(timeout=30000)
    _stands(page, 100, "two")
    _wait(page, lambda: page.evaluate(NAMED) == 100, "the address names the part")
    assert page.evaluate("() => window.sessionManager.captureView().subset.n") == 100


def test_a_dataset_that_answers_at_the_second_try_is_asked_about(page, opens_on_a_part):  # noqa: F811
    """An address chosen for the view fails once; "Retry"."""
    _begin(page, opens_on_a_part, "nothing open")
    _press_link(page, _link(opens_on_a_part, GONE, subset=None))
    page.locator(".notification-ask", has_text="Dataset not found").get_by_role("button", name="Later").click(timeout=30000)
    address, tries = "https://store.example/a.zarr", []

    def answer(route):
        """The address is that of a dataset here, from the second time on."""
        if urllib.parse.quote(address, safe="") not in route.request.url:
            return route.fallback()
        tries.append(1)
        if len(tries) == 1:
            return route.fulfill(status=502, content_type="application/json", body='{"error": "no answer", "reason": "network"}')
        return route.continue_(url=route.request.url.replace(urllib.parse.quote(address, safe=""), urllib.parse.quote(opens_on_a_part[1], safe="")))
    page.route("**/api/v1/data/fingerprint*", answer)
    start_open_dataset(page, address)
    page.locator(".notification-ask", has_text="Dataset not opened").get_by_role("button", name="Retry").click(timeout=30000)
    _question(page).get_by_role("button", name="Load all 200 cells").click(timeout=30000)
    _stands(page, 200, "two")
    assert _asked(page) == 1


def _hold_the_size(page, name):
    """How many cells the dataset `name` has is not answered until the returned function is called; the requests that wait."""
    held, state = [], {"open": False}

    def handler(route):
        if name in route.request.url and not state["open"]:
            held.append(route)
        else:
            route.fallback()

    def release():
        state["open"] = True
        while held:
            held.pop().fallback()
    page.route("**/api/v1/data/dataset_structure*", handler)
    return held, release


@pytest.mark.parametrize("what", ["a link", "a set"])
@pytest.mark.parametrize("newer", ["shows a part", "asks itself"])
def test_a_view_left_before_its_cells_were_counted_asks_nothing(page, opens_on_a_part, what, newer):  # noqa: F811
    """No question comes late, for a view that is gone, and none takes the place of the newer view's own."""
    base, a = opens_on_a_part
    b = a.replace("a.zarr", "b.zarr")
    page.goto(_link(opens_on_a_part, {"path": b, "name": "b.zarr"}, subset=PART))
    _stands(page, 50, "two")
    held, release = _hold_the_size(page, "a.zarr")
    _count_questions(page)
    if what == "a link":
        _press_link(page, _link(opens_on_a_part, GONE, subset=None))
        _take(page, "Open that dataset")
    else:
        page.evaluate(LOAD, [{"name": "a set", "dataset": a, "view": _view("two", subset=None)}, {}])
    _wait(page, lambda: held, "the case: the page asks how many cells there are")
    if newer == "shows a part":
        _press_link(page, _link(opens_on_a_part, {"path": b, "name": "b.zarr"}, subset=PART))
        _stands(page, 50, "two")
    else:
        _press_link(page, _link(opens_on_a_part, {"path": "elsewhere/b.zarr", "name": "b.zarr"}, subset=None))
        _take(page, "Open that dataset")
        _question(page).wait_for(timeout=30000)
    before = _asked(page)
    release()
    expect_stays(lambda: _asked(page) == before and _question(page).count() == before, "nothing more is asked, nothing taken back", page=page, seconds=3)
    if newer == "asks itself":
        _question(page).get_by_role("button", name="Load all 200 cells").click()
        _stands(page, 200, "two")
        assert page.evaluate("() => window.annzarro.getDataset().path").endswith("b.zarr")


def test_a_part_is_not_asked_for(page, opens_on_a_part):  # noqa: F811
    _nothing_open(page, opens_on_a_part)
    _count_questions(page)
    _press_link(page, _link(opens_on_a_part, GONE, subset=PART))
    _take(page, "Open that dataset")
    _stands(page, 50, "two")
    assert _asked(page) == 0


def test_another_view_opened_meanwhile_takes_the_question_back(page, opens_on_a_part):  # noqa: F811
    _nothing_open(page, opens_on_a_part)
    _press_link(page, _link(opens_on_a_part, GONE, subset=None))
    _take(page, "Open that dataset")
    _question(page).wait_for(timeout=30000)
    here = {"path": opens_on_a_part[1], "name": "a.zarr"}
    _press_link(page, _link(opens_on_a_part, here, subset=PART))
    _stands(page, 50, "two")
    _wait(page, lambda: _question(page).count() == 0, "nobody is asked for a view that was left")


@pytest.mark.parametrize("over", ["nothing open", "over a part"])
def test_a_set_opens_on_every_cell_of_the_dataset_chosen_for_it(page, opens_on_a_part, over):  # noqa: F811
    """"Choose dataset...": the set was made on another one."""
    _begin(page, opens_on_a_part, over)
    page.evaluate(LOAD, [{"name": "a set", "dataset": GONE["path"], "view": {**_view("two", subset=None), "store": GONE}}, {"mode": "choose"}])
    _any_dataset(page)
    browser_row(page, "/b.zarr").locator(".dsb-name").click(timeout=30000)
    _question(page).get_by_role("button", name="Load all 200 cells").click(timeout=30000)
    _stands(page, 200, "two")
    assert _asked(page) == 1
    assert "names no cells" not in _told(page)


@pytest.mark.parametrize("names, said", [
    ("no cells", "The panel set names no cells: the cells you had shown stay."),
    ("every cell of another dataset", "The panel set does not say for certain that it was saved on this dataset: the cells you had shown stay."),
    ("every cell, its dataset by the file name alone", "The panel set does not say for certain that it was saved on this dataset: the cells you had shown stay."),
])
def test_a_set_loaded_onto_the_open_dataset_says_why_the_cells_stay(page, opens_on_a_part, names, said):  # noqa: F811
    """With the way to every cell beside it."""
    _start(page, opens_on_a_part, subset=PART)
    store = {"no cells": {"path": "a.zarr", "name": "a.zarr"}, "every cell of another dataset": {"path": "b.zarr", "name": "b.zarr"}}.get(
        names, {"path": "a.zarr", "name": "a.zarr", "outside": True})
    view = {**_view("two", **({} if names == "no cells" else {"subset": None})), "store": store}
    page.evaluate(LOAD, [{"name": "a set", "dataset": store["path"], "view": view}, {"mode": "current"}])
    _stands(page, 50, "two")
    note = page.locator(".notification", has_text="the cells you had shown stay")
    note.wait_for(timeout=20000)
    assert said in " ".join(note.inner_text().split()), note.inner_text()
    note.get_by_role("button", name="Show every cell").click()
    _question(page).get_by_role("button", name="Load all 200 cells").click(timeout=20000)
    _stands(page, 200, "two")


def _changed(page, served, **counts):  # noqa: F811
    """The record of the dataset as it was before its cells changed."""
    page.wait_for_function("() => !!((window.sessionManager.captureView().store || {}).fp || {}).n_obs", timeout=30000)
    store = page.evaluate("() => window.sessionManager.captureView().store")
    store["fp"].update({"data": "0" * 16, "cells": "0" * 16, "genes": "0" * 16, **counts})
    return store


@pytest.mark.parametrize("saved_with, questions", [(200, 0), (201, 1), (120, 1)], ids=["as many cells", "one cell more", "few cells"])
def test_open_anyway_asks_where_the_link_was_made_for_another_number(page, opens_on_a_part, saved_with, questions):  # noqa: F811
    """The card of the link has asked already, for the number of cells that the link names."""
    _start(page, opens_on_a_part, subset=PART)
    store = _changed(page, opens_on_a_part, n_obs=saved_with)
    _count_questions(page)
    _press_link(page, _link(opens_on_a_part, store, subset=None))
    page.locator(".notification-ask button", has_text="Open anyway").click(timeout=30000)
    if questions:
        _question(page).get_by_role("button", name="Load all 200 cells").click(timeout=30000)
    _stands(page, 200, "two")
    assert _asked(page) == questions


def test_a_link_whose_dataset_is_here_asks_by_its_card_alone(page, opens_on_a_part):  # noqa: F811
    _start(page, opens_on_a_part, subset=PART)
    store = page.evaluate("() => window.sessionManager.captureView().store")
    _count_questions(page)
    _press_link(page, _link(opens_on_a_part, store, subset=None))
    _stands(page, 200, "two")
    assert _asked(page) == 0


@pytest.fixture(scope="module")
def large_from_150(tmp_path_factory, served):  # noqa: F811
    tmp = tmp_path_factory.mktemp("large")
    (tmp / "config.yaml").write_text("ui:\n  defaults:\n    subset_threshold: 150\n    subset_size: 100\n    large_plot_points: 150\n")
    base, proc = start(tmp, os.path.dirname(served[1]), extra=("--config", str(tmp / "config.yaml")))
    yield base, served[1]
    proc.terminate()
    proc.wait(20)


@pytest.mark.asks_before_links
def test_a_large_link_in_the_address_bar_asks_once_by_its_card(page, large_from_150):  # noqa: F811
    page.add_init_script(f"addEventListener('DOMContentLoaded', {COUNTS});")
    store = {"path": large_from_150[1], "name": "a.zarr", "fp": {"v": 1, "n_obs": 200, "n_var": 3}}
    page.goto(_link(large_from_150, store, subset=None))
    page.wait_for_selector("#open-link-card .open-link-heavy", timeout=60000)
    assert "200 cells" in page.inner_text("#open-link-card")
    page.click("#open-link-open")
    _wait(page, lambda: (page.evaluate("() => window.annzarro.getDataset()") or {}).get("status") == "open", "it is open")
    wait_until_settled(page)
    assert page.evaluate(SHOWN) == 200 and page.evaluate("() => window.sessionManager.captureView().subset") is None
    assert _asked(page) == 0 and page.locator("#open-link-modal.show").count() == 0
