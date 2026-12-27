"""The step out of a proposal's preview, on a slow machine, takes longer than the page waits for it.

After a reload the page then opens the user's own view, and nothing it saves, shares, exports or uploads holds the undecided proposal. After
Discard the proposal is on screen with its bar until the step has landed, and is not the user's view meanwhile.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (`server` and `browser` are fixtures)
    CHANGED, IDX, ONE, OPENED, P1, P2, P3, SETTLED, STUCK, _card, _discard, _doc, _open, _open_in_uploads, _reloaded, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.test_what_will_change import plot
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import start_open_dataset, wait_for_open

#: the step out waits for the test
HELD_STEP = """const go = history.go.bind(history); history.go = (n) => { history.go = go; window.landTheStep = () => go(n); };"""
#: all that leaves the page as the user's view: the autosave and the last sessions, the set as saved and as a file, the address, the link, the plots an export finds
LEAVES = """async () => {
    const { SessionManager } = await import('/static/js/session-manager.js');
    const deep = await import('/static/js/utils/deeplink.js');
    const viewIn = async (href) => {
        const parts = href ? deep.parseDeepLinkLocation(new URL(href, location.href)) : null;
        return parts && parts.payload ? deep.decodeViewPayload(parts.payload) : null;
    };
    await SessionManager.saveToLocalStorage();
    const blobs = [];
    const make = URL.createObjectURL;
    URL.createObjectURL = (blob) => { blobs.push(blob); return make.call(URL, blob); };
    await SessionManager.downloadCurrentPanelSet('mine');
    URL.createObjectURL = make;
    return {
        stored: [{ ...localStorage }, { ...sessionStorage }],
        sessions: [SessionManager.autoRestoreCandidate(), SessionManager.lastSessions()],
        set: SessionManager.captureView(),
        file: await Promise.all(blobs.map((blob) => blob.text())),
        address: await viewIn(location.href),
        link: await viewIn(await window.annzarro.viewUrl()),
        plots: window.annzarroPlots(),
    };
}"""


def _holding(page):
    """What leaves the page with the proposal's panel in it, by name."""
    return [name for name, value in page.evaluate(LEAVES).items() if P3 in json.dumps(value)]


def _own_address(page):
    """Whether the entry on screen has the user's address: their panel alone is open, in the size they gave it."""
    view = page.evaluate(LEAVES)["address"]
    if not view:
        return False
    shown = json.dumps(view["layout"]["hierarchy"])      # a closed panel has settings and no place in the layout
    return [pid for pid in (P1, P2, P3) if pid in shown] == [P1] and view["layout"]["panelConfigs"][P1]["pointSize"] == 3


def _previewed(server, browser, autosaved=True, earlier=False):  # noqa: F811
    """A preview on screen, of a user whose own view was uploaded and, with `autosaved`, saved. `earlier`: they closed P2 first, one step."""
    _, a, b = server
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock, panels={**ONE, P2: plot(P2)} if earlier else ONE)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    if earlier:
        page.click(f".tile[data-tile-id='{P2}'] .tile-close")
        page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    if autosaved:
        page.evaluate("async () => { await window.sessionManager.saveToLocalStorage(); }")
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    return ctx, page, mock


def _land(page):
    at = page.evaluate(IDX)
    page.evaluate("() => window.landTheStep()")
    page.wait_for_function(f"(at) => ({IDX})() < at", arg=at)


def _reload_with_the_step_held(page, land_while_opening=False):
    before = page.evaluate("() => history.state.azPage")
    page.add_init_script(HELD_STEP)
    held, released = [], []
    if land_while_opening:
        page.route("**/api/v1/datasets*", lambda route: route.continue_() if released else held.append(route))
    page.evaluate("() => { window.beforeTheReload = true; }")
    page.reload()
    # the page has gone on without the step: it has written itself into the entry on screen, the preview's
    page.wait_for_function("(old) => !window.beforeTheReload && window.landTheStep && history.state.azPage !== old", arg=before, timeout=60000)
    if land_while_opening:
        _wait(page, lambda: held, "the page asks for the datasets")
        _land(page)
        released.append(True)
        for route in held:
            route.continue_()
    page.wait_for_function("() => window.annzarro && window.annzarro.ready", timeout=60000)
    page.evaluate(OPENED)


@pytest.mark.parametrize("change", [False, True], ids=["untouched", "changed"])
@pytest.mark.parametrize("lands", ["while the page opens", "once it is open", "never"])
def test_a_late_step_out_never_makes_the_proposal_the_users_view(server, browser, lands, change):  # noqa: F811
    ctx, page, mock = _previewed(server, browser)
    since = len(mock.views)
    _reload_with_the_step_held(page, lands == "while the page opens")
    assert P3 not in _tiles(page), "the page opened the undecided proposal"
    _wait(page, lambda: _tiles(page) == [P1], "the user's own view is on screen")
    assert _holding(page) == []
    if change:
        page.click(f".tile[data-tile-id='{P1}'] .tile-close")
        page.wait_for_selector(f".tile[data-tile-id='{P1}']", state="detached")
        assert _holding(page) == []
    if lands == "once it is open":
        _land(page)
    end = [] if change and lands != "once it is open" else [P1]      # the step shows the view before the change
    _wait(page, lambda: _tiles(page) == end, "the user's view stands")
    expect_stays(lambda: _tiles(page) == end and not _open_in_uploads(mock, P3, since), "the proposal is not the user's view", page=page, seconds=6.0)
    assert _holding(page) == []
    assert _own_address(page) or not end
    _reloaded(page)
    _wait(page, lambda: _tiles(page) == end, "a second reload opens the same view")
    assert _holding(page) == [] and not _open_in_uploads(mock, P3, since)
    assert _own_address(page) or not end
    ctx.close()


