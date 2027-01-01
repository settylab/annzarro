"""A plot that still shows its old numbers after an edit says so in its panel, on a slow computer too.

An edit of a table goes through a grouping to a count plot: two pauses and two answers. The page is slowed six times and no answer is held, so the
time is the page's own. What was on screen, and when, is recorded by the page in every frame it paints; the test never waits against a clock of its own.
The record begins when the page has drawn what it was opened with: a plot is fitted to its panel right after it is drawn, and that second drawing
still shows the numbers of before.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

import pytest

from annzarro.tests.integration import present_state as ps
from annzarro.tests.integration.test_page_present_state import EDIT, OPENED, Server, Visit, before_the_edit, playwright

SLOWED = 6                                         # chosen: as many times slower as a weak laptop is
#: painted frames in a row without work of the page, without a drawing of the plot and with no fitting of it to come (Plotly keeps `_resolveResize` for as long)
STILL = 5
DRAWN = """async ([id, lists]) => {
    const { notFinal } = await import(lists), gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    window.__still = 0;
    gd.on('plotly_afterplot', () => { window.__still = 0; });
    const frame = () => { window.__still = notFinal(gd) || gd._resolveResize ? 0 : window.__still + 1; requestAnimationFrame(frame); };
    requestAnimationFrame(frame); }"""
#: the edit, and what of the opening was not over as it was made: [drawings in the record, a fitting to come], [0, false] when it was
EDIT_ALONE = f"""([id, change]) => {{
    const before = [window.__frames.drawn.length, !!document.querySelector(`.tile[data-tile-id="${{id}}"] .js-plotly-plot`)._resolveResize];
    return [({EDIT})(change), before]; }}"""
#: the frames painted since the edit: [ms, whether the panel's badge is there], and when the plot was drawn
RECORD = """(id) => {
    const tile = document.querySelector(`.tile[data-tile-id="${id}"]`), began = performance.now(), log = window.__frames = { badge: [], drawn: [] };
    const frame = () => {
        const on = !!tile.querySelector('[data-tag="wait"]');
        if (!log.badge.length || log.badge.at(-1)[1] !== on) log.badge.push([performance.now() - began, on]);
        requestAnimationFrame(frame);
    };
    tile.querySelector('.js-plotly-plot').on('plotly_afterplot', () => log.drawn.push(performance.now() - began));
    frame(); }"""


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    work = tmp_path_factory.mktemp("edit_badge")
    ps.write_store(work / "cells.zarr")
    made = Server(work, "badge", "")
    yield made, work
    made.close()


@pytest.mark.parametrize("case", ["count-density2d", "count-bar", "chain-two-tables-count"])
def test_a_plot_says_updating_before_it_is_drawn_again(server, case):
    made, work = server
    document, panel, _ = ps.CASES[case]
    document, *change = before_the_edit(document)
    (made.hold / f"badge-{case}.json").write_text(json.dumps([]))
    with playwright.sync_playwright() as p:
        chromium = p.chromium.launch()
        context = chromium.new_context(viewport={"width": 1800, "height": 2600}, extra_http_headers={"X-Held-Run": f"badge-{case}"})
        page = context.new_page()
        page.set_default_timeout(45000)
        page.goto(Visit._link(made.root, work / "cells.zarr", document, panel))
        page.wait_for_function(OPENED, arg=panel)
        if page.is_visible("#open-link-open"):
            page.click("#open-link-open")
        page.wait_for_function("(id) => { const gd = document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`); return !!(gd && gd._fullLayout && gd.data.length); }", arg=panel)
        page.wait_for_load_state("networkidle")
        context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": SLOWED})
        page.evaluate(DRAWN, [panel, made.root + "/static/js/utils/load-scope.js"])
        page.wait_for_function("(frames) => window.__still >= frames", arg=STILL)
        page.evaluate(RECORD, panel)
        edited, before = page.evaluate(EDIT_ALONE, [panel, change])
        assert edited
        assert before == [0, False], f"the plot was still being drawn for the opening as the edit was made: {before}"
        page.wait_for_function("() => window.__frames.drawn.length && window.__frames.badge.at(-1)[1] === false")
        page.wait_for_timeout(1500)                # nothing may come after it
        seen = page.evaluate("() => window.__frames")
        chromium.close()
    said = [at for at, on in seen["badge"] if on]
    assert said and said[0] < seen["drawn"][0], f"the plot was drawn again and its panel had said nothing: {seen}"
    assert seen["badge"][-1][1] is False, f"the badge stays after the plot was drawn: {seen}"
    assert len(said) == 1, f"the badge came more than once in one edit: {seen}"
