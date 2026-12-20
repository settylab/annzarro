"""The cases of late, lost and overtaken answers by name, where ``test_agents_decision_order.py`` tries random ones: what the agent may do
afterwards (a real server, its own files) and what the page says. The unlock's cases run on the mock, whose owner routes are the server's.

Needs Playwright; ANNZARRO_BROWSERS=chromium,webkit runs the real-server cases in both (Chromium alone by default).
"""
import os
import re

import pytest

from annzarro.server.agent import owner
from annzarro.tests.browser import agents_order
from annzarro.tests.browser.agents_mock import OWNER_KEY, AgentMock, grant
from annzarro.tests.browser.agents_order import MOVED, note
from annzarro.tests.browser.test_agents_levels import owner_server, playwright  # noqa: F401
from annzarro.tests.browser.test_agents_page import on_server  # noqa: F401
from annzarro.tests.browser.test_agents_slow_answers import CANCEL, LOCKED, UNLOCK, _dialog, _facts, _hold, _release, asked, open_page, panel  # noqa: F401

ENGINES = os.environ.get("ANNZARRO_BROWSERS", "chromium").split(",")


@pytest.fixture(scope="module")
def engines():
    with playwright.sync_playwright() as p:
        yield p


@pytest.fixture(scope="module")
def browser(engines):
    """The mock's browser (it answers 304, which WebKit's interception cannot)."""
    made = engines.chromium.launch()
    yield made
    made.close()


@pytest.fixture(scope="module", params=ENGINES)
def context(request, engines):
    made = getattr(engines, request.param).launch()
    yield agents_order.context(made)
    made.close()


@pytest.fixture
def order(owner_server, context):  # noqa: F811
    """Two tabs and one allowed agent on the real server; the tabs are kept from test to test."""
    made = context.__dict__.setdefault("order", agents_order.Order(owner_server, context))
    made.begin()
    return made


def _play(order, steps):
    """``steps``: ``(name, tab, what, arg)`` presses; ``"hear x"``, ``"see x"``, ``"lose x"`` decide what becomes of one, ``"x"`` both at once,
    ``"slow 0"`` holds the next state of that tab. At the end the rest arrives in the order it was asked for."""
    calls = {}
    for step in steps:
        if isinstance(step, tuple):
            name, tab, what, arg = step
            calls[name] = (tab, order.must(tab, what, arg))
            continue
        how, _, name = step.rpartition(" ")
        if how == "slow":
            order.hold_state(int(name))
            order.tabs[int(name)].wait_for_function("() => window.__gate.calls.some((c) => c.what === 'GET state' && c.phase === 'waiting')", timeout=30000)
        elif how:
            getattr(order, how)(*calls[name])
        else:
            order.hear(*calls[name])
            order.see(*calls[name])
    order.finish()


