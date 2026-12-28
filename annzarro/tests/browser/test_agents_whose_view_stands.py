"""A proposal that is being left is the user's view again only once a view of theirs stands: not when the view on its way was overtaken by another.

Both views wait for the server here, so that the order is the test's: the proposal shows other cells than the user's view, and the answers are held.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json
import re

import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_a_write_that_waited import _apply_other_cells
from annzarro.tests.browser.test_agents_late_step_out import HELD_STEP, _numbers, _resize, _saved_by_itself
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (the fixtures)
    CHANGED, CONFIGS, EVERYWHERE, FEWER, IDX, P1, P3, SETTLED, STUCK, _card, _discard, _doc, _entry_written, _open, _refuse_cells, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.test_agents_stuck_proposal import ADDRESS, P4, ZS, _again, _open_mine, _stands
from annzarro.tests.browser.test_other_cells_while_a_view_opens import HOLD_ROWS
from annzarro.tests.browser.test_what_will_change import plot, view_of
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import dataset_path, start_open_dataset

BAR = "#agents-preview-bar"
MARK = "() => !!(history.state || {}).azPreview"
WHOSE = "async () => (await import('/static/js/app/preview-entry.js')).onUndecidedPreview()"
KINDS = {"a plot added": CHANGED, "only a size": {P1: plot(P1, pointSize=9.37, autoPointSize=False)}}
CELLS_OF = "**/api/v1/data/subset*"
OF_B = re.compile(r"/api/v1/data/(cells|names)\?.*b\.zarr")
DRAWN = re.compile(r"/api/v1/data/(obs|obsm|X)\b")
OTHER = {"n": None, "seed": 0, "where": [{"col": "grp", "op": ">", "value": 10}]}

#: counts the moments in which the proposal is on screen and the page takes it for the user's view
WATCH = """async ([p1, p3]) => {
    const entry = await import('/static/js/app/preview-entry.js');
    const open = (id) => document.querySelector(`.tile-container .tile[data-tile-id='${id}']`);
    window.__seen = 0;
    window.__free = 0;
    setInterval(() => {
        const size = open(p1) && (window.sessionManager.captureView().layout.panelConfigs[p1] || {}).pointSize;
        if (!open(p3) && !(size >= 9)) return;
        window.__seen += 1;
        if (!entry.onUndecidedPreview()) window.__free += 1;
    }, 10);
}"""


class Held:
    """The requests of ``pattern`` wait until ``let_go``, which answers them, or has them fail."""

    def __init__(self, page, pattern):
        self.page, self.pattern, self.routes = page, pattern, []
        page.route(pattern, lambda route: self.routes.append(route))

    def let_go(self, fail=False):
        self.page.unroute(self.pattern)
        refuse = {"status": 500, "content_type": "application/json", "body": '{"error": "test"}'}
        if fail:
            self.page.route(self.pattern, lambda route: route.fulfill(**refuse))
        for route in self.routes:
            try:
                route.fulfill(**refuse) if fail else route.continue_()
            except Exception:  # noqa: BLE001  (the page gave the request up)
                pass


def _forget_answers(page):
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")


def _preview(server, browser, kind, wait=True, cells=FEWER):  # noqa: F811
    _, a, b = server
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock, subset=ZS)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    page.evaluate("async () => { await window.sessionManager.saveToLocalStorage(); }")
    row = mock.propose(_doc(KINDS[kind], subset=cells), dataset=a)
    if wait:
        page.click(f"{_card(page, row)} button:has-text('Preview')")
        page.wait_for_selector(f"{BAR} button:has-text('Keep'):not([disabled])", timeout=60000)
        page.evaluate(WATCH, [P1, P3])
        _forget_answers(page)
    return ctx, page, mock, row


def _discarded_twice(server, browser, kind):  # noqa: F811
    """The second Discard's view waits for its cells; the first one's step lands meanwhile, and its view waits as well."""
    ctx, page, mock, _ = _preview(server, browser, kind)
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_selector(STUCK, timeout=20000)
    cells = Held(page, CELLS_OF)
    _discard(page)
    _wait(page, lambda: cells.routes, "the view before asks for its cells")
    page.evaluate("() => window.landTheStep()")
    _wait(page, lambda: page.evaluate(IDX) == 0, "the step has landed; its view waits for the same answer")
    return ctx, page, mock, cells


def _left_and_overtaken(server, browser, kind, how, store, **given):  # noqa: F811
    """Discard's step has landed and its view waits for its cells; the user opens a view of their own meanwhile."""
    ctx, page, mock, _ = _preview(server, browser, kind)
    cells = Held(page, CELLS_OF)
    _discard(page)
    _wait(page, lambda: page.evaluate(IDX) == 0 and cells.routes, "the step has landed, its view is on its way")
    names = Held(page, OF_B)
    asked = len(cells.routes)
    _open_mine(page, how, store, **given)
    _wait(page, lambda: names.routes or len(cells.routes) > asked, "the user's view is on its way")
    return ctx, page, mock, cells, names


