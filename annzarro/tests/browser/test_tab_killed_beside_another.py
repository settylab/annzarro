"""A reloaded tab that crashed before its first autosave, while another tab draws: held back at every reload.

There is one restore marker for all tabs, so the other tab's stands in the place of the crashed one's. The crashed tab's own copy
(session-marker.js drawingNote) still names the session it was drawing again (last-sessions.js unfinishedKeys): this needs both.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from annzarro.tests.browser.killed_tab import (  # noqa: F401  (ctx, server: fixtures)
    DRAWING, HOLD, OTHER, KilledTab, ctx, drawing, drawn, held_back, server)
from annzarro.tests.browser.test_tab_killed import MARKER_PAGE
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
