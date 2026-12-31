"""A proposal on screen whose view before cannot be loaded, and what the user does then: change it, leave it, open a view of their own.

The proposal is never the user's view without its bar, not after a reload and not on a history entry, and what the user opens is theirs.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os
import re

import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (the fixtures)
    CELLS, CHANGED, CONFIGS, EVERYWHERE, FEWER, IDX, ONE, P1, P2, P3, SETTLED, STUCK, _card, _discard, _doc, _entry_written, _mock, _open, _refuse_cells, _results, _tiles, _wait,
    browser, server)
from annzarro.tests.browser.test_plot_options import _close_menu, _menu
from annzarro.tests.browser.test_what_will_change import link, plot, view_of
from annzarro.tests.browser.waits import card_stood, expect_stays
from annzarro.tests.ui_helpers import choose_in_browser, dataset_path, start_open_dataset, wait_for_open


ZS = {"n": None, "seed": 0, "where": [{"col": "A", "op": "in", "values": ["z"]}]}


@pytest.fixture(autouse=True)
def none_left_open(browser):  # noqa: F811
    """A row that falls leaves no page behind: in WebKit each holds some 1 GB."""
    yield
    for ctx in browser.contexts:
        ctx.close()


def _errors(page):
    """What the page reported as an error. WebKit reports two things that are none: sizes that changed once more while they were told, and a request
    to the page's own server that ended with the page. Those are left out, by their whole words, and printed with their number."""
    if page.context.browser.browser_type.name != "webkit":
        return page.seen_errors
    here = re.escape(re.match(r"https?:/(/[^/]+)/", page.url)[1])
    notice = re.compile(rf"ResizeObserver loop completed with undelivered notifications\.|(?:ttp:/)?{here}/\S* due to access control checks\.")      # the start of an address is cut off
    left = [error for error in page.seen_errors if not notice.fullmatch(error)]
    out = len(page.seen_errors) - len(left)
    if out != getattr(page, "left_out", 0):      # once for each number
        page.left_out = out
        print(f"left out: {out} of WebKit's notices")
    return left


def _without_the_users_cells(server, browser, *, later=False, left="Discard"):
    """A preview whose view before cannot be loaded, left by ``left`` (None: not yet). ``later``: the user's view is not the tab's first entry."""
    _, a, b = server
    mock = _mock(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock, panels={**ONE, P2: plot(P2)} if later else ONE, subset=ZS)
    page.seen_errors = []
    page.on("pageerror", lambda error: page.seen_errors.append(str(error)))
    if later:
        page.click(f".tile[data-tile-id='{P2}'] .tile-close")
        page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    mine = page.evaluate(CELLS)
    page.click(f"{_card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar button:has-text('Keep'):not([disabled])", timeout=60000)
    page.wait_for_function(f"(mine) => ({CELLS})() !== mine", arg=mine)
    _refuse_cells(page)
    if left:
        page.go_back() if left == "Back" else _discard(page)
        page.wait_for_selector(STUCK, timeout=20000)
        page.wait_for_function("() => !document.querySelector('#agents-preview-bar button').disabled")
    return ctx, page, mock, mine


def _is_mine(page, mine, why, at=None):
    """The user's own view, settled, with nothing of the proposal and no bar."""
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(CELLS) == mine and page.evaluate(SETTLED), why)
    assert not page.query_selector("#agents-preview-bar") and page.evaluate(CONFIGS)[P1]["pointSize"] == 3, why
    assert at is None or page.evaluate(IDX) == at, why


def _again(page):
    page.unroute("**/api/v1/data/subset*")
    page.evaluate("() => { window.beforeTheReload = true; }")
    page.reload()
    page.wait_for_function("() => !window.beforeTheReload && window.annzarro && window.annzarro.ready", timeout=60000)


