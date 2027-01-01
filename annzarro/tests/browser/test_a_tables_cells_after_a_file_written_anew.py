"""A grouping by a table's filter, and a statistic of a table's cells, name their cells by place. Another program writes the dataset's file anew with as many
cells in another order, and the user presses Refresh while the table's own rows are slow, or cannot be read. What a panel shows is held against the file by
the names of the cells and genes, never by what the page says of it.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import base64
import json
import os
import shutil
import time

import anndata as ad
import numpy as np
import pytest

from annzarro.tests.browser import loading_helpers as lh
from annzarro.tests.browser.test_a_file_written_anew_is_noticed import SAYS
from annzarro.tests.browser.test_every_panel_of_a_file_written_anew import FIGURES, OPEN, TILE_WORDS, _apart
from annzarro.tests.browser.test_cell_grouping_panel import _rewrite_estimate
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import _url
from annzarro.tests.browser.test_nested_split_links import _share_link
from annzarro.tests.browser.test_refresh_reads_the_file_again import LOGGED, _at_rest, _first_cell, _sig, count, group_plots, grouped  # noqa: F401
from annzarro.tests.core import grouping_store as gstore
from annzarro.tests.browser.test_image_and_its_recipe import _press, split_recipe
from annzarro.tests.browser.test_large_plot_interact import ISOLATED, READY as LARGE_READY, TIP
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

TABLE, GROUPING, KIND = "cell-table-T", group_plots.GA, "B cell"
FILTER = {"logic": "AND", "criteria": [{"condition": "=", "data": "cell_type", "origData": "obs_cell_type_main", "type": "string", "value": [KIND]}]}
BY_TABLE = {"source": {"type": "table", "key": TABLE}}
SECOND = [None, "condition", "batch", "sample"]
#: of every point the name of its cell or gene, its trace's name and x
POINTS = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return ((gd && gd.data) || []).filter((t) => t.customdata).flatMap((t) => Array.from(t.customdata, (one, i) => [String(Array.isArray(one) ? one[0] : one), t.name, t.x[i]])); }"""
#: when the page had its dataset, each time (ms)
READ = "() => { window.__read = []; document.addEventListener('datasetChanged', () => window.__read.push(Date.now())); }"
COMPUTES = "**/api/v1/data/cell_groups*"
LIVE = "() => window.__read.length"


def _table():
    return {TABLE: {"id": TABLE, "title": "Table 1", "columns": [{"type": "obs", "key": "cell_type", "column": ""}], "searchBuilderConfig": FILTER}}


def _plots(kind, n=1):
    """``n`` plots of one kind and what they read: their ids, and the settings of every panel."""
    if kind == "a statistic":
        stat, plain = {"type": "table-stat", "key": TABLE, "stat": "mean", "layer": "logged"}, {"type": "none", "key": "", "column": ""}
        return ["gene-plot-G"], {**_table(), "gene-plot-G": {"id": "gene-plot-G", "title": "Gene Plot 1", "x": stat, "y": stat, "z": None, "color": plain, "pointSize": 6,
                                                             "pointOpacity": 1, "categoryPalette": "uns"}}
    if kind == "a filter":
        ids = [f"cell-plot-{one}" for one in "PQRS"[:n]]
        return ids, {**_table(), **{one: group_plots._plot(id=one, title=one, x=LOGGED, tableFilter=TABLE, removeNonTableEntries=True) for one in ids}}
    factor = {"source": {"type": "obs", "key": "cell_type"}} if kind == "a grouping by a column" else BY_TABLE
    ids, panels = [], {} if kind == "a grouping by a column" else _table()
    for i in range(n):
        plot, grouping = f"cell-plot-{'PQRS'[i]}", f"cell-grouping-{'ABCD'[i]}"
        more = [{"source": {"type": "obs", "key": SECOND[i]}}] if SECOND[i] else []
        panels[grouping] = group_plots._grouping(grouping, f"Grouping {i + 1}", [factor, *more])
        panels[plot] = group_plots._plot(id=plot, title=f"Cell Plot {i + 1}", x=LOGGED, color=group_plots.by(grouping))
        ids.append(plot)
    return ids, panels


def _write(x, store):
    with ad.settings.override(zarr_write_format=2):
        x.write_zarr(f"{store}.anew")
    shutil.rmtree(store)
    os.rename(f"{store}.anew", store)


def _anew(store, order):
    """As many cells in another order, every value three times what it was. ``within``: each kind of cell keeps its places, held by other cells of it."""
    x = ad.read_zarr(store)
    kinds, places = x.obs["cell_type"].astype(str).to_numpy(), np.arange(x.n_obs)[::-1].copy()
    if order == "within":
        for kind in np.unique(kinds):
            places[kinds == kind] = np.flatnonzero(kinds == kind)[::-1]
    x = x[places].copy()
    for matrix in [x.X, *(x.layers[k] for k in x.layers if k)]:
        values = matrix.data if hasattr(matrix, "indptr") else matrix
        values *= 3
    _write(x, store)


