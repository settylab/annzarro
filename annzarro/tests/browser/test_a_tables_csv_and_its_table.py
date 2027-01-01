"""Export CSV belongs to the table that stands: one press, one file; and it is off, with the reason, while there is no table to write.

A table that was closed, refused or not built yet answers no press. The button's reason follows what holds the rows.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import csv

import pytest

from annzarro.tests.browser import test_gene_score_tables as tables
from annzarro.tests.browser.table_filter import open_filter
from annzarro.tests.browser.test_condition_at_rest import CELLS
from annzarro.tests.browser.test_condition_names import DATA, TA, browser, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_other_cells import READY
from annzarro.tests.browser.test_gene_score_plots import SIG, _sig, _url
from annzarro.tests.browser.test_load_anyway_brings_the_table import REFUSED, _press
from annzarro.tests.browser.test_memory_guard import SET_FREE, until
from annzarro.tests.browser.test_table_and_its_readers import ROW
from annzarro.tests.browser.waits import _wait, expect_stays

TG = "gene-table-G"
COLUMN = {TA: {"type": "obs", "key": "depth", "column": ""}, TG: {"type": "var", "key": "tag", "column": ""}}
N = {TA: len(DATA.obs_names), TG: len(DATA.var_names)}
NO_TABLE = "Available when the table is shown"
ROWS = "(id) => { const t = document.querySelector(`#table-container-${id} .dataTables_scrollBody table`); return t && jQuery.fn.dataTable.isDataTable(t) ? jQuery(t).DataTable().rows().count() : 0; }"
FAILED = "() => /CSV export failed/.test(document.body.innerText)"
kinds = pytest.mark.parametrize("tid", [TA, TG], ids=["a cell table", "a gene table"])


def _go(page, served, tid, **more):  # noqa: F811
    page.goto(_url(served, [tid], {tid: {"id": tid, "title": "My table", "columns": [COLUMN[tid]], **more}}), wait_until="commit")


def _stands(page, tid):  # noqa: F811
    until(page, f"([id, n]) => ({ROWS})(id) === n", [tid, N[tid]])
    until(page, READY)


def _file(page, tid, tmp_path, n=None):  # noqa: F811
    """One press gives one file, of every row, and nothing is said to have failed. The file's name."""
    files, took = [], lambda one: files.append(one)
    page.on("download", took)
    page.click(f"#export-csv-{tid}", timeout=5000)
    _wait(page, lambda: bool(files) or page.evaluate(FAILED), "the press has an answer")
    expect_stays(lambda: not page.evaluate(FAILED) and len(files) < 2, "a second answer to the press comes at no event", page=page, seconds=1.5)
    page.remove_listener("download", took)
    assert len(files) == 1, page.inner_text("body")[-300:]
    files[0].save_as(tmp_path / "t.csv")
    assert len((tmp_path / "t.csv").read_text().strip().splitlines()) == (n or N[tid]) + 1
    return files[0].suggested_filename


def _closed_and_opened(page, tid):  # noqa: F811
    page.evaluate("(q) => window.PanelManager.closePanel(q)", tid)
    until(page, "(q) => !document.querySelector(`.tile[data-tile-id=\"${q}\"]`)", tid)
    page.click(f'.panel-closed-btn[data-id="{tid}"]')
    page.wait_for_selector(f"#export-csv-{tid}", state="attached")


@kinds
def test_a_table_closed_and_opened_twice_answers_a_press_once(page, served, tmp_path, tid):  # noqa: F811
    _go(page, served, tid)
    _stands(page, tid)
    for _ in range(2):
        _closed_and_opened(page, tid)
        _stands(page, tid)
        assert _file(page, tid, tmp_path).startswith("My_table_")


@kinds
def test_a_table_without_a_title_gives_its_file(page, served, tmp_path, tid):  # noqa: F811
    _go(page, served, tid)
    _stands(page, tid)
    page.evaluate("(q) => { delete jQuery(`#table-container-${q} .dataTables_scrollBody table`).DataTable().settings()[0]._panelSettings.title; }", tid)
    assert _file(page, tid, tmp_path).startswith("Table_")


