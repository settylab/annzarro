"""The user stops an agent while a proposal of it still opens, or the agent takes it back: it never comes on screen, not even for the moment until the page
would close it. A pause alone leaves a waiting proposal to the user, so one of an agent that is paused already opens as any other.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import re

import pytest

from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (the fixtures)
    CHANGED, FEWER, IDX, ONE, P1, P3, SETTLED, _card, _doc, _entry_written, _open, _own_filter, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.test_agents_saved_after_a_preview import FILTER_KNOWN, RESIZE, SIZE
from annzarro.tests.browser.test_agents_stuck_proposal import P4, ZS, _open_mine
from annzarro.tests.browser.test_agents_whose_view_stands import HANGS, Held
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import dataset_path, start_open_dataset

BAR = "#agents-preview-bar"
#: whether the proposal's plot, or its bar, was on the page at any moment from here on
SEEN = """([tile, bar]) => { window.__seen = []; const look = () => { for (const s of [`.tile[data-tile-id='${tile}']`, bar]) if (document.querySelector(s) && !window.__seen.includes(s)) window.__seen.push(s); };
    new MutationObserver(look).observe(document.body, { childList: true, subtree: true }); look(); }"""


def _press(page, *presses):
    if not page.query_selector("#agents-panel:not([hidden])"):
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
#: what the page shows once it has heard of the stop
HEARD = {
    "pause": (".agents-row button:has-text('Resume')", "attached"),
    "pause all": (".agents-foot button:has-text('Resume all agents')", "attached"),
    "revoke": (".agents-row", "detached"),
    "withdrawal": (".agents-proposal button:has-text('Accept')", "detached"),
    "lock": ("#agents-panel", "hidden"),
}


#: the first is asked where the change is worked out, before the opening; the second by the opening itself
WAITS = {"its filter": HANGS, "what of it applies": re.compile(r"/api/v1/data/subset\?(?=.*a\.zarr).*carry=1"), "its cells": HANGS}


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
    cells = Held(page, WAITS[hangs])
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: cells.routes, "the server is asked, and does not answer yet")
    page.evaluate(SEEN, [P3, BAR])
    return ctx, page, mock, row, cells, at


@pytest.mark.parametrize("stop", list(STOPS))
@pytest.mark.parametrize("hangs", list(WAITS))
def test_a_proposal_that_still_opens_never_comes_once_its_agent_is_stopped(server, browser, hangs, stop):  # noqa: F811
    ctx, page, mock, row, cells, at = _opening(server, browser, hangs)
    STOPS[stop](page, mock, row)
    selector, state = HEARD[stop]
    page.wait_for_selector(selector, state=state, timeout=30000)
    cells.let_go()
    expect_stays(lambda: page.evaluate("() => window.__seen.length") == 0, "the late answer shows nothing of the proposal", page=page, seconds=2.0)
    _wait(page, lambda: page.evaluate(SETTLED) and page.evaluate(IDX) == at and _tiles(page) == [P1], "the user's own view stands")
    if stop != "lock":
        page.wait_for_selector("text=closed before it opened", timeout=15000)
    ctx.close()


@pytest.mark.parametrize("stop", ["revoke", "lock"])
@pytest.mark.parametrize("hangs", list(WAITS))
def test_what_the_user_opens_meanwhile_opens_also_where_the_agent_is_stopped_before_it_does(server, browser, hangs, stop):  # noqa: F811
    """The switch waits for the proposal that opens; one that was given up on is waited for no longer than any other that is left."""
    b = server[2]
    ctx, page, mock, row, cells, _ = _opening(server, browser, hangs)
    start_open_dataset(page, b)
    page.wait_for_selector("text=A proposal is still opening", timeout=10000)
    STOPS[stop](page, mock, row)
    _wait(page, lambda: dataset_path(page) == b and page.evaluate(SETTLED), "what the user chose opens", timeout=30)
    cells.let_go()
    expect_stays(lambda: dataset_path(page) == b and P3 not in _tiles(page), "the late answer opens nothing over it", page=page, seconds=2.0)
    ctx.close()


#: the page's question for a store, or for the list of datasets, waits until ``window.goOn()``: from the press on a button on, or from now on
QUESTION_WAITS = """async ([part, button]) => { const real = window.fetch, gate = new Promise((open) => { window.goOn = open; }); let pressed = !button;
    (await import('/static/js/data-manager.js')).DataManager.clearCache('/api/v1/datasets');
    document.addEventListener('click', (e) => { if (button && e.target.closest(button)) pressed = true; }, { capture: true });
    window.fetch = async (...args) => { if (pressed && String(args[0]).includes(part)) { window.asked = true; await gate; } return real(...args); }; }"""


@pytest.mark.parametrize("stop", ["pause", "pause all", "revoke", "lock", "withdrawal", "its time"])
@pytest.mark.parametrize("waits, first", [("/api/v1/datasets", "the stop"), ("/api/v1/datasets", "the answer"), ("/fingerprint?", "the stop")], ids=["the list of datasets", "a list that comes first", "its store"])
def test_a_link_opens_also_where_the_proposal_before_it_is_stopped_while_it_waits(server, browser, waits, first, stop):  # noqa: F811
    """The proposal has its entry and its cells are read, so the page steps back from it by itself: that is no choice of the user's, and their link is not over for it."""
    a = server[1]
    ctx, page, mock, row, cells, _ = _opening(server, browser, "its cells")
    page.evaluate(QUESTION_WAITS, [waits, "#open-link-open"])
    _open_mine(page, "link", a)
    _wait(page, lambda: page.evaluate("() => !!window.asked") or page.query_selector("text=A proposal is still opening"), "the link waits", timeout=30)
    if first == "the answer":
        page.evaluate("() => window.goOn()")
    if stop != "its time":
        STOPS[stop](page, mock, row)
        selector, state = HEARD[stop]
        page.wait_for_selector(selector, state=state, timeout=30000)
        _wait(page, lambda: page.evaluate("() => !(history.state || {}).azPreview"), "the page has left the proposal's entry", timeout=30)
        cells.let_go()
    page.evaluate("() => window.goOn()")
    if stop == "its time":
        _wait(page, lambda: page.evaluate("() => !(history.state || {}).azPreview"), "the proposal was given up on", timeout=30)
        cells.let_go()
    _wait(page, lambda: P4 in _tiles(page) and page.evaluate(SETTLED), "the user's link opens", timeout=30)
    expect_stays(lambda: P4 in _tiles(page) and P3 not in _tiles(page) and page.evaluate("() => !(history.state || {}).azPreview"), "nothing of the proposal comes over it", page=page, seconds=2.0)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(SETTLED) and _tiles(page) == [P1] and page.evaluate(SIZE, P1) == 3 and page.evaluate("() => !(history.state || {}).azPreview"), "one Undo: the user's view", timeout=30)
    ctx.close()


