"""A stop that has no answer is never silent (static/js/agents/stop-line.js): the panel's head says at once what the page is doing, and after 2 s that it is
not known whether it came about, and what stops an agent, until the answer comes. The agent routes are the mock's, and hold their answer.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401
from annzarro.tests.browser.test_agents_lost_stop import _finger, _middle, _stop
from annzarro.tests.browser.test_agents_page import on_server  # noqa: F401
from annzarro.tests.browser.test_agents_slow_answers import open_page, panel  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

DOING, NOT_YET = ".agents-stopping", ".agents-not-yet"
#: what would come over the stop under a resting pointer waits ten seconds more: the time for a line of the lower end where the pointer is on a stop
UNDER_THE_HAND = 30000


def _late(page, doing="Pausing…"):
    """The panel's head says soon that no answer has come, wherever the pointer is."""
    page.wait_for_function("([css, words]) => document.querySelector(css).textContent === words", arg=[DOING, f"{doing} no answer yet"], timeout=6000)

NO_ANSWER = "No answer yet: it is not known whether "
#: what the user can do then, said to whoever can quit AnnZarro; not of Lock: an agent goes on reading
ONE = " Press Revoke{}. If AnnZarro does not answer: end the agent where it runs, and quit AnnZarro. After a new start, revoke it: until then it can still read and draw what you allowed."
ALL = " Press Revoke all{}. If AnnZarro does not answer: end the agents where they run, and quit AnnZarro. After a new start, revoke them: until then they can still read and draw what you allowed."
#: the stop -> its request, what the page says at once, and what is not known without an answer
SAYS = {
    "Pause": ("**/grants/g1/pause*", "Pausing…", "the agent is paused"),
    "Pause all": ("**/pause-all*", "Pausing…", "all your agents are paused"),
    "Revoke": ("**/grants/g1/revoke*", "Revoking…", "the agent is revoked"),
    "Revoke all": ("**/revoke-all*", "Revoking…", "all your agents are revoked"),
    "Lock": ("**/agent/owner", "Locking…", "this AnnZarro is locked"),
    "New key": ("**/new-key*", "Making a new key…", "there is a new key and every agent is disconnected"),
    "Deny": ("**/grants/p9/deny*", "Denying…", "the request is denied"),
    "Decline": ("**/renders/r1/decline", "Declining…", "the request is declined"),
    "Decline a proposal": ("**/proposals/*/decline", "Declining…", "the request is declined"),
    "Decline a guide": ("**/guides/*/decline", "Declining…", "the request is declined"),
    "Cancel a drawing": ("**/renders/d5/cancel", "Canceling…", "it is canceled"),
    "a tick taken away": ("**/grants/g1/scope*", "Taking away…", "it is taken away"),
}


def _press(panel, name):  # noqa: F811
    """The stop is pressed and its request held: the page, and the requests that wait."""
    mock, page, found, _tail = _stop(panel, "Pause" if name in ("Lock", "New key") else name)
    held = []
    page.route(SAYS[name][0], lambda route: held.append(route) if route.request.method != "GET" else route.fallback())
    if name == "Lock":
        found = page.locator(".agents-panel-head button:text-is('Lock')")
    if name == "New key":
        found = page.locator("[data-focus-key='new-key']")
    stood = page.evaluate("() => document.querySelector('.agents-tabs').getBoundingClientRect().top")
    found.click()
    if name.startswith("Revoke") or name == "New key":
        page.locator("#agents-panel .session-card-ask button").first.click()
    page.wait_for_function("(css) => document.querySelector(css).textContent", arg=DOING, timeout=1000)
    assert page.evaluate("() => document.querySelector('.agents-tabs').getBoundingClientRect().top") == stood, "the word moves nothing"
    return mock, page, held


@pytest.mark.parametrize("name", SAYS)
def test_a_stop_says_at_once_what_it_does_and_then_that_it_is_not_known(panel, name):  # noqa: F811
    _url, doing, unknown = SAYS[name]
    _mock, page, held = _press(panel, name)
    assert page.inner_text(DOING) == doing and page.locator(NOT_YET).is_hidden()
    _late(page, doing)
    page.locator(NOT_YET).wait_for(timeout=UNDER_THE_HAND)
    way = {"Lock": "", "Deny": " Press the same button again."}.get(name) if name in ("Lock", "Deny") else (ALL if name in ("Pause all", "Revoke all", "New key") else ONE).format(" again" if name.startswith("Revoke") else "")
    if name == "New key":
        way = way.replace("Press Revoke all.", "Press the same button again.")
    if name == "Cancel a drawing":
        way = way.replace("Press Revoke.", "Press Cancel again, or Revoke.")
    words = f"{NO_ANSWER}{unknown}.{way}"
    assert page.inner_text(NOT_YET) == words
    expect_stays(lambda: page.inner_text(NOT_YET) == words, "it stays until the answer comes", page=page)
    assert held
    for route in held:
        route.fallback()
    page.wait_for_function("([a, b]) => !document.querySelector(a).textContent && document.querySelector(b).hidden", arg=[DOING, NOT_YET], timeout=20000)


