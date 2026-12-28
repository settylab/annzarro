"""The Agents interface while the layout moves: one of two plots is closed (or split) by the mouse, as a user does it, and a moment later a button of the
interface is pressed by the mouse, where it stands. What counts is what the server has. The browser's motion is not reduced in any row.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import urllib.error

import pytest

from annzarro.tests.browser.agent_standin import StandIn
from annzarro.tests.browser.test_agents_levels import _open_panel, _set_level, browser, owner_server, world  # noqa: F401  (the last three are fixtures)
from annzarro.tests.browser.test_agents_proposals import P1, P2, P3, SETTLED, _wait
from annzarro.tests.browser.test_what_will_change import plot, view_of

TWO = {P1: plot(P1, pointSize=3, autoPointSize=False), P2: plot(P2)}
#: how often the page asks the browser for a transition, and what each press reached, in ms after the first
NOTES = """() => { window.__moves = 0; window.__reached = [];
    const real = document.startViewTransition;
    if (real) document.startViewTransition = function (...args) { window.__moves += 1; return real.apply(this, args); };
    addEventListener('click', (event) => window.__reached.push(`${Math.round(performance.now() - (window.__first ??= performance.now()))} ms: ${event.target.tagName} ${(event.target.textContent || '').trim().slice(0, 30)}`), true); }"""
CLOSE, SPLIT = f".tile[data-tile-id='{P1}'] .tile-close", f".tile[data-tile-id='{P1}'] .tile-split-h"
MOVES = """() => document.getAnimations().filter((it) => it.effect && it.effect.target && it.effect.target.closest('.tile, .split-pane, .panel-wrapper')
    && it.playState === 'running')"""


#: the button is in sight, has stood for ten frames, and nothing lies over it
STANDS = """(at) => new Promise((done) => { let last = '', same = 0, left = 600; const look = () => {
    const b = document.querySelector(at.css) && [...document.querySelectorAll(at.css)].find((e) => !at.word || e.textContent === at.word);
    const r = b && b.getBoundingClientRect(), now = r ? [r.x, r.y, r.width, r.height].join() : '';
    same = now && now === last ? same + 1 : 0; last = now;
    if (same >= 10) { const lies = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return done(b.contains(lies) ? '' : `at ${now} of ${innerHeight} there lies ${lies && lies.outerHTML.slice(0, 120)}`); }
    if (!left--) return done(`it never stood: ${now}`);
    requestAnimationFrame(look); }; look(); })"""


def _aim(page, where):
    """As a user does before they turn to the plot: the button is scrolled to, and has come to rest where it is seen."""
    page.wait_for_selector(where)
    page.locator(where).first.scroll_into_view_if_needed()
    css, _, word = where.partition(":text-is('")
    why = page.evaluate(STANDS, {"css": css, "word": word.split("')")[0]})
    assert not why, f"the case: the button is in sight: {why}"


def _press(page, where):
    """By the mouse, where it stands now: Playwright's own click would wait until nothing moves."""
    box = page.locator(where).first.bounding_box()
    assert box["y"] + box["height"] / 2 < page.viewport_size["height"], f"the case: it is in the window: {box}"
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


def _later(page, ms):
    """By the page's own clock, from the press that moved the layout."""
    page.wait_for_function("(ms) => window.__first !== undefined && performance.now() - window.__first >= ms", arg=ms, polling=10, timeout=10000)


def _paused(world):
    return world.grant()["paused"]


def _locked(world):
    try:
        world.state()
        return False
    except urllib.error.HTTPError as refused:
        return refused.code in (401, 403)


def _revoked(world):
    return not any(grant["id"] == world.gid and grant["status"] == "allowed" for grant in world.state()["grants"])


#: the part of the panel it stands in, the button, and whether the server has it
STOPS = {"Pause": ("Agents", ".agents-row button:text-is('Pause')", _paused),
         "Pause all agents": ("Agents", ".agents-foot button:text-is('Pause all agents')", lambda world: world.state()["paused"]),
         "Revoke": ("Agents", ".agents-row button:text-is('Revoke')", _revoked),
         "Lock": ("Agents", ".agents-panel-head button:text-is('Lock')", _locked)}


def _two_plots(world, **view):
    page = world.page(panels=TWO, **view)
    page.emulate_media(reduced_motion="no-preference")
    _wait(page, lambda: page.evaluate(SETTLED), "the view stands")
    page.wait_for_selector(f".tile[data-tile-id='{P2}'] .js-plotly-plot", timeout=60000)
    return page


def _counts(page, has, what):
    _wait(page, has, f"{what}; the presses reached {page.evaluate('() => window.__reached')}", timeout=8)


@pytest.mark.parametrize("ms", [0, 60, 150, 300])
@pytest.mark.parametrize("stop", STOPS)
def test_a_stop_pressed_just_after_a_plot_was_closed_is_carried_out(world, stop, ms):  # noqa: F811
    part, button, has = STOPS[stop]
    page = _two_plots(world)
    _open_panel(page, part)
    _aim(page, button)
    page.evaluate(NOTES)
    _press(page, CLOSE)
    _later(page, ms)
    _press(page, button)
    if stop == "Revoke":        # it asks first: the press has counted once the question stands
        sure = ".agents-row .session-card-ask button:text-is('Revoke')"
        _counts(page, lambda: page.is_visible(sure), "Revoke asks")
        page.click(sure)
    _counts(page, lambda: has(world), f"the server has {stop}")
    assert page.query_selector(CLOSE) is None, "and the plot is closed"