#: the dataset and the view the address holds. Without `_closed`: some seconds after a step the page writes that mark on a panel that was closed already,
#: and names the closed panels before the open ones: compared as values, not as text
ADDRESS = """async () => { const deep = await import('/static/js/utils/deeplink.js'); const link = deep.parseDeepLinkLocation(new URL(location.href));
    return [link.datasetPath, JSON.parse(JSON.stringify(await deep.decodeViewPayload(link.payload), (key, value) => (key === '_closed' ? undefined : value)))]; }"""


def _close_p1(page):
    page.evaluate("(id) => document.querySelector(`.tile[data-tile-id='${id}'] .tile-close`).click()", P1)      # the notice lies over the button


def _nothing_of_it(page, why, seconds=3.0):
    expect_stays(lambda: P3 not in _tiles(page), why, page=page, seconds=seconds)


@pytest.mark.parametrize("left", [None, "Discard", "the server does not answer"])
def test_a_switch_of_dataset_leaves_the_proposal_behind_though_the_view_before_cannot_be_loaded(server, browser, left):
    _, a, b = server
    ctx, page, mock, mine = _without_the_users_cells(server, browser, left="Discard" if left == "Discard" else None)
    if left == "the server does not answer":
        mock.hold = True
        page.click("#agents-preview-bar button:has-text('Keep')")
        _wait(page, lambda: mock.held is not None, "the accept is sent")
    start_open_dataset(page, b)
    _wait(page, lambda: dataset_path(page) == b, "the switch goes on")
    wait_for_open(page, b)
    _wait(page, lambda: _tiles(page) == [P1] and not page.query_selector("#agents-preview-bar") and page.evaluate(SETTLED), "the user's own panels, on the new dataset")
    assert list(page.evaluate(CONFIGS)) == [P1] and page.evaluate(CONFIGS)[P1]["pointSize"] == 3
    page.wait_for_function("() => location.href.includes('b.zarr') && !(history.state || {}).azPreview", timeout=20000)
    assert page.evaluate(IDX) == 1, "one step from the user's own view"
    _again(page)
    _wait(page, lambda: dataset_path(page) == b and _tiles(page) == [P1] and page.evaluate(SETTLED), "the same after a reload")
    page.go_back()
    _wait(page, lambda: dataset_path(page) == a, "Back returns to the dataset before")
    _is_mine(page, mine, "with the user's own view", at=0)
    page.go_forward()
    _nothing_of_it(page, "Forward shows nothing of the proposal")
    assert not _errors(page)
    ctx.close()


