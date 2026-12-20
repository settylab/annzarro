"""A plot counts as up to date only when its figure is made from what its sources have now (static/js/utils/host-binding.js reports it as work under way; load-scope.js `notFinal` is what saving asks).

A Cell Table is filtered anew while its plot is on the page, and every drawing of the page is held back for a moment, as for a large
plot. From the moment the table has its new rows until the new figure is there, every look at the plot must find that it is not up to
date. The numbers are the fixture's own counts: 79 Endothelial, 55 Hepatocyte and 66 Kupffer cells.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_dark_theme import browser, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_headless_work_under_way import BARS, CONFIGS, COUNT, PLOT, TABLE
from annzarro.tests.browser.test_computed_from_the_present_state import EDITED, FILTER, MORE, opened  # noqa: F401  (opened: a fixture)

MASKED = "cell-plot-m"
SIZES = "(id) => document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`).data.map((t) => (t.x || []).length).sort((a, b) => a - b)"
#: holds every drawing back for `ms`, and looks at the plot every 5 ms: the rows the table has, the figure, and what the page answers
LOOK = f"""async ([id, table, ms]) => {{
    const {{ notFinal }} = await import('/static/js/utils/load-scope.js');
    const gd = () => document.querySelector(`.tile[data-tile-id="${{id}}"] .js-plotly-plot`);
    const rows = () => $(`#table-container-${{table}} .dataTables_scrollBody table`).DataTable().rows({{ search: 'applied' }}).count();
    const figure = () => JSON.stringify([({BARS})(id), ({SIZES})(id), document.querySelector(`.tile[data-tile-id="${{id}}"] .js-plotly-plot`).data.map((t) => t.marker && t.marker.color)]);
    for (const name of ['react', 'newPlot', 'update', 'restyle']) {{
        const draw = window.Plotly[name];
        window.Plotly[name] = async (...a) => {{ await new Promise((r) => setTimeout(r, ms)); return draw(...a); }};
    }}
    const seen = window.__seen = {{ rows: rows(), figure: figure(), old: 0, silent: [], saved: 0, done: false }};
    const t0 = performance.now();
    window.__look = setInterval(() => {{
        if (rows() === seen.rows) return;
        const now = notFinal(gd());
        if (figure() === seen.figure) {{
            seen.old += 1;
            if (!now) seen.silent.push(Math.round(performance.now() - t0));
            if (!now) seen.saved += 1;
        }} else if (!now) {{ seen.done = true; clearInterval(window.__look); }}
    }}, 5);
}}"""


@pytest.mark.parametrize("plot", [COUNT, MASKED])
def test_an_old_figure_never_counts_as_the_present_state(opened, monkeypatch, plot):  # noqa: F811
    monkeypatch.setitem(MORE, MASKED, {**CONFIGS[PLOT], "id": MASKED, "color": {"type": "obs", "key": "cell_type", "column": ""}, "tableFilter": TABLE})
    page, _ = opened(plot)
    page.evaluate(LOOK, [plot, TABLE, 400])
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function("() => window.__seen.done", timeout=30000)
    seen = page.evaluate("() => window.__seen")
    assert seen["old"] > 10, f"the test must see the old figure beside the new rows: {seen['old']} looks"
    assert (seen["silent"], seen["saved"]) == ([], 0), "the page called an old figure up to date (ms after the start of the test)"
    if plot == COUNT:
        assert page.evaluate(BARS, COUNT) == EDITED
    else:
        assert 79 in page.evaluate(SIZES, MASKED), page.evaluate(SIZES, MASKED)