class Truth:
    """What the file says by name, before and after it is written anew, and what of a plot fits neither."""

    def __init__(self, kind, store):
        self.kind, self.store, self.means, self.passing = kind, store, [], []
        self.read()

    def read(self):
        x = ad.read_zarr(self.store)
        self.kinds = dict(zip(map(str, x.obs_names), x.obs["cell_type"].astype(str)))
        mine = (x.obs["cell_type"].astype(str) == KIND).to_numpy()
        layer = x.layers["logged"]
        dense = np.asarray(layer.todense() if hasattr(layer, "todense") else layer, dtype=float)
        self.means.append(dict(zip(map(str, x.var_names), dense[mine].mean(axis=0))))
        self.passing.append(mine)

    def faults(self, points):
        if self.kind == "a statistic":
            seen = {name: x for name, _trace, x in points if x is not None}
            fits = [all(np.isclose(value, means[name], rtol=1e-3, atol=1e-5) for name, value in seen.items()) for means in self.means]
            return [] if not seen or any(fits) else [f"{len(seen)} of {len(seen)} genes have values of no file"]
        if self.kind == "a filter":
            wrong = [name for name, _trace, _x in points if self.kinds[name] != KIND]
            return [f"{len(wrong)} of {len(points)} cells do not pass"] if wrong else []
        if self.kind == "a grouping by a column":
            wrong = [name for name, trace, _x in points if trace in set(self.kinds.values()) and self.kinds[name] != trace]
        else:
            wrong = [name for name, trace, _x in points if str(trace).startswith(("in ", "not in ")) and str(trace).startswith("in ") != (self.kinds[name] == KIND)]
        return [f"{len(wrong)} of {len(points)} cells stand in a group that is not theirs"] if wrong else []

    def whole(self, points):
        """Whether the plot shows what it is to show, of the file as it is now."""
        if self.kind == "a statistic":
            seen = {name: x for name, _trace, x in points if x is not None}
            return bool(seen) and all(np.isclose(value, self.means[-1][name], rtol=1e-3, atol=1e-5) for name, value in seen.items())
        if self.kind == "a filter":
            return len(points) == sum(kind == KIND for kind in self.kinds.values()) and not self.faults(points)
        names = {str(trace) for _name, trace, _x in points}
        grouped_ = names & set(self.kinds.values()) if self.kind == "a grouping by a column" else {one.split(" ")[0] for one in names} >= {"in", "not"}
        return bool(grouped_) and not self.faults(points)

    def places(self, body):
        """Whose places a request holds: those that pass in the file of before, of now, or both."""
        packed = next(iter((body.get("sets") or {}).values()), None)
        if not packed:
            return "no places"
        bits = np.unpackbits(np.frombuffer(base64.b64decode(packed["data"]), np.uint8), bitorder="little")[:packed["length"]].astype(bool)
        fits = [bits.shape == mask.shape and bool((bits == mask).all()) for mask in self.passing]
        return "/".join(word for word, fit in zip(("old", "new"), fits) if fit) or "other"


class Case:
    """One page, its plots, and the file written anew under it."""

    def __init__(self, page, served, kind, opened, panels, plots, ready=True, settled=True, meanwhile=lambda: None):  # noqa: F811
        self.page, self.plots, self.sent, self.held, self.hold = page, plots, [], [], []
        self.truth = Truth(kind, served[1])
        page.on("request", self._note)
        page.goto(_url(served, opened, panels, constants={"focusedCell": _first_cell(served[1])}))
        page.wait_for_function("() => /[0-9]/.test(document.getElementById('cell-count').textContent)")
        meanwhile()
        if TABLE in opened:
            page.wait_for_selector(f".tile[data-tile-id='{TABLE}'] .dataTables_scrollBody tbody tr", timeout=30000, state="attached")
        if ready:
            self.come("the case: each plot shows what it is to show", timeout=60)
        if settled:
            wait_until_settled(page)
        page.evaluate(READ)

    def _note(self, request):
        if "/data/cell_groups" in request.url and request.method == "POST" and "estimate_only" not in (request.post_data_json or {}):
            mark = request.url.partition("mark=")[2].partition("&")[0]
            self.sent.append((round(time.time() * 1000), mark[:6] + "." + mark.partition(".")[2][:6], self.truth.places(request.post_data_json)))

    def look(self):
        """What of the plots is of no file."""
        faults = [(plot, fault) for plot in self.plots for fault in self.truth.faults(self.page.evaluate(POINTS, plot))]
        if faults:
            print("FAULT", self.name, faults, [self.page.evaluate(TILE_WORDS, plot)[-90:] for plot, _fault in faults])
        return not faults

    def refresh(self, order, address):
        """The file is written anew and Refresh pressed; answers to ``address`` are held from then on."""
        _anew(self.truth.store, order)
        self.truth.read()
        self.hold.append(True)
        self.page.route(address, lambda route: self.held.append(route) if self.hold else route.continue_())
        self.page.click("#refresh-dataset")
        _wait(self.page, lambda: self.held, "the case: the page asks for what is held")

    def let_go(self, failed=False):
        self.hold.clear()
        for route in self.held:
            route.fulfill(status=500, content_type="application/json", body='{"error": "unreadable"}') if failed else route.continue_()

    def come(self, why, timeout=45):
        try:
            _wait(self.page, lambda: all(self.truth.whole(self.page.evaluate(POINTS, plot)) and "Refresh it" not in self.page.evaluate(TILE_WORDS, plot) for plot in self.plots), why, timeout=timeout)
        except AssertionError:
            for plot in self.plots:
                points = self.page.evaluate(POINTS, plot)
                print("AFTER", getattr(self, "name", "opening"), plot, len(points), sorted({str(one[1]) for one in points})[:4], self.truth.faults(points), self.page.evaluate(TILE_WORDS, plot)[-200:])
            raise

    def print(self):
        if self.page.evaluate("() => !!window.__read"):
            print("SENT", self.name, "dataset there at", self.page.evaluate("() => window.__read"), *self.sent, sep="\n  ")


