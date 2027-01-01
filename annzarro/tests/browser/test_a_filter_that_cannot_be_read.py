"""A table's saved filter with a condition that cannot be read (a link written by hand, or by a later release) is kept and holds the rows.

Before, the whole filter was taken out, the other conditions with it, and the table and the plots that take its filter showed every cell.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.table_filter import open_filter
from annzarro.tests.browser.test_condition_names import DATA, PL, TA, browser, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_gene_score_plots import _set_subset, _url
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.waits import _wait, expect_stays

DEPTH = {"data": "depth", "origData": "obs_depth_main", "type": "num"}
KIND = {"condition": "=", "data": "kind", "origData": "obs_kind_main", "type": "string", "value": ["B"]}
BAD = {"no value": {**DEPTH, "condition": "<", "value": None}, "a text": {**DEPTH, "condition": "between", "value": "x"}, "a number": {**DEPTH, "condition": ">", "value": 5},
       "nothing in the list": {**DEPTH, "condition": ">", "value": [None]}, "an unknown comparison": {**DEPTH, "condition": "nearly", "value": ["1"]},
       "no condition at all": None, "a group without its list": {"logic": "OR", "criteria": None},
       "a column the table does not have": {"data": "age", "origData": "obs_age_main", "type": "num", "condition": ">", "value": ["1"]}}
GONE = 'The condition on "age" cannot be applied, the table has no such column: choose the condition again.'
AXES = {"z": None, "x": {"type": "obs", "key": "pseudotime", "column": ""}, "y": {"type": "obs", "key": "depth", "column": ""}}
WORDS = 'The condition on "depth" cannot be read: choose the condition again.'
SAYS = {"no condition at all": "A condition of the filter cannot be read: choose the condition again.", "a group without its list": "A condition of the filter cannot be read: choose the condition again.",
        "a column the table does not have": GONE}
AS_SAVED = "(id) => JSON.parse(JSON.stringify(window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria))"
SAVED = "(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria.map((c) => [c.data, c.condition, c.value ?? null])"
HELD = "([id, words]) => (document.querySelector(`#table-container-${id} .az-score-held-note`)?.innerText || '').includes(words)"
PASS = "(id) => { const t = document.querySelector(`#table-container-${id} .dataTables_scrollBody table`); return t && jQuery.fn.dataTable.isDataTable(t) ? jQuery(t).DataTable().rows({ search: 'applied' }).count() : -1; }"
IN_PLOT = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return gd && gd.data ? gd.data.filter((t) => !/Focused/.test(t.name || '')).reduce((n, t) => n + (t.x || []).length, 0) : -1; }"""


def _go(page, served, criteria, shown=(TA, PL)):  # noqa: F811
    columns = [{"type": "obs", "key": key, "column": ""} for key in ("depth", "kind")]
    page.goto(_url(served, list(shown), {TA: {"id": TA, "title": "Cells", "columns": columns, "searchBuilderConfig": {"logic": "AND", "criteria": criteria}},
                                      PL: {"id": PL, "title": "Plot 1", **AXES, "color": {"type": "none", "key": "", "column": ""}, "tableFilter": TA, "removeNonTableEntries": True}}))


def _shows_none(page):  # noqa: F811
    """The words come first; what was drawn before lies under them for a moment, and then nothing."""
    none = f"([table, plot]) => ({PASS})(table) <= 0 && ({IN_PLOT})(plot) <= 0"
    until(page, none, [TA, PL])
    expect_stays(lambda: page.evaluate(none, [TA, PL]), "neither the table nor the plot shows cells for it", page=page)


