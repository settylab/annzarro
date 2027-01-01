"""A table that shows a grouping, open while the grouping is changed: its cells, its search box, its conditions, its order and a plot that takes
its filter all go by the groups as they are now.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import pytest

from annzarro.tests import zarr_compat
from annzarro.tests.browser.test_cell_grouping_panel import _url
from annzarro.tests.browser.test_condition_names import DATA, DRAWN, GA, LINE, PL, ROWS, TA, _saved, browser, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.core import grouping_store as gstore

TYPE = {"source": {"type": "obs", "key": "words"}}
SIZES = OLD = dict(gstore.CELL_TYPES)
B, T, NK, MONO, HIGH, REST = SIZES
PLACED = (DATA.obs["pseudotime"].notna() & DATA.obs["depth"].notna()).to_numpy()
TABLE = "const d = jQuery('.dataTables_scrollBody table').DataTable(), s = d.settings()[0];"
# what a cell of the grouping's column says, on the page and in what the table keeps for its search; and how many cells say it
HELD = f"""(due) => {{ if (!window.jQuery || !jQuery('.dataTables_scrollBody table').length) return false; {TABLE}
    const n = {{}}; let same = s.aoData.length > 0;
    s.aoData.forEach((row, i) => {{ const says = d.cell(i, 1).render('export'); n[says] = (n[says] || 0) + 1;
        same = same && (!row._aFilterData || row._aFilterData[1] === says) && (!row.anCells?.[1] || row.anCells[1].textContent === says); }});
    return same && Object.entries(due).every(([name, count]) => (n[name] || 0) === count); }}"""
ORDER = f"""() => {{ {TABLE} const names = d.rows({{ search: 'applied' }}).indexes().toArray().map((i) => d.cell(i, 1).render('export'));
    return names.filter((name, i) => i === 0 || name !== names[i - 1]); }}"""
SORT = "() => { jQuery('.dataTables_scrollBody table').DataTable().order([1, 'asc']).draw(); }"
CHANGES = {
    "renamed": ({"partitionings": [{**TYPE, "labels": {f"c:{T}": "Helper"}}]}, {T: 0, "Helper": SIZES[T]}),
    "renamed with brackets": ({"partitionings": [{**TYPE, "labels": {f"c:{T}": "C <new>"}}]}, {T: 0, "C <new>": SIZES[T]}),
    "two names changed about": ({"partitionings": [{**TYPE, "labels": {f"c:{T}": B, f"c:{B}": T}}]}, {T: SIZES[B], B: SIZES[T]}),
    "a group's own name": ({"groupOverrides": [{"name": T, "key": [f"c:{T}"], "label": "C <own>"}]}, {T: 0, "C <own>": SIZES[T]}),
    "turned off": ({"groupOverrides": [{"name": T, "key": [f"c:{T}"], "off": True}]}, {T: 0, B: SIZES[B]}),
    "two called the same": ({"partitionings": [{**TYPE, "labels": {f"c:{T}": "Both", f"c:{NK}": "Both"}}]}, {T: 0, NK: 0, "Both": SIZES[T], "Both (2)": SIZES[NK]}),
    "one taken away": ({"partitionings": [{**TYPE, "unticked": [f"c:{T}"], "rest": "exclude"}]}, {T: 0, B: SIZES[B]}),
    "two joined": ({"partitionings": [{**TYPE, "unticked": [f"c:{T}", f"c:{NK}"], "rest": "other"}]}, {T: 0, NK: 0, "words other": SIZES[T] + SIZES[NK]}),
    "small ones collected": ({"partitionings": [TYPE], "small": {"threshold": 100, "mode": "collect"}}, {HIGH: 0, REST: 0}),
    "of another column": ({"partitionings": [{"source": {"type": "obs", "key": "kind"}}]}, {T: 0, "T <new>": SIZES[B]}),
}


BARE = {"partitionings": [TYPE], "small": {"threshold": 0, "mode": "keep"}, "groupOverrides": [], "visible": {"mode": "except", "keys": []}}


def _start(page, served, criteria=None, ids=(TA, GA), recipe=None, color=None):
    page.goto(_url(served, list(ids), {
        TA: {"id": TA, "title": "Table 1", "columns": [{"type": "cell-group", "key": GA, "column": ""}], **({"searchBuilderConfig": criteria} if criteria else {})},
        GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [TYPE], **(recipe or {})},
        PL: {"id": PL, "title": "Plot 1", "z": None, "x": {"type": "obs", "key": "pseudotime", "column": ""},
             "y": {"type": "obs", "key": "depth", "column": ""}, "color": color or {"type": "none", "key": "", "column": ""},
             "tableFilter": TA, "removeNonTableEntries": True}}), wait_until="commit")


def _change(page, recipe):
    page.evaluate("([id, recipe]) => window.PanelManager.getPanel(id).updateConfig(recipe)", [GA, recipe])


def _ask(page, condition, name):
    page.evaluate("(d) => { jQuery('.dataTables_scrollBody table').DataTable().searchBuilder.rebuild(d); }", _saved(condition, "grouping", [name]))


def _placed(name):
    return int(((DATA.obs["words"] == name).to_numpy() & PLACED).sum())


@pytest.mark.parametrize("change", list(CHANGES))
def test_what_the_cells_say_is_what_the_search_finds(page, served, change):
    recipe, now = CHANGES[change]
    _start(page, served)
    until(page, ROWS, gstore.N_OBS)
    until(page, HELD, OLD)
    # searched once by the old names, so that the table has made what it keeps
    page.evaluate("(q) => { jQuery('.dataTables_scrollBody table').DataTable().search(q, false, false).draw(); }", T)
    until(page, ROWS, SIZES[T])
    page.evaluate("() => { jQuery('.dataTables_scrollBody table').DataTable().search('').draw(); }")
    for recipe, due in ((recipe, now), (BARE, OLD), (recipe, now)):
        _change(page, recipe)
        until(page, HELD, due)
        for name, rows in due.items():
            page.evaluate("(q) => { jQuery('.dataTables_scrollBody table').DataTable().search(q, false, false).draw(); }", name)
            until(page, ROWS, sum(n for other, n in due.items() if name in other))
        page.evaluate("() => { jQuery('.dataTables_scrollBody table').DataTable().search('').draw(); }")
        for name, rows in due.items():
            _ask(page, "=", name)
            until(page, ROWS, rows)
            _ask(page, "!=", name)
            until(page, ROWS, gstore.N_OBS - rows)
        page.evaluate("() => { jQuery('.dataTables_scrollBody table').DataTable().searchBuilder.rebuild({}); }")
        until(page, ROWS, gstore.N_OBS)
        assert page.evaluate(f"() => {{ {TABLE} return s.aoData.every((row) => row._aFilterData); }}"), "kept, not made at every draw"


@pytest.mark.parametrize("change", ["renamed", "two names changed about", "of another column"])
def test_a_table_sorted_by_the_groups_is_in_the_order_it_opens_in(page, served, change):
    recipe, now = CHANGES[change]
    _start(page, served, recipe=recipe)
    until(page, HELD, now)
    page.evaluate(SORT)
    due = page.evaluate(ORDER)
    assert len(due) == len(set(due)) > 1
    page.goto("about:blank")
    _start(page, served)
    until(page, HELD, OLD)
    page.evaluate(SORT)
    assert sorted(page.evaluate(ORDER)) == sorted(OLD)
    _change(page, recipe)
    until(page, f"(due) => ({ORDER})().join('|') === due", "|".join(due))


def test_a_group_renamed_in_the_list_beside_the_table_and_undone(page, served):
    _start(page, served)
    until(page, HELD, OLD)
    row = f'.tile[data-tile-id="{GA}"] .cgg-row:has(.cgg-name:text-is("{T}"))'
    page.dblclick(f"{row} .cgg-name")
    page.wait_for_selector("input.cgg-edit__name")
    page.fill("input.cgg-edit__name", "C <new>")
    page.keyboard.press("Enter")
    now = {**{name: n for name, n in OLD.items() if name != T}, "C <new>": SIZES[T]}
    until(page, HELD, now)
    _ask(page, "=", "C <new>")
    until(page, ROWS, SIZES[T])
    page.evaluate("() => { jQuery('.dataTables_scrollBody table').DataTable().searchBuilder.rebuild({}); }")
    until(page, ROWS, gstore.N_OBS)
    page.click(f'.tile[data-tile-id="{GA}"] .cgrp-undo')
    until(page, HELD, OLD)


def test_a_group_taken_out_in_the_grouping_beside_the_table_and_put_back(page, served):
    _start(page, served, _saved("!=", "grouping", [B]))
    until(page, ROWS, gstore.N_OBS - SIZES[B])
    page.click(f'.tile[data-tile-id="{GA}"] .az-card[data-index="0"] .az-card__edit')
    page.uncheck(f"[data-popover='levels'] .cgrp-level[data-id='c:{T}'] input[type=checkbox]")
    until(page, HELD, {T: 0, "words other": SIZES[T]})
    for name, rows in (("words other", SIZES[T]), (T, 0)):
        _ask(page, "=", name)
        until(page, ROWS, rows)
    page.keyboard.press("Escape")
    page.click(f'.tile[data-tile-id="{GA}"] .cgrp-undo')
    until(page, HELD, {**OLD, "words other": 0})
    until(page, ROWS, SIZES[T])


@pytest.mark.parametrize("ids", [(TA, GA, PL), (PL, GA, TA)], ids=["plot after the table", "plot before the table"])
@pytest.mark.parametrize("color", [None, {"type": "cell-group", "key": GA, "column": ""}], ids=["", "colored by it"])
@pytest.mark.parametrize("new", ["Helper", "C <new>"])
def test_a_condition_on_a_group_that_is_renamed_finds_what_has_the_name_now(page, served, new, color, ids):
    """On the name it had: nothing, and the line says so; on the name it gets: its cells; and in the plot that takes the filter."""
    renamed = {"partitionings": [{**TYPE, "labels": {f"c:{T}": new}}]}
    _start(page, served, _saved("=", "grouping", [T]), ids=ids, color=color)
    until(page, ROWS, SIZES[T])
    until(page, DRAWN, _placed(T))
    _change(page, renamed)
    until(page, ROWS, 0)
    until(page, f"() => !({DRAWN})({_placed(T)})")
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, f'(no row has "{T}")'])
    _ask(page, "=", new)
    until(page, ROWS, SIZES[T])
    until(page, DRAWN, _placed(T))
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, f"= {new}"])
    until(page, HELD, {T: 0, new: SIZES[T]})


@pytest.mark.parametrize("ids", [(GA, PL), (PL, GA)], ids=["plot after the grouping", "plot before the grouping"])
@pytest.mark.parametrize("color", [None, {"type": "cell-group", "key": GA, "column": ""}], ids=["", "colored by it"])
@pytest.mark.parametrize("change", ["renamed", "edited"])
def test_a_closed_table_goes_by_the_groups_as_they_are_too(page, served, change, color, ids):
    """Renamed: the name is another group's now. Edited: the groups of another column that are called the same."""
    recipe, now = {"renamed": (CHANGES["two names changed about"][0], _placed(T)),
                   "edited": ({"partitionings": [{"source": {"type": "obs", "key": "turned"}}]}, int(((DATA.obs["turned"] == B).to_numpy() & PLACED).sum()))}[change]
    assert now != _placed(B)
    _start(page, served, _saved("=", "grouping", [B]), ids=ids, color=color)
    until(page, DRAWN, _placed(B))
    for wanted, due in ((recipe, now), (BARE, _placed(B)), (recipe, now)):
        _change(page, wanted)
        until(page, DRAWN, due)