@pytest.mark.parametrize("stop", ["pause", "lock"])
def test_a_link_opens_also_where_the_step_back_from_a_stopped_proposal_never_lands(server, browser, stop):  # noqa: F811
    """The link waits for that step, but not without end."""
    a = server[1]
    ctx, page, mock, row, cells, _ = _opening(server, browser, "its cells")
    page.evaluate("() => { history.go = (n) => { window.steppedBy = n; }; }")
    _open_mine(page, "link", a)
    page.wait_for_selector("text=A proposal is still opening", timeout=10000)
    STOPS[stop](page, mock, row)
    page.wait_for_selector(HEARD[stop][0], state=HEARD[stop][1], timeout=30000)
    page.wait_for_function("() => window.steppedBy === -1", timeout=30000)
    cells.let_go()
    _wait(page, lambda: P4 in _tiles(page) and page.evaluate(SETTLED), "the user's link opens", timeout=30)
    expect_stays(lambda: P4 in _tiles(page) and P3 not in _tiles(page), "nothing of the proposal comes over it", page=page, seconds=2.0)
    ctx.close()


@pytest.mark.parametrize("stop", ["pause", "lock"])
@pytest.mark.parametrize("how", ["panel set", "another dataset"])
def test_a_panel_set_or_a_switch_opens_also_where_the_proposal_before_it_is_stopped_while_it_waits(server, browser, how, stop):  # noqa: F811
    _, a, b = server
    ctx, page, mock, row, cells, _ = _opening(server, browser, "its cells")
    page.evaluate(QUESTION_WAITS, ["/api/v1/datasets", None])
    if how == "panel set":
        _open_mine(page, how, a)
    else:
        start_open_dataset(page, b)
    _wait(page, lambda: page.evaluate("() => !!window.asked") or page.query_selector("text=A proposal is still opening"), "it waits", timeout=30)
    STOPS[stop](page, mock, row)
    selector, state = HEARD[stop]
    page.wait_for_selector(selector, state=state, timeout=30000)
    cells.let_go()
    page.evaluate("() => window.goOn()")
    store, tile = (a, P4) if how == "panel set" else (b, P1)
    _wait(page, lambda: dataset_path(page) == store and tile in _tiles(page) and page.evaluate(SETTLED), "what the user chose opens", timeout=30)
    expect_stays(lambda: dataset_path(page) == store and tile in _tiles(page) and P3 not in _tiles(page), "nothing of the proposal comes over it", page=page, seconds=2.0)
    ctx.close()


