"""A button pressed with the mouse while the panels still move into the room of a closed or a new one is pressed.

The page is opened by an ordinary link, and the user closes or splits a panel by its own button. The press goes to a place, as a hand's does: Undo stands
still while the panels move. Firefox gave such a press to its button before as well, so its rows hold what is right already.
"""
import pytest

from annzarro.tests.browser.test_plot_options import A, _cfgs, _open, server  # noqa: F401
from annzarro.tests.browser.waits import _wait

playwright = pytest.importorskip("playwright.sync_api")

HEARD = """() => { window.__heard = []; addEventListener('pointerdown', (e) => window.__heard.push(e.target.closest('button')?.id || e.target.closest('button')?.className || e.target.tagName), true); }"""


def _middle(page, selector):
    box = page.locator(selector).bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    assert page.evaluate("([x, y, s]) => !!document.elementFromPoint(x, y)?.closest(s)", [x, y, selector]), f"the case: {selector} is in sight"
    return x, y


@pytest.fixture(scope="module", params=["chromium", "webkit", "firefox"])
def browser(request):
    with playwright.sync_playwright() as p:
        engine = getattr(p, request.param).launch()
        yield engine
        engine.close()


@pytest.mark.parametrize("ms", [0, 60, 150, 300])
@pytest.mark.parametrize("act", ["tile-close", "tile-split-h"])
def test_undo_pressed_as_the_panels_move_undoes(browser, server, act, ms):  # noqa: F811
    context = browser.new_context(viewport={"width": 1500, "height": 1000}, reduced_motion="no-preference")
    try:
        page = context.new_page()
        _open(page, server, _cfgs())
        tiles = page.locator(".tile[data-tile-id], .tile-selector")
        before = tiles.count()
        page.evaluate(HEARD)
        undo, button = _middle(page, "#view-undo"), _middle(page, f".tile[data-tile-id='{A}'] .{act}")
        page.mouse.click(*button)
        page.evaluate("(ms) => new Promise((r) => setTimeout(r, ms))", ms)      # the moment asked about, by the page's own clock
        page.mouse.click(*undo)
        _wait(page, lambda: len(page.evaluate("() => window.__heard")) == 2, "both presses were made")
        assert page.evaluate("() => window.__heard")[1] == "view-undo", "the second press is Undo's"
        if act == "tile-close":
            _wait(page, lambda: tiles.count() == before, "and Undo brings the panel back")
    finally:
        context.close()
