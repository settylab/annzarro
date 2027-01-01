"""A reloaded tab that crashed before its first autosave: no later reload opens the last session by itself (last-sessions.js unfinishedKeys).

The mark "did not finish" goes to the session of the page that ended. That page had saved none, so the session it was drawing again, its
tab's earlier one, stayed unmarked: the first reload held the view back and the second opened it. The renderer is really killed
(killed_tab.py), and the marker is made older than MARKER_LIVE_MS, so this holds however soon a crash is told.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from annzarro.tests.browser.autosave_slots import OWN_AUTOSAVE
from annzarro.tests.browser.killed_tab import (  # noqa: F401  (ctx, server: fixtures)
    A, DRAWING, HOLD, OTHER, QUIET, KilledTab, ctx, drawn, held_back, link_to, server)

SAVED_BY = f"() => (JSON.parse({OWN_AUTOSAVE} || '{{}}')).page || null"
DRAWN_WHOLE = f"() => ({QUIET})() && !!document.querySelector('.tile[data-tile-id=\"{A}\"] .js-plotly-plot .main-svg')"
UNFINISHED = "window.sessionManager.lastSessions().map((e) => !!e.unfinished)"
UNFINISHED_LINKS = "window.sessionManager.lastSessions().map((e) => [!!e.session.fromLink, !!e.unfinished])"


def _saved(page):
    """The page's id, once its autosave is written."""
    page.wait_for_function(f"() => ({SAVED_BY})() === history.state.azPage")
    return page.evaluate(SAVED_BY)


def _killed_a_while_ago(ctx, server, page):
    tab = KilledTab(page)
    other = ctx.new_page()
    other.goto(server[0] + "/static/css/styles.css")
    other.evaluate("""() => { const m = JSON.parse(localStorage.getItem('annzarro_restoring')); m.at = m.beat = Date.now() - 60000;
        localStorage.setItem('annzarro_restoring', JSON.stringify(m)); }""")
    other.close()
    return tab


def test_the_second_reload_after_the_crash_is_held_back_too(ctx, server):
    page = drawn(ctx, server)
    first = _saved(page)
    page.evaluate(HOLD)
    page.reload()
    page.wait_for_function(DRAWING)
    assert page.evaluate(SAVED_BY) == first, "the reloaded page has saved nothing yet"
    tab = _killed_a_while_ago(ctx, server, page)
    held_back(tab.reload())
    held_back(tab.reload())
    assert tab.value(UNFINISHED) == [True], "the session is offered as one that did not finish"


def test_a_session_the_crashed_page_was_not_drawing_keeps_its_good_name(ctx, server):
    """Another link was opened in the tab and crashed it: the tab's earlier session had been drawn whole."""
    page = drawn(ctx, server)
    first = _saved(page)
    page.evaluate(HOLD)
    page.goto(link_to(server, OTHER))
    page.wait_for_function(DRAWING)
    assert page.evaluate(SAVED_BY) == first
    tab = _killed_a_while_ago(ctx, server, page)
    held_back(tab.reload())
    assert tab.value(UNFINISHED_LINKS) == [[True, True], [False, False]], "the link is offered as one that did not finish; the session keeps its good name"


def test_a_link_pasted_over_the_view_that_crashes_the_tab_leaves_the_session_its_good_name(ctx, server):
    """A link to the same dataset changes the fragment only, and the page reloads itself to show it: a reload, but not of the same view."""
    page = drawn(ctx, server)
    first = _saved(page)
    page.evaluate(HOLD)
    page.evaluate("(url) => { window.beforeTheLink = true; location.href = url; }", link_to(server, ids=("cell-plot-B",)))
    page.wait_for_function(f"() => !window.beforeTheLink && ({DRAWING})()")
    assert page.evaluate("() => performance.getEntriesByType('navigation')[0].type") == "reload"
    assert page.evaluate(SAVED_BY) == first
    tab = _killed_a_while_ago(ctx, server, page)
    held_back(tab.reload())
    assert tab.value(UNFINISHED_LINKS) == [[True, True], [False, False]], "the link is offered as one that did not finish; the session keeps its good name"


def test_a_session_drawn_whole_again_is_not_named_by_a_later_draw(ctx, server):
    page = drawn(ctx, server)
    first = _saved(page)
    kept = page.evaluate(f"() => {OWN_AUTOSAVE}")
    page.evaluate("() => { window.beforeTheReload = true; }")
    page.reload()
    page.wait_for_function(f"() => !window.beforeTheReload && ({DRAWN_WHOLE})()")
    # as if this page had saved nothing yet: the tab's autosave is the earlier page's
    got = page.evaluate("""(kept) => { const s = window.sessionManager; s.holdAutosave(); localStorage.setItem(s.ownSlotKey(), kept);
        s.beginRestore('switch'); return [s.loadFromLocalStorage().page, s.restoreMarker().again || null]; }""", kept)
    assert got == [first, None]
