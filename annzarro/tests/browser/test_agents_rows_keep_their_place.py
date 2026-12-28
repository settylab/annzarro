"""No stop in the list of agents changes its place while the user's hand is there (static/js/agents/panel-rows.js): two agents are paused one right after the
other, at the places where their buttons stood before the first press. A real server and two real agents.

Needs Playwright (Chromium, or another with --engine); skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from types import SimpleNamespace

import pytest

from annzarro.tests.browser.agent_standin import connected
from annzarro.tests.browser.test_agents_choose_datasets import GIVE, agents, choosing, closed, tick
from annzarro.tests.browser.test_agents_every_dataset import RULE, confirm, press
from annzarro.tests.browser.test_agents_layout_moves import CLOSE, _aim, _press, _two_plots
from annzarro.tests.browser.test_agents_levels import _open_panel, _set_level, browser, owner_server, world  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

PLACES = """() => Object.fromEntries([...document.querySelectorAll('#agents-panel .agents-row .btn, #agents-panel .agents-foot .btn')]
    .filter((el) => /^(pause|revoke)-/.test(el.dataset.focusKey || '')).map((el) => { const r = el.getBoundingClientRect(); return [el.dataset.focusKey, [Math.round(r.x), Math.round(r.y)]]; }))"""
WHOLE = "() => [...document.querySelectorAll('.agents-row-text')].every((el) => el.scrollHeight <= el.clientHeight + 1 && !el.hasAttribute('data-cut') && !el.style.height)"


def _two(world, by="mouse", width=1500, height=1000):  # noqa: F811
    """The panel with two agents: the first may change the view and has not been used, the second came after it."""
    page_id, made = world.page_id, world.browser
    if by == "finger":
        world.browser = SimpleNamespace(new_context=lambda **how: made.new_context(**{**how, "has_touch": True}))
    page = world.page()
    world.browser = made
    second = connected(world.root, world.user, world.folder, "The second one", page_id, [world.a])
    _set_level(world, page, "change")
    _open_panel(page)
    page.wait_for_function("() => document.querySelectorAll('.agents-row').length === 2", timeout=20000)
    page.set_viewport_size({"width": width, "height": height})
    card_stood(page)          # the panel has taken its new size
    page.evaluate("(id) => document.querySelector(`[data-focus-key='pause-${id}']`).scrollIntoView({ block: 'end' })", second.grant)
    return page, second


def _lies_free(page, *keys):
    under = "([x, y]) => { const el = document.elementFromPoint(x, y); return el && (el.dataset.focusKey || el.className || el.tagName); }"
    assert [page.evaluate(under, _middle(page, key)) for key in keys] == list(keys), "the case: both buttons are in sight"


def _wheeled_free(page, key):
    """In a window this narrow the panel's lower end, which tells of the agent that has just connected, may lie over the last button in sight: the user scrolls on, and the hand stays."""
    page.mouse.move(5, 5)
    page.wait_for_function(WHOLE, timeout=20000)          # every row has its whole height, so the wheel is the last that moves them
    card_stood(page)
    under = "(key) => { const end = document.querySelector('.agents-below').getBoundingClientRect(); return end.height ? Math.ceil(document.querySelector(`[data-focus-key='${key}']`).getBoundingClientRect().bottom - end.top) : 0; }"
    by = page.evaluate(under, key)
    if by > 0:
        page.mouse.move(160, 600)
        page.mouse.wheel(0, by + 8)
        page.wait_for_function(f"(key) => ({under})(key) <= 0", arg=key, timeout=5000)
        card_stood(page)


def _middle(page, key):
    box = page.locator(f"[data-focus-key='{key}']").bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _press_at(page, by, place):
    (page.mouse.click if by == "mouse" else page.touchscreen.tap)(*place)


def _paused(world):  # noqa: F811
    return {grant["id"]: grant["paused"] for grant in world.state()["grants"] if grant["status"] == "allowed"}


@pytest.fixture(autouse=True)
def _a_folder_for_the_second(world, tmp_path):  # noqa: F811
    world.folder = tmp_path / "second"
    world.folder.mkdir()