def _never_free(page, why):
    expect_stays(lambda: page.evaluate("() => window.__free") == 0 and page.evaluate(WHOSE), why, page=page, seconds=2.0)


def _over(page):
    assert page.evaluate("() => window.__seen") > 0, "the watch saw the proposal"
    assert page.evaluate("() => window.__free") == 0, "the proposal was taken for the user's view while it was on screen"
    assert not page.evaluate(WHOSE) and not page.evaluate(MARK) and not page.query_selector(BAR)


@pytest.mark.parametrize("kind", KINDS)
def test_a_step_that_overtakes_the_second_discard(server, browser, kind):  # noqa: F811
    ctx, page, mock, cells = _discarded_twice(server, browser, kind)
    _never_free(page, "neither view stands yet")
    cells.let_go()
    _stands(page, server[1], [P1], "the user's view")
    _over(page)
    since = len(mock.views)
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    ctx.close()


@pytest.mark.parametrize("where", ["same dataset", "another dataset"])
@pytest.mark.parametrize("how", ["link", "panel set"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_view_of_the_users_that_overtakes_discards_step(server, browser, kind, how, where):  # noqa: F811
    """It is theirs on its own entry as well: a reload and Back and Forward show it."""
    _, a, b = server
    store = b if where == "another dataset" else a
    ctx, page, mock, cells, names = _left_and_overtaken(server, browser, kind, how, store, **({} if store == b else {"subset": OTHER}))
    _never_free(page, "the user's view does not stand yet")
    names.let_go()
    cells.let_go()
    _stands(page, store, [P4], "the user's view")
    _over(page)
    _again(page)
    _stands(page, store, [P4], "the same after a reload")
    page.go_back()
    _stands(page, a, [P1], "Back returns to the view before the proposal")
    page.go_forward()
    _stands(page, store, [P4], "Forward reaches it again")
    since = len(mock.views)
    page.evaluate("(id) => { window.PanelManager.getPanel(id).updateConfig({ pointSize: 4.21, autoPointSize: false });"
                  " document.dispatchEvent(new Event('change', { bubbles: true })); }", P4)
    _saved_by_itself(page, mock, since, P4)
    ctx.close()


@pytest.mark.parametrize("kind", KINDS)
def test_a_view_that_overtakes_discards_step_and_does_not_open(server, browser, kind):  # noqa: F811
    """The proposal is what is left on screen, so it has its bar; Discard works once the server does."""
    _, a, b = server
    ctx, page, mock, cells, names = _left_and_overtaken(server, browser, kind, "link", b, subset={"n": None, "seed": 0, "where": [{"col": "A", "op": "in", "values": ["x"]}]})
    cells.let_go(fail=True)
    names.let_go(fail=True)
    page.wait_for_function("() => /not opened/i.test(document.getElementById('notification-container').textContent)", timeout=30000)
    page.wait_for_selector(STUCK, timeout=30000)
    expect_stays(lambda: page.query_selector(STUCK) and page.evaluate(WHOSE) and page.evaluate("() => window.__free") == 0, "the bar stays", page=page, seconds=3.0)
    page.unroute(CELLS_OF)
    page.unroute(OF_B)
    _discard(page)
    _stands(page, a, [P1], "the user's view")
    _over(page)
    since = len(mock.views)
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    ctx.close()


@pytest.mark.parametrize("kind", KINDS)
def test_a_view_of_the_users_opened_while_a_proposal_is_drawn(server, browser, kind):  # noqa: F811
    """It waits for the proposal to be drawn and takes it back first."""
    _, a, b = server
    ctx, page, mock, row = _preview(server, browser, kind, wait=False)
    page.evaluate(WATCH, [P1, P3])
    _forget_answers(page)
    card = f"{_card(page, row)} button:has-text('Preview')"
    drawn, names = Held(page, DRAWN), Held(page, OF_B)
    page.click(card)
    _wait(page, lambda: page.evaluate("() => window.__seen") > 0 and drawn.routes, "the proposal is on screen and asks for what it draws")
    _open_mine(page, "link", b)
    expect_stays(lambda: not names.routes and page.evaluate("() => window.__free") == 0 and page.evaluate(WHOSE), "what the user opened waits for the proposal", page=page, seconds=2.0)
    drawn.let_go()
    _wait(page, lambda: names.routes, "the user's view is on its way")
    assert page.evaluate("() => window.__free") == 0
    names.let_go()
    _stands(page, b, [P4], "the user's view")
    _over(page)
    ctx.close()


@pytest.mark.parametrize("closed", [False, True], ids=["open", "closed"])
def test_a_panel_of_the_same_id_in_the_users_own_set_stays(server, browser, closed):  # noqa: F811
    _, a, b = server
    ctx, page, mock, _ = _preview(server, browser, "a plot added")
    cells = Held(page, CELLS_OF)
    _discard(page)
    _wait(page, lambda: page.evaluate(IDX) == 0 and cells.routes, "the step has landed, its view is on its way")
    view = view_of({P4: plot(P4)} if closed else {P4: plot(P4), P3: plot(P3, pointSize=5.5, autoPointSize=False)})
    if closed:
        view["layout"]["panelConfigs"][P3] = plot(P3, pointSize=5.5, autoPointSize=False)
    page.evaluate("(d) => { window.annzarroHeadless.open(d); }", {"name": "my set", "dataset": b, "view": view})
    cells.let_go()
    _wait(page, lambda: sorted(_tiles(page)) == sorted([P4] if closed else [P3, P4]) and page.evaluate(SETTLED), "the user's set")
    expect_stays(lambda: page.evaluate(CONFIGS).get(P3, {}).get("pointSize") == 5.5, "its panel is there with its own settings", page=page, seconds=2.0)
    assert not page.evaluate(WHOSE) and not page.query_selector(BAR)
    assert P3 in "".join(page.evaluate(EVERYWHERE).values())
    ctx.close()


def test_an_undo_within_a_proposal_does_not_make_it_the_users(server, browser):  # noqa: F811
    """A step between two entries of the preview shows the proposal as well."""
    ctx, page, mock, _ = _preview(server, browser, "only a size")
    _entry_written(page)
    at = page.evaluate(IDX)
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")
    page.wait_for_function(f"(at) => ({IDX})() === at + 1", arg=at, timeout=20000)
    page.click("#view-undo")
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(IDX) == at, "Undo returns the panel")
    cells = Held(page, CELLS_OF)
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_selector(STUCK, timeout=20000)
    assert page.evaluate(WHOSE) and page.evaluate("() => window.__free") == 0
    cells.let_go()
    _discard(page)
    _wait(page, lambda: not page.evaluate(MARK), "the user's view is written")
    _stands(page, server[1], [P1], "the user's view")
    _over(page)
    ctx.close()


def test_forward_onto_the_proposal_while_keep_is_asked_is_no_view_of_the_users(server, browser):  # noqa: F811
    """Back shows the user's view, Forward the proposal again; then the server refuses the Keep and the page discards by itself."""
    ctx, page, mock, _ = _preview(server, browser, "a plot added")
    asked = Held(page, "**/proposals/*/accept*")
    page.click(f"{BAR} button:has-text('Keep')")
    _wait(page, lambda: asked.routes, "the server is asked")
    page.go_back()
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(IDX) == 0, "the user's view")
    page.go_forward()
    _wait(page, lambda: P3 in _tiles(page), "the proposal again")
    page.evaluate("() => { " + HELD_STEP + " }")
    asked.routes[0].fulfill(status=409, content_type="application/json", body='{"error": "not_pending", "status": "expired"}')
    page.wait_for_function("() => window.landTheStep", timeout=20000)
    page.wait_for_selector(STUCK, timeout=20000)
    _never_free(page, "the proposal is on screen")
    page.evaluate("() => window.landTheStep()")
    _stands(page, server[1], [P1], "the user's view")
    _over(page)
    ctx.close()


