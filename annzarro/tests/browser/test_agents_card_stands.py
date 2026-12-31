"""A press on what gives something, while the agents' news come between its beginning and its end: a card that is made from the same as before stays the
one the press began on (static/js/agents/panel-waiting.js), and where the card has changed nothing is given and the page says so (press-guard.js).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.test_agents_lost_stop import SAID, TURNED, _down, _heard, _up
from annzarro.tests.browser.test_agents_page import _render
from annzarro.tests.browser.test_agents_press_guard import AT_ONCE, KINDS, Kind, _proposal, browser, server, world  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

GIVES = {name: kind for name, kind in KINDS.items() if name not in AT_ONCE}
GIVES["preview"] = Kind("Preview", _proposal("replace"), lambda page, mock, cid: page.locator("#agents-preview-bar").count(), "proposal")
WHO = {"draw": "r1", "review a request": "p1"}
NEWS = ["its agent asked for something", "another agent's drawing goes on", "another request comes"]


def _asked(world, name):  # noqa: F811
    """One request, and another agent's drawing that is under way."""
    page, mock, kind = world.open(), world.mock, GIVES[name]
    mock.grants.append(grant("g8", name="Second", datasets=[world.a]))
    mock.renders.append(_render("d8", grant="g8", agent="Second", status="drawing", dataset=world.a, current={"panel": "p2", "title": "Plot 0", "index": 2}))
    cid = kind.make(mock, 1, world.a)
    world.show()
    found = world.button(kind, cid)
    page.wait_for_function("(b) => !b.disabled", arg=found.element_handle(timeout=30000), timeout=30000)
    card_stood(page)
    found.evaluate("(b) => { window.__old = b; }")
    return page, mock, kind, cid, found


def _tell(mock, news):
    if news == NEWS[0]:
        for row in mock.grants:
            row["last_used"] = "2026-12-11T14:00:07Z"
    elif news == NEWS[1]:
        next(r for r in mock.renders if r["id"] == "d8")["current"] = {"panel": "p2", "title": "Plot 1", "index": 2}
    else:
        mock.grants.append(grant("p9", name="Stranger", status="pending", datasets=[], scopes={}))


@pytest.mark.parametrize("press", ["mouse", "Space"])
@pytest.mark.parametrize("news", NEWS)
@pytest.mark.parametrize("name", GIVES)
def test_news_during_a_press_leave_the_card_it_began_on(world, name, news, press):  # noqa: F811
    page, mock, kind, cid, found = _asked(world, name)
    _down(page, found, press)
    _tell(mock, news)
    _heard(mock, page)
    assert found.evaluate("(b) => b === window.__old"), "the same button"
    if news == NEWS[2]:      # the new card moves nothing that stands
        assert page.locator(".agents-card[data-grant='p9']").count() == 1
    _up(page, press)
    world.takes(kind, cid)
    expect_stays(lambda: kind.done(page, mock, cid) == 1, "one press and no more", page=page, seconds=0.6)
    assert page.locator(".agents-too-soon").inner_text() == ""


@pytest.mark.parametrize("change", ["the one above it goes", "two change places"])
def test_a_card_keeps_its_place_in_the_page_while_others_move(world, change):  # noqa: F811
    page, mock, kind = world.open(), world.mock, GIVES["draw"]
    kind.make(mock, 1, world.a)
    cid = kind.make(mock, 2, world.a)
    world.show()
    found = world.button(kind, cid)
    page.wait_for_function("(b) => !b.disabled", arg=found.element_handle(timeout=30000), timeout=30000)
    found.scroll_into_view_if_needed()
    card_stood(page)
    found.evaluate("(b) => { window.__old = b; }")
    _down(page, found, "mouse")
    if change == "two change places":
        mock.renders.reverse()
    else:
        world.forget("r1")
    _heard(mock, page)
    assert found.evaluate("(b) => b === window.__old"), "the same button"
    _up(page, "mouse")
    assert page.locator(".agents-too-soon").inner_text() == ""
    world.takes(kind, cid)
    expect_stays(lambda: kind.done(page, mock, "r1") == 0, "the other one is not pressed", page=page, seconds=0.6)


@pytest.mark.parametrize("press", ["mouse", "Space", "finger"])
@pytest.mark.parametrize("change", ["what is behind the same words", "its words"])
@pytest.mark.parametrize("name", WHO)
def test_a_card_that_changed_under_the_press_gives_nothing_and_that_is_said(world, name, change, press):  # noqa: F811
    page, mock, kind, cid, found = _asked(world, name)
    row = next(r for r in (mock.renders if name == "draw" else mock.grants) if r["id"] == cid)
    _down(page, found, press)
    if change == "its words":
        row.update({"why": "Another reason."} if name == "draw" else {"name": "Another agent"})
    else:
        row["revision"] = 2      # no word of the card, and a field that the page does not know
    _heard(mock, page)
    page.wait_for_function("() => !document.contains(window.__old)", timeout=20000)
    _up(page, press)
    expect_stays(lambda: kind.done(page, mock, cid) == 0, "nothing is given", page=page, seconds=1)
    assert page.locator(".agents-too-soon[role=status]").inner_text(timeout=3000) == (TURNED if change == "its words" else SAID)
    card_stood(page)
    found.click()
    world.takes(kind, cid)


@pytest.mark.parametrize("name", WHO)
def test_who_slides_off_a_card_that_changed_is_told_nothing(world, name):  # noqa: F811
    page, mock, kind, cid, found = _asked(world, name)
    _down(page, found, "mouse")
    next(r for r in (mock.renders if name == "draw" else mock.grants) if r["id"] == cid)["revision"] = 2
    _heard(mock, page)
    page.wait_for_function("() => !document.contains(window.__old)", timeout=20000)
    box = found.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] + 60)
    _up(page, "mouse")
    expect_stays(lambda: kind.done(page, mock, cid) == 0 and page.locator(".agents-too-soon").inner_text() == "", "nothing is given and nothing said", page=page, seconds=1)


def test_a_card_that_stays_tells_the_day_when_that_is_over(world):  # noqa: F811
    """A time of today is told without its date, so the day is a part of what a card is made from."""
    page, mock, kind, cid, found = _asked(world, "review a request")
    row = next(g for g in mock.grants if g["id"] == cid)
    row["created"] = page.evaluate("() => new Date().toISOString()")
    _heard(mock, page)
    came = page.locator(f".agents-card[data-grant='{cid}'] .text-muted").first
    today = came.inner_text()
    assert len(today) == 5, "the case: a time of today, without its date"
    page.evaluate("() => { const Own = Date; window.Date = class extends Own { constructor(...a) { super(...(a.length ? a : [Own.now() + 86400000])); } }; }")
    row["last_used"] = "2026-12-11T14:00:08Z"      # the part is drawn anew for its own agents alone
    _heard(mock, page)
    page.wait_for_function("([el, was]) => { const now = document.querySelector(el).textContent; return now !== was && now.endsWith(was.slice(-5)); }",
                           arg=[f".agents-card[data-grant='{cid}'] .text-muted", today], timeout=20000)
