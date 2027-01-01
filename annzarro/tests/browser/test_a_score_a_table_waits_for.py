"""A Cell Table asks for the scores of its columns once it is in view, and takes them however they come.

A filter on a score holds the rows till the score is there. After a Refresh, and after a change of the subset, the table and a plot that takes its
filter show the cells that pass, whether the score comes before the table's other columns or after them; the table is built once for it, in the
order the user gave it. And a table below the window that is scrolled in asks for its scores, also where it first touched the window's edge.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import re

import anndata as ad
import pytest

from annzarro.tests.browser import test_gene_score_tables as tables
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import _set_subset, _sig, _url
from annzarro.tests.browser.test_names_that_are_one_number import SEEN
from annzarro.tests.browser.test_refresh_reads_the_file_again import _cells_turned, _first_cell, _score_in_file, scored  # noqa: F401  (scored: a fixture)
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

LIST = "gene-signature-Z"      # a panel that reads nothing of the cells
SCORES, COLUMNS = "**/data/gene_score*", "**/data/obs*"
HELD = f"() => !!document.querySelector('{tables.BOX}.az-score-held, {tables.BOX} .az-score-held')"
INFO = f"() => document.querySelector('{tables.BOX} .dataTables_info')?.textContent || ''"
CELLS = f"() => [...document.querySelectorAll('{tables.BOX} .dataTables_scrollBody tbody tr')].map((r) => [...r.cells].map((c) => c.textContent))"
IN_PLOT = """() => { const gd = document.querySelector('.tile[data-tile-id="cell-plot-C"] .js-plotly-plot');
    return ((gd && gd.data) || []).flatMap((t) => Array.from(t.customdata || [])).map((one) => String(Array.isArray(one) ? one[0] : one)).sort(); }"""
#: how often a table was put into its place since
BUILDS = f"""() => {{ window.__builds = 0; new MutationObserver((all) => {{ for (const one of all) for (const n of one.addedNodes)
    if (n.classList?.contains('dataTables_wrapper') || n.querySelector?.('.dataTables_wrapper')) window.__builds++; }}).observe(document.querySelector('{tables.BOX}'), {{ childList: true, subtree: true }}); }}"""
ORDER = f"() => $('{tables.BOX} .dataTables_scrollBody table').DataTable().order().map((one) => [...one].slice(0, 2))"
PLACE = "(id) => { const r = document.querySelector(`.tile[data-tile-id=\"${id}\"]`).getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; }"
#: scrolls whatever the tile stands in, by so much
SCROLL = """([id, by]) => { let box = document.querySelector(`.tile[data-tile-id="${id}"]`).parentElement;
    while (box && !(box.scrollHeight > box.clientHeight && /auto|scroll/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
    (box || document.scrollingElement).scrollBy({ top: by, behavior: 'instant' }); }"""
SHOWN = "async () => Array.from((await import('/static/js/data-manager.js')).DataManager.getCells())"
CANCEL = "async (id) => (await import('/static/js/utils/load-scope.js')).cancelLoads(document.getElementById('table-container-' + id), true)"
FORMULA = {"type": "derived", "key": "twice", "column": "", "formula": {"f": "$0 * 2", "of": [{"col": "obs_score_main"}], "text": "score * 2"}}
FRAMES = "() => new Promise((done) => { let n = 6; const one = () => (--n ? requestAnimationFrame(one) : done()); requestAnimationFrame(one); })"


def _passing(store):
    names = [str(name) for name in ad.read_zarr(store).obs_names]
    return sorted(name for name, score in zip(names, _score_in_file(store, "zscore_mean")[:, 1]) if score > 0)


def _filtered(page, scored, above=None, columns=(tables.OBS, tables.SCORE_COL)):  # noqa: F811
    above = above or {**tables.FILTERED, "value": ["0"]}
    name, plot = tables._plot()
    page.goto(_url(scored, [tables.TID, name], {tables.TID: tables._table(columns=columns, searchBuilderConfig={"logic": "AND", "criteria": [above]}), name: plot, tables.SIG: _sig()},
                   constants={"focusedCell": _first_cell(scored[1])}))
    _wait(page, lambda: page.evaluate(HELD), "the case: the table holds its rows, for its filter reads a column that is not there")


def _not_its_cost(request):
    """A request for values: what a score costs is asked by the same address."""
    return "estimate_only" not in (request.post_data or "")


def _answers(page):  # noqa: F811
    answered = []
    page.on("response", lambda r: answered.append(r.url) if "/data/gene_score" in r.url and r.status == 200 and _not_its_cost(r.request) else None)
    return answered


class _Held:
    """Requests that wait till they are let go."""
    def __init__(self, page, pattern):  # noqa: F811
        self.routes, self.on = [], True
        page.route(pattern, lambda route: self.routes.append(route) if self.on and _not_its_cost(route.request) else route.fallback())

    def let_go(self):
        self.on, routes, self.routes = False, self.routes, []
        for route in routes:
            try:
                route.continue_()
            except Exception:  # noqa: BLE001 -- the page gave this one up
                pass


def _come(page, change, comes):  # noqa: F811
    """``change`` is made, and the score comes before the table's other columns, or after them."""
    first, answered = comes.startswith("before"), _answers(page)
    held = _Held(page, COLUMNS if first else SCORES)
    change()
    _wait(page, lambda: bool(held.routes), "the case: what is to come last is held")
    if first:
        _wait(page, lambda: bool(answered), "the case: the score is there before the other columns")
        page.evaluate("() => new Promise((done) => setTimeout(done, 300))")
    else:
        page.evaluate("() => new Promise((done) => setTimeout(done, 1500))")      # the other columns, many times over
    held.let_go()


def _stands(page, n_due, due=None):  # noqa: F811
    try:
        _wait(page, lambda: not page.evaluate(HELD) and f"of {n_due()} entries" in page.evaluate(INFO) and (page.evaluate(IN_PLOT) == due if due else len(page.evaluate(IN_PLOT)) == n_due()),
              "the table and the plot show the cells that pass", timeout=20)
    finally:
        print("STANDS held", page.evaluate(HELD), "|", page.evaluate(INFO), "| in the plot", len(page.evaluate(IN_PLOT)), "| builds", page.evaluate("() => window.__builds"), "|", page.inner_text(tables.BOX)[-120:].replace("\n", " "))


@pytest.mark.parametrize("way", ["on its way", "failed"])
@pytest.mark.parametrize("condition, value", [("!=", ["0"]), ("null", [])], ids=["not", "empty"])
def test_a_filter_on_a_score_that_is_not_there_shows_no_cell_and_says_so(page, scored, condition, value, way):  # noqa: F811
    """Nothing is known of its cells: neither that they are not what is named, nor that they have no value."""
    slow = _Held(page, SCORES) if way == "on its way" else None
    if not slow:
        page.route(SCORES, lambda route: route.fulfill(status=500, json={"detail": "made to fail"}))
    _filtered(page, scored, {**tables.FILTERED, "condition": condition, "value": value})
    if slow:
        _wait(page, lambda: bool(slow.routes), "the case: the score is on its way")
    else:
        wait_until_settled(page)
    held_back = lambda: page.evaluate(SEEN, tables.BOX)[0] == 0 and "not applied" in page.evaluate(SEEN, tables.BOX)[1]      # noqa: E731
    _wait(page, held_back, "no row is seen, and the table says why")
    expect_stays(lambda: held_back() and not page.evaluate(IN_PLOT), "nothing may be drawn of a filter that knows nothing yet", page=page, seconds=1)


@pytest.mark.parametrize("comes", ["before the other columns", "after the other columns"])
def test_a_filter_on_a_score_that_failed_is_applied_after_a_refresh(page, scored, comes):  # noqa: F811
    _root, store = scored
    failing = [1]
    page.route(SCORES, lambda route: route.fulfill(status=500, json={"detail": "made to fail"}) if failing else route.fallback())
    _filtered(page, scored)
    wait_until_settled(page)
    page.evaluate(f"() => {{ $('{tables.BOX} .dataTables_scrollBody table').DataTable().order([1, 'desc']).draw(); }}")
    place = page.evaluate(f"() => {{ const box = document.querySelector('{tables.BOX} .dataTables_scrollBody'); box.scrollTop = 120; return box.scrollTop; }}")
    _cells_turned(store)
    failing.clear()
    page.evaluate(BUILDS)
    # the newest route is asked first: what is held here is held before the one above sees it
    _come(page, lambda: page.click("#refresh-dataset"), comes)
    due = _passing(store)
    _stands(page, lambda: len(due), due)
    expect_stays(lambda: page.evaluate("() => window.__builds") <= 1, "it is built once for the score, not again and again", page=page, seconds=1.5)
    print("ORDER", page.evaluate(ORDER), "PLACE", place, page.evaluate(f"() => document.querySelector('{tables.BOX} .dataTables_scrollBody').scrollTop"))
    assert page.evaluate(ORDER) == [[1, "desc"]], "in the order the user gave it"


@pytest.mark.parametrize("comes", ["before the other columns", "after the other columns"])
def test_a_filter_on_a_score_that_is_on_its_way_is_applied_after_a_change_of_the_subset(page, scored, comes):  # noqa: F811
    slow = _Held(page, SCORES)
    _filtered(page, scored)
    _wait(page, lambda: bool(slow.routes), "the case: the score of all cells is on its way")
    slow.on = False
    page.evaluate(BUILDS)
    _come(page, lambda: _set_subset(page, True, 30), comes)
    names = set(page.evaluate(SHOWN))
    assert len(names) == 30, "the case: other cells are shown"
    _stands(page, lambda: len(page.evaluate(IN_PLOT)) or -1)
    assert set(page.evaluate(IN_PLOT)) <= names
    expect_stays(lambda: page.evaluate("() => window.__builds") <= 1, "it is built once for the score, not again and again", page=page, seconds=1.5)


@pytest.mark.parametrize("change", ["other cells", "a Refresh"])
@pytest.mark.parametrize("column", ["a column of the dataset", "a formula over it"])
def test_a_filter_on_a_column_that_failed_is_applied_once_it_is_read_with_other_rows(page, scored, column, change):  # noqa: F811
    _root, store = scored
    own, failing = column.startswith("a column"), [1]
    page.route(COLUMNS, lambda route: route.fulfill(status=500, json={"detail": "made to fail"}) if failing and re.search(r"=score(&|$)", route.request.url) else route.fallback())
    above = {"condition": ">", "type": "num", "value": ["29.5" if own else "59"], **({"data": "score", "origData": "obs_score_main"} if own else {"data": "twice", "origData": "derived_twice_main"})}
    _filtered(page, scored, above, (tables.OBS,) if own else (tables.OBS, FORMULA))
    wait_until_settled(page)
    failing.clear()
    page.evaluate(BUILDS)
    if change == "other cells":
        _set_subset(page, True, 30)
    else:
        page.click("#refresh-dataset")
    _wait(page, lambda: len(page.evaluate(SHOWN)) == (30 if change == "other cells" else 60), "the case: these cells are shown")
    of = ad.read_zarr(store).obs["score"]
    due = lambda: sorted(name for name in page.evaluate(SHOWN) if of[name] > 29.5)      # noqa: E731
    _wait(page, lambda: page.evaluate(IN_PLOT) == due(), "the plot shows the cells that pass", timeout=20)
    _stands(page, lambda: len(due()), due())
    expect_stays(lambda: page.evaluate("() => window.__builds") <= 1, "it is built once for the column, not again and again", page=page, seconds=1.5)


def test_a_filter_on_a_score_is_applied_by_load_after_a_change_that_was_canceled(page, scored):  # noqa: F811
    slow = _Held(page, SCORES)
    _filtered(page, scored)
    _wait(page, lambda: bool(slow.routes), "the case: the score of all cells is on its way")
    slow.on, held, answered = False, _Held(page, COLUMNS), _answers(page)
    _set_subset(page, True, 30)
    _wait(page, lambda: bool(held.routes) and bool(answered), "the case: the score of the new cells is there, the other column is read")
    page.evaluate(CANCEL, tables.TID)
    page.click(f"[data-coverage-for$='-for-table-container-{tables.TID}'] .ps-tag[data-tag='cancelled']")
    page.click(f"[data-coverage-for$='-for-table-container-{tables.TID}'] .ps-pop[data-pop='cancelled'] [data-ps-action='redraw']")
    held.let_go()
    names = set(page.evaluate(SHOWN))
    assert len(names) == 30, "the case: other cells are shown"
    _stands(page, lambda: len(page.evaluate(IN_PLOT)) or -1)
    assert set(page.evaluate(IN_PLOT)) <= names


def test_a_table_that_touched_the_windows_edge_asks_for_its_scores_once_it_is_scrolled_in(page, scored):  # noqa: F811
    _root, store = scored
    page.add_init_script("Element.prototype.scrollIntoView = () => {};")      # the page brings a new panel into view: here the row scrolls
    asked = []
    page.on("request", lambda r: asked.append(r.url) if "/data/gene_score" in r.url else None)
    panels = {tables.TID: tables._table(columns=(tables.OBS, tables.SCORE_COL, tables.MEAN_COL)), tables.SIG: _sig(), LIST: {"id": LIST, "title": "A list", "genes": []}}
    page.goto(_url(scored, [LIST], panels, constants={"focusedCell": _first_cell(store)}))
    page.wait_for_function("() => /[0-9]/.test(document.getElementById('cell-count').textContent)")
    wait_until_settled(page)
    page.evaluate("(id) => { window.PanelManager.reopenClosedPanel(id); }", tables.TID)      # it is put below the list
    _wait(page, lambda: bool(page.evaluate(CELLS)), "the table has its rows")
    top, _bottom, height = page.evaluate(PLACE, tables.TID)
    print("PLACE", top, height)
    page.evaluate(SCROLL, [tables.TID, top - height])
    page.evaluate(FRAMES)
    top, _bottom, height = page.evaluate(PLACE, tables.TID)
    assert top == height and not asked, f"the case: the tile touches the window's edge, {top} of {height}, and is not in view: {len(asked)}"
    page.evaluate(SCROLL, [tables.TID, 300])
    _wait(page, lambda: (rows := page.evaluate(CELLS)) and all(cell.strip() and "…" not in cell for row in rows for cell in row), "every cell of the table has its value", timeout=15)
    assert asked
