"""One press of Update brings every plot of a chain up to date (static/js/utils/group-sources.js `update`).

A Cell Table, a grouping made of it, a Count Plot of the grouping. Every answer about the cost says that an edit takes long, as on a
large dataset, so an edit of the table's filter waits for Update. One press, in the grouping or for the plot, and the plot has the
numbers of the edited table. They are the fixture's own counts: 79 Endothelial, 55 Hepatocyte and 66 Kupffer cells.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_dark_theme import browser, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_headless_work_under_way import BARS, COUNT, GROUPING, RIGHT, TABLE  # noqa: E402
from annzarro.tests.browser.test_table_not_loaded_yet import DRAWN, open_link, slow_estimates  # noqa: E402

EDITED = {"in Cell Table | Endothelial": 79, "not in Cell Table | Hepatocyte": 55, "not in Cell Table | Kupffer": 66}
FILTER = """([id, value]) => { const dt = $(`#table-container-${id} .dataTables_scrollBody table`).DataTable();
    dt.searchBuilder.rebuild({ logic: 'AND', criteria: [{ condition: '=', data: 'cell_type', origData: 'obs_cell_type_main', type: 'string', value: [value] }] });
    dt.draw(); }"""
HELD = "(id) => document.querySelector(`.tile[data-tile-id=\"${id}\"] .cgrp-status`).dataset.state === 'held'"
SAME = f"([id, right]) => {{ const got = ({BARS})(id); const k = Object.keys(right); return k.length === Object.keys(got).length && k.every((x) => got[x] === right[x]); }}"


@pytest.mark.parametrize("pressed", ["the grouping", "the plot"])
def test_one_press_after_an_edit_of_the_table(browser, server, pressed):  # noqa: F811
    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    try:
        page = context.new_page()
        page.route("**/api/v1/data/cell_groups*", slow_estimates)
        open_link(page, server)
        page.wait_for_function(DRAWN, arg=COUNT, timeout=60000)
        assert page.evaluate(BARS, COUNT) == RIGHT
        page.evaluate(FILTER, [TABLE, "Endothelial"])
        page.wait_for_function(HELD, arg=GROUPING, timeout=30000)
        assert page.evaluate(BARS, COUNT) == RIGHT, "the edit waits for Update"
        if pressed == "the grouping":
            page.click(f'.tile[data-tile-id="{GROUPING}"] .cgrp-action[data-action="update"]')
        else:
            page.evaluate("async (id) => { const { groupSources } = await import('/static/js/utils/group-host.js'); groupSources().sources.update(id); }", COUNT)
        page.wait_for_function(SAME, arg=[COUNT, EDITED], timeout=30000)
    finally:
        context.close()