@pytest.mark.parametrize("bad", list(BAD))
def test_the_filter_is_kept_and_no_cell_is_shown_for_it(page, served, bad):  # noqa: F811
    _go(page, served, [BAD[bad], KIND])
    for _ in range(2):
        until(page, HELD, [TA, SAYS.get(bad, WORDS)])
        until(page, "(id) => /cannot be (read|applied)/.test(document.querySelector(`.tile[data-tile-id=\"${id}\"]`)?.innerText || '')", PL)
        _shows_none(page)
        kept = page.evaluate(AS_SAVED, TA)
        assert kept[0] == BAD[bad], "as it was saved"
        assert [kept[1][key] for key in KIND] == list(KIND.values()) and len(kept) == 2, "the good condition too"
        page.wait_for_function("() => /#view=/.test(location.hash)")
        page.reload()
        page.wait_for_function("() => window.annzarro && window.annzarro.ready")


def test_the_condition_chosen_again_is_applied_with_the_one_beside_it(page, served):  # noqa: F811
    _go(page, served, [BAD["no value"], KIND])
    until(page, HELD, [TA, WORDS])
    box = open_filter(page, TA)
    page.locator(f"{box} select.dtsb-condition").first.select_option(value=">")
    page.locator(f"{box} input.dtsb-value").first.fill("1")
    due = int(((DATA.obs["depth"] > 1) & (DATA.obs["kind"].astype(str) == "B")).sum())
    assert 0 < due < len(DATA.obs)
    until(page, f"([id, n]) => ({PASS})(id) === n", [TA, due])
    assert page.evaluate(SAVED, TA) == [["depth", ">", ["1"]], ["kind", "=", ["B"]]]


@pytest.mark.parametrize("condition, value", [(">", [""]), ("between", ["1", ""]), ("between", ["", "1"]), ("between", ["1", None])])
def test_one_that_is_only_half_typed_is_still_unfinished_when_it_is_opened_again(page, served, condition, value):  # noqa: F811
    half = {**DEPTH, "condition": condition, "value": value}
    _go(page, served, [half, KIND])
    due = int((DATA.obs["kind"].astype(str) == "B").sum())
    for _ in range(2):
        until(page, f"([id, n]) => ({PASS})(id) === n", [TA, due])
        assert "choose the condition again" not in page.inner_text(f"#table-container-{TA}")
        assert page.evaluate(SAVED, TA) == [["depth", condition, [end or "" for end in value]], ["kind", "=", ["B"]]]
        page.wait_for_function("() => /#view=/.test(location.hash)")
        page.reload()
        page.wait_for_function("() => window.annzarro && window.annzarro.ready")


UNDO = f'.tile[data-tile-id="{TA}"] .table-undo'
COLUMNS = "(id) => window.PanelManager.getPanel(id).getConfig().columns.map((c) => c.key)"
PLACED = DATA.obs["pseudotime"].notna() & DATA.obs["depth"].notna()
OF_B = DATA.obs["kind"].astype(str) == "B"


def _remove_column(page, key):  # noqa: F811
    page.evaluate("([id, key]) => { const panel = window.PanelManager.getPanel(id); return panel.removeColumn(panel.getConfig().columns.find((c) => c.key === key)); }", [TA, key])
    _wait(page, lambda: key not in page.evaluate(COLUMNS, TA), "the column is gone")


def test_a_column_the_user_removes_takes_its_condition_along_and_one_undo_brings_both(page, served):  # noqa: F811
    _go(page, served, [{**DEPTH, "condition": ">", "value": ["1"]}, KIND])
    both, one = OF_B & (DATA.obs["depth"] > 1), OF_B
    assert 0 < both.sum() < one.sum()
    shows = lambda keep: (until(page, f"([id, n]) => ({PASS})(id) === n", [TA, int(keep.sum())]), until(page, f"([id, n]) => ({IN_PLOT})(id) === n", [PL, int((keep & PLACED).sum())]))      # noqa: E731
    shows(both)
    _remove_column(page, "depth")
    page.get_by_text("and 1 condition on it. Undo brings them back.").first.wait_for()
    shows(one)
    assert page.evaluate(SAVED, TA) == [["kind", "=", ["B"]]]
    assert "choose the condition again" not in page.inner_text(f"#table-container-{TA}")
    page.locator(UNDO).evaluate("(b) => b.click()")
    shows(both)
    assert page.evaluate(COLUMNS, TA) == ["depth", "kind"]
    assert page.evaluate(SAVED, TA) == [["depth", ">", ["1"]], ["kind", "=", ["B"]]]


