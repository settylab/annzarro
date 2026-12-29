"""A level given to an agent ends with the page it was given in, against a real server: a page that is loaded anew is asked before a drawing;
another tab neither ends the level nor draws by it; and the page that holds it goes on.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_levels import P1, _open_panel, _set_level, browser, owner_server, plot, view_of, world  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_agents_proposals import _wait  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402

# the page closes without a word
SILENT = """() => { const send = window.fetch; window.fetch = (to, how) => {
    if (!how || !how.keepalive) return send(to, how);
    sessionStorage.setItem('test-unsent', String(1 + Number(sessionStorage.getItem('test-unsent') || 0)));
    return new Promise(() => {}); }; }"""
CLAIM = """async ([render, owner]) => {
    const { createDrawApi } = await import('/static/js/agents/draw-api.js');
    try { await createDrawApi({ load: 'e'.repeat(16), getOwner: () => owner }).claim(render, 'same'); return 'taken'; } catch (error) { return error.code; } }"""


def _asked_for(world):
    return world.tool("render", dataset=world.a, set={"view": view_of({P1: plot(P1)})}, purpose="figure")["id"]


def _draw(rid):
    return f".agents-card[data-render='{rid}'] button:text-is('Draw')"


def _ended(world, page, rid):
    seen = {}

    def over():
        page.evaluate("() => new Promise((r) => setTimeout(r, 1000))")          # an agent may ask 60 times a minute
        seen.update(world.tool("get_render", id=rid))
        return seen["status"] in ("done", "partial", "failed")
    _wait(page, over, "the drawing ends", 90)
    return seen["status"]


def _asks(world, page):
    """A drawing asked for now waits for the user's press in ``page``, and is drawn after it."""
    rid = _asked_for(world)
    _open_panel(page, "For you")
    page.wait_for_selector(_draw(rid), timeout=30000)
    expect_stays(lambda: page.locator(_draw(rid)).count() == 1, "the question stands until it is answered", page=page, seconds=6.0)
    assert world.tool("get_render", id=rid)["status"] == "waiting_for_user", "nothing is drawn without a press"
    page.locator(_draw(rid)).click()
    assert _ended(world, page, rid) == "done"


def _ready(page):
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    page.wait_for_selector("#btn-agents:not([hidden])", timeout=30000)


@pytest.mark.parametrize("closes", ["with a word", "without a word"])
def test_a_page_that_is_reloaded_is_asked_before_a_drawing(world, closes):      # noqa: F811
    page = world.page()
    _set_level(world, page, "change")
    if closes == "without a word":
        page.evaluate(SILENT)
    page.reload()
    _ready(page)
    assert (page.evaluate("() => Number(sessionStorage.getItem('test-unsent'))") > 0) == (closes == "without a word")
    _asks(world, page)


@pytest.mark.parametrize("closes", ["with a word", "without a word"])
def test_a_page_the_user_comes_back_to_is_asked_before_a_drawing(world, closes):      # noqa: F811
    page = world.page()
    _set_level(world, page, "change")
    if closes == "without a word":
        page.evaluate(SILENT)
    page.goto("about:blank")
    page.go_back()
    _ready(page)
    _asks(world, page)


def test_the_page_that_holds_the_level_draws_with_no_press_and_a_copy_of_its_tab_ends_nothing(world):      # noqa: F811
    page = world.page()
    _set_level(world, page, "change")
    with page.context.expect_page() as opened:
        page.evaluate("() => { window.open(location.href); }")          # the tab's storage is copied, as for a duplicated tab
    _ready(opened.value)
    opened.value.wait_for_function("() => Object.keys(sessionStorage).some((k) => k.startsWith('annzarro-agent-page:'))")
    page.bring_to_front()
    expect_stays(lambda: world.grant()["level"] == "change", "the copy ends no level", page=page, seconds=6.0)
    assert _ended(world, page, _asked_for(world)) == "done"


def test_another_tab_takes_no_drawing_by_the_level_of_the_first(world):      # noqa: F811
    page, other = world.page(), world.page()
    _set_level(world, page, "change")
    page.route("**/claim", lambda route: route.abort())          # the page that may draw it has not come to it yet
    rid = _asked_for(world)
    assert other.evaluate(CLAIM, [rid, next(iter(world.headers.values()), None)]) == "needs_consent"
    page.unroute("**/claim")
    assert _ended(world, page, rid) == "done"