@pytest.fixture
def case(page, grouped, request):  # noqa: F811
    made = []

    def make(*args, **kwargs):
        made.append(Case(page, grouped, *args, **kwargs))
        made[0].name = request.node.name.partition("[")[2].rstrip("]")
        return made[0]
    yield make
    for one in made:
        one.print()


ROWS = "**/data/obs?**"
WHILE = "nothing is named by the places of before while the table has no rows of its own yet"
THEN = "with the table's rows each plot shows its cells by their names"


@pytest.mark.parametrize("rows", ["held", "failed"])
@pytest.mark.parametrize("order", ["turned", "within"])
@pytest.mark.parametrize("kind", ["a grouping", "a statistic"])
def test_a_tables_cells_are_those_of_its_rows_by_their_names(case, page, kind, order, rows):  # noqa: F811
    plots, panels = _plots(kind)
    one = case(kind, [TABLE, *plots], panels, plots)
    one.refresh(order, ROWS)
    expect_stays(one.look, WHILE, page=page, seconds=4)
    one.let_go(failed=rows == "failed")
    if rows == "failed":
        expect_stays(one.look, "nor where its rows cannot be read", page=page, seconds=3)
        page.click("#refresh-dataset")
    one.come(THEN)


@pytest.mark.parametrize("kind", ["a grouping", "a statistic", "a grouping by a column"])
def test_a_plot_opened_after_the_change_comes_with_the_refresh(case, page, kind):  # noqa: F811
    plots, panels = _plots(kind)
    first = [TABLE] if TABLE in panels else ["cell-grouping-A"]
    one = case(kind, first, panels, plots, ready=False)
    _anew(one.truth.store, "turned")
    one.truth.read()
    page.evaluate(OPEN, plots)
    _wait(page, lambda: page.evaluate(SAYS), "the page says that the dataset has changed")
    wait_until_settled(page)
    page.click("#refresh-dataset")
    one.come("the plot is that of the file as it is now")


@pytest.mark.parametrize("server", ["says its mark", "says no mark"])
def test_more_groupings_than_are_computed_at_once(case, page, server):  # noqa: F811
    plots, panels = _plots("a grouping", 4)
    if server == "says no mark":
        _without_marks(page)
    one = case("a grouping", [TABLE, *plots], panels, plots)
    begun, wait = [], [True]
    page.route(COMPUTES, lambda route: begun.append(route) if wait else route.continue_())
    one.refresh("turned", ROWS)
    _wait(page, lambda: page.evaluate(LIVE), "the case: the dataset is there again, the table's rows are not")
    print("BEGUN", len(begun))
    wait.clear()
    for route in begun:
        route.continue_()
    expect_stays(one.look, WHILE, page=page, seconds=5)
    one.let_go()
    one.come(THEN, timeout=60)


def test_a_grouping_at_its_question(case, page):  # noqa: F811
    plots, panels = _plots("a grouping")
    _rewrite_estimate(page, 120, tier="confirm")
    tile = f".tile[data-tile-id='{plots[0]}']"
    one = case("a grouping", [TABLE, *plots], panels, plots, ready=False)
    _wait(page, lambda: page.evaluate(lh.ASKS, tile), "the case: the plot asks before it computes")
    one.refresh("turned", ROWS)
    _wait(page, lambda: page.evaluate(LIVE), "the case: the dataset is there again, the table's rows are not")
    asks = page.evaluate(lh.ASKS, tile)
    print("ASKS WHILE HELD", asks, page.evaluate(TILE_WORDS, plots[0])[-200:])
    if asks:
        _skip_without_graphics(page, tile)            # the message lies over the button
        lh.badge_action(page, tile, "score-compute")
    expect_stays(one.look, WHILE, page=page, seconds=4)
    one.let_go()
    wait_until_settled(page)
    if page.evaluate(lh.ASKS, tile):
        _skip_without_graphics(page, tile)            # the message lies over the button
        lh.badge_action(page, tile, "score-compute")
    one.come(THEN)


