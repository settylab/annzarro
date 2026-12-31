"""The agents' dialogs and menu while the server's reply is still on its way: what the user answered last holds, whenever the reply comes.
A reply is held in the page after the server has decided."""
import json
import os

import pytest

from annzarro.server.agent import owner
from annzarro.tests.browser import test_agents_page as tp
from annzarro.tests.browser.agents_mock import OWNER_KEY, AgentMock, grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_page import browser, on_server  # noqa: F401
from annzarro.tests.browser.waits import card_stood, dialog_open

HOLD = """(() => { const real = window.fetch; window.__held = []; window.__hold = null; window.__early = window.__lost = false; window.__still = null;
 window.fetch = async (...a) => { const url = String(a[0] && a[0].url || a[0]), hold = window.__hold && url.includes(window.__hold), early = window.__early, lost = window.__lost;
   if (hold) window.__hold = null;
   if (window.__still && /\\/state(\\?|$)/.test(url)) await new Promise(r => window.__still.push(r));
   const wait = () => new Promise(r => window.__held.push(r));
   if (hold && early) await wait();
   const reply = await real(...a); if (hold && !early) await wait(); if (hold && lost) throw new TypeError('Failed to fetch'); return reply; }; })()"""
CANCEL, UNLOCK = ".agents-dialog button:has-text('Cancel')", ".agents-dialog .btn-primary"


def _hold(page, url, press, early=False, lost=False):
    """Hold the next reply from ``url``, which ``press`` asks for; ``early``: hold the request, so that the server hears it late;
    ``lost``: the reply never reaches the page."""
    page.evaluate("([url, early, lost]) => { window.__hold = url; window.__early = early; window.__lost = lost; }", [url, early, lost])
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
    dialog_open(page)


@pytest.fixture
def panel(open_page):
    def make(mock, rows):
        mock.grants = rows
        page = open_page(mock, "/?dataset_path=" + os.path.join(tp.DATA_DIR, "fixture_small.zarr"))
        page.wait_for_selector("#dataset-button[data-state='open']", timeout=60000)
        tp._panel(page)
        if rows[0]["status"] == "allowed":
            show_part(page, "Agents")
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


@pytest.mark.parametrize("lost", [False, True], ids=["slow", "lost"])
def test_once_the_key_is_taken_the_page_is_unlocked_and_says_so(asked, lost):
    """The state is read after the unlock. Until it comes no Cancel is offered that would not hold, the button does not say locked, and a click
    on it asks no second time for a key; the panel then opens."""
    page, _ = asked
    _hold(page, "/agent/state", lambda: page.click(UNLOCK), lost=lost)
    page.wait_for_selector(".agents-dialog", state="detached")
    assert _facts(page) == {"token": True, "locked": False, "panel": False, "dialogs": 0}
    assert "locked" not in page.evaluate("() => { const b = document.getElementById('btn-agents'); return `${b.title} ${b.getAttribute('aria-label')}`; }").replace("unlocked", "")
    page.click("#btn-agents")
    _release(page)
    page.wait_for_selector("#agents-panel:not([hidden])", timeout=30000)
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
    mock = AgentMock()
    page = panel(mock, [grant("g1")])
    page.click("[data-focus-key='level-change-g1']")
    _hold(page, "/level", lambda: page.click(".session-card-ask button:has-text('Allow until this tab closes')"))
    page.click("[data-focus-key='level-ask-g1']")
    _release(page)
    assert _sent(mock) == ["change", "ask"] and mock.grants[0]["level"] == "ask" and _row(page) == "ask"


def _sent(mock):
    return [r["body"]["level"] for r in mock.count("POST", "/level")]


def _row(page):
    return page.get_attribute(".agents-level", "data-level")


def _raise(page, early):
    page.click("[data-focus-key='level-change-g1']")
    _hold(page, "/level", lambda: page.click(".session-card-ask button:has-text('Allow until this tab closes')"), early=early)


def test_ask_every_time_holds_where_the_raise_reaches_the_server_after_it(panel):
    mock = AgentMock()
    page = panel(mock, [grant("g1")])
    _raise(page, early=True)
    page.click("[data-focus-key='level-ask-g1']")
    _release(page)
    assert _sent(mock) == ["ask", "change"] and mock.grants[0]["level"] == "ask" and _row(page) == "ask"


def test_the_level_shown_takes_back_a_wider_one_that_is_still_being_sent(panel):
    mock = AgentMock()
    page = panel(mock, [grant("g1")])
    page.click("[data-focus-key='level-add-g1']")
    page.click(".session-card-ask button:has-text('Allow until this tab closes')")
    page.wait_for_selector(".agents-level[data-level='add']")
    page.evaluate("() => { window.__still = []; }")      # no state comes meanwhile: one that shows the wider choice takes the question down
    _raise(page, early=False)
    page.click("[data-focus-key='level-add-g1']")
    page.click(".session-card-ask button:has-text('Allow until this tab closes')")
    page.evaluate("() => { const held = window.__still; window.__still = null; for (const r of held) r(); }")
    _release(page)
    assert _sent(mock) == ["add", "change", "add"] and mock.grants[0]["level"] == "add" and _row(page) == "add"