@pytest.mark.parametrize("why", ["not there", "not readable"])
def test_a_switch_that_fails_never_leaves_the_proposal_without_its_bar(server, browser, why):
    _, a, b = server
    ctx, page, _, mine = _without_the_users_cells(server, browser)
    page.evaluate("() => { document.getElementById('notification-container').textContent = ''; }")
    asked = []
    refuse = re.compile(r"/api/v1/data/(cells|names)\?.*b\.zarr")
    page.route(refuse, lambda route: (asked.append(1), route.fulfill(status=500, content_type="application/json", body='{"error": "test"}')))
    page.evaluate("(path) => { window.switched = 0; window.annzarro.openDataset(path).finally(() => { window.switched = 1; }); }",
                  b if why == "not readable" else os.path.join(os.path.dirname(b), "none.zarr"))
    page.wait_for_function("() => window.switched", timeout=30000)
    expect_stays(lambda: P3 not in _tiles(page) or page.query_selector(STUCK) is not None, "never the proposal without its bar", page=page, seconds=4.0)
    assert asked or why == "not there", "the case: the dataset was found and could not be read"
    page.unroute(refuse)
    page.unroute("**/api/v1/data/subset*")
    if why == "not there":      # their own layout is shown without data, so the proposal is over; it opens on the dataset they choose
        assert _tiles(page) == [P1] and not page.query_selector("#agents-preview-bar")
        start_open_dataset(page, a)
        _wait(page, lambda: dataset_path(page) == a and _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's own panels on the dataset before")
        assert page.evaluate(CONFIGS)[P1]["pointSize"] == 3 and P3 not in page.evaluate(CONFIGS)
        assert P3 not in "".join(page.evaluate(EVERYWHERE).values())
    else:
        _discard(page)
        _is_mine(page, mine, "Discard still brings the user's view")
    ctx.close()


@pytest.mark.parametrize("way", ["Undo", "Back"])
def test_from_a_layout_without_data_the_step_back_brings_the_users_view(server, browser, way):  # noqa: F811
    """After a switch to a dataset that is not there no bar offers Discard any more: the way back is a step, and it never shows the proposal."""
    _, a, b = server
    ctx, page, _, mine = _without_the_users_cells(server, browser)
    page.evaluate("(path) => { window.switched = 0; window.annzarro.openDataset(path).finally(() => { window.switched = 1; }); }",
                  os.path.join(os.path.dirname(b), "none.zarr"))
    page.wait_for_function("() => window.switched", timeout=30000)
    _wait(page, lambda: _tiles(page) == [P1] and not page.query_selector("#agents-preview-bar"), "the user's layout without data")
    page.unroute("**/api/v1/data/subset*")
    page.click("#view-undo") if way == "Undo" else page.go_back()
    _is_mine(page, mine, "the user's own view", at=0)
    assert dataset_path(page) == a
    _nothing_of_it(page, "nothing of the proposal", seconds=2.0)
    ctx.close()


def _other_cells(page):
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    page.unroute("**/api/v1/data/subset*")
    page.uncheck("#subset-enabled")
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.click("#subset-apply")


def _other_font(page):
    _menu(page, P1, "text")
    page.evaluate("""(id) => { const e = document.getElementById(`font-size-${id}`); e.value = '19';
        for (const type of ['input', 'change']) e.dispatchEvent(new Event(type, { bubbles: true })); }""", P1)
    _close_menu(page, P1)


#: what the user does while the bar says that their own view could not be shown again
MEANWHILE = {
    "nothing": lambda page: None,
    "a panel closed": _close_p1,
    "a setting": _other_font,
    "a tile split": lambda page: page.evaluate("(id) => document.querySelector(`.tile[data-tile-id='${id}'] .tile-split-h`).click()", P1),
    "other cells": _other_cells,
}


@pytest.mark.parametrize("then", ["reload", "Discard", "Undo", "Back"])
@pytest.mark.parametrize("act, later", [*((act, False) for act in MEANWHILE), ("a panel closed", True)], ids=[*MEANWHILE, "a panel closed, on a later entry"])
def test_what_the_user_does_with_a_stuck_proposal_stays_the_proposals(server, browser, act, later, then):
    ctx, page, mock, mine = _without_the_users_cells(server, browser, later=later)
    at, before = int(later), page.evaluate(ADDRESS)
    MEANWHILE[act](page)
    if act != "nothing":
        page.wait_for_function(f"() => ({IDX})() > {at}", timeout=20000)      # an entry of its own: the user's is not written over
        assert page.evaluate("() => !!history.state.azPreview"), "marked as the proposal's"
    expect_stays(lambda: P3 in _tiles(page) and page.query_selector(STUCK), "the case: the proposal stays, with its bar, until the user leaves it", page=page, seconds=1.5)
    assert page.evaluate("async () => (await (await import('/static/js/session-manager.js')).SessionManager.saveToLocalStorage()).status") == "skipped"
    if then == "reload":
        _again(page)
    else:
        page.unroute("**/api/v1/data/subset*")
        page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")
        if then == "Discard" or act == "nothing":          # with nothing done, Undo and Back leave the user's own entry, as they do without a proposal
            _discard(page)
        elif then == "Undo":
            page.click("#view-undo")
        else:
            page.go_back()
    _is_mine(page, mine, f"{act}, {then}", at=at)
    assert page.evaluate(ADDRESS) == before, "the user's own entry is as it was"
    page.go_forward()
    _nothing_of_it(page, f"{act}, {then}: Forward shows nothing of the proposal")
    _is_mine(page, mine, "stepped back out", at=at)
    assert page.evaluate(ADDRESS) == before, "nor is it changed by what the page writes some seconds later"
    _close_p1(page)          # from here the address follows the user again
    page.wait_for_function(f"() => ({IDX})() === {at + 1} && !history.state.azPreview", timeout=20000)
    page.go_back()
    _is_mine(page, mine, "Back", at=at)
    page.go_forward()
    _wait(page, lambda: _tiles(page) == [] and page.evaluate(IDX) == at + 1, "Forward reaches what the user did afterwards")
    assert not _errors(page)
    ctx.close()


@pytest.mark.parametrize("press", ["the button", "the key"])
def test_undo_leaves_a_proposal_whose_view_before_did_not_load(server, browser, press):
    """The step out has landed, only its view did not come: Undo works at once, and what the user changes then is saved."""
    ctx, page, mock, mine = _without_the_users_cells(server, browser)
    _close_p1(page)
    page.wait_for_function(f"() => ({IDX})() > 0", timeout=20000)
    page.unroute("**/api/v1/data/subset*")
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")
    page.wait_for_function("() => document.getElementById('view-undo').getAttribute('aria-disabled') === 'false'", timeout=20000)
    if press == "the button":
        page.click("#view-undo")
    else:
        page.keyboard.press("Control+z")
    _is_mine(page, mine, "Undo brings the user's view", at=0)
    _other_font(page)
    _wait(page, lambda: page.evaluate(ADDRESS)[1]["layout"]["panelConfigs"][P1].get("fontSize") == 19, "their change is in the address")
    saved = "() => Object.keys(localStorage).filter((k) => k.startsWith('annzarro_autosave')).some((k) => /19/.test(localStorage.getItem(k)) && /\"fontSize\":19/.test(localStorage.getItem(k)))"
    page.wait_for_function(saved, timeout=40000)
    ctx.close()


def test_the_retry_of_a_back_that_failed_works_after_a_discard_that_failed(server, browser):
    ctx, page, _, mine = _without_the_users_cells(server, browser, left="Back")
    page.wait_for_selector("#notification-container button:has-text('Retry')")
    with page.expect_response("**/api/v1/data/subset*"):
        _discard(page)
    page.wait_for_selector(STUCK, timeout=20000)
    page.unroute("**/api/v1/data/subset*")
    page.click("#notification-container button:has-text('Retry')")
    expect_stays(lambda: not _errors(page), "the button opens the view that failed", page=page, seconds=3.0)
    ctx.close()


# ------------------------------------------------------------------- a view of the user's own, opened during a preview

P4, P5 = "cell-plot-P4", "cell-plot-P5"
NAMES = re.compile(r"/api/v1/data/(cells|names)\?.*b\.zarr")


def _open_mine(page, how, store, panel=P4, **extra):
    """Open a link, or load a panel set, of the user's; returns at once."""
    if how == "link":
        page.evaluate("() => { document.getElementById('notification-container').textContent = ''; document.querySelector('#btn-open-link').click(); }")
        page.wait_for_selector("#open-link-field", state="visible", timeout=10000)
        page.fill("#open-link-field", link(page.url.split("/?")[0], store, {panel: plot(panel)}, **extra))
        page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=30000)
        page.evaluate("() => document.querySelector('#open-link-open').click()")
        page.wait_for_selector("#open-link-modal.show", state="detached")
    else:
        page.evaluate("(d) => { window.annzarroHeadless.open(d); }", {"name": "my set", "dataset": store, "view": view_of({panel: plot(panel)}, **extra)})


