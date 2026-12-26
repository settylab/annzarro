"""A guide beside the notices about agents, and its ring where a control moves: a real server and page, the guide run as the page runs it
(test_agents_guide.py), the notice of a proposal as the page raises it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_agents_guide import apart, look, rect, rings, start, step
from annzarro.tests.browser.test_agents_proposals import CHANGED, ONE, P1, _doc, _mock, _open, browser, server  # noqa: F401  (fixtures)

pytest.importorskip("playwright.sync_api")

NOTICE = "#agents-notices .notification-ask"
OPTIONS = f".tile[data-tile-id='{P1}'] [data-guide='plot.options']"


@pytest.fixture(params=[(1440, 900), (390, 844)], ids=["1440", "390"])
def page_and_mock(browser, server, request):  # noqa: F811
    mock = _mock(server[1])
    ctx, page = _open(browser, server, mock, panels=ONE)
    page.set_viewport_size({"width": request.param[0], "height": request.param[1]})
    yield page, mock
    ctx.close()


def raise_notice(page, mock, dataset):
    mock.propose(_doc(CHANGED), dataset=dataset, description="Larger points.")
    page.wait_for_selector(NOTICE, timeout=40000)


@pytest.mark.parametrize("first", ["guide", "notice"])
def test_a_guide_is_seen_beside_the_notice_of_a_proposal_and_never_over_it(page_and_mock, server, first):  # noqa: F811
    page, mock = page_and_mock
    if first == "notice":
        raise_notice(page, mock, server[1])
    start(page, step("plot.options"))
    if first == "guide":
        raise_notice(page, mock, server[1])
    shown = look(page)
    assert shown["box"] and shown["what"] == "This step points at: Plot options", shown
    # on a phone the notice may come to lie over the control itself: then no ring, and the box says so
    assert rings(shown["ring"], page.locator(OPTIONS).bounding_box()) or (page.viewport_size["width"] < 1000 and shown["state"] == "Something lies over it now."), shown
    notice = page.locator(NOTICE)
    over = page.evaluate("""(sel) => { const n = document.querySelector(sel), r = n.getBoundingClientRect(), at = [];
        for (let x = r.left + 4; x < r.right - 4; x += 12) for (let y = r.top + 4; y < r.bottom - 4; y += 12) { const hit = document.elementFromPoint(x, y); if (!n.contains(hit)) at.push([x, y, hit && hit.className]); }
        return at; }""", NOTICE)
    assert over == [], "every place of the notice is the notice's"
    assert apart(shown["box"], rect(notice)), "and here is room for both"
    assert page.locator(f"{NOTICE} [data-guide]").count() == 0, "no step of a guide can name a button of a notice"
    notice.locator("button", has_text="Review").click()
    page.wait_for_selector("#agents-panel:not([hidden])")
    shown = look(page)
    assert shown["ring"] is None and shown["box"] is None, "the panel holds the decision, so the guide goes, as before"


def test_a_guide_is_seen_beside_the_notice_of_a_change(page_and_mock):  # noqa: F811
    page, _ = page_and_mock
    start(page, step("points.x"))
    page.evaluate("""async () => {
        const { changesPlace } = await import('/static/js/agents/proposal-notice.js'), { proposalHost } = await import('/static/js/app/proposal-host.js');
        proposalHost().ask('Agents', 'The agent changed this view.', [{ key: 'undo', label: 'Undo', primary: true }, { key: 'review', label: 'Review' }], { type: 'info', focus: '', into: changesPlace() });
    }""")
    page.wait_for_selector(".agents-changes .notification-ask", timeout=15000)
    shown = look(page)
    assert shown["ring"] and shown["box"], shown
    assert apart(shown["box"], rect(page.locator(".agents-changes .notification-ask")))


def test_a_control_under_a_notice_is_not_ringed(page_and_mock, server):  # noqa: F811
    page, mock = page_and_mock
    raise_notice(page, mock, server[1])
    start(page, step("plot.options"))
    page.evaluate("""([sel, notices]) => { const r = document.querySelector(sel).getBoundingClientRect(), n = document.querySelector(notices);
        Object.assign(n.style, { left: `${Math.max(r.left - 20, 0)}px`, top: `${r.top - 20}px`, bottom: 'auto' }); }""", [OPTIONS, "#agents-notices"])
    shown = look(page)
    assert shown["ring"] is None and shown["state"] == "Something lies over it now.", shown


MOVES = """([sel, by, frames]) => new Promise((done) => { const el = document.querySelector(sel), seen = [];
    const spot = (e) => { const r = e.getClientRects().length && e.getBoundingClientRect(); return r ? [r.left, r.top, r.right, r.bottom] : null; };
    const tick = () => { const a = spot(document.querySelector('.agents-guide-ring')), b = spot(el);
        seen.push(!a ? 'hidden' : a.every((v, i) => Math.abs(Math.abs(v - b[i]) - 5) < 0.6) ? 'round' : 'beside');
        if (seen.length < frames) requestAnimationFrame(tick); else done(seen); };
    setTimeout(() => { const tile = el.closest('.tile'); tile.style.position = 'relative'; tile.style.top = `${by}px`; requestAnimationFrame(tick); }); })"""


@pytest.mark.parametrize("by", [2.2, 20])
def test_the_ring_is_never_beside_its_control_and_back_in_the_second_frame_after_a_move(page_and_mock, by):
    """A plot that is drawn moves the buttons of its panel by a little. Counted in frames, so a slow machine changes nothing."""
    page, _ = page_and_mock
    assert start(page, step("plot.options"))["ring"]
    assert page.evaluate(MOVES, [OPTIONS, by, 6]) == ["hidden"] + ["round"] * 5
