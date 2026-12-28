"""The sentence that a stop has no answer yet stands at the Agents panel's lower end (static/js/agents/panel-below.js): it moves no stop, none lies under it once
it is scrolled to, and it does not come over the one under the user's hand at once.

Needs Playwright (Chromium, or another with --engine); skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agents_mock import grant
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_press_guard import browser, server, world  # noqa: F401
from annzarro.tests.browser.test_agents_proposals import _previewing

#: a stop of the panel, scrolled to: whether a pointer in its middle would press it
FREE = """(key) => { const b = document.querySelector(`#agents-panel [data-focus-key='${key}']`); b.scrollIntoView({ block: 'nearest' });
    const r = b.getBoundingClientRect(), on = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return b.contains(on) || on?.className || 'nothing'; }"""
#: where each stop stands, against what scrolls them
PLACES = """() => { const panel = document.getElementById('agents-panel'); return Object.fromEntries([...panel.querySelectorAll("[data-focus-key^='pause-'], [data-focus-key^='revoke-']")]
    .filter((b) => b.checkVisibility()).map((b) => [b.dataset.focusKey, Math.round(b.getBoundingClientRect().top)])); }"""
SAID = "() => document.querySelector('.agents-below .agents-not-yet')?.textContent.startsWith('AnnZarro has not answered')"


def _two(page, mock):
    mock.grants.append(grant("g2", "Codex"))
    mock.bump()
    return page


def _hangs(page):
    """A Pause of the first agent has no answer, and the page says so."""
    page.route("**/grants/g1/pause*", lambda route: None)
    page.locator("#agents-panel [data-focus-key='pause-g1']").evaluate("(b) => b.click()")
    page.wait_for_function(f"() => ({SAID})() && document.querySelector('.agents-below .agents-not-yet').offsetHeight", timeout=10000)


def _all_free(page):
    seen = page.evaluate("""() => { const foot = document.querySelector('.agents-below'), line = foot.querySelector('.agents-not-yet');
        return { share: foot.offsetHeight / document.getElementById('agents-panel').clientHeight, top: line.getBoundingClientRect().top >= foot.getBoundingClientRect().top }; }""")
    assert seen["share"] <= 0.34 and seen["top"], f"the list keeps two thirds, and the sentence begins in sight: {seen}"
    for key in ("pause-all", "revoke-all", "pause-g1", "revoke-g1", "pause-g2", "revoke-g2"):
        assert page.evaluate(FREE, key) is True, key


@pytest.mark.parametrize("size", [(720, 450), (360, 640), (320, 640), (1000, 380), (1400, 900)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_stop_without_an_answer_moves_no_other_and_none_lies_under_what_is_said(world, size):  # noqa: F811
    """720 x 450 is 1440 x 900 at 200 per cent."""
    page = _two(world.open(), world.mock)
    page.set_viewport_size({"width": size[0], "height": size[1]})
    world.show()
    show_part(page, "Agents")
    page.wait_for_selector("#agents-panel [data-focus-key='pause-g2']")
    before = page.evaluate(PLACES)
    _hangs(page)
    assert page.evaluate(PLACES) == before
    _all_free(page)


def test_nor_under_it_or_the_bar_of_a_preview(browser, server):  # noqa: F811
    ctx, page, mock, _row = _previewing(server, browser)
    _two(page, mock)
    page.set_viewport_size({"width": 720, "height": 450})
    page.click("#btn-agents")
    show_part(page, "Agents")
    page.wait_for_selector("#agents-panel [data-focus-key='pause-g2']")
    _hangs(page)
    _all_free(page)
    ctx.close()


def test_it_does_not_come_over_the_stop_under_the_pointer_at_once(world):  # noqa: F811
    page = _two(world.open(), world.mock)
    page.set_viewport_size({"width": 1400, "height": 700})
    world.show()
    show_part(page, "Agents")
    page.wait_for_selector("#agents-panel [data-focus-key='pause-g2']")
    # the stop stands at the panel's lower edge
    at = page.evaluate("""() => { const panel = document.getElementById('agents-panel'), b = panel.querySelector("[data-focus-key='pause-g2']");
        panel.scrollTop += b.getBoundingClientRect().bottom - panel.getBoundingClientRect().bottom + 6;
        const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }""")
    page.mouse.move(*at)
    page.evaluate(f"""([x, y]) => {{ const under = () => document.elementFromPoint(x, y)?.dataset.focusKey === 'pause-g2';
        window.__before = under(); window.__came = null;
        const timer = setInterval(() => {{ if (!({SAID})()) return; window.__came ??= performance.now();
            if (!under()) {{ window.__free = performance.now() - window.__came; clearInterval(timer); }} }}, 20); }}""", at)
    page.route("**/grants/g1/pause*", lambda route: None)
    page.locator("#agents-panel [data-focus-key='pause-g1']").evaluate("(b) => b.click()")
    page.wait_for_function("() => window.__free !== undefined", timeout=25000)
    assert page.evaluate("() => window.__before"), "the case: the pointer lies on the stop"
    assert 1700 <= page.evaluate("() => window.__free") <= 4000