@pytest.mark.parametrize("first", ["as they come", "the plot"])
def test_a_grouping_out_of_sight(case, page, first):  # noqa: F811
    """A plot below the window that has a drawing keeps its next load open until it is scrolled to, so the page is not asked to rest."""
    plots, panels = _plots("a grouping")
    held, hold = [], [True] if first == "the plot" else []
    page.route(ROWS, lambda route: held.append(route) if hold else route.continue_())
    size = page.viewport_size
    page.set_viewport_size({"width": size["width"], "height": 140})

    def let_rows_come():
        if first == "the plot":
            _wait(page, lambda: held and page.evaluate(POINTS, plots[0]), "the case: the plot is drawn and the table has no rows yet")
        hold.clear()
        for route in held:
            route.continue_()

    one = case("a grouping", [TABLE, *plots], panels, plots, ready=False, settled=False, meanwhile=let_rows_come)
    _wait(page, lambda: page.evaluate(POINTS, plots[0]), "the case: the plot is drawn")
    expect_stays(lambda: not [sent for sent in one.sent if sent[2] != "no places"], "the case: nothing is computed for a plot out of sight", page=page, seconds=3)
    one.refresh("turned", ROWS)
    _wait(page, lambda: page.evaluate(LIVE), "the case: the dataset is there again, the table's rows are not")
    page.set_viewport_size(size)
    expect_stays(one.look, WHILE, page=page, seconds=4)
    one.let_go()
    one.come(THEN)


@pytest.mark.parametrize("held", ["the genes", "its rows"])
@pytest.mark.parametrize("kind", ["a filter"])
def test_a_plot_by_a_table_the_user_has_closed(case, page, kind, held):  # noqa: F811
    plots, panels = _plots(kind, 2)
    one = case(kind, [TABLE, plots[0]], panels, plots[:1])
    page.click(f".tile[data-tile-id='{TABLE}'] .tile-close")
    page.wait_for_selector(f".tile[data-tile-id='{TABLE}']", state="detached")
    wait_until_settled(page)
    one.come("the case: the plot still shows the cells of the closed table")
    one.refresh("turned", "**/data/genes*" if held == "the genes" else ROWS)
    if held == "the genes":
        page.evaluate("(ids) => { window.__opens = window.PanelManager.reopenClosedPanel(ids[0]); }", plots[1:])
        one.plots = plots
    expect_stays(one.look, "nothing is named by the places of before", page=page, seconds=4)
    one.let_go()
    one.come("each plot shows the closed table's cells by their names")


def test_a_grouping_by_a_column_whose_answer_is_on_its_way(case, page):  # noqa: F811
    plots, panels = _plots("a grouping by a column")
    one = case("a grouping by a column", plots, panels, plots)
    one.refresh("turned", COMPUTES)
    _wait(page, lambda: page.evaluate(LIVE), "the case: the dataset is there again, the groups are not")
    expect_stays(one.look, "no cell stands in the group of another", page=page, seconds=4)
    one.let_go()
    one.come("the groups are those of the file as it is now")


def test_a_view_of_a_score_a_filter_by_it_and_a_grouping_comes_whole_out_of_a_refresh(page, grouped):  # noqa: F811
    root, store = grouped
    genes = [f"GENE{i:03d}" for i in range(12)]
    signature = {count.SIG: {"id": count.SIG, "title": "B score", "genes": genes}}
    above = {"condition": ">", "data": "B score", "origData": f"gene-score_{count.SIG}_zscore_mean", "type": "num", "value": ["0"]}
    score = {"type": "gene-score", "key": count.SIG, "column": "zscore_mean", "layer": "X"}
    panels = {**signature, GROUPING: group_plots._grouping(), group_plots.P: group_plots._plot(x=LOGGED, color=score),
              TABLE: {"id": TABLE, "title": "Table 1", "columns": [score, group_plots.by(GROUPING)], "searchBuilderConfig": {"logic": "AND", "criteria": [above]}}}
    opened, constants = [group_plots.P, TABLE], {"constants": {"focusedCell": _first_cell(store)}}
    page.goto(_url((root, store), opened, panels, **constants))
    before = _at_rest(page)
    _anew(store, "turned")
    page.click("#refresh-dataset")
    beside = page.context.browser.new_context(viewport=page.viewport_size)
    try:
        other = beside.new_page()
        other.goto(_url((root, store), opened, panels, **constants))
        due = _at_rest(other)
    finally:
        beside.close()
    assert due != before, "the case: the file gives another picture"
    try:
        _wait(page, lambda: page.evaluate(FIGURES) == due, "the view is that of a page opened anew", timeout=60)
    except AssertionError:
        print("AFTER", page.evaluate("() => [...document.querySelectorAll('.tile')].map((t) => t.innerText.replace(/\\s+/g, ' ').slice(-300))"))
        raise


#: of the rows on screen: the name and the kind beside it
SEEN = """() => [...document.querySelectorAll('.dataTables_scrollBody table tbody tr')].map((r) => [...r.cells].slice(0, 2).map((c) => c.textContent.trim()))"""
NAMES = "async () => { const m = (await import('/static/js/data-manager.js')).DataManager, n = m.getCells().length, out = []; for (let i = 0; i < n; i++) out.push(await m.cellNameAt(i)); return out; }"
#: a button of a tile, in sight or behind the tag of that kind, pressed once it is there
IN_TAG = """([id, kind, words]) => { const tile = document.querySelector(`.tile[data-tile-id='${id}']`), seen = (e) => !!e && e.getClientRects().length > 0;
    const button = [...tile.querySelectorAll('button')].find((e) => e.textContent.trim() === words && seen(e)), tag = tile.querySelector(`.ps-tag[data-tag="${kind}"]`);
    if (button) { button.click(); return true; }
    if (seen(tag) && window.__tagged !== kind) { window.__tagged = kind; tag.click(); }
    return false; }"""
