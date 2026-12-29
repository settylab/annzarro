"""The owner's stops where visitors have agents of their own: how many those are changes by what visitors do, and takes no question and no press from
the owner (static/js/agents/panel.js, the foot). The agent routes are the mock's.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401
from annzarro.tests.browser.test_agents_page import on_server  # noqa: F401
from annzarro.tests.browser.test_agents_row_guard import _sent
from annzarro.tests.browser.test_agents_slow_answers import open_page, panel  # noqa: F401
from annzarro.tests.browser.waits import card_stood

FOOT = "#agents-panel .agents-foot"
STOP = FOOT + " [data-focus-key='revoke-visitors']"
#: the stop -> its button, the word of its yes, the route
ASKS = {"Revoke all": ("revoke-all", "Revoke all", "revoke-all"), "New key": ("new-key", "Make a new key", "new-key"),
        "Revoke visitors' agents": ("revoke-visitors", "Revoke visitors\u2019 agents", "revoke-visitors")}


def _count(mock, page, n):
    mock.visitors_agents = n
    mock.bump()
    page.wait_for_function("([css, text]) => { const b = document.querySelector(css); return b && b.textContent === text; }",
                           arg=[STOP, f"Revoke visitors\u2019 agents ({n})"], timeout=20000)


@pytest.fixture
def owner(panel):  # noqa: F811
    mock = AgentMock()
    mock.visitors_agents = 1
    page = panel(mock, [grant()])
    page.locator(STOP).wait_for(timeout=20000)
    return mock, page


@pytest.mark.parametrize("name", ASKS)
def test_a_question_stays_while_visitors_agents_come_and_go(owner, name):
    mock, page = owner
    key, yes, tail = ASKS[name]
    page.click(f"{FOOT} [data-focus-key='{key}']")
    asked = page.locator(FOOT + " .session-card-ask")
    asked.wait_for(timeout=5000)
    asked.evaluate("(el) => { el.dataset.first = ''; }")
    for n in (0, 1, 2, 1, 0, 1):
        _count(mock, page, n)
    assert asked.get_attribute("data-first") is not None, "the same question"
    asked.locator(f"button:text-is('{yes}')").click()
    _sent(page, mock, tail)


@pytest.mark.parametrize("name", ["Pause all", *ASKS])
def test_a_press_counts_while_visitors_agents_come_and_go(owner, name):
    mock, page = owner
    button = page.locator(f"#agents-panel [data-focus-key='{ASKS[name][0] if name in ASKS else 'pause-all'}']")
    card_stood(page)
    button.scroll_into_view_if_needed()
    box = button.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    for n in (0, 12, 1):
        _count(mock, page, n)
    page.mouse.up()
    if name == "Pause all":
        _sent(page, mock, "pause-all")
    else:
        page.locator(FOOT + " .session-card-ask").wait_for(timeout=5000)


def test_the_visitors_stop_without_an_answer_says_what_the_owner_can_do(owner):
    _mock, page = owner
    held = []
    page.route("**/revoke-visitors*", lambda route: held.append(route))
    card_stood(page)
    page.click(STOP)
    page.locator("#agents-panel .session-card-ask button").first.click()
    page.wait_for_function("() => document.querySelector('.agents-stopping').textContent === 'Revoking… no answer yet'", timeout=6000)          # soon in the head
    page.locator("#agents-panel .agents-not-yet").wait_for(timeout=30000)          # ten seconds more where the pointer rests on a stop it would cover
    assert page.inner_text("#agents-panel .agents-not-yet") == (
        "AnnZarro has not answered, so it is not known whether the agents of visitors are revoked. "
        "To stop them for sure, quit AnnZarro, and look here again after you start it.")
    assert held
    held[0].fallback()
    page.locator("#agents-panel .agents-not-yet").wait_for(state="hidden", timeout=20000)
