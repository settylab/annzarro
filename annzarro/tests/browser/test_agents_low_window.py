"""In a low window (720 x 450 is 1440 x 900 at 200 %) the Agents panel takes the whole height, so that what gives a right is read before it is pressed."""
import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_notices_aside import RAISE, STAND
from annzarro.tests.browser.test_agents_page import _render
from annzarro.tests.browser.test_agents_press_guard import KINDS, browser, server, world  # noqa: F401
from annzarro.tests.browser.test_agents_proposals import _previewing
from annzarro.tests.browser.waits import card_stood, expect_stays

#: between the parts' names and the foot, and nothing lies over it
IN_SIGHT = """(el) => { const b = el.getBoundingClientRect(), below = document.querySelector('.agents-tabs').getBoundingClientRect().bottom, above = document.querySelector('.agents-below').getBoundingClientRect().top;
    const at = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    return { whole: b.top >= below - 1 && b.bottom <= above + 1, free: !!at && (el === at || el.contains(at)) }; }"""
WHOLE = {"whole": True, "free": True}
#: how far the top of `el` is above the panel's part, in px: more than 0 is out of sight
ABOVE = "(el) => document.querySelector('.agents-tabs').getBoundingClientRect().bottom - el.getBoundingClientRect().top"


def _low(world, width=720, height=450):  # noqa: F811
    page = world.open()
    page.set_viewport_size({"width": width, "height": height})
    return page


@pytest.mark.parametrize("width", [720, 1100], ids=["over the view", "beside the view"])
@pytest.mark.parametrize("comes", ["before the panel opens", "while it is open"])
@pytest.mark.parametrize("name", ["draw", "review a request", "accept"])
def test_the_way_to_a_cards_yes_leads_past_its_first_words(world, name, comes, width):  # noqa: F811
    """A card can be higher than the window. Nothing but the user puts the panel at a button whose words are out of sight above; at the end of the way
    the yes stands whole and free, and Lock stays in sight."""
    page, kind = _low(world, width), KINDS[name]
    if comes == "while it is open":
        world.show()
        kind.make(world.mock, 1, world.a)
    else:
        kind.make(world.mock, 1, world.a)
        world.show()
    card = page.locator(f".agents-card[data-{kind.attr}]").first
    yes = card.locator("button", has_text=kind.button).first
    yes.wait_for(timeout=30000)
    first = card.locator("xpath=./*[normalize-space()][1]")
    expect_stays(lambda: first.evaluate(ABOVE) <= 1, "nothing goes past the first words by itself", page=page, seconds=2.5)
    if comes == "before the panel opens":
        assert first.evaluate("(el) => el.getBoundingClientRect().top + 20 < innerHeight"), "the card can be seen to begin"
    last = card.locator("button").last
    last.evaluate("(b) => b.scrollIntoView({ block: 'end' })")
    assert yes.evaluate(IN_SIGHT) == WHOLE and last.evaluate(IN_SIGHT) == WHOLE, last.inner_text()
    assert page.locator("#agents-panel button:text-is('Lock')").evaluate(IN_SIGHT)["free"]