@pytest.mark.parametrize("ms", [0, 60, 150, 300])
def test_decline_pressed_just_after_a_plot_was_closed_is_carried_out(world, ms):  # noqa: F811
    page = _two_plots(world)
    page.set_viewport_size({"width": 1500, "height": 1400})      # room below: its card gets longer as the plot is closed, and the button stays in the window
    proposed = world.propose(9)
    _open_panel(page, "For you")
    decline = f".agents-proposal[data-proposal='{proposed['proposal']}'] button:text-is('Decline')"
    page.wait_for_selector(f"{decline}:enabled", timeout=30000)
    _aim(page, decline)
    page.evaluate(NOTES)
    _press(page, CLOSE)
    _later(page, ms)
    _press(page, decline)
    _counts(page, lambda: not page.query_selector(decline), "Decline has left the panel")
    assert world.status(proposed)["status"] == "declined", "and the server has it"


@pytest.mark.parametrize("ms", [0, 60, 150, 300])
def test_deny_of_a_first_request_pressed_just_after_a_plot_was_closed_is_carried_out(world, tmp_path, ms):  # noqa: F811
    page = _two_plots(world)
    folder = tmp_path / "asks"
    folder.mkdir()
    asks = StandIn.here(world.state_dir, folder, "Waiting agent")
    status = lambda: next((grant["status"] for grant in world.state()["grants"] if grant["id"] == asks.grant), "gone")  # noqa: E731
    assert status() == "pending"
    _open_panel(page, "For you")
    deny = f".agents-card[data-grant='{asks.grant}'] button:text-is('Deny')"
    page.wait_for_selector(f"{deny}:enabled", timeout=30000)
    _aim(page, deny)
    page.evaluate(NOTES)
    _press(page, CLOSE)
    _later(page, ms)
    _press(page, deny)
    _counts(page, lambda: status() != "pending", "the server has Deny")
    assert status() != "allowed"


@pytest.mark.parametrize("ms", [60, 150, 300])
def test_pause_pressed_just_after_a_plot_was_split_is_carried_out(world, ms):  # noqa: F811
    page = _two_plots(world)
    _open_panel(page)
    _aim(page, STOPS["Pause"][1])
    page.evaluate(NOTES)
    _press(page, SPLIT)
    _later(page, ms)
    _press(page, STOPS["Pause"][1])
    _counts(page, lambda: _paused(world), "the server has Pause")


@pytest.mark.parametrize("ms", [60, 150, 300])
def test_the_press_that_opens_the_panel_counts_just_after_a_plot_was_closed(world, ms):  # noqa: F811
    page = _two_plots(world)
    page.evaluate(NOTES)
    _press(page, CLOSE)
    _later(page, ms)
    _press(page, "#btn-agents")
    _counts(page, lambda: page.is_visible("#agents-panel"), "the panel is open")


def test_the_panels_still_ease_and_a_press_meanwhile_counts(world):  # noqa: F811
    """The ease is played at a tenth of its speed, so that the press surely falls into it."""
    page = _two_plots(world)
    _open_panel(page)
    _aim(page, STOPS["Pause"][1])
    page.evaluate(NOTES)
    _press(page, CLOSE)
    page.wait_for_function(f"() => {{ const all = ({MOVES})(); all.forEach((it) => {{ it.playbackRate = 0.1; }}); return all.length > 0; }}", polling="raf", timeout=10000)
    _press(page, STOPS["Pause"][1])
    assert page.evaluate(f"() => ({MOVES})().length") > 0, "the panels were still moving"
    _counts(page, lambda: _paused(world), "the server has Pause")


@pytest.mark.parametrize("act", [CLOSE, SPLIT], ids=["close", "split"])
def test_no_transition_is_asked_for_even_where_the_address_wants_one(world, act):  # noqa: F811
    page = _two_plots(world)
    page.goto(page.url.replace("#view=", "&layout_motion=view-transitions#view=") if "?" in page.url else page.url.replace("#view=", "?layout_motion=view-transitions#view="))
    page.wait_for_selector(f".tile[data-tile-id='{P2}'] .js-plotly-plot", timeout=60000)
    _wait(page, lambda: page.evaluate(SETTLED), "the view stands")
    assert "layout_motion=view-transitions" in page.url
    page.evaluate(NOTES)
    _press(page, act)
    if act == CLOSE:
        page.wait_for_selector(CLOSE, state="detached")
    else:
        page.wait_for_selector(".tile-selector:not([data-is-bottom-selector])")
    assert page.evaluate("() => window.__moves") == 0


def test_an_agents_change_that_opens_a_plot_asks_for_no_transition(world):  # noqa: F811
    page = _two_plots(world)
    _set_level(world, page, "change")
    page.evaluate(NOTES)
    document = {"view": view_of({**TWO, P3: plot(P3)})}
    proposed = world.tool("propose_view", dataset=world.a, set=document, mode="replace", description="one plot more", reason="to look")
    assert world.unasked(proposed)
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    assert page.evaluate("() => window.__moves") == 0
