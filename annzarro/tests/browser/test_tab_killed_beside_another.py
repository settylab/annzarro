"""A tab that crashed beside another one: what the other tab does to the one restore marker there is for all tabs.

A reloaded tab that crashed before its first autosave, while another tab draws, is held back at every reload. There is one restore marker for all tabs, so the other tab's stands in the place of the crashed one's. The crashed tab's own copy
(session-marker.js drawingNote) still names the session it was drawing again (last-sessions.js unfinishedKeys): this needs both.
Without Web Locks (a plain http address) there is no such copy, and the marker alone tells of the crash: a tab that finishes drawing must
leave it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from annzarro.tests.browser.killed_tab import (  # noqa: F401  (ctx, server: fixtures)
    DRAWING, HOLD, OTHER, KilledTab, ctx, drawing, drawn, held_back, server)
from annzarro.tests.browser.test_tab_killed import MARKER_PAGE, NO_LOCKS
from annzarro.tests.browser.test_tab_killed_twice import SAVED_BY, UNFINISHED, _saved


def test_the_second_reload_is_held_back_too_while_another_tab_draws(ctx, server):
    page = drawn(ctx, server)
    first = _saved(page)
    other = drawing(ctx, server, OTHER)
    theirs = other.evaluate("() => window.sessionManager.restoreMarker().page")
    page.evaluate(HOLD)
    page.evaluate("() => { window.beforeTheReload = true; }")
    page.reload()
    page.wait_for_function(f"() => !window.beforeTheReload && ({DRAWING})()")
    assert page.evaluate(SAVED_BY) == first, "the reloaded page has saved nothing yet"
    tab = KilledTab(page)
    other.evaluate("() => window.sessionManager.beginRestore('switch')")        # writes its marker, as at every beat
    held_back(tab.reload())
    held_back(tab.reload())
    assert tab.value(UNFINISHED) == [True], "the session is offered as one that did not finish"
    assert other.evaluate(MARKER_PAGE) == theirs, "a live tab keeps its marker"


#: init script: no marker is refreshed, so the one that stands is the one written last
NO_BEAT = """(() => { const every = window.setInterval.bind(window);
  window.setInterval = (fn, ms, ...more) => (ms === 5000 ? 0 : every(fn, ms, ...more)); })()"""
#: the marker that stands, if any, is older than a live tab's
AGED = """() => { const m = JSON.parse(localStorage.getItem('annzarro_restoring')); if (!m) return; m.at = m.beat = Date.now() - 60000;
  localStorage.setItem('annzarro_restoring', JSON.stringify(m)); }"""


def test_without_web_locks_a_tab_that_finishes_leaves_the_marker_by_which_a_crash_is_told(ctx, server):
    ctx.add_init_script(NO_LOCKS)
    ctx.add_init_script(NO_BEAT)
    other = drawn(ctx, server, OTHER)
    page = drawing(ctx, server)
    other.evaluate("() => window.sessionManager.beginRestore('switch')")
    page.evaluate("() => window.sessionManager.beginRestore('switch')")     # writes its marker, as at every beat
    other.evaluate("() => window.sessionManager.endRestore()")
    other.wait_for_function("() => !window.sessionManager.restoreMarker()")
    tab = KilledTab(page)
    other.evaluate(AGED)
    held_back(tab.reload())
