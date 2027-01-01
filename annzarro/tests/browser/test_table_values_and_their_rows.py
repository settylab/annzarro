"""A table whose cells change while a column of the dataset is slow: a grouping's and a score's column stand beside the names of their own cells at
every moment, on screen, sorted, filtered, in the plot that takes the filter and in the CSV; also after Cancel, and in a table built anew then.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import copy
import csv
import itertools
import os
import shutil

import numpy as np
import pytest

from annzarro.tests.browser import test_condition_names as _names
from annzarro.tests.browser.loading_helpers import table_action
from annzarro.tests.browser.table_columns import add_column
from annzarro.tests.browser.test_condition_at_rest import CELLS
from annzarro.tests.browser.test_condition_names import DATA, DRAWN, GA, LINE, PL, TA, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_other_cells import OF_KIND, PART, READY, browser  # noqa: F401
from annzarro.tests.browser.test_condition_refused import PLACED
from annzarro.tests.browser.test_gene_score_plots import SIG, _sig, _url
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_table_groups_changed import _change
from annzarro.tests.browser.waits import expect_stays

NAMES, KIND = np.asarray(DATA.obs_names).astype(str), DATA.obs["kind"].astype(str).to_numpy()
TWO, HALF = "T <new>", [{"n": 600, "seed": seed} for seed in (0, 1)]           # two parts of one size: no length tells them apart
GROUPING, SCORE = {"type": "cell-group", "key": GA, "column": ""}, {"type": "gene-score", "key": SIG, "column": "mean", "label": "T cell score"}
WORDS, DEPTH = {"type": "obs", "key": "words", "column": ""}, {"type": "obs", "key": "depth", "column": ""}
#: of a column of the dataset and a score, both in the table
FORMULA = {"type": "derived", "key": "sum", "column": "", "formula": {"f": "$0 + $1", "of": [{"col": "obs_depth_main"}, {"col": f"gene-score_{SIG}_mean__of_X"}], "text": "depth + score"}}
#: what the table says: of every row its cell and its first column, as it is exported and as it is on screen, and whether it passes
SAYS = """() => { const d = window.jQuery && jQuery('.dataTables_scrollBody table').length ? jQuery('.dataTables_scrollBody table').DataTable() : null; if (!d) return null;
    const passing = new Set(d.rows({ search: 'applied' }).indexes().toArray());
    return d.rows().indexes().toArray().map((i) => [String(d.cell(i, 0).data()), d.cell(i, window.__at || 1).render('export'), d.cell(i, window.__at || 1).node()?.textContent ?? null, passing.has(i), d.cell(i, window.__at || 1).render('display')]); }"""
COUNT = "(n) => window.jQuery && jQuery('.dataTables_scrollBody table').length > 0 && jQuery('.dataTables_scrollBody table').DataTable().rows().count() === n"
#: the rows are of the cells the page shows (two parts can have one size)
OF_PAGE = """async (n) => { const t = window.jQuery && jQuery('.dataTables_scrollBody table'); if (!t || !t.length) return false; const d = t.DataTable();
    const cells = Array.from((await import('/static/js/data-manager.js')).DataManager.getCells() || [], String);
    return cells.length === n && d.rows().count() === n && cells.every((name, i) => String(d.cell(i, 0).data()) === name); }"""
SORT = "(way) => { jQuery('.dataTables_scrollBody table').DataTable().order([window.__at || 1, way]).draw(); }"
#: the cells that the page's address names, None for every one
NAMED = """async () => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(window.location);
    return (link && link.payload ? await deep.decodeViewPayload(link.payload) : {}).subset ?? null; }"""
#: what a press left behind: the button, whether it has the focus, and the page's words
AT_THE_PRESS = """(id) => { const b = document.getElementById(id); return { button: !!b, disabled: b?.disabled, title: b?.title, focus: document.activeElement?.id,
    says: document.body.innerText.replace(/\\s+/g, ' ').slice(0, 1500) }; }"""
CANCEL = "async (id) => (await import('/static/js/utils/load-scope.js')).cancelLoads(document.getElementById('table-container-' + id), true)"


def _open(page, served, column, start=None, filtered=True, more=()):
    grouping = column is GROUPING
    cond = {"condition": "=", "data": "Grouping 1", "origData": f"cell-group_{GA}_main", "type": "string", "value": [TWO]} if grouping else \
        {"condition": ">", "data": "T cell score", "origData": f"gene-score_{SIG}_mean", "type": "num", "value": ["0.4"]}
    page.add_init_script(f"window.__at = {4 if column is FORMULA else 1};")
    page.goto(_url(served, [TA, PL], {
        TA: {"id": TA, "title": "Table 1", "columns": [*([DEPTH, WORDS, {**SCORE, "layer": "X"}, FORMULA] if column is FORMULA else [column, WORDS]), *more], **({"searchBuilderConfig": {"logic": "AND", "criteria": [cond]}} if filtered else {})},
        GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [OF_KIND]}, SIG: _sig(tuple(DATA.var_names[:2])),
        PL: {"id": PL, "title": "Plot 1", "z": None, "x": {"type": "obs", "key": "pseudotime", "column": ""}, "y": {"type": "obs", "key": "depth", "column": ""},
             "color": {"type": "none", "key": "", "column": ""}, "tableFilter": TA, "removeNonTableEntries": True}}, **({"subset": start} if start else {})), wait_until="commit")


class Slow:
    """The answers of the dataset's column "words" wait while `on`."""

    def __init__(self, page):
        self.page, self.on, self.held = page, False, []
        page.route("**/api/v1/data/obs?*", self._route)

    def _route(self, route):
        self.held.append(route) if self.on and "words" in route.request.url else route.continue_()

    def wait(self, n=1):
        until(self.page, "() => true")
        for _ in range(4000):
            if len(self.held) >= n:
                return
            self.page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
        raise AssertionError("the column was not asked for")

    def go(self):
        self.on = False
        for route in self.held:
            try:
                route.continue_()
            except Exception:  # noqa: BLE001 -- the page gave this one up
                pass
        self.held = []


