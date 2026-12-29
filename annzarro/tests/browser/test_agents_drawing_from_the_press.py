"""From the press on "Draw" on, the panel says what becomes of the drawing: the card, a line at the panel's lower end or the picture is there in
every frame, and a stop pressed in the first moment counts (static/js/agents/draw-rows.js). With a server and an agent of its own.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_level_page import _draw  # noqa: E402
from annzarro.tests.browser.test_agents_levels import _open_panel, browser, owner_server, plot, view_of, world  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.waits import card_stood, expect_stays  # noqa: E402

#: what stands there in each frame, one entry for each change: how many of the three; whether the line is in sight; whether a press on "Pause all agents" meets it
WATCH = """(rid) => {
    const root = document.getElementById('agents-panel'), log = window.__seen = [], one = (what) => root.querySelector(`.agents-card[${what}='${rid}']`);
    const pause = [...root.querySelectorAll('button')].find((b) => b.textContent === 'Pause all agents');
    const each = () => {
        const line = root.querySelector('.agents-drawing'), box = line && line.getBoundingClientRect(), stop = pause.getBoundingClientRect();
        const now = { there: [one('data-render') && 'card', line && line.textContent && 'line', one('data-drawn') && 'picture'].filter(Boolean).join(), says: line ? line.textContent.replace('Cancel', '') : '',
            hidden: !!line && !(box.height > 0 && box.top >= 0 && box.bottom <= innerHeight), covered: !pause.contains(document.elementFromPoint((stop.left + stop.right) / 2, (stop.top + stop.bottom) / 2)) };
        if (JSON.stringify(now) !== JSON.stringify(log[log.length - 1])) log.push(now);
        requestAnimationFrame(each);
    };
    each();
}"""
#: how far this button's end is above the lower end of the list, less 4 px
ROOM = "(b) => document.querySelector('#agents-panel .agents-below').getBoundingClientRect().top - 4 - b.getBoundingClientRect().bottom"
CLAIM = "**/renders/*/claim*"


def _asked(world, page):
    """A drawing of two plots that waits for the user, and its button, which has stood."""
    _open_panel(page, "For you")
    rid = world.tool("render", dataset=world.a, set={"view": view_of({f"cell-plot-{n}": plot(f"cell-plot-{n}") for n in (1, 2)})}, purpose="figure")["id"]
    found = page.locator(_draw(rid))
    found.wait_for(timeout=30000)
    return rid, found


def _status(world, rid):
    return next(r["status"] for r in world.state()["renders"] if r["id"] == rid)


@pytest.mark.parametrize("size", [(1500, 1000), (1280, 720), (390, 844), (1280, 480)], ids=lambda size: "x".join(map(str, size)))
def test_something_says_so_in_every_frame_and_more_presses_there_neither_start_nor_end_a_drawing(world, size):  # noqa: F811
    page = world.page()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    rid, found = _asked(world, page)
    height = size[1]
    for _ in range(4):      # "Draw" at the lower end of the list, where the line comes
        room = found.evaluate(ROOM)
        if room < 0:
            found.evaluate("(b, room) => { document.getElementById('agents-panel').scrollTop -= room; }", room)
        elif room > 4 and height > 420:
            height = max(420, height - int(room))
            page.set_viewport_size({"width": size[0], "height": height})
    card_stood(page)
    box = found.bounding_box()
    at = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    ended, asked = [], len(world.state()["renders"])
    page.on("request", lambda r: ended.append(r.url) if r.method == "POST" and r.url.split("?")[0].endswith(("/cancel", "/decline")) else None)
    page.evaluate(WATCH, rid)
    for _ in range(5):
        page.mouse.click(*at, delay=300)      # as long as a hand's press
    page.wait_for_selector(f".agents-card[data-drawn='{rid}']", state="attached", timeout=60000)
    seen = page.evaluate("() => window.__seen")
    assert all(now["there"] for now in seen), f"in every frame one of them: {seen}"
    assert not any(now["hidden"] for now in seen), f"the line is in sight: {seen}"
    assert not any(now["covered"] for now in seen), f"and not over the stop for all: {seen}"
    says = [now["says"] for now in seen if now["says"]]
    assert says[0].startswith("Waiting to draw 2 plots for ") and sum(a != b and b.startswith("Waiting to draw") for a, b in zip([""] + says, says)) == 1, says
    assert ended == [] and _status(world, rid) == "done"
    assert len(world.state()["renders"]) == asked, "no further drawing"


@pytest.mark.parametrize("stop", ["Cancel", "Pause all agents", "Revoke"])
def test_a_stop_in_the_first_moment_ends_it_and_nothing_is_drawn(world, stop):  # noqa: F811
    page = world.page()
    rid, found = _asked(world, page)
    page.route(CLAIM, lambda route: None)      # the page asks for it, and the answer is not there yet
    card_stood(page)
    found.click()
    line = page.locator(".agents-drawing", has_text="Waiting to draw 2 plots")
    line.wait_for(timeout=10000)
    if stop == "Cancel":
        line.get_by_text("Cancel", exact=True).click()
    elif stop == "Revoke":
        _open_panel(page, "Agents")
        page.locator(".agents-row button:text-is('Revoke')").click()
        page.click(".agents-row .session-card-ask button:has-text('Revoke')")
    else:
        page.click("button:text-is('Pause all agents')")
    line.wait_for(state="hidden", timeout=10000)
    page.unroute(CLAIM)      # what was held goes on now
    expect_stays(lambda: page.locator(".agents-drawing, .agents-card[data-drawn]").count() == 0, "a stop ends the drawing for good", page=page, seconds=5)
    assert _status(world, rid) in ("cancelled", "declined")
