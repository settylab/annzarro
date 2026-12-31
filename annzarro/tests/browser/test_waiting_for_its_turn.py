"""Large plots are drawn one at a time: one that waits for its turn says so, and the line goes with the wait, however that ends.

The coordinates of the first plot are held until a test lets them go, so it keeps the turn for as long as the test needs.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.browser.test_waiting_line_of_a_replaced_load import AXES, DRAWN, HOST, OVER, WORDS, prepare  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.integration import present_state as ps  # noqa: E402

TURN = "Waiting for another drawing to finish…"
PLOTS = [ps.CELLS, "cell-plot-Q"]
NO_ROOM = """async () => {
    const { Config } = await import('/static/js/config.js');
    const g = await import('/static/js/utils/memory-guard-ui.js'), m = await import('/static/js/utils/memory-guard.js');
    const held = g.held();
    Config.DEFAULTS.MEMORY = { ...(Config.DEFAULTS.MEMORY || {}), total_gb: (held.heap + held.off) / m.GB };
}"""


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, config="ui:\n  confirm_links: false\n  defaults:\n    large_plot_points: 1000\n", prepare=prepare)
    yield root, data / "cells.zarr"
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def queued(root):
    """(page, let_go, first, second): the first plot has the turn and waits for its coordinates, the second waits for the turn."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 1300})
        errors, held, free = [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(AXES, lambda route: route.continue_() if free else held.append(route))

        def let_go():
            free.append(True)
            for route in held:
                route.continue_()
        view = ps.panel_set(*(ps.cell_plot(id=i, title=i) for i in PLOTS))["view"]
        link = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
        page.goto(f"{root[0]}/?dataset_path={urllib.parse.quote(str(root[1]), safe='/')}#view={link}")
        try:
            page.evaluate("async () => { window.__guard = await import('/static/js/utils/memory-guard-ui.js'); }")
            page.wait_for_function("(ids) => window.__guard.turnsInUse() === 2 && ids.every((id) => document.getElementById('plot-container-' + id))", arg=PLOTS)
            words = {i: page.evaluate(WORDS, i) for i in PLOTS}
            second = [i for i in PLOTS if words[i] == TURN]
            assert len(second) == 1, f"one plot draws and the other waits for its turn, but they say {words}"
            page.evaluate(f"(id) => {{ window.__host = ({HOST})(id); }}", second[0])
            yield page, let_go, next(i for i in PLOTS if i != second[0]), second[0]
            assert not errors, errors
        finally:
            browser.close()


def test_a_plot_that_waits_for_its_turn_says_so_until_it_draws(queued):
    page, let_go, first, second = queued
    expect_stays(lambda: page.evaluate(WORDS, second) == TURN, "the first plot keeps the turn while its answer is held", page=page)
    let_go()
    for i in (first, second):
        page.wait_for_function(DRAWN, arg=i)
        page.wait_for_function(f"(id) => ({OVER})(({HOST})(id))", arg=i)


@pytest.mark.parametrize("how", ["cancel", "close", "refused"])
def test_the_line_goes_with_the_wait_when_the_plot_is_not_drawn(queued, how):
    page, let_go, first, second = queued
    if how == "cancel":
        page.click(f"#plot-container-{second} .az-wait button")
    elif how == "close":
        page.evaluate("(id) => window.PanelManager.closePanel(id)", second)
    else:
        page.evaluate(NO_ROOM)
        let_go()
        page.wait_for_function("() => /Not drawn/.test(window.__host.querySelector('.coverage-placeholder')?.textContent || '')")
    page.wait_for_function("() => !window.__host.querySelector('.az-wait') && !window.__host.hasAttribute('aria-busy')")
    if how != "refused":
        let_go()
    page.wait_for_function(DRAWN, arg=first)
    expect_stays(lambda: page.evaluate(f"() => ({OVER})(window.__host)"), "the end of the first plot must not bring the line back", page=page)


def test_a_newer_load_that_waits_for_the_turn_keeps_the_line(queued):
    page, let_go, _, second = queued
    page.evaluate("(id) => { window.PanelManager.getPanel(id).refreshPlot(); }", second)
    expect_stays(lambda: page.evaluate(WORDS, second) == TURN, "the replaced load takes away only its own line", page=page)
    let_go()
    page.wait_for_function(DRAWN, arg=second)
    page.wait_for_function(f"() => ({OVER})(window.__host)")
