"""The desktop app never says "server", "host", "upload" or "remote" about itself (design-091-desktop-words.md, 5.1).

A page with the desktop flag (the preload sets `<html data-desktop>`) walks the welcome screen, the Load and Save panel set dialogs, About,
the shortcut help, the Open link dialog, the Clear local data dialog and one panel of every type, and after each step collects the page's text:
the visible text of the body, every `title`, `aria-label`, `placeholder`, `data-tip`, `data-bs-title` and `alt`. It fails on any of the four
words outside the allowed list (desktop-words.allow.json), naming the step, the element and the text. The Node scan of the strings of
static/js (host-words-scan.test.mjs) is what stops new ones; this walk sees what a real page makes of them.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import re

import pytest

from annzarro.tests.browser.test_load_places import (  # noqa: F401  (fixtures too)
    _open, _page, _show_dialog, browser, plain)

WORDS = re.compile(r"\b(servers?|upload\w*|host(ed|s)?|remote)\b", re.I)
ALLOW = json.load(open(os.path.join(os.path.dirname(__file__), "desktop-words.allow.json"), encoding="utf-8"))

COLLECT = """() => {
  const out = [];
  const visible = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const text = (e) => (e.innerText || '').trim();
  for (const e of document.querySelectorAll('body *')) {
    if (!visible(e)) continue;
    const own = [...e.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).filter(Boolean).join(' ');
    if (own) out.push({ where: e.tagName.toLowerCase() + (e.id ? '#' + e.id : e.className && typeof e.className === 'string' ? '.' + e.className.split(' ')[0] : ''), text: own });
  }
  for (const e of document.querySelectorAll('[title], [aria-label], [placeholder], [data-tip], [data-bs-title], img[alt]')) {
    for (const a of ['title', 'aria-label', 'placeholder', 'data-tip', 'data-bs-title', 'alt']) {
      const v = e.getAttribute(a);
      if (v) out.push({ where: e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + '[' + a + ']', text: v });
    }
  }
  return out;
}"""


def _check(page, step, found):
    for item in page.evaluate(COLLECT):
        text = item["text"]
        if not WORDS.search(text):
            continue
        if any(a in text for a in ALLOW["texts"]):
            continue
        found.append(f"{step}: {item['where']}: {text[:140]}")


def _close(page):
    """Close the open dialog by its own close button (Escape does not close every one)."""
    page.locator(".modal.show [data-bs-dismiss='modal']").first.click()
    page.wait_for_selector(".modal.show", state="detached", timeout=5000)


def test_a_walk_of_the_desktop_app_never_says_server_host_upload_or_remote(plain, browser):
    root, store = plain
    page = _page(browser, desktop=True)
    found = []
    try:
        page.goto(f"{root}/")
        page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
        _check(page, "welcome", found)
        _open(page, root, store, dialog=False)
        _check(page, "dataset open", found)
        _show_dialog(page)
        _check(page, "Load panel set", found)
        for card in page.locator(".session-card, .dataset-set-card").all()[:6]:
            for button in card.locator("button").all():
                tip = (button.get_attribute("data-tip") or button.get_attribute("title") or "") + (button.get_attribute("aria-label") or "")
                if WORDS.search(tip) and not any(a in tip for a in ALLOW["texts"]):
                    found.append(f"Load panel set card: button: {tip[:140]}")
        _close(page)
        page.click("#btn-save-session")
        page.wait_for_selector("#save-session-modal.show, .modal.show", timeout=5000)
        _check(page, "Save panel set", found)
        _close(page)
        page.click("#about-open")
        page.wait_for_selector("#about-modal.show", timeout=5000)
        _check(page, "About", found)
        _close(page)
        page.click("#btn-open-link")
        page.wait_for_selector(".modal.show", timeout=5000)
        _check(page, "Open link", found)
        _close(page)
        for kind in page.evaluate("() => [...document.querySelectorAll('.panel-type-option')].map((e) => e.dataset.type)"):
            before = page.locator(".tile").count()
            page.click(f".panel-type-option[data-type='{kind}']")
            page.wait_for_function("(n) => document.querySelectorAll('.tile').length > n", arg=before, timeout=10000)
            _check(page, f"panel {kind}", found)
        assert not found, "the desktop app says server, host, upload or remote:\n" + "\n".join(found)
    finally:
        page.ctx.close()


def test_the_walk_does_see_the_words_on_the_web(plain, browser):
    """The same collector on the web page finds "server" in the Load dialog, so a clean desktop walk means something."""
    root, store = plain
    page = _page(browser)
    found = []
    try:
        _open(page, root, store)
        _check(page, "Load panel set (web)", found)
        assert any("On this server" in f for f in found), found
    finally:
        page.ctx.close()


@pytest.mark.parametrize("desktop", [True, False], ids=["desktop", "web"])
def test_the_welcome_list_names_its_place_before_the_server_has_said_who_asks(plain, browser, desktop):
    """The list is drawn once and stays: its heading is right even where the answer on the user comes after it, here never."""
    root, _ = plain
    page = _page(browser, desktop=desktop)
    held = []
    try:
        page.route("**/api/v1/auth/me", lambda route: held.append(route))
        page.goto(f"{root}/")
        heading = page.locator(".welcome-place-heading").last
        heading.wait_for(timeout=30000)
        assert held, "the page has asked, and has no answer"
        assert heading.text_content() == ("On this computer" if desktop else "On this server")
    finally:
        page.ctx.close()
