"""A date filter in a table keeps only the matching rows, in a real browser.

A column of ISO dates is typed `date` by DataTables; SearchBuilder's date
conditions (Before, After, Between) then asked for the DataTables DateTime
extension, which no release ships. The box threw while the filter was built,
the table fell back to the unfiltered one, and every row stayed. The date
conditions now take the date typed as text (YYYY-MM-DD), and a filter that
cannot be built says so on the table.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import json
import os

import numpy as np
import pytest
import zarr

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.zarr_compat import open_group, write_array, write_strings
from annzarro.tests.browser.table_filter import open_filter, popover  # noqa: E402

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

N_CELLS, N_GENES = 40, 20
CELLS = [f"c{i:02d}" for i in range(N_CELLS)]
GENES = [f"g{i:02d}" for i in range(N_GENES)]
DATES = [f"2024-{1 + i // 10:02d}-{1 + (i % 10) * 2:02d}" for i in range(N_CELLS)]   # 2024-01-01 ... 2024-04-19
TIMES = [f"{d}T{8 + i % 10:02d}:30:00" for i, d in enumerate(DATES)]   # the same days, with a time
CUT = "2024-02-10"


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _make_store(path):
    rng = np.random.default_rng(5)
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = _encode(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": ["sampled", "taken"]})
    _encode(write_strings(obs, "_index", CELLS), "string-array")
    _encode(write_strings(obs, "sampled", DATES), "string-array")
    _encode(write_strings(obs, "taken", TIMES), "string-array")
    var = _encode(open_group(os.path.join(path, "var"), mode="w"), "dataframe")
    var.attrs.update({"_index": "_index", "column-order": []})
    _encode(write_strings(var, "_index", GENES), "string-array")
    _encode(write_array(root, "X", rng.random((N_CELLS, N_GENES), dtype=np.float32)), "array")
    obsm = _encode(root.create_group("obsm"), "dict", "0.1.0")
    _encode(write_array(obsm, "X_umap", rng.random((N_CELLS, 2), dtype=np.float32)), "array")
    _encode(root.create_group("uns"), "dict", "0.1.0")
    zarr.consolidate_metadata(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: _make_store(str(d / "dates.zarr")))
    yield root, str(data / "dates.zarr")
    proc.terminate()
    proc.wait(10)


TILE = "cell-table-D"


def _link(root, store, criteria=None, controls=False):
    cfg = {"id": TILE, "title": "cells", "columns": [{"type": "obs", "key": "sampled", "column": ""},
                                                      {"type": "obs", "key": "taken", "column": ""}]}
    if criteria:
        cfg["searchBuilderConfig"] = {"criteria": criteria, "logic": "AND"}
    tiles = [{"type": "tile", "id": TILE, "controlsVisible": controls}]
    view = {"v": 1, "constants": {"focusedCell": CELLS[0], "focusedGene": GENES[0]},
            "layout": {"v": 1, "hierarchy": tiles, "controlState": {TILE: controls},
                       "panelConfigs": {TILE: cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={store}#view={enc}"


TAB = f'.tile[data-tile-id="{TILE}"]'
DT = f"jQuery(document.querySelector('{TAB} table[id^=DataTables_Table]')).DataTable()"


def _wait_rows(page):
    page.wait_for_function(f"() => {{ const t = document.querySelector('{TAB} table[id^=DataTables_Table]');"
                           f" return t && {DT}.rows().count() === {N_CELLS}"
                           f" && {DT}.columns().count() === 3"
                           f" && !document.querySelector('.az-score-held') && !document.querySelector('th[data-score-state=reading]'); }}", timeout=90000)


def _count(page, want, secs=30):
    try:
        page.wait_for_function(f"() => {DT}.rows({{search: 'applied'}}).count() === {want}", timeout=secs * 1000)
    except playwright.TimeoutError:
        pass
    return page.evaluate(f"() => {DT}.rows({{search: 'applied'}}).count()")


def test_before_a_date_keeps_only_the_earlier_rows(server):
    root, store = server
    want = sum(d < CUT for d in DATES)
    assert 0 < want < N_CELLS
    errors = []
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 900})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(_link(root, store))
            _wait_rows(page)
            open_filter(page, TILE)
            page.click(f"{popover(TILE)} .dtsb-add")
            page.select_option(f"{popover(TILE)} select.dtsb-data", label="sampled")
            conditions = page.eval_on_selector(f"{popover(TILE)} select.dtsb-condition",
                                               "s => [...s.options].map(o => o.value)")
            assert "<" in conditions and "between" in conditions, conditions
            page.select_option(f"{popover(TILE)} select.dtsb-condition", value="<")
            details = f"() => {DT}.searchBuilder.getDetails()"
            page.wait_for_selector(f"{popover(TILE)} input.dtsb-value", state="visible")
            page.fill(f"{popover(TILE)} input.dtsb-value", CUT)
            page.wait_for_function(f"() => ({DT}.searchBuilder.getDetails().criteria || [{{}}])[0].value"
                                   f" && {DT}.searchBuilder.getDetails().criteria[0].value[0] === '{CUT}'")
            got = _count(page, want)
            assert got == want, json.dumps([got, want, page.evaluate(details), errors])
            assert not [e for e in errors if "dtDateTime" in e or "DateTime" in e], errors
            if os.environ.get("AZ_SHOT_DIR"):
                page.screenshot(path=os.path.join(os.environ["AZ_SHOT_DIR"], "date-filter.png"))
        finally:
            browser.close()


def test_saved_between_filter_is_applied_on_open(server):
    root, store = server
    lo, hi = "2024-01-15", "2024-03-05"
    want = sum(lo <= d <= hi for d in DATES)
    assert 0 < want < N_CELLS
    crit = [{"condition": "between", "data": "sampled", "origData": "sampled",
             "type": "date", "value": [lo, hi]}]
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 900})
        try:
            page.goto(_link(root, store, crit))
            _wait_rows(page)
            got = _count(page, want)
            assert got == want, [got, want]
        finally:
            browser.close()


# a saved filter whose value is missing or not a list: building it throws
BAD = [
    {"condition": "<", "data": "sampled", "origData": "sampled", "type": "date", "value": None},
    {"condition": "between", "data": "sampled", "origData": "sampled", "type": "date", "value": "x"},
]


@pytest.mark.parametrize("i", range(len(BAD)))
def test_a_filter_that_cannot_be_built_says_so(server, i):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 900})
        try:
            page.goto(_link(root, store, [BAD[i]]))
            _wait_rows(page)
            note = page.query_selector(f"{TAB} .az-filter-failed")
            assert note, "no notice"
            assert "could not be applied" in note.inner_text()
        finally:
            browser.close()


def _typed(page, column, condition, *values):
    """Add a condition on `column` and type its value box(es); the box is replaced after a condition change."""
    open_filter(page, TILE)
    page.click(f"{popover(TILE)} .dtsb-add")
    page.select_option(f"{popover(TILE)} select.dtsb-data", label=column)
    page.select_option(f"{popover(TILE)} select.dtsb-condition", value=condition)
    boxes = page.locator(f"{popover(TILE)} input.dtsb-value")
    boxes.nth(len(values) - 1).wait_for(state="visible")
    for i, v in enumerate(values):
        boxes.nth(i).fill(v)


def test_a_time_part_does_not_make_a_day_earlier(server):
    root, store = server
    day = DATES[12]                                  # "taken" holds <day>T<hh>:30:00: not before, not after <day>
    cases = [("<", [day], 12), (">", [day], N_CELLS - 13),
             ("=", ["2024-02-11"], sum(d == "2024-02-11" for d in DATES)),
             ("between", ["2024-01-15", "2024-03-05"], sum("2024-01-15" <= d <= "2024-03-05" for d in DATES))]
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            for condition, values, want in cases:
                assert 0 < want < N_CELLS
                page = browser.new_page(viewport={"width": 1500, "height": 900})
                page.goto(_link(root, store))
                _wait_rows(page)
                _typed(page, "taken", condition, *values)
                got = _count(page, want)
                assert got == want, [condition, values, got, want]
                page.close()
        finally:
            browser.close()


def test_equals_a_datetime_is_the_same_day_and_a_stored_day_is_not_before_itself(server):
    root, store = server
    day = DATES[12]                                  # stored as <day>T<hh>:30:00 in "taken"
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 900})
            page.goto(_link(root, store))
            _wait_rows(page)
            _typed(page, "taken", "=", day)
            assert _count(page, 1) == 1
            page.close()
            page = browser.new_page(viewport={"width": 1500, "height": 900})
            page.goto(_link(root, store))
            _wait_rows(page)
            _typed(page, "taken", "<", day)
            assert _count(page, 12) == 12                # the 12 earlier days, not the day itself
        finally:
            browser.close()


@pytest.mark.parametrize("text", ["2024-2-10", "10/02/2024", "tomorrow", "2024-02-30"])
def test_a_typed_value_that_is_not_a_date_hints_and_filters_nothing(server, text):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 900})
            page.goto(_link(root, store))
            _wait_rows(page)
            _typed(page, "sampled", "<", text)
            page.wait_for_selector(f"{popover(TILE)} .az-date-hint", state="visible")
            assert "YYYY-MM-DD" in page.inner_text(f"{popover(TILE)} .az-date-hint")
            assert page.evaluate(f"() => {DT}.rows({{search: 'applied'}}).count()") == N_CELLS
            page.fill(f"{popover(TILE)} input.dtsb-value", CUT)       # a valid day: the hint goes, the filter applies
            page.wait_for_selector(f"{popover(TILE)} .az-date-hint", state="detached")
            assert _count(page, sum(d < CUT for d in DATES)) == sum(d < CUT for d in DATES)
        finally:
            browser.close()


REBUILD = """async ([builds]) => {
    const m = await import('/static/js/panels/table-utilities/table-data.js');
    const box = document.createElement('div');
    document.body.appendChild(box);
    const columns = [{type: 'obs', key: 'sampled', column: ''}];
    const data = await m.loadTableData({id: 'rebuild-x', title: 'x', columns}, 'cells');
    const notes = [];
    for (const bad of builds) {
        // fresh settings each time: a built table defines its own searchBuilderConfig
        const settings = {id: 'rebuild-x', title: 'x', columns: [...columns],
                          searchBuilderConfig: bad ? {criteria: [{condition: '<', data: 'sampled', origData: 'sampled',
                                                                  type: 'date', value: null}], logic: 'AND'} : undefined};
        m.initializeDataTable(box, data, settings, 'cells');
        notes.push(box.querySelectorAll('.az-filter-failed').length);
    }
    return notes;
}"""


def test_the_failed_filter_notice_does_not_stack_and_clears_when_the_filter_builds(server):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 900})
            page.goto(_link(root, store))
            _wait_rows(page)
            # a bad filter three times over, then a good one, then a bad one again, in one box
            notes = page.evaluate(REBUILD, [[True, True, True, False, True]])
            assert notes == [1, 1, 1, 0, 1], notes
            # and the notice's own call is idempotent
            again = page.evaluate("""async () => {
                const m = await import('/static/js/utils/search-builder.js');
                const box = document.createElement('div');
                for (let i = 0; i < 4; i++) m.failedFilterNotice(box, new Error('x'));
                return box.querySelectorAll('.az-filter-failed').length; }""")
            assert again == 1
        finally:
            browser.close()


BROKEN = [{"condition": "<", "data": "sampled", "origData": "sampled", "type": "date", "value": None}]
UNDO = f"{TAB} .table-undo"


def test_a_broken_saved_filter_leaves_a_working_editor_and_undo_steps_back_to_the_empty_one(server):
    root, store = server
    want = sum(d < CUT for d in DATES)
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 900})
            page.goto(_link(root, store, BROKEN, controls=True))
            _wait_rows(page)
            # the notice names what was dropped, and the filter editor is there, empty
            text = page.inner_text(f"{TAB} .az-filter-failed")
            assert "could not be applied" in text and "sampled <" in text and "cleared" in text, text
            open_filter(page, TILE)
            page.wait_for_selector(f"{popover(TILE)} .dtsb-add", state="visible")
            assert page.evaluate(f"() => {DT}.searchBuilder.getDetails().criteria || []").__len__() == 0
            assert _count(page, N_CELLS) == N_CELLS
            # the table filters normally again
            _typed(page, "sampled", "<", CUT)
            assert _count(page, want) == want
            assert page.query_selector(f"{TAB} .az-filter-failed") is None, "the rebuilt table is not the broken one"
            # Undo is one step back to the empty editor, which still works
            page.wait_for_function("(s) => { const b = document.querySelector(s); return b && !b.disabled; }", arg=UNDO)
            assert "change the filter" in page.get_attribute(UNDO, "title")
            page.click(UNDO)
            assert _count(page, N_CELLS) == N_CELLS
            page.wait_for_selector(f"{popover(TILE)} .dtsb-add", state="visible")
            _typed(page, "sampled", ">", CUT)
            assert _count(page, sum(d > CUT for d in DATES)) == sum(d > CUT for d in DATES)
        finally:
            browser.close()
