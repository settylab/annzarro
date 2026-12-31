"""The line at the panel's lower end that says how much waits: where one agent waits to connect and nothing else does, its button opens that agent's
question. What a press does changes only with the button's word, and neither changes under the user's hand.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.agents_parts import show_part, shown_part
from annzarro.tests.browser.test_agents_press_guard import KINDS, browser, server, world  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_agents_proposals import _wait
from annzarro.tests.browser.waits import card_stood, dialog_open, expect_stays

expect = pytest.importorskip("playwright.sync_api").expect

LINE, ASK, ALLOW = ".agents-waits", ".agents-waits button", ".agents-dialog .btn-primary:has-text('Allow')"
REVIEW, SHOW = "Review\u2026", "Show"
GONE = "This request no longer waits: it ended, or you answered it in another page. Nothing was allowed here."
SIZES = pytest.mark.parametrize("size", [(1440, 900), (390, 844), (320, 640)], ids=["1440", "390", "320"])


def _at_agents(world, size=(1440, 900), waits=("review a request",)):  # noqa: F811
    """The panel stands at Agents, and then comes what waits. -> page, the ids of what came"""
    page = world.open()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    world.show()
    show_part(page, "Agents")
    return page, [KINDS[name].make(world.mock, n, world.a) for n, name in enumerate(waits, 1)]


def _says(page, word):
    expect(page.locator(ASK)).to_have_text(word, timeout=30000)


def _middle(page, css):
    box = page.locator(css).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _allowed(world):  # noqa: F811
    return len(world.mock.count("POST", "/allow"))


@SIZES
@pytest.mark.parametrize("press", ["mouse", "Enter"])
def test_the_line_opens_the_question_of_the_one_agent_that_waits(world, size, press):  # noqa: F811
    page, (cid,) = _at_agents(world, size)
    _says(page, REVIEW)
    assert page.inner_text(f"{LINE} span") == "1 request is waiting for you.", "no word that the agent chose"
    if press == "mouse":
        page.mouse.click(*_middle(page, ASK))
    else:
        page.focus(ASK)
        page.keyboard.press("Enter")
    dialog_open(page)
    assert shown_part(page) == "For you" and page.is_hidden(LINE) and _allowed(world) == 0
    page.keyboard.press("Escape")
    page.wait_for_selector(".agents-dialog", state="detached")
    assert page.evaluate("() => document.activeElement.closest('.agents-card')?.dataset.grant") == cid, "back at its card"


@pytest.mark.parametrize("waits", [("review a request", "review a request"), ("review a request", "draw"), ("draw",), ("accept",), ("start a guide",)], ids="+".join)
def test_anything_else_that_waits_is_shown_and_opens_nothing(world, waits):  # noqa: F811
    page, _ = _at_agents(world, waits=waits)
    expect(page.locator(f"{LINE} span")).to_contain_text(f"{len(waits)} ", timeout=30000)
    _says(page, SHOW)
    page.click(ASK)
    assert shown_part(page) == "For you"
    expect_stays(lambda: page.locator(".modal.show").count() == 0, "nothing opens", page=page, seconds=0.6)


@SIZES
@pytest.mark.parametrize("press", ["a double click", "Enter held down"])
def test_a_second_press_at_the_same_place_allows_nothing(world, size, press):  # noqa: F811
    """The test lays the line's button where Allow comes to stand. In a low, narrow window that is below its lower edge as the question opens,
    where no second click can meet it: the narrow one is a high one here."""
    if press == "a double click" and size[0] == 320:
        size = (320, 1000)
    page, _ = _at_agents(world, size)
    _says(page, REVIEW)
    page.click(ASK)
    dialog_open(page)
    x, y = _middle(page, ALLOW)
    assert press != "a double click" or y < size[1], f"the case: Allow is in the window as the question opens, {y} of {size[1]}"
    page.keyboard.press("Escape")
    page.wait_for_selector(".agents-dialog", state="detached")
    show_part(page, "Agents")
    page.add_style_tag(content=f"{ASK} {{ position: fixed; z-index: 9; left: {x - 20}px; top: {y - 10}px; width: 40px; height: 20px; padding: 0; }}")
    if press == "a double click":
        assert page.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('.agents-waits')", [x, y]), "the case: the button lies there"
        page.mouse.dblclick(x, y)
    else:
        page.focus(ASK)
        page.keyboard.down("Enter")
        for _ in range(400):      # the key's repeat, until the question takes an answer
            page.keyboard.down("Enter")
            if page.locator(".agents-dialog[data-answers]").count():
                break
        else:
            pytest.fail("the question never took an answer")
        for _ in range(8):
            page.keyboard.down("Enter")
        page.keyboard.up("Enter")
    expect_stays(lambda: _allowed(world) == 0, "nothing is allowed", page=page, seconds=1)
    dialog_open(page)
    page.click(ALLOW)
    _wait(page, lambda: _allowed(world) == 1, "the next press on Allow counts")


@pytest.mark.parametrize("hand", ["the pointer", "the focus"])
def test_the_button_is_for_the_agent_it_named_when_the_hand_came(world, hand):  # noqa: F811
    """That one goes and another comes: nothing opens, and it is said. Once the hand has gone the button is for the new one."""
    page, (cid,) = _at_agents(world)
    _says(page, REVIEW)
    if hand == "the pointer":
        page.mouse.move(*_middle(page, ASK))
    else:
        page.focus(ASK)
    world.mock.grants[:] = [g for g in world.mock.grants if g["id"] != cid]
    new = KINDS["review a request"].make(world.mock, 7, world.a)
    page.wait_for_selector(f".agents-card[data-grant='{new}']", state="attached", timeout=30000)
    page.wait_for_selector(f".agents-card[data-grant='{cid}']", state="detached", timeout=30000)
    if hand == "the pointer":
        page.mouse.down()
        page.mouse.up()
    else:
        page.keyboard.press("Enter")
    page.wait_for_function("(said) => document.getElementById('agents-panel').textContent.includes(said)", arg=GONE)
    expect_stays(lambda: page.locator(".modal.show").count() == 0, "no question opens", page=page, seconds=0.6)
    page.mouse.move(5, 5)
    show_part(page, "Agents")
    _says(page, REVIEW)
    page.click(ASK)
    dialog_open(page)
    page.click(ALLOW)
    _wait(page, lambda: len(world.mock.count("POST", f"{new}/allow")) == 1, "it is for the new one")


@pytest.mark.parametrize("hand", ["the pointer", "the focus"])
def test_the_word_stays_while_the_hand_is_on_it(world, hand):  # noqa: F811
    page, (cid,) = _at_agents(world)
    _says(page, REVIEW)
    if hand == "the pointer":
        page.mouse.move(*_middle(page, ASK))
    else:
        page.focus(ASK)
    KINDS["draw"].make(world.mock, 2, world.a)
    expect(page.locator(f"{LINE} span")).to_have_text("2 requests are waiting for you.", timeout=30000)
    expect_stays(lambda: page.inner_text(ASK) == REVIEW, "the word under the hand", page=page, seconds=1)
    page.route("**/api/v1/agent/state*", lambda route: None)      # no news comes that would paint the line anew
    if hand == "the pointer":
        page.mouse.move(5, 5)
    else:
        page.focus("#agents-tab-agents")
    expect(page.locator(ASK)).to_have_text(SHOW, timeout=3000)
    card_stood(page)
    page.click(ASK)
    expect_stays(lambda: page.locator(".modal.show").count() == 0, "it shows both", page=page, seconds=0.6)


def test_the_question_is_about_the_request_as_it_is_at_the_press(world):  # noqa: F811
    """The same agent asks under another name while the pointer rests on the button."""
    page, (cid,) = _at_agents(world)
    _says(page, REVIEW)
    page.mouse.move(*_middle(page, ASK))
    next(g for g in world.mock.grants if g["id"] == cid)["name"] = "Renamed agent"
    world.mock.bump()
    page.wait_for_function("(id) => document.querySelector(`.agents-card[data-grant='${id}']`)?.textContent.includes('Renamed agent')", arg=cid, timeout=30000)
    page.mouse.down()
    page.mouse.up()
    dialog_open(page)
    assert "Renamed agent" in page.inner_text(".agents-dialog")