def _choose(page, level, **hold):
    page.click(f"[data-focus-key='level-{level}-g1']")
    send = lambda: page.click(".session-card-ask button:has-text('Allow until this tab closes')")  # noqa: E731
    _hold(page, "/level", send, **hold) if hold else send()


@pytest.mark.parametrize("lost", [False, True], ids=["slow", "lost"])
@pytest.mark.parametrize("by", ["stop", "pause", "lock"])
def test_a_late_reply_raises_nothing_after_a_stop_a_pause_or_a_lock(panel, by, lost):
    mock = AgentMock()
    page = panel(mock, [grant("g1")])
    _choose(page, "add", lost=lost)
    page.wait_for_selector(".agents-level[data-level='add']")      # the state says so before the reply does
    _choose(page, "change")
    page.wait_for_selector(".agents-level[data-level='change']")
    if by == "pause":
        for now in ("Resume", "Pause"):
            page.click("[data-focus-key='pause-g1']")
            page.wait_for_selector(f"[data-focus-key='pause-g1']:has-text('{now}')")
    elif by == "lock":
        page.click("[data-focus-key='lock']")
        page.wait_for_selector("#btn-agents[data-state='locked']")
    else:
        mock.elsewhere("grants/g1/level", {"level": "ask", "page": "b" * 16})      # Stop, pressed in another tab
    if by == "lock":
        _dialog(page)
        page.fill("#agents-unlock-key", owner.make_unlock_key(mock.app.config)[0])
        page.click(UNLOCK)
        page.wait_for_selector("#agents-panel:not([hidden])")
    _release(page)
    assert _sent(mock) == ["add", "change"] and mock.grants[0]["level"] == "ask"


ALL = "[data-focus-key='pause-all']"
SAYS_RESUME_ALL = f"{ALL}:has-text('Resume all agents')"


def _all_paused(page, mock):
    assert mock.paused and len(mock.count("POST", "pause-all")) == 1, "one press, and all are paused"
    assert page.is_visible(SAYS_RESUME_ALL) and mock.grants[0]["level"] == "ask" and _row(page) == "ask"


@pytest.mark.parametrize("way", [{}, {"early": True}, {"lost": True}, {"early": True, "lost": True}], ids=["its reply is slow", "it is slow", "its reply is lost", "it is slow and its reply is lost"])
def test_a_wider_choice_still_on_its_way_raises_nothing_after_pause_all_agents(panel, way):
    mock = AgentMock()
    page = panel(mock, [grant("g1")])
    page.click("[data-focus-key='level-change-g1']")
    _hold(page, "/level", lambda: page.click(".session-card-ask button:has-text('Allow until this tab closes')"), **way)
    page.click(ALL)
    page.wait_for_selector(SAYS_RESUME_ALL)
    _release(page)
    _all_paused(page, mock)


@pytest.mark.parametrize("early", [False, True], ids=["its reply is slow", "it is slow"])
@pytest.mark.parametrize("level", ["ask", "add"])
def test_a_choice_in_another_tab_while_pause_all_agents_is_on_its_way_leaves_all_paused(panel, level, early):
    mock = AgentMock()
    page = panel(mock, [grant("g1")])
    _choose(page, "change")
    page.wait_for_selector(".agents-level[data-level='change']")
    _hold(page, "pause-all", lambda: page.click(ALL), early=early)
    if level == "add" and not early:          # the server has paused all already
        with pytest.raises(AssertionError, match="paused"):
            mock.elsewhere("grants/g1/level", {"level": level, "page": "b" * 16})
        mock.bump()
    else:
        mock.elsewhere("grants/g1/level", {"level": level, "page": "b" * 16})
    page.wait_for_selector(".agents-level[data-level='change']", state="detached")
    _release(page)
    page.wait_for_selector(SAYS_RESUME_ALL)
    _all_paused(page, mock)


def test_a_lost_raise_that_reaches_the_server_after_ask_every_time_raises_nothing(panel):
    mock = AgentMock()
    page = panel(mock, [grant("g1")])
    _choose(page, "change", early=True, lost=True)
    page.click("[data-focus-key='level-ask-g1']")
    _release(page)
    assert _sent(mock) == ["ask", "change"] and mock.grants[0]["level"] == "ask" and _row(page) == "ask"
    note = page.text_content("#agents-panel .dialog-note")
    assert "may or may not have arrived" in note and page.locator("#agents-panel .dialog-note").count() == 1