@pytest.mark.parametrize("width", [1500, 320])
@pytest.mark.parametrize("by", ["mouse", "finger"])
def test_two_agents_paused_one_after_the_other_are_both_paused(world, by, width):  # noqa: F811
    page, second = _two(world, by, width, 1000 if width == 1500 else 1200)
    if width == 320:
        _wheeled_free(page, f"pause-{second.grant}")
    _lies_free(page, f"pause-{world.gid}", f"pause-{second.grant}")
    before = page.evaluate(PLACES)
    first, then = (_middle(page, f"pause-{gid}") for gid in (world.gid, second.grant))
    _press_at(page, by, first)
    page.wait_for_function("(id) => document.querySelector(`[data-focus-key='pause-${id}']`).textContent === 'Resume'", arg=world.gid, timeout=20000)      # its row is drawn anew
    after = page.evaluate(PLACES)
    _press_at(page, by, then)
    page.wait_for_function("(id) => document.querySelector(`[data-focus-key='pause-${id}']`).textContent === 'Resume'", arg=second.grant, timeout=20000)
    assert _paused(world) == {world.gid: True, second.grant: True}
    assert after == before, "and no Pause, Resume or Revoke stands elsewhere"


def test_no_stop_moves_while_the_hand_is_there_and_by_one_line_at_most_as_it_goes(world):  # noqa: F811
    """The row that was paused then gives back the line it needs no more, and the browser may keep the place itself again (its scroll anchor)."""
    page, second = _two(world)
    key, first = f"pause-{second.grant}", f"pause-{world.gid}"
    anchors = page.evaluate("() => CSS.supports('overflow-anchor', 'none')")
    turned = "(to) => getComputedStyle(document.getElementById('agents-panel')).overflowAnchor === to"
    height = "() => document.querySelector('.agents-row').offsetHeight"
    page.mouse.move(5, 5)          # the hand was here while the level was chosen
    page.wait_for_function(WHOLE, timeout=20000)
    page.evaluate("(key) => document.querySelector(`[data-focus-key='${key}']`).scrollIntoView({ block: 'end' })", key)          # the first row has its whole height now
    _lies_free(page, first, key)
    assert page.evaluate("() => document.getElementById('agents-panel').scrollTop") > 0, "the case: a list that is scrolled"
    before = _middle(page, key)
    page.mouse.click(*_middle(page, first))
    page.wait_for_function("(id) => document.querySelector(`[data-focus-key='pause-${id}']`).textContent === 'Resume'", arg=world.gid, timeout=20000)
    assert _middle(page, key) == before, f"while the hand is there (the browser has a scroll anchor: {anchors})"
    assert not anchors or page.evaluate(turned, "none")
    held = page.evaluate(height)
    page.mouse.move(5, 5)
    page.wait_for_function(WHOLE, timeout=20000)
    card_stood(page)
    less, moved = held - page.evaluate(height), _middle(page, key)[1] - before[1]
    assert -less - 2 < moved < 2, f"by the line that went and no more, not by {moved} px (the row is {less} px shorter; an anchor: {anchors})"
    assert not anchors or page.evaluate(turned, "auto")


@pytest.mark.parametrize("then", ["the press", "the news"])
def test_a_page_that_stood_still_has_seen_no_hand_go(world, then):  # noqa: F811
    """A Pause, then the page draws for 12 s and takes in nothing: the user is on the way to the next one, and it stands where they saw it, though the row above needs a line less."""
    page, second = _two(world)
    key, first = f"pause-{second.grant}", f"pause-{world.gid}"
    page.mouse.move(5, 5)          # the hand was here while the level was chosen
    page.wait_for_function(WHOLE, timeout=20000)
    page.evaluate("(key) => document.querySelector(`[data-focus-key='${key}']`).scrollIntoView({ block: 'end' })", key)          # the first row has its whole height now
    _lies_free(page, first, key)
    before, height = _middle(page, key), page.evaluate("() => document.querySelector('.agents-row').offsetHeight")
    page.evaluate("""() => document.getElementById('agents-panel').addEventListener('click', () => setTimeout(() => {
        const end = performance.now() + 12000; while (performance.now() < end); window.__stood = true; }, 0), { once: true, capture: true })""")
    page.mouse.click(*_middle(page, first))
    if then == "the news":
        page.wait_for_function("(key) => window.__stood && document.querySelector(`[data-focus-key='${key}']`).textContent === 'Resume'", arg=first, timeout=30000)
        assert _middle(page, key) == before, "the next stop stands where it stood"
    page.mouse.click(*before)
    page.wait_for_function("(keys) => keys.every((key) => document.querySelector(`[data-focus-key='${key}']`).textContent === 'Resume')", arg=[first, key], timeout=30000)
    assert _paused(world) == {world.gid: True, second.grant: True}
    page.mouse.move(5, 5)
    page.wait_for_function(WHOLE, timeout=20000)          # and it lets go
    assert page.evaluate("() => document.querySelector('.agents-row').offsetHeight") < height, "the case: that row needs less room now"