#: the cells a link asks for itself
ITS_OWN = re.compile(r"/api/v1/data/subset\?(?=.*a\.zarr).*%22z%22")
#: what the user opens meanwhile, how the agent is stopped, when the list of datasets answers, and what becomes of it
OVER_A_VIEW_THAT_DOES_NOT_COME = [
    *[("link", stop, "late", "opens") for stop in ("none", "pause", "revoke", "withdrawal", "lock", "lock, late")],
    *[("link", stop, "in time", "opens") for stop in ("revoke", "withdrawal", "lock", "lock, late")],
    *[("link", stop, "in time", "fails") for stop in ("revoke", "lock", "lock, late")],
    *[(how, stop, "in time", "opens") for how in ("panel set", "another dataset") for stop in ("none", "withdrawal", "lock", "lock, late")]]


@pytest.mark.parametrize("how, stop, lists, comes", OVER_A_VIEW_THAT_DOES_NOT_COME)
def test_what_the_user_opens_over_a_view_that_does_not_come_back_is_not_ended_by_the_page(server, browser, how, stop, lists, comes):  # noqa: F811
    """
    The proposal is given up on, and the user's own cells do not come either. Where the list of datasets answers only once the link has gone on, the page's own step back
    opens its dataset then: that is no choice of the user's. A page that is locked, or hears that the proposal has ended, discards it by itself: not over what the user
    opens, and after it where that fails. "late": the press on Lock comes when what they opened goes on already.
    """
    _, a, b = server
    ctx, page, mock, row, cells, _ = _opening(server, browser, "its cells")
    if how == "link":
        page.evaluate(QUESTION_WAITS, ["/api/v1/datasets", "#open-link-open"])
    page.evaluate("""(bar) => { new MutationObserver(() => { if ((document.querySelector(bar) || {}).textContent?.includes('could not be loaded again')) window.stuck = true; })
        .observe(document.body, { childList: true, subtree: true, characterData: true }); }""", BAR)
    if how == "another dataset":
        start_open_dataset(page, b)
    else:
        _open_mine(page, how, a, **({"subset": ZS} if comes == "fails" else {}))      # cells of its own: they fail, the user's do not
    _wait(page, lambda: page.evaluate("() => !(history.state || {}).azPreview"), "the proposal's time is over", timeout=30)
    page.evaluate("() => { document.getElementById('notification-container').textContent = ''; }")
    if stop in STOPS:
        STOPS[stop](page, mock, row)
        page.wait_for_selector(HEARD[stop][0], state=HEARD[stop][1], timeout=30000)
    if how == "link" and lists == "in time":
        page.evaluate("() => window.goOn()")
    page.wait_for_function("() => window.stuck", timeout=30000)      # and that of their own view: what they chose goes on
    if stop == "lock, late":
        page.evaluate("() => { document.getElementById('notification-container').textContent = ''; }")
        STOPS["lock"](page, mock, row)
        page.wait_for_selector("#agents-panel", state="hidden", timeout=30000)
    if lists == "late":
        page.evaluate("() => window.goOn()")
    expect_stays(lambda: "not opened" not in page.inner_text("#notification-container"), "it is not ended while its cells are read", page=page, seconds=2.0)
    if comes == "fails":
        _wait(page, lambda: any("%22z%22" in route.request.url for route in cells.routes), "the link asks for its cells")
        page.route(ITS_OWN, lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "test"}'))
        cells.let_go(fail=True)
        page.unroute(WAITS["its cells"])
        page.wait_for_selector("text=Link not opened", timeout=30000)
        _wait(page, lambda: not page.query_selector(BAR) and _tiles(page) == [P1] and page.evaluate(SIZE, P1) == 3 and page.evaluate(SETTLED), "the user's own view, and no bar", timeout=60)
        expect_stays(lambda: _tiles(page) == [P1] and not page.query_selector(BAR), "nothing of the proposal is left", page=page, seconds=2.0)
        ctx.close()
        return
    cells.let_go()      # a link or a set without a filter of its own asks for the same cells
    store, tile = (b, P1) if how == "another dataset" else (a, P4)
    _wait(page, lambda: dataset_path(page) == store and tile in _tiles(page) and page.evaluate(SETTLED), "what the user chose opens", timeout=30)
    expect_stays(lambda: P3 not in _tiles(page) and not page.query_selector(BAR) and page.evaluate("() => !(history.state || {}).azPreview"), "nothing of the proposal is left", page=page, seconds=2.0)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(SETTLED) and dataset_path(page) == a and _tiles(page) == [P1] and page.evaluate(SIZE, P1) == 3, "one Undo: the user's view", timeout=30)
    ctx.close()


