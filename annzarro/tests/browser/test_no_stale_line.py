"""The table's line tool reads no line while the plot under it is being fitted to a new size, and the right one afterwards.

The tool lies in a layer of its own over the plot (line-select-ui.js), so the plot's own pause does not reach it. The cells stand on the grid
of test_no_stale_click.py: a line drawn upright between two columns leaves whole columns, and the number of rows says where it was read.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json

import pytest

from annzarro.tests.browser.test_no_stale_click import CELL, HOLD, READY, SIDE, browser, data, let_go, ordinary, stretch  # noqa: F401  (fixtures)
from annzarro.tests.browser.waits import expect_stays

TABLE = "cell-table-T"
ROWS = f"""() => jQuery(document.querySelector('.tile[data-tile-id="{TABLE}"] table[id^=DataTables_Table]')).DataTable().rows({{search: 'applied'}}).count()"""


def _view():
    axis = lambda column: {"type": "obsm", "key": "X_umap", "column": column}  # noqa: E731
    configs = {TABLE: {"id": TABLE, "title": "cells", "columns": [axis("0")]},
               CELL: {"id": CELL, "title": CELL, "x": axis("0"), "y": axis("1"), "z": None, "color": {"type": "none"}, "pointSize": 4, "tableFilter": "none"}}
    row = {"type": "split", "direction": "horizontal", "panes": [{"percentage": 40}, {"percentage": 60}],
           "children": [{"type": "tile", "id": tile, "controlsVisible": False} for tile in configs]}
    view = {"v": 1, "constants": {}, "layout": {"v": 1, "hierarchy": [row], "controlState": {tile: False for tile in configs}, "panelConfigs": configs}}
    return base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


def _line(page, column):
    """Draw a line upwards between ``column`` and the next one, as they are seen now: what is right of it goes."""
    (x, low), (after, _), (_, high) = (page.evaluate("([id, n]) => window.__seen(id, n)", [CELL, n]) for n in (5 * SIDE + column, 5 * SIDE + column + 1, 28 * SIDE + column))
    middle = (x + after) / 2
    page.mouse.move(middle, low)
    page.mouse.down()
    page.mouse.move(middle, (low + high) / 2, steps=3)
    page.mouse.move(middle, high, steps=3)
    page.mouse.up()


@pytest.mark.parametrize("width", [1000, 1800], ids=["narrower", "wider"])
@pytest.mark.parametrize("column", [8, 24])
def test_a_line_drawn_while_the_plot_is_stretched_filters_nothing_and_the_right_rows_after(ordinary, browser, column, width):  # noqa: F811
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    try:
        page.add_init_script(HOLD)
        page.goto(ordinary + _view())
        page.wait_for_function(READY, arg=[CELL], timeout=60000)
        page.wait_for_selector(f'.tile[data-tile-id="{TABLE}"] .dataTables_scrollBody tbody tr', timeout=60000)
        # pressed by script: in a narrow table the button is folded into the bar's menu
        page.evaluate(f"() => document.querySelector('.az-line-select-btn[data-table={TABLE}]').click()")
        page.wait_for_selector(f'.az-line-overlay[data-plot="{CELL}"]', timeout=10000)
        stretch(page, CELL, lambda page, plot: page.set_viewport_size({"width": width, "height": 900}))
        page.wait_for_function("""(id) => { const a = document.querySelector('.az-line-overlay').getBoundingClientRect(), b = window.__plot(id).getBoundingClientRect();
            return Math.abs(a.width - b.width) <= 1; }""", arg=CELL)
        _line(page, column)
        expect_stays(lambda: page.evaluate(ROWS) == SIDE * SIDE or pytest.fail(f"a line right of column {column} kept {page.evaluate(ROWS) / SIDE} columns, not {column + 1}"),
                     "the table is filtered some time after the release; there is no event for none", page=page, seconds=1.5)
        let_go(page, CELL)
        _line(page, column)
        page.wait_for_function(f"(n) => ({ROWS})() === n", arg=SIDE * (column + 1), timeout=15000)
    finally:
        page.close()
