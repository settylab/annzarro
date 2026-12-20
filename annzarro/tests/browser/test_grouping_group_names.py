"""A group can be renamed in the grid, and given a colour in the same place (operator decision 38).

An override is `groupOverrides: [{name, label?, color?}]`, keyed by the group's GENERATED name (its level labels joined by the
separator). The label is what every panel that shows the grouping calls the group; no request goes out for it.

1.  Renaming from the grid (double-click, ✎ or F2) changes the grid, the Cell Plot legend and the Cell-Gene axis with no
    request; Undo restores it.
2.  The ways out: Enter or ✓ saves; Escape or ✕ cancels; a click elsewhere saves; Tab saves and edits the next group; Reset.
3.  The colour beside the field is the group's own colour in the grid and the Cell Plot legend; Undo restores. (The Cell-Gene
    strips draw each FACTOR's level colours, so a group's own colour is not on them; a level's colour is, test 5.)
4.  An override no group matches goes inactive, is listed at the bottom with Drop, applies again when a group of that name is
    back, and Drop removes it.
5.  A level's colour beside its name editor in a factor's levels pop-over; the Cell-Gene strip shows it.
6.  A label another group already has is qualified.
7.  Renaming an inner group is display only: an outer grouping built on it keeps its override active and shows the label.
8.  A renamed group's label is in a Cell Table's group column and in both CSV exports (Export CSV, Export cells).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import csv
import io
import pathlib

import pytest

from annzarro.tests.browser.test_group_move_cap import MENU, _row_menu
from annzarro.tests.browser.figure_reads import DATA_OF, YTICKS_OF
from annzarro.tests.browser.test_cell_group_plots import by
from annzarro.tests.browser.test_cell_gene_panel import GENES, P as GP, S1, TP as GT, _plot as _gene_plot, _sig  # noqa: E402
from annzarro.tests.browser.test_grouping_palettes import (  # noqa: E402,F401
    A, C, CELL_TYPE, GA, LEVELS, P, TWO, _computes, _config, _grid, _open, _plot, _plot_colours, _rgb, _strip_colours, _undo_size,
    _wait_plot, EDIT, TYPES, page, playwright, served)
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import _grouping  # noqa: E402

B = "B cell"
ROW = f"{A} .cgg-row:has(.cgg-name:text-is('{B}'))"
EDITOR = f"{A} .cgg-edit"
FIELD = f"{EDITOR} input.cgg-edit__name"
INACTIVE = f"{A} .cgg__inactive"


def _configs(**grouping):
    return {P: _plot(color=by(GA)),
            GA: _grouping(partitionings=[CELL_TYPE], **grouping),
            GP: _gene_plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}]),
            S1: _sig(S1, "Markers", GENES[:4])}


def _open_all(page, served, **grouping):
    _open(page, served, _configs(**grouping), (P, GA, GP, S1))
    _wait_plot(page, TYPES)
    until(page, f"() => document.querySelector('{GT} .cgene-panel').dataset.state === 'ready'", timeout=60)


def _axis_labels(page):
    return page.evaluate("(f) => (" + YTICKS_OF + ")(document.querySelector(f))", f"{GT} .cgene-plot")


def _legend_names(page):
    return [name for name in _plot_colours(page)]


def _grid_in(page, tile):
    """The group grid of a tile as {name: swatch colour}."""
    until(page, "(s) => document.querySelectorAll(s + ' .cgg-row .cgg-swatch').length > 0", tile)
    return dict(page.evaluate("""(s) => [...document.querySelectorAll(s + ' .cgg-row')].map((r) => [r.querySelector('.cgg-name').textContent,
        r.querySelector('.cgg-swatch').style.backgroundColor])""", tile))


def _names(page):
    return list(_grid(page))


#: a field that takes a redraw for a click elsewhere closes 350 ms after it
PAST_CLICK_AWAY = "a field that closes by itself does so 350 ms after the redraw: no event says that it stays"


def _redraw(page):
    """Draw the list again with nothing pressed or focused: another group takes a colour."""
    other = f"{A} .cgg-row:has(.cgg-name:text-is('T cell'))"
    page.eval_on_selector(other, """(row) => { window.rowBefore = row; const i = row.querySelector('.cgg-swatch-input');
        i.value = '#123456'; i.dispatchEvent(new Event('change', { bubbles: true })); }""")
    until(page, "() => !window.rowBefore.isConnected")


def _gone(page, selector):
    until(page, "(s) => !document.querySelector(s)", selector)


def test_a_group_renamed_in_the_grid_is_renamed_in_every_panel_with_no_request_and_undo_restores_it(page, served):
    _open_all(page, served)
    asked = len(_computes(page))
    before = _undo_size(page)
    page.dblclick(f"{ROW} .cgg-name")
    page.wait_for_selector(FIELD)
    page.fill(FIELD, "B lymphocytes")
    page.keyboard.press("Enter")
    _gone(page, f"{A} .cgg-edit")
    _wait_plot(page, ["B lymphocytes"])
    assert "B lymphocytes" in _names(page) and B not in _names(page)
    assert "B lymphocytes" in _legend_names(page), "the Cell Plot legend"
    until(page, "(s) => { const t = (" + YTICKS_OF + ")(document.querySelector(s + ' .cgene-plot')); return !!t && t.includes('B lymphocytes'); }", GT)
    assert _config(page)["groupOverrides"] == [{"name": B, "label": "B lymphocytes", "key": ["c:B cell"]}], "keyed by the generated name, with the key of its group (0.8.2)"
    assert _undo_size(page) == before + 1
    waits.expect_stays(lambda: len(_computes(page)) == asked, "a name is a label: past the live delay a request would have gone", page=page, seconds=1.0)
    page.click(f"{A} .cgrp-undo")
    _wait_plot(page, [B])
    assert B in _names(page) and "groupOverrides" not in _config(page)
    until(page, "(s) => { const t = (" + YTICKS_OF + ")(document.querySelector(s + ' .cgene-plot')); return !!t && t.includes('B cell'); }", GT)


def test_the_ways_out_of_a_group_name_editor(page, served):
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE])}, (GA,))
    _grid(page)
    # ✎ opens it, Escape cancels
    page.hover(ROW)
    page.click(f"{ROW} .cgg-rename")
    page.wait_for_selector(FIELD)
    page.fill(FIELD, "never")
    page.keyboard.press("Escape")
    _gone(page, f"{A} .cgg-edit")
    assert B in _names(page) and "groupOverrides" not in _config(page)
    # F2 on the row opens it, ✕ cancels, ✓ saves
    page.focus(ROW)
    page.keyboard.press("F2")
    page.wait_for_selector(FIELD)
    page.fill(FIELD, "never")
    page.click(f"{EDITOR} .cgg-edit__cancel")
    _gone(page, f"{A} .cgg-edit")
    assert "groupOverrides" not in _config(page)
    page.dblclick(f"{ROW} .cgg-name")
    page.fill(FIELD, "by button")
    page.click(f"{EDITOR} .cgg-edit__ok")
    _gone(page, f"{A} .cgg-edit")
    assert _config(page)["groupOverrides"] == [{"name": B, "label": "by button", "key": ["c:B cell"]}]
    # a click elsewhere saves
    row = f"{A} .cgg-row:has(.cgg-name:text-is('by button'))"
    page.dblclick(f"{row} .cgg-name")
    page.fill(FIELD, "by click")
    page.click(f"{A} .cgrp-status")
    _gone(page, f"{A} .cgg-edit")
    assert _config(page)["groupOverrides"] == [{"name": B, "label": "by click", "key": ["c:B cell"]}]
    # Reset (the name and the colour go)
    row = f"{A} .cgg-row:has(.cgg-name:text-is('by click'))"
    page.hover(row)
    page.click(f"{row} .cgg-reset")
    page.wait_for_selector(f"{A} .cgg-row:has(.cgg-name:text-is('by click'))", state="detached")
    assert "groupOverrides" not in _config(page) and B in _names(page)


def test_tab_saves_and_edits_the_next_group(page, served):
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE])}, (GA,))
    names = _names(page)
    page.dblclick(f"{ROW} .cgg-name")
    page.fill(FIELD, "first")
    page.keyboard.press("Tab")
    until(page, "() => !!document.querySelector('.cgg-edit') && document.activeElement.matches('input.cgg-edit__name')")
    assert page.input_value(FIELD) == names[1], "the next group's name"
    page.fill(FIELD, "second")
    page.keyboard.press("Tab")
    until(page, "() => (window.PanelManager.getPanel('cell-grouping-A').getConfig().groupOverrides || []).length === 2")
    assert [o["label"] for o in _config(page)["groupOverrides"]] == ["first", "second"]


def test_the_colour_beside_the_field_is_the_groups_colour_everywhere_and_undo_restores_it(page, served):
    _open_all(page, served)
    before_colours = _rgb(page, [_plot_colours(page)[B]])
    before = _undo_size(page)
    page.dblclick(f"{ROW} .cgg-name")
    page.wait_for_selector(FIELD)
    assert page.get_attribute(f"{EDITOR} input.cgg-edit__color", "aria-label") == "Color of this group"
    assert page.get_attribute(f"{EDITOR} input.cgg-edit__color", "tabindex") is None, "keyboard-reachable"
    page.fill(f"{EDITOR} input.cgg-edit__color", "#fedcba")
    until(page, "([s]) => { const data = (" + DATA_OF + ")(s + ' .js-plotly-plot'); return !!data && data.some(d => d.name === 'B cell' && !!d.marker && d.marker.color === '#fedcba'); }", [C])
    assert _rgb(page, [_grid(page)[B]]) == _rgb(page, ["#fedcba"]), "the grid"
    assert _config(page)["groupOverrides"] == [{"name": B, "color": "#fedcba", "key": ["c:B cell"]}]
    waits.expect_stays(lambda: page.locator(FIELD).count() == 1, PAST_CLICK_AWAY, page=page, seconds=1.0)      # it stays open while a colour is chosen
    assert page.evaluate("() => document.activeElement.className") == "cgg-edit__color", "the focus stays on the colour"
    page.keyboard.press("Escape")
    assert _undo_size(page) == before + 1
    page.click(f"{A} .cgrp-undo")
    until(page, "(s) => !(window.PanelManager.getPanel('cell-grouping-A').getConfig().groupOverrides)")
    until(page, "([s, c]) => { const data = (" + DATA_OF + ")(s + ' .js-plotly-plot'); return !!data && !data.some(d => d.marker && d.marker.color === '#fedcba'); }", [C, before_colours])


@pytest.mark.parametrize("engine", ["chromium", "webkit"])
@pytest.mark.parametrize("what", ["name", "position"])
def test_a_redraw_of_the_list_leaves_an_open_field_as_it_is(served, engine, what):
    """The field stays open, with what was typed, the focus and the caret, and Enter saves it; a click elsewhere still leaves it."""
    with playwright.sync_playwright() as p:
        try:
            browser = getattr(p, engine).launch()
        except Exception as exc:                     # pragma: no cover - the engine is not installed here
            pytest.skip(f"{engine} is not installed: {exc}")
        try:
            page = browser.new_page(viewport={"width": 1700, "height": 1300})
            page.calls = []
            _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE])}, (GA,))
            names = _names(page)
            field, typed = (FIELD, "B ne") if what == "name" else (f"{A} .cgg-edit__position", str(len(names)))
            if what == "name":
                page.dblclick(f"{ROW} .cgg-name")
            else:
                _row_menu(page, B)
                page.click(f"{MENU} [role=menuitem]:has-text('Move to position')")
            page.wait_for_selector(field)
            until(page, "(s) => document.activeElement === document.querySelector(s)", field)
            page.fill(field, typed)
            page.evaluate("() => document.activeElement.setSelectionRange(0, 1)" if what == "position" else "() => document.activeElement.setSelectionRange(2, 2)")
            _redraw(page)
            waits.expect_stays(lambda: page.locator(field).count() == 1, PAST_CLICK_AWAY, page=page, seconds=1.0)
            state = page.evaluate("(s) => { const i = document.querySelector(s); return [i === document.activeElement, i.value, i.selectionStart, i.selectionEnd]; }", field)
            assert state == [True, typed, *((2, 2) if what == "name" else (0, 1))]
            if what == "name":
                page.keyboard.type("o")
                page.keyboard.press("Enter")
                _gone(page, EDITOR)
                assert {"name": B, "label": "B one", "key": ["c:B cell"]} in _config(page)["groupOverrides"]
                page.dblclick(f"{A} .cgg-row:has(.cgg-name:text-is('B one')) .cgg-name")
                page.fill(FIELD, "B two")
                _redraw(page)
                page.click(f"{A} .cgrp-status")
                _gone(page, EDITOR)
                assert {"name": B, "label": "B two", "key": ["c:B cell"]} in _config(page)["groupOverrides"]
            else:
                page.keyboard.press("Enter")
                _gone(page, EDITOR)
                assert _names(page)[int(typed) - 1] == B, "moved to the place typed"
        finally:
            browser.close()


def test_an_override_no_group_matches_is_kept_listed_at_the_bottom_reapplies_and_is_dropped(page, served):
    overrides = [{"name": B, "label": "B lymphocytes", "color": "#fedcba"}, {"name": "Gone", "color": "#010203"}]
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE], groupOverrides=overrides)}, (GA,))
    until(page, "() => !!document.querySelector('.cgg__inactive:not([hidden])')")
    assert page.locator(f"{INACTIVE} .cgg-inactive-row").count() == 1
    assert page.inner_text(f"{INACTIVE} .cgg-inactive-name") == "Gone"
    assert "B lymphocytes" in _names(page)
    # rename the level: the generated name moves, the group's override goes inactive and is kept
    page.click(EDIT)
    page.wait_for_selector(LEVELS)
    page.click(f"{LEVELS} .cgrp-level[data-id='c:B cell'] .cgrp-level__rename")
    page.fill(f"{LEVELS} input.cgrp-level__name", "B renamed")
    page.keyboard.press("Enter")
    until(page, "() => !document.querySelector('.cgrp-level--editing')")
    until(page, "() => document.querySelectorAll('.cgg-inactive-row').length === 2")
    names = page.eval_on_selector_all(f"{INACTIVE} .cgg-inactive-name", "els => els.map(e => e.textContent)")
    assert "B cell → B lymphocytes" in names and "Gone" in names
    assert len(_config(page)["groupOverrides"]) == 2, "kept, not dropped"
    assert "B renamed" in _names(page)
    # the level back: the override applies again
    page.click(f"{LEVELS} .cgrp-level[data-id='c:B cell'] .cgrp-level__rename")
    page.fill(f"{LEVELS} input.cgrp-level__name", "B cell")
    page.keyboard.press("Enter")
    until(page, "() => document.querySelectorAll('.cgg-inactive-row').length === 1")
    assert "B lymphocytes" in _names(page)
    # Drop removes one; Drop all inactive appears for several
    page.click(f"{INACTIVE} .cgg-drop")
    until(page, "() => !document.querySelector('.cgg__inactive:not([hidden])')")
    assert _config(page)["groupOverrides"] == [{"name": B, "label": "B lymphocytes", "color": "#fedcba"}]


def test_drop_all_empty_groups_removes_the_settings_no_group_has_and_nothing_else(page, served):
    overrides = [{"name": B, "label": "Bs"}, {"name": "Gone1", "color": "#010203"}, {"name": "Gone2", "label": "x"}]
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE], groupOverrides=overrides)}, (GA,))
    until(page, "() => document.querySelectorAll('.cgg-inactive-row').length === 2")
    page.click(f"{A} .cgg__all")
    page.wait_for_selector("[data-popover='all-groups']")
    assert page.inner_text("[data-popover='all-groups'] [data-bulk='empty']") == "Drop all empty groups (2)"
    page.click("[data-popover='all-groups'] [data-bulk='empty']")
    page.click(f"{A} .cgg-confirm__go")
    until(page, "() => !document.querySelector('.cgg__inactive:not([hidden])')")
    assert _config(page)["groupOverrides"] == [{"name": B, "label": "Bs"}]


def test_a_level_color_sits_beside_its_name_editor(page, served):
    _open_all(page, served)
    page.click(EDIT)
    page.wait_for_selector(LEVELS)
    page.click(f"{LEVELS} .cgrp-level[data-id='c:B cell'] .cgrp-level__rename")
    page.wait_for_selector(f"{LEVELS} .cgrp-level--editing input.cgrp-level-color")
    assert page.get_attribute(f"{LEVELS} .cgrp-level--editing input.cgrp-level-color", "aria-label") == "Color of B cell"
    page.fill(f"{LEVELS} .cgrp-level--editing input.cgrp-level-color", "#fedcba")
    until(page, "() => !!(window.PanelManager.getPanel('cell-grouping-A').getConfig().partitionings[0].colors)")
    assert _config(page)["partitionings"][0]["colors"]["overrides"] == {"c:B cell": "#fedcba"}
    assert page.locator(f"{LEVELS} .cgrp-level--editing").count() == 1, "the name editor stays open"
    assert _rgb(page, [_grid(page)[B]]) == _rgb(page, ["#fedcba"]), "the group of that level takes it"
    until(page, "(sel) => { const data = (" + DATA_OF + ")(sel); return !!data && JSON.stringify(data.filter(t => t.name === 'group strip').map(t => Array.from(t.marker.color))).includes('#fedcba'); }", f"{GT} .cgene-plot")


def test_a_label_another_group_has_is_qualified(page, served):
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE], groupOverrides=[{"name": B, "label": "T cell"}])}, (GA,))
    names = _names(page)
    assert "T cell" in names and "T cell (2)" in names, names


GB = "cell-grouping-B"
TA = "cell-table-T"
TBOX = f"#table-container-{TA}"
OUTER = f'.tile[data-tile-id="{GB}"]'


def test_renaming_an_inner_group_is_display_only_and_the_outer_override_stays_active(page, served):
    outer = {"id": GB, "title": "Grouping 2", "version": 1, "partitionings": [{"source": {"type": "cell-group", "key": GA}}],
             "groupOverrides": [{"name": B, "color": "#fedcba"}]}
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE]), GB: outer}, (GA, GB))
    until(page, "(s) => document.querySelectorAll(s + ' .cgg-row').length > 0", OUTER)
    assert B in list(_grid_in(page, OUTER)) and not page.locator(f"{OUTER} .cgg__inactive:not([hidden])").count()
    # rename the inner group: the outer grouping shows the label and keeps its override
    page.dblclick(f"{ROW} .cgg-name")
    page.fill(FIELD, "B lymphocytes")
    page.keyboard.press("Enter")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')].some(e => e.textContent === 'B lymphocytes')", OUTER)
    assert page.locator(f"{OUTER} .cgg__inactive:not([hidden])").count() == 0, "the override is still active"
    assert _rgb(page, [_grid_in(page, OUTER)["B lymphocytes"]]) == _rgb(page, ["#fedcba"]), "and still colours the group"
    assert _config(page, GB)["groupOverrides"] == [{"name": B, "color": "#fedcba"}], "keyed by the inner generated name"


def _download_rows(page, selector):
    with page.expect_download() as info:
        page.click(selector)
    return list(csv.reader(io.StringIO(pathlib.Path(info.value.path()).read_text())))


def test_a_renamed_group_is_in_the_table_column_and_both_exports(page, served):
    table = {"id": TA, "title": "Table 1", "columns": [{"type": "obs", "key": "cell_type", "column": ""}, by(GA)]}
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE], groupOverrides=[{"name": B, "label": "B lymphocytes"}]), TA: table}, (GA, TA))
    until(page, "(box) => [...document.querySelectorAll(box + ' .dataTables_scrollHead th')].some(th => th.textContent.trim() === 'Grouping 1')", TBOX)
    column = page.evaluate("""(box) => { const dt = $(box + ' .dataTables_scrollBody table').DataTable();
        const i = [...document.querySelectorAll(box + ' .dataTables_scrollHead th')].findIndex(th => th.textContent.trim() === 'Grouping 1');
        return [...new Set(dt.rows().indexes().toArray().map(r => String(dt.cell(r, i).render('display')).replace(/<[^>]+>/g, '').trim()))]; }""", TBOX)
    assert "B lymphocytes" in column and B not in column, column
    groups = _download_rows(page, f"{A} .cgg__export")
    names = [row[1] for row in groups[1:]]
    assert "B lymphocytes" in names and B not in names, "Export CSV"
    cells = _download_rows(page, f"{A} .cgg__export-cells")
    assert {row[1] for row in cells[1:]} >= {"B lymphocytes"} and B not in {row[1] for row in cells[1:]}, "Export cells"


def test_a_wait_on_a_plot_with_no_figure_retries_instead_of_raising(page, served):
    """The plot is purged while it is drawn again: its `data` and `layout` are undefined for a moment. The waits above read them through
    DATA_OF and YTICKS_OF (browser/figure_reads.py), which say "no figure" (null); the raw reads they replaced raise "Cannot read properties of undefined"."""
    _open_all(page, served)
    assert page.evaluate("(s) => (" + DATA_OF + ")(s)", f"{C} .js-plotly-plot"), "drawn: there is a figure"
    page.evaluate("(s) => window.Plotly.purge(document.querySelector(s))", f"{C} .js-plotly-plot")
    page.evaluate("(s) => window.Plotly.purge(document.querySelector(s))", f"{GT} .cgene-plot")
    assert page.evaluate("(s) => (" + DATA_OF + ")(s)", f"{C} .js-plotly-plot") is None
    assert _axis_labels(page) is None
    with pytest.raises(Exception, match="undefined"):               # the raw reads the waits used before
        page.evaluate("(s) => document.querySelector(s).data.some((d) => d.name === 'B cell')", f"{C} .js-plotly-plot")
    with pytest.raises(Exception, match="undefined"):
        page.evaluate("(s) => document.querySelector(s).layout.yaxis.ticktext.includes('B cell')", f"{GT} .cgene-plot")


AWKWARD = {"T cell": "+/+", "NK cell": "-ve", "Monocyte": "=total", "Dendritic": "a, b", "Platelet": 'say "hi"'}


def _rename_in_panel(page, old, new):
    page.dblclick(f"{A} .cgg-row:has(.cgg-name:text-is('{old}')) .cgg-name")
    page.wait_for_selector(FIELD)
    page.fill(FIELD, new)
    page.keyboard.press("Enter")
    _gone(page, f"{A} .cgg-edit")


def test_the_groups_csv_has_the_names_the_panel_shows_whatever_they_look_like(page, served):
    """Export CSV writes each group's name as the row shows it: renamed in the panel, or a label that starts like a formula, holds a comma or a quote."""
    labels = [{"name": old, "label": new} for old, new in AWKWARD.items()]
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE], groupOverrides=labels)}, (GA,))
    _rename_in_panel(page, B, "-B lymphocytes")
    shown = _names(page)
    assert "-B lymphocytes" in shown and B not in shown
    assert {new for _, new in AWKWARD.items()} & set(shown), shown
    table = _download_rows(page, f"{A} .cgg__export")
    assert table[0] == ["Key", "Name", "Cells", "Share", "Shown"]
    assert sorted(row[1] for row in table[1:]) == sorted(shown), "every row's name in the file is the name the panel shows"
