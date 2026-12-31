"""Nothing an agent does moves what stands under "For you" while the user looks at it (static/js/agents/card-places.js): what ends keeps its place, empty, a new
card comes under the last, and an agent that asks and takes back without end fills no panel. The agent routes are the mock's.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agents_mock import grant  # noqa: E402
from annzarro.tests.browser.test_agents_page import _render  # noqa: E402
from annzarro.tests.browser.test_agents_press_guard import KINDS, _request, browser, server, world  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.waits import card_stood, dialog_open, expect_stays  # noqa: E402

CARDS = """() => [...document.querySelectorAll('#agents-pane-you .agents-card, #agents-pane-you .agents-asks-again')].map((c) => {
    const { render, proposal, offer, grant, over, again } = c.dataset, box = c.getBoundingClientRect();
    return [over ? `over ${over}` : again ? `again ${again}` : render || proposal || offer || grant, Math.round(box.top + document.getElementById('agents-panel').scrollTop), Math.round(box.height)]; })"""
PUT_AWAY = "#agents-pane-you button:text-is('Put away')"


def _cards(page):
    return page.evaluate(CARDS)


def _names(page):
    return [name for name, _, _ in _cards(page)]


def _until(page, names):
    page.wait_for_function(f"(names) => JSON.stringify(({CARDS})().map((c) => c[0])) === JSON.stringify(names)", arg=names, timeout=20000)


def test_what_annzarro_says_of_an_agent_is_never_held_back_in_its_line(world):  # noqa: F811
    page, kind = world.open(), KINDS["draw"]
    world.show()
    for n in (1, 2):
        kind.make(world.mock, n, world.a)
        page.wait_for_selector(f"[data-render=r{n}]", timeout=20000)
        world.forget(f"r{n}")
        page.wait_for_selector(f"[data-over=r{n}]", timeout=20000)
    kind.make(world.mock, 3, world.a)
    _until(page, ["over r1", "over r2", "again g1"])
    world.mock.grants[0].update(page="here", way="open", connected={"what": "way", "at": "2026-12-11T14:00:00Z", "address": "127.0.0.1"})
    world.mock.bump()
    _until(page, ["over r1", "over r2", "again g1", "g1"])
    assert page.locator(".agents-card[data-grant=g1] button:text-is('Remove')").is_visible()


@pytest.mark.parametrize("name", ["draw", "accept", "start a guide", "review a request"])
def test_a_card_that_ends_keeps_its_place_and_the_next_one_comes_under_it(world, name):  # noqa: F811
    kind, page = KINDS[name], world.open()
    old = kind.make(world.mock, 1, world.a)
    world.show()
    at = world.middle(world.button(kind, old))
    [(_, top, height)] = _cards(page)
    card_stood(page)
    world.forget(old)
    new = kind.make(world.mock, 2, world.a)
    _until(page, [f"over {old}", new])
    (_, kept, still), (_, under, _) = _cards(page)
    assert (kept, still) == (top, height) and under >= top + height
    over = page.locator(".agents-over")
    assert "This no longer waits for you" in over.inner_text() and over.locator("button, input, a").count() == 0
    assert not any(words in over.inner_text() for words in ("To check the composition view.", "UMAP", "A proposal.", "Colors")), "none of the agent's text"
    card_stood(page)
    page.mouse.click(*at)
    card_stood(page)
    assert kind.done(page, world.mock, new) == 0, "where the old button was there is none"
    page.click(PUT_AWAY)
    _until(page, [new])
    assert _cards(page)[0][1] == top and page.locator(PUT_AWAY).count() == 0


def _other(world):  # noqa: F811
    """A second agent, whose drawing waits."""
    world.mock.grants.append(grant("g2", name="Honest", datasets=[world.a]))
    world.mock.renders.append(_render("h1", dataset=world.a, grant="g2", agent="Honest"))
    world.mock.bump()


def test_an_agent_that_asks_and_takes_back_without_end_moves_nothing_and_fills_no_panel(world):  # noqa: F811
    page, kind = world.open(), KINDS["draw"]
    _other(world)
    world.show()
    honest = world.button(kind, "h1")
    honest.wait_for(timeout=20000)
    kind.make(world.mock, 1, world.a)
    _until(page, ["h1", "r1"])
    stood = _cards(page)[0]
    for n in range(1, 7):
        world.forget(f"r{n}")
        page.wait_for_selector(f"[data-render=r{n}]", state="detached", timeout=20000)
        kind.make(world.mock, n + 1, world.a)
        page.wait_for_function("(n) => n === 1 ? document.querySelector('[data-render=r2]') : document.querySelector('.agents-asks-again') && document.getElementById('agents-tab-you').textContent === 'For you (2)'",
                               arg=n, timeout=20000)
        assert _cards(page)[0] == stood, n
    assert _names(page) == ["h1", "over r1", "over r2", "again g1"]
    line = page.locator(".agents-asks-again")
    assert line.inner_text().replace("\n", " ").endswith("asks again. Show") and "Claude Code" in line.inner_text()
    page.mouse.click(*world.middle(honest))
    world.takes(kind, "h1")
    line.locator("button").click()
    page.wait_for_selector("[data-render=r7]", timeout=20000)
    assert not any(name.startswith(("over", "again")) for name in _names(page))
    page.mouse.click(*world.middle(world.button(kind, "r7")))
    world.refused(kind, "r7")


def test_agents_that_are_not_allowed_yet_share_one_line_and_show_brings_each_that_waits(world):  # noqa: F811
    page = world.open()
    _request(world.mock, 1, world.a)
    world.show()
    for n in (1, 2):
        _until(page, [f"over p{k}" for k in range(1, n)] + [f"p{n}"])
        world.forget(f"p{n}")
        _request(world.mock, n + 1, world.a)
    _until(page, ["over p1", "over p2", "again new"])
    line = page.locator(".agents-asks-again")
    assert "Another agent asks to connect." in line.inner_text() and "“" not in line.inner_text()
    height = _cards(page)[2][2]
    _request(world.mock, 4, world.a)
    page.wait_for_function("() => document.querySelector('.agents-asks-again').textContent.includes('2 agents ask to connect.')", timeout=20000)
    assert _cards(page)[2][2] == height and page.inner_text("#agents-tab-you") == "For you (2)"
    line.locator("button").click()
    _until(page, ["p3", "p4"])


@pytest.mark.parametrize("way", ["another part", "the panel closed"])
def test_the_places_are_kept_until_the_user_moves_on(world, way):  # noqa: F811
    page, kind = world.open(), KINDS["draw"]
    kind.make(world.mock, 1, world.a)
    world.show()
    _until(page, ["r1"])
    world.forget("r1")
    _until(page, ["over r1"])
    if way == "another part":
        page.click("#agents-tab-activity")
        page.click("#agents-tab-you")
    else:
        page.click("#agents-panel .btn-close")
        world.show()
        page.click("#agents-tab-you")
    _until(page, [])
    kind.make(world.mock, 2, world.a)
    _until(page, ["r2"])
    world.forget("r2")
    _until(page, ["over r2"])


def test_an_allow_in_the_dialog_is_the_users_own_answer(world):  # noqa: F811
    page = world.open()
    _request(world.mock, 1, world.a)
    world.show()
    page.click("[data-focus-key='review-p1']")
    dialog_open(page)
    page.click(".agents-dialog [data-focus-key='allow-confirm']")
    page.wait_for_selector("#agents-pane-you [data-grant=p1]", state="detached", timeout=20000)
    assert next(g for g in world.mock.grants if g["id"] == "p1")["status"] == "allowed"
    expect_stays(lambda: page.locator(".agents-over").count() == 0, "no empty card", page=page, seconds=2.5)


def test_keep_in_the_previews_bar_is_the_users_own_answer(world):  # noqa: F811
    kind, page = KINDS["accept"], world.open()
    card = kind.make(world.mock, 1, world.a)
    world.show()
    preview = page.locator(f"[data-proposal='{card}'] button:text-is('Preview')")
    preview.wait_for(timeout=20000)
    card_stood(page)
    preview.click()
    page.wait_for_selector("#agents-preview-bar", timeout=30000)
    world.show()
    page.wait_for_selector(f"[data-proposal='{card}']", timeout=20000)
    page.click("#agents-preview-bar button:has-text('Keep')")
    page.wait_for_selector(f"[data-proposal='{card}']", state="detached", timeout=20000)
    expect_stays(lambda: page.locator(".agents-over").count() == 0, "no empty card", page=page, seconds=2.5)


def test_what_a_pause_elsewhere_ended_keeps_its_place_and_says_why(world):  # noqa: F811
    page = world.open()
    KINDS["draw"].make(world.mock, 1, world.a)
    world.show()
    _until(page, ["r1"])
    world.mock.renders[0].update(status="declined", status_why="The user paused all agents.")      # pressed in another tab
    world.mock.paused = True
    world.mock.bump()
    _until(page, ["over r1"])
    assert "because you paused all agents." in page.inner_text(".agents-over") and page.locator(".agents-ended").count() == 0, "said once"
    page.click(PUT_AWAY)
    page.click(".agents-ended button:text-is('Dismiss')")
    page.wait_for_selector(".agents-ended", state="detached")


def test_the_users_own_answer_leaves_no_empty_card(world):  # noqa: F811
    page, kind = world.open(), KINDS["draw"]
    kind.make(world.mock, 1, world.a)
    world.show()
    world.button(KINDS["decline"], "r1").click()
    _until(page, [])
    assert page.locator(".agents-over").count() == 0 and "Nothing is waiting." in page.inner_text("#agents-pane-you")


def test_the_way_to_the_agents_choice_is_no_answer_to_the_card(world):  # noqa: F811
    """The user looked at the choice and came back: the card still keeps its place when its agent takes it back."""
    page, kind = world.open(), KINDS["draw"]
    first, second = kind.make(world.mock, 1, world.a), kind.make(world.mock, 2, world.a)
    world.show()
    card_stood(page)
    page.click(f"[data-render='{first}'] .agents-why-waits button")
    page.wait_for_selector("#agents-pane-agents.active")
    page.click("#agents-tab-you")
    page.wait_for_selector(f"[data-render='{first}']")
    world.forget(first)
    _until(page, [f"over {first}", second])
