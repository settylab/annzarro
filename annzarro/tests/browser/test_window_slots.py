"""One autosave slot per window (design-desktop-shell.md, A2).

Two tabs of one browser used to share a single autosave key and took turns writing it;
a reload restored whichever tab wrote last. Each window now writes only its own slot
(`annzarro_autosave:<WID>`, WID in its sessionStorage):

1. two tabs never overwrite each other;
2. a reload restores its own tab, whichever tab wrote last;
3. closing one tab makes its session the other's last session (Restore last session on
   the welcome screen), and a live tab's slot is never offered.

Headless Chromium on the committed 200-cell fixture. Needs Playwright with Chromium; skipped
otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json

from annzarro.tests.browser.autosave_slots import OWN_AUTOSAVE
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.browser.test_crash_restore import (  # noqa: F401  (fixtures)
    _drawn, _link, browser, server, until,
)


def _tab(context, root, pid, errors):
    page = context.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(_link(root, ids=(pid,)))
    _drawn(page, pid)
    # the autosave interval is 300 ms: this window's slot holds its panel
    until(page, f"() => {{ const s = {OWN_AUTOSAVE}; return !!s && s.includes('{pid}'); }}")
    return page


def _own_panels(page):
    return sorted(json.loads(page.evaluate(f"() => {OWN_AUTOSAVE}"))["panelConfigs"])


def test_two_tabs_do_not_overwrite_each_other_and_a_reload_restores_its_own(server, browser):
    context = browser.new_context(viewport={"width": 1200, "height": 900})
    errors = []
    try:
        a = _tab(context, server, "cell-plot-a", errors)
        b = _tab(context, server, "cell-plot-b", errors)
        wids = [p.evaluate("() => sessionStorage.getItem('annzarro_window')") for p in (a, b)]
        assert wids[0] and wids[1] and wids[0] != wids[1], wids
        # several autosave ticks later each slot still holds only its own plot
        expect_stays(lambda: _own_panels(a) == ["cell-plot-a"] and _own_panels(b) == ["cell-plot-b"],
                     "a negative claim: nothing may write another window's slot, however many autosave ticks pass", page=a, seconds=1.5)
        assert _own_panels(a) == ["cell-plot-a"] and _own_panels(b) == ["cell-plot-b"]
        keys = a.evaluate("() => Object.keys(localStorage).filter(k => k.startsWith('annzarro_autosave'))")
        assert sorted(keys) == sorted(f"annzarro_autosave:{w}" for w in wids), keys
        # both are live: neither is offered as a last session to the other
        assert a.evaluate("async () => { await window.sessionManager.sweepLastSessions(); return window.sessionManager.lastSessions().length; }") == 0
        assert b.evaluate("() => window.sessionManager.lastSessions().length") == 0
        # b wrote last; a reload of a still restores a, not b
        a.reload()
        _drawn(a, "cell-plot-a")
        assert a.locator('.tile[data-tile-id="cell-plot-b"]').count() == 0
        assert a.evaluate("() => sessionStorage.getItem('annzarro_window')") == wids[0]
        assert not errors, errors
    finally:
        context.close()


def test_closing_a_tab_makes_its_session_the_others_last_session(server, browser):
    context = browser.new_context(viewport={"width": 1200, "height": 900})
    errors = []
    try:
        a = _tab(context, server, "cell-plot-a", errors)
        b = _tab(context, server, "cell-plot-b", errors)
        b.close()
        # b's lock is released with its page: its slot is dead and moves into the history when a looks
        until(a, """async () => {
            await window.sessionManager.sweepLastSessions();
            return window.sessionManager.lastSessions().some(e => Object.keys(e.session.panelConfigs).join() === 'cell-plot-b');
        }""", timeout=30)
        assert a.evaluate("() => Object.keys(localStorage).filter(k => k.startsWith('annzarro_autosave:')).length") == 1
        assert _own_panels(a) == ["cell-plot-a"]
        assert not errors, errors
    finally:
        context.close()
