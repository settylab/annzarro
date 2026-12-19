"""A Cell Table that has not loaded its rows yet is not a table that keeps no cell (static/js/panels/cell-table.js `isReady`).

A grouping made of an open table waits until the table has its rows. Read before, the table counted as one that keeps nothing: the plots
were drawn from that, and where the right answer is slow the page then held it back for a press of Update, so the wrong numbers stayed.
The fixture and the panels of test_headless_work_under_way.py, opened from a link as a person opens them.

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

from annzarro.tests.browser.test_dark_theme import browser, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_headless_work_under_way import BARS, COUNT, KEPT, RIGHT, TABLE, _count, _doc, _estimates_only  # noqa: E402
from annzarro.tests.browser.test_memory_guard import STORE  # noqa: E402

DRAWN = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return !!(gd && gd._fullLayout && gd.data && gd.data.length && gd.data[0].y && gd.data[0].y.length); }"""
HAS_ROWS = "(id) => document.querySelectorAll(`.tile[data-tile-id=\"${id}\"] table tbody tr`).length > 0"


def open_link(page, server, plot=COUNT):  # noqa: F811
    """The table beside the grouping and the plot, opened from a link."""
    view = _doc(plot)["view"]
    table, grouping, count = view["layout"]["hierarchy"]
    half = [{"percentage": 50}, {"percentage": 50}]
    view["layout"]["hierarchy"] = [{"type": "split", "direction": "horizontal", "panes": half, "children": [
        table, {"type": "split", "direction": "vertical", "panes": half, "children": [grouping, count]}]}]
    view = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={view}")


def slow_estimates(route):
    """Every answer about the cost says that it takes long, as on a large dataset: an edit then waits for a press of Update."""
    if not _estimates_only(route):
        route.continue_()
        return
    answer = route.fetch()
    body = answer.json()
    body["estimate"].update(seconds=1000.0, live_max_s=5.0)
    route.fulfill(response=answer, json=body)


def test_a_grouping_of_an_open_table_waits_for_its_rows_and_the_plot_is_right_without_update(browser, server):  # noqa: F811
    kept = []

    def watch(route):
        kept.extend(_count(s) for s in (json.loads(route.request.post_data).get("sets") or {}).values())
        slow_estimates(route)

    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    try:
        page = context.new_page()
        page.route("**/api/v1/data/cell_groups*", watch)
        open_link(page, server)
        page.wait_for_function(HAS_ROWS, arg=TABLE, timeout=60000)
        page.wait_for_function(DRAWN, arg=COUNT, timeout=60000)
        assert kept and set(kept) == {KEPT}, f"the groups were asked for with these numbers of kept cells: {kept}"
        assert page.evaluate(BARS, COUNT) == RIGHT
    finally:
        context.close()
