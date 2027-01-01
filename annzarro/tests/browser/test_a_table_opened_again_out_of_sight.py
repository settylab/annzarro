"""A table closed and opened again while nothing of it is in the window: it, and what depends on it, is right once it is scrolled to.

The columns a table's filter reads (a cell grouping, a gene score, a group's statistic of each gene) are computed for a closed table when something
in the window that takes its filter needs them, and for an open one when it is in the window itself too. A table that is opened takes over the
columns read while it was closed: from then on they follow the open table's rule and its tile of now, and nothing is computed that nobody looks at.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json

import numpy as np
import pytest

from annzarro.tests.browser.test_condition_at_rest import CELLS
from annzarro.tests.browser.test_condition_names import DATA, DRAWN, GA, PL, TA, browser, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_other_cells import OF_KIND, READY
from annzarro.tests.browser.test_condition_refused import PLACED
from annzarro.tests.browser.test_gene_score_plots import SIG, _sig, _url
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.waits import expect_stays

TB, TG, PG, OF, PC, PLAIN = "cell-table-B", "gene-table-G", "gene-plot-G", "cell-grouping-O", "cell-plot-C", "cell-plot-Z"
NAMES, KIND = np.asarray(DATA.obs_names).astype(str), DATA.obs["kind"].astype(str).to_numpy()
DEPTH = {"type": "obs", "key": "depth", "column": ""}
GROUPING, SCORE = {"type": "cell-group", "key": GA, "column": ""}, {"type": "gene-score", "key": SIG, "column": "mean", "label": "T cell score"}
STAT = {"type": "group-stat", "key": GA, "column": '["c:B"]', "stat": "mean", "layer": "logged", "groupWas": ["B"], "label": "Grouping 1"}
#: of each kind of column, a condition that some rows pass and some do not
PASS = {"cell-group": ("!=", "string", "B"), "gene-score": (">", "num", "0.4"), "group-stat": (">", "num", "0.1")}
AXES = {"z": None, "x": {"type": "obs", "key": "pseudotime", "column": ""}, "y": {"type": "obs", "key": "depth", "column": ""}}
NO_COLOR = {"type": "none", "key": "", "column": ""}
PARTS = [{"n": 400, "seed": 0}, {"n": 500, "seed": 1}, {"n": 450, "seed": 2}]

#: the page brings no panel into the window by itself: here the test alone scrolls. And each observer of a tile is kept, with what it looks at
START = """() => { const own = Element.prototype.scrollIntoView; window.__show = (el) => own.call(el, { block: 'center', behavior: 'instant' }); Element.prototype.scrollIntoView = () => {};
    const Own = window.IntersectionObserver; window.__watching = [];
    window.IntersectionObserver = class extends Own {
        constructor(fn, how) { super(fn, how); this.of = new Set(); window.__watching.push(this); }
        observe(el) { this.of.add(el); super.observe(el); }
        unobserve(el) { this.of.delete(el); super.unobserve(el); }
        disconnect() { this.of.clear(); super.disconnect(); } }; }"""
#: the observers that look at the tile of a table: of the one that stands, and of one that is gone
WATCHED = """(id) => { const tiles = window.__watching.flatMap((w) => [...w.of]).filter((el) => el.matches?.(`.tile[data-tile-id="${id}"]`));
    return [tiles.filter((el) => el.isConnected).length, tiles.filter((el) => !el.isConnected).length]; }"""
IN_WINDOW = """() => [...document.querySelectorAll('.tile[data-tile-id]')].filter((t) => { const r = t.getBoundingClientRect();
    return r.height > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth; }).map((t) => t.dataset.tileId)"""
SHOWN = "async () => Array.from((await import('/static/js/data-manager.js')).DataManager.getCells() || [], String)"
#: the rows of a table that is not held: every one, and those that pass
ROWS = """(id) => { const box = document.getElementById('table-container-' + id), node = box?.querySelector('.dataTables_scrollBody table');
    if (!node || !jQuery.fn.dataTable.isDataTable(node) || box.classList.contains('az-score-held')) return null;
    const d = jQuery(node).DataTable(), names = (how) => d.rows(how).indexes().toArray().map((i) => String(d.cell(i, 0).data())); return [names({}), names({ search: 'applied' }), node.textContent]; }"""
FILTER = """async ([id, key, condition, type, value]) => { const d = jQuery(`#table-container-${id} .dataTables_scrollBody table`).DataTable();
    const { TableColumns } = await import('/static/js/panels/table-utilities/table-columns.js'), e = TableColumns.entries(id).find((one) => one.column.key === key);
    d.searchBuilder.rebuild({ logic: 'AND', criteria: [{ condition, data: e.title, origData: e.key, type, value: [value] }] }); d.draw(); }"""
#: what a plot drew, by the names of its groups (a name in the legend has a point of its own): none while it waits, or says that a filter is not applied
GROUPS = """async (id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`), scope = await import('/static/js/utils/load-scope.js');
    if (!gd || !gd.data || scope.notFinal(gd) || scope.filterNotApplied?.(gd)) return null;
    const sizes = {}; gd.data.filter((t) => !/Focused/.test(t.name || '')).forEach((t) => { sizes[t.name || ''] = Math.max(sizes[t.name || ''] || 0, (t.x || []).length); });
    return sizes; }"""


#: what the window says when it is not right
SAYS = """async ([id, table]) => { const tile = document.querySelector(`.tile[data-tile-id="${id}"]`), gd = tile?.querySelector('.js-plotly-plot'), scope = await import('/static/js/utils/load-scope.js');
    const { TableColumns } = await import('/static/js/panels/table-utilities/table-columns.js');
    return { drawn: gd?.data?.map((t) => [t.name, (t.x || []).length]), waits: gd && scope.notFinal(gd), filter: gd && scope.filterNotApplied?.(gd), says: tile?.innerText.replace(/\\s+/g, ' ').slice(-300),
        columns: TableColumns.entries(table).map((e) => [e.key, e.snap?.state, !!e.visible, e.filters]) }; }"""


def _open(page, served, ids, panels):  # noqa: F811
    """The panels in this order, each in a row of its own, and so far apart that the window holds one."""
    page.set_viewport_size({"width": 900, "height": 620})
    page.emulate_media(reduced_motion="reduce")       # no panel flies through the window on its way
    page.add_init_script(f"({START})()")
    front, enc = _url(served, ids, {GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [OF_KIND]}, SIG: _sig(tuple(DATA.var_names[:2])),
                                    PLAIN: {"id": PLAIN, "title": "Plain", **AXES, "color": NO_COLOR}, **panels}).split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["layout"]["hierarchy"] = [{"type": "tile", "id": one, "controlsVisible": True} for one in ids]
    page.goto(front + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("="), wait_until="commit")
    page.wait_for_selector(".tile[data-tile-id]", state="attached", timeout=60000)
    page.add_style_tag(content=".tile { flex: 0 0 100% !important; width: 100% !important; max-width: 100% !important; grid-column: 1 / -1 !important; margin-bottom: 1600px !important; }")


def _table(tid=TA, column=GROUPING, title="Cells"):
    return {"id": tid, "title": title, "columns": [column, *([] if tid == TG else [DEPTH])]}


def _plot(pid=PL, **more):
    return {"id": pid, "title": "Plot 1", **AXES, "color": NO_COLOR, "tableFilter": TA, "removeNonTableEntries": True, **more}


def _see(page, pid):  # noqa: F811
    """The window holds this panel and no other."""
    # asked again until it is so: laying the panels out anew puts the place scrolled to back
    until(page, f"(q) => {{ const t = document.querySelector(`.tile[data-tile-id=\"${{q}}\"]`), all = ({IN_WINDOW})(); if (all.length === 1 && all[0] === q) return true; if (t) window.__show(t); return false; }}", pid)


def _filter(page, tid, column):  # noqa: F811
    until(page, READY)
    page.evaluate(FILTER, [tid, column["key"], *PASS[column["type"]]])
    until(page, READY)


def _shut(page, pid):  # noqa: F811
    page.evaluate("(q) => window.PanelManager.closePanel(q)", pid)
    until(page, "(q) => !document.querySelector(`.tile[data-tile-id=\"${q}\"]`)", pid)


def _other_cells(page, part, read=None):  # noqa: F811
    """Other cells are chosen. `read`: a closed table's id, whose filter's columns have been asked for, for the closed table."""
    page.evaluate(CELLS, part)
    until(page, f"async () => (await ({SHOWN})()).length === {part['n']}")
    if read:
        until(page, "async (id) => (await import('/static/js/panels/table-utilities/table-columns.js')).TableColumns.entries(id).length > 0", read)


def _shut_after_other_cells(page, tid, part):  # noqa: F811
    """The cells were changed while the open table was out of the window: its columns wait to be asked for, and closing keeps them."""
    _see(page, PLAIN)
    _other_cells(page, {"n": 600, "seed": 3})
    _shut(page, tid)
    _other_cells(page, part, tid)


def _ajar(page, pid):  # noqa: F811
    page.wait_for_selector(f'.panel-closed-btn[data-id="{pid}"]', state="attached")
    page.evaluate("(q) => document.querySelector(`.panel-closed-btn[data-id=\"${q}\"]`).click()", pid)
    until(page, "(q) => !!document.querySelector(`.tile[data-tile-id=\"${q}\"] .dataTables_scrollBody table, .tile[data-tile-id=\"${q}\"] .cg-panel, .tile[data-tile-id=\"${q}\"] [data-partitioning]`)"
                " || (!!document.querySelector(`.tile[data-tile-id=\"${q}\"]`) && !/table/.test(q))", pid)


@pytest.fixture(scope="module")
def scores(browser, served):  # noqa: F811
    """The score of every cell, as a table that was opened with all of them has it."""
    page = browser.new_page(viewport={"width": 1500, "height": 1000})
    page.goto(_url(served, [TA], {TA: {"id": TA, "title": "Cells", "columns": [SCORE]}, SIG: _sig(tuple(DATA.var_names[:2]))}))
    until(page, "() => window.jQuery && jQuery('.dataTables_scrollBody table').length > 0 && jQuery('.dataTables_scrollBody table').DataTable().rows().count() > 0"
                " && jQuery('.dataTables_scrollBody table').DataTable().cell(0, 1).render('export') !== ''")
    until(page, READY)
    own = page.evaluate("() => { const d = jQuery('.dataTables_scrollBody table').DataTable(); return d.rows().indexes().toArray().map((i) => [String(d.cell(i, 0).data()), Number(d.cell(i, 1).render('export'))]); }")
    page.close()
    assert len(own) == len(NAMES) and len({value for _, value in own}) > 20
    return dict(own)


def _due(page, column, scores):  # noqa: F811
    """Of the cells the page shows, those that pass."""
    own = dict(zip(NAMES, KIND))
    return {name for name in page.evaluate(SHOWN) if (own[name] != "B" if column is GROUPING else scores[name] > 0.4)}


def _right(page, seen, column, scores):  # noqa: F811
    """What stands in the window is of the cells of now and of those of them that pass."""
    due, cells = _due(page, column, scores), page.evaluate(SHOWN)
    assert 0 < len(due) < len(cells), "the case: some pass and some do not"
    try:
        _stands(page, seen, due, cells)
    except AssertionError as error:
        raise AssertionError(f"{seen}: {len(cells)} cells, {len(due)} pass, {int(np.isin(NAMES, list(due))[PLACED].sum())} of them have a place; {page.evaluate(SAYS, [seen, TA])}") from error


def _stands(page, seen, due, cells):  # noqa: F811
    if seen == PC:
        until(page, f"async ([id, n]) => {{ const all = await ({GROUPS})(id); return !!all && Object.entries(all).some(([name, k]) => /^in /.test(name) && k === n); }}",
              [PC, len(due)], timeout=20)          # its points without a place are among them
    elif seen == PL:
        until(page, DRAWN, int(np.isin(NAMES, list(due))[PLACED].sum()), timeout=20)
        until(page, f"async (id) => !!(await ({GROUPS})(id))", PL, timeout=20)
    else:
        until(page, f"([id, n]) => {{ const all = ({ROWS})(id); return !!all && all[0].length === n && all[1].length > 0 && !/computing…/.test(all[2]); }}", [seen, len(cells)], timeout=20)
        rows = page.evaluate(ROWS, seen)
        assert set(rows[0]) == set(cells) and set(rows[1]) == due


COLORED = {OF: {"id": OF, "title": "Of the table", "version": 1, "partitionings": [{"source": {"type": "table", "key": TA}}]},
           PC: {"id": PC, "title": "Colored", **AXES, "color": {"type": "cell-group", "key": OF, "column": ""}}}


@pytest.mark.parametrize("seen", [TA, PL, PC], ids=["the table", "a plot that takes its filter", "a plot colored by its cells"])
@pytest.mark.parametrize("column", [GROUPING, SCORE], ids=["a grouping", "a score"])
def test_what_is_scrolled_to_is_right(page, served, scores, column, seen):  # noqa: F811
    """With a grouping it is closed and opened as well; with a score the table alone: the short way."""
    _open(page, served, [TA, PL, PC, *([GA] if column is GROUPING else []), PLAIN], {TA: _table(column=column), PL: _plot(), **COLORED})
    _see(page, TA)
    _filter(page, TA, column)
    _right(page, TA, column, scores)
    _see(page, PLAIN)
    if column is GROUPING:
        _shut(page, GA)
        _ajar(page, GA)
        _see(page, PLAIN)
    _shut_after_other_cells(page, TA, PARTS[0])
    _ajar(page, TA)
    _see(page, PLAIN)
    _see(page, seen)
    _right(page, seen, column, scores)


@pytest.mark.parametrize("seen", [PL, PC], ids=["a plot that takes its filter", "a plot colored by its cells"])
@pytest.mark.parametrize("column", [GROUPING, SCORE], ids=["a grouping", "a score"])
def test_a_closed_table_follows_the_cells_for_whoever_is_seen(page, served, scores, column, seen):  # noqa: F811
    """The plot colored by the table's cells asks for them through a grouping, which is closed or out of the window itself."""
    _open(page, served, [TA, PL, PC, GA, PLAIN], {TA: _table(column=column), PL: _plot(), **COLORED})
    _see(page, TA)
    _filter(page, TA, column)
    _other_cells(page, PARTS[0])
    _right(page, TA, column, scores)
    _see(page, seen)
    _right(page, seen, column, scores)
    _shut(page, TA)
    _see(page, seen)
    _right(page, seen, column, scores)
    _other_cells(page, PARTS[1])
    _see(page, seen)
    _right(page, seen, column, scores)
    _see(page, PLAIN)
    _other_cells(page, PARTS[2])
    _see(page, seen)
    _right(page, seen, column, scores)


def test_closed_and_opened_three_times_each_state_has_its_own_rule(page, served, scores):  # noqa: F811
    """Closed, the plot in the window has the cells computed; opened, the table in the window does. One observer looks at the table's tile, and at no
    tile that is gone, also after a Refresh and with other cells."""
    _open(page, served, [TA, PL, PLAIN], {TA: _table(column=SCORE), PL: _plot()})
    _see(page, TA)
    _filter(page, TA, SCORE)
    _right(page, TA, SCORE, scores)
    assert page.evaluate(WATCHED, TA) == [1, 0]
    for turn, part in enumerate(PARTS):
        _see(page, PLAIN)
        _shut_after_other_cells(page, TA, part)
        assert page.evaluate(WATCHED, TA) == [0, 0], "a closed table has no tile to look at"
        if turn != 1:
            _see(page, PL)
            _right(page, PL, SCORE, scores)          # closed: by the plot that needs it
            _see(page, PLAIN)
            _other_cells(page, {**part, "n": part["n"] + 7}, TA)
        _ajar(page, TA)
        _see(page, PLAIN)
        _see(page, TA)
        _right(page, TA, SCORE, scores)
        assert page.evaluate(WATCHED, TA) == [1, 0], "one observer, at the tile that stands"
    page.click("#refresh-dataset")
    until(page, READY)
    _right(page, TA, SCORE, scores)
    assert page.evaluate(WATCHED, TA) == [1, 0]


def _asked(page):  # noqa: F811
    """The requests for values: what a score costs is asked by the same address."""
    asked = []
    page.on("request", lambda r: asked.append(r.url.split("/api/v1/")[-1][:90]) if "/api/v1/data/" in r.url and "estimate_only" not in (r.post_data or "") else None)
    return asked


@pytest.mark.parametrize("dependant", [False, True], ids=["nothing takes its filter", "a plot out of sight takes its filter"])
def test_a_table_opened_out_of_sight_has_nothing_computed_until_it_is_seen(page, served, scores, dependant):  # noqa: F811
    _open(page, served, [TA, *([PL] if dependant else []), PLAIN], {TA: _table(column=SCORE), **({PL: _plot()} if dependant else {})})
    _see(page, TA)
    _filter(page, TA, SCORE)
    _right(page, TA, SCORE, scores)
    _see(page, PLAIN)
    if dependant:
        _shut_after_other_cells(page, TA, PARTS[0])
    else:
        _shut(page, TA)
        _other_cells(page, PARTS[0])
    asked = _asked(page)
    _ajar(page, TA)
    _see(page, PLAIN)
    expect_stays(lambda: not [one for one in asked if "gene_score" in one], "a score is not asked for a table nobody sees", page=page, seconds=2)
    _see(page, TA)
    _right(page, TA, SCORE, scores)
    print("ASKED once seen", asked)
    assert len([one for one in asked if "gene_score" in one]) == 1


@pytest.mark.parametrize("column", [GROUPING, SCORE], ids=["a grouping", "a score"])
def test_values_that_are_there_are_not_asked_for_again(page, served, scores, column):  # noqa: F811
    """The rule changes at each closing and opening, the cells do not."""
    _open(page, served, [TA, PL, PLAIN], {TA: _table(column=column), PL: _plot()})
    _see(page, TA)
    _filter(page, TA, column)
    _right(page, TA, column, scores)
    _see(page, PL)
    _right(page, PL, column, scores)
    asked = _asked(page)
    for seen in (PL, TA):
        _shut(page, TA)
        _right(page, PL, column, scores)
        _ajar(page, TA)
        _see(page, seen)
        _right(page, seen, column, scores)
        _see(page, PL)
    asked = [one.split("?")[0] for one in asked]
    print("ASKED", asked)
    # a grouping's codes are let go with the table that closes, and read once for the closed one: at each closing, not at an opening
    assert asked.count("data/gene_score") == 0 and asked.count("data/cell_groups") <= 2, asked


def test_two_tables_with_one_score(page, served, scores):  # noqa: F811
    """One is closed and opened: the other, and its own observer, stay as they are, and the score is asked for once."""
    _open(page, served, [TA, TB, PL, PLAIN], {TA: _table(column=SCORE), TB: _table(TB, SCORE, "Other"), PL: _plot()})
    for tid in (TA, TB):
        _see(page, tid)
        _filter(page, tid, SCORE)
        _right(page, tid, SCORE, scores)
    _see(page, PLAIN)
    _shut_after_other_cells(page, TA, PARTS[0])
    asked = _asked(page)
    _ajar(page, TA)
    _see(page, PLAIN)
    assert page.evaluate(WATCHED, TB) == [1, 0]
    _see(page, TA)
    _right(page, TA, SCORE, scores)
    _see(page, TB)
    _right(page, TB, SCORE, scores)
    assert page.evaluate(WATCHED, TA) == [1, 0] and page.evaluate(WATCHED, TB) == [1, 0]
    print("ASKED", asked)
    assert len([one for one in asked if "gene_score" in one]) == 1


@pytest.mark.parametrize("seen", [TG, PG], ids=["the table", "a plot that takes its filter"])
def test_a_gene_table_by_a_groups_statistic(page, served, seen):  # noqa: F811
    gene = {"type": "group-stat", "key": GA, "column": '["c:B"]', "stat": "mean", "layer": "logged", "groupWas": ["B"], "label": "Grouping 1"}
    _open(page, served, [TG, PG, PLAIN], {TG: _table(TG, STAT, "Genes"),
                                         PG: {"id": PG, "title": "Genes drawn", "z": None, "x": gene, "y": gene, "color": NO_COLOR, "tableFilter": TG, "removeNonTableEntries": True}})
    due = f"""(id) => {{ const all = ({ROWS})(id); return all && all[0].length === {DATA.n_vars if hasattr(DATA, 'n_vars') else len(DATA.var_names)} && all[1].length > 0 && all[1].length < all[0].length && !/computing…/.test(all[2]) ? all[1].length : 0; }}"""
    _see(page, TG)
    until(page, f"(id) => !!({ROWS})(id)", TG)
    _filter(page, TG, STAT)
    until(page, due, TG)
    _see(page, PLAIN)
    _shut_after_other_cells(page, TG, PARTS[0])
    _ajar(page, TG)
    _see(page, PLAIN)
    _see(page, seen)
    if seen == PG:
        until(page, f"async (id) => {{ const all = await ({GROUPS})(id); return !!all && Object.values(all).reduce((a, b) => a + b, 0) > 0; }}", PG, timeout=20)
        n = sum(page.evaluate(GROUPS, PG).values())
        _see(page, TG)
        until(page, due, TG, timeout=20)
        assert n == page.evaluate(due, TG)
    else:
        until(page, due, TG, timeout=20)