def _stands(page, store, tiles, why):
    """The user's view on ``store``, settled, theirs everywhere the page keeps it."""
    _wait(page, lambda: dataset_path(page) == store and _tiles(page) == tiles and page.evaluate(SETTLED), why)
    assert not page.query_selector("#agents-preview-bar"), why
    configs = page.evaluate(CONFIGS)
    assert P3 not in configs and configs.get(P1, {}).get("pointSize", 3) == 3, "nothing of the proposal, not among the closed panels either"
    assert not page.evaluate("() => !!history.state.azPreview"), why
    assert P3 not in "".join(page.evaluate(EVERYWHERE).values()), why


@pytest.mark.parametrize("left", ["ordinary", None, "Discard"], ids=["ordinary preview", "view before not loadable", "after a failed Discard"])
@pytest.mark.parametrize("where", ["same dataset", "another dataset"])
@pytest.mark.parametrize("how", ["link", "panel set"])
def test_a_view_the_user_opens_during_a_preview_is_theirs(server, browser, how, where, left):
    _, a, b = server
    store = b if where == "another dataset" else a
    ctx, page, _, mine = _without_the_users_cells(server, browser, left="Discard" if left == "Discard" else None)
    if left == "ordinary":
        page.unroute("**/api/v1/data/subset*")
    _open_mine(page, how, store)
    _stands(page, store, [P4], "it opens")
    assert page.evaluate(IDX) == 1, "one step from the user's own view"
    _entry_written(page)
    page.evaluate("(id) => document.querySelector(`.tile[data-tile-id='${id}'] .tile-close`).click()", P4)
    page.wait_for_function(f"() => ({IDX})() === 2", timeout=20000)
    page.go_back()
    _stands(page, store, [P4], "Back over what was done on it")
    _again(page)
    _stands(page, store, [P4], "the same after a reload")
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")
    page.go_back()
    _wait(page, lambda: dataset_path(page) == a, "Back returns to the dataset before")
    _is_mine(page, mine, "the user's own entry is as it was", at=0)
    page.go_forward()
    _stands(page, store, [P4], "Forward reaches it again")
    assert not _errors(page)
    ctx.close()


