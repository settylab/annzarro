"""A fault in drawing one part of the Agents panel keeps no stop from being drawn (static/js/agents/panel.js): the page writes it down, draws the rest, and
asks for the state again, so that the part is right once it can be drawn.

Needs Playwright (Chromium, or another with --engine); skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import time

import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_page import _render
from annzarro.tests.browser.test_agents_press_guard import KINDS, browser, server, world  # noqa: F401
from annzarro.tests.browser.waits import card_stood, expect_stays

#: a part of the panel -> where a fault strikes as it is drawn
PARTS = {"what is being drawn": ".agents-drawing", "the cards": "#agents-pane-you > div:nth-child(1)", "the requests": "#agents-pane-you > div:nth-child(2)",
         "what was drawn": "#agents-pane-you > div:nth-child(3)", "the agents": ".agents-row", "the agents, as they are put in": "#agents-pane-agents > div:nth-child(1)",
         "how much waits": ".agents-waits *",
         "how to connect": ".agents-give > div:first-child", "other ways to connect": ".agents-connect", "the activity": ".agents-activity",
         "the head": "#agents-panel > .agents-warning", "the heading of another agent": "#agents-panel > .tab-content .agents-another h3", "whether the connecting changed": "agents-policy", "the stops that ask first": ".agents-foot"}
#: some of them -> the tab, and what shows that it is drawn
DRAWN = {"what is being drawn": ("For you", ".agents-drawing"), "the cards": ("For you", ".agents-card"), "the agents": ("Agents", ".agents-row"),
         "how much waits": ("Activity", ".agents-waits"), "how to connect": ("Agents", ".agents-give h4")}
TOLD = "A part of this panel could not be drawn. Reload the page."
#: while __faulty is a selector, writing into what it matches fails; __fell counts how often
BREAKS = """() => { window.__fell = 0;
    const { append, replaceChildren } = Element.prototype;
    const strikes = (el) => window.__faulty && el.matches(window.__faulty);
    const fail = () => { window.__fell += 1; throw new Error('made to fail'); };
    Element.prototype.append = function (...nodes) { if (strikes(this)) fail(); return append.apply(this, nodes); };
    Element.prototype.replaceChildren = function (...nodes) { if (strikes(this)) fail(); return replaceChildren.apply(this, nodes); };
    // what is written in place, in the panel as it stands, and what is compared before a part is drawn
    for (const [made, name] of [[Node.prototype, 'textContent'], [HTMLElement.prototype, 'hidden']]) {
        const { get, set } = Object.getOwnPropertyDescriptor(made, name);
        Object.defineProperty(made, name, { configurable: true, get, set(value) { if (window.__faulty?.startsWith('#agents-panel >') && this.matches && strikes(this)) fail(); set.call(this, value); } });
    }
    const { stringify } = JSON;
    JSON.stringify = (value, ...more) => { if (window.__faulty === 'agents-policy' && Array.isArray(value) && value.length === 2 && value[1]?.reach) fail(); return stringify(value, ...more); }; }"""


@pytest.fixture
def panel(world):  # noqa: F811
    """Two agents, a card and a plot being drawn; `panel(css)` opens the Agents panel with that fault from the first drawing on."""
    mock = world.mock
    mock.grants.append(grant("g2", "Agent 2"))
    KINDS["draw"].make(mock, 1, world.a)
    mock.renders.append(_render("d1", status="drawing", dataset=world.a))

    def opened(css=""):
        page = world.open()
        page.context.add_init_script(f"window.__faulty = {json.dumps(css)}; ({BREAKS})()")
        page.reload()
        world.show()
        show_part(page, "Agents")
        if css:
            page.wait_for_function("() => window.__fell > 0", timeout=20000)
        return page

    return opened


def _strike(page, css):
    page.evaluate("(css) => { window.__faulty = css; }", css)


def _told(page):
    return page.locator("#agents-panel [role=alert]", has_text=TOLD)


def _press(page, mock, key, tail):
    """A stop is there and counts, and nothing says that it did not work."""
    stop = page.locator(f"#agents-panel [data-focus-key='{key}']")
    stop.wait_for(timeout=10000)
    stop.scroll_into_view_if_needed()
    card_stood(page)
    with page.expect_response(lambda answer: answer.url.partition('?')[0].endswith(tail)):
        stop.click()
    assert len(mock.count("POST", tail)) == 1, key
    expect_stays(lambda: not page.locator("#agents-panel .dialog-note").count(), "a stop that came about is not told as one that did not", page=page, seconds=1.5)


#: what a new agent, a plot being drawn or another policy has drawn again
AGAIN = ("what is being drawn", "the cards", "the agents", "the agents, as they are put in", "how much waits", "other ways to connect", "the activity",
         "the head", "the heading of another agent", "whether the connecting changed", "the stops that ask first")


@pytest.mark.parametrize("part, since", [(part, "the first drawing") for part in PARTS] + [(part, "a later one") for part in AGAIN])
def test_the_stops_are_drawn_and_count_whatever_else_cannot_be_drawn(world, panel, part, since):  # noqa: F811
    mock, agents = world.mock, ["g1", "g2"]
    if since == "the first drawing":
        page = panel(PARTS[part])
        if part.startswith("the agents"):
            agents = []          # their rows are the part that fails
    else:
        page = panel()
        page.locator("[data-focus-key='pause-g2']").wait_for()
        _strike(page, PARTS[part])
        if not part.startswith("the agents"):      # there the old rows stay
            agents = ["g99", "g2"]
        mock.grants.append(grant("g99", "Agent 99"))
        mock.renders.append(_render("d2", status="drawing", dataset=world.a))
        mock.policy = {**mock.policy, "changed": True}          # "other ways to connect" is drawn again only with it
        mock.bump()
        page.wait_for_function("() => window.__fell > 0", timeout=25000)
    for agent in agents:
        _press(page, mock, f"pause-{agent}", f"{agent}/pause")
    _press(page, mock, "pause-all", "pause-all")
    page.wait_for_function("() => document.querySelector(`#agents-panel [data-focus-key='pause-all']`).textContent.startsWith('Resume')", timeout=25000)
    _told(page).wait_for(timeout=30000)


@pytest.mark.parametrize("part", ["the requests", "how much waits", "the activity"])
def test_a_press_beside_a_fault_slides_no_row(world, panel, part):  # noqa: F811
    page = panel(PARTS[part])
    page.set_viewport_size({"width": 1440, "height": 640})
    _told(page).wait_for(timeout=30000)
    stop = page.locator("#agents-panel [data-focus-key='pause-g2']")
    stop.scroll_into_view_if_needed()
    card_stood(page)
    page.evaluate("""() => { const tops = window.__tops = [];
        const frame = () => { const stop = document.querySelector("[data-focus-key='pause-g2']"); if (stop) tops.push(stop.getBoundingClientRect().top); requestAnimationFrame(frame); }; frame(); }""")
    stop.click()
    page.wait_for_function("() => document.querySelector(`[data-focus-key='pause-g2']`).textContent === 'Resume'", timeout=10000)
    expect_stays(lambda: page.evaluate("() => Math.max(...window.__tops) - Math.min(...window.__tops)") < 1.5, "the row is where it was in every frame", page=page, seconds=1.5)


def test_a_name_that_cannot_be_drawn_leaves_the_rows_of_the_others(world, panel):  # noqa: F811
    page, mock = panel(), world.mock
    page.locator("[data-focus-key='pause-g2']").wait_for()
    _strike(page, "[data-grant='g99']")
    mock.grants.append(grant("g99", "Agent 99"))
    mock.bump()
    page.wait_for_function("() => window.__fell > 0", timeout=25000)
    for key, tail in (("pause-g1", "g1/pause"), ("pause-g2", "g2/pause"), ("pause-all", "pause-all")):
        _press(page, mock, key, tail)


@pytest.mark.parametrize("part", list(DRAWN))
def test_a_part_that_could_not_be_drawn_is_right_once_it_can(panel, part):
    """Nothing changes at the server meanwhile, and nobody loads the page again."""
    (tab, css), page = DRAWN[part], panel(PARTS[part])
    page.evaluate("(tab) => [...document.querySelectorAll('.agents-tabs button')].find((b) => b.textContent.startsWith(tab)).click()", tab)      # it may be empty now
    _told(page).wait_for(timeout=30000)
    _strike(page, "")
    page.locator(css).first.wait_for(timeout=45000)
    assert page.locator(css).first.inner_text().strip()
    _told(page).wait_for(state="hidden", timeout=30000)


def test_while_a_fault_lasts_the_server_is_asked_every_twenty_seconds(panel):
    page, asked = panel(PARTS["how much waits"]), []
    page.on("request", lambda request: asked.append(time.monotonic()) if "/api/v1/agent/state" in request.url else None)
    expect_stays(lambda: page.evaluate("() => window.__fell > 0"), "the fault lasts", page=page, seconds=50)
    gaps = [b - a for a, b in zip(asked, asked[1:])]
    assert gaps and min(gaps) > 18 and max(gaps) < 30, gaps
