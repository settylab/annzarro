"""
A step can end on an entry of a preview that is being left. What is on screen then is nobody's view but the agent's; and a step of the user's own out of it
ends the preview, also where the page still has one on its way.
"""
import json

import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.test_agents_late_step_out import (
    LEAVES_ALONE, SIZE, SLOW_FORWARD, _resize, _resizing, _saved_by_itself, _size_left)
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (`server` and `browser` are fixtures)
    CHANGED, FEWER, IDX, P1, SETTLED, _card, _discard, _doc, _open, _refuse_cells, _sharing, _wait, browser, server)
from annzarro.tests.browser.test_what_will_change import plot
from annzarro.tests.browser.waits import expect_stays

OPACITY = """(value) => { window.PanelManager.getPanel('%s').updateConfig({ pointOpacity: value, autoPointOpacity: false });
    document.dispatchEvent(new Event('change', { bubbles: true })); }""" % P1
#: a change, Back before it is written, and another change while the page's own step forward (1.2 s: under the two it is waited for) is on its way
ONE_BACK = """() => { const change = %s, real = history.forward.bind(history);
    history.forward = () => { history.forward = real; window.__forward = 'asked'; setTimeout(() => { real(); window.__forward = 'taken'; }, 1200); };
    change(0.5); setTimeout(() => { history.back(); setTimeout(() => change(0.7), 30); }, 100); }""" % OPACITY
MARK = "() => (history.state.azPreview || {}).id || null"
WHOSE = "async () => (await import('/static/js/app/preview-entry.js')).onUndecidedPreview()"
#: the proposal's size on screen with the record free, both read in one turn of the page: between two questions the user's view may come
FREE_WITH_IT = """async () => { const entry = await import('/static/js/app/preview-entry.js');
    return window.sessionManager.captureView().layout.panelConfigs['%s'].pointSize === 9.37 && !entry.onUndecidedPreview(); }""" % P1
#: the entry of the opening has had its last write, which follows its load: a change made before that is part of the entry, and makes none of its own
WRITTEN = """() => { const marker = window.sessionManager.restoreMarker();
    if ((marker && marker.hold > 0) || window.__at !== location.href) { window.__at = location.href; window.__since = performance.now(); }
    return performance.now() - window.__since > 1000; }"""
BAR = "#agents-preview-bar"


def _change(page, value, at):
    """A change of the user's to the plot of the preview, in an entry of its own at `at`."""
    page.wait_for_selector(f"{BAR} button:has-text('Keep'):not([disabled])", timeout=60000)
    page.wait_for_function(WRITTEN, timeout=20000)
    page.evaluate(OPACITY, value)
    page.wait_for_function(f"(at) => ({IDX})() === at && history.state.azPreview", arg=at, timeout=20000)


def _second_back(page):
    _change(page, 0.5, 2)
    page.evaluate(SLOW_FORWARD, 6000)
    page.evaluate(OPACITY, 0.7)
    page.wait_for_function("() => window.__writing", timeout=20000)
    page.evaluate("() => history.back()")
    page.wait_for_function("() => window.__forward === 'asked'", timeout=20000)
    page.evaluate("() => { history.back(); setTimeout(window.__open, 200); }")


@pytest.mark.parametrize("then", ["back", "a change"])
def test_a_step_that_ends_on_the_previews_own_entry_does_not_make_it_the_users(server, browser, then):  # noqa: F811
    """Back with a change not yet written: the page steps forward again to write it. Before that step has come, a second Back, or another change."""
    ctx, page, mock = _resizing(server, browser)
    since = len(mock.views)
    if then == "back":
        _second_back(page)
    else:
        page.wait_for_function("() => history.state.azPreview", timeout=20000)
        page.evaluate(ONE_BACK)
        page.wait_for_function("() => window.__forward === 'taken'", timeout=20000)
    expect_stays(lambda: not page.evaluate(FREE_WITH_IT), "the proposal never passes as the user's", page=page, seconds=12.0)
    if page.query_selector(BAR):
        # on screen and in the address of its own marked entry it is, and nowhere else
        assert set(_size_left(page, mock, since)) <= {"set", "address"}
        page.wait_for_selector(f"{BAR} button:has-text('Discard'):not([disabled])", timeout=60000)
        _discard(page)
    _wait(page, lambda: page.evaluate(SIZE) == 3 and page.evaluate(SETTLED), "the user's view")
    assert not page.evaluate(WHOSE) and _size_left(page, mock, since) == []
    ctx.close()