def test_a_tick_at_values_leaves_the_images_choice_alone(panel):
    """The row may still show the choice before."""
    mock = AgentMock(policy={"values": True})
    row = grant("g1")
    name = row["datasets"][0]
    row["scopes"][name]["images"] = "on"
    page = panel(mock, [row])
    page.wait_for_selector("#agents-panel input[id$='-values']", state="attached", timeout=30000)
    page.evaluate("() => { const at = (end) => document.querySelector(`#agents-panel [id$='${end}']`), images = at('-images'), values = at('-values');"
                  " images.value = 'ask'; images.dispatchEvent(new Event('change')); values.checked = true; values.dispatchEvent(new Event('change')); }")
    for _ in range(50):
        if len(mock.count("POST", "/scope")) == 2:
            break
        page.evaluate("() => new Promise(r => setTimeout(r, 100))")
    assert [{k: v for k, v in r["body"].items() if k not in ("dataset", "version")} for r in mock.count("POST", "/scope")] == [{"images": "ask"}, {"values": True}]


MOVED = "Something changed before this choice arrived, so nothing more was allowed."


def test_a_tab_that_was_idle_says_once_that_something_changed_and_then_takes_the_choice(panel):
    mock = AgentMock()
    page = panel(mock, [grant("g1")])
    page.evaluate("() => { const real = window.fetch; window.__idle = true; window.fetch = (...a) => (window.__idle && String(a[0]).includes('agent/state') ? new Promise(() => {}) : real(...a)); }")
    page.evaluate("() => new Promise(r => setTimeout(r, 2500))")      # the poll that was on its way is over: this tab hears nothing more
    mock.elsewhere("grants/g1/scope", {"see_view": True})
    _choose(page, "change")
    page.wait_for_selector("#agents-panel .dialog-note")
    assert MOVED in page.text_content("#agents-panel .dialog-note") and page.locator("#agents-panel .dialog-note").count() == 1
    assert page.is_checked("#agents-view-g1") and _row(page) == "ask", "the new state, at once"
    _choose(page, "change")
    page.wait_for_selector(".agents-level[data-level='change']")
    assert page.locator("#agents-panel .dialog-note").count() == 0 and mock.grants[0]["level"] == "change"


def test_two_choices_one_after_the_other_are_both_taken(panel):
    mock = AgentMock()
    page = panel(mock, [grant("g1")])
    _choose(page, "add")
    page.wait_for_selector(".agents-level[data-level='add']")
    _choose(page, "change")
    page.wait_for_selector(".agents-level[data-level='change']")
    assert page.locator("#agents-panel .dialog-note").count() == 0 and mock.grants[0]["level"] == "change"


def test_a_deny_while_the_allow_is_sent_leaves_the_agent_without_access(panel):
    mock = AgentMock()
    page = panel(mock, [grant("g1", name="One", status="pending", datasets=[], scopes={})])
    page.click("[data-focus-key='review-g1']")
    page.wait_for_function("() => { const d = document.querySelector('.agents-dialog'); return d && d.contains(document.activeElement); }")
    dialog_open(page)
    # the server has allowed it, and the next state would take the card away before a press on it counts: no state comes until Deny is pressed
    page.evaluate("""() => { const real = window.fetch, held = window.__states = []; let sent = false;
        window.fetch = async (...a) => { const url = String(a[0] && a[0].url || a[0]); sent = sent || url.includes('/allow');
            const reply = await real(...a); if (sent && url.includes('/agent/state')) await new Promise((r) => held.push(r)); return reply; }; }""")
    _hold(page, "/allow", lambda: page.click(".agents-dialog [data-focus-key='allow-confirm']"))
    page.wait_for_selector(".agents-dialog", state="detached")
    page.click("[data-focus-key='deny-w-g1']")
    page.wait_for_function("() => window.__states.length > 0")
    page.evaluate("() => { for (const r of window.__states.splice(0)) r(); window.__states.push = (r) => r(); }")
    _release(page)
    assert [g["status"] for g in mock.grants if g["id"] == "g1"] in ([], ["revoked"])


def test_enter_twice_on_review_asks_one_question(panel):
    page = panel(AgentMock(), [grant("g1", name="One", status="pending", datasets=[], scopes={})])
    card_stood(page)
    page.evaluate("() => { const b = document.querySelector(\"[data-focus-key='review-g1']\"); b.click(); b.click(); }")
    dialog_open(page)
    assert _facts(page)["dialogs"] == 1


def test_two_clicks_on_agents_open_one_unlock_dialog(open_page):
    page = open_page(AgentMock(owner=False))
    tp._ready(page)
    page.evaluate("() => { const b = document.getElementById('btn-agents'); b.click(); b.click(); }")
    dialog_open(page)
    assert _facts(page)["dialogs"] == 1


def test_a_dialog_whose_close_was_refused_still_takes_an_answer(asked):
    page, _ = asked
    page.evaluate("() => document.querySelector('.agents-dialog').addEventListener('hide.bs.modal', (e) => e.preventDefault(), { once: true })")
    page.click(CANCEL)
    page.click(UNLOCK)
    page.wait_for_selector(".agents-dialog", state="detached")
    assert _facts(page)["token"]