#: the server is asked what the other dataset can apply of the filter, and does not answer before `goOnThere`; the list of datasets waits for `goOn`
PLAN_WAITS = """async (path) => { const { DataManager } = await import('/static/js/data-manager.js'); const real = DataManager.getDatasetStructure;
    const gate = new Promise((open) => { window.goOnThere = open; });
    DataManager.getDatasetStructure = async (of, ...rest) => { if (of === path) { window.askedThere = true; await gate; } return real(of, ...rest); };
    DataManager.previewSubset = async (of, subset) => (of !== path ? { subset }
        : (await fetch('/api/v1/data/subset?' + new URLSearchParams({ dataset_path: of, subset: JSON.stringify(subset), carry: '1' }))).json()); }"""
#: the filter a switch carries, as if it had been applied by hand
KEEP_FILTER = "(where) => sessionStorage.setItem(`annzarro.subsetSize:${location.origin}|local`, JSON.stringify({ where }))"


@pytest.mark.parametrize("then", ["nothing", "Lock"])
def test_a_switch_that_asks_the_server_goes_on_where_the_pages_own_step_back_is_late(server, browser, then):  # noqa: F811
    """The user's view comes back under the proposal while the server is asked about the other dataset: that ends no switch (a Back of the user's does: test_users_act_wins.py)."""
    _, a, b = server
    ctx, page, mock, row, cells, _ = _opening(server, browser, "its cells")
    page.evaluate(KEEP_FILTER, ZS["where"])
    page.evaluate(PLAN_WAITS, b)
    start_open_dataset(page, b)
    page.wait_for_function("() => window.askedThere", timeout=30000)      # the limit is over, and the switch goes on
    if then == "Lock":
        STOPS["lock"](page, mock, row)
        page.wait_for_selector(HEARD["lock"][0], state=HEARD["lock"][1], timeout=30000)
    cells.let_go()
    expect_stays(lambda: dataset_path(page) == a and P3 not in _tiles(page), "no dataset opens while the server is asked", page=page, seconds=2.0)
    page.evaluate("() => window.goOnThere()")
    _wait(page, lambda: dataset_path(page) == b and page.evaluate(SETTLED), "the dataset of the user's last act", timeout=30)
    expect_stays(lambda: dataset_path(page) == b and P3 not in _tiles(page) and not page.query_selector(BAR), "and nothing of the proposal", page=page, seconds=2.0)
    ctx.close()