MANAGER = "(await import('/static/js/data-manager.js')).DataManager"


def _lower(page, **defaults):  # noqa: F811
    """The server's settings for the page, some of them other ones."""
    def answer(route):
        reply = route.fetch()
        config = reply.json()
        config.setdefault("ui", {}).setdefault("defaults", {}).update(defaults)
        route.fulfill(response=reply, json=config)
    page.route("**/api/v1/config", answer)


def _without_marks(page):  # noqa: F811
    """As a server answers that does not watch the names (an older one, a store on the network)."""
    def answer(route):
        reply = route.fetch()
        body = reply.json()
        if isinstance(body, dict):
            body.pop("mark", None)
        route.fulfill(response=reply, json=body)
    page.route("**/api/v1/data/subset?**", answer)


def _choose_cells(page, n):  # noqa: F811
    """The user chooses n of the cells in the dialog (None: all of them)."""
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    page.check("#subset-enabled")
    page.set_checked("#subset-n-all", n is None)
    if n is not None:
        page.fill("#subset-n", str(n))
        page.press("#subset-n", "Tab")
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.click("#subset-apply")


def _named(page, kinds, asked=True):  # noqa: F811
    """Whether each name on the table's page stands beside its own kind; one that is not known yet stands for none."""
    seen = [row for row in page.evaluate(SEEN) if len(row) == 2]
    wrong = [row for row in seen if row[0] in kinds and row[1] not in ("…", kinds[row[0]])]
    if wrong:
        print("NAMES", len(wrong), "of", len(seen), wrong[:3])
    return not wrong and (not asked or (len(seen) > 5 and all(kinds.get(name) == kind for name, kind in seen)))


def test_names_on_the_server_stand_beside_their_own_rows(page, grouped):  # noqa: F811
    _root, store = grouped
    kinds = Truth("a grouping", store).kinds
    _lower(page, names_on_demand_above=100)
    page.goto(_url(grouped, [TABLE], {TABLE: {**_table()[TABLE], "searchBuilderConfig": None}}))
    _wait(page, lambda: _named(page, kinds), "the case: the names of the first page")
    assert page.evaluate("async () => " + MANAGER + ".cellNamesOnDemand()"), "the case: the names are on the server"
    wait_until_settled(page)
    _anew(store, "turned")
    held, hold = [], [True]
    page.route("**/data/obs?**", lambda route: held.append(route) if hold and "columns=_index" not in route.request.url else route.continue_())
    page.evaluate(READ)
    page.click("#refresh-dataset")
    _wait(page, lambda: held and page.evaluate(LIVE), "the case: the table waits for its rows")
    page.evaluate("() => { jQuery('.dataTables_scrollBody table').DataTable().page('last').draw(false); }")
    expect_stays(lambda: _named(page, kinds, asked=False), "no name of the new file stands beside a row of before", page=page, seconds=4)
    hold.clear()
    for route in held:
        route.continue_()
    _wait(page, lambda: _named(page, kinds), "with its rows the table has every name beside its own kind", timeout=45)


def test_a_cell_looked_up_before_the_refresh_is_not_found_at_its_place_of_before(page, grouped):  # noqa: F811
    _root, store = grouped
    _lower(page, names_on_demand_above=100)
    page.goto(_url(grouped, ["cell-grouping-A"], {"cell-grouping-A": group_plots._grouping("cell-grouping-A", "Grouping 1", [])}))
    page.wait_for_function("() => /[0-9]/.test(document.getElementById('cell-count').textContent)")
    wait_until_settled(page)
    name, kept = "CELL0007", []

    def keep(route):
        if kept or f"q={name}" not in route.request.url:
            return route.continue_()
        kept.append((route, route.fetch()))
    page.route("**/data/names?**", keep)
    page.evaluate("async (name) => { " + MANAGER + ".locateCell(name).catch(() => {}); }", name)
    _wait(page, lambda: kept, "the case: the answer of the file of before is on its way")
    _anew(store, "turned")
    page.evaluate(READ)
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate(LIVE), "the case: the dataset is there again")
    kept[0][0].fulfill(response=kept[0][1])
    wait_until_settled(page)
    _choose_cells(page, 600)
    page.wait_for_function("() => /600/.test(document.getElementById('cell-count').textContent)")
    wait_until_settled(page)
    found = page.evaluate("async (name) => { const m = " + MANAGER + "; const cell = await m.locateCell(name); return [cell, cell.position >= 0 ? await m.cellNameAt(cell.position) : null]; }", name)
    print("FOUND", found)
    assert found[0]["row"] in (None, 1199 - 7), "its row is that of the file as it is now"
    assert found[1] in (None, name)


