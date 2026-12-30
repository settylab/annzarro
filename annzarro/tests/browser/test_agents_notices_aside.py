"""The page's notices never lie over the open Agents panel: Pause all, Revoke all and Lock are in reach while one shows, and it stays as long as the pointer is on it.

Asked by the point (`elementFromPoint`), not by the style. Needs Playwright with Chromium and WebKit; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
In Firefox too when the notices' place changes: --engine firefox (engine.py) is then the one "asked" for, Chromium otherwise.
"""
import os
import re

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright")
from playwright import sync_api as playwright

from annzarro.tests.browser.agents_mock import AgentMock, grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_page import DATA_DIR, _open, _ready, on_server  # noqa: F401  (fixture)
from annzarro.tests.browser.waits import card_stood, expect_stays
from annzarro.tests.browser.test_agents_proposals import CHANGED, _card, _doc, _mock, _open as _open_view, _wait, server  # noqa: F401  (fixture)

SIZES = [(390, 844), (390, 560), (720, 450), (1024, 768), (1440, 900)]
#: what the page raises by itself: one of each severity stands beside the others, until it is closed; so do warnings that stay, for more than three
RAISE = """async (n) => { const { NOTIFY_EVENT } = await import('/static/js/utils/notify.js');
    for (const [type, title, message] of [['error', 'Dataset not opened', 
            'The store could not be read, so nothing was opened and your view is as it was. Look whether the file is still there and whether you may read it, then open it again from the list of datasets.'],
        ['warning', 'Panel not added', 'The panel needs a column that this dataset does not have.'],
        ['info', 'Column removed', 'It followed the focused cell, and nothing is focused now.'],
        ...Array.from({ length: Math.max(0, n - 3) }, (_, i) => ['warning', `Panel ${i + 2} not added`, 'The panel needs a column that this dataset does not have.'])].slice(0, n))
        document.dispatchEvent(new CustomEvent(NOTIFY_EVENT, { detail: { title, message, type, duration: 0 } })); }"""
STAND = """(n) => { const all = [...document.querySelectorAll('#notification-container .notification')];
    return all.length === n && all.every((e) => getComputedStyle(e).opacity === '1'); }"""
#: the controls of `where` whose middle belongs to a notice; one that is scrolled out of the panel is not in sight anyway
UNDER = """(where) => [...document.querySelectorAll(where)].filter((el) => { const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    const within = el.closest('#agents-panel')?.getBoundingClientRect();
    return r.width && r.height && !(within && (y < within.top || y > within.bottom)) && document.elementFromPoint(x, y)?.closest('#notification-container'); }).map((el) => el.getAttribute('aria-label') || el.textContent || el.id)"""
CONTROLS = "#agents-panel :is(button, select, input, summary, a)"
#: whether a press at the middle of `el` is one on it
REACHED = "(el) => { const r = el.getBoundingClientRect(); return el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); }"
STOPS = ["#agents-panel button:text-is('Lock')", "#agents-panel button:text-is('Pause all agents')", "#agents-panel button:text-is('Revoke all')", "#agents-panel .agents-panel-head .btn-close"]
CROSS = "#notification-container .notification-close"


@pytest.fixture(scope="module", params=["asked", "webkit"])
def engine(request):
    with playwright.sync_playwright() as p:
        b = (p.webkit if request.param == "webkit" else p.chromium).launch()
        yield b
        b.close()


def _whole(mock):
    """The stand-in answers each time in full: Playwright cannot give WebKit a 304."""
    answer = mock.answer
    mock.answer = lambda method, path, headers, *rest: answer(method, path, {k: v for k, v in headers.items() if k != "if-none-match"}, *rest)
    return mock


def _in_sight(page, size):
    """In a window that has the height, every stop can be pressed as the panel stands, without scrolling it."""
    if size[1] > 700:      # asked anew at each look: the panel draws its rows again when the server's answer has changed
        _wait(page, lambda: all(page.locator(stop).evaluate(REACHED) for stop in STOPS), "every stop is in sight")


def _raised(page, n):
    page.evaluate(RAISE, n)
    page.wait_for_function(STAND, arg=n)


@pytest.mark.parametrize("n", [1, 3])
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_no_notice_lies_over_a_control_of_the_panel(on_server, engine, size, n):  # noqa: F811
    mock = _whole(AgentMock())
    mock.grants = [grant("g1", name="Agent one"), grant("g2", name="Agent two", status="pending", datasets=[], scopes={})]
    ctx, page = _open(engine, on_server[0], mock, path="/?dataset_path=" + os.path.join(DATA_DIR, "fixture_small.zarr"))
    page.set_viewport_size({"width": size[0], "height": size[1]})
    _ready(page)
    page.click("#btn-agents")
    page.wait_for_selector("#agents-panel:not([hidden])")
    lock = page.locator(STOPS[0])
    before, whole = lock.bounding_box(), page.locator("#agents-panel").bounding_box()
    _raised(page, n)
    _in_sight(page, size)
    for part in ("For you", "Agents"):
        show_part(page, part)
        page.wait_for_function("(where) => !(%s)(where).length" % UNDER, arg=CONTROLS)
        for stop in STOPS:
            page.locator(stop).click(trial=True, timeout=5000)      # scrolled to where it has to be, and nothing else lies at its middle
    assert abs(lock.bounding_box()["y"] - before["y"]) < 4, "the head stays where it is"      # the page's own header settles by some 2 px as the panel opens
    for cross in page.locator(CROSS).all():
        cross.click(trial=True, timeout=5000)      # each notice can be read and closed
    page.locator("#notification-container .notification").first.hover()
    lock.click(timeout=5000)
    page.wait_for_function("() => document.getElementById('btn-agents')?.dataset.state === 'locked'")
    page.evaluate("() => document.getElementById('notification-container').replaceChildren()")
    page.wait_for_function("(h) => { const p = document.getElementById('agents-panel'); return p.hidden || p.getBoundingClientRect().height === h; }", arg=whole["height"])
    ctx.close()