def test_a_second_back_before_the_pages_own_step_ends_the_preview(server, browser):  # noqa: F811
    """It is the user's, wherever the page's step still is: their view comes without a press, and that step, when it lands, brings nothing back."""
    ctx, page, mock = _resizing(server, browser)
    since = len(mock.views)
    _second_back(page)

    def theirs():
        return page.evaluate(SIZE) == 3 and page.evaluate(IDX) == 0 and not page.query_selector(BAR) and not page.evaluate(WHOSE)
    _wait(page, lambda: theirs() and page.evaluate(SETTLED), "the user's view")
    assert page.evaluate("() => window.__forward") == "asked", "the case: the page's own step has not landed"
    assert _size_left(page, mock, since) == []
    page.wait_for_function("() => window.__forward === 'taken'", timeout=20000)
    expect_stays(lambda: page.evaluate(SIZE) == 3 and not page.query_selector(BAR) and not page.evaluate(WHOSE), "the late step shows nothing", page=page, seconds=4.0)
    _wait(page, lambda: theirs() and page.evaluate(SETTLED), "the page is on the user's entry again")
    assert _size_left(page, mock, since) == []
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    assert _size_left(page, mock, since) == []
    ctx.close()


def test_the_mark_of_a_kept_proposal_does_not_bring_the_bar(server, browser):  # noqa: F811
    """An entry of a kept proposal keeps its mark where the user has gone on from it. It is theirs: a later preview is left to it as to any other."""
    ctx, page, mock = _resizing(server, browser)
    _change(page, 0.5, 2)
    page.click(f"{BAR} button:has-text('Keep')")
    page.wait_for_selector(BAR, state="detached", timeout=20000)
    page.click("#view-undo")
    page.wait_for_function(f"() => ({IDX})() === 1", timeout=20000)
    _wait(page, lambda: page.evaluate(SETTLED), "Undo is over")
    assert page.evaluate(MARK) and page.evaluate(SIZE) == 9.37 and not page.evaluate(WHOSE)
    later = _doc({P1: plot(P1, pointSize=7.21, autoPointSize=False)})
    page.click(f"{_card(page, mock.propose(later, dataset=server[1]))} button:has-text('Preview')")
    page.wait_for_function(f"() => ({SIZE})() === 7.21", timeout=20000)
    page.wait_for_selector(BAR)
    _discard(page)
    _wait(page, lambda: page.evaluate(SIZE) == 9.37 and page.evaluate(SETTLED), "the kept view is back")
    expect_stays(lambda: not page.query_selector(BAR) and not page.evaluate(WHOSE), "the step ended on an entry of the user's", page=page, seconds=2.0)
    page.evaluate("async () => { await window.sessionManager.saveToLocalStorage(); }")
    assert "7.21" not in json.dumps(mock.views)
    ctx.close()


PASSES = """async () => { const { DataManager } = await import('/static/js/data-manager.js');
    DataManager.previewSubset = async (path, subset) => ({ subset }); }"""      # the filter passes, the cells do not come


@pytest.mark.parametrize("meanwhile", ["nothing", "Back"])
def test_after_a_proposal_that_did_not_open_the_users_next_change_is_saved(server, browser, meanwhile):  # noqa: F811
    """Nothing of it came on screen, so the user's view needs no Discard. A Back pressed while its cells are on their way is the only step taken."""
    _, a, b = server
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock)
    _resize(page, 5.5)
    _wait(page, lambda: "5.5" in json.dumps(page.evaluate(LEAVES_ALONE)["address"]), "the user's change is written")
    at = page.evaluate(IDX)
    page.evaluate(PASSES)
    _refuse_cells(page)
    asked = []
    if meanwhile == "Back":
        page.route("**/api/v1/data/subset*", lambda route: asked.append(route))      # the last route given is asked first
    page.click(f"{_card(page, mock.propose(_doc(CHANGED, subset=FEWER), dataset=a))} button:has-text('Preview')")
    if meanwhile == "Back":
        _wait(page, lambda: asked and page.evaluate(MARK), "the cells are asked for, from the preview's entry")
        page.evaluate("() => history.back()")
        page.wait_for_function(f"(at) => ({IDX})() === at", arg=at, timeout=20000)
        for route in asked:
            route.fulfill(status=500, content_type="application/json", body='{"error": "test"}')
        page.unroute("**/api/v1/data/subset*")
    else:
        page.wait_for_function("() => document.getElementById('notification-container').textContent.includes('Proposal not opened')", timeout=30000)
    _wait(page, lambda: page.evaluate(IDX) == at and page.evaluate(SIZE) == 5.5 and page.evaluate(SETTLED), "the user's view")
    expect_stays(lambda: page.evaluate(IDX) == at and page.evaluate(SIZE) == 5.5 and not page.query_selector(BAR), "no step too far, and no bar", page=page, seconds=3.0)
    since = len(mock.views)
    _resize(page, 4.21)
    _saved_by_itself(page, mock, since)
    assert not page.evaluate(MARK) and not page.evaluate(WHOSE)
    ctx.close()
