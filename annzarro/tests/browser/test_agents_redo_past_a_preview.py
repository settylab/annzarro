"""
Undo and Redo where a discarded preview stands between the user's own entries: no step of Discard's landed, a second Discard put their view on screen,
and they went on from there. Both pass over the preview. After an ordinary Discard nothing of theirs is behind it, and Redo ends before it.
"""
import pytest

from annzarro.tests.browser.test_a_step_writes_nothing import CAN
from annzarro.tests.browser.test_agents_late_step_out import HELD_STEP, OFF, _holding, _own_address, _previewed
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (`server` and `browser` are fixtures)
    CHANGED, IDX, P1, P2, P3, SETTLED, STUCK, _card, _discard, _doc, _open_in_uploads, _reloaded, _tiles, _wait, browser, server)
from annzarro.tests.browser.waits import expect_stays

EARLIER = pytest.mark.parametrize("earlier", [True, False], ids=["a change before the preview", "the preview is the first change"])
DURING = pytest.mark.parametrize("during", [False, True], ids=["as proposed", "changed during the preview"])
REDO_OFF = "() => document.getElementById('view-redo').getAttribute('aria-disabled') === 'true'"
REDO_SAYS = "() => { const b = document.getElementById('view-redo'); return [b.title, b.getAttribute('aria-label'), b.dataset.tooltip].join(' '); }"
QUICK = "(n) => { for (let i = 0; i < n; i += 1) document.getElementById('view-redo').click(); }"


def _close_p1(page):
    at = page.evaluate(IDX)
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")
    page.wait_for_function(f"(at) => ({IDX})() === at + 1", arg=at, timeout=20000)


def _discard_twice(page):
    """Discard, whose step never comes, and Discard again: the user's view in an entry of its own behind the preview's."""
    page.evaluate("() => { " + HELD_STEP + " }")
    _discard(page)
    page.wait_for_selector(STUCK, timeout=20000)
    _discard_in_place(page)


def _discard_in_place(page):
    """While a step out of a preview is awaited, Discard makes no second one: it puts the user's view on screen itself, in an entry behind the preview's."""
    _discard(page)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's view is on screen")
    _wait(page, lambda: _own_address(page) and page.evaluate("() => !history.state.azPreview"), "and in the address")


def _press(page, button, way):
    """One press; the page ends on another entry of the user's, `way` from the one before."""
    page.wait_for_function(CAN, arg=button, timeout=20000)
    here = page.evaluate(IDX)
    page.click(f"#{button}")
    page.wait_for_function(f"([here, way]) => (({IDX})() - here) * way > 0 && !history.state.azPreview", arg=[here, way], timeout=20000)
    _wait(page, lambda: page.evaluate(SETTLED), "the step is over")
    assert P3 not in _tiles(page)


def _there_and_back(page, quick=False):
    """Undo to the first view and Redo to the last, each view of the user's once and in turn."""
    seen, end = [_tiles(page)], page.evaluate(IDX)
    while page.evaluate(IDX) > 0:
        _press(page, "view-undo", -1)
        seen.append(_tiles(page))
    if quick:
        page.wait_for_function(CAN, arg="view-redo", timeout=20000)
        page.evaluate(QUICK, len(seen) - 1)
    else:
        for view in reversed(seen[:-1]):
            _press(page, "view-redo", 1)
            assert _tiles(page) == view
    _wait(page, lambda: page.evaluate(IDX) == end and _tiles(page) == seen[0], "Redo reaches the user's last change")
    page.wait_for_function(REDO_OFF, timeout=20000)


@pytest.mark.parametrize("quick", [False, True], ids=["one by one", "pressed quickly"])
@DURING
@EARLIER
def test_redo_reaches_what_the_user_did_after_the_second_discard(server, browser, earlier, during, quick):  # noqa: F811
    ctx, page, mock = _previewed(server, browser, earlier=earlier)
    since = len(mock.views)
    if during:
        _close_p1(page)
    _discard_twice(page)
    _close_p1(page)
    _there_and_back(page, quick)
    assert _holding(page) == [] and not _open_in_uploads(mock, P3, since)
    ctx.close()


@pytest.mark.parametrize("quick", [False, True], ids=["one by one", "pressed quickly"])
def test_redo_passes_over_two_discarded_previews(server, browser, quick):  # noqa: F811
    ctx, page, mock = _previewed(server, browser, earlier=True)
    since = len(mock.views)
    _discard_twice(page)
    page.click(f"{_card(page, mock.propose(_doc(CHANGED), dataset=server[1]))} button:has-text('Preview')")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", timeout=20000)
    page.wait_for_function("() => history.state.azPreview", timeout=20000)
    _discard_in_place(page)      # the first preview's step has still not come
    _close_p1(page)
    _there_and_back(page, quick)
    assert _holding(page) == [] and not _open_in_uploads(mock, P3, since)
    ctx.close()


@DURING
@EARLIER
def test_redo_ends_before_a_preview_that_was_discarded_as_usual(server, browser, earlier, during):  # noqa: F811
    """What stands behind the user's entry is the proposal's alone, with what was changed in it."""
    ctx, page, _ = _previewed(server, browser, earlier=earlier)
    if during:
        _close_p1(page)
    _discard(page)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED), "the user's view")
    at = page.evaluate(IDX)
    if earlier:
        _press(page, "view-undo", -1)
        assert _tiles(page) == [P1, P2]
        _press(page, "view-redo", 1)
        assert _tiles(page) == [P1]
    page.wait_for_function(REDO_OFF if earlier else OFF, timeout=20000)
    page.click("#view-redo", force=True)
    expect_stays(lambda: page.evaluate(IDX) == at and _tiles(page) == [P1] and page.evaluate(REDO_OFF), "Redo opens no preview", page=page, seconds=2.0)
    _close_p1(page)
    _there_and_back(page)
    ctx.close()