#: the server refuses the Keep in the moment the proposal's plot is on the page again, before the step that brings it has ended; from there the page's own step back is held
REFUSED_AT_ONCE = """([p3, bar]) => {
    window.askedToKeep = 0;
    const real = window.fetch;
    let refuse;
    const refused = new Promise((go) => { refuse = go; });
    window.fetch = async (...args) => {
        if (!/proposals\\/[^/]+\\/accept/.test(String((args[0] && args[0].url) || args[0]))) return real(...args);
        window.askedToKeep += 1;
        await refused;
        return new Response('{"error": "not_pending", "status": "expired"}', { status: 409, headers: { 'Content-Type': 'application/json' } });
    };
    window.refuseOnceThere = () => new MutationObserver((_, watch) => {
        if (!document.querySelector(`.tile-container .tile[data-tile-id='${p3}']`)) return;
        watch.disconnect();
        for (const button of document.querySelectorAll(`${bar} button`)) if (button.textContent.includes('Keep')) button.click();      // a second press just then
        """ + HELD_STEP + """
        refuse();
    }).observe(document.body, { childList: true, subtree: true });
}"""
#: what an autosave and a link of what is on screen come to
KEPT_NOW = """async () => {
    const { SessionManager } = await import('/static/js/session-manager.js');
    return [(await SessionManager.saveToLocalStorage()).message, await window.annzarro.viewUrl()];
}"""