def test_without_an_autosave_the_page_opens_nothing_until_the_step_lands(server, browser):  # noqa: F811
    ctx, page, mock = _previewed(server, browser, autosaved=False)
    page.evaluate("() => localStorage.clear()")      # the autosave and the last sessions, which would be taken instead
    since = len(mock.views)
    _reload_with_the_step_held(page)
    assert _tiles(page) == [] and _holding(page) == []
    _land(page)
    _wait(page, lambda: _tiles(page) == [P1], "the view from before the preview")
    page.evaluate("() => history.forward()")      # the preview's entry is stepped out of, as after any reload
    expect_stays(lambda: P3 not in _tiles(page) and not _open_in_uploads(mock, P3, since), "the proposal does not come back", page=page, seconds=4.0)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(IDX) == 0, "the user's view is still there")
    assert _holding(page) == []
    ctx.close()


@pytest.mark.parametrize("lands", ["late", "never"])
def test_a_discard_whose_step_does_not_land_leaves_the_proposal_with_its_bar(server, browser, lands):  # noqa: F811
    ctx, page, mock = _previewed(server, browser)
    since = len(mock.views)
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_function("() => window.landTheStep")
    page.wait_for_selector(STUCK, timeout=20000)
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")      # a change of the user's makes it no more theirs
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", state="detached")
    expect_stays(lambda: page.evaluate(SETTLED) is False and page.query_selector(STUCK) and not _open_in_uploads(mock, P3, since),
                 "the proposal is not the user's view", page=page, seconds=6.0)
    assert "sessions" not in _holding(page)
    if lands == "late":
        page.evaluate("() => window.landTheStep()")
    else:
        _discard(page)
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the view before is back")
    _wait(page, lambda: _own_address(page), "the address is the user's")
    assert _holding(page) == [] and not _open_in_uploads(mock, P3, since)
    ctx.close()


@pytest.mark.parametrize("lands", ["at once", "later", "never"])
def test_discard_pressed_twice_on_a_slow_step_goes_back_one_view_only(server, browser, lands):  # noqa: F811
    """The step the first press asked for lands after the second press: both together must not pass the view before the preview."""
    ctx, page, mock = _previewed(server, browser, earlier=True)
    since = len(mock.views)
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_selector(STUCK, timeout=20000)
    _discard(page)
    if lands == "at once":
        page.evaluate("() => window.landTheStep()")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the view before the preview is back")
    if lands == "later":
        page.evaluate("() => window.landTheStep()")
    expect_stays(lambda: _tiles(page) == [P1] and not _open_in_uploads(mock, P3, since), "one view back, not two", page=page, seconds=6.0)
    _wait(page, lambda: page.evaluate(SETTLED) and _own_address(page), "the address is the user's")
    assert _holding(page) == []
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")      # Undo and Redo go on as ever
    _wait(page, lambda: _tiles(page) == [] and not _own_address(page), "the user's change is a step")
    page.click("#view-undo")
    _wait(page, lambda: _tiles(page) == [P1], "Undo returns the panel")
    page.click("#view-redo")
    _wait(page, lambda: _tiles(page) == [], "Redo reaches the user's change")
    ctx.close()


def test_a_switch_of_dataset_whose_step_back_does_not_land_leaves_the_proposal_behind(server, browser):  # noqa: F811
    _, _, b = server
    ctx, page, mock = _previewed(server, browser)
    since = len(mock.views)
    page.evaluate("() => { " + HELD_STEP + " }")
    start_open_dataset(page, b)
    wait_for_open(page, b)
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: P3 not in _tiles(page) and page.evaluate(SETTLED), "the user's panels on the other dataset")
    expect_stays(lambda: P3 not in _tiles(page) and not _open_in_uploads(mock, P3, since), "the proposal is not the user's view", page=page, seconds=6.0)
    assert _holding(page) == []
    ctx.close()


def test_what_leaves_the_page_holds_a_proposal_once_it_is_kept(server, browser):  # noqa: F811
    """The other tests look in the right places: Keep makes the proposal the user's, and each place has it."""
    ctx, page, _ = _previewed(server, browser)
    page.click("#agents-preview-bar button:has-text('Keep')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _wait(page, lambda: {"stored", "sessions", "set", "file", "address", "link", "plots"} == set(_holding(page)), "each place holds the kept view")
    ctx.close()
