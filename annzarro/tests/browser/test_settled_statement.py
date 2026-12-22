"""The app's statement "the figures are final" (window.annzarroHeadless.settled), checked against the page itself.

Converted tests wait on that statement (ui_helpers.wait_until_settled) instead of sleeping, so a statement made too early
would leave all of them looking at a figure that still changes. Here the page is made slow, by a data reply that is held back
and by a delayed draw, and what the statement promises is measured without asking the app: no data request on its way, no draw
under way, and the figures, their layout and the requests stay as they are afterwards.

test_headless_work_under_way.py does the same for the work of a Count Plot's groups and a density's cell points.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import re
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_plot_options import A, B, _link, page, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_memory_guard import STORE  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.ui_helpers import wait_until_settled  # noqa: E402

# every data request but the store's fingerprint, which is computed in the background and draws nothing
DATA = re.compile(r"/api/v1/data/(?!fingerprint)")
VALUES = re.compile(r"/api/v1/data/(obs|obsm)[/?]")       # what the two plots' points and colours are read from
ASK = "([ids, ms]) => window.annzarroHeadless.settled(ids, { timeoutMs: ms })"
STARTED = "ids => !!window.annzarroHeadless && ids.every(id => document.querySelector(`.tile[data-tile-id='${id}']`))"
# what each plot shows, read from the graph itself: the traces' values and colours and the drawn axes
FIGURES = """() => [...document.querySelectorAll('.js-plotly-plot')].map(gd => {
    const sum = (v) => v && typeof v !== 'string' && v.length ? Array.from(v).reduce((s, x) => s + (Number(x) || 0), 0) : String(v);
    const fl = gd._fullLayout;
    return { traces: (gd.data || []).map(t => [t.type, t.meta || '', t.x ? t.x.length : 0, sum(t.x), sum(t.y), sum(t.marker && t.marker.color),
                                               sum(t.marker && t.marker.size), t.visible === undefined ? '' : String(t.visible)]),
             axes: fl && fl.xaxis ? [fl.xaxis.range, fl.yaxis.range, fl.width, fl.height] : null,
             points: gd.querySelectorAll('.gl-container canvas, .scatterlayer .point').length }; })"""
# every Plotly draw call starts `delay` ms late and is counted while it is under way
SLOW_DRAW = """(() => { let plotly;
    window.__draws = { under: 0, done: 0 };
    const slow = (fn) => async function (...args) { window.__draws.under++;
        try { await new Promise(r => setTimeout(r, %d)); return await fn.apply(this, args); }
        finally { window.__draws.under--; window.__draws.done++; } };
    Object.defineProperty(window, 'Plotly', { configurable: true, get: () => plotly, set: (value) => {
        for (const name of ['newPlot', 'react', 'restyle', 'relayout', 'update']) value[name] = slow(value[name]);
        plotly = value; } }); })()"""


def _track(page):
    under_way, asked = set(), []
    page.on("request", lambda r: (under_way.add(r), asked.append(r.url)) if DATA.search(r.url) else None)
    page.on("requestfinished", lambda r: under_way.discard(r))
    page.on("requestfailed", lambda r: under_way.discard(r))
    return under_way, asked


def _is_final_in_fact(page, under_way, asked, plots=2):
    """Called as soon as the app has said so."""
    assert not under_way, [r.url for r in under_way]
    figures, count = page.evaluate(FIGURES), len(asked)
    assert len(figures) == plots and all(f["axes"] and f["points"] and any(t[2] > 1 for t in f["traces"]) for f in figures), figures

    def unchanged():
        assert page.evaluate(FIGURES) == figures, "a figure changed after the app had called it final"
        assert len(asked) == count, asked[count:]
        return True
    expect_stays(unchanged, "the statement is that nothing more comes: there is no event to wait for", page=page, seconds=3)


def test_not_final_while_a_reply_is_held_back_and_final_in_fact_afterwards(page, server):
    under_way, asked = _track(page)
    held, released = [], []
    page.route(VALUES, lambda route: route.continue_() if released else held.append(route))
    with page.expect_request(VALUES, timeout=60000):
        page.goto(_link(server))
    page.wait_for_function(STARTED, arg=[A, B], timeout=30000)
    early = page.evaluate(ASK, [[A, B], 2000])
    assert held and early["ok"] is False, f"called final with a reply held back: {early}"
    released.append(True)
    for route in held:
        route.continue_()
    wait_until_settled(page)
    _is_final_in_fact(page, under_way, asked)


def test_not_final_before_a_delayed_draw_has_ended(page, server):
    under_way, asked = _track(page)
    page.add_init_script(SLOW_DRAW % 800)
    page.goto(_link(server))
    page.wait_for_function(STARTED, arg=[A, B], timeout=30000)
    page.wait_for_function("() => window.__draws.under > 0", timeout=60000)
    done = page.evaluate(ASK, [[A, B], 60000])
    state = page.evaluate("() => window.__draws")
    assert done["ok"] is True, done
    assert state["under"] == 0 and state["done"] > 0, f"called final while a draw was under way: {state}"
    wait_until_settled(page)
    _is_final_in_fact(page, under_way, asked)
    assert page.evaluate("() => window.__draws.done") >= state["done"]


def test_a_drawn_plot_is_not_final_while_the_reply_for_its_redraw_is_held_back(page, server):
    """The plots are drawn already here: only the page knowing that a load is under way keeps the statement back."""
    under_way, asked = _track(page)
    page.goto(_link(server))
    page.wait_for_function(STARTED, arg=[A, B], timeout=30000)
    wait_until_settled(page)
    before = page.evaluate(FIGURES)
    held, released = [], []
    page.route(VALUES, lambda route: route.continue_() if released else held.append(route))
    with page.expect_request(VALUES, timeout=30000):
        page.select_option(f'.tile[data-tile-id="{A}"] select.axis-key-select[data-axis="color"]', "leiden")
    early = page.evaluate(ASK, [[A, B], 2000])
    assert held and early["ok"] is False, f"called final with the new colours' reply held back: {early}"
    released.append(True)
    for route in held:
        route.continue_()
    wait_until_settled(page)
    _is_final_in_fact(page, under_way, asked)
    assert page.evaluate(FIGURES) != before, "the new colours were never drawn"


GENES_PLOT, SIGNATURE = "cell-gene-a", "gene-signature-a"


def test_a_cell_gene_plot_is_not_final_while_its_groups_reply_is_held_back(page, server):
    """A Cell-Gene Plot is computed by another route than a Cell Plot's points."""
    under_way, asked = _track(page)
    held, released = [], []
    groups = re.compile(r"/api/v1/data/cell_groups")
    page.route(groups, lambda route: route.continue_() if released else held.append(route))
    plot = {"id": GENES_PLOT, "version": 1, "mode": "dots", "cellAxis": {"type": "obs", "key": "cell_type"},
            "sections": [{"source": SIGNATURE, "rows": "genes"}], "color": {"stat": "mean", "layer": "X"},
            "size": {"stat": "fraction_of_cells", "layer": "X"}}
    signature = {"id": SIGNATURE, "title": "Markers", "genes": [f"GENE{i:03d}" for i in range(4)]}
    ids = [GENES_PLOT, SIGNATURE]
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": i} for i in ids], "controlState": {},
              "panelConfigs": {GENES_PLOT: plot, SIGNATURE: signature}}
    enc = base64.urlsafe_b64encode(json.dumps({"v": 1, "layout": layout}).encode()).decode().rstrip("=")
    with page.expect_request(groups, timeout=60000):
        page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={enc}")
    page.wait_for_function(STARTED, arg=ids, timeout=30000)
    early = page.evaluate(ASK, [[GENES_PLOT], 2000])
    assert held and early["ok"] is False, f"called final with its groups' reply held back: {early}"
    released.append(True)
    for route in held:
        route.continue_()
    wait_until_settled(page)
    assert page.evaluate("() => window.annzarroPlots()") == [GENES_PLOT]
    _is_final_in_fact(page, under_way, asked, plots=1)