@pytest.mark.parametrize("does", ["Back", "Back, then Discard", "another dataset"])
def test_what_the_user_does_wins_over_a_link_also_where_the_pages_own_step_back_is_late(server, browser, does):  # noqa: F811
    """The user's Back takes the same way through the page as its own step out of the proposal."""
    _, a, b = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE)
    _entry_written(page)
    page.evaluate(RESIZE, P1)
    _wait(page, lambda: page.evaluate(IDX) == 1, "a view of theirs to go back from")
    card = _card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))
    page.evaluate(FILTER_KNOWN)
    cells = Held(page, WAITS["its cells"])
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: cells.routes, "the cells are read")
    page.evaluate(QUESTION_WAITS, ["/api/v1/datasets", "#open-link-open"])
    page.evaluate("(bar) => { new MutationObserver(() => { if (document.querySelector(bar)) window.stuck = true; }).observe(document.body, { childList: true, subtree: true }); }", BAR)
    _open_mine(page, "link", a)
    page.wait_for_function("() => window.asked && (history.state || {}).azIdx === 1", timeout=30000)
    page.wait_for_function("() => window.stuck", timeout=30000)
    if does != "another dataset":
        page.go_back()
        _wait(page, lambda: page.evaluate(IDX) == 0, "their step has landed")
        if "Discard" in does:
            page.click(f"{BAR} button:has-text('Discard')")
    else:
        start_open_dataset(page, b)
    page.evaluate("() => window.goOn()")
    cells.let_go()
    page.wait_for_selector("text=Link not opened", timeout=30000)
    _wait(page, lambda: page.evaluate(SETTLED) and (dataset_path(page) == b if does == "another dataset" else page.evaluate(SIZE, P1) == 3), "what they did last stands", timeout=30)
    expect_stays(lambda: P4 not in _tiles(page) and P3 not in _tiles(page) and not page.query_selector(BAR) and (does == "another dataset" or page.evaluate(SIZE, P1) == 3), "nothing comes over it", page=page, seconds=2.0)
    ctx.close()


#: the size a panel has in the view that the address holds
ADDRESS_SIZE = """async (id) => { const { parseDeepLinkLocation, decodeViewPayload } = await import('/static/js/utils/deeplink.js');
    const view = await decodeViewPayload(parseDeepLinkLocation(new URL(location.href)).payload); return view.layout.panelConfigs[id]?.pointSize ?? null; }"""


@pytest.mark.parametrize("steps", ["no step", "Back"])
@pytest.mark.parametrize("made", ["no change", "right before Preview", "while it opens"])
def test_every_view_of_the_users_keeps_its_place_where_a_proposal_is_left_for_a_link(server, browser, made, steps):  # noqa: F811
    """The proposal never came. A change made while it opened has no entry then: it gets one, behind the view it was made on and before the link's, and nothing is written over another."""
    a = server[1]
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE)
    _entry_written(page)
    page.evaluate(RESIZE, P1)
    _wait(page, lambda: page.evaluate(IDX) == 1 and page.evaluate(SETTLED), "two views of theirs")
    card = _card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))
    page.evaluate(FILTER_KNOWN)
    cells = Held(page, WAITS["its cells"])
    change = RESIZE.replace("4.21", "6.5")
    if made == "right before Preview":
        page.evaluate(change, P1)
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: cells.routes, "the cells are read")
    if made == "while it opens":
        page.evaluate(change, P1)
    sizes = [3, 4.21] if made == "no change" else [3, 4.21, 6.5]
    top = len(sizes) - 1
    page.evaluate(QUESTION_WAITS, ["/api/v1/datasets", "#open-link-open"])
    _open_mine(page, "link", a)
    page.wait_for_function("(at) => window.asked && !(history.state || {}).azPreview && (history.state || {}).azIdx === at", arg=top, timeout=30000)

    def stands(at, size, why):
        """Now, and some seconds later."""
        there = lambda: (page.evaluate(IDX), page.evaluate(SIZE, P1), page.evaluate(ADDRESS_SIZE, P1)) == (at, size, size)  # noqa: E731
        _wait(page, lambda: page.evaluate(SETTLED) and there(), why, timeout=30)
        expect_stays(there, "on screen and in the address, and no other view comes over it", page=page, seconds=2.5)

    if steps == "Back":
        page.go_back()
        _wait(page, lambda: page.evaluate(IDX) == top - 1, "their step has landed")
    page.evaluate("() => window.goOn()")
    cells.let_go()
    if steps == "Back":
        stands(top - 1, sizes[top - 1], "the view they went back to")
        page.go_forward()
    else:
        _wait(page, lambda: _tiles(page) == [P4] and page.evaluate(IDX) == top + 1 and page.evaluate(SETTLED), "the link, behind every view of theirs", timeout=30)
        page.click("#view-undo")
    for at in range(top, -1, -1):
        stands(at, sizes[at], "each view in its place")
        if at:
            page.go_back()
    page.go_forward()
    stands(1, 4.21, "Forward again")
    page.reload()
    _wait(page, lambda: page.evaluate("() => !!(window.sessionManager && window.PanelManager && window.PanelManager.isReady())") and page.evaluate(SIZE, P1) == 4.21, "and after a reload", timeout=60)
    ctx.close()


