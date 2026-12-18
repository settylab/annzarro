"""The page's side of the desktop menu: window.annzarro.run, leave, viewUrl and the menu button.

The desktop app's main process calls `window.annzarro.run(command, arg)` for menu items and
shows the native menu as a popup under the page's menu button (`window.api.showMenu(rect)`),
on Windows and Linux only. A stub `window.api` stands in for the preload.

Headless Chromium on the committed 200-cell fixture. Needs Playwright with Chromium; skipped
otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import time

import pytest

from annzarro.tests.browser.test_crash_restore import (  # noqa: F401  (fixtures)
    _drawn, _link, browser, server, until,
)

API = """window.__menu = [];
window.api = { platform: %r, %s };"""


def _page(browser, platform=None, show_menu=True):
    context = browser.new_context(viewport={"width": 1400, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    if platform:
        body = "showMenu: (rect) => { window.__menu.push(rect); }" if show_menu else "other: 1"
        page.add_init_script(API % (platform, body))
    return context, page, errors


def _hide(page, selector):
    """Close a dialog the way its own close does (a key press needs the focus inside it); a hide is ignored while it fades in, so ask until it is gone."""
    until(page, """(s) => { const el = document.querySelector(s);
        if (!el.classList.contains('show')) return true;
        try { bootstrap.Modal.getInstance(el).hide(); } catch { /* not shown yet */ }
        return false; }""", selector, timeout=15)
    page.wait_for_selector(selector, state="hidden", timeout=10000)


@pytest.mark.parametrize("platform,show_menu,shown", [
    (None, True, False),          # a browser: no window.api
    ("darwin", True, False),      # macOS has its menu bar
    ("win32", False, False),      # a preload without showMenu
    ("win32", True, True),
    ("linux", True, True),
])
def test_the_menu_button_is_shown_on_desktop_windows_and_linux_only(server, browser, platform, show_menu, shown):
    context, page, errors = _page(browser, platform, show_menu)
    try:
        page.goto(server + "/")
        page.wait_for_function("() => window.annzarro && window.annzarro.run")
        button = page.locator("#btn-app-menu")
        assert button.is_visible() == shown
        if shown:
            assert button.get_attribute("aria-haspopup") == "menu"
        assert not errors, errors
    finally:
        context.close()


def test_the_menu_button_and_f10_ask_for_the_native_menu_under_the_button(server, browser):
    context, page, errors = _page(browser, "win32")
    try:
        page.goto(server + "/")
        page.locator("#btn-app-menu").wait_for(state="visible", timeout=30000)
        box = page.locator("#btn-app-menu").bounding_box()
        page.click("#btn-app-menu")
        calls = page.evaluate("() => window.__menu")
        assert len(calls) == 1, calls
        assert abs(calls[0]["x"] - box["x"]) <= 1 and abs(calls[0]["y"] - (box["y"] + box["height"])) <= 1, (calls, box)
        assert page.get_attribute("#btn-app-menu", "aria-expanded") == "false"
        page.keyboard.press("F10")
        until(page, "() => window.__menu.length === 2")
        assert not errors, errors
    finally:
        context.close()


def test_run_takes_the_menu_commands_and_says_so(server, browser):
    context, page, errors = _page(browser)
    try:
        page.goto(_link(server, ids=("cell-plot-a",)))
        _drawn(page, "cell-plot-a")
        run = "(a) => window.annzarro.run(...a)"
        assert page.evaluate(run, ["nothing"]) is False
        assert page.evaluate(run, ["about"]) is True
        page.wait_for_selector("#about-modal.show", timeout=10000)
        _hide(page, "#about-modal")
        assert page.evaluate(run, ["shortcuts"]) is True
        page.wait_for_selector("#keyboard-shortcuts-modal.show", timeout=10000)
        _hide(page, "#keyboard-shortcuts-modal")
        assert page.evaluate(run, ["save-panel-set"]) is True
        page.wait_for_selector("#session-modal.show", timeout=10000)
        _hide(page, "#session-modal")
        assert page.evaluate(run, ["add-panel", "cell-table"]) is True
        page.wait_for_selector('.tile[data-tile-id^="cell-table"]', timeout=30000)
        assert page.evaluate(run, ["add-panel", "no-such-panel"]) is False
        assert page.evaluate(run, ["close-all-panels"]) is True
        assert not errors, errors
    finally:
        context.close()


def test_leave_and_view_url_answer_with_the_address_of_the_view(server, browser):
    context, page, errors = _page(browser)
    try:
        page.goto(_link(server, ids=("cell-plot-a",)))
        _drawn(page, "cell-plot-a")
        url = page.evaluate("() => window.annzarro.viewUrl()")      # the share link's encoding: a view, no local path
        assert "#view=" in url and "dataset_path=" in url, url
        assert page.evaluate("async () => { const s = await window.annzarro.viewUrl(); return s.includes('\"abs\"'); }") is False
        started = time.time()
        left = page.evaluate("() => window.annzarro.leave()")
        assert time.time() - started < 1.0, "leave resolves within the shell's cap"
        assert left == page.url and "#view=" in left
        # the final autosave was written for this window
        assert page.evaluate("() => Object.keys(localStorage).some(k => k.startsWith('annzarro_autosave:'))")
        assert not errors, errors
    finally:
        context.close()


def test_escape_closes_the_shortcuts_dialog_a_menu_command_opened(server, browser):
    """The menu opens the dialog from outside the page (no click on it): the key still closes it when the page has the focus."""
    context, page, errors = _page(browser)
    try:
        page.goto(server + "/")
        page.wait_for_function("() => window.annzarro && window.annzarro.run")
        assert page.evaluate("() => window.annzarro.run('shortcuts')") is True
        page.wait_for_selector("#keyboard-shortcuts-modal.show", timeout=10000)
        until(page, "() => document.getElementById('keyboard-shortcuts-modal').contains(document.activeElement)", timeout=10)
        page.keyboard.press("Escape")
        page.wait_for_selector("#keyboard-shortcuts-modal", state="hidden", timeout=10000)
        # and its own close button, which needs no focus at all
        assert page.evaluate("() => window.annzarro.run('shortcuts')") is True
        page.wait_for_selector("#keyboard-shortcuts-modal.show", timeout=10000)
        page.locator("#keyboard-shortcuts-modal .modal-footer button").click()
        page.wait_for_selector("#keyboard-shortcuts-modal", state="hidden", timeout=10000)
        assert not errors, errors
    finally:
        context.close()