def test_redo_names_the_step_it_makes(server, browser):  # noqa: F811
    """Not the preview's, which is the next entry."""
    ctx, page, _ = _previewed(server, browser)
    _discard_twice(page)
    end = page.evaluate("() => history.state.azDid || null")
    _press(page, "view-undo", -1)
    def right():
        said = page.evaluate(REDO_SAYS)
        assert page.evaluate(CAN, "view-redo") and "agent proposal" not in said and (end in said if end else ":" not in said), (end, said)
        return True
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    expect_stays(right, "the button is painted a frame after the step: what it said while Undo passed over the preview does not count", page=page, seconds=2.0)
    ctx.close()


@pytest.mark.parametrize("record", ["kept", "lost"])
def test_redo_passes_over_the_preview_after_a_reload(server, browser, record):  # noqa: F811
    """What is known of the preview lives in the tab. Where it is lost no step is guessed: a step onto the preview is stepped out of."""
    ctx, page, _ = _previewed(server, browser, earlier=True)
    _discard_twice(page)
    _close_p1(page)
    end = page.evaluate(IDX)
    _press(page, "view-undo", -1)
    _press(page, "view-undo", -1)
    at = page.evaluate(IDX)
    if record == "lost":
        page.evaluate("() => sessionStorage.removeItem('annzarro.previewWall')")
    _reloaded(page)
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SETTLED) and page.evaluate(IDX) == at, "the view the reload was made on")
    if record == "kept":
        _press(page, "view-redo", 1)
        assert _tiles(page) == [P1]
        _press(page, "view-redo", 1)
        assert _tiles(page) == [] and page.evaluate(IDX) == end
    else:
        page.click("#view-redo", force=True)
        expect_stays(lambda: P3 not in _tiles(page), "no preview is opened", page=page, seconds=2.0)
        _wait(page, lambda: page.evaluate(IDX) == at and _tiles(page) == [P1], "still there")
    ctx.close()


def test_a_new_step_below_the_preview_ends_what_is_known_of_it(server, browser):  # noqa: F811
    """All ahead of the new step is gone. A preview that then stands in the same place, discarded as usual, is not passed over."""
    ctx, page, mock = _previewed(server, browser, earlier=True)
    _discard_twice(page)
    _press(page, "view-undo", -1)
    _press(page, "view-undo", -1)
    _close_p1(page)
    page.wait_for_function(REDO_OFF, timeout=20000)
    page.click(f"{_card(page, mock.propose(_doc(CHANGED), dataset=server[1]))} button:has-text('Preview')")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", timeout=20000)
    page.wait_for_function("() => history.state.azPreview", timeout=20000)
    at = page.evaluate(IDX)
    _discard(page)
    _wait(page, lambda: _tiles(page) == [P2] and page.evaluate(SETTLED) and page.evaluate(IDX) == at - 1, "the user's view")
    page.wait_for_function(REDO_OFF, timeout=20000)
    _there_and_back(page)
    ctx.close()


def test_redo_counts_from_where_a_late_step_ended(server, browser):  # noqa: F811
    ctx, page, _ = _previewed(server, browser, earlier=True)
    _discard_twice(page)
    _close_p1(page)
    end = page.evaluate(IDX)
    _press(page, "view-undo", -1)
    _press(page, "view-undo", -1)
    page.evaluate("() => setTimeout(window.landTheStep)")
    _wait(page, lambda: page.evaluate(IDX) == 0 and _tiles(page) == [P1, P2] and page.evaluate(SETTLED), "one view further back")
    for view in ([P1], [P1], []):
        _press(page, "view-redo", 1)
        assert _tiles(page) == view
    assert page.evaluate(IDX) == end
    ctx.close()


@DURING
def test_redo_goes_to_the_nearest_of_the_users_entries_behind_the_preview(server, browser, during):  # noqa: F811
    """The browser's own Forward onto the preview, whose step back out is slow: a change made meanwhile is written nearer to it than what stood there."""
    ctx, page, _ = _previewed(server, browser, earlier=True)
    if during:
        _close_p1(page)
    _discard_twice(page)
    _close_p1(page)
    _press(page, "view-undo", -1)
    _press(page, "view-undo", -1)
    at = page.evaluate(IDX)
    page.evaluate("() => { " + HELD_STEP + " history.forward(); }")
    page.wait_for_function(f"(at) => ({IDX})() === at + 1 && history.state.azPreview && window.landTheStep", arg=at, timeout=20000)
    page.click(f".tile[data-tile-id='{P1}'] .tile-close")
    page.wait_for_function(f"(at) => ({IDX})() === at + 2 && !history.state.azPreview", arg=at, timeout=45000)
    _press(page, "view-undo", -1)
    assert page.evaluate(IDX) == at and _tiles(page) == [P1]
    _press(page, "view-redo", 1)
    assert page.evaluate(IDX) == at + 2 and _tiles(page) == []
    ctx.close()