@pytest.mark.parametrize("how", ["link", "panel set"])
def test_a_view_that_does_not_open_during_a_preview_leaves_the_users_own(server, browser, how):
    """As after a switch: the preview is over, the agent reads that it was discarded, and the card offers it again."""
    _, a, b = server
    ctx, page, mock, mine = _without_the_users_cells(server, browser, left=None)
    page.unroute("**/api/v1/data/subset*")
    page.route(NAMES, lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "test"}'))
    _open_mine(page, how, b)
    page.wait_for_function("() => /not opened/i.test(document.getElementById('notification-container').textContent)", timeout=30000)
    _is_mine(page, mine, "the user's own view, whole", at=0)
    assert dataset_path(page) == a
    _wait(page, lambda: _results(mock)[-1:] == ["discarded"], "the agent reads what it reads after a switch")
    row = mock.proposals[-1]
    assert row["status"] == "pending"
    page.evaluate("() => { document.getElementById('notification-container').textContent = ''; }")
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    ctx.close()


@pytest.mark.parametrize("where", ["same dataset", "another dataset"])
@pytest.mark.parametrize("how", ["link", "panel set"])
def test_a_view_that_does_not_open_over_a_stuck_proposal_leaves_it_its_bar(server, browser, how, where):
    _, a, b = server
    ctx, page, _, mine = _without_the_users_cells(server, browser)
    before = page.evaluate(ADDRESS)
    page.evaluate("() => { document.getElementById('notification-container').textContent = ''; }")
    page.route(NAMES, lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "test"}'))
    _open_mine(page, how, b if where == "another dataset" else a, subset={"n": None, "seed": 0, "where": [{"col": "A", "op": "in", "values": ["x"]}]})
    page.wait_for_function("() => /not opened/i.test(document.getElementById('notification-container').textContent)", timeout=30000)
    page.wait_for_selector(STUCK)
    page.wait_for_function(f"() => ({IDX})() === 0", timeout=20000)
    expect_stays(lambda: P3 in _tiles(page) and page.query_selector(STUCK) is not None, "the proposal is still there and so is its bar", page=page, seconds=3.0)
    assert page.evaluate(ADDRESS) == before, "the user's own entry"
    page.unroute(NAMES)
    page.unroute("**/api/v1/data/subset*")
    _discard(page)
    _is_mine(page, mine, "Discard still brings the user's view", at=0)
    ctx.close()