@kinds
def test_there_is_no_press_before_the_table_stands(page, served, tmp_path, tid):  # noqa: F811
    _go(page, served, tid)
    _stands(page, tid)
    # the first moment the button takes a press: whatever is pressed then has its answer
    page.evaluate("""(q) => { window.__first = false; let gone = false; new MutationObserver(() => { const b = document.getElementById('export-csv-' + q);
        if (!b) { gone = true; return; } if (!gone) return; if (!window.__off) window.__off = [b.disabled, b.title]; if (!b.disabled && !window.__first) { window.__first = true; b.click(); } })
        .observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled'] }); }""", tid)
    files = []
    page.on("download", lambda one: files.append(one))
    _closed_and_opened(page, tid)
    _stands(page, tid)
    until(page, "() => window.__first")
    print("AT THE FIRST MOMENT", page.evaluate("() => window.__off"))
    _wait(page, lambda: bool(files), "the first press that the button took gave the file")
    expect_stays(lambda: not page.evaluate(FAILED), "nothing is to be said to have failed", page=page)
    assert page.evaluate("() => window.__off") == [True, NO_TABLE]


@kinds
def test_a_table_that_was_refused_has_no_file_and_says_so(page, served, tmp_path, tid):  # noqa: F811
    _go(page, served, tid)
    _stands(page, tid)
    page.evaluate(tables.SET_TABLE_ROWS_LIMIT, 20)
    page.evaluate("(q) => window.PanelManager.getPanel(q).refreshTable()", tid)
    page.wait_for_selector(f"#table-container-{tid} .coverage-placeholder", timeout=30000)
    page.evaluate("(id) => document.dispatchEvent(new CustomEvent('exportTableToCsv', { detail: { id } }))", tid)      # as a script asks
    expect_stays(lambda: not page.evaluate(FAILED), "nothing answers for the table that is gone: " + page.inner_text("body")[-200:], page=page)
    button = page.locator(f"#export-csv-{tid}")
    assert button.is_disabled() and button.get_attribute("title") == NO_TABLE


@kinds
def test_a_table_loaded_anyway_gives_the_file_of_its_rows(page, served, tmp_path, tid):  # noqa: F811
    """Refused for the browser's memory, off; "Load anyway" pressed, on again, and the file holds the rows of the table that came."""
    _go(page, served, tid)
    _stands(page, tid)
    page.evaluate(ROW, 120_000)
    page.evaluate(SET_FREE, 10**5)
    if tid == TA:
        page.evaluate(CELLS, {"n": 600, "seed": 1})
    else:
        page.evaluate("(q) => window.PanelManager.getPanel(q).refreshTable()", tid)
    until(page, REFUSED, tid)
    button = page.locator(f"#export-csv-{tid}")
    assert button.is_disabled() and button.get_attribute("title") == NO_TABLE
    n = 600 if tid == TA else N[tid]
    _press(page, tid, n)
    until(page, "(id) => !document.getElementById('export-csv-' + id).disabled", tid)
    _file(page, tid, tmp_path, n)
    with open(tmp_path / "t.csv", newline="") as fh:
        names = {row[0] for row in list(csv.reader(fh))[1:]}
    shown = page.evaluate("(id) => { const d = jQuery(`#table-container-${id} .dataTables_scrollBody table`).DataTable(); return d.rows().indexes().toArray().map((i) => String(d.cell(i, 0).data())); }", tid)
    assert len(names) == n and names == set(shown)


def test_the_button_says_what_the_table_waits_for(page, served):  # noqa: F811
    """The score came while the filter was typed in: it is ready, and the rows wait for the typing to end."""
    held = []
    page.route("**/data/gene_score*", lambda route: held.append(route) if "estimate_only" not in (route.request.post_data or "") else route.continue_())
    score = {"type": "gene-score", "key": SIG, "column": "mean", "label": "T cell score"}
    page.goto(_url(served, [TA], {TA: {"id": TA, "title": "My table", "columns": [score], "searchBuilderConfig": {"logic": "AND", "criteria": [
        {"condition": ">", "data": "T cell score", "origData": f"gene-score_{SIG}_mean", "type": "num", "value": ["0.4"]}]}}, SIG: _sig(tuple(DATA.var_names[:2]))}), wait_until="commit")
    for _ in range(4000):
        if held:
            break
        page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    until(page, f"(id) => ({ROWS})(id) > 0", TA)
    page.click(f"{open_filter(page, TA)} .az-filter-search input")
    page.keyboard.type("c")
    for route in held:
        route.continue_()
    note = f"#table-container-{TA} .az-score-held-note"
    until(page, "([s, t]) => document.querySelector(s)?.textContent.includes(t)", [note, "Rows appear when you stop editing the filter."])
    button = page.locator(f"#export-csv-{TA}")
    assert button.is_disabled() and button.get_attribute("title") == page.inner_text(note).strip()
    page.keyboard.press("Escape")
    until(page, "(id) => !document.getElementById('export-csv-' + id).disabled", TA)