@pytest.mark.parametrize("notice", [False, True], ids=["alone", "with a notice"])
@pytest.mark.parametrize("name", ["draw", "review a request", "accept"])
@pytest.mark.parametrize("size", [(720, 450), (390, 560)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_pause_all_is_in_sight_when_the_panel_opens_and_counts_at_once(world, size, name, notice):  # noqa: F811
    page = _low(world, *size)
    KINDS[name].make(world.mock, 1, world.a)
    if notice:
        page.evaluate(RAISE, 1)
        page.wait_for_function(STAND, arg=1)
    world.show()
    assert page.evaluate("() => 'low' in document.getElementById('agents-panel').dataset")
    page.locator(f".agents-card[data-{KINDS[name].attr}] button", has_text=KINDS[name].button).first.wait_for(timeout=30000)
    pause = page.locator("[data-focus-key='pause-all']")
    expect_stays(lambda: pause.evaluate(IN_SIGHT)["free"], "nothing lies over it, and the panel does not go on by itself", page=page, seconds=1.0)
    box = pause.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-all']\").textContent === 'Resume all agents'")
    assert world.mock.paused


@pytest.mark.parametrize("why", ["all are paused", "no agent is left"])
def test_where_no_stop_can_be_pressed_the_card_is_in_sight(world, why):  # noqa: F811
    """Resume gives something back, and a Pause all that is switched off stops nothing: the panel does not open at them."""
    page = _low(world, 720, 340)
    if why == "all are paused":
        world.mock.paused = True
    else:
        for grant in world.mock.grants:
            grant["status"] = "revoked"
    KINDS["draw"].make(world.mock, 1, world.a)
    world.show()
    card = page.locator(f".agents-card[data-{KINDS['draw'].attr}]").first
    card.wait_for(timeout=30000)
    assert page.locator("[data-focus-key='pause-all']:not([data-stops]), [data-focus-key='pause-all']:disabled").count() == 1, "the case"
    first = card.locator("xpath=./*[normalize-space()][1]")
    expect_stays(lambda: first.evaluate(IN_SIGHT)["free"] and first.evaluate(ABOVE) <= 1, "the card's first words stand in sight", page=page, seconds=1.0)


@pytest.mark.parametrize("how", ["the cross", "Escape"])
def test_undo_and_the_agents_button_are_back_when_the_panel_closes(world, how):  # noqa: F811
    page = _low(world)
    KINDS["draw"].make(world.mock, 1, world.a)
    world.show()
    covered = "() => { const b = document.getElementById('btn-agents').getBoundingClientRect(); return !document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2).closest('#btn-agents'); }"
    assert page.evaluate(covered), "the panel lies over it, else this shows nothing"
    if how == "Escape":
        page.keyboard.press("Escape")
    else:
        page.click("#agents-panel .btn-close")
    page.wait_for_selector("#agents-panel", state="hidden")
    assert not page.evaluate(covered)
    for button in ("#view-undo", "#view-redo"):
        assert page.locator(button).evaluate("(b) => { const r = b.getBoundingClientRect(), at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return b === at || b.contains(at); }")


@pytest.mark.parametrize("width", [720, 1100], ids=["over the view", "beside the view"])
def test_a_dialog_the_panel_opens_lies_over_it(world, width):  # noqa: F811
    page, kind = _low(world, width), KINDS["review a request"]
    kind.make(world.mock, 1, world.a)
    world.show()
    card_stood(page)
    page.locator(".agents-card button", has_text=kind.button).first.click()
    page.wait_for_selector(".modal.show .modal-content")
    page.wait_for_function("""() => { const m = document.querySelector('.modal.show .modal-content').getBoundingClientRect();
        return document.elementFromPoint(m.right - 8, Math.max(m.top, 0) + 8)?.closest('.modal.show'); }""")


def test_the_panel_takes_the_whole_height_only_while_the_window_is_low(world):  # noqa: F811
    page = world.open()
    world.mock.renders.append(_render("r1", dataset=world.a))
    top = "() => Math.round(document.getElementById('agents-panel').getBoundingClientRect().top)"
    page.set_viewport_size({"width": 720, "height": 900})
    world.show()
    below = page.evaluate(top)
    assert below > 100, "under the header's buttons, as ever"
    page.set_viewport_size({"width": 720, "height": 450})
    page.wait_for_function(f"() => ({top})() === 0")
    page.set_viewport_size({"width": 720, "height": 900})
    page.wait_for_function(f"(was) => ({top})() === was", arg=below)


def test_a_previews_bar_lies_over_the_panel(browser, server):  # noqa: F811
    """An agent's view on the screen always carries its label, with Keep and Discard."""
    ctx, page, _mock, _row = _previewing(server, browser)
    page.set_viewport_size({"width": 720, "height": 450})
    page.locator("#agents-panel").wait_for(state="hidden")
    page.click("#btn-agents")
    page.wait_for_function("() => Math.round(document.getElementById('agents-panel').getBoundingClientRect().top) === 0")
    for key in ("preview-keep", "preview-discard"):
        assert page.locator(f"#agents-preview-bar [data-focus-key='{key}']").evaluate(
            "(b) => { const r = b.getBoundingClientRect(); return b.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); }"), key
    ctx.close()


@pytest.mark.parametrize("size", [(720, 450), (390, 560), (1100, 450)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_panels_end_can_be_scrolled_above_a_previews_bar(browser, server, size):  # noqa: F811
    """The bar lies over everything: what stood under it at the panel's end could not be pressed however far the panel was scrolled."""
    ctx, page, mock, _row = _previewing(server, browser)
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.click("#btn-agents")
    page.wait_for_function("() => 'low' in document.getElementById('agents-panel').dataset")
    pause = page.locator("[data-focus-key='pause-all']")
    assert pause.evaluate(IN_SIGHT)["free"], "the stop for all is in sight beside the bar"
    under = """() => { const panel = document.getElementById('agents-panel'), bar = document.getElementById('agents-preview-bar').getBoundingClientRect(); panel.scrollTop = panel.scrollHeight;
        return [...panel.querySelectorAll('button, summary')].filter((b) => b.checkVisibility()).filter((b) => { const r = b.getBoundingClientRect(); return r.bottom > bar.top + 1 && r.right > bar.left && r.left < bar.right; })
            .map((b) => b.textContent.trim()); }"""
    for part in ("For you", "Agents"):
        show_part(page, part)
        assert page.evaluate(under) == [], f"at the end of {part} nothing to press stands under the bar"
    assert page.evaluate("() => document.getElementById('agents-panel').getBoundingClientRect().bottom <= document.getElementById('agents-preview-bar').getBoundingClientRect().top + 1"), "nor words"
    pause.evaluate("(b) => b.scrollIntoView({ block: 'nearest' })")
    box = pause.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_function("() => document.querySelector(\"[data-focus-key='pause-all']\").textContent === 'Resume all agents'")
    assert mock.paused
    page.click("#agents-preview-bar [data-focus-key='preview-discard']")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    page.wait_for_function("() => Math.round(document.getElementById('agents-panel').getBoundingClientRect().bottom) === innerHeight")
    ctx.close()


def test_the_panel_ends_above_the_bar_also_where_the_header_grows(browser, server):  # noqa: F811
    """Another line in the header makes the room too low while the window keeps its size."""
    ctx, page, _mock, _row = _previewing(server, browser)
    page.set_viewport_size({"width": 720, "height": 900})
    page.click("#btn-agents")
    top = page.evaluate("() => document.getElementById('agents-panel').getBoundingClientRect().top")
    low = "() => 'low' in document.getElementById('agents-panel').dataset"
    page.set_viewport_size({"width": 720, "height": int(top) + 400})
    expect_stays(lambda: not page.evaluate(low), "the case: the room is just enough", page=page, seconds=0.5)
    page.evaluate("() => { const line = document.createElement('div'); line.style.height = '60px'; document.getElementById('btn-agents').parentElement.prepend(line); document.getElementById('btn-agents').style.marginTop = '60px'; }")
    page.wait_for_function(low)
    page.wait_for_function("() => document.getElementById('agents-panel').getBoundingClientRect().bottom <= document.getElementById('agents-preview-bar').getBoundingClientRect().top + 1", timeout=5000)
    ctx.close()
