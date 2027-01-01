"""A saved condition keeps the right rows whatever characters a name has: "is" and "is not", on a column of the dataset and on a
grouping's, in the table and in a plot that takes the table's filter; a value picked in the list is saved as written.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import copy
import json

import numpy as np
import pytest

from annzarro.tests import zarr_compat
from annzarro.tests.browser import test_focus_outside_subset as _focus
from annzarro.tests.browser.table_columns import add_column
from annzarro.tests.browser.table_filter import open_filter
from annzarro.tests.browser.test_cell_grouping_panel import _url, playwright
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.core import grouping_store as gstore

NAMES = ["B & T cells", "CD4<CD8 & up", "x &amp; y", "<low>", "<high>", "A&lt;B <b>c</b> & d"]
SIZES = dict(zip(NAMES, [n for _, n in gstore.CELL_TYPES]))
# names that releases up to 0.9.12 could not tell apart in a condition they saved: "A <1>" and "A <2>", and the last two
KINDS = ["T <new>", "x &amp; y", "A <1>", "A <2>", "B", "x & y"]
KIND_SIZES = dict(zip(KINDS, SIZES.values()))
ALIKE = ["T <new>", "T <a>", "T <b>", "<low>", "<high>", "B"]     # listed as "T " and as ""
MEASURED = ["7", "<LOD>", "12", "5", "<LOQ>", "none"]
BRACKETS = ["B", "<low>", "T", "NK", "C", "D"]         # "<low>" was saved as ""
GA, TA, PL = "cell-grouping-A", "cell-table-T", "cell-plot-P"
COLUMNS = {"dataset": ({"type": "obs", "key": "cell_type", "column": ""}, "cell_type", "obs_cell_type_main"),
           "grouping": ({"type": "cell-group", "key": GA, "column": ""}, "Grouping 1", f"cell-group_{GA}_main")}
ROWS = """(n) => { const t = window.jQuery ? jQuery('.dataTables_scrollBody table') : []; return t.length > 0 && t.DataTable().rows().count() > 0
    && t.DataTable().rows({ search: 'applied' }).count() === n; }"""
DRAWN = """(n) => { const g = document.querySelector('.tile[data-tile-id="cell-plot-P"] .js-plotly-plot'); return !!g && !!g._fullData
    && new Set(g._fullData.filter(t => !/Focused/.test(t.name || '')).flatMap(t => Array.from(t.customdata || []).filter((c, i) => typeof c === 'string' && Number.isFinite(t.x[i]) && Number.isFinite(t.y[i])))).size === n; }"""


def _data():
    data = copy.copy(gstore.make_data())
    data.obs = data.obs.copy()
    data.obs["words"] = data.obs["again"] = data.obs["cell_type"]
    words = list(data.obs["words"].cat.categories)
    data.obs["turned"] = data.obs["words"].cat.rename_categories(dict(zip(words, words[2:] + words[:2])))      # the same names, of other cells
    data.obs["cell_type"] = data.obs["cell_type"].cat.rename_categories(dict(zip([t for t, _ in gstore.CELL_TYPES], NAMES)))
    data.obs["kind"] = data.obs["cell_type"].cat.rename_categories(dict(zip(NAMES, KINDS)))
    data.obs["alike"] = data.obs["cell_type"].cat.rename_categories(dict(zip(NAMES, ALIKE)))
    # numbers with marks, some cells without a value; and a column of marks alone
    data.obs["measured"] = data.obs["cell_type"].cat.rename_categories(dict(zip(NAMES, MEASURED))).cat.remove_categories("none")
    data.obs["marks"] = np.where(data.obs["cell_type"] == NAMES[0], "<low>", "<high>")
    data.obs["marks"] = data.obs["marks"].astype("category")
    data.obs["level"] = data.obs["cell_type"].cat.rename_categories(dict(zip(NAMES, BRACKETS)))
    data.obs["partly"] = data.obs["level"].cat.remove_categories("T")         # and cells without a value
    data.obs["gaps"] = data.obs["kind"].cat.remove_categories("B")
    data.obs["day"] = data.obs["cell_type"].cat.rename_categories({name: f"2024-01-{i + 10}" for i, name in enumerate(NAMES)})
    data.obs["clusters"] = data.obs["cell_type"].cat.rename_categories({name: str(i) for i, name in enumerate(NAMES)})
    data.obs["void"] = data.obs["cell_type"].cat.set_categories(["of no cell"])
    data.obs["spare"] = data.obs["kind"].cat.add_categories("of no cell")
    return data


DATA = _data()


def _store(path):
    """The dataset, with a column of names for its genes too, and two columns of its cells stored as plain text."""
    gstore.make_store(str(path), "csc", "zarr", data=DATA)
    obs = zarr_compat.open_group(str(path), mode="r+")["obs"]
    gstore._enc(zarr_compat.write_strings(obs, "plain", [str(name) for name in DATA.obs["kind"]]), "string-array", "0.2.0")
    gstore._enc(zarr_compat.write_strings(obs, "digits", [str(i % 5) for i in range(gstore.N_OBS)]), "string-array", "0.2.0")
    obs.attrs["column-order"] = [*obs.attrs["column-order"], "plain", "digits"]
    var = zarr_compat.open_group(str(path), mode="r+")["var"]
    gstore._enc(zarr_compat.write_strings(var, "tag", ["T <new>"] * 7 + ["B & C"] * (gstore.N_VAR - 7)), "string-array", "0.2.0")
    var.attrs["column-order"] = ["gene_name", "tag"]
    zarr_compat.consolidate(str(path))
    return str(path)


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _store
    try:
        proc, root, store = _focus._serve(tmp_path_factory)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def page(browser):
    page = browser.new_page(viewport={"width": 1500, "height": 1000})
    yield page
    page.close()


def _open(page, served, kind, condition, name, ids=(TA, PL)):
    column, title, key = COLUMNS[kind]
    page.goto(_url(served, list(ids), {
        TA: {"id": TA, "title": "Table 1", "columns": [column], "searchBuilderConfig": {"logic": "AND", "criteria": [
            {"condition": condition, "data": title, "origData": key, "type": "string", "value": [name]}]}},
        GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]},
        PL: {"id": PL, "title": "Plot 1", "z": None, "x": {"type": "obs", "key": "pseudotime", "column": ""},
             "y": {"type": "obs", "key": "depth", "column": ""}, "color": {"type": "none", "key": "", "column": ""},
             "tableFilter": TA, "removeNonTableEntries": True}}), wait_until="commit")


@pytest.mark.parametrize("condition", ["=", "!="])
@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("kind", list(COLUMNS))
def test_a_saved_condition_keeps_the_right_rows_in_the_table_and_in_the_plot(page, served, kind, name, condition):
    _open(page, served, kind, condition, name)
    keep = (DATA.obs["cell_type"] == name).to_numpy() == (condition == "=")
    until(page, ROWS, int(keep.sum()))
    drawable = np.isfinite(DATA.obs["pseudotime"].astype(float)) & np.isfinite(DATA.obs["depth"].astype(float))
    until(page, DRAWN, int((keep & drawable.to_numpy()).sum()))


@pytest.mark.parametrize("kind", list(COLUMNS))
def test_a_value_picked_in_the_list_is_the_name_as_written(page, served, kind):
    _open(page, served, kind, "=", "B & T cells", [TA])
    until(page, ROWS, SIZES["B & T cells"])
    select = f"{open_filter(page, TA)} select.dtsb-value"
    shown = page.eval_on_selector_all(select + " option", "os => os.filter(o => !o.disabled && o.value !== '').map(o => o.textContent)")
    assert shown == sorted(NAMES)
    for name in NAMES:
        page.evaluate("([s, v]) => { const e = document.querySelector(s); e.value = v; $(e).trigger('change'); }", [select, name])
        until(page, ROWS, SIZES[name])
        saved = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig", TA)
        assert saved["criteria"][0]["value"] == [name]


def _saved(condition, kind, value):
    _, title, key = COLUMNS[kind]
    return {"logic": "AND", "criteria": [{"condition": condition, "data": title, "origData": key, "type": "string", "value": value}]}


@pytest.mark.parametrize("kind", list(COLUMNS))
def test_a_condition_made_after_the_values_came_keeps_the_same_rows(page, served, kind):
    """The table is drawn first and its values come after; then the condition is made, and the search box is used."""
    column, _, _ = COLUMNS[kind]
    page.goto(_url(served, [TA], {TA: {"id": TA, "title": "Table 1", "columns": [column]},
                                  GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}}),
              wait_until="commit")
    until(page, ROWS, gstore.N_OBS)
    until(page, "(names) => [...document.querySelectorAll('.dataTables_scrollBody tbody tr')].every(r => names.includes(r.children[1].textContent))", NAMES)
    for name in NAMES:
        for condition, rows in (("=", SIZES[name]), ("!=", gstore.N_OBS - SIZES[name])):
            page.evaluate("(d) => { jQuery('.dataTables_scrollBody table').DataTable().searchBuilder.rebuild(d); }", _saved(condition, kind, [name]))
            until(page, ROWS, rows)
    page.evaluate("() => { jQuery('.dataTables_scrollBody table').DataTable().searchBuilder.rebuild({}); }")
    for name in NAMES:
        page.evaluate("(q) => { jQuery('.dataTables_scrollBody table').DataTable().search(q, false, false).draw(); }", name)
        until(page, ROWS, SIZES[name])


@pytest.mark.parametrize("kind", list(COLUMNS))
def test_a_value_typed_by_hand_is_read_as_typed(page, served, kind):
    _open(page, served, kind, "contains", "&lt;B", [TA])
    until(page, ROWS, SIZES["A&lt;B <b>c</b> & d"])
    box = f"{open_filter(page, TA)} input.dtsb-value"
    for typed, rows in (("x &amp;", SIZES["x &amp; y"]), ("<CD8", SIZES["CD4<CD8 & up"]), ("<b>c", SIZES["A&lt;B <b>c</b> & d"]), ('"', 0), ("CELLS", SIZES["B & T cells"])):
        page.fill(box, typed)
        until(page, ROWS, rows)


@pytest.mark.parametrize("key, saved_as, picks", [("is_doublet", "string", ["Yes", "No"]), ("depth", "num", None)])
def test_yes_no_and_numbers_are_listed_and_matched(page, served, key, saved_as, picks):
    values = DATA.obs[key]
    shown = values.map({True: "Yes", False: "No"}) if picks else values
    first = picks[0] if picks else str(float(values.iloc[0]))
    page.goto(_url(served, [TA], {TA: {"id": TA, "title": "Table 1", "columns": [{"type": "obs", "key": key, "column": ""}], "searchBuilderConfig": {
        "logic": "AND", "criteria": [{"condition": "=" if picks else "!null", "data": key, "origData": f"obs_{key}_main", "type": saved_as,
                                      "value": [first] if picks else []}]}}}), wait_until="commit")
    if picks:
        until(page, ROWS, int((shown == first).sum()))
        select = f"{open_filter(page, TA)} select.dtsb-value"
        assert page.eval_on_selector_all(select + " option", "os => os.filter(o => !o.disabled && o.value !== '').map(o => o.textContent)") == sorted(picks)
        page.evaluate("([s, v]) => { const e = document.querySelector(s); e.value = v; $(e).trigger('change'); }", [select, picks[1]])
        until(page, ROWS, int((shown == picks[1]).sum()))
    else:
        until(page, ROWS, int(values.notna().sum()))


def test_cells_without_a_value_are_empty(page, served):
    empty = int(DATA.obs["pseudotime"].isna().sum())
    assert empty > 0
    for condition, rows in (("null", empty), ("!null", gstore.N_OBS - empty)):
        page.goto("about:blank")
        page.goto(_url(served, [TA], {TA: {"id": TA, "title": "Table 1", "columns": [{"type": "obs", "key": "pseudotime", "column": ""}], "searchBuilderConfig": {
            "logic": "AND", "criteria": [{"condition": condition, "data": "pseudotime", "origData": "obs_pseudotime_main", "type": "num", "value": []}]}}}),
            wait_until="commit")
        until(page, ROWS, rows)


@pytest.mark.parametrize("kind", list(COLUMNS))
def test_the_search_box_reads_a_name_as_it_is_written(page, served, kind):
    """As plain text, by its words, and as a regular expression, beside a column the dataset does not have."""
    column, _, _ = COLUMNS[kind]
    page.goto(_url(served, [TA], {TA: {"id": TA, "title": "Table 1", "columns": [column, {"type": "obs", "key": "no such column", "column": ""}]},
                                  GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}}),
              wait_until="commit")
    until(page, ROWS, gstore.N_OBS)
    until(page, "(names) => [...document.querySelectorAll('.dataTables_scrollBody tbody tr')].every(r => names.includes(r.children[1].textContent))", NAMES)

    def having(*parts):
        return sum(n for name, n in SIZES.items() if all(p in name.lower() for p in parts))
    for asked, regex, smart, rows in (("&", False, False, having("&")), ("<", False, False, having("<")), ("&amp;", False, False, having("&amp;")),
                                      ("amp", False, False, having("amp")), ("amp", False, True, having("amp")), ("up <cd8", False, True, having("up", "<cd8")),
                                      ("<(low|high)>", True, False, SIZES["<low>"] + SIZES["<high>"]), ("&(amp|lt);", True, False, having("&amp;") + having("&lt;"))):
        page.evaluate("([q, r, s]) => { jQuery('.dataTables_scrollBody table').DataTable().search(q, r, s).draw(); }", [asked, regex, smart])
        until(page, ROWS, rows)


def test_a_column_added_to_a_standing_table_is_searched_as_written(page, served):
    page.goto(_url(served, [TA], {TA: {"id": TA, "title": "Table 1", "columns": []}}), wait_until="commit")
    until(page, ROWS, gstore.N_OBS)
    add_column(page, TA, "tick", "cell_type")
    until(page, "() => jQuery('.dataTables_scrollBody table').DataTable().columns().count() === 2")
    until(page, ROWS, gstore.N_OBS)
    page.evaluate("(d) => { jQuery('.dataTables_scrollBody table').DataTable().searchBuilder.rebuild(d); }", _saved("=", "dataset", ["CD4<CD8 & up"]))
    until(page, ROWS, SIZES["CD4<CD8 & up"])


def _kinds(served, value, condition="=", key="kind", subset=None):
    """A link to a table with a condition as a release up to 0.9.12 saved it."""
    url = _url(served, [TA], {TA: {"id": TA, "title": "Table 1", "columns": [{"type": "obs", "key": key, "column": ""}], "searchBuilderConfig": {
        "logic": "AND", "criteria": [{"condition": condition, "data": key, "origData": f"obs_{key}_main", "type": "html", "value": [value]}]}}})
    if subset is None:
        return url
    head, view = url.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(view + "=" * (-len(view) % 4)))
    return head + "#view=" + base64.urlsafe_b64encode(json.dumps({**view, "subset": subset}).encode()).decode().rstrip("=")


LINE = f'.tile[data-tile-id="{TA}"] .az-filter-line__text'


@pytest.mark.parametrize("condition", ["=", "!="])
@pytest.mark.parametrize("key, saved, name", [("kind", "T ", "T <new>"), ("cell_type", "x & y", "x &amp; y"), ("level", "", "<low>")])
def test_a_value_saved_by_an_older_release_finds_its_name_and_nothing_was_changed(page, served, key, saved, name, condition):
    page.goto(_kinds(served, saved, condition, key), wait_until="commit")
    size = int((DATA.obs[key] == name).sum())
    until(page, ROWS, size if condition == "=" else gstore.N_OBS - size)
    until(page, "([s, n]) => document.querySelector(s)?.textContent.endsWith(n)", [LINE, name])
    entries = page.evaluate("history.length")
    expect_stays(lambda: page.evaluate("history.length") == entries, "an entry of the history is made when the page has settled", page=page, seconds=3)
    assert page.eval_on_selector(f'.tile[data-tile-id="{TA}"] .table-undo', "b => [b.disabled, b.title]") == [True, "Nothing to undo"]


@pytest.mark.parametrize("saved, condition, rows", [("T ", "=", 7), ("T <new>", "!=", gstore.N_VAR - 7), ("B & C", "=", gstore.N_VAR - 7)])
def test_the_gene_table_keeps_a_saved_condition_too(page, served, saved, condition, rows):
    table = "gene-table-G"
    page.goto(_url(served, [table], {table: {"id": table, "title": "Table 1", "columns": [{"type": "var", "key": "tag", "column": ""}], "searchBuilderConfig": {
        "logic": "AND", "criteria": [{"condition": condition, "data": "tag", "origData": "var_tag_main", "type": "html", "value": [saved]}]}}}), wait_until="commit")
    until(page, ROWS, rows)
    expect_stays(lambda: page.eval_on_selector(f'.tile[data-tile-id="{table}"] .table-undo', "b => b.disabled && b.title === 'Nothing to undo'"),
                 "a step is noted a moment after the table is drawn", page=page, seconds=1.5)


@pytest.mark.parametrize("condition, rows", [("=", 0), ("!=", gstore.N_OBS)])
@pytest.mark.parametrize("key, saved", [("kind", "gone")])
def test_a_value_that_is_none_of_the_names_is_said(page, served, key, saved, condition, rows):
    page.goto(_kinds(served, saved, condition, key), wait_until="commit")
    until(page, ROWS, rows)
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, f'(no row has "{saved}")'])


def _values(page):
    return page.evaluate("() => { const t = jQuery('.dataTables_scrollBody table').DataTable(); return t.rows().indexes().toArray().map(i => t.cell(i, 1).render('export')); }")


def test_a_name_with_no_cell_in_the_subset_is_not_taken_for_another_one(page, served):
    for seed in range(8):
        page.goto("about:blank")
        page.goto(_kinds(served, "x & y", "!=", subset={"n": 40, "seed": seed, "part": 0}), wait_until="commit")
        until(page, "() => { const t = window.jQuery ? jQuery('.dataTables_scrollBody table') : []; return t.length > 0 && t.DataTable().rows().count() === 40 && t.DataTable().cell(0, 1).render('export') !== ''; }")
        shown = _values(page)
        if "x & y" not in shown:
            break
    assert "x & y" not in shown and "x &amp; y" in shown, "the subset holds cells of one of the two names"
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, "kind \u2260 x & y (cannot be told: choose the condition again)"])


@pytest.mark.parametrize("condition", ["=", "!="])
@pytest.mark.parametrize("key, names", [("alike", ALIKE), ("kind", KINDS)])
def test_names_alike_but_for_a_part_in_brackets_are_listed_each(page, served, key, names, condition):
    page.goto(_kinds(served, "B", condition, key), wait_until="commit")
    counts = DATA.obs[key].value_counts()
    until(page, ROWS, int(counts["B"]) if condition == "=" else gstore.N_OBS - int(counts["B"]))
    select = f"{open_filter(page, TA)} select.dtsb-value"
    assert page.eval_on_selector_all(select + " option", "os => os.filter(o => !o.disabled && o.value !== '').map(o => o.textContent)") == sorted(names)
    for name in names:
        page.evaluate("([s, v]) => { const e = document.querySelector(s); e.value = v; $(e).trigger('change'); }", [select, name])
        until(page, ROWS, int(counts[name]) if condition == "=" else gstore.N_OBS - int(counts[name]))


def test_a_value_saved_by_an_older_release_finds_its_name_in_a_subset_with_all_names(page, served):
    page.goto(_kinds(served, "T ", subset={"n": 900, "seed": 0, "part": 0}), wait_until="commit")
    until(page, "([s, n]) => document.querySelector(s)?.textContent.endsWith(n)", [LINE, "T <new>"])
    shown = _values(page)
    assert len(shown) == 900 and set(shown) == set(KINDS)
    until(page, ROWS, shown.count("T <new>"))


@pytest.mark.parametrize("key", ["partly", "gaps"])
def test_empty_chosen_by_hand_is_the_cells_without_a_value(page, served, key):
    """Also beside a name wholly in <...> ("partly"), which is a value like any other."""
    page.goto(_kinds(served, "T <new>" if key == "gaps" else "NK", key=key), wait_until="commit")
    until(page, ROWS, int((DATA.obs[key] == ("T <new>" if key == "gaps" else "NK")).sum()))
    pop, empty = open_filter(page, TA), int(DATA.obs[key].isna().sum())
    for condition, rows in (("null", empty), ("!null", gstore.N_OBS - empty)):
        page.select_option(f"{pop} select.dtsb-condition", value=condition)
        until(page, ROWS, rows)


def _cells(*names):
    return sum(size for name, size in zip(MEASURED, SIZES.values()) if name in names)


@pytest.mark.parametrize("condition, value, names", [
    ("=", "<LOD>", ["<LOD>"]), ("!=", "<LOD>", ["7", "12", "5", "<LOQ>", "none"]), ("=", "5", ["5"]), ("!=", "5", ["7", "<LOD>", "12", "<LOQ>", "none"]),
    ("<", "7", ["5"]), (">", "5", ["7", "12"]), ("null", None, ["none"]), ("!null", None, ["7", "<LOD>", "12", "5", "<LOQ>"])])
def test_a_mark_among_numbers_is_a_name_like_theirs_and_the_order_is_by_number(page, served, condition, value, names):
    page.goto(_url(served, [TA], {TA: {"id": TA, "title": "Table 1", "columns": [{"type": "obs", "key": "measured", "column": ""}], "searchBuilderConfig": {
        "logic": "AND", "criteria": [{"condition": condition, "data": "measured", "origData": "obs_measured_main", "type": "html-num",
                                      "value": [] if value is None else [value], **({"chosen": True} if value is None else {})}]}}}), wait_until="commit")
    until(page, ROWS, _cells(*names))


def test_a_column_of_marks_alone_is_listed_filtered_and_sorted_by_name(page, served):
    low = SIZES[NAMES[0]]
    for condition, rows in (("=", low), ("!=", gstore.N_OBS - low)):
        page.goto("about:blank")
        page.goto(_kinds(served, "<low>", condition, "marks"), wait_until="commit")
        until(page, ROWS, rows)
    page.evaluate("() => { const t = jQuery('.dataTables_scrollBody table').DataTable(); t.searchBuilder.rebuild({}); t.order([1, 'desc']).draw(); }")
    until(page, ROWS, gstore.N_OBS)
    until(page, "() => [...document.querySelectorAll('.dataTables_scrollBody tbody tr')].every(r => r.children[1].textContent === '<low>')")


REFUSED = "kind = T  (cannot be told: choose the condition again)"


@pytest.mark.parametrize("comes, late, ends", [("never", 0, REFUSED), ("after the table was built", 1600, REFUSED), ("late", 700, "kind = T <new>"),
                                               ("before the column", 0, "kind = T <new>")])
def test_the_line_says_what_the_table_does_where_the_datasets_structure_is_slow(page, served, comes, late, ends):
    """With a part of the cells shown the structure tells how many names there are; the column's values may be there before it, or after."""
    page.add_init_script("""import(location.origin + '/static/js/data-manager.js').then(({ DataManager }) => { const { getDatasetStructure: real, loadObs } = DataManager; window.__asked = window.__came = 0;
        DataManager.getDatasetStructure = (...a) => { if (!/structureFor/.test(new Error().stack)) return real(...a); window.__asked += 1; if ('COMES' === 'before the column') return real(...a);
            return new Promise((done) => { if (LATE) setTimeout(() => { window.__came += 1; done(real(...a)); }, LATE); }); };
        if ('COMES' === 'before the column') DataManager.loadObs = async (...a) => { await new Promise((done) => setTimeout(done, 900)); return loadObs(...a); }; });"""
                         .replace("COMES", comes).replace("LATE", str(late)))
    page.goto(_kinds(served, "T ", subset={"n": 900, "seed": 0, "part": 0}), wait_until="commit")
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, ends])
    assert page.evaluate("() => window.__asked") > 0, "the filter asked for it"
    if late:
        until(page, "() => window.__came === window.__asked")
    assert page.locator(LINE).text_content().endswith(ends)
    shown = page.evaluate("() => jQuery('.dataTables_scrollBody table').DataTable().rows({ search: 'applied' }).count()")
    assert (shown > 0) == (ends != REFUSED)