def test_a_condition_on_a_column_that_is_gone_stays_when_another_column_is_removed(page, served):  # noqa: F811
    gone = BAD["a column the table does not have"]
    _go(page, served, [gone, KIND])
    until(page, HELD, [TA, GONE])
    for key in ("depth", "kind"):
        _remove_column(page, key)
        until(page, HELD, [TA, GONE])
        _shows_none(page)
        assert page.evaluate(AS_SAVED, TA)[0] == gone
    assert len(page.evaluate(AS_SAVED, TA)) == 1, "the condition on the removed column went with it"


def test_it_is_taken_away_in_the_editor_and_undo_brings_it_back(page, served):  # noqa: F811
    _go(page, served, [BAD["a column the table does not have"], KIND])
    until(page, HELD, [TA, GONE])
    page.locator(f"{open_filter(page, TA)} .dtsb-delete").first.click()
    until(page, f"([id, n]) => ({PASS})(id) === n", [TA, int(OF_B.sum())])
    page.wait_for_selector(f"{UNDO}:not([disabled])", state="attached")
    page.locator(UNDO).evaluate("(b) => b.click()")
    until(page, HELD, [TA, GONE])
    assert page.evaluate(AS_SAVED, TA)[0] == BAD["a column the table does not have"]


BREAK = """() => { const of = jQuery.fn.dataTable.SearchBuilder.prototype, was = of.rebuild;
    window.__mend = () => { of.rebuild = was; }; of.rebuild = () => { throw new Error('for the test'); }; }"""


FILES = """async (id) => { const m = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js'), gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const made = [], url = URL.createObjectURL; URL.createObjectURL = (blob) => { made.push(blob.type); return url.call(URL, blob); };
    try { await m.exportPlot(gd, 'png', {}); const copied = await m.copyPlotToClipboard(gd, {}); return { made, copied: !!copied }; } finally { URL.createObjectURL = url; } }"""
PLOT_SAYS = "([id, words]) => (document.querySelector(`.tile[data-tile-id=\"${id}\"]`)?.innerText || '').includes(words)"


def test_a_table_closed_with_a_filter_it_failed_to_build_gives_the_plot_no_cell(page, served):  # noqa: F811
    _go(page, served, [{**DEPTH, "condition": ">", "value": ["1"]}])
    until(page, f"([id, n]) => ({PASS})(id) === n", [TA, int((DATA.obs["depth"] > 1).sum())])
    page.evaluate(BREAK)
    _remove_column(page, "kind")
    until(page, HELD, [TA, SAYS["no condition at all"]])
    page.evaluate("(id) => window.PanelManager.closePanel(id)", TA)
    _wait(page, lambda: not page.locator(f'.tile[data-tile-id="{TA}"]').count(), "the table is closed")
    until(page, PLOT_SAYS, [PL, "Filter not applied"])
    _shows_none(page)


