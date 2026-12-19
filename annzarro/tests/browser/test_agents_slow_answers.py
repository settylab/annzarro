"""The agents' dialogs and menu while the server's reply is still on its way: what the user answered last holds, whenever the reply comes.
A reply is held in the page after the server has decided."""
import json
import os

import pytest

from annzarro.server.agent import owner
from annzarro.tests.browser import test_agents_page as tp
from annzarro.tests.browser.agents_mock import OWNER_KEY, AgentMock, grant
from annzarro.tests.browser.test_agents_page import browser, on_server  # noqa: F401

HOLD = """(() => { const real = window.fetch; window.__held = []; window.__hold = null; window.__early = false;
 window.fetch = async (...a) => { const url = String(a[0] && a[0].url || a[0]), hold = window.__hold && url.includes(window.__hold), early = window.__early;
   if (hold) window.__hold = null;
   const wait = () => new Promise(r => window.__held.push(r));
   if (hold && early) await wait();
   const reply = await real(...a); if (hold && !early) await wait(); return reply; }; })()"""
CANCEL, UNLOCK = ".agents-dialog button:has-text('Cancel')", ".agents-dialog .btn-primary"


class LevelMock(AgentMock):
    def answer(self, method, path, headers, body, url):
        if path.endswith("/level"):
            row = next(g for g in self.grants if g["id"] == path.split("/")[1])
            row.update(level=body["level"], level_page=body["page"])
            self.bump()
            return 200, {"level": body["level"], "level_page": body["page"]}, {}
        return super().answer(method, path, headers, body, url)


class OneDecision(AgentMock):
    """Only a pending agent can be denied, as the server has it (grants.py ``deny``)."""

    def answer(self, method, path, headers, body, url):
        row = next((g for g in self.grants if path == f"grants/{g['id']}/deny"), None)
        if row and row["status"] != "pending":
            return 409, {"error": "not_pending"}, {}
        return super().answer(method, path, headers, body, url)


def _hold(page, url, press, early=False):
    """Hold the next reply from ``url``, which ``press`` asks for; ``early``: hold the request, so that the server hears it late."""
    page.evaluate("([url, early]) => { window.__hold = url; window.__early = early; }", [url, early])
    press()
    page.wait_for_function("() => window.__held.length === 1", timeout=15000)


def _release(page):
    page.evaluate("() => { for (const r of window.__held.splice(0)) r(); return new Promise(r => setTimeout(r, 700)); }")


def _facts(page):
    return page.evaluate("""(key) => ({ token: localStorage.getItem(key) !== null, locked: document.getElementById('btn-agents').dataset.state === 'locked',
      panel: !!document.querySelector('#agents-panel:not([hidden])'), dialogs: document.querySelectorAll('.agents-dialog').length })""", tp.STORAGE_KEY)


LOCKED = {"token": False, "locked": True, "panel": False}


@pytest.fixture
def open_page(browser, on_server):  # noqa: F811
    contexts = []

    def open_it(mock, path="/"):
        ctx = tp._context(browser, mock)
        contexts.append(ctx)
        ctx.add_init_script(HOLD)
        if mock.token and mock.grants:
            key, token = json.dumps(tp.STORAGE_KEY), json.dumps(mock.token)
            ctx.add_init_script(f"if (!localStorage.getItem({key})) localStorage.setItem({key}, {token});")
        page = ctx.new_page()
        page.goto(on_server[0] + path)
        return page

    yield open_it
    for ctx in contexts:
        ctx.close()


@pytest.fixture
def asked(open_page):
    """The unlock dialog, open, with a good key in its field."""
    mock = AgentMock(owner=False)
    page = open_page(mock)
    tp._ready(page)
    _dialog(page)
    page.fill("#agents-unlock-key", OWNER_KEY)
    return page, mock


def _dialog(page):
    page.click("#btn-agents")
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'agents-unlock-key'")


@pytest.fixture
def panel(open_page):
    def make(mock, rows):
        mock.grants = rows
        page = open_page(mock, "/?dataset_path=" + os.path.join(tp.DATA_DIR, "fixture_small.zarr"))
        page.wait_for_selector("#dataset-button[data-state='open']", timeout=60000)
        tp._panel(page)
        return page
    return make


@pytest.mark.parametrize("how", [CANCEL, ".agents-dialog .btn-close", "Escape"], ids=["cancel", "cross", "escape"])
def test_a_cancel_while_the_key_is_checked_leaves_the_page_locked(asked, how):
    page, _ = asked
    _hold(page, "/agent/owner", lambda: page.click(UNLOCK))
    page.keyboard.press("Escape") if how == "Escape" else page.click(how)
    page.wait_for_selector(".agents-dialog", state="detached")
    _release(page)
    assert _facts(page) == {**LOCKED, "dialogs": 0}


def test_a_late_reply_does_not_unlock_the_page_behind_a_new_question(asked):
    page, _ = asked
    _hold(page, "/agent/owner", lambda: page.click(UNLOCK))
    page.click(CANCEL)
    page.wait_for_selector(".agents-dialog", state="detached")
    _dialog(page)
    _release(page)
    assert _facts(page) == {**LOCKED, "dialogs": 1}


def test_a_late_reply_does_not_end_the_unlock_by_a_second_key(asked):
    page, mock = asked
    _hold(page, "/agent/owner", lambda: page.click(UNLOCK))
    page.click(CANCEL)
    page.wait_for_selector(".agents-dialog", state="detached")
    _dialog(page)
    page.fill("#agents-unlock-key", owner.make_unlock_key(mock.app.config)[0])      # a key works once
    page.click(UNLOCK)
    page.wait_for_selector("#agents-panel:not([hidden])")
    _release(page)
    assert _facts(page) == {"token": True, "locked": False, "panel": True, "dialogs": 0}


