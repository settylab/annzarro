"""The user accepts a proposal, and goes elsewhere while the server is still to say what the page needs to open it. What they chose last stands: the
late answer opens nothing over it, and the page says that the proposal was accepted and not opened. A level never waits for a filter: a proposal that
names cells always asks (annzarro/server/agent/levels.py).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import re

import pytest

from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (the fixtures)
    CHANGED, FEWER, IDX, ONE, P1, P3, SETTLED, _card, _doc, _entry_written, _open, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.test_agents_saved_after_a_preview import RESIZE, SIZE
from annzarro.tests.browser.test_agents_stuck_proposal import P4, _open_mine
from annzarro.tests.browser.test_agents_whose_view_stands import HANGS, Held
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import dataset_path, start_open_dataset

NOT_OPENED = "text=was accepted but not opened"
#: what the page asks before it opens a proposal: what of the filter the dataset takes, and where the store is
WAITS = {"its filter": (HANGS, {"subset": FEWER}), "its store": (re.compile(r"/fingerprint\?.*a\.zarr"), {})}


@pytest.mark.parametrize("goes", ["switch", "link", "panel set", "Back"])
@pytest.mark.parametrize("waits", list(WAITS))
def test_a_late_answer_opens_no_accepted_proposal_over_what_the_user_chose_since(server, browser, waits, goes):  # noqa: F811
    _, a, b = server
    pattern, extra = WAITS[waits]
    mock = _sharing(a)
    mock.grants[0]["datasets"] = [a, b]
    ctx, page = _open(browser, server, mock, ONE)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    _entry_written(page)
    page.evaluate(RESIZE, P1)
    _wait(page, lambda: page.evaluate(IDX) == 1, "the user's change is an entry")
    card = _card(page, mock.propose(_doc(CHANGED, **extra), dataset=a))
    answer = Held(page, pattern)
    page.click(f"{card} button:has-text('Accept')")
    _wait(page, lambda: answer.routes, "the server is asked, and does not answer yet")
    if goes == "Back":
        page.go_back()
    elif goes == "switch":
        start_open_dataset(page, b)
    else:
        _open_mine(page, goes, b)
    store, mine = (a if goes == "Back" else b), [P4 if goes in ("link", "panel set") else P1]
    stands = lambda: dataset_path(page) == store and _tiles(page) == mine and page.evaluate(SETTLED)  # noqa: E731
    _wait(page, stands, "what the user chose stands")
    if goes == "Back":
        _wait(page, lambda: page.evaluate(SIZE, P1) == 3, "the view before their change")
    at = page.evaluate(IDX)
    answer.let_go()
    expect_stays(lambda: dataset_path(page) == store and _tiles(page) == mine and page.evaluate(IDX) == at, "the late answer opens nothing over it", page=page, seconds=2.0)
    page.wait_for_selector(NOT_OPENED, timeout=15000)
    assert P3 not in str(page.evaluate("() => window.sessionManager.captureView()")), "nor is it among the closed panels"
    ctx.close()


@pytest.mark.parametrize("mode", ["replace", "add"])
def test_a_late_yes_of_the_server_opens_nothing_over_a_switch_that_is_still_loading(server, browser, mode):  # noqa: F811
    """What the user chose counts from the press on Accept: the dataset on screen is still the proposal's while the other one loads."""
    _, a, b = server
    mock = _sharing(a)
    mock.grants[0]["datasets"] = [a, b]
    ctx, page = _open(browser, server, mock, ONE)
    _entry_written(page)
    card = _card(page, mock.propose(_doc(CHANGED), dataset=a, mode=mode))
    yes = Held(page, re.compile(r"/proposals/[0-9a-f]+/accept"))
    page.click(f"{card} button:has-text('{'Add' if mode == 'add' else 'Accept'}')")
    _wait(page, lambda: yes.routes, "the server is asked, and does not answer yet")
    other = Held(page, re.compile(r"/api/v1/(?!agent).*b\.zarr"))
    start_open_dataset(page, b)
    _wait(page, lambda: other.routes, "the other dataset is loading")
    assert dataset_path(page) == a, "the case: the switch is asked for, and the proposal's dataset is still on screen"
    for route in yes.routes:
        route.fallback()
    expect_stays(lambda: P3 not in str(page.evaluate("() => window.sessionManager.captureView()")) and page.evaluate("(id) => !window.PanelManager.getPanel(id)", P3),
                 "nothing of the proposal comes, open or closed", page=page, seconds=2.0)
    page.wait_for_selector(NOT_OPENED, timeout=15000)
    other.let_go()
    _wait(page, lambda: dataset_path(page) == b and _tiles(page) == [P1] and page.evaluate(SETTLED), "what the user chose stands")
    assert P3 not in str(page.evaluate("() => window.sessionManager.captureView()")), "nor is it among the closed panels"
    ctx.close()
