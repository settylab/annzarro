"""A view open without its dataset: the bar names no cells, no subset and no part of the dataset that was left, and nothing says that cells load while the page asks."""
import base64
import json
import urllib.parse

from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.test_an_entry_names_the_cells_shown import PART, _press_link, _stands, _start, _view, page, served  # noqa: F401  (page, served: fixtures)
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import browser_row, wait_until_settled

BAR = """() => { const seen = (id) => { const e = document.getElementById(id); return e && e.getClientRects().length ? e.textContent.trim().replace(/\\s+/g, ' ') : null; };
    return { cells: seen('cell-count'), genes: seen('gene-count'), badge: seen('subset-button'), parts: seen('subset-parts') }; }"""
NONE = {"cells": "No dataset loaded", "genes": "No dataset loaded", "badge": None, "parts": None}


def _differs(page, served):  # noqa: F811
    """A link of this dataset, saved when it had one cell more."""
    page.wait_for_function("() => !!((window.sessionManager.captureView().store || {}).fp || {}).n_obs", timeout=30000)
    store = page.evaluate("() => window.sessionManager.captureView().store")
    store["fp"]["n_obs"] += 1
    code = base64.urlsafe_b64encode(json.dumps({**_view("two"), "store": store}).encode()).decode().rstrip("=")
    return f"{served[0]}/?dataset_path={urllib.parse.quote(served[1], safe='/')}#view={code}"


def test_the_bar_names_nothing_of_the_dataset_left(page, served):  # noqa: F811
    _start(page, served, subset=PART)
    before = page.evaluate(BAR)
    assert before["cells"].startswith("50") and before["parts"] and before["badge"], before
    _press_link(page, _differs(page, served))
    keep = page.locator(".notification-ask button", has_text="Keep without data")
    keep.wait_for(timeout=30000)
    _wait(page, lambda: page.evaluate(BAR) == NONE, "while it asks")
    keep.click()
    expect_stays(lambda: page.evaluate(BAR) == NONE, "after the answer", page=page, seconds=2)
    page.evaluate("() => history.back()")
    _stands(page, 50, "one")
    _wait(page, lambda: page.evaluate(BAR) == before, "the view before has its own again")


def test_nothing_says_that_cells_load_while_the_page_asks(page, served):  # noqa: F811
    _start(page, served, subset=PART)
    link = _differs(page, served)
    release = hold(page, ("/data/subset", "/data/obs", "/data/cells"))
    page.click("#subset-part-next")
    page.locator(".tile", has_text="Loading part").wait_for(timeout=20000)
    _press_link(page, link)
    page.locator(".notification-ask button", has_text="Keep without data").wait_for(timeout=30000)
    said = page.evaluate("() => [...document.querySelectorAll('.tile')].map((t) => t.innerText.replace(/\\s+/g, ' ')).join(' | ')")
    print("TILES", said)
    try:
        assert "Loading" not in said and "Cancel" not in said, said
    finally:
        release()


def test_the_dataset_of_before_chosen_again_is_named_again(page, served):  # noqa: F811
    """From the view without data by the notice's own way, "Change dataset", and the list."""
    _start(page, served, subset=PART)
    _press_link(page, _differs(page, served))
    page.locator(".notification-ask button", has_text="Keep without data").click(timeout=30000)
    _wait(page, lambda: page.evaluate(BAR) == NONE, "the view stands without data")
    page.locator("button", has_text="Change dataset").filter(visible=True).last.click()
    browser_row(page, "a.zarr").locator(".dsb-name").click()
    page.locator(".notification-ask button", has_text="Open anyway").click(timeout=30000)      # the view was saved on another file: asked here too
    _wait(page, lambda: page.evaluate("() => (window.annzarro.getDataset() || {}).status") == "open", "it is open")
    wait_until_settled(page)
    _wait(page, lambda: page.evaluate(BAR)["badge"], "its subset stands in the bar")
    shown = page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length")
    bar = page.evaluate(BAR)
    assert bar["cells"].startswith(str(shown)) and bar["genes"] not in (None, NONE["genes"]), bar
    assert bool(bar["parts"]) == (shown == 50), bar
