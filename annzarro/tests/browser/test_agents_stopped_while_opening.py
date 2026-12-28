"""The user stops an agent while a proposal of it still opens, or the agent takes it back: it never comes on screen, not even for the moment until the page
would close it. A pause alone leaves a waiting proposal to the user, so one of an agent that is paused already opens as any other.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (the fixtures)
    CHANGED, FEWER, IDX, ONE, P1, P3, SETTLED, _card, _doc, _entry_written, _open, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.test_agents_saved_after_a_preview import FILTER_KNOWN
from annzarro.tests.browser.test_agents_whose_view_stands import HANGS, Held
from annzarro.tests.browser.waits import expect_stays

BAR = "#agents-preview-bar"
#: whether the proposal's plot, or its bar, was on the page at any moment from here on
SEEN = """([tile, bar]) => { window.__seen = []; const look = () => { for (const s of [`.tile[data-tile-id='${tile}']`, bar]) if (document.querySelector(s) && !window.__seen.includes(s)) window.__seen.push(s); };
    new MutationObserver(look).observe(document.body, { childList: true, subtree: true }); look(); }"""


def _press(page, *presses):
    page.click("#btn-agents")
    page.wait_for_selector("#agents-panel .agents-row", state="attached", timeout=30000)
    show_part(page, "Agents")
    for press in presses:
        page.click(press)


STOPS = {
    "pause": lambda page, mock, row: _press(page, ".agents-row button:has-text('Pause')"),
    "pause all": lambda page, mock, row: _press(page, ".agents-foot button:has-text('Pause all agents')"),
    "revoke": lambda page, mock, row: (_press(page, ".agents-row button:has-text('Revoke')", ".agents-row .session-card-ask button:has-text('Revoke')"), mock.end(row["id"], "withdrawn")),
    "withdrawal": lambda page, mock, row: mock.end(row["id"], "withdrawn", "The agent withdrew it."),
    "lock": lambda page, mock, row: _press(page, ".agents-panel-head button:has-text('Lock')"),
}


def _opening(server, browser, hangs, paused=False):
    a = server[1]
    mock = _sharing(a)
    mock.grants[0]["paused"] = paused
    ctx, page = _open(browser, server, mock, ONE)
    row = mock.propose(_doc(CHANGED, subset=FEWER), dataset=a)
    card = _card(page, row)
    _entry_written(page)
    at = page.evaluate(IDX)
    if hangs == "its cells":
        page.evaluate(FILTER_KNOWN)
    cells = Held(page, HANGS)
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: cells.routes, "the server is asked, and does not answer yet")
    page.evaluate(SEEN, [P3, BAR])
    return ctx, page, mock, row, cells, at


@pytest.mark.parametrize("stop", list(STOPS))
@pytest.mark.parametrize("hangs", ["its filter", "its cells"])
def test_a_proposal_that_still_opens_never_comes_once_its_agent_is_stopped(server, browser, hangs, stop):  # noqa: F811
    ctx, page, mock, row, cells, at = _opening(server, browser, hangs)
    STOPS[stop](page, mock, row)
    if stop == "lock":
        page.wait_for_selector("#agents-panel", state="hidden", timeout=15000)
    else:
        page.wait_for_selector("text=closed before it opened", timeout=30000)
    cells.let_go()
    _wait(page, lambda: page.evaluate(SETTLED) and page.evaluate(IDX) == at and _tiles(page) == [P1], "the user's own view stands")
    expect_stays(lambda: page.evaluate("() => window.__seen.length") == 0 and _tiles(page) == [P1], "the late answer shows nothing of the proposal", page=page, seconds=2.0)
    ctx.close()


def test_a_proposal_of_an_agent_that_was_paused_before_opens_as_any_other(server, browser):  # noqa: F811
    ctx, page, mock, row, cells, at = _opening(server, browser, "its cells", paused=True)
    asked = len(mock.requests)
    mock.bump()
    _wait(page, lambda: any(r["path"].startswith("state") for r in mock.requests[asked:]), "the page has looked again")
    cells.let_go()
    page.wait_for_selector(f"{BAR} button:has-text('Keep'):not([disabled])", timeout=60000)
    assert P3 in _tiles(page)
    ctx.close()