def test_an_estimate_of_before_is_none_of_the_file_as_it_is_now(case, page):  # noqa: F811
    plots, panels = _plots("a grouping by a column")
    asked, hold = [], [True]

    def estimate(route):
        if "estimate_only" not in (route.request.post_data_json or {}):
            return route.fallback()
        asked.append(route)
        return None if hold else route.continue_()
    page.route(COMPUTES, estimate)
    one = case("a grouping by a column", plots, panels, plots, ready=False, settled=False)
    _wait(page, lambda: asked, "the case: the estimate of the file of before is on its way")
    _anew(one.truth.store, "turned")
    one.truth.read()
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate(LIVE), "the case: the dataset is there again")
    _wait(page, lambda: len(asked) > 1, "what it takes now is asked of the file as it is now")
    hold.clear()
    for route in asked:
        route.continue_()
    one.come("the plot is that of the file as it is now")


#: the focus these rows were written with: a link that names none takes the gene of its plot, and draws other points
FIRST_GENE = {"focusedGene": gstore.gene(0)}


def _own_or_none(page, point, names):  # noqa: F811
    """The pointer goes to a drawn point and presses: the tooltip and the focused cell name the point's own cell, or none."""
    page.mouse.move(point["x"] - 40, point["y"] - 40)
    page.mouse.move(point["x"], point["y"], steps=3)

    def right():
        """What the tooltip and the focused cell say of the point under the pointer: its own name, or none."""
        tip, focus = page.evaluate(TIP) or [""], page.input_value("#focused-cell")
        return (tip[0] not in names or tip[0] == names[point["row"]]) and focus in (before, names[point["row"]])
    before = page.input_value("#focused-cell")
    page.mouse.click(point["x"], point["y"])
    expect_stays(right, "the point is its own cell, or none", page=page, seconds=2)
    focus = page.input_value("#focused-cell")
    print("POINT", names[point["row"]], page.evaluate(TIP), "focused", before, "->", focus)
    assert focus in (before, names[point["row"]]), "a press on a point focuses its own cell, or none"


#: the page's own words in place of a plot, where the browser has no graphics
NO_GRAPHICS = """(tile) => { const said = document.querySelector(tile + ' .no-webgl'); if (said && said.checkVisibility()) return said.innerText;
    return document.querySelector(tile)?.innerText.match(/Not drawn: 3D is not available[^]*WebGL is not available/)?.[0] ?? ''; }"""


def _skip_without_graphics(page, tile):
    if said := page.evaluate(NO_GRAPHICS, tile):
        pytest.skip("NO WEBGL HERE, the page says: " + " ".join(said.split()))


def _large_drawn(page, tile, ready):
    """Wait until a large plot is drawn. Where the browser has no graphics the page says so in its place: skipped, with the page's own words."""
    try:
        _wait(page, lambda: page.evaluate(NO_GRAPHICS, tile) or page.evaluate(ready, tile), "the large plot is drawn, or says why it is not", timeout=60)
    except AssertionError as late:
        raise AssertionError(f"{late}; the page: {page.evaluate('(tile) => document.querySelector(tile).innerText', tile)[-500:]!r}") from None
    _skip_without_graphics(page, tile)


@pytest.mark.parametrize("change, answer", [("the file written anew", "on its way"), ("the file written anew", "canceled"), ("a part of the cells", "on its way"),
                                            ("all of the cells", "on its way")])
def test_a_point_of_a_large_plot_is_its_own_cell_while_the_new_cells_are_on_their_way(page, grouped, change, answer):  # noqa: F811
    _root, store = grouped
    plot, tile = "cell-plot-P", ".tile[data-tile-id='cell-plot-P']"
    _lower(page, large_plot_points=100, names_on_demand_above=100)
    page.goto(_url(grouped, [plot], {plot: group_plots._plot(id=plot, title="Cell Plot 1", x=LOGGED, color={"type": "obs", "key": "cell_type", "column": ""})},
                   constants=FIRST_GENE))
    _large_drawn(page, tile, LARGE_READY)
    wait_until_settled(page)
    if change == "all of the cells":
        _choose_cells(page, 600)
        page.wait_for_function("(tile) => document.querySelector(tile + ' .js-plotly-plot').__largeState?.index?.rows.length === 600", arg=tile, timeout=60000)
        wait_until_settled(page)
        page.reload()      # so that the page has read the values of these cells alone
        page.wait_for_function(LARGE_READY, arg=tile, timeout=60000)
        wait_until_settled(page)
    names = page.evaluate(NAMES)      # as the drawn points have them
    points = page.evaluate(ISOLATED.replace("< 26", "< 9"), tile)
    assert len(points) > 5, "the case: points that stand alone"
    held, hold = [], [True]
    page.route(ROWS, lambda route: held.append(route) if hold and "columns=_index" not in route.request.url else route.continue_())
    page.evaluate(READ)
    if change != "the file written anew":
        page.evaluate("() => document.addEventListener('cellsChanged', () => window.__read.push(0))")
        _choose_cells(page, 600 if change == "a part of the cells" else None)
    else:
        _anew(store, "turned")
        page.click("#refresh-dataset")
    _wait(page, lambda: held and page.evaluate(LIVE), "the case: the page has its new cells, the plot has not")
    if answer == "canceled":
        page.wait_for_function(IN_TAG, arg=[plot, "wait", "Cancel"], timeout=30000)
        page.wait_for_function("(tile) => /canceled/.test(document.querySelector(tile).innerText)", arg=tile)
    for point in points[:4]:
        _own_or_none(page, point, names)
    hold.clear()
    for route in held:
        route.continue_()
    if answer == "canceled":
        page.wait_for_function(IN_TAG, arg=[plot, "cancelled", "Load"], timeout=30000)
    wait_until_settled(page)
    page.wait_for_function(LARGE_READY, arg=tile, timeout=60000)
    now = page.evaluate(NAMES)
    point = page.evaluate(ISOLATED.replace("< 26", "< 9"), tile)[0]
    page.mouse.click(point["x"], point["y"])
    _wait(page, lambda: page.input_value("#focused-cell") == now[point["row"]], "with its new cells a press focuses the cell under it")