def test_a_change_of_the_groups_draws_the_open_table_once(page, served):
    _start(page, served, _saved("=", "grouping", [T]))
    until(page, ROWS, SIZES[T])
    until(page, HELD, OLD)
    table = page.locator(".dataTables_scrollBody table").element_handle()
    page.evaluate("() => { window.__drawn = 0; jQuery('.dataTables_scrollBody table').on('draw.dt', () => { window.__drawn += 1; }); }")
    for n, (recipe, rows) in enumerate(((CHANGES["renamed"][0], 0), (BARE, SIZES[T]), (CHANGES["renamed"][0], 0)), 1):
        _change(page, recipe)
        until(page, ROWS, rows)
        expect_stays(lambda: page.evaluate("() => window.__drawn") == n, "one draw for one change", page=page, seconds=1.5)
    assert table.evaluate("(node) => node.isConnected"), "and it is not built anew"


def test_a_column_whose_names_are_written_anew_in_the_file_is_read_with_refresh(page, served):
    """The same cells under the same codes, one name another: the table is open, and the page is told by Refresh."""
    def write(names):
        column = zarr_compat.open_group(served[1], mode="r+")["obs"]["again"]
        del column["categories"]
        gstore._enc(zarr_compat.write_strings(column, "categories", names), "string-array", "0.2.0")
        zarr_compat.consolidate(served[1])
    page.goto(_url(served, [TA], {TA: {"id": TA, "title": "Table 1", "columns": [{"type": "obs", "key": "again", "column": ""}]}}), wait_until="commit")
    until(page, HELD, OLD)
    page.evaluate("(q) => { jQuery('.dataTables_scrollBody table').DataTable().search(q, false, false).draw(); }", T)
    until(page, ROWS, SIZES[T])
    page.evaluate("() => { jQuery('.dataTables_scrollBody table').DataTable().search('').draw(); }")
    names = list(DATA.obs["again"].cat.categories)
    write(["Helper cells" if name == T else name for name in names])
    try:
        page.click("#refresh-dataset")
        until(page, HELD, {T: 0, "Helper cells": SIZES[T], B: SIZES[B]})
        for name, rows in (("Helper cells", SIZES[T]), (T, 0)):
            page.evaluate("(d) => { jQuery('.dataTables_scrollBody table').DataTable().searchBuilder.rebuild(d); }", {"logic": "AND", "criteria": [
                {"condition": "=", "data": "again", "origData": "obs_again_main", "type": "string", "value": [name]}]})
            until(page, ROWS, rows)
    finally:
        write(names)