@pytest.mark.parametrize("last", ["the link", "the switch"])
def test_of_a_link_and_a_switch_that_wait_for_a_proposal_the_last_press_wins(server, browser, last):  # noqa: F811
    _, a, b = server
    ctx, page, mock, row, cells, _ = _opening(server, browser, "its cells")
    presses = [lambda: _open_mine(page, "link", a), lambda: start_open_dataset(page, b)]
    first, second = presses if last == "the switch" else reversed(presses)
    first()
    page.wait_for_selector("text=A proposal is still opening", timeout=10000)
    second()
    STOPS["pause"](page, mock, row)
    page.wait_for_selector(HEARD["pause"][0], state=HEARD["pause"][1], timeout=30000)
    cells.let_go()
    store, there = (a, True) if last == "the link" else (b, False)
    _wait(page, lambda: dataset_path(page) == store and (P4 in _tiles(page)) == there and page.evaluate(SETTLED), "what they pressed last opens", timeout=30)
    expect_stays(lambda: dataset_path(page) == store and (P4 in _tiles(page)) == there and P3 not in _tiles(page), "nothing comes over it", page=page, seconds=3.0)
    ctx.close()


def test_a_plot_the_user_closes_while_a_proposal_opens_stays_closed_as_they_had_it(server, browser):  # noqa: F811
    """It is their only one, and the proposal opens it in another size: after Discard its settings are theirs, on the page and in the entry it got."""
    ctx, page, mock, row, cells, at = _opening(server, browser, "its cells")
    page.evaluate("(s) => document.querySelector(s).click()", f".tile[data-tile-id='{P1}'] .tile-close")      # the page takes no mouse on the plots while a view loads; the keyboard reaches them
    _wait(page, lambda: _tiles(page) == [], "it is closed")
    cells.let_go()
    page.wait_for_selector(f"{BAR} button:has-text('Discard'):not([disabled])", timeout=60000)
    page.click(f"{BAR} button:has-text('Discard')")
    _wait(page, lambda: _tiles(page) == [] and page.evaluate(SETTLED) and page.evaluate(IDX) == at + 1, "their change stands, in its own entry")
    expect_stays(lambda: page.evaluate(SIZE, P1) == 3 and page.evaluate(IDX) == at + 1, "the closed plot has their size", page=page, seconds=2.0)
    page.evaluate("(id) => window.PanelManager.reopenClosedPanel(id)", P1)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SIZE, P1) == 3, "opened again as well")
    ctx.close()


@pytest.mark.parametrize("does", ["a change", "Back"])
def test_what_the_user_does_while_a_link_waits_after_a_preview_was_left_for_it(server, browser, does):  # noqa: F811
    """The preview is off the screen before the link asks for anything. From then on the view is theirs: a change has its own entry, and a Back ends the link, which is said."""
    a = server[1]
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE)
    _entry_written(page)
    page.evaluate(RESIZE, P1)
    _wait(page, lambda: page.evaluate(IDX) == 1, "a view of theirs to go back from")
    card = _card(page, mock.propose(_doc(CHANGED), dataset=a))
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector(f"{BAR} button:has-text('Keep'):not([disabled])", timeout=60000)
    page.evaluate(QUESTION_WAITS, ["/api/v1/datasets", "#open-link-open"])
    _open_mine(page, "link", a)
    page.wait_for_function("() => window.asked", timeout=30000)
    _wait(page, lambda: not page.query_selector(BAR) and _tiles(page) == [P1] and page.evaluate(SIZE, P1) == 4.21 and page.evaluate("() => !(history.state || {}).azPreview"), "their view is back while the link waits", timeout=30)
    if does == "Back":
        page.go_back()
        _wait(page, lambda: page.evaluate(SIZE, P1) == 3, "the view before")
        page.evaluate("() => window.goOn()")
        page.wait_for_selector("text=Link not opened", timeout=15000)
        expect_stays(lambda: P4 not in _tiles(page) and page.evaluate(SIZE, P1) == 3, "the link opens nothing over it", page=page, seconds=2.0)
    else:
        page.keyboard.press("Shift")      # an act of theirs: what changes without one just after a step is part of that step
        page.evaluate(RESIZE.replace("4.21", "5.43"), P1)
        page.evaluate("() => window.goOn()")
        _wait(page, lambda: P4 in _tiles(page) and page.evaluate(SETTLED), "the link opens", timeout=30)
        for wanted in (5.43, 4.21, 3):
            page.click("#view-undo")
            try:
                _wait(page, lambda: page.evaluate(SETTLED) and _tiles(page) == [P1] and page.evaluate(SIZE, P1) == wanted and page.evaluate("() => !(history.state || {}).azPreview"), f"one Undo more: {wanted}", timeout=30)  # noqa: B023
            except AssertionError as error:
                raise AssertionError(f"{error}; entry {page.evaluate(IDX)} of {page.evaluate('() => history.length')}, size {page.evaluate(SIZE, P1)}, tiles {_tiles(page)}, settled {page.evaluate(SETTLED)}") from error
    ctx.close()