def _own(page, column, truth, filtered=True, empty=False):
    """Each value beside its own cell's name, on screen too, and the rows that pass are the ones whose own value passes."""
    says = page.evaluate(SAYS)
    wrong = [(name, value, truth[name]) for name, value, *_ in says if value != truth[name] and not (empty and value == "")]
    assert not wrong, (len(wrong), len(says), wrong[:4], page.evaluate(WITHOUT, TA))
    seen = [(name, shown, display) for name, _, shown, _, display in says if shown is not None and shown not in (_plain(display), "–", "…", *(["computing…"] if empty else []))]
    assert not seen, seen[:4]
    if filtered:
        due = {name for name, value, *_ in says if (value == TWO if column is GROUPING else float(value) > 0.4)}
        assert {name for name, _, _, passing, _ in says if passing} == due
    return says


def _plain(html):
    return html.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").replace("&quot;", '"')


def _settled(page, column, truth, n, tmp_path, filtered=True):
    until(page, OF_PAGE, n)
    until(page, READY)
    says = _own(page, column, truth, filtered)
    due = {name for name, _, _, passing, _ in says if passing}
    until(page, DRAWN, int(np.isin(NAMES, list(due))[PLACED].sum()))
    try:
        with page.expect_download() as got:
            page.click(f"#export-csv-{TA}")
    except Exception as error:
        raise AssertionError(f"no file came; the page: {page.evaluate(AT_THE_PRESS, f'export-csv-{TA}')}") from error
    got.value.save_as(tmp_path / "t.csv")
    with open(tmp_path / "t.csv", newline="") as f:
        lines = list(csv.reader(f))[1:]
    assert {line[0] for line in lines} == due
    assert all((line[1] if column is GROUPING else float(line[4 if column is FORMULA else 1])) == truth[line[0]] for line in lines)


#: what the columns of the table that have no values say
WITHOUT = """async (id) => (await import('/static/js/panels/table-utilities/table-columns.js')).TableColumns.entries(id)
    .filter((e) => !(e.snap && (e.snap.values || e.snap.codes))).map((e) => [e.key, e.deferred, e.snap?.state, e.snap?.message || e.snap?.detail])"""


