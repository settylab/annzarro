"""Lock, and Decline of the proposal on screen: the server is asked at the press, however long the step back to the user's view takes.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.server.agent import owner
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_keep_over_another_view import BAR, KEEP
from annzarro.tests.browser.test_agents_levels import _open_panel, _set_level, _size, owner_server, world  # noqa: F401  (the last two are fixtures)
from annzarro.tests.browser.test_agents_preview_meets_a_step import FIRST_WRITE_WAITS
from annzarro.tests.browser.test_agents_proposals import (  # noqa: F401  (`server` and `browser` are fixtures)
    CELLS, CHANGED, FEWER, ONE, P1, SETTLED, _card, _doc, _entry_written, _open, _results, _sharing, _tiles, _wait, browser, server)
from annzarro.tests.browser.waits import dialog_open, expect_stays

#: the button and the request it sends
STOPS = {"Lock": (".agents-panel-head button:text-is('Lock')", "DELETE", "/agent/owner"),
         "Decline": (".agents-proposal button:text-is('Decline')", "POST", "/decline")}


@pytest.mark.parametrize("stop", STOPS)
def test_the_server_is_asked_while_the_users_cells_still_load(server, browser, stop):  # noqa: F811
    _, a, _ = server
    button, method, tail = STOPS[stop]
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock, ONE)
    row = mock.propose(_doc(CHANGED, subset=FEWER), dataset=a)
    card = _card(page, row)
    _entry_written(page)
    cells = page.evaluate(CELLS)
    page.click(f"{card} button:has-text('Preview')")
    page.wait_for_selector(KEEP, timeout=60000)
    _wait(page, lambda: page.evaluate(CELLS) != cells, "the proposal's cells are on screen")
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")
    held, asked, holding = [], [], [True]
    page.route("**/api/v1/data/**", lambda route: held.append(route) if holding else route.fallback())
    page.route(f"**{tail}*", lambda route: asked.append(route) if holding and route.request.method == method else route.fallback())
    _card(page, row, ready=False)      # the panel left when the proposal opened
    show_part(page, "For you" if stop == "Decline" else "Agents")
    page.click(button)
    _wait(page, lambda: held, "the step back asks for the user's cells")
    # the cells are not let go before this is seen: a stop that waits for them is never asked for
    _wait(page, lambda: asked, "the server is asked, though the user's cells still load", timeout=5)
    assert len(asked) == 1
    assert page.query_selector(f"{BAR} button:text-is('Keep'):not([disabled])") is None, "what is stopped can no longer be kept"
    if stop == "Lock":
        assert page.inner_text(".agents-panel-head button:text-is('Locking…')") and page.get_attribute("#btn-agents", "data-state") != "locked", "not said before it is so"
    asked[0].fallback()
    _wait(page, lambda: mock.count(method, tail.rsplit("/", 1)[1]), "the server has it")
    if stop == "Lock":
        page.wait_for_selector("#btn-agents[data-state='locked']")
    assert held, "the user's cells still load"
    holding.clear()
    for route in held:
        route.fallback()
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    _wait(page, lambda: page.evaluate(SETTLED) and page.evaluate(CELLS) == cells, "the user's view stands, with their cells")
    assert _tiles(page) == [P1] and not mock.count("POST", "/accept")
    if stop == "Lock":
        # a page that is locked may tell the agent nothing: the proposal waits, and is there after the next unlock
        assert "discarded" not in _results(mock) and row["status"] == "pending"
        page.click("#btn-agents")
        dialog_open(page)
        assert "Every page of yours is locked, and “Without asking, this agent may…” has ended for all your agents. Agents you allowed can still read" in page.inner_text(".agents-dialog")
        page.fill("#agents-unlock-key", owner.make_unlock_key(mock.app.config)[0])
        page.click(".agents-dialog button:has-text('Unlock')")
        page.wait_for_selector(f"{card} button:has-text('Decline')", timeout=30000)
    ctx.close()


def test_nothing_is_applied_without_a_press_once_lock_is_pressed(world):  # noqa: F811
    """The server has not heard of the Lock yet, and would still say yes to a change that the level allows."""
    page = world.page()
    page.evaluate(FIRST_WRITE_WAITS)      # until then nothing is applied
    _set_level(world, page, "change")
    proposed = world.propose(9)
    page.wait_for_selector(f".agents-proposal[data-proposal='{proposed['proposal']}']", state="attached", timeout=30000)
    held, accepts = [], []
    page.route("**/agent/owner*", lambda route: held.append(route) if route.request.method == "DELETE" else route.fallback())
    page.on("request", lambda request: accepts.append(request.url) if request.url.partition("?")[0].endswith("/accept") else None)
    _open_panel(page)
    page.click(STOPS["Lock"][0])
    _wait(page, lambda: held, "the server is asked")
    page.evaluate("() => window.write()")
    expect_stays(lambda: not accepts and _size(page) == 3, "nothing is applied", page=page, seconds=5.0)
    held[0].fallback()
    page.wait_for_selector("#btn-agents[data-state='locked']")
    assert _size(page) == 3 and world.status(proposed)["applied"] is None