def test_a_proposal_the_user_accepted_opens_also_where_its_agent_is_stopped_meanwhile(server, browser):  # noqa: F811
    a = server[1]
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE)
    row = mock.propose(_doc(CHANGED), dataset=a)
    card = _card(page, row)
    _entry_written(page)
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache('/api/v1/datasets')")
    listed = Held(page, re.compile(r"/api/v1/datasets(\?|$)"))
    page.click(f"{card} button:has-text('Accept')")
    _wait(page, lambda: listed.routes, "the page asks for the list of datasets, and has no answer yet")
    _press(page, ".agents-row button:has-text('Revoke')", ".agents-row .session-card-ask button:has-text('Revoke')")
    page.wait_for_selector(".agents-row", state="detached", timeout=30000)
    listed.let_go()
    _wait(page, lambda: P3 in _tiles(page), "what the user said yes to opens", timeout=30)
    ctx.close()


def _opens(page, mock, a, how):
    """What the user opens on the dataset on screen, while the page waits for the list of datasets; the panel it brings, and the list."""
    card = _card(page, mock.propose(_doc(CHANGED), dataset=a)) if how == "accepted" else None
    _entry_written(page)
    at = page.evaluate(IDX)
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache('/api/v1/datasets')")
    listed = Held(page, re.compile(r"/api/v1/datasets(\?|$)"))
    if card:
        page.click(f"{card} button:has-text('Accept')")
    else:
        _open_mine(page, how, a)
    _wait(page, lambda: listed.routes, "the page asks for the list of datasets, and has no answer yet")
    return P3 if card else P4, listed, at


@pytest.mark.parametrize("written", [False, True], ids=["just made", "with its entry"])
@pytest.mark.parametrize("how", ["accepted", "link", "panel set"])
def test_what_the_user_changes_while_what_they_opened_waits_is_one_undo_away(server, browser, how, written):  # noqa: F811
    """They asked for it, so it opens over their change; that has an entry of its own, and so has the view before it."""
    a = server[1]
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE)
    size = page.evaluate(SIZE, P1)
    brought, listed, at = _opens(page, mock, a, how)
    page.evaluate(RESIZE, P1)
    if written:
        _wait(page, lambda: page.evaluate(IDX) == at + 1, "their change has its entry")
    listed.let_go()
    _wait(page, lambda: brought in _tiles(page) and page.evaluate(SETTLED), "what the user asked for opens", timeout=30)
    for wanted in (4.21, size):
        page.click("#view-undo")
        _wait(page, lambda: page.evaluate(SETTLED) and _tiles(page) == [P1] and page.evaluate(SIZE, P1) == wanted, f"one Undo more: {wanted}", timeout=30)
    assert page.evaluate(IDX) == at
    page.click("#view-redo")
    _wait(page, lambda: page.evaluate(SETTLED) and _tiles(page) == [P1] and page.evaluate(SIZE, P1) == 4.21, "Redo: their change", timeout=30)
    page.click("#view-redo")
    _wait(page, lambda: page.evaluate(SETTLED) and brought in _tiles(page), "Redo again: what they opened", timeout=30)
    page.reload()
    page.wait_for_selector(f".tile[data-tile-id='{brought}']", timeout=60000)
    ctx.close()


