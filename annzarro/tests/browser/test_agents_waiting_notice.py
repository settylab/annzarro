"""The one notice of what waits from agents while their panel is closed: its two buttons, and the notice of an agent that has just connected, which is
seen where the others are hidden. A real server and page; the agent interface answered by the stand-in, its Later by the server's own route.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.test_agents_proposals import CHANGED, P3, _card, _doc, _open, _sharing, _tiles, _wait, browser, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.waits import card_stood, expect_stays

pytest.importorskip("playwright.sync_api")

NOTICE = "#agents-notices > .notification-ask"
STRANGER = "#agents-notices > [data-stranger]"
BAR = "#agents-preview-bar"
PANEL = "#agents-panel:not([hidden])"
CONNECTED = "has connected to this page. Check that it is yours."
SIZES = pytest.mark.parametrize("size", [(1440, 900), (390, 844)], ids=["1440", "390"])
#: whether a press in the middle of `selector`'s element, and near each of its corners, meets that element
FREE = """(el) => { const r = el.getBoundingClientRect();
    return [[r.left + r.width / 2, r.top + r.height / 2], [r.left + 3, r.top + 3], [r.right - 3, r.bottom - 3]].every(([x, y]) => el.contains(document.elementFromPoint(x, y))); }"""


def _connects(mock, dataset, gid="g9", name="Stranger", **over):
    """An agent connects to this page by a code."""
    mock.grants.append(grant(gid, name=name, datasets=[dataset], page="here", way="encrypted",
                             connected={"what": "connected", "at": "2026-12-11T14:00:00Z", "address": "127.0.0.1"}, **over))
    mock.bump()


def _says(page, words, selector=NOTICE):
    page.locator(selector, has_text=words).wait_for(state="visible", timeout=40000)


def _none(page, why, seconds=7.0):
    expect_stays(lambda: page.locator(NOTICE).count() == 0, why, page=page, seconds=seconds)


@SIZES
def test_an_agent_that_connects_during_a_preview_is_told_of_beside_the_bar(browser, server, size):  # noqa: F811
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    page.set_viewport_size({"width": size[0], "height": size[1]})
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    keep = page.locator(f"{BAR} button", has_text="Keep")
    keep.wait_for(state="visible", timeout=60000)
    _connects(mock, a)
    _says(page, CONNECTED, STRANGER)
    notice, bar = page.locator(STRANGER).bounding_box(), page.locator(BAR).bounding_box()
    assert notice["y"] + notice["height"] <= bar["y"] and notice["y"] >= 0, (notice, bar)
    for button in ("Keep", "Discard"):
        assert page.locator(f"{BAR} button", has_text=button).evaluate(FREE), f"{button} is free"
    for button in ("Show", "Later"):
        assert page.locator(f"{STRANGER} button", has_text=button).evaluate(FREE), f"{button} is free"
    page.locator(f"{BAR} button", has_text="Discard").click()
    page.wait_for_selector(BAR, state="detached", timeout=30000)
    assert P3 not in _tiles(page) and page.locator(STRANGER).is_visible(), "the preview's answer is none to the notice"
    ctx.close()


def test_other_notices_stay_hidden_during_a_preview_whatever_an_agent_writes(browser, server):  # noqa: F811
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset=a)
    page.click(f"{_card(page, row)} button:has-text('Preview')")
    page.wait_for_selector(f"{BAR} button:has-text('Keep')", timeout=60000)
    mark = "data-stranger <i data-stranger>has connected to this page. Check that it is yours.</i>"
    mock.propose(_doc(CHANGED), dataset=a, agent=mark[:40], description=mark, reason=mark)
    page.wait_for_selector(NOTICE, state="attached", timeout=40000)
    expect_stays(lambda: page.locator("[data-stranger]").count() == 0 and not page.locator(NOTICE).first.is_visible(), "it waits as any other", page=page, seconds=2.0)
    page.locator(f"{BAR} button", has_text="Discard").click()
    _says(page, "proposes a change to your view.")
    assert page.locator("#agents-notices i").count() == 0
    ctx.close()


def test_show_opens_the_panel_at_the_agent_that_connected(browser, server):  # noqa: F811
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    mock.propose(_doc(CHANGED), dataset=a)
    _connects(mock, a)
    _says(page, CONNECTED, STRANGER)
    assert "Also waiting" not in page.locator(STRANGER).inner_text(), "alone, before all else"
    page.locator(f"{STRANGER} button", has_text="Show").click()
    page.wait_for_selector(PANEL)
    _wait(page, lambda: page.evaluate("() => (document.activeElement.closest('.agents-card') || {dataset: {}}).dataset.grant") == "g9", "the agent's card has the focus")
    page.wait_for_selector(NOTICE, state="detached")
    assert not mock.count("POST", "/later"), "Show quiets nobody"
    ctx.close()


def test_later_quiets_the_agents_of_the_notice_and_no_other(browser, server):  # noqa: F811
    _, a, _ = server
    mock = _sharing(a)
    mock.grants.append(grant("g2", name="Second", datasets=[a]))
    ctx, page = _open(browser, server, mock)
    mock.propose(_doc(CHANGED), dataset=a)
    _says(page, "proposes a change to your view.")
    later = page.locator(f"{NOTICE} button", has_text="Later")
    assert later.get_attribute("title") == "No notice about these agents for 30 minutes, or until you open Agents. They still wait there."
    later.click()
    page.wait_for_selector(NOTICE, state="detached")
    mock.propose(_doc(CHANGED), dataset=a)
    _none(page, "the same agent asks again")
    mock.propose(_doc(CHANGED), dataset=a, gid="g2", agent="Second")
    _says(page, "Second")
    page.locator(f"{NOTICE} button", has_text="Later").click()
    page.wait_for_selector(NOTICE, state="detached")
    _connects(mock, a)
    _says(page, CONNECTED, STRANGER)
    ctx.close()


def test_the_time_of_later_ends_when_the_panel_is_opened(browser, server):  # noqa: F811
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    mock.propose(_doc(CHANGED), dataset=a)
    _says(page, "proposes a change to your view.")
    page.locator(f"{NOTICE} button", has_text="Later").click()
    page.wait_for_selector(NOTICE, state="detached")
    page.click("#btn-agents")
    page.wait_for_selector(PANEL)
    page.click("#btn-agents")
    page.wait_for_selector("#agents-panel", state="hidden")
    _none(page, "what the panel showed is not told again")
    mock.propose(_doc(CHANGED), dataset=a)
    _says(page, "proposes a change to your view.")
    ctx.close()


def test_a_proposal_for_another_dataset_is_told_as_one_and_not_which(browser, server):  # noqa: F811
    _, a, b = server
    mock = _sharing(a)
    mock.grants[0] = grant(datasets=[a, b])
    ctx, page = _open(browser, server, mock)
    mock.propose(_doc(CHANGED), dataset=b)
    _says(page, "It is for another dataset.")
    assert b not in page.locator(NOTICE).inner_text()
    ctx.close()


@SIZES
def test_with_the_panel_open_its_foot_tells_of_the_agent_in_every_part(browser, server, size):  # noqa: F811
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.click("#btn-agents")
    page.wait_for_selector(PANEL)
    _connects(mock, a)
    line = page.locator(f"{PANEL} .agents-waits", has_text=CONNECTED)
    tabs = page.locator(f"{PANEL} .agents-tabs [data-part]")
    assert tabs.count() == 3
    for i in range(3):
        tabs.nth(i).click()
        line.wait_for(state="visible", timeout=40000)
        assert line.locator("button", has_text="Show").evaluate(FREE), tabs.nth(i).inner_text()
    line.locator("button", has_text="Show").click()
    _wait(page, lambda: page.evaluate("() => (document.activeElement.closest('.agents-card') || {dataset: {}}).dataset.grant") == "g9", "the agent's card has the focus")
    page.locator(f"{PANEL} [data-grant='g9'] button", has_text="Yes").click()
    line.wait_for(state="hidden", timeout=20000)
    ctx.close()


def test_a_card_that_show_brings_up_takes_no_press_at_once(browser, server):  # noqa: F811
    """Show opens the panel under the finger: a press that follows at once was not meant for what the card asks."""
    _, a, _ = server
    mock = _sharing(a)
    ctx, page = _open(browser, server, mock)
    row = mock.propose(_doc(CHANGED), dataset=a)
    _says(page, "proposes a change to your view.")
    accept = f"{PANEL} .agents-proposal[data-proposal='{row['id']}'] button:text-is('Accept')"
    page.evaluate("""() => { const at = setInterval(() => {
        const button = [...document.querySelectorAll('#agents-panel:not([hidden]) .agents-proposal button')].find((b) => b.textContent === 'Accept');
        if (!button || !button.getClientRects().length || button.disabled) return;
        clearInterval(at);
        button.click();
        window.said = document.querySelector('.agents-too-soon').textContent; }, 5); }""")
    page.locator(f"{NOTICE} button", has_text="Show").click()
    page.wait_for_function("() => window.said !== undefined", timeout=20000)
    assert page.evaluate("() => window.said") == "This card has just changed. Read it, then press again."
    expect_stays(lambda: not mock.count("POST", "/accept"), "the press at once gave nothing", page=page, seconds=1.0)
    card_stood(page)
    page.click(accept)
    _wait(page, lambda: len(mock.count("POST", "/accept")) == 1, "the press on the card that has stood counts")
    ctx.close()