@pytest.mark.parametrize("where", ["same dataset", "another dataset"])
@pytest.mark.parametrize("how", ["link", "panel set"])
def test_the_retry_of_a_view_that_did_not_open_over_a_stuck_proposal_opens_it_as_the_users(server, browser, how, where):
    _, a, b = server
    store = b if where == "another dataset" else a
    ctx, page, _, _ = _without_the_users_cells(server, browser)
    page.evaluate("() => { document.getElementById('notification-container').textContent = ''; }")
    page.route("**/api/v1/data/subset*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "test"}'))
    _open_mine(page, how, store, subset={"n": None, "seed": 0, "where": [{"col": "A", "op": "in", "values": ["x"]}]})
    retry = "#notification-container button:has-text('Retry')"
    page.wait_for_selector(retry, timeout=30000)
    page.wait_for_selector(STUCK)
    page.wait_for_function(f"() => ({IDX})() === 0", timeout=20000)
    page.unroute("**/api/v1/data/subset*")          # the server is well again
    page.click(retry)
    _stands(page, store, [P4], "it opens")
    _again(page)
    _stands(page, store, [P4], "the same after a reload")
    page.go_back()
    page.wait_for_function(f"() => ({IDX})() === 0", timeout=20000)
    page.go_forward()
    _stands(page, store, [P4], "Forward reaches it again")
    assert not _errors(page)
    ctx.close()


@pytest.mark.parametrize("how", ["link", "panel set"])
def test_a_retry_pressed_during_a_later_preview_opens_the_users_view_as_theirs(server, browser, how):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock, subset=ZS)
    mine = page.evaluate(CELLS)
    page.click("#btn-agents")          # before the notice lies over the button
    page.wait_for_selector("#agents-panel:not([hidden])")
    _refuse_cells(page)
    _open_mine(page, how, a, subset={"n": None, "seed": 0, "where": [{"col": "A", "op": "in", "values": ["x"]}]})
    retry = "#notification-container button:has-text('Retry')"
    page.wait_for_selector(retry, timeout=30000)
    page.wait_for_function(f"() => ({IDX})() === 0", timeout=20000)
    page.unroute("**/api/v1/data/subset*")
    row = mock.propose(_doc(CHANGED), dataset=a)
    card = _card(page, row)
    card_stood(page)
    page.evaluate("(s) => [...document.querySelectorAll(s + ' button')].find((b) => b.textContent.trim() === 'Preview').click()", card)
    page.wait_for_selector("#agents-preview-bar button:has-text('Keep'):not([disabled])", timeout=60000)
    page.click(retry)
    _stands(page, a, [P4], "it opens")
    _wait(page, lambda: _results(mock)[-1:] == ["discarded"], "the proposal ends as after a switch")
    assert row["status"] == "pending", "and can be previewed again"
    _again(page)
    _stands(page, a, [P4], "the same after a reload")
    page.go_back()
    _is_mine(page, mine, "Back brings the user's own view", at=0)
    page.go_forward()
    _stands(page, a, [P4], "Forward reaches it again")
    ctx.close()


