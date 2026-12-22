"""A Cell Grouping's look on a large 3D plot changes in place (design-next/large-3d-083.md 3.6): a rename and a colour change restyle the
group's legend entry and its point traces, a reorder restyles the legend's ranks only (the depth decides what is in front in a scene, so
the drawing order is no part of the picture), and the positions of every point trace stay on the GPU: no full draw, the same flat state of
the fork, no upload.

The store is the grouping fixture (tests/core/grouping_store.py, 1,200 cells), served with ``large_plot_points`` 10. The third axis is
the third column of ``X_wide``.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import C, GA, P, TYPES, _grouping, _open, _plot, _wait_legend, by  # noqa: E402
from annzarro.tests.browser.test_large_group_colour import large_served  # noqa: E402,F401  (the fixture)
from annzarro.tests.browser.test_large_group_look_in_place import COUNT_DRAWS, NK, _draws, _update  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

GD = f"{C} .js-plotly-plot"
Z = {"type": "obsm", "key": "X_wide", "column": "2"}
REMEMBER = """(g) => { const gd = document.querySelector(g); const sc = gd._fullLayout.scene._scene; window.__flat = new Map();
    for (const t of gd._fullData) { if (t.meta !== 'az-points') continue; const p = sc.traces[t.uid].scatterPlot;
        window.__flat.set(t.uid, { fs: p.flatState, kept: p.flatState.kept }); } gd.__azLarge3d(); return window.__flat.size; }"""
KEPT = """(g) => { const gd = document.querySelector(g); const sc = gd._fullLayout.scene._scene;
    const same = gd._fullData.filter(t => t.meta === 'az-points').map(t => { const was = window.__flat.get(t.uid);
        return !!was && sc.traces[t.uid].scatterPlot.flatState === was.fs; });
    return { same, status: gd.__azLarge3d(), moves: window.__moves || 0 }; }"""


@pytest.fixture
def page(large_served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.add_init_script(COUNT_DRAWS)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.calls = []
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _open_3d(page, served):
    _open(page, served, {P: _plot(color=by(GA), z=Z), GA: _grouping()}, open_ids=(P, GA))
    _wait_legend(page, TYPES)
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd.__isLarge && !!gd._fullLayout.scene && !!gd._fullLayout.scene._scene; }", GD, timeout=60)
    until(page, "() => window.__largeDraws >= 1", None)
    page.evaluate("""() => { window.__moves = 0; const o = Plotly.moveTraces; Plotly.moveTraces = function (...a) { window.__moves++; return o.apply(this, a); }; }""")
    assert page.evaluate(REMEMBER, GD) >= 3


def test_a_rename_a_colour_and_a_reorder_of_a_grouping_keep_a_large_3d_plot_on_the_gpu(page, large_served):
    _open_3d(page, large_served)
    draws = _draws(page)
    entry = {"name": "NK cell", "key": NK, "label": "Natural killer", "color": "#123456"}
    _update(page, {"groupOverrides": [entry]})
    until(page, "(g) => document.querySelector(g).data.filter(d => d.name === 'Natural killer').every(d => d.marker.color === '#123456') "
                "&& document.querySelector(g).data.some(d => d.name === 'Natural killer')", GD)
    waits.expect_stays(lambda: _draws(page) == draws, "a rename and a colour draw nothing again", page=page, seconds=1.0)
    k = page.evaluate(KEPT, GD)
    assert all(k["same"]) and k["status"]["fresh"] == 0 and k["status"]["blocked"] == [], k
    # a reorder: the legend's ranks change, no trace moves, nothing is uploaded
    before = page.evaluate("(g) => document.querySelector(g).data.filter(d => d.meta === 'az-legend').map(d => [d.name, d.legendrank])", GD)
    _update(page, {"order": {"by": "name", "reverse": True}})
    until(page, "([g, b]) => JSON.stringify(document.querySelector(g).data.filter(d => d.meta === 'az-legend').map(d => [d.name, d.legendrank])) !== b",
          [GD, json.dumps(before)])
    waits.expect_stays(lambda: _draws(page) == draws, "a reorder draws nothing again", page=page, seconds=1.0)
    k = page.evaluate(KEPT, GD)
    assert all(k["same"]) and k["status"]["fresh"] == 0 and k["moves"] == 0, k