@pytest.mark.parametrize("then", ["the step lands", "Discard"])
def test_a_keep_refused_while_forward_still_brings_the_proposal_leaves_its_bar(server, browser, then):  # noqa: F811
    """What stood before that step is not what is on screen: no clock makes the proposal the user's view."""
    ctx, page, mock, _ = _preview(server, browser, "a plot added")
    page.evaluate(REFUSED_AT_ONCE, [P3, BAR])
    page.click(f"{BAR} button:has-text('Keep')")
    page.wait_for_function("() => window.askedToKeep", timeout=20000)
    page.go_back()
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(IDX) == 0, "the user's view")
    page.evaluate("() => window.refuseOnceThere()")
    page.go_forward()
    page.wait_for_function("() => window.landTheStep", timeout=20000)
    leaving = f"{BAR}:has-text('Going back to your view.')"
    page.wait_for_selector(leaving, timeout=10000)
    page.wait_for_selector(leaving, state="detached", timeout=20000)      # the time a view is waited for is over
    assert P3 in _tiles(page) and page.query_selector(STUCK), "the proposal is on screen, under its bar"
    assert page.evaluate("() => window.askedToKeep") == 1, "the second Keep asked for nothing"
    assert page.evaluate(KEPT_NOW) == ["A proposal is being previewed", None], "neither is made"
    _never_free(page, "the proposal is on screen")
    if then == "Discard":
        _discard(page)
        _wait(page, lambda: _tiles(page) == [P1] and not page.query_selector(BAR), "their view is put on screen")
    page.evaluate("() => window.landTheStep()")
    _stands(page, server[1], [P1], "the user's view")
    _over(page)
    ctx.close()


def test_a_keep_refused_after_a_forward_that_failed_leaves_the_users_view(server, browser):  # noqa: F811
    ctx, page, mock, _ = _preview(server, browser, "a plot added")
    asked = Held(page, "**/proposals/*/accept*")
    page.click(f"{BAR} button:has-text('Keep')")
    _wait(page, lambda: asked.routes, "the server is asked")
    page.go_back()
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(IDX) == 0, "the user's view")
    _refuse_cells(page)
    page.evaluate("() => { window.steps = 0; window.addEventListener('popstate', () => { window.steps += 1; }); }")
    page.go_forward()
    _wait(page, lambda: page.evaluate("() => window.steps") == 2 and page.evaluate(IDX) == 0, "Forward failed, and the page stepped back")
    asked.routes[0].fulfill(status=409, content_type="application/json", body='{"error": "not_pending", "status": "expired"}')
    page.wait_for_selector(BAR, state="detached", timeout=20000)
    _stands(page, server[1], [P1], "the user's view")
    expect_stays(lambda: P3 not in _tiles(page) and not page.query_selector(BAR), "nothing of the proposal comes any more", page=page, seconds=2.0)
    ctx.close()


@pytest.mark.parametrize("kind", KINDS)
def test_the_bar_stays_until_the_users_view_is_back(server, browser, kind):  # noqa: F811
    """A change in the preview, then Back and Discard at once, and no step out lands: the page says at any time that what is on screen is not theirs, and Discard is there again after the time a view is waited for."""
    ctx, page, mock, _ = _preview(server, browser, kind)
    _entry_written(page)
    at = page.evaluate(IDX)
    _resize(page, 9.5)
    page.wait_for_function(f"(at) => ({IDX})() === at + 1", arg=at, timeout=20000)
    page.evaluate("""(bar) => {
        window.__gaps = 0;
        const discard = [...document.querySelectorAll(`${bar} button`)].find((b) => b.textContent.includes('Discard'));
        history.go = () => {};
        history.back();
        discard.click();
        setInterval(() => { if (!document.querySelector(bar)) window.__gaps += 1; }, 10);
    }""", BAR)
    page.wait_for_selector(f"{BAR}:has-text('Going back to your view. What you change until then is not saved.')", timeout=3000)
    assert page.evaluate("(bar) => [...document.querySelectorAll(`${bar} button`)].every((b) => b.disabled)", BAR)
    page.wait_for_selector(STUCK, timeout=20000)
    assert page.evaluate("() => window.__gaps") == 0 and page.evaluate("() => window.__free") == 0
    _discard(page)
    page.wait_for_selector(BAR, state="detached", timeout=8000)      # their view is back: the step that never lands is not waited for once more
    _wait(page, lambda: not page.evaluate(MARK), "the user's view is written")
    _stands(page, server[1], [P1], "the user's view")
    _over(page)
    since = len(mock.views)
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    ctx.close()


