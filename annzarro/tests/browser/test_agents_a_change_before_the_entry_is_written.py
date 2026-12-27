"""A change made in a proposal before the entry of its opening has had its last write, as on a slow computer: it is part of that entry. Back, Discard and Undo
bring the user's own view, and Keep keeps the change with the proposal.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json
import re

import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.test_agents_a_write_that_waited import BAR, CHANGE, KINDS, MARK, OPACITY, WHOSE, _is_the_users, _of_the_proposal
from annzarro.tests.browser.test_agents_late_step_out import LEAVES, LEAVES_ALONE
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (`server` and `browser` are fixtures)
    ONE, P1, SETTLED, _card, _doc, _open, _reloaded, _sharing, _tiles, _wait, browser, server)

#: the user's change: no part of a longer number, as the time of a save is (30.412)
CHANGED_TO = re.compile(r"(?<!\d)0\.41(?!\d)")
#: from the push of the preview's entry its panels count as still drawing, which puts the write after the opening off, until `drawn`. `entry`: what was written
#: of that entry; `written`: every address written without a proposal's mark
STILL_DRAWING = """() => { const session = window.sessionManager, marker = session.restoreMarker; let drawing = false; window.entry = []; window.written = [];
    window.drawn = () => { drawing = false; };
    session.restoreMarker = () => (drawing ? { ...(marker() || {}), hold: 1 } : marker());
    for (const name of ['pushState', 'replaceState']) { const write = history[name].bind(history);
        history[name] = (state, title, url) => { if (state && state.azPreview) { if (!window.entry.length) drawing = true; window.entry.push(name); }
            else if (url) window.written.push(new URL(url, location.href).href);
            return write(state, title, url); }; } }"""
#: the change, the end of the drawing and the press in one turn of the page, or as soon as the button is there
CHANGE_AND_PRESS = """([way, bar]) => { window.before = [...window.entry]; (CHANGE)(0.41); window.drawn();
    if (way === 'Back') { history.back(); return; }
    const press = () => { const b = way === 'Undo' ? document.getElementById('view-undo') : [...document.querySelectorAll(`${bar} button`)].find((x) => x.textContent.includes(way));
        if (b && !b.disabled && b.getAttribute('aria-disabled') !== 'true') b.click(); else setTimeout(press, 5); };
    press(); }""".replace("CHANGE", CHANGE)


@pytest.mark.parametrize("way", ["Back", "Discard", "Undo", "Keep"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_change_before_the_last_write_of_the_previews_entry(server, browser, kind, way):  # noqa: F811
    _, a, b = server
    mock = _sharing(a)
    mock.grants = [grant(datasets=[a, b], see_view=True)]
    ctx, page = _open(browser, server, mock, ONE)
    _wait(page, lambda: len(mock.views) > 0, "the user's own view is uploaded first")
    page.evaluate("async () => { await window.sessionManager.saveToLocalStorage(); }")
    since = len(mock.views)
    card = _card(page, mock.propose(_doc(KINDS[kind]), dataset=a))
    page.evaluate(STILL_DRAWING)
    page.click(f"{card} button:has-text('Preview')")
    _wait(page, lambda: page.evaluate(MARK) and _of_the_proposal(page, mock, since), "the proposal is on screen")
    page.evaluate(CHANGE_AND_PRESS, [way, BAR])
    assert page.evaluate("() => window.before") == ["pushState"], "the change came before the entry's last write"
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    if way == "Keep":
        for place in ("address", "autosave"):
            _wait(page, lambda: CHANGED_TO.search(json.dumps(page.evaluate(LEAVES_ALONE)[place])), f"the change is in the {place}", timeout=40)
        assert not page.evaluate(MARK) and "address" in {found.split(":")[0] for found in _of_the_proposal(page, mock, since)}
        _reloaded(page)
        _wait(page, lambda: page.evaluate(SETTLED), "the page is open again")
        assert page.evaluate(OPACITY) == 0.41 and _of_the_proposal(page, mock, since)
    else:
        _wait(page, lambda: _tiles(page) == [P1] and not page.evaluate(MARK) and not page.evaluate(WHOSE), "the user's view stands")
        assert not CHANGED_TO.search(json.dumps(page.evaluate(LEAVES))), "a change in a proposal goes with it"
        _is_the_users(page, mock, since)
    ctx.close()