def test_pause_all_moves_no_stop_of_a_row(world):  # noqa: F811
    page, second = _two(world, height=1500)
    _lies_free(page, "pause-all", f"revoke-{second.grant}")
    page.mouse.click(*_middle(page, "pause-all"))
    before = page.evaluate(PLACES)
    page.wait_for_function("() => document.querySelector(`[data-focus-key='pause-all']`).textContent.startsWith('Resume')", timeout=20000)
    assert page.evaluate(PLACES) == before
    page.mouse.click(*_middle(page, f"revoke-{second.grant}"))
    page.wait_for_selector(f".agents-row[data-grant='{second.grant}'] .session-card-ask", timeout=5000)


def test_after_a_revoke_by_key_the_focus_is_in_the_next_row(world):  # noqa: F811
    page, second = _two(world)
    page.focus(f"[data-focus-key='revoke-{world.gid}']")
    page.keyboard.press("Enter")
    page.wait_for_selector(".session-card-ask")
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("() => document.activeElement.textContent") == "Revoke", "the question's yes"
    page.keyboard.press("Enter")
    page.wait_for_function("(id) => !document.querySelector(`.agents-row[data-grant='${id}']`)", arg=world.gid, timeout=20000)
    page.wait_for_function("(id) => document.activeElement.closest('.agents-row')?.dataset.grant === id", arg=second.grant, timeout=5000)
    for _ in range(30):
        page.keyboard.press("Tab")
        if page.evaluate("() => document.activeElement.dataset.focusKey") == f"revoke-{second.grant}":
            break
    page.keyboard.press("Enter")
    page.wait_for_selector(f".agents-row[data-grant='{second.grant}'] .session-card-ask", timeout=5000)


def test_an_agent_that_asks_meanwhile_moves_no_stop(world):  # noqa: F811
    """What a row says of its last use gets longer under the pointer, for a while; then it is all there again, though the pressed button has the focus."""
    page, second = _two(world, width=320, height=1200)
    _wheeled_free(page, f"pause-{second.grant}")
    _lies_free(page, f"pause-{world.gid}", f"pause-{second.grant}")
    before = page.evaluate(PLACES)
    page.mouse.move(*_middle(page, f"pause-{world.gid}"))
    page.mouse.down()
    page.mouse.up()
    for agent in (second, world.agent):
        agent.tool("list_datasets")
    page.wait_for_function("() => /last active/.test(document.querySelectorAll('.agents-row')[1].textContent)", timeout=20000)
    assert page.evaluate(PLACES) == before
    page.mouse.move(5, 5)
    page.wait_for_function(WHOLE, timeout=20000)
    assert page.evaluate("(id) => document.activeElement.dataset.focusKey === `acts-${id}`", world.gid)


def test_a_row_that_goes_leaves_its_place_until_the_hand_is_away(world):  # noqa: F811
    page, second = _two(world)
    place = _middle(page, f"pause-{second.grant}")
    page.mouse.move(*place)
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/revoke", {})
    page.wait_for_selector(".agents-row-gone", timeout=20000)
    assert _middle(page, f"pause-{second.grant}") == place
    page.mouse.move(5, 5)
    page.wait_for_selector(".agents-row-gone", state="detached", timeout=20000)
    expect_stays(lambda: page.locator(".agents-row").count() == 1, "one row, as the server has it", page=page)