ON, OFF = True, False
RAISE = ("a", 0, "level", "change")
STEPS = {
    # a level that is taken back while it is sent, whichever of the two the server hears first
    "raise-then-ask": ([RAISE, ("b", 0, "level", "ask"), "hear a", "hear b"], {"level": "ask"}),
    "ask-overtakes-the-raise": ([RAISE, ("b", 0, "level", "ask"), "hear b", "hear a"], {"level": "ask"}),
    "raise-then-pause": ([RAISE, ("b", 0, "pause", ON), "hear a", "hear b"], {"level": "ask", "paused": True}),
    "pause-overtakes-the-raise": ([RAISE, ("b", 0, "pause", ON), "hear b", "hear a"], {"level": "ask", "paused": True}),
    "raise-then-revoke": ([RAISE, ("b", 0, "revoke", None), "hear a", "hear b"], {"allowed": False}),
    "revoke-overtakes-the-raise": ([RAISE, ("b", 0, "revoke", None), "hear b", "hear a"], {"allowed": False}),
    "lost-reply-then-ask": ([RAISE, "hear a", "lose a", ("b", 0, "level", "ask"), "b"], {"level": "ask"}),
    "lost-raise-then-ask": ([RAISE, ("b", 0, "level", "ask"), "b", "lose a"], {"level": "ask"}),
    # the level shown, chosen again, takes back a wider one on its way
    "the-level-shown-after-a-wider-one": ([("s", 0, "level", "add"), "s", RAISE, ("b", 0, "level", "add"), "hear a", "hear b"], {"level": "add"}),
    "the-level-shown-overtakes-a-wider-one": ([("s", 0, "level", "add"), "s", RAISE, ("b", 0, "level", "add"), "hear b", "hear a"], {"level": "add"}),
    "three-choices": ([RAISE, "a", ("b", 0, "level", "ask"), "hear b", ("c", 0, "level", "change"), ("d", 0, "level", "ask"), "see b", "hear d", "hear c"],
                      {"level": "ask"}),
    # an old choice arrives, or is answered, after a Stop in the other tab, a Pause and a Resume, or a Lock and a new key
    **{f"{how}-choice-then-{by}": ([("o", 0, "level", "add"), *(["hear o"] if how == "answered" else []), RAISE, "a", *then, *(["hear o"] if how == "late" else [])],
                                   {"level": "ask", "paused": False, "unlocked": True})
       for how in ("answered", "late")
       for by, then in (("stop", [("b", 1, "stop", None), "b"]),
                        ("pause", [("b", 0, "pause", ON), "b", ("c", 0, "pause", OFF), "c"]),
                        ("lock", [("b", 0, "lock", None), "b", ("c", 0, "unlock", None), "c"]))},
    # the same shape at Images, Values and the view
    "images": ([("a", 0, "images", "on"), ("b", 0, "images", "ask"), "hear b", "hear a"], {"images": "ask"}),
    "values": ([("a", 0, "values", ON), ("b", 0, "values", OFF), "hear b", "hear a"], {"values": False}),
    "view": ([("a", 0, "view", ON), ("b", 0, "view", OFF), "hear b", "hear a"], {"view": False}),
    "values-leave-images-alone": ([("s", 0, "images", "on"), "s", ("a", 0, "images", "ask"), ("b", 0, "values", ON), "hear a", "hear b"], {"images": "ask"}),
}


@pytest.mark.parametrize("steps, after", STEPS.values(), ids=STEPS)
def test_the_last_answer_holds(order, steps, after):
    _play(order, steps)
    now = order.in_force()
    assert {k: now[k] for k in after} == after, order.told()
    assert not order.excess(), order.told()
    if now["allowed"]:
        mine = "ask" if now["level"] == "ask" else now["level"]
        order.tabs[0].wait_for_selector(f"#agents-panel [data-grant='{order.gid}'] .agents-level[data-level='{mine}']", state="attached", timeout=30000)


PENDING = {
    "allow-then-deny": ([("a", 0, "allow", OFF), ("b", 0, "deny", None), "hear a", "hear b"]),
    "deny-overtakes-the-allow": ([("a", 0, "allow", OFF), ("b", 0, "deny", None), "hear b", "hear a"]),
    "deny-on-an-old-card": (["slow 0", ("a", 1, "allow", OFF), "a", ("b", 0, "deny", None), "hear b"]),
}


@pytest.mark.parametrize("steps", PENDING.values(), ids=PENDING)
def test_a_deny_holds_against_an_allow_that_was_pressed_before_it(order, steps):
    order.begin("pending")
    _play(order, steps)
    assert not order.in_force()["allowed"], order.told()


def test_a_key_still_on_its_way_does_not_unlock_after_a_lock(order):
    order.begin(locked=(1,))
    _play(order, [("k", 1, "unlock", None), ("l", 0, "lock", None), "l", "hear k", "see k"])
    assert not order.in_force()["unlocked"], order.told()
    page = order.tabs[1]
    assert page.evaluate("() => document.getElementById('btn-agents').dataset.state") == "locked"
    said = page.text_content(".agents-dialog [role=alert]")
    assert "did not work" in said and "not after a Lock" in said, said


