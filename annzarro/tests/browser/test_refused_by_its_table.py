"""A plot colored by a grouping of a table that gives no cells says what the table says: its rows are of other cells, it was not loaded, a condition
of its filter is to be chosen again. No word of size: the grouping was not too large, it was not computed.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import copy

import pytest

from annzarro.tests.browser.test_a_grouping_by_a_table_asks_by_its_rows_of_now import PLOTS, TABLE, TALL, _panels, grouped  # noqa: F401 (a fixture)
from annzarro.tests.browser.test_condition_at_rest import CELLS
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import _url
from annzarro.tests.browser.test_memory_guard import SET_FREE, until
from annzarro.tests.browser.test_table_and_its_readers import ROW
from annzarro.tests.browser.test_table_values_and_their_rows import CANCEL
from annzarro.tests.browser.waits import _wait

PLOT = PLOTS[0]
SAID = """(id) => { const t = document.querySelector(`.tile[data-tile-id="${id}"]`);
    return [...(t ? t.querySelectorAll('.ps-tag, .coverage-placeholder, [data-coverage-for]') : [])].map((e) => `${e.title || ''} ${e.textContent}`).join(' ').replace(/\\s+/g, ' '); }"""
#: what the table is, and the whole of what the plot then says after "'Grouping 1' was not computed."
WHY = {"its change of cells was canceled": "The table shows the cells chosen before. At the table, press \"Loading canceled\", then Load, or choose the cells again.",
       "it was not loaded for want of memory": "At the table, press Load anyway or Half the cells.",
       "a condition of its filter is to be chosen again": '"cell_type > 3" cannot be used on a column of words: choose the condition again.'}


@pytest.mark.parametrize("why", WHY)
def test_a_grouping_refused_by_its_table_says_the_tables_own_reason(page, grouped, why):  # noqa: F811
    panels, held, hold = copy.deepcopy(_panels()), [], []
    if "condition" in why:
        panels[TABLE]["searchBuilderConfig"]["criteria"][0].update(condition=">", type="num", value=["3"])         # on a column of words
    page.set_viewport_size(TALL)
    page.goto(_url(grouped, [TABLE, PLOT], panels))
    if "condition" not in why:
        _wait(page, lambda: page.evaluate("(id) => (document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)?.data || []).some((t) => /^in /.test(t.name))", PLOT),
              "the case: the plot shows the table's groups", timeout=60)
    if "canceled" in why:
        page.route("**/data/obs?**", lambda route: held.append(route) if hold else route.continue_())
        hold.append(True)
        page.evaluate(CELLS, {"n": 600, "seed": 0, "where": []})
        _wait(page, lambda: held, "the case: the table's rows of these cells are on their way")
        page.evaluate(CANCEL, TABLE)
        hold.clear()
        for route in held:
            route.continue_()
    if "memory" in why:
        page.evaluate(ROW, 120_000)
        page.evaluate(SET_FREE, 10**8)
        page.click("#refresh-dataset")
    until(page, f"([id, words]) => ({SAID})(id).includes(words) && ({SAID})(id).includes('Grouping refused')", [PLOT, "'Grouping 1' was not computed." + WHY[why]])
    said = page.evaluate(SAID, PLOT)
    assert "too large" not in said, said