@pytest.mark.parametrize("goes", ["Back", "another dataset"])
@pytest.mark.parametrize("how", ["accepted", "link"])
def test_where_the_user_goes_while_what_they_opened_waits_wins(server, browser, how, goes):  # noqa: F811
    _, a, b = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE)
    _entry_written(page)
    size = page.evaluate(SIZE, P1)
    page.evaluate(RESIZE, P1)
    _wait(page, lambda: page.evaluate(IDX) == 1, "the user's change is an entry")
    brought, listed, at = _opens(page, mock, a, how)
    if goes == "Back":
        page.go_back()
    else:
        start_open_dataset(page, b)
    store, size = (a, size) if goes == "Back" else (b, 4.21)
    _wait(page, lambda: page.evaluate(SETTLED) and dataset_path(page) == store and page.evaluate(SIZE, P1) == size, "where they went")
    listed.let_go()
    expect_stays(lambda: brought not in _tiles(page) and dataset_path(page) == store and page.evaluate(SIZE, P1) == size, "the late answer opens nothing over it", page=page, seconds=2.0)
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


@pytest.mark.parametrize("change", [False, True], ids=["no change", "a change while it opens"])
@pytest.mark.parametrize("leaves", ["Discard", "a link", "a link while it opens", "a switch while it opens"])
def test_a_proposal_that_is_left_keeps_the_part_of_the_kept_filter_that_this_dataset_lacks(server, browser, leaves, change):  # noqa: F811
    """It is for the user's other datasets. The page brings their view back by itself: that chooses no filter."""
    _, a, b = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE, subset=ZS)
    _entry_written(page)
    kept = [*ZS["where"], {"col": "in no dataset here", "op": "<", "value": 1}]
    page.evaluate(KEEP_FILTER, kept)
    stored = "() => JSON.parse(sessionStorage.getItem(`annzarro.subsetSize:${location.origin}|local`)).where"
    card = _card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))
    page.evaluate(FILTER_KNOWN)
    cells = Held(page, WAITS["its cells"])
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: cells.routes, "the cells are read")
    if change:
        page.evaluate(RESIZE.replace("4.21", "6.5"), P1)
    opens = "while" in leaves
    if not opens:
        cells.let_go()
        page.wait_for_selector(BAR, timeout=30000)
        _wait(page, lambda: P3 in _tiles(page), "the proposal is on screen")
    if leaves == "Discard":
        page.click(f"{BAR} button:has-text('Discard')")
        _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SIZE, P1) == (6.5 if change else 3) and page.evaluate(SETTLED), "the user's view", timeout=30)
    else:
        there = (lambda: dataset_path(page) == b) if "switch" in leaves else (lambda: P4 in _tiles(page))
        start_open_dataset(page, b) if "switch" in leaves else _open_mine(page, "link", a)
        if opens:
            _wait(page, lambda: page.evaluate("() => !(history.state || {}).azPreview"), "the proposal's time is over", timeout=30)
            cells.let_go()
        _wait(page, lambda: there() and page.evaluate(SETTLED), "what they opened", timeout=30)
    expect_stays(lambda: page.evaluate(stored) == kept, "the whole filter is kept", page=page, seconds=2.0)
    ctx.close()


@pytest.mark.parametrize("chosen", ["right before Preview", "by the link"])
def test_the_filter_kept_as_a_proposal_is_left_is_the_one_the_user_chose_last(server, browser, chosen):  # noqa: F811
    """The step out keeps no filter anew; what the user applied before it, and the link they open, do."""
    a = server[1]
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE)
    _entry_written(page)
    stored = "() => JSON.parse(sessionStorage.getItem(`annzarro.subsetSize:${location.origin}|local`)).where"
    in_x = [{"col": "A", "op": "in", "values": ["x"]}]
    before = [*in_x, {"col": "in no dataset here", "op": "<", "value": 1}]
    page.evaluate(KEEP_FILTER, before)
    if chosen == "right before Preview":
        _own_filter(page)
    last = page.evaluate(stored)
    assert (last != before) == (chosen == "right before Preview"), last
    card = _card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))
    page.evaluate(FILTER_KNOWN)
    cells = Held(page, WAITS["its cells"])
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: cells.routes, "the cells are read")
    by_link = chosen == "by the link"
    _open_mine(page, "link", a, **({"subset": {"n": None, "seed": 0, "where": ZS["where"]}} if by_link else {}))
    _wait(page, lambda: page.evaluate("() => !(history.state || {}).azPreview"), "the proposal's time is over", timeout=30)
    cells.let_go()
    _wait(page, lambda: P4 in _tiles(page) and page.evaluate(SETTLED), "the link's view", timeout=30)
    expect_stays(lambda: page.evaluate(stored) == (ZS["where"] if by_link else last), "the filter chosen last is kept", page=page, seconds=2.0)
    ctx.close()