def test_a_late_reply_does_not_bring_an_old_state_back_to_the_screen(order):
    """The reply to a raise comes after the one to the Ask that followed it: the row stays at Ask, and the page holds no level."""
    page = order.tabs[0]
    raised, ask = order.must(0, "level", "change"), order.must(0, "level", "ask")
    order.hear(0, raised), order.hear(0, ask)
    order.see(0, ask)
    page.evaluate("""(gid) => { const look = () => { const m = document.querySelector(`#agents-panel [data-grant="${gid}"] .agents-level`); if (m) window.__levels.add(m.dataset.level); };
      window.__levels = new Set(); look(); new MutationObserver(look).observe(document.getElementById('agents-panel'), { childList: true, subtree: true }); }""", order.gid)
    order.see(0, raised)
    order.finish()
    page.evaluate("() => { const n = window.__gate.calls.length; window.__gate.state = 1; return window.__gate.until(() => window.__gate.calls.length > n); }")      # one more poll
    order.finish()
    assert page.evaluate("() => [...window.__levels]") == ["ask"], order.told()
    before = len(order.calls(0))
    page.evaluate("() => { window.dispatchEvent(new Event('pagehide')); }")
    assert len(order.calls(0)) == before, "nothing to give back"


def test_a_choice_the_server_failed_at_is_not_made_later(order, context):
    """The card says it did not work, and nothing raises the level afterwards."""
    page = order.tabs[0]
    first = order.must(0, "level", "add")
    order.hear(0, first)
    page.wait_for_selector(f"[data-grant='{order.gid}'] .agents-level[data-level='add']", state="attached", timeout=15000)      # the state says so; the reply is late
    context.route(re.compile(r"/level(\?|$)"), lambda route: route.fulfill(status=500, json={"error": "broken"}), times=1)
    second = order.must(0, "level", "change")
    order.hear(0, second)
    order.see(0, second)
    page.wait_for_function("() => document.getElementById('agents-panel').innerText.includes('That did not work')", timeout=15000)
    order.finish()
    assert order.in_force()["level"] == "add" and len([c for c in order.calls(0) if c["what"].endswith("/level")]) == 2, order.told()


# ---- ordinary use ----------------------------------------------------------------------------------------------------------------

def test_two_quick_choices_work_once_the_first_reply_is_there(order):
    """No wait for a new state between the two: the next state of the tab is slow."""
    for first, second in [(("level", "add"), ("level", "change")), (("images", "on"), ("values", True)), (("pause", True), ("pause", False))]:
        order.begin()
        order.through(0, *first)
        order.hold_state(0)
        last = order.through(0, *second)
        assert last["status"] == 200, order.told()
        order.finish()
        assert not note(order.tabs[0]) and not order.excess()
    assert order.in_force()["paused"] is False


def test_a_tab_left_idle_says_once_what_happened_and_the_second_press_works(order):
    order.tabs[0].evaluate("() => { window.__gate.state = 1; }")
    order.tabs[0].wait_for_function("() => window.__gate.calls.length === 1", timeout=30000)      # its next state does not come yet
    order.through(1, "images", "on")
    refused = order.through(0, "level", "change")
    assert (refused["status"], refused["error"]) == (409, "state_moved"), order.told()
    page = order.tabs[0]
    page.wait_for_function("() => document.querySelector(\"#agents-panel select[id$='-images']\").value === 'on'", timeout=15000)
    assert note(page) == MOVED and order.in_force()["level"] == "ask"
    order.finish()
    assert note(page) == MOVED, "the sentence outlives the new state"
    assert order.through(0, "level", "change")["status"] == 200, order.told()
    order.finish()
    assert order.in_force()["level"] == "change" and note(page) == "", order.told()


# ---- unlocking, on the mock ---------------------------------------------------------------------------------------------------------

def _second(page, mock):
    page.click(CANCEL)
    page.wait_for_selector(".agents-dialog", state="detached")
    _dialog(page)
    page.fill("#agents-unlock-key", owner.make_unlock_key(mock.app.config)[0])


UNLOCKED = {"token": True, "locked": False, "panel": True, "dialogs": 0}


def test_a_lost_first_reply_says_nothing_in_a_second_question(asked):  # noqa: F811
    page, mock = asked
    _hold(page, "/agent/owner", lambda: page.click(UNLOCK), lost=True)
    _second(page, mock)
    _release(page)
    assert _facts(page) == {**LOCKED, "dialogs": 1} and page.text_content(".agents-dialog [role=alert]") == ""
    page.click(UNLOCK)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_selector("#agents-panel:not([hidden])")
    assert _facts(page) == UNLOCKED


