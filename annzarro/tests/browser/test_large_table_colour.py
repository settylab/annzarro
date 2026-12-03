"""A Cell Table as the colour of a LARGE plot (T5d): the same two levels as a regular plot, from the table's rows in the browser, as
one byte a cell and no request. ``ui.defaults.large_plot_points`` is lowered to 10, so every plot of the grouping fixture (1,200 cells)
is a large plot.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import C, P, TA, _open, _plot, _traces, _wait_legend  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import _make_store  # noqa: E402
from annzarro.tests.browser.test_cell_table_source import BY_TABLE, TABLE  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402


@pytest.fixture(scope="module")
def large_served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory, "ui:\n  defaults:\n    large_plot_points: 10\n")
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(large_served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.data_requests = []
            page.on("request", lambda r: page.data_requests.append(r.url) if "/api/v1/data/" in r.url else None)
            yield page
            assert not errors, errors
        finally:
            browser.close()


SUBSET = {"n": 100, "seed": 4}


def _open_subset(page, served, configs, open_ids, subset=SUBSET, wait=True):
    """The grouping fixture over a subset of 100 cells (their names are in the browser, so a cell table can list them), above the
    lowered large-plot threshold of 10: a large plot whose table can say which of its cells it holds."""
    root, store = served
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in open_ids]
    hierarchy = tiles if len(tiles) == 1 else [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 60}, {"percentage": 40}],
                                                 "children": tiles}]
    view = {"v": 1, "subset": subset, "layout": {"v": 1, "hierarchy": hierarchy, "controlState": {i: True for i in open_ids}, "panelConfigs": configs}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    if wait:
        page.wait_for_selector(f"{C} .js-plotly-plot", timeout=30000)


def _large(page):
    return page.evaluate("(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!(gd && gd.__isLarge); }", C)


def test_above_the_large_plot_threshold_a_table_colour_says_why_it_is_not_drawn_and_asks_for_nothing(page, large_served):
    """A cell table has no rows to give while the plot shows more cells than the large-plot threshold (10 here): the notice says what
    to do, the points are drawn uncoloured, and nothing is asked of the server for the colour."""
    _open_subset(page, large_served, {P: _plot(color=BY_TABLE), TA: {**TABLE, "searchText": "B cell"}}, (P, TA))
    until(page, "(t) => document.querySelector(t).innerText.includes('is not available in a large plot')", C)
    text = page.inner_text(C)
    assert "use a subset of up to 10 cells to color by it" in text, text
    assert _large(page) and not any(t[0].startswith("in ") for t in _traces(page))
    assert [u for u in page.data_requests if "cell_groups" in u] == []


def test_a_table_on_an_axis_of_a_large_plot_is_refused_with_the_plots_own_sentence(page, large_served):
    _open_subset(page, large_served, {P: _plot(x=BY_TABLE), TA: TABLE}, (P, TA), wait=False)
    until(page, "(t) => document.querySelector(t).innerText.includes('axis from table')", C)


def test_a_dataset_whose_names_stay_on_the_server_says_the_same(page, large_served):
    """Very large dataset, no subset: the table cannot list the cells, so the colour says it is not available in a large plot."""
    from annzarro.tests.browser.test_cell_group_plots import _open
    _open(page, large_served, {P: _plot(color=BY_TABLE), TA: TABLE}, open_ids=(P, TA))
    until(page, "(t) => document.querySelector(t).innerText.includes('is not available in a large plot')", C)
    assert not any(t[0].startswith("in ") for t in _traces(page))