#: what a page keeps or gives away of itself, as one text
KEPT = """() => JSON.stringify([location.href, history.state, {...localStorage}, {...sessionStorage}, window.sessionManager.captureView(), window.PanelManager.saveLayout(), document.title])"""


def test_a_link_a_view_and_a_recipe_name_the_dataset_as_before_the_refresh(page, grouped):  # noqa: F811
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    _root, store = grouped
    genes = [f"GENE{i:03d}" for i in range(12)]
    score = {"type": "gene-score", "key": count.SIG, "column": "zscore_mean", "layer": "X"}
    plots, panels = _plots("a grouping by a column")
    panels[count.SIG] = {"id": count.SIG, "title": "B score", "genes": genes}
    panels["cell-plot-Q"] = group_plots._plot(id="cell-plot-Q", title="Cell Plot 2", x=LOGGED, color=score)
    page.goto(_url(grouped, [*plots, "cell-plot-Q"], panels))
    _wait(page, lambda: Truth("a grouping by a column", store).whole(page.evaluate(POINTS, plots[0])), "the case: the plot shows its groups")
    wait_until_settled(page)
    marks = []
    page.on("request", lambda request: marks.append(request.url.partition("mark=")[2].partition("&")[0]) if "mark=" in request.url else None)

    def given():
        link = _share_link(page)
        page.keyboard.press("Escape")
        layout = page.evaluate("() => JSON.stringify(window.PanelManager.saveLayout().panelConfigs)")
        files = []
        for plot in (*plots, "cell-plot-Q"):
            try:
                with page.expect_download(timeout=30000) as got:
                    _press(page, plot, "svg", "full")
            except PlaywrightTimeout:
                said = " ".join(page.evaluate(TILE_WORDS, plot).split())
                assert "Export failed" in said and ("graphics (WebGL) are off for this page" in said or "Graphics (WebGL) are off for this page" in said), f"no file of {plot} came; the page: {said[-400:]}"
                print("NO WEBGL HERE: a file of cells is not asked, the word in its place is")
                page.keyboard.press("Escape")
                files.append(None)
                continue
            page.keyboard.press("Escape")
            with open(got.value.path(), "rb") as file:
                files.append(split_recipe(file.read(), "svg")[1])
        return link, layout, files
    before = json.loads(json.dumps(given()))
    page.evaluate(READ)
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate(LIVE), "the dataset is read again")
    wait_until_settled(page)
    after = json.loads(json.dumps(given()))
    for side, one in (("before", before), ("after", after)):          # a run in which no figure ever has it asks nothing of the names there
        print("NAMES IN THE FIGURES' RECIPES,", side, "the Refresh:", ["no file" if file is None else bool(file["panel_set"]["view"]["store"]["fp"].get("cells")) for file in one[2]])
    for i, two in enumerate(zip(before[2], after[2])):
        if None in two:
            before[2][i] = after[2][i] = None
    # a figure takes what the page knows of the dataset's names at that moment, and waits for nothing: the names' part may be lacking, never another
    thinner = [one for one in _apart(before, after) if one[0].startswith("/2/") and one[0].partition("/store/fp/")[2] in ("cells", "genes", "data") and {*one[1:]} & {"None", "no such key"}]
    assert [one for one in _apart(before, after) if one not in thinner] == [], "the file is as it was: so are the link, the view and the recipes"
    _anew(store, "turned")
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate(LIVE) > 1, "the dataset is read again")
    wait_until_settled(page)
    kept = page.evaluate(KEPT) + repr(given())
    names = {mark.partition(".")[0].partition("%")[0] for mark in marks} - {""}
    assert len(names) == 2, "the case: requests went by the marks of both files"
    assert "u0002" not in kept and not [mark for mark in names if mark in kept], "a mark goes with a request, and nowhere else"