@pytest.mark.parametrize("n", [3, 8])
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_nor_over_the_bar_of_a_preview(server, engine, size, n):  # noqa: F811
    mock = _whole(_mock(server[1]))
    ctx, page = _open_view(engine, server, mock)
    page.click(f"{_card(page, mock.propose(_doc(CHANGED), dataset=server[1]))} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.set_viewport_size({"width": size[0], "height": size[1]})
    if not page.query_selector("#agents-panel:not([hidden])"):
        page.click("#btn-agents")       # Preview shuts the panel where it would lie over the view
    page.wait_for_selector("#agents-panel:not([hidden])")
    _raised(page, n)
    page.wait_for_function("(where) => !(%s)(where).length" % UNDER, arg=f"#agents-preview-bar button, {CONTROLS}")
    _in_sight(page, size)
    for answer in ("Discard", "Keep"):
        assert page.locator(f"#agents-preview-bar button:has-text('{answer}')").evaluate(REACHED), answer
    page.locator(STOPS[0]).click(trial=True, timeout=5000)      # Lock
    for cross in page.locator(CROSS).all():
        cross.click(trial=True, timeout=5000)
    ctx.close()


def test_an_answer_that_comes_after_the_notices_scrolls_no_stop_away(server, engine):  # noqa: F811
    """The panel asks the server as it opens, and brings what waits into sight when that is answered: by then notices can have made the panel short."""
    mock = _whole(_mock(server[1]))
    ctx, page = _open_view(engine, server, mock)
    page.click(f"{_card(page, mock.propose(_doc(CHANGED), dataset=server[1]))} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_selector("#agents-panel", state="hidden")
    held, holds = [], [True]
    page.route(re.compile("/api/v1/agent/state"), lambda route: held.append(route) if holds[0] else route.fallback())
    page.click("#btn-agents")
    page.wait_for_selector("#agents-panel:not([hidden])")
    _raised(page, 8)
    _wait(page, lambda: held, "the opening asks the server")
    holds[0] = False
    with page.expect_response(lambda answer: "/api/v1/agent/state" in answer.url):
        for route in held:
            route.fallback()
    expect_stays(lambda: all(page.locator(stop).evaluate(REACHED) for stop in STOPS), "every stop stays in sight", page=page, seconds=2.0)
    ctx.close()


@pytest.mark.parametrize("stop", ["pause", "revoke"])
def test_a_stop_pressed_as_a_notice_comes_under_it_counts_once(on_server, engine, stop):  # noqa: F811
    """In a narrow window the notice comes where the panel's lowest row was, between the press's beginning and its end."""
    mock = _whole(AgentMock())
    mock.grants = [grant(f"g{n}", name=f"Agent {n}") for n in range(1, 13)]
    ctx, page = _open(engine, on_server[0], mock, path="/?dataset_path=" + os.path.join(DATA_DIR, "fixture_small.zarr"))
    page.set_viewport_size({"width": 390, "height": 844})
    _ready(page)
    page.click("#btn-agents")
    page.wait_for_selector("#agents-panel:not([hidden])")
    show_part(page, "Agents")
    low = page.locator(f"[data-focus-key='{stop}-g12']")
    low.wait_for(timeout=20000)

    def in_sight():      # the list may be drawn once more just after the panel opened: then it is scrolled again
        low.evaluate("(b) => b.scrollIntoView({ block: 'end' })")
        card_stood(page)
        return low.bounding_box()["y"] < 844

    _wait(page, in_sight, "the last agent's button stands in sight")
    box = low.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    _raised(page, 3)
    page.wait_for_function("([x, y]) => document.elementFromPoint(x, y)?.closest('#notification-container')", arg=[x, y])
    page.mouse.up()
    if stop == "revoke":      # its question, in that very row
        page.locator("#agents-panel .session-card-ask").wait_for(timeout=5000)
        expect_stays(lambda: page.locator("#agents-panel .session-card-ask").count() == 1, "one question stands", page=page)
    else:
        expect_stays(lambda: len(mock.count("POST", "/pause")) <= 1, "one press and no more", page=page)
        assert len(mock.count("POST", "g12/pause")) == 1 and len(mock.count("POST", "/pause")) == 1
    ctx.close()