def test_two_stops_without_an_answer_are_both_named_and_each_goes_with_its_own(panel):  # noqa: F811
    _mock, page, held = _press(panel, "Pause")
    page.route("**/grants/g2/revoke*", lambda route: held.append(route))
    card_stood(page)
    page.click("[data-focus-key='revoke-g2']")
    page.locator("#agents-panel .session-card-ask button").first.click()
    page.wait_for_function("(css) => document.querySelector(css).textContent.includes(' whether this has been done: pausing, revoking. ')", arg=NOT_YET, timeout=8000)
    held[0].fallback()
    page.wait_for_function("(css) => document.querySelector(css).textContent.includes(' not known whether the agent is revoked. ')", arg=NOT_YET, timeout=20000)
    held[1].abort()
    page.locator(NOT_YET).wait_for(state="hidden", timeout=20000)


def test_two_agents_paused_without_an_answer_are_not_told_as_one(panel):  # noqa: F811
    _mock, page, held = _press(panel, "Pause")
    page.route("**/grants/g2/pause*", lambda route: held.append(route))
    card_stood(page)
    page.click("[data-focus-key='pause-g2']")
    said = f"{NO_ANSWER}this has been done: pausing.{ALL.format('')}"
    page.wait_for_function("([css, said]) => document.querySelector(css).textContent === said", arg=[NOT_YET, said], timeout=8000)


def test_a_stop_that_is_answered_says_no_more_than_its_word(panel):  # noqa: F811
    mock, page, _found, tail = _stop(panel, "Pause")
    page.evaluate("() => { window.__said = []; new MutationObserver(() => window.__said.push(document.querySelector('.agents-stopping').textContent))"
                  ".observe(document.querySelector('.agents-stopping'), { childList: true, characterData: true, subtree: true }); }")
    page.click("[data-focus-key='pause-g1']")
    page.wait_for_function("() => window.__said.at(-1) === ''", timeout=10000)
    assert page.evaluate("() => window.__said") == ["Pausing…", ""] and len(mock.count("POST", tail)) == 1
    expect_stays(lambda: page.locator(NOT_YET).is_hidden(), "nothing more is said after an answer", page=page, seconds=2.5)


def test_a_stop_without_an_answer_is_told_outside_the_panel_while_that_is_shut(panel):  # noqa: F811
    _mock, page, held = _press(panel, "Pause")
    notice = page.locator(".toast, .notification", has_text="it is not known whether the agent is paused")
    _late(page)
    page.locator(NOT_YET).wait_for(timeout=UNDER_THE_HAND)
    expect_stays(lambda: notice.count() == 0, "the open panel says it", page=page)
    page.keyboard.press("Escape")
    page.locator("#agents-panel").wait_for(state="hidden")
    notice.wait_for(timeout=5000)
    page.click("#btn-agents", timeout=5000)          # the notice leaves the way to the stops free
    notice.wait_for(state="detached", timeout=5000)
    page.keyboard.press("Escape")
    notice.wait_for(timeout=5000)
    held[0].fallback()
    notice.wait_for(state="detached", timeout=20000)


@pytest.mark.parametrize("how", ["mouse", "finger"])
@pytest.mark.parametrize("when", ["it is not known", "the answer comes"])
def test_a_press_on_another_stop_counts_while_the_line_turns(panel, when, how):  # noqa: F811
    """The line, and with it the panel, is drawn anew as a stop has had no answer for long and at its answer."""
    _mock, page, held = _press(panel, "Pause")
    other = []
    page.route("**/grants/g2/pause*", lambda route: other.append(route))
    if when == "the answer comes":
        _late(page)
        page.locator(NOT_YET).wait_for(timeout=UNDER_THE_HAND)
        card_stood(page)
    button = page.locator("[data-focus-key='pause-g2']")
    button.scroll_into_view_if_needed()
    at = _middle(button)
    if how == "finger":
        _finger(page, "touchStart", *at)
    else:
        page.mouse.move(*at)
        page.mouse.down()
    assert page.locator(NOT_YET).is_hidden() == (when == "it is not known"), "the case: the line turns during the press"
    if when == "it is not known":
        _late(page)
        page.locator(NOT_YET).wait_for(timeout=UNDER_THE_HAND)
    else:
        held[0].fallback()
        page.locator(NOT_YET).wait_for(state="hidden", timeout=20000)
    assert not other
    _finger(page, "touchEnd") if how == "finger" else page.mouse.up()
    page.wait_for_function("(css) => document.querySelector(css).textContent.startsWith('Pausing…')", arg=DOING, timeout=5000)
    expect_stays(lambda: page.inner_text(DOING).startswith("Pausing…"), "the request of the other is on its way", page=page)
    assert len(other) == 1


@pytest.mark.parametrize("level, stops", [("ask", True), ("change", False)])
def test_a_choice_whose_connection_breaks_says_what_stops_the_agent_only_where_it_takes_something(panel, level, stops):  # noqa: F811
    page = panel(AgentMock(), [grant("g1")])
    allow = ".session-card-ask button:has-text('Allow until this tab closes')"
    page.click("[data-focus-key='level-add-g1']")
    page.click(allow)
    page.wait_for_selector(".agents-level[data-level='add']")
    page.route("**/grants/g1/level*", lambda route: route.abort())
    card_stood(page)
    page.click(f"[data-focus-key='level-{level}-g1']")
    if not stops:
        page.click(allow)
    note = page.locator("#agents-panel .dialog-note")
    note.wait_for(timeout=20000)
    said = note.inner_text()
    assert "may or may not have arrived" in said
    assert (said.endswith(ONE.format("")), "Revoke" in said) == (stops, stops)