def test_a_late_first_reply_while_the_second_unlock_reads_the_state_changes_nothing(asked):  # noqa: F811
    page, mock = asked
    _hold(page, "/agent/owner", lambda: page.click(UNLOCK))
    _second(page, mock)
    page.evaluate("() => { window.__hold = '/agent/state'; }")
    page.click(UNLOCK)
    page.wait_for_function("() => window.__held.length === 2")
    page.evaluate("() => { window.__held.shift()(); return new Promise(r => setTimeout(r, 700)); }")
    assert _facts(page) == {**UNLOCKED, "panel": False}
    _release(page)
    page.wait_for_selector("#agents-panel:not([hidden])")
    assert _facts(page) == UNLOCKED


@pytest.mark.parametrize("cancel", [True, False], ids=["cancelled", "taken"])
def test_a_reload_before_the_reply_finds_what_the_user_answered(asked, cancel):  # noqa: F811
    page, _ = asked
    _hold(page, "/agent/owner" if cancel else "/agent/state", lambda: page.click(UNLOCK))
    if cancel:
        page.click(CANCEL)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.reload()
    page.wait_for_selector(f"#btn-agents[data-state='{'locked' if cancel else 'idle'}']", timeout=15000)
    assert _facts(page) == {**(LOCKED if cancel else {**UNLOCKED, "panel": False}), "dialogs": 0}


def test_a_cancel_here_leaves_the_other_tab_unlocked(asked, on_server):  # noqa: F811
    page, mock = asked
    other = page.context.new_page()
    other.goto(on_server[0])
    other.wait_for_selector("#btn-agents[data-state='locked']")
    _dialog(other)
    other.fill("#agents-unlock-key", owner.make_unlock_key(mock.app.config)[0])
    other.click(UNLOCK)
    other.wait_for_selector(".agents-dialog", state="detached")
    other.wait_for_selector("#agents-panel:not([hidden])")
    page.bring_to_front()
    _hold(page, "/agent/owner", lambda: page.click(UNLOCK))
    page.click(CANCEL)
    page.wait_for_selector(".agents-dialog", state="detached")
    _release(page)
    assert _facts(other) == UNLOCKED and _facts(page)["locked"] and _facts(page)["dialogs"] == 0


def test_a_dialog_that_could_not_be_made_does_not_stop_the_next(open_page):  # noqa: F811
    page = open_page(AgentMock(owner=False))
    page.wait_for_selector("#btn-agents[data-state='locked']")
    page.evaluate("""() => { const b = window.bootstrap; window.bootstrap = { ...b, Modal: class { constructor() { window.bootstrap = b; throw new Error('broken once'); } } }; }""")
    page.click("#btn-agents")
    _dialog(page)
    assert _facts(page)["dialogs"] == 1


# ---- two questions -----------------------------------------------------------------------------------------------------------------

def test_the_answer_to_one_agent_is_not_the_answer_to_the_next(panel):  # noqa: F811
    mock = AgentMock()
    page = panel(mock, [grant(f"g{i}", name=f"Agent {i}", status="pending", datasets=[], scopes={}) for i in (1, 2)])
    page.click("[data-focus-key='review-g1']")
    page.wait_for_function("() => { const d = document.querySelector('.agents-dialog.show'); return d && d.contains(document.activeElement); }")
    _hold(page, "/allow", lambda: page.click(".agents-dialog [data-focus-key='allow-confirm']"))
    page.wait_for_selector(".agents-dialog", state="detached")
    page.click("[data-focus-key='review-g2']")
    page.wait_for_function("() => { const d = document.querySelector('.agents-dialog.show'); return d && d.contains(document.activeElement); }")
    page.click(CANCEL)
    page.wait_for_selector(".agents-dialog", state="detached")
    _release(page)
    assert [g["status"] for g in mock.grants] == ["allowed", "pending"]


@pytest.mark.parametrize("which", ["revoke-g1", "revoke-all"])
def test_a_cancel_in_the_card_is_final(panel, which):  # noqa: F811
    mock = AgentMock()
    page = panel(mock, [grant("g1")])
    page.click(f"[data-focus-key='{which}']")
    page.evaluate("() => { const [yes, no] = document.querySelectorAll('.session-card-ask button'); no.click(); yes.click(); return new Promise(r => setTimeout(r, 300)); }")
    assert mock.grants[0]["status"] == "allowed" and not page.query_selector(".session-card-ask")
    assert not [r for r in mock.requests if r["method"] == "POST" and "revoke" in r["path"]]
