"""A view that names a cell subset (a link, a panel set, a step of the history) when /data/subset does not give it.

A failure that says nothing about the subset (the server, the network, access) leaves the view unopened, with Retry, as a dataset that does
not open does. Only when the server says the subset cannot be made from this dataset is the view shown, on the default cells, with a notice
that stays until it is closed.
"""
import json
import uuid

import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_panel_set_loads_closed import server  # noqa: E402,F401
from annzarro.tests.browser.test_view_of_a_dataset_that_fails import (  # noqa: E402,F401
    A, COUNT, FIFTY, FORTY, SETTLED, TA, _arrived, _cells_link, _link, _open_a, _open_link, _seen, page)

SUBSET = "**/api/v1/data/subset?*"
NOT_OPENED = ".notification:has-text('cell subset could not be loaded')"
NOT_APPLIED = ".notification:has-text('Cell subset not applied')"
T, U = "cell-table-920", "cell-table-930"
NOPE = {"n": 40, "seed": 0, "where": [{"col": "nope", "op": "in", "values": ["x"]}]}

FAILURES = {"500": 500, "503": 503, "504": 504, "401": 401, "403": 403, "network": None}


def _fail(page, status):
    """Every subset request that names one (not the default one) fails from now on."""
    def answer(route):
        if "subset=auto" in route.request.url:
            return route.continue_()
        if status is None:
            return route.abort()
        body = {"error": "it broke", **({"reason": "key_not_found"} if status == "cannot" else {})}
        route.fulfill(status=404 if status == "cannot" else status, content_type="application/json", body=json.dumps(body))

    page.stores.forget()
    page.route(SUBSET, answer)


def _ready(page, table):
    _arrived(page, table)
    until(page, "() => !document.querySelector('[data-axis-controls=loading]')")


def _clear(page):
    page.locator(".notification").evaluate_all("els => els.forEach(e => e.remove())")


def _state(page):
    return {**_seen(page), "notices": [], "entries": 0, "cells": page.evaluate(COUNT),
            "subset": page.evaluate("() => window.annzarro.getDataset().subset")}


def _stayed(page, before, title):
    page.wait_for_selector(NOT_OPENED, timeout=30000)
    until(page, SETTLED)
    until(page, "(at) => (history.state?.azIdx ?? 0) === at", before["at"])
    assert _seen(page)["notices"] == [title]
    assert _state(page) == before
    assert page.locator(f"{NOT_OPENED} .notification-action").text_content() == "Retry"


def _retry(page):
    page.unroute(SUBSET)
    page.stores.forget()
    page.click(f"{NOT_OPENED} .notification-action")


def _on_forty(page, server):
    """A, then a link to 40 of its cells."""
    _open_a(page, server)
    _open_link(page, _cells_link(server, FORTY, T))
    _ready(page, T)
    _clear(page)


@pytest.mark.parametrize("status", FAILURES.values(), ids=FAILURES)
def test_a_link_whose_cells_cannot_be_asked_for_is_not_opened(page, server, status):
    _open_a(page, server)
    _clear(page)
    until(page, "() => location.hash.startsWith('#view=z1.')")
    before = _state(page)
    _fail(page, status)
    _open_link(page, _cells_link(server, FIFTY, U))
    _stayed(page, before, "Link not opened")
    _retry(page)
    _ready(page, U)
    assert page.evaluate(COUNT).startswith("50")


def test_a_panel_set_whose_cells_cannot_be_asked_for_is_not_opened(page, server):
    name = f"set-40-{uuid.uuid4().hex[:8]}"
    _on_forty(page, server)
    assert page.evaluate("(n) => window.sessionManager.saveSession(n)", name)["status"] == "success"
    _open_link(page, _cells_link(server, FIFTY, U))
    _ready(page, U)
    _clear(page)
    before = _state(page)
    _fail(page, 500)
    result = page.evaluate("(n) => window.sessionManager.loadSession(n)", name)
    assert result["status"] != "success", result
    _stayed(page, before, "Panel set not opened")
    _retry(page)
    _ready(page, T)
    assert page.evaluate(COUNT).startswith("40")


