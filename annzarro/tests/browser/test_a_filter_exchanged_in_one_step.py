"""A column with a condition removed, or renamed: the table is not drawn without its filter in between, and the plot that takes it never shows a cell too many."""
import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.table_columns import SURFACE
from annzarro.tests.browser.test_condition_names import DATA, PL, TA, browser, page, served  # noqa: F401
from annzarro.tests.browser.test_a_filter_that_cannot_be_read import COLUMNS, DEPTH, IN_PLOT, KIND, PASS, PLACED, SAVED, UNDO, _go, until

OVER = {**DEPTH, "condition": ">", "value": ["1"]}
BOTH = (DATA.obs["depth"] > 1) & (DATA.obs["kind"].astype(str) == "B")
WATCH = """([ta, pl]) => { window.__draws = []; window.__plots = [];
    const t = jQuery(`#table-container-${ta} .dataTables_scrollBody table`), gd = document.querySelector(`.tile[data-tile-id="${pl}"] .js-plotly-plot`);
    t.on('draw.dt', () => window.__draws.push((t.DataTable().searchBuilder.getDetails().criteria || []).filter((c) => c.condition).length));
    gd.on('plotly_afterplot', () => window.__plots.push(gd.data.filter((d) => !/Focused/.test(d.name || '')).reduce((n, d) => n + (d.x || []).length, 0))); }"""


def _shows(page, keep):  # noqa: F811
    until(page, f"([id, n]) => ({PASS})(id) === n", [TA, int(keep.sum())])
    until(page, f"([id, n]) => ({IN_PLOT})(id) === n", [PL, int((keep & PLACED).sum())])


@pytest.mark.parametrize("act", ["remove", "rename"])
def test_the_table_is_never_drawn_without_its_filter_and_one_undo_takes_the_act_back(page, served, act):  # noqa: F811
    _go(page, served, [OVER, KIND])
    _shows(page, BOTH)
    before = page.evaluate(SAVED, TA)
    page.evaluate(WATCH, [TA, PL])
    page.locator(f"#table-container-{TA} .dataTables_scrollHead th", has_text="kind").first.locator(".az-col-more").click()
    page.click(f"[data-popover='column-menu'] [data-op='{act}']")
    if act == "rename":
        field = page.locator(f"{SURFACE} .az-card__rename-input")
        field.fill("sort of cell")
        field.press("Enter")
        waits._wait(page, lambda: page.evaluate(SAVED, TA) == [before[0], ["sort of cell", "=", ["B"]]], "the condition has the new name")
        due = BOTH
    else:
        waits._wait(page, lambda: page.evaluate(COLUMNS, TA) == ["depth"], "the column is gone")
        due = DATA.obs["depth"] > 1
    _shows(page, due)
    most = int((due & PLACED).sum())
    waits.expect_stays(lambda: page.evaluate("() => window.__plots.every((n) => n <= %d)" % most), "the plot never had a cell too many", page=page)
    draws = page.evaluate("() => window.__draws")
    assert draws and 0 not in draws, "drawn, and at no time without a filter"
    page.wait_for_selector(f"{UNDO}:not([disabled])", state="attached")
    page.locator(UNDO).evaluate("(b) => b.click()")
    waits._wait(page, lambda: page.evaluate(SAVED, TA) == before and page.evaluate(COLUMNS, TA) == ["depth", "kind"], "one Undo brings column, name and condition back")
    _shows(page, BOTH)
