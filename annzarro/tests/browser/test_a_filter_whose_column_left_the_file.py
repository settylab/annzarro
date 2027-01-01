"""A column a table filters by is no longer in the dataset's file when the user presses Refresh: the rows are held with the reason; the table does not wait for
the column for good, and does not show every row."""
import anndata as ad
import pytest

from annzarro.tests.browser.test_a_tables_cells_after_a_file_written_anew import FILTER, POINTS, ROWS, TABLE, _plots, _write
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401
from annzarro.tests.browser.test_gene_score_plots import _url
from annzarro.tests.browser.test_refresh_reads_the_file_again import grouped  # noqa: F401
from annzarro.tests.browser.waits import _wait, expect_stays

GONE = {"condition": "=", "data": "condition", "origData": "obs_condition_main", "type": "string"}
STATE = """(id) => { const box = document.getElementById(`table-container-${id}`), t = box?.querySelector('.dataTables_scrollBody table');
    if (!t || !jQuery.fn.dataTable.isDataTable(t)) return null;
    return { passing: jQuery(t).DataTable().rows({ search: 'applied' }).count(), held: box.classList.contains('az-score-held'), note: box.querySelector('.az-score-held-note')?.innerText || '',
        seen: [...t.querySelectorAll('tbody tr')].filter((row) => row.offsetParent && row.cells.length > 1).length,
        saved: (window.PanelManager.getPanel(id).getConfig().searchBuilderConfig?.criteria || []).map((c) => [c.origData ?? null, c.condition ?? null, c.value ?? null]) }; }"""


@pytest.mark.parametrize("read", [True, False], ids=["its values were there", "its values were on their way"])
def test_the_rows_are_held_and_the_filter_is_kept(page, grouped, read):  # noqa: F811
    root, store = grouped
    whole = ad.read_zarr(store)
    value = str(whole.obs["condition"].astype(str).iloc[0])
    both = {**FILTER, "criteria": [*FILTER["criteria"], {**GONE, "value": [value]}]}
    plots, panels = _plots("a filter")
    panels[TABLE] = {**panels[TABLE], "columns": [*panels[TABLE]["columns"], {"type": "obs", "key": "condition", "column": ""}], "searchBuilderConfig": both}
    due = int(((whole.obs["cell_type"].astype(str) == "B cell") & (whole.obs["condition"].astype(str) == value)).sum())
    held, hold = [], [not read]
    page.route(ROWS, lambda route: held.append(route) if hold and hold[0] and "condition" in route.request.url else route.continue_())
    page.goto(_url((root, store), [TABLE, *plots], panels))
    state = lambda: page.evaluate(STATE, TABLE)      # noqa: E731
    if read:
        _wait(page, lambda: state() and state()["passing"] == due and not state()["held"], "the case: the table is filtered by both", timeout=60)
    else:
        _wait(page, lambda: state() and state()["held"] and held, "the case: the rows wait for the column", timeout=60)
    saved = state()["saved"]
    less = whole.copy()
    del less.obs["condition"]
    try:
        _write(less, store)
        page.click("#refresh-dataset")
        hold.clear()
        for route in held:
            route.continue_()
        _wait(page, lambda: state() and state()["held"] and state()["note"] and "Rows appear when" not in state()["note"], "the table says why it has no rows, and no longer waits", timeout=60)
        print("GONE", read, state())
        expect_stays(lambda: state() and not state()["seen"] and not page.evaluate(POINTS, plots[0]), "neither table nor plot shows a cell", page=page, seconds=3)
        assert state()["saved"] == saved, "the filter is as it was"
    except AssertionError:
        print("GONE", read, state(), len(page.evaluate(POINTS, plots[0])))
        raise
    finally:
        _write(whole, store)