class Truths(dict):
    """Every cell's own value: the file's group, and the numbers as a table that was opened with every cell has them."""

    def __init__(self, browser, served):
        super().__init__({"cell-group": dict(zip(NAMES, KIND))})
        self.browser, self.served = browser, served

    def __missing__(self, kind):
        page = self.browser.new_page(viewport={"width": 1500, "height": 1000})
        _open(page, self.served, next(c for c in (SCORE, FORMULA) if c["type"] == kind), filtered=False)
        until(page, COUNT, len(NAMES))
        until(page, READY)
        without = page.evaluate(WITHOUT, TA)
        self[kind] = {name: value for name, value, *_ in page.evaluate(SAYS)}
        page.close()
        assert not without and len(set(self[kind].values())) > 20, without
        return self[kind]


@pytest.fixture(scope="module")
def truths(browser, served):
    return Truths(browser, served)


def _ready(page, column, truth, n=len(NAMES), filtered=True):
    """The table as it was opened, its values there."""
    until(page, COUNT, n)
    until(page, "() => jQuery('.dataTables_scrollBody table').DataTable().cell(0, window.__at || 1).render('export') !== ''")
    until(page, READY)
    # as it is opened the values can be there up to two seconds before the screen has them (WebKit); longer than five falls here
    until(page, "() => !/computing…/.test(document.querySelector('.dataTables_scrollBody table')?.textContent ?? 'computing…')", timeout=5.0)
    assert len(_own(page, column, truth, filtered)) == n


def _shown(part):
    return len(NAMES) if part is None else 600 if part in HALF else int(DATA.obs["clusters"].astype(str).isin(["0", "1"]).sum())


