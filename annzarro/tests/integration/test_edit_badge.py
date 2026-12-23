"""A plot that still shows its old numbers after an edit says so in its panel, on a slow computer too.

An edit of a table goes through a grouping to a count plot: two pauses and two answers. The page is slowed six times and no answer is held, so the
time is the page's own. What was on screen, and when, is recorded by the page in every frame it paints; the test never waits against a clock of its own.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import re
from contextlib import contextmanager

import pytest

from annzarro.tests.integration import present_state as ps
from annzarro.tests.integration.test_page_present_state import BEFORE, EDIT, OPENED, Server, Visit, before_the_edit, playwright

SLOWED = 6                                         # chosen: as many times slower as a weak laptop is
#: the frames painted since the edit: [ms, whether the panel's badge is there], and when the plot was drawn
RECORD = """(id) => {
    const tile = document.querySelector(`.tile[data-tile-id="${id}"]`), began = performance.now(), log = window.__frames = { began, badge: [], drawn: [] };
    const frame = () => {
        const on = !!tile.querySelector('[data-tag="wait"]');
        if (!log.badge.length || log.badge.at(-1)[1] !== on) log.badge.push([performance.now() - began, on]);
        requestAnimationFrame(frame);
    };
    tile.querySelector('.js-plotly-plot').on('plotly_afterplot', () => log.drawn.push(performance.now() - began));
    frame(); }"""
SHOWN = "() => window.__frames.badge.at(-1)[1]"
#: the badge came, went, and has been away for 1.5 s: nothing may come after it
OVER = """() => { const { began, badge } = window.__frames, [at, on] = badge.at(-1);
    return badge.length > 1 && !on && performance.now() - began - at > 1500; }"""


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    work = tmp_path_factory.mktemp("edit_badge")
    ps.write_store(work / "cells.zarr")
    made = Server(work, "badge", "")
    yield made, work
    made.close()


@contextmanager
def edited(server, case, own_badge_ms=None):
    """(page, the table, the value before the edit): the plot was drawn, the page is slowed and records, and the edit is made.

    `own_badge_ms`: the badge of the plot's own wait comes after so many ms and not after 250. With 100 it comes before that of the edit is due and
    ends before it, every time; with 250 a busy machine does that now and then.
    """
    made, work = server
    document, panel, _ = ps.CASES[case]
    document, table, value = before_the_edit(document)
    (made.hold / f"badge-{case}.json").write_text(json.dumps([]))

    def sooner(route):
        answer = route.fetch()
        text = answer.text()
        assert text.count("BADGE_AFTER_MS = 250;") == 1
        route.fulfill(response=answer, body=text.replace("BADGE_AFTER_MS = 250;", f"BADGE_AFTER_MS = {own_badge_ms};"))

    with playwright.sync_playwright() as p:
        chromium = p.chromium.launch()
        context = chromium.new_context(viewport={"width": 1800, "height": 2600}, extra_http_headers={"X-Held-Run": f"badge-{case}"})
        page = context.new_page()
        page.set_default_timeout(45000)
        if own_badge_ms:
            page.route(re.compile(r"/js/utils/wait\.js"), sooner)
        page.goto(Visit._link(made.root, work / "cells.zarr", document, panel))
        page.wait_for_function(OPENED, arg=panel)
        if page.is_visible("#open-link-open"):
            page.click("#open-link-open")
        page.wait_for_function("(id) => { const gd = document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`); return !!(gd && gd._fullLayout && gd.data.length); }", arg=panel)
        page.wait_for_load_state("networkidle")
        context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": SLOWED})
        page.evaluate(RECORD, panel)
        assert page.evaluate(EDIT, [table, value])
        yield page, table, BEFORE[value]
        chromium.close()


@pytest.mark.parametrize("case, own_badge_ms", [("count-density2d", None), ("count-bar", None), ("chain-two-tables-count", None), ("count-bar", 100)])
def test_a_plot_says_updating_before_it_is_drawn_again(server, case, own_badge_ms):
    with edited(server, case, own_badge_ms) as (page, _, _):
        page.wait_for_function("() => window.__frames.drawn.length")
        page.wait_for_function(OVER)
        seen = page.evaluate("() => window.__frames")
    said = [at for at, on in seen["badge"] if on]
    assert said and said[0] < seen["drawn"][0], f"the plot was drawn again and its panel had said nothing: {seen}"
    assert len(said) == 1, f"the badge came more than once in one edit: {seen}"


@pytest.mark.parametrize("own_badge_ms", [None, 100])
def test_the_badge_goes_when_the_edit_is_undone(server, own_badge_ms):
    with edited(server, "count-bar", own_badge_ms) as (page, table, before):
        page.wait_for_function(SHOWN)
        assert page.evaluate(EDIT, [table, before])
        page.wait_for_load_state("networkidle")
        page.wait_for_function(OVER)


@pytest.mark.parametrize("own_badge_ms", [None, 100])
def test_the_badge_goes_when_the_plot_is_never_drawn_again(server, own_badge_ms):
    held, failing = [], []

    def answer(route):
        if failing:
            route.fulfill(status=500, body="{}")
        else:
            held.append(route)

    with edited(server, "count-bar", own_badge_ms) as (page, _, _):
        page.route("**/api/v1/**", answer)
        page.wait_for_function(SHOWN)
        failing.append(True)
        for route in held:
            route.fulfill(status=500, body="{}")
        page.wait_for_function(OVER)
        assert held, "no answer was held, so none failed"
        assert not page.evaluate("() => window.__frames.drawn"), "the plot was drawn again: this is not the case"
