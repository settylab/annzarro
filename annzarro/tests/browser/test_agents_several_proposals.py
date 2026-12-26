"""Several proposals of one agent beside each other: each has its own card, one is previewed at a time, a card compares with the view as it is
now, and Undo takes back one.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1."""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_proposals import (  # noqa: E402,F401  (server and browser are fixtures)
    CONFIGS, IDX, ONE, P1, P2, P3, _card, _doc, _mock, _open, _results, _tiles, _wait, browser, plot, server)

MOVED = "Your view has changed since this proposal came."
BIGGER = {P1: plot(P1, pointSize=9, autoPointSize=False)}
SECOND = {P1: plot(P1, pointSize=3, autoPointSize=False), P2: plot(P2)}


def _two(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    first = mock.propose(_doc(BIGGER), dataset=a, description="Bigger points.")
    second = mock.propose(_doc(SECOND), dataset=a, description="A second plot.")
    return mock, ctx, page, first, second


def _size(page):
    return page.evaluate(CONFIGS)[P1].get("pointSize")


def _listed(page, card):
    return page.inner_text(f"{card} .change-card")


def test_two_proposals_have_a_card_each_the_older_first_and_one_is_previewed_at_a_time(server, browser):  # noqa: F811
    mock, ctx, page, first, second = _two(server, browser)
    one, two = _card(page, first), _card(page, second)
    assert page.eval_on_selector_all(".agents-proposal", "(e) => e.map((c) => c.dataset.proposal)") == [first["id"], second["id"]]
    assert MOVED not in page.inner_text(one) + page.inner_text(two)
    page.click(f"{one} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    _card(page, second, ready=False)      # Preview closed the panel
    _wait(page, lambda: "preview" in _results(mock), "the preview was not reported")
    page.wait_for_function("(s) => [...document.querySelectorAll(s + ' button')].filter((b) => /Preview|Accept/.test(b.textContent)).every((b) => b.disabled)", arg=two)
    assert MOVED not in page.inner_text(two), "a preview is not the user's view"
    page.click("#agents-preview-bar button:has-text('Discard')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _card(page, second)
    assert [p["status"] for p in mock.proposals] == ["pending", "pending"] and _size(page) == 3
    ctx.close()


def test_after_one_is_accepted_the_other_card_says_so_and_compares_with_the_view_now_and_undo_takes_back_one(server, browser):  # noqa: F811
    mock, ctx, page, first, second = _two(server, browser)
    one, two = _card(page, first), _card(page, second)
    before, start = _listed(page, two), page.evaluate(IDX)
    page.click(f"{one} button:has-text('Accept')")
    page.wait_for_selector(one, state="detached")
    _card(page, second, ready=False)
    page.wait_for_function("([s, w]) => document.querySelector(s)?.textContent.includes(w)", arg=[two, MOVED], timeout=30000)
    _card(page, second)
    assert _size(page) == 9 and _tiles(page) == [P1]
    assert _listed(page, two) != before, "the point size goes back to 3 too, and the card lists it"
    page.click(f"{two} button:has-text('Accept')")
    page.wait_for_selector(two, state="detached")
    page.wait_for_selector(f".tile[data-tile-id='{P2}']")
    _wait(page, lambda: page.evaluate(IDX) == start + 2, "each is one step")
    page.click("#view-undo")
    page.wait_for_selector(f".tile[data-tile-id='{P2}']", state="detached")
    _wait(page, lambda: _size(page) == 9, "one Undo takes back the second alone")
    page.click("#view-undo")
    _wait(page, lambda: _size(page) == 3, "the next takes back the first")
    ctx.close()


def test_a_change_of_the_users_own_is_said_and_listed_too(server, browser):  # noqa: F811
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock, panels={**ONE, P3: plot(P3)})
    row = mock.propose(_doc({**BIGGER, P3: plot(P3)}), dataset=a)
    adds = mock.propose(_doc({P2: plot(P2)}), dataset=a, mode="add")
    card = _card(page, row)
    before = _listed(page, card)
    page.click(f".tile[data-tile-id='{P3}'] .tile-close")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    page.wait_for_function("([s, w]) => document.querySelector(s)?.textContent.includes(w)", arg=[card, MOVED], timeout=30000)
    _card(page, row)
    assert _listed(page, card) != before
    assert MOVED not in page.inner_text(_card(page, adds)), "added panels replace nothing"
    ctx.close()