def test_once_the_key_is_taken_the_dialog_is_gone_so_no_cancel_is_offered_that_would_not_hold(asked):
    """The state is read after the unlock: the page is unlocked by then, and says so whether or not the reply comes."""
    page, _ = asked
    _hold(page, "/agent/state", lambda: page.click(UNLOCK))
    page.wait_for_selector(".agents-dialog", state="detached")
    assert _facts(page)["token"]
    _release(page)
    assert _facts(page) == {"token": True, "locked": False, "panel": True, "dialogs": 0}


def test_a_second_unlock_waits_for_the_first(asked):
    page, mock = asked
    _hold(page, "/agent/owner", lambda: page.click(UNLOCK))
    page.click(UNLOCK)
    page.press("#agents-unlock-key", "Enter")
    page.evaluate("() => new Promise(r => setTimeout(r, 500))")
    assert page.text_content(".agents-dialog [role=alert]") == "" and len(mock.count("POST", "owner")) == 1
    _release(page)
    assert _facts(page) == {"token": True, "locked": False, "panel": True, "dialogs": 0}


def test_after_a_refused_key_the_right_one_unlocks(asked):
    page, _ = asked
    page.fill("#agents-unlock-key", "f" * 32)
    page.press("#agents-unlock-key", "Enter")
    page.wait_for_function("() => document.querySelector('.agents-dialog [role=alert]').textContent.includes('did not work')")
    page.fill("#agents-unlock-key", OWNER_KEY)
    page.press("#agents-unlock-key", "Enter")
    page.wait_for_selector(".agents-dialog", state="detached")
    assert _facts(page) == {"token": True, "locked": False, "panel": True, "dialogs": 0}


def test_ask_every_time_takes_back_a_level_that_is_still_being_sent(panel):
    mock = LevelMock()
    page = panel(mock, [grant("g1")])
    page.click(".agents-level summary")
    page.click("[data-focus-key='level-change-g1']")
    _hold(page, "/level", lambda: page.click(".session-card-ask button:has-text('Let it')"))
    page.click(".agents-level summary")
    page.click("[data-focus-key='level-ask-g1']")
    _release(page)
    assert [r["body"]["level"] for r in mock.count("POST", "/level")] == ["change", "ask", "ask"] and mock.grants[0]["level"] == "ask"


def _raise(page, early):
    page.click(".agents-level summary")
    page.click("[data-focus-key='level-change-g1']")
    _hold(page, "/level", lambda: page.click(".session-card-ask button:has-text('Let it')"), early=early)
    page.click(".agents-level summary")


def test_ask_every_time_holds_where_the_raise_reaches_the_server_after_it(panel):
    mock = LevelMock()
    page = panel(mock, [grant("g1")])
    _raise(page, early=True)
    page.click("[data-focus-key='level-ask-g1']")
    _release(page)
    assert [r["body"]["level"] for r in mock.count("POST", "/level")] == ["ask", "change", "ask"] and mock.grants[0]["level"] == "ask"


def test_the_level_shown_takes_back_a_wider_one_that_is_still_being_sent(panel):
    mock = LevelMock()
    page = panel(mock, [grant("g1")])
    page.click(".agents-level summary")
    page.click("[data-focus-key='level-add-g1']")
    page.click(".session-card-ask button:has-text('Let it')")
    page.wait_for_selector(".agents-level[data-level='add']")
    _raise(page, early=False)
    page.click("[data-focus-key='level-add-g1']")
    page.click(".session-card-ask button:has-text('Let it')")
    _release(page)
    assert mock.grants[0]["level"] == "add"


def test_a_deny_while_the_allow_is_sent_leaves_the_agent_without_access(panel):
    mock = OneDecision()
    page = panel(mock, [grant("g1", name="One", status="pending", datasets=[], scopes={})])
    page.click("[data-focus-key='review-g1']")
    page.wait_for_function("() => { const d = document.querySelector('.agents-dialog'); return d && d.contains(document.activeElement); }")
    page.wait_for_selector(".agents-dialog.show")
    _hold(page, "/allow", lambda: page.click(".agents-dialog [data-focus-key='allow-confirm']"))
    page.wait_for_selector(".agents-dialog", state="detached")
    page.click("[data-focus-key='deny-w-g1']")
    _release(page)
    assert [g["status"] for g in mock.grants if g["id"] == "g1"] in ([], ["revoked"])


def test_enter_twice_on_review_asks_one_question(panel):
    page = panel(AgentMock(), [grant("g1", name="One", status="pending", datasets=[], scopes={})])
    page.evaluate("() => { const b = document.querySelector(\"[data-focus-key='review-g1']\"); b.click(); b.click(); }")
    page.wait_for_selector(".agents-dialog.show")
    assert _facts(page)["dialogs"] == 1


def test_two_clicks_on_agents_open_one_unlock_dialog(open_page):
    page = open_page(AgentMock(owner=False))
    tp._ready(page)
    page.evaluate("() => { const b = document.getElementById('btn-agents'); b.click(); b.click(); }")
    page.wait_for_selector(".agents-dialog.show")
    assert _facts(page)["dialogs"] == 1


def test_a_dialog_whose_close_was_refused_still_takes_an_answer(asked):
    page, _ = asked
    page.evaluate("() => document.querySelector('.agents-dialog').addEventListener('hide.bs.modal', (e) => e.preventDefault(), { once: true })")
    page.click(CANCEL)
    page.click(UNLOCK)
    page.wait_for_selector(".agents-dialog", state="detached")
    assert _facts(page)["token"]
