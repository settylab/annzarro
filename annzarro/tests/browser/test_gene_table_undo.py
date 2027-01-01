"""The Gene Table has the same Undo as the Cell Table and the panels of 0.8.0 (table-utilities/table-undo.js).

Every change of its saved settings is one step: the filter, the rows per page, the search, the columns, and the Score methods ▾
it is a source of. Undo gives the settings before back and builds the table from them; the methods' readers follow.

1.  The button is disabled at the start; a Score methods change and a filter change are steps; two undos return to the start.
2.  The rows per page is a step, and an undo returns the select to its default.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_gene_table_source import (  # noqa: E402,F401
    G, TAB, _filter, _open_table_link, _wait_coloured, mean_below, page, served, until)
from annzarro.tests.browser.waits import expect_stays

UNDO = f"{G} .table-undo"
METHODS = f"{G} [data-methods]"
POP = "[data-popover='methods']"


#: in each frame the number of rows a table shows, unless it holds them
ROWS_SHOWN = """(id) => { window.__shown = []; const look = () => { const box = document.getElementById('table-container-' + id);
    if (box && !box.classList.contains('az-score-held') && !box.querySelector('.az-score-held')) window.__shown.push(PanelManager.getPanel(id).getConfig().currentEntries.length);
    requestAnimationFrame(look); }; look(); }"""
#: closes the table in the first frame in which its settings are the ones before
CLOSE_AT_ONCE = """(id) => { const look = () => { if (PanelManager.getPanel(id).getConfig().scoreOptions) requestAnimationFrame(look);
    else document.querySelector(`.tile[data-tile-id="${id}"] .tile-close`).click(); }; look(); }"""
#: looks at the CSV button in every frame, also where the tile or the button is away for one (`gone`): `heldAndOn`: on over held rows, `off`: off at
#: all; `clear`: takes the filter off in the first frame in which the rows are held
CSV_WATCH = """([id, clear]) => { window.__csv = { frames: 0, gone: 0, held: 0, heldAndOn: 0, off: 0, cleared: false }; const seen = window.__csv; const look = () => { requestAnimationFrame(look); seen.frames++;
    const tile = document.querySelector(`.tile[data-tile-id="${id}"]`), b = document.getElementById('export-csv-' + id); if (!tile || !b) { seen.gone++; return; }
    const held = !!tile.querySelector('.az-score-held'), off = b.disabled; seen.held += held; seen.heldAndOn += held && !off; seen.off += off;
    const button = held && clear && !seen.cleared && tile.querySelector('.az-filter-line__clear'); if (button) { seen.cleared = true; button.click(); } }; look(); }"""
CSV_ON = """(id) => { const b = document.getElementById('export-csv-' + id); return !b.disabled && !b.title && !document.querySelector(`.tile[data-tile-id="${id}"] .az-score-held`); }"""
BUILT = "async () => (await import('/static/js/utils/table-resolver.js')).TableResolver.buildsStarted"
MAY_BE_SAVED = "async () => !(await import('/static/js/utils/load-scope.js')).notFinal(document.querySelector('.tile[data-tile-id=\"gene-plot-G\"] .js-plotly-plot'))"
DRAWN = """() => (document.querySelector('.tile[data-tile-id="gene-plot-G"] .js-plotly-plot')?.data || []).filter((t) => !/Focused/.test(t.name || '')).reduce((n, t) => n + (t.x || []).length, 0)"""


def _enabled(page, title):
    until(page, "([s, t]) => { const b = document.querySelector(s); return !!b && !b.disabled && b.title === t; }", [UNDO, title])


def _empty(page):
    until(page, "(s) => { const b = document.querySelector(s); return !!b && b.disabled && b.title === 'Nothing to undo'; }", UNDO)


def _rows(page):
    """The genes the open table passes now."""
    return page.evaluate("""async (id) => { const { DataManager } = await import('/static/js/data-manager.js');
        const g = DataManager.getGenes(); return PanelManager.getPanel(id).getConfig().currentEntries.map(i => g[i]); }""", TAB)


def _config(page):
    return page.evaluate("(id) => { const c = PanelManager.getPanel(id).getConfig(); return { scoreOptions: c.scoreOptions || null, pageLength: c.pageLength || null }; }", TAB)


def test_the_gene_table_has_undo_for_its_score_methods_and_its_filter_and_two_undos_return_to_the_start(page, served):
    _open_table_link(page, served)
    _wait_coloured(page)
    page.wait_for_selector(UNDO)
    assert page.inner_text(UNDO) == "Undo" and page.is_disabled(UNDO)
    start_rows = _rows(page)
    # Score methods ▾: one parameter changed is one step (its pop-over is outside the tile)
    page.click(METHODS)
    page.wait_for_selector(POP, state="visible")
    page.fill(f"#gsig-methods-clip-{TAB}", "3")
    page.press(f"#gsig-methods-clip-{TAB}", "Enter")
    page.keyboard.press("Escape")
    _enabled(page, "Undo: change the score methods")
    assert _config(page)["scoreOptions"] is not None
    # the filter
    _filter(page, 3)
    _enabled(page, "Undo: change the filter")
    assert len(_rows(page)) == 3
    page.click(UNDO)
    until(page, "(id) => PanelManager.getPanel(id).getConfig().currentEntries.length === %d" % len(start_rows), TAB)
    _enabled(page, "Undo: change the score methods")
    assert _config(page)["scoreOptions"] is not None, "the methods stay while only the filter is undone"
    page.evaluate(ROWS_SHOWN, TAB)
    page.click(UNDO)
    until(page, "(id) => !PanelManager.getPanel(id).getConfig().scoreOptions", TAB)
    until(page, "(id) => PanelManager.getPanel(id).getConfig().currentEntries.length === %d" % len(start_rows), TAB)
    assert _rows(page) == start_rows
    assert set(page.evaluate("() => window.__shown")) == {len(start_rows)}, "until the filter's column is read again the table holds its rows"
    _empty(page)


def test_the_rows_per_page_is_a_step_and_undo_returns_the_select(page, served):
    _open_table_link(page, served)
    _wait_coloured(page)
    page.wait_for_selector(UNDO)
    page.select_option(f"#table-container-{TAB} .dataTables_length select", "50")
    _enabled(page, "Undo: change the rows per page")
    assert _config(page)["pageLength"] == 50
    page.click(UNDO)
    until(page, "(id) => !PanelManager.getPanel(id).getConfig().pageLength", TAB)
    assert page.input_value(f"#table-container-{TAB} .dataTables_length select") == "25"
    _empty(page)


@pytest.mark.parametrize("change", ["an undo", "another condition"])
def test_a_table_closed_at_once_after_a_change_filters_its_plot_and_is_not_built_over_and_over(page, served, change):
    page.set_viewport_size({"width": 1500, "height": 2600})
    mean = {"type": "var", "key": "mean", "column": ""}
    _open_table_link(page, served, plots={"gene-plot-G": {"id": "gene-plot-G", "title": "Genes", "x": mean, "y": mean, "color": {"type": "none"}, "tableFilter": TAB, "removeNonTableEntries": True}},
                     also=["gene-plot-G"])
    _wait_coloured(page)
    until(page, f"() => ({DRAWN})() === 5")
    page.click(METHODS)
    page.fill(f"#gsig-methods-clip-{TAB}", "3")
    page.press(f"#gsig-methods-clip-{TAB}", "Enter")
    page.keyboard.press("Escape")
    _enabled(page, "Undo: change the score methods")
    if change == "an undo":
        page.evaluate(CLOSE_AT_ONCE, TAB)
        page.click(UNDO)
    else:
        page.evaluate("""([box, sb, id]) => { const dt = $(box + ' .dataTables_scrollBody table').DataTable(); dt.searchBuilder.rebuild(sb); dt.draw();
            document.querySelector(`.tile[data-tile-id="${id}"] .tile-close`).click(); }""", [G, mean_below(3), TAB])
    page.wait_for_selector(f'.panel-closed-btn[data-id="{TAB}"]')
    until(page, MAY_BE_SAVED)
    until(page, f"() => ({DRAWN})() === {5 if change == 'an undo' else 3}")
    built = page.evaluate(BUILT)
    assert built <= 1, "for the closed table once"
    expect_stays(lambda: page.evaluate(BUILT) == built and page.evaluate(MAY_BE_SAVED), "a further build would come by itself", page=page, seconds=1.5)


def csv_rows(page, table, path):
    """The rows of the file that the button gives."""
    with page.expect_download() as got:
        page.click(f"#export-csv-{table}")
    got.value.save_as(path)
    return len(path.read_text(encoding="utf-8").strip().splitlines()) - 1


def the_button_was(page, way):
    """Never on over held rows; off for nothing never."""
    frames = page.evaluate("() => window.__csv.frames")
    until(page, "(n) => window.__csv.frames > n + 1", frames)          # it still looks
    seen = page.evaluate("() => window.__csv")
    assert seen["heldAndOn"] == 0, seen
    assert (seen["off"] == 0) if way == "a sort without a filter" else seen["held"] > 0, seen
    assert seen["cleared"] == (way == "the filter taken off while they are held"), seen


WAYS = ["an undo", "the filter taken off while they are held", "a sort without a filter"]


@pytest.mark.parametrize("way", WAYS)
def test_the_csv_is_off_while_the_rows_are_held_and_comes_on_again(page, served, way, tmp_path):
    _open_table_link(page, served)
    _wait_coloured(page)
    if way == "a sort without a filter":
        page.click(f"{G} .az-filter-line__clear")
        until(page, "(g) => { const dt = $(g + ' .dataTables_scrollBody table').DataTable(); return dt.rows({ search: 'applied' }).count() === dt.rows().count(); }", G)
    until(page, CSV_ON, TAB)
    every = page.evaluate("(g) => $(g + ' .dataTables_scrollBody table').DataTable().rows().count()", G)
    assert every > 5
    if way == "a sort without a filter":
        page.evaluate(CSV_WATCH, [TAB, False])
        for _ in range(2):
            before = page.evaluate("(g) => JSON.stringify($(g + ' .dataTables_scrollBody table').DataTable().order())", G)
            page.locator(f"{G} .dataTables_scrollHead th").nth(1).click(position={"x": 20, "y": 14})
            until(page, "([g, was]) => JSON.stringify($(g + ' .dataTables_scrollBody table').DataTable().order()) !== was", [G, before])
    else:
        page.click(METHODS)
        page.fill(f"#gsig-methods-clip-{TAB}", "3")
        page.press(f"#gsig-methods-clip-{TAB}", "Enter")
        page.keyboard.press("Escape")
        _enabled(page, "Undo: change the score methods")
        until(page, CSV_ON, TAB)
        page.evaluate(CSV_WATCH, [TAB, way.startswith("the filter")])
        page.click(UNDO)
        until(page, "(id) => !PanelManager.getPanel(id).getConfig().scoreOptions", TAB)
        until(page, "() => window.__csv.held > 0")
    until(page, CSV_ON, TAB)
    due = 5 if way == "an undo" else every
    until(page, "([g, n]) => $(g + ' .dataTables_scrollBody table').DataTable().rows({ search: 'applied' }).count() === n", [G, due])
    until(page, CSV_ON, TAB)
    until(page, "async (id) => !(await import('/static/js/utils/load-scope.js')).notFinal(document.getElementById('table-container-' + id))", TAB)      # new values: it says so, and gives no file
    assert csv_rows(page, TAB, tmp_path / "t.csv") == due
    the_button_was(page, way)