@pytest.mark.parametrize("then", ["Back", "a second link"])
def test_while_a_view_opens_slowly_the_users_own_is_on_screen_and_they_can_go_on(server, browser, then):
    _, a, b = server
    ctx, page, _, mine = _without_the_users_cells(server, browser, left=None)
    page.unroute("**/api/v1/data/subset*")
    held = []
    page.route(NAMES, lambda route: held.append(route))
    _open_mine(page, "link", b)
    _wait(page, lambda: held, "the other dataset is being read")
    expect_stays(lambda: _tiles(page) == [P1] and not page.query_selector("#agents-preview-bar"), "meanwhile: the user's own view, nothing of the proposal", page=page, seconds=2.0)
    if then == "Back":
        page.go_back()
    else:
        _open_mine(page, "link", a, P5)
    check = (lambda: _is_mine(page, mine, "Back ends the open", at=0)) if then == "Back" else (lambda: _stands(page, a, [P5], "the second link opens"))
    check()
    page.unroute(NAMES)
    for route in held:
        try:
            route.continue_()
        except Exception:  # noqa: BLE001  (the page gave the request up)
            pass
    expect_stays(lambda: _tiles(page) == ([P1] if then == "Back" else [P5]), "the first link does not come late", page=page, seconds=3.0)
    check()
    assert not _errors(page)
    ctx.close()


@pytest.mark.parametrize("way", ["the dataset browser", "a link in the address bar"])
def test_the_other_ways_to_open_something_over_a_stuck_proposal(server, browser, way):
    root, a, b = server
    ctx, page, _, _ = _without_the_users_cells(server, browser)
    if way == "the dataset browser":
        page.evaluate("() => { document.getElementById('notification-container').textContent = ''; }")
        choose_in_browser(page, "b.zarr")
    else:
        page.evaluate("(url) => { window.location.href = url; }", link(root, a, {P4: plot(P4)}))
        page.wait_for_selector(f".tile[data-tile-id='{P4}']", timeout=60000)
    store, tiles = (b, [P1]) if way == "the dataset browser" else (a, [P4])
    _stands(page, store, tiles, "it opens")
    _again(page)
    _stands(page, store, tiles, "the same after a reload")
    page.go_back()
    expect_stays(lambda: P3 not in _tiles(page), "Back shows nothing of the proposal", page=page, seconds=4.0)
    ctx.close()


def test_forward_onto_the_discarded_entry_leaves_a_stuck_proposal_its_bar(server, browser):
    """The page steps back out of that entry, onto the user's own, with the proposal still on screen: it is not taken for their view."""
    ctx, page, _, mine = _without_the_users_cells(server, browser)
    before = page.evaluate(ADDRESS)
    page.evaluate("() => { window.landed = 0; window.addEventListener('popstate', () => { window.landed += 1; }); }")
    page.go_forward()
    page.wait_for_function("() => window.landed > 0", timeout=20000)      # heard once: the landing on the discarded entry is kept from it
    expect_stays(lambda: page.evaluate("(id) => !document.querySelector(`.tile[data-tile-id='${id}']`) || !!document.querySelector('#agents-preview-bar')", P3),
                 "nothing of the proposal without its bar", page=page, seconds=4.0)
    assert page.evaluate(IDX) == 0 and page.evaluate(ADDRESS) == before and not page.evaluate("() => !!history.state.azPreview"), "the user's own entry is as it was"
    _wait(page, lambda: P3 in _tiles(page) and page.query_selector(STUCK), "the case: the proposal is still on screen, with its bar")
    assert page.evaluate("async () => (await (await import('/static/js/session-manager.js')).SessionManager.saveToLocalStorage()).status") == "skipped"
    page.unroute("**/api/v1/data/subset*")
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")
    _discard(page)
    _is_mine(page, mine, "Discard brings the user's view", at=0)
    ctx.close()


def test_an_error_of_the_page_itself_is_counted(server, browser):  # noqa: F811
    ctx, page, _, _ = _without_the_users_cells(server, browser, left=None)
    page.evaluate("() => { setTimeout(() => { throw new Error('thrown by the test'); }); }")
    _wait(page, lambda: any("thrown by the test" in error for error in page.seen_errors), "the page reports it")
    assert len(_errors(page)) == 1 and "thrown by the test" in _errors(page)[0]
    ctx.close()