@pytest.mark.parametrize("after", [0, 100, 300, 500, 1000])
@pytest.mark.parametrize("scrolls", ["as it draws", "later"])
def test_a_dataset_kept_out_is_not_let_back_by_a_press_where_the_page_scrolled_it(world, scrolls, after):  # noqa: F811
    """Its button stands in a list that was opened before; the page then scrolls it under the pointer (panel-sight.js)."""
    page = world.page()
    agents(page)
    choosing(page, f"{RULE} button:has-text('Keep datasets out')")
    tick(page, world.b)
    page.click(GIVE)
    closed(page)
    press(page, RULE, "Every dataset I can open")
    confirm(page, "Let it")
    page.locator(f"{RULE} summary", has_text="Kept out").wait_for()
    card_stood(page)          # the row is drawn anew with the answer, and what is opened in that moment is closed again
    page.locator(f"{RULE} summary", has_text="Kept out").click()
    found = page.locator(f"{RULE} .agents-every-list button", has_text="Let the agent read it")
    found.wait_for()
    page.set_viewport_size({"width": 1440, "height": 420})
    card_stood(page)          # the panel has taken its new size
    sent = []
    page.on("request", lambda request: sent.append(request.url) if "let_back" in (request.post_data or "") else None)
    found.evaluate("""async (el, draws) => { const { bring } = await import('/static/js/agents/panel-sight.js'); const root = document.getElementById('agents-panel');
        window.__scroll = () => { window.__began = performance.now(); if (draws) document.getElementById('agents-pane-agents').classList.toggle('drawn'); bring(el); };
        root.addEventListener('pointerdown', () => { window.__took = performance.now() - window.__began; }, true);
        root.scrollTop = 0; window.__scroll(); }""", scrolls == "as it draws")
    box, far = found.bounding_box(), page.evaluate("() => document.getElementById('agents-panel').scrollTop")
    there = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    assert far > 50, "the case: the list has to be scrolled to it"
    page.evaluate("() => { document.getElementById('agents-panel').scrollTop = 0; }")
    page.mouse.move(*there)
    card_stood(page)
    page.evaluate("(ms) => new Promise((done) => { window.__scroll(); setTimeout(done, ms); })", after)
    page.mouse.click(*there)
    if after < 600:
        took = page.evaluate("() => window.__took")
        assert took < 600, f"the press came too late for the case: {took:.0f} ms"
        assert page.locator(".agents-too-soon").inner_text(timeout=3000), "the page says why"
        expect_stays(lambda: not sent, "nothing is given", page=page, seconds=0.6)
    else:
        page.wait_for_function("() => !document.querySelector('.agents-every').textContent.includes('Kept out')", timeout=20000)
        assert len(sent) == 1


def test_decline_slides_no_further_than_its_card_grows_as_a_plot_is_closed(world):  # noqa: F811
    """The card is drawn anew for the changed view, and is empty for a moment: a browser that takes the scrolling back then lets the buttons slide out of the window."""
    page = _two_plots(world)
    proposal = world.propose(9)["proposal"]
    _open_panel(page, "For you")
    card = f".agents-proposal[data-proposal='{proposal}']"
    decline = f"{card} button:text-is('Decline')"
    page.wait_for_selector(f"{decline}:enabled", timeout=30000)
    _aim(page, decline)
    stands = """(card) => { const el = document.querySelector(card), b = [...el.querySelectorAll('button')].find((n) => n.textContent === 'Decline').getBoundingClientRect();
        return { top: b.top, bottom: b.bottom, high: el.offsetHeight, scrolled: document.getElementById('agents-panel').scrollTop, edge: Math.min(innerHeight, document.querySelector('.agents-below').getBoundingClientRect().top) }; }"""
    before = page.evaluate(stands, card)
    assert page.viewport_size["height"] == 1000 and before["scrolled"] > 50, f"the case: the list is scrolled in a window of this height: {before}"
    _press(page, CLOSE)
    page.wait_for_selector(CLOSE, state="detached")
    page.wait_for_function("([card, high]) => document.querySelector(card).offsetHeight > high + 20 && document.querySelector(`${card} button:enabled`)", arg=[card, before["high"]], timeout=20000)
    card_stood(page)
    after = page.evaluate(stands, card)
    assert after["top"] - before["top"] <= after["high"] - before["high"] + 2, f"it slid further than the card grew: {before} {after}"
    assert after["bottom"] <= after["edge"], f"and it is in sight: {before} {after}"