@pytest.mark.parametrize("cells", ["every cell", "a part of the cells"])
@pytest.mark.parametrize("color", ["a grouping", "a score"])
def test_a_plot_colored_by_what_is_computed_says_that_the_dataset_has_changed(page, grouped, color, cells):  # noqa: F811
    """Nobody has pressed Refresh, and the plot's own values are here: the computed color alone is asked of the file written anew."""
    _root, store = grouped
    plots, panels = _plots("a grouping by a column")
    panels[plots[0]]["color"] = {"type": "none", "key": "", "column": ""}
    panels[count.SIG] = {"id": count.SIG, "title": "B score", "genes": [f"GENE{i:03d}" for i in range(12)]}
    by = group_plots.by("cell-grouping-A") if color == "a grouping" else {"type": "gene-score", "key": count.SIG, "column": "zscore_mean", "layer": "X"}
    panels["cell-plot-Q"] = group_plots._plot(id="cell-plot-Q", title="Cell Plot 2", x=LOGGED, color=by)
    page.goto(_url(grouped, plots, panels))
    _wait(page, lambda: page.evaluate(POINTS, plots[0]), "the case: the plot has its points")
    if cells != "every cell":
        _choose_cells(page, 600)
        _wait(page, lambda: len(page.evaluate(POINTS, plots[0])) == 600, "the case: the plot has the points of the part")
    wait_until_settled(page)
    _anew(store, "turned")
    refused, computed = [], {"cell_groups" if color == "a grouping" else "gene_score"}
    # the page reads the next part ahead by itself, at low priority, some time after a part is shown; refused, it makes the page say nothing (utils/cells-mark.js)
    page.on("response", lambda response: refused.append(response.url.partition("?")[0].rpartition("/")[2]) if response.status == 409 and "priority=low" not in response.url else None)
    page.evaluate(OPEN, ["cell-plot-Q"])
    _wait(page, lambda: computed & {*refused}, "the case: the computed color is refused")
    _wait(page, lambda: page.evaluate(SAYS), "the page says that the dataset has changed")
    assert set(refused) <= {"cell_groups", "gene_score"}, "the case: nothing else was asked that could have said it"
    page.click(".notification .notification-action")
    _wait(page, lambda: len(page.evaluate(POINTS, "cell-plot-Q")) > 1 and not page.evaluate(SAYS), "the press leads to the plot, and the notice is gone")


def test_a_large_plot_drawn_while_the_dataset_is_read_again_keeps_the_cells_it_began_with(page, grouped):  # noqa: F811
    _root, store = grouped
    x = ad.read_zarr(store)
    names = [str(name) for name in x.obs_names]
    x.uns["cell_type_colors"] = np.array([f"#{40 + 30 * i:02x}5080" for i in range(x.obs["cell_type"].nunique())])      # colors of its own, which its drawing waits for
    _write(x, store)
    plot, tile = "cell-plot-P", ".tile[data-tile-id='cell-plot-P']"
    _lower(page, large_plot_points=100, names_on_demand_above=100)
    drawing, reading, rows, hold = [], [], [], {"colors": True, "genes": False, "rows": False}

    def keep(kept, kind):
        return lambda route: kept.append(route) if hold[kind] else route.fallback()
    page.route("**/data/uns/**", keep(drawing, "colors"))
    page.route("**/data/genes?**", keep(reading, "genes"))
    page.route(ROWS, lambda route: rows.append(route) if hold["rows"] and "columns=_index" not in route.request.url else route.fallback())
    page.goto(_url(grouped, [plot], {plot: group_plots._plot(id=plot, title="Cell Plot 1", x=LOGGED, color={"type": "obs", "key": "cell_type", "column": ""})},
                   constants=FIRST_GENE))
    _wait(page, lambda: drawing, "the case: the drawing waits for its stored colors")
    _anew(store, "turned")
    hold.update(genes=True, rows=True)
    page.evaluate(READ)
    page.click("#refresh-dataset")
    _wait(page, lambda: reading, "the case: the page has its new cells, and reads the genes")
    hold["colors"] = False
    for route in drawing:
        route.continue_()
    page.wait_for_function("(tile) => { const gd = document.querySelector(tile + ' .js-plotly-plot'); return gd && gd.__largeState && gd.__largeState.index; }", arg=tile, timeout=60000)
    hold["genes"] = False
    for route in reading:
        route.continue_()
    _wait(page, lambda: rows and page.evaluate(LIVE), "the case: the plot of before stands, its new values are on their way")
    points = page.evaluate(ISOLATED.replace("< 26", "< 9"), tile)
    assert len(points) > 3, "the case: points that stand alone"
    for point in points[:3]:
        _own_or_none(page, point, names)


def test_a_large_3d_plot_is_drawn_with_the_focused_cell_marked(page, grouped):  # noqa: F811
    plot, tile = "cell-plot-P", ".tile[data-tile-id='cell-plot-P']"
    _lower(page, large_plot_points=100, names_on_demand_above=100)
    page.goto(_url(grouped, [plot], {plot: group_plots._plot(id=plot, title="Cell Plot 1", x=LOGGED, z=LOGGED, color={"type": "obs", "key": "cell_type", "column": ""})},
                   constants={"focusedCell": _first_cell(grouped[1])}))
    _large_drawn(page, tile, "(tile) => !!document.querySelector(tile + ' .js-plotly-plot')?.data?.length")
    first = page.wait_for_function("""(tile) => { const gd = document.querySelector(tile + ' .js-plotly-plot'), last = gd && gd.data && gd.data[gd.data.length - 1];
        return last && last.name === 'Focused cell' ? [last.x[0]] : false; }""", arg=tile, timeout=60000).json_value()
    print("FIRST", first)
    assert first[0] is not None, "the ring is there as the plot is drawn"
