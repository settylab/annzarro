"""A drawing of several plots under "Drawn for you": each plot's buttons are for that plot alone, and have a time of their own
(static/js/agents/drawn-section.js, press-guard.js). The agent routes are the mock's.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_page import _drawn_plot, browser, on_server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.waits import card_stood  # noqa: E402

PLOTS = 8
#: whether the whole button is in sight in the list
IN_SIGHT = """(b) => { const box = b.getBoundingClientRect(), list = document.getElementById('agents-panel').getBoundingClientRect(), below = document.querySelector('#agents-panel .agents-below');
    return box.top >= list.top && box.bottom <= Math.min(innerHeight, below.getBoundingClientRect().top); }"""
TITLES = "() => window.PanelManager.getActivePanels().map((p) => document.querySelector(`.tile[data-tile-id='${p.getId()}'] .tile-title`).value)"


@pytest.fixture
def drawing(browser, on_server):  # noqa: F811
    """A drawing of five plots under "Drawn for you", in one card."""
    ctx, page = _drawn_plot(browser, on_server[0])
    mock = ctx.agent_mock
    [drawn], [detail] = mock.drawn, mock.details["d1"]
    [old] = drawn["panels"]
    config = detail["panel_set"]["document"]["view"]["layout"]["panelConfigs"][old["id"]]
    names = [f"cell-plot-D{n}" for n in range(1, PLOTS + 1)]
    drawn["panels"] = [{**old, "id": name, "title": f"Drawn {n}"} for n, name in enumerate(names, 1)]
    drawn["id"] = "d2"      # another drawing: what a drawing is of never changes, and the page asks for it once
    mock.details["d2"] = [{"panel": name, "panel_set": {"document": {"view": {"layout": {"panelConfigs": {name: {**config, "id": name, "title": f"Drawn {n}"}}}}}}}
                          for n, name in enumerate(names, 1)]
    mock.bump()
    page.locator(".agents-drawn-plot").nth(PLOTS - 1).wait_for(timeout=30000)
    yield page
    ctx.close()


@pytest.mark.parametrize("size", [(1500, 600), (1280, 720), (390, 844)], ids=lambda size: "x".join(map(str, size)))
@pytest.mark.parametrize("nth", [1, 3, PLOTS])
def test_the_first_press_opens_the_plot_it_is_for_also_while_others_are_out_of_sight(drawing, size, nth):
    page = drawing
    page.set_viewport_size({"width": size[0], "height": size[1]})
    buttons = page.locator(".agents-drawn-plot").get_by_text("Add to view", exact=True)
    found = buttons.nth(nth - 1)
    card_stood(page)      # the window has its size, and the page has drawn itself in it, before the user looks for the plot
    found.evaluate("(b) => b.scrollIntoView({ block: 'nearest' })")
    assert not all(buttons.nth(n).evaluate(IN_SIGHT) for n in range(PLOTS)), "the case: another plot of the drawing is out of sight"
    card_stood(page)      # the user has looked at it
    box = found.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    assert found.evaluate("(b, [x, y]) => b.contains(document.elementFromPoint(x, y))", [x, y]), "nothing lies over it"
    page.mouse.click(x, y)
    page.wait_for_function("() => window.PanelManager.getActivePanels().length === 2 || document.querySelector('.agents-too-soon').textContent"
                           " || document.querySelector('.agents-drawn [role=status]').textContent", timeout=20000)
    assert page.locator(".agents-too-soon").inner_text() == "", "nothing was refused"
    page.wait_for_function("() => window.PanelManager.getActivePanels().length === 2", timeout=20000)
    assert page.evaluate(TITLES)[-1] == f"Drawn {nth}"


@pytest.mark.parametrize("key", ["Enter", "Space"])
def test_a_key_opens_the_plot_that_has_the_focus_also_after_the_card_was_drawn_anew(drawing, key):
    page = drawing
    page.set_viewport_size({"width": 1280, "height": 720})
    plots = page.locator(".agents-drawn-plot")
    plots.nth(1).get_by_text("Download", exact=True).focus()
    page.keyboard.press("Tab")
    found = plots.nth(2).get_by_text("Add to view", exact=True)
    assert found.evaluate("(b) => b === document.activeElement"), "the case: the third plot's, by Tab"
    mock = page.context.agent_mock
    mock.drawn[0]["description"] = "drawn anew"
    mock.bump()
    page.locator(".agents-drawn", has_text="drawn anew").wait_for(timeout=20000)
    assert found.evaluate("(b) => b === document.activeElement"), "after the card is drawn anew"
    card_stood(page)
    page.keyboard.press(key)
    page.wait_for_function("() => window.PanelManager.getActivePanels().length === 2", timeout=20000)
    assert page.evaluate(TITLES)[-1] == "Drawn 3"
