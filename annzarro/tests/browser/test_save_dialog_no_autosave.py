"""The Save panel set dialog offers saved sets to overwrite, never the autosaved ones.

An autosaved session (the last sessions kept in this browser) is loaded from the Load dialog and rewritten by the browser
itself; Save must not list it as a name to overwrite. Typing a name an autosave carries ("Autosave") saves a NEW set under
that name, with no Overwrite step, and leaves the autosave as it was.

Needs Playwright with Chromium (see test_panel_set_loads_closed.py).
"""
import json

from annzarro.tests.browser.test_autosave_download import (  # noqa: F401  (the fixtures)
    _autosaved_in_another_page, AUTOSAVE_KEY, CARD, _build, _settled, browser, server, playwright,
)

SUGGESTION = "#session-suggestions .session-suggestion"


def _close_dialog(page):
    page.click("#session-cancel-btn")
    page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null")
    page.wait_for_selector(".modal-backdrop", state="detached")


def _open_save(page):
    page.click("#btn-save-session")
    page.locator("#session-name").wait_for(state="visible", timeout=30000)
    page.wait_for_function("() => document.querySelectorAll('#session-suggestions .session-suggestion').length > 0",
                           timeout=30000)


def test_save_lists_only_saved_sets_and_load_lists_both(server, browser):
    ctx, page, ids, seen = _autosaved_in_another_page(browser, server, saved_set="user-kept-set")
    try:
        # Load lists the autosaved session and the saved set
        page.locator("#session-grid .session-card[data-session-name='user-kept-set']").wait_for(timeout=30000)
        assert page.locator(CARD).count() >= 1
        _close_dialog(page)
        _build(page)      # this page has panels to save
        _settled(page)
        # Save lists the saved set only, and typing its name arms Overwrite
        _open_save(page)
        names = page.locator(SUGGESTION).all_inner_texts()
        assert "user-kept-set" in names, names
        assert not [n for n in names if n.startswith("last-session")], names
        page.fill("#session-name", "user-kept-set")
        page.click("#btn-confirm-session")
        page.wait_for_function("() => document.getElementById('btn-confirm-session').textContent === 'Overwrite'")
    finally:
        ctx.close()


def test_typing_an_autosaves_name_saves_a_new_set(server, browser):
    ctx, page, ids, seen = _autosaved_in_another_page(browser, server, saved_set="user-second-set")
    try:
        _close_dialog(page)
        _build(page)      # this page has panels to save
        _settled(page)
        before = page.evaluate("localStorage.getItem('annzarro_last_sessions')")
        _open_save(page)
        page.fill("#session-name", "Autosave")
        page.click("#btn-confirm-session")
        # no Overwrite step: the set is saved at once
        page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null", timeout=30000)
        page.wait_for_selector(".modal-backdrop", state="detached")
        listed = page.evaluate("async () => (await window.sessionManager.listSessions(false)).map(s => s.name)")
        assert "Autosave" in listed and "user-second-set" in listed, listed
        assert page.evaluate("localStorage.getItem('annzarro_last_sessions')") == before
    finally:
        ctx.close()