def test_a_closed_table_that_fails_to_build_its_filter_for_other_cells_is_out_of_date_and_the_plot_says_so(page, served):  # noqa: F811
    """What it knew of the cells before stands, by name; no other cell is drawn, and the plot says which they are."""
    _go(page, served, [{**DEPTH, "condition": ">", "value": ["1"]}])
    passes = DATA.obs["depth"] > 1
    _set_subset(page, True, 300)
    before = f"(id) => {{ const n = ({PASS})(id); return n > 0 && n < 300; }}"
    until(page, before, TA)
    until(page, f"(id) => {{ const n = ({IN_PLOT})(id); return n > 0 && n < 300; }}", PL)
    drawn = page.evaluate(IN_PLOT, PL)
    page.evaluate("(id) => window.PanelManager.closePanel(id)", TA)
    _wait(page, lambda: not page.locator(f'.tile[data-tile-id="{TA}"]').count(), "the table is closed")
    page.evaluate(BREAK)
    _set_subset(page, True, 600)
    until(page, PLOT_SAYS, [PL, "Table filter out of date"])
    assert int(passes.sum()) > drawn
    expect_stays(lambda: page.evaluate(IN_PLOT, PL) == drawn, "the cells it knew, and no other", page=page)
    assert page.evaluate(FILES, PL) == {"made": [], "copied": False}, "Export and Copy make no picture of these cells"
    until(page, "(id) => /Table filter .*out of date/.test(document.querySelector(`.tile[data-tile-id=\"${id}\"] .ps-tag[data-tag=\"export\"]`)?.title || '')", PL)


def test_a_table_closed_from_the_start_that_fails_to_build_its_filter_gives_no_cell_and_the_plot_says_why(page, served):  # noqa: F811
    """There are no rows known of before: an empty plot without a word would read as a filter no cell passes."""
    page.add_init_script("""(() => { const look = () => { const of = window.jQuery?.fn?.dataTable?.SearchBuilder?.prototype;
        if (of) of.rebuild = () => { throw new Error('for the test'); }; else setTimeout(look, 1); }; look(); })()""")
    _go(page, served, [{**DEPTH, "condition": ">", "value": ["1"]}], shown=(PL,))
    until(page, PLOT_SAYS, [PL, "for the test"])
    _shows_none(page)


def test_a_filter_the_table_fails_to_build_for_any_other_reason_holds_the_rows_too(page, served):  # noqa: F811
    """The editor throws, as it does for no filter known; the next build has the filter again."""
    _go(page, served, [{**DEPTH, "condition": ">", "value": ["1"]}])
    due = int((DATA.obs["depth"] > 1).sum())
    until(page, f"([id, n]) => ({PASS})(id) === n", [TA, due])
    kept = page.evaluate(AS_SAVED, TA)
    page.evaluate(BREAK)
    _remove_column(page, "kind")
    until(page, HELD, [TA, SAYS["no condition at all"]])
    until(page, "(id) => /cannot be read/.test(document.querySelector(`.tile[data-tile-id=\"${id}\"]`)?.innerText || '')", PL)
    _shows_none(page)
    assert "undefined" not in page.inner_text(f"#table-container-{TA}")
    assert page.evaluate(AS_SAVED, TA) == kept, "the filter is not lost"
    page.evaluate("() => window.__mend()")
    page.wait_for_selector(f"{UNDO}:not([disabled])", state="attached")
    page.locator(UNDO).evaluate("(b) => b.click()")
    until(page, f"([id, n]) => ({PASS})(id) === n", [TA, due])
    until(page, f"([id, n]) => ({IN_PLOT})(id) === n", [PL, int(((DATA.obs['depth'] > 1) & PLACED).sum())])


def test_clear_takes_a_filter_away_that_the_table_fails_to_build(page, served):  # noqa: F811
    """There is no editor then: Clear is the way out, also in a view opened with it."""
    _go(page, served, [{**DEPTH, "condition": ">", "value": ["1"]}])
    until(page, f"([id, n]) => ({PASS})(id) === n", [TA, int((DATA.obs["depth"] > 1).sum())])
    page.evaluate(BREAK)
    _remove_column(page, "kind")
    until(page, HELD, [TA, SAYS["no condition at all"]])
    page.locator(f'.tile[data-tile-id="{TA}"] .az-filter-line').get_by_text("Clear", exact=True).click()
    until(page, f"([id, n]) => ({PASS})(id) === n", [TA, len(DATA.obs)])
    until(page, f"([id, n]) => ({IN_PLOT})(id) === n", [PL, int(PLACED.sum())])
    assert not page.evaluate("(id) => (window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria || []).length", TA)