def test_back_to_cells_that_cannot_be_asked_for_stays_and_can_be_retried(page, server):
    _on_forty(page, server)
    _open_link(page, _cells_link(server, FIFTY, U))
    _ready(page, U)
    _clear(page)
    before = _state(page)
    _fail(page, 500)
    page.click("#view-undo")
    _stayed(page, before, "View not opened")
    _retry(page)
    _ready(page, T)
    assert page.evaluate(COUNT).startswith("40")
    until(page, "(at) => history.state.azIdx === at - 1", before["at"])


def test_a_first_load_whose_cells_cannot_be_asked_for_keeps_the_address(page, server):
    url = _cells_link(server, FORTY, T)
    page.route(SUBSET, lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "it broke"}'))
    page.goto(url)
    page.wait_for_selector(NOT_OPENED, timeout=30000)
    until(page, "() => !!window.annzarroHeadless")
    until(page, SETTLED)
    seen = _seen(page)
    assert seen["notices"] == ["Link not opened"] and seen["tiles"] == [] and seen["dataset"] is None, seen
    assert "#view=" in page.evaluate("() => location.href"), "a reload tries again"
    assert page.text_content("#cell-count").strip() == "No dataset loaded"
    _retry(page)
    _ready(page, T)
    assert page.evaluate(COUNT).startswith("40")


def _said(page, what):
    """The notice that the default cells are shown instead: what was asked for, and that it stays."""
    page.wait_for_selector(NOT_APPLIED, timeout=30000)
    text = page.locator(f"{NOT_APPLIED} .notification-message").text_content()
    assert f"The {what} asked for" in text and "40 cells" in text, text
    assert f"counts and plots are of other cells than the {what} meant" in text, text
    # later notices and time do not take it away; its close button does
    page.evaluate("""async () => { const {notify} = await import('/static/js/utils/notify.js');
        notify('Another', 'warning after it', 'warning'); notify('Again', 'an error after it', 'error'); }""")
    page.clock.fast_forward(120000)
    assert page.locator(NOT_APPLIED).count() == 1
    page.click(f"{NOT_APPLIED} .notification-close")
    page.wait_for_selector(NOT_APPLIED, state="detached")


@pytest.mark.parametrize("first", [True, False], ids=["first_load", "in_the_page"])
def test_a_link_that_names_a_column_the_dataset_lacks(page, server, first):
    page.clock.install()
    if first:
        page.goto(_cells_link(server, NOPE, T))
    else:
        _open_a(page, server)
        _open_link(page, _cells_link(server, NOPE, T))
    _ready(page, T)
    assert page.evaluate(COUNT).startswith("200")
    assert "nope in {x}" in page.locator(f"{NOT_APPLIED} .notification-message").text_content()
    _said(page, "link")


def test_a_panel_set_whose_subset_cannot_be_made_here(page, server):
    name = f"set-40-{uuid.uuid4().hex[:8]}"
    page.clock.install()
    _on_forty(page, server)
    assert page.evaluate("(n) => window.sessionManager.saveSession(n)", name)["status"] == "success"
    _open_link(page, _cells_link(server, FIFTY, U))
    _ready(page, U)
    _clear(page)
    _fail(page, "cannot")
    assert page.evaluate("(n) => window.sessionManager.loadSession(n)", name)["status"] == "success"
    _ready(page, T)
    assert page.evaluate(COUNT).startswith("200")
    _said(page, "panel set")


def test_back_to_a_subset_that_cannot_be_made_here(page, server):
    page.clock.install()
    _on_forty(page, server)
    _open_link(page, _cells_link(server, FIFTY, U))
    _ready(page, U)
    _clear(page)
    _fail(page, "cannot")
    page.click("#view-undo")
    _ready(page, T)
    assert page.evaluate(COUNT).startswith("200")
    _said(page, "view")