@pytest.mark.parametrize("ends", ["Discard", "Undo", "Keep"])
@pytest.mark.parametrize("when", ["while it opens", "once it stands"])
def test_other_cells_chosen_in_a_preview_are_an_entry_of_the_preview(server, browser, when, ends):  # noqa: F811
    """The entry names the proposal's view with their cells and is marked as the preview's, whether its panels stand yet or not; the preview ends as always."""
    _, a, b = server
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock)
    _entry_written(page)
    at, all_cells = page.evaluate(IDX), page.inner_text("#cell-count")
    page.evaluate(HOLD_ROWS)
    row = mock.propose(_doc(KINDS["only a size"], constants={"focusedCell": "c7"}), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_function("(at) => window.rowsHeld() > 0 && history.state.azIdx === at", arg=at + 1, timeout=30000)
    assert _tiles(page) == []
    if when == "once it stands":
        page.evaluate("() => window.letRows()")
        page.wait_for_selector(f"{BAR} button:has-text('Keep'):not([disabled])", timeout=60000)
        _entry_written(page)
    _apply_other_cells(page)
    page.wait_for_function("(at) => history.state.azIdx === at", arg=at + 2, timeout=30000)
    assert page.evaluate(MARK), "the entry is the preview's"
    address = page.evaluate(ADDRESS)
    assert 9.37 in _numbers(address, P1) and '"z"' in json.dumps(address), address
    page.evaluate("() => window.letRows()")
    page.wait_for_selector(f"{BAR} button:has-text('Keep'):not([disabled])", timeout=60000)
    size = lambda: page.evaluate(CONFIGS).get(P1, {}).get("pointSize")  # noqa: E731
    count = lambda: page.inner_text("#cell-count")  # noqa: E731
    _wait(page, lambda: size() == 9.37 and " of " in count(), "the proposal's view with their cells")
    assert page.evaluate(MARK) and page.evaluate(IDX) == at + 2, "still the preview's, on their entry"
    fewer = count()
    if ends == "Undo":
        page.click("#view-undo")
        _wait(page, lambda: page.evaluate(IDX) == at + 1 and size() == 9.37 and " of " not in count(), "back on the proposal's own entry, with all cells")
        assert page.evaluate(MARK), "the preview's too"
        _discard(page)
    elif ends == "Keep":
        page.click(f"{BAR} button:has-text('Keep')")
        page.wait_for_selector(BAR, state="detached", timeout=30000)
        assert size() == 9.37 and count() == fewer
        ctx.close()
        return
    else:
        _discard(page)
    _wait(page, lambda: page.evaluate(IDX) == at and not page.evaluate(MARK), "the user's view is back")
    _stands(page, a, [P1], "the user's view")

    def theirs():
        return size() == 3 and count() == all_cells and not page.evaluate(MARK) and not page.query_selector(BAR) and 9.37 not in _numbers(page.evaluate(ADDRESS), P1)
    _wait(page, theirs, "their plot, their cells and their entry, as before the preview")
    page.evaluate("() => history.forward()")
    _wait(page, lambda: theirs() and page.evaluate(IDX) == at, "Forward ends on their view: the preview's entries are not shown")
    expect_stays(lambda: theirs() and page.evaluate(IDX) == at, "nothing of the proposal comes back", page=page, seconds=2.0)
    _resize(page, 4.21)
    _wait(page, lambda: page.evaluate(IDX) == at + 1 and 9.37 not in _numbers(page.evaluate(ADDRESS), P1), "their next change is an entry of their own")
    assert not page.evaluate(MARK)
    ctx.close()


@pytest.mark.parametrize("kind", KINDS)
def test_nothing_of_the_proposal_is_there_once_the_users_view_arrives(server, browser, kind):  # noqa: F811
    """A link opened over a proposal that could not be left: between its arrival and its panels the page is asked for the proposal."""
    ctx, page, mock, _ = _preview(server, browser, kind)
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_selector(STUCK, timeout=20000)
    page.evaluate("""async () => {
        const { DataManager } = await import('/static/js/data-manager.js');
        const gate = new Promise((open) => { window.goOn = () => open(null); });
        const real = DataManager.locateCell;
        DataManager.locateCell = (...cell) => {
            if (document.querySelector('.tile-container .tile[data-tile-id]')) return real(...cell);      // the load asks too, before the view arrives
            window.__arrived = true;
            return gate;
        };
    }""")
    _open_mine(page, "link", server[2], constants={"focusedCell": "c1"})
    page.wait_for_function("() => window.__arrived", timeout=30000)
    configs = page.evaluate(CONFIGS)
    assert _tiles(page) == [] and P3 not in configs and configs[P1]["pointSize"] == 3
    page.evaluate("() => window.goOn()")
    _stands(page, server[2], [P4], "the user's link")
    _over(page)
    ctx.close()


def test_an_ordinary_discard_shows_no_other_words(server, browser):  # noqa: F811
    ctx, page, mock, _ = _preview(server, browser, "a plot added")
    page.evaluate("""(bar) => { window.__words = new Set();
        new MutationObserver(() => { const now = document.querySelector(bar); if (now) window.__words.add(now.textContent); })
            .observe(document.body, { childList: true, subtree: true, characterData: true }); }""", BAR)
    _discard(page)
    _stands(page, server[1], [P1], "the user's view")
    assert not page.evaluate("() => [...window.__words].some((w) => w.includes('could not be shown'))")
    _over(page)
    ctx.close()


@pytest.mark.parametrize("pressed", ["the switch alone", "Discard first"])
@pytest.mark.parametrize("ends", ["it ends", "it hangs"])
@pytest.mark.parametrize("how", ["switch", "link", "panel set"])
@pytest.mark.parametrize("kind", KINDS)
def test_what_is_opened_while_something_still_draws_takes_no_proposal_along(server, browser, kind, how, ends, pressed):  # noqa: F811
    """The view before cannot be loaded, and whether it came is not known yet when the Discard has ended: what the user opens waits for that, but no
    longer than for a server that does not answer. Then their own view goes to the other dataset."""
    _, a, b = server
    ctx, page, mock, _ = _preview(server, browser, kind)
    _refuse_cells(page)
    page.evaluate("() => window.sessionManager.beginRestore('subset')")      # as a plot that draws holds it
    if pressed == "Discard first":
        failed = []
        page.on("requestfinished", lambda request: failed.append(1) if "/data/subset" in request.url else None)
        _discard(page)
        _wait(page, lambda: failed and page.evaluate(IDX) == 0, "the way back has failed")
    start_open_dataset(page, b) if how == "switch" else _open_mine(page, how, b)
    if ends == "it hangs":
        _wait(page, lambda: dataset_path(page) == b, "it goes on")
    else:
        expect_stays(lambda: dataset_path(page) == a, "what the user opened waits for the proposal", page=page, seconds=1.0)
    page.evaluate("() => window.sessionManager.endRestore()")
    _stands(page, b, [P1] if how == "switch" else [P4], "the user's own")
    _over(page)
    ctx.close()


def test_discard_is_there_again_where_a_draw_never_ends(server, browser):  # noqa: F811
    ctx, page, mock, _ = _preview(server, browser, "a plot added")
    _refuse_cells(page)
    page.evaluate("() => window.sessionManager.beginRestore('subset')")
    _discard(page)
    page.wait_for_selector(f"{STUCK} button:has-text('Discard'):not([disabled])", timeout=40000)
    page.unroute(CELLS_OF)
    _discard(page)
    page.evaluate("() => window.sessionManager.endRestore()")
    _stands(page, server[1], [P1], "the user's view")
    _over(page)
    ctx.close()


def _nothing_after_a_reload(page, store, tiles):
    for when in ("at once", "after a reload"):
        _stands(page, store, tiles, when)
        path, view = page.evaluate(ADDRESS)
        assert store.endswith(path) and P3 not in str(view) and 9.37 not in _numbers(view), when
        if when == "at once":
            _again(page)


HANGS = re.compile(r"/api/v1/data/subset\?.*a\.zarr")
#: how long after now the bar's Discard can be pressed again
AGAIN = """() => { window.__at = null; const since = performance.now();
    setInterval(() => { const there = [...document.querySelectorAll('#agents-preview-bar button')].some((b) => b.textContent === 'Discard' && !b.disabled);
        if (window.__at === null && there) window.__at = performance.now() - since; }, 50); }"""


@pytest.mark.parametrize("left", ["Discard", "Back"])
@pytest.mark.parametrize("kind", KINDS)
def test_discard_is_there_again_where_the_store_never_answers(server, browser, kind, left):  # noqa: F811
    """The step has landed and the user's cells never come: the time counts from the press, whatever the page waits for in it."""
    ctx, page, mock, _ = _preview(server, browser, kind)
    cells = Held(page, HANGS)
    if left == "Discard":
        _discard(page)
        page.evaluate(AGAIN)
        page.wait_for_function("() => window.__at !== null", timeout=30000)
        assert 13000 < page.evaluate("() => window.__at") < 18000
        assert page.query_selector(STUCK) and page.evaluate(WHOSE), "it is said that the proposal is still there"
    else:
        page.go_back()
        _wait(page, lambda: page.evaluate(IDX) == 0 and cells.routes, "the step has landed, its view is on its way")
    _discard(page)
    cells.let_go()
    _stands(page, server[1], [P1], "the user's view, once the store answers")
    _over(page)
    ctx.close()


@pytest.mark.parametrize("how", ["switch", "link", "panel set"])
@pytest.mark.parametrize("kind", KINDS)
def test_what_is_opened_while_the_store_hangs_opens_in_time_with_nothing_of_the_proposal(server, browser, kind, how):  # noqa: F811
    _, a, b = server
    ctx, page, mock, _ = _preview(server, browser, kind)
    cells = Held(page, HANGS)
    _discard(page)
    _wait(page, lambda: page.evaluate(IDX) == 0 and cells.routes, "the step has landed, its view is on its way")
    expect_stays(lambda: page.evaluate(WHOSE), "the user looks at it for a moment", page=page, seconds=1.5)
    start_open_dataset(page, b) if how == "switch" else _open_mine(page, how, b)
    _wait(page, lambda: dataset_path(page) == b, "it goes on after the few seconds a switch waits", timeout=12)
    mine = [P1] if how == "switch" else [P4]
    _stands(page, b, mine, "the user's own")
    cells.let_go()      # the first dataset answers after all
    expect_stays(lambda: dataset_path(page) == b and _tiles(page) == mine, "a late answer brings nobody back", page=page, seconds=2.0)
    _over(page)
    _nothing_after_a_reload(page, b, mine)
    ctx.close()


@pytest.mark.parametrize("comes", ["later", "after the switch", "never"])
@pytest.mark.parametrize("left", ["Discard", "Back"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_switch_before_the_way_back_has_ended_takes_no_proposal_along(server, browser, kind, left, comes):  # noqa: F811
    """Discard's step has not landed, or Back's view still waits for its cells: the switch waits, and no longer than for a server that does not answer.
    The user ends on the dataset they chose, and its address holds nothing of the proposal."""
    _, a, b = server
    ctx, page, mock, _ = _preview(server, browser, kind)
    if left == "Discard":
        page.evaluate("() => { " + HELD_STEP + " }")
        _discard(page)
        page.wait_for_function("() => window.landTheStep")
    else:
        cells = Held(page, HANGS)
        page.go_back()
        _wait(page, lambda: page.evaluate(IDX) == 0 and cells.routes, "the step has landed, its view is on its way")
    come = (lambda: page.evaluate("() => window.landTheStep()")) if left == "Discard" else (lambda: cells.let_go())
    start_open_dataset(page, b)
    if comes == "later":
        expect_stays(lambda: dataset_path(page) == a, "the switch waits for the way back", page=page, seconds=2.0)
        come()
    _wait(page, lambda: dataset_path(page) == b and page.evaluate(SETTLED), "the switch goes on, and the user's panels stand there", timeout=40)
    _stands(page, b, [P1], "the user's own panels on the new dataset")
    if comes == "after the switch":
        come()
        if left == "Discard":      # the browser takes the late step from where it is by then: to the view before the proposal, which is the user's
            _wait(page, lambda: dataset_path(page) == a and _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's own view")
            _stands(page, a, [P1], "nothing of the proposal")
            _over(page)
            ctx.close()
            return
    expect_stays(lambda: dataset_path(page) == b and _tiles(page) == [P1], "the user stays on the dataset they chose", page=page, seconds=2.0)
    _over(page)
    _nothing_after_a_reload(page, b, [P1])
    ctx.close()


PANELS = "() => window.PanelManager.getAllPanels().map((p) => p.getId())"
CHANGING = "Your view is changing. Try again in a moment."
#: presses what accepts this card as soon as a press on it counts: it must have stood a moment (press-guard.js), so it is the button that stands while
#: the proposal is being left ("Open ... and accept", for no dataset is open then), not the one that is there between two states
PRESS_SOON = """(card) => { window.__pressed = 0; let on = 0, was = null;
    const timer = setInterval(() => { const button = [...document.querySelectorAll(card + ' button')].find((b) => /\\b(accept|add)\\b/i.test(b.textContent) && !b.disabled);
        if (!button || button.textContent !== was) { on = performance.now(); was = button ? button.textContent : null; }
        if (button && performance.now() - on > 700) { clearInterval(timer); window.__pressed += 1; button.click(); } }, 10); }"""


def _let_it_change(page):
    """The level above Ask, set as the user sets it."""
    page.evaluate("() => { if (document.querySelector('#agents-panel').hidden) document.getElementById('btn-agents').click(); }")
    show_part(page, "Agents")
    page.click(".agents-level button[data-level='change']")
    page.click(".session-card-ask button:has-text('Allow until this tab closes')")
    page.wait_for_selector(".agents-level[data-level='change']", state="attached", timeout=45000)
    page.evaluate("() => document.querySelector('#agents-panel .btn-close').click()")


def _heard_of(page, row):
    """The panel, opened, makes the page ask: from here it knows of ``row``, which its level covers."""
    _card(page, row, ready=False)
    page.evaluate("() => document.querySelector('#agents-panel .btn-close').click()")


@pytest.mark.parametrize("mode", ["replace", "add"])
@pytest.mark.parametrize("by", ["a press", "a level above Ask"])
def test_another_proposal_is_not_accepted_while_one_is_being_left_and_waits_as_a_card(server, browser, by, mode):  # noqa: F811
    """The one being left is on screen until the user's view stands: another accepted meanwhile would be taken for it, or put away by the view that comes back.
    Under a level three things keep it back, each enough alone: the bar, a dataset that is not named as open while its cells change, and `previewEnding` where it is accepted; a replacing one
    also that the view it came upon is no longer there."""
    _, a, _ = server
    ctx, page, mock, _ = _preview(server, browser, "a plot added")
    if by != "a press":
        _let_it_change(page)
    cells = Held(page, HANGS)
    words = "Add" if mode == "add" else "Accept"
    propose = lambda: mock.propose(_doc({P4: plot(P4)}), dataset=a, mode=mode)      # noqa: E731
    if by == "a press":      # its card is there already
        second = propose()
        page.evaluate(PRESS_SOON, _card(page, second, ready=False))
        expect_stays(lambda: page.evaluate("() => window.__pressed") == 0, "nothing is pressed during the preview", page=page, seconds=1.0)
    page.go_back()
    _wait(page, lambda: page.evaluate(IDX) == 0 and cells.routes, "the step has landed, its view is on its way")
    if by == "a press":
        page.wait_for_function("() => window.__pressed === 1", timeout=10000)
        page.wait_for_selector(f"text={CHANGING}", timeout=5000)
    else:
        second = propose()
        _heard_of(page, second)
    expect_stays(lambda: second["status"] == "pending" and not mock.count("POST", "accept") and P4 not in page.evaluate(PANELS),
                 "nothing is accepted until the user's view is back", page=page, seconds=4.0)
    cells.let_go()
    _stands(page, a, [P1], "the user's own view")
    _over(page)
    expect_stays(lambda: second["status"] == "pending" and not mock.count("POST", "accept"), "it waits as a card, whatever its agent may do unasked", page=page, seconds=2.0)
    page.click(f"{_card(page, second)} button:text-is('{words}')")
    _wait(page, lambda: second["status"] == "accepted" and P4 in page.evaluate(PANELS), "it is accepted now, and there")
    _wait(page, lambda: _tiles(page) == ([P1] if mode == "add" else [P4]) and page.evaluate(SETTLED), "as an accepted one is")
    assert not page.query_selector(BAR) and not page.evaluate(WHOSE)
    _wait(page, lambda: P4 in "".join(page.evaluate(EVERYWHERE).values()), "it is saved with the user's view")
    expect_stays(lambda: P4 in page.evaluate(PANELS) and not page.query_selector(BAR), "nothing puts it away", page=page, seconds=2.0)
    ctx.close()


@pytest.mark.parametrize("mode", ["replace", "add"])
def test_a_proposal_the_page_hears_of_once_the_view_is_back_is_asked_for_under_a_level(server, browser, mode):  # noqa: F811
    """Made while another was being left, and told to the page after that: nothing is in its way any more, and the page asks the server by itself (the stand-in refuses)."""
    _, a, _ = server
    ctx, page, mock, _ = _preview(server, browser, "a plot added")
    _let_it_change(page)
    cells = Held(page, HANGS)
    page.go_back()
    _wait(page, lambda: page.evaluate(IDX) == 0 and cells.routes, "the step has landed, its view is on its way")
    second = mock.propose(_doc({P4: plot(P4)}), dataset=a, mode=mode)
    mock.proposals.remove(second)      # not told yet
    cells.let_go()
    _stands(page, a, [P1], "the user's own view")
    _over(page)
    assert not mock.count("POST", "accept")
    mock.proposals.append(second)
    mock.bump()
    _wait(page, lambda: mock.count("POST", "accept"), "the page asks to apply it, as the user allowed", timeout=60)
    expect_stays(lambda: [r["body"].get("auto") for r in mock.count("POST", "accept")] == [True] and _tiles(page) == [P1], "once, and nothing comes without the server's yes", page=page, seconds=2.0)
    ctx.close()


def test_nor_where_the_one_being_left_shows_the_same_cells(server, browser):  # noqa: F811
    """The dataset is named as open all the time here, and Discard's step has not landed: the bar, Discard that is still busy, and `previewEnding` keep the second one back."""
    _, a, _ = server
    ctx, page, mock, _ = _preview(server, browser, "only a size", cells=ZS)
    _let_it_change(page)
    page.evaluate("() => { " + HELD_STEP + " }")
    expect_stays(lambda: not mock.count("POST", "accept"), "the page is quiet: no press of before holds a level back", page=page, seconds=2.5)
    page.evaluate("() => [...document.querySelectorAll('#agents-preview-bar button')].find((b) => b.textContent.trim() === 'Discard').click()")
    page.wait_for_function("() => window.landTheStep", timeout=20000)
    second = mock.propose(_doc({P4: plot(P4)}), dataset=a, mode="add")
    _heard_of(page, second)
    expect_stays(lambda: not mock.count("POST", "accept") and page.query_selector(BAR), "nothing is accepted while the first is on screen", page=page, seconds=4.0)
    page.evaluate("() => window.landTheStep()")
    _stands(page, a, [P1], "the user's own view")
    _over(page)
    expect_stays(lambda: second["status"] == "pending" and not mock.count("POST", "accept"), "it waits as a card", page=page, seconds=2.5)
    ctx.close()