def _asked(page, column):
    """The new cells' values are there: without this the rows below would hold for a provider that is only slow."""
    until(page, "async ([id, n]) => { const { TableColumns } = await import('/static/js/panels/table-utilities/table-columns.js'); const e = TableColumns.entries(id).find((x) => x.column.type !== 'obs');"
                " const s = e.handle.read(); return (s.codes || s.values || []).length === n; }", [TA, page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length")])


@pytest.mark.parametrize("column", [GROUPING, SCORE, FORMULA], ids=["a grouping", "a score", "a formula"])
@pytest.mark.parametrize("change", ["to a part", "to every cell", "to a part of the same size"])
def test_while_the_cells_change_each_value_stands_beside_its_own_cell(page, served, tmp_path, truths, column, change):
    slow, truth = Slow(page), truths[column["type"]]
    start, to = {"to a part": (None, PART), "to every cell": (PART, None), "to a part of the same size": HALF}[change]
    filtered = column is not FORMULA
    _open(page, served, column, start, filtered)
    _ready(page, column, truth, _shown(start), filtered)
    before = {name for name, *_ in page.evaluate(SAYS)}
    slow.on = True
    page.evaluate(CELLS, to)
    slow.wait()
    _asked(page, column)
    for way in ("asc", "desc"):
        page.evaluate(SORT, way)
        assert {name for name, *_ in _own(page, column, truth, filtered)} == before, "the rows of before stand"
    expect_stays(lambda: _own(page, column, truth, filtered) is not None, "a value of the new cells would come by itself, at no event of the table", page=page)
    slow.go()
    _settled(page, column, truth, _shown(to), tmp_path, filtered)
    if to in HALF:
        assert {name for name, *_ in page.evaluate(SAYS)} != before


BOX = f"#table-container-{TA}"


def _words_own(page):
    """The dataset's own column too: the cell's value, or none where it has stopped."""
    own = dict(zip(NAMES, DATA.obs["words"].astype(str)))
    says = page.evaluate("() => { const d = jQuery('.dataTables_scrollBody table').DataTable(); return d.rows().indexes().toArray().map((i) => [String(d.cell(i, 0).data()), d.cell(i, 2).render('export')]); }")
    wrong = [(name, value, own[name]) for name, value in says if value not in (own[name], "")]
    assert not wrong, (len(wrong), len(says), wrong[:4])
    return [value for _, value in says]


def _press(page, then, column, at="words"):
    if then == "Retry at the column":
        page.locator(f"{BOX} .dataTables_scrollHead th", has_text=at).locator(".az-col-more").click()
        page.click("[data-popover='column-menu'] [data-op='retry']")
    elif then == "Load":
        page.click(f"[data-coverage-for$='-for-table-container-{TA}'] .ps-tag[data-tag='cancelled']")
        page.click(f"[data-coverage-for$='-for-table-container-{TA}'] .ps-pop[data-pop='cancelled'] [data-ps-action='redraw']")
    elif then == "a column more":           # the table is built anew, for the cells the page shows
        add_column(page, TA, "tick", "gaps")
    elif then == "another part":
        page.evaluate(CELLS, HALF[1])
    elif then == "a Refresh":
        page.click("#refresh-dataset")
    elif then == "closed and opened":
        page.evaluate("(id) => window.PanelManager.closePanel(id)", TA)
        until(page, "(id) => !document.getElementById('table-container-' + id)", TA)
        page.click(f'.panel-closed-btn[data-id="{TA}"]')
    else:
        page.reload(wait_until="commit")


@pytest.mark.parametrize("column", [GROUPING, SCORE, FORMULA], ids=["a grouping", "a score", "a formula"])
@pytest.mark.parametrize("then", ["another part", "a column more", "Load", "Load, canceled too", "a Refresh", "closed and opened", "a reload"])
def test_after_a_cancel_no_cell_has_the_value_of_another(page, served, tmp_path, truths, column, then):
    slow, truth = Slow(page), truths[column["type"]]
    _open(page, served, column, filtered=False)
    _ready(page, column, truth, filtered=False)
    slow.on = True
    page.evaluate(CELLS, HALF[0])
    slow.wait()
    _asked(page, column)
    page.evaluate(CANCEL, TA)
    until(page, READY)
    page.evaluate(SORT, "desc")
    assert len(_own(page, column, truth, filtered=False)) == len(NAMES)
    assert "" not in _words_own(page), "the rows stand whole"
    files = []
    took = lambda download: files.append(download)      # noqa: E731  one function, to take it away again
    page.on("download", took)
    page.click(f"#export-csv-{TA}", timeout=5000)
    until(page, "() => /Not downloaded/.test(document.body.innerText) && /The table shows the cells chosen before/.test(document.body.innerText)")
    expect_stays(lambda: not files, "a file that is refused comes at no event", page=page)
    page.remove_listener("download", took)
    assert not page.query_selector(f"{BOX} .ps-tag[data-tag='score'], [data-coverage-for$='-for-table-container-{TA}'] .ps-tag[data-tag='score']"), "no column says that it was stopped"
    if then == "Load, canceled too":      # the old rows, with nothing of the new
        then = "Load"
        slow.held = []
        _press(page, then, column)
        slow.wait()
        page.evaluate(CANCEL, TA)
        until(page, READY)
        assert len(_own(page, column, truth, filtered=False)) == len(NAMES)
        assert "" not in _words_own(page)
    slow.go()
    _press(page, then, column)
    n = 600
    if then == "a reload":      # it opens the cells that the page's own address names: these, once they are written there, else every one
        until(page, "async () => { const { DataManager } = await import('/static/js/data-manager.js'); return !DataManager.isOpening() && (DataManager.getCells() || []).length > 0; }")
        n = (page.evaluate(NAMED) or {}).get("n", len(NAMES))
        assert n in (600, len(NAMES)), n
    _settled(page, column, truth, n, tmp_path, filtered=False)
    assert "" not in _words_own(page)


@pytest.mark.parametrize("then", ["Load", "Retry at the column"])
def test_a_column_that_fails_for_a_reason_of_its_own_holds_up_no_other(page, served, truths, then):
    slow, truth, asked = Slow(page), truths["cell-group"], []

    def fail(route):
        asked.append(route.request.url)
        route.fulfill(status=500, body="{}")
    page.route(lambda url: "/api/v1/data/obs?" in url and "partly" in url, fail)
    _open(page, served, GROUPING, filtered=False, more=[{"type": "obs", "key": "partly", "column": ""}])
    _ready(page, GROUPING, truth, filtered=False)
    slow.on = True
    page.evaluate(CELLS, HALF[0])
    slow.wait()
    page.evaluate(CANCEL, TA)
    until(page, READY)
    slow.go()
    before = len(asked)
    _press(page, then, GROUPING, at="partly")
    until(page, OF_PAGE, 600)
    until(page, READY)
    assert len(asked) > before, "asked again"
    _own(page, GROUPING, truth, filtered=False)
    assert "" not in _words_own(page)
    assert page.get_attribute(f"#export-csv-{TA}", "title") == "'partly' has failed: retry it, or remove the column to export"


@pytest.mark.parametrize("column", [GROUPING, SCORE], ids=["a grouping", "a score"])
def test_two_changes_the_first_of_which_never_lands(page, served, tmp_path, truths, column):
    slow, truth = Slow(page), truths[column["type"]]
    _open(page, served, column)
    _ready(page, column, truth)
    slow.on = True
    for i, part in enumerate(HALF):
        page.evaluate(CELLS, part)
        slow.wait(i + 1)
        _asked(page, column)
        page.evaluate(SORT, ("asc", "desc")[i])
        assert len(_own(page, column, truth)) == len(NAMES)
    slow.go()
    _settled(page, column, truth, 600, tmp_path)


def test_a_group_renamed_while_its_column_waits_has_its_new_name_with_the_new_rows(page, served, tmp_path, truths):
    slow, truth = Slow(page), truths["cell-group"]
    _open(page, served, GROUPING, filtered=False)
    _ready(page, GROUPING, truth, filtered=False)
    slow.on = True
    page.evaluate(CELLS, HALF[0])
    slow.wait()
    _asked(page, GROUPING)
    _change(page, {"partitionings": [{**OF_KIND, "labels": {"c:B": "C"}}]})
    expect_stays(lambda: len(_own(page, GROUPING, truth, filtered=False)) == len(NAMES), "old names for old rows: nothing is to happen", page=page)
    slow.go()
    _settled(page, GROUPING, {name: "C" if value == "B" else value for name, value in truth.items()}, 600, tmp_path, filtered=False)


def test_a_condition_goes_by_the_names_the_groups_were_given_while_the_cells_changed(page, served, tmp_path, truths):
    slow, truth = Slow(page), truths["cell-group"]
    _open(page, served, GROUPING)
    _ready(page, GROUPING, truth)
    slow.on = True
    page.evaluate(CELLS, HALF[0])
    slow.wait()
    _asked(page, GROUPING)
    _change(page, {"partitionings": [{**OF_KIND, "labels": {f"c:{TWO}": "Z", "c:B": TWO}}]})
    slow.go()
    _settled(page, GROUPING, {name: {TWO: "Z", "B": TWO}.get(value, value) for name, value in truth.items()}, 600, tmp_path)


def _turned():
    """The same cells and values, the last cell first."""
    data = copy.copy(DATA)
    data.obs, data.obs_names = DATA.obs.iloc[::-1], list(DATA.obs_names)[::-1]
    data.x, data.logged, data.counts = (m[::-1].copy() for m in (DATA.x, DATA.logged, DATA.counts))
    data.obsm = {key: m[::-1].copy() for key, m in DATA.obsm.items()}
    data.obsp = DATA.obsp[::-1][:, ::-1]
    return data


@pytest.fixture
def own_file(tmp_path_factory):
    """A server with a file of its own, which a row may write anew."""
    original = _names._focus._make_store
    _names._focus._make_store = _names._store
    try:
        proc, root, store = _names._focus._serve(tmp_path_factory)
    finally:
        _names._focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.mark.parametrize("column", [GROUPING, SCORE], ids=["a grouping", "a score"])
@pytest.mark.parametrize("then", ["it comes", "Load"])
def test_a_file_written_anew_with_its_cells_in_another_order(page, own_file, monkeypatch, tmp_path, truths, column, then):
    slow, truth, store = Slow(page), truths[column["type"]], str(own_file[1])
    _open(page, own_file, column, filtered=False)
    _ready(page, column, truth, filtered=False)
    monkeypatch.setattr(_names, "DATA", _turned())
    _names._store(store + ".new")
    os.rename(store, store + ".old")
    os.rename(store + ".new", store)
    shutil.rmtree(store + ".old")
    slow.on = True
    page.click("#refresh-dataset")
    slow.wait()
    until(page, "async (name) => (await import('/static/js/data-manager.js')).DataManager.getCells()[0] === name", NAMES[-1])
    expect_stays(lambda: len(_own(page, column, truth, filtered=False, empty=True)) in (0, len(NAMES)), "a value of the new order would come by itself, at no event of the table", page=page)
    if then != "it comes":
        page.evaluate(CANCEL, TA)
        until(page, READY)
        _own(page, column, truth, filtered=False, empty=True)
        _words_own(page)
        page.locator(f"{BOX} .dataTables_scrollHead th", has_text="words").locator(".az-col-more").click()
        page.wait_for_selector("[data-popover='column-menu'] [data-op]")
        assert not page.query_selector("[data-popover='column-menu'] [data-op='retry']"), "every column has its values: the way on is the table's own Load"
        page.keyboard.press("Escape")
        page.wait_for_selector("[data-popover='column-menu']", state="detached")
    slow.go()
    if then != "it comes":
        _press(page, then, column)
    _settled(page, column, truth, len(NAMES), tmp_path, filtered=False)
    assert "" not in _words_own(page)


def test_retry_in_a_table_of_the_pages_cells_reads_that_one_column(page, served, tmp_path, truths):
    slow, truth, asked = Slow(page), truths["cell-group"], []
    slow.on = True
    _open(page, served, GROUPING, filtered=False, more=[DEPTH])
    slow.wait()
    until(page, "async (id) => { const left = await (" + WITHOUT + ")(id); return left.length === 1 && left[0][0].includes('words'); }", TA)          # the others have come
    page.evaluate("async (id) => (await import('/static/js/panels/table-utilities/table-columns.js')).TableColumns.cancel(id)", TA)      # as the strip's Cancel does
    until(page, READY)
    slow.go()
    page.on("request", lambda request: asked.append(request.url) if "/api/v1/data/obs?" in request.url or "/data/cell_groups" in request.url else None)
    _press(page, "Retry at the column", GROUPING)
    _settled(page, GROUPING, truth, len(NAMES), tmp_path, filtered=False)
    assert "" not in _words_own(page)
    assert all("words" in url for url in asked), asked           # none where the answer had come after all


def test_a_filter_set_after_a_cancel_goes_by_the_values_of_the_rows_that_stand(page, served, tmp_path, truths):
    slow, truth = Slow(page), truths["cell-group"]
    _open(page, served, GROUPING, filtered=False)
    _ready(page, GROUPING, truth, filtered=False)
    slow.on = True
    page.evaluate(CELLS, HALF[0])
    slow.wait()
    _asked(page, GROUPING)
    page.evaluate(CANCEL, TA)
    until(page, READY)
    page.evaluate("(c) => jQuery('.dataTables_scrollBody table').DataTable().searchBuilder.rebuild({ logic: 'AND', criteria: [c] })",
                  {"condition": "=", "data": "Grouping 1", "origData": f"cell-group_{GA}_main", "type": "string", "value": [TWO]})
    until(page, "(n) => jQuery('.dataTables_scrollBody table').DataTable().rows({ search: 'applied' }).count() === n", int((KIND == TWO).sum()))
    assert len(_own(page, GROUPING, truth)) == len(NAMES)
    slow.go()
    _press(page, "Load", GROUPING)
    _settled(page, GROUPING, truth, 600, tmp_path)


@pytest.mark.parametrize("meanwhile", ["nothing else", "a group gets another name"])
@pytest.mark.parametrize("how", ["a Refresh that fails", "another dataset that fails", "another dataset and back"])
def test_a_table_has_every_value_after_an_opening_that_did_not_come(page, own_file, tmp_path, truths, how, meanwhile):
    """The genes of the dataset being opened wait: its cells are there, and the page goes back to the one before."""
    truth, store, held, on = truths["cell-group"], str(own_file[1]), [], [True]
    other = os.path.join(os.path.dirname(store), "beside.zarr")
    shutil.copytree(store, other)
    _open(page, own_file, GROUPING, filtered=False, more=[DEPTH])
    _ready(page, GROUPING, truth, filtered=False)
    page.route("**/api/v1/data/genes*", lambda route: held.append(route) if on[0] else route.continue_())
    opens = "(p) => { window.annzarro.openDataset(p).catch(() => {}); }"
    page.click("#refresh-dataset") if "Refresh" in how else page.evaluate(opens, other)
    for _ in range(4000):
        if held:
            break
        page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    assert held, "the case: the dataset is being opened"
    if "a group" in meanwhile:
        _change(page, {"partitionings": [{**OF_KIND, "labels": {"c:B": "C"}}]})
    expect_stays(lambda: _own(page, GROUPING, truth, filtered=False, empty=True) is not None, "a value would come by itself, at no event of the table", page=page)
    on[0] = False
    if "back" in how:
        page.evaluate(opens, store)
    for route in held:
        try:
            route.fulfill(status=500, content_type="application/json", body='{"error": "unreadable"}') if "fails" in how else route.continue_()
        except Exception:  # noqa: BLE001 -- the page gave this one up
            pass
    until(page, "async (p) => { const { DataManager } = await import('/static/js/data-manager.js'); return DataManager.getCurrentDataset() === p && !DataManager.isOpening?.(); }", store)
    until(page, OF_PAGE, len(NAMES))
    if "a group" in meanwhile:
        truth = {name: "C" if value == "B" else value for name, value in truth.items()}
        until(page, "() => { const d = jQuery('.dataTables_scrollBody table').DataTable(); return d.rows().indexes().toArray().some((i) => d.cell(i, 1).render('export') === 'C'); }")
    _settled(page, GROUPING, truth, len(NAMES), tmp_path, filtered=False)
    assert "" not in _words_own(page)


@pytest.mark.parametrize("how, comes", [*itertools.product(["another dataset that fails", "a Refresh that fails"], ["while it opens", "after it"]),
                                        ("a Refresh that fails", "never, the user stopped the table"), ("a Refresh that fails", "while it hangs, and the user stops the table")])
def test_a_part_chosen_before_an_opening_that_does_not_come_has_its_rows_without_a_press(page, own_file, tmp_path, truths, how, comes):
    """The table still reads the part as the opening begins; the page has other cells, or none, until it has given up."""
    truth, store, held, slow = truths["cell-group"], str(own_file[1]), [], Slow(page)
    other = os.path.join(os.path.dirname(store), "beside.zarr")
    shutil.copytree(store, other)
    _open(page, own_file, GROUPING, filtered=False)
    _ready(page, GROUPING, truth, filtered=False)
    slow.on = True
    page.evaluate(CELLS, HALF[0])
    slow.wait()
    _asked(page, GROUPING)
    if "stopped" in comes:
        page.evaluate(CANCEL, TA)
        until(page, READY)
        slow.go()
    part = page.evaluate("async () => { window.__part = (await import('/static/js/data-manager.js')).DataManager.cellsHeld(); return window.__part.length; }")
    on = [True]
    page.route("**/api/v1/data/genes*", lambda route: held.append(route) if on[0] else route.continue_())
    page.click("#refresh-dataset") if "Refresh" in how else page.evaluate("(p) => { window.annzarro.openDataset(p).catch(() => {}); }", other)
    until(page, "async () => (await import('/static/js/data-manager.js')).DataManager.cellsHeld() !== window.__part")
    for _ in range(4000):
        if held:
            break
        page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    assert held, "the case: the dataset is being opened"
    if comes.startswith("while it"):
        slow.go()
        expect_stays(lambda: _own(page, GROUPING, truth, filtered=False, empty=True) is not None, "values would come by themselves, at no event of the table", page=page)
    if "hangs" in comes:
        page.evaluate(CANCEL, TA)
        page.wait_for_selector(f"[data-coverage-for$='-for-table-container-{TA}'] .ps-tag[data-tag='cancelled']")
        assert len(_own(page, GROUPING, truth, filtered=False)) == len(NAMES)
        assert "" not in _words_own(page), "one press, and the rows of before stand whole"
    on[0] = False
    for route in held:
        try:
            route.fulfill(status=500, content_type="application/json", body='{"error": "unreadable"}')
        except Exception:  # noqa: BLE001 -- the page gave this one up
            pass
    until(page, "async () => { const { DataManager } = await import('/static/js/data-manager.js'); return DataManager.cellsHeld() === window.__part && !DataManager.isOpening?.(); }")
    if comes == "after it":
        slow.go()
    if "the user stop" in comes:          # it stands as the user left it
        until(page, READY)
        assert len(_own(page, GROUPING, truth, filtered=False)) == len(NAMES)
        _press(page, "Load", GROUPING)
    _settled(page, GROUPING, truth, part, tmp_path, filtered=False)
    assert "" not in _words_own(page)
