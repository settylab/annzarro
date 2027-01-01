"""The header's Refresh after another program has written the dataset's values anew: every plot shows the values of the file as it is now.

The user opens a link, the file changes, the user presses Refresh: with the plots at rest, while a plot still waits for its values (one role of it or all),
while a score or a group's statistic is being computed, and with Refresh pressed twice; the
file has other values, or other values and its cells in another order. What was asked for before the Refresh is answered by the server with
the values of before; the answers are held here, and come while the Refresh runs or after the new load has begun.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import io
import json
import os
import re
import shutil
from csv import reader as csv_reader

import anndata as ad
import numpy as np
import pytest
import zarr
from PIL import Image, PngImagePlugin

from annzarro.tests.browser import test_cell_count_panel as count, test_cell_gene_panel as cell_gene, test_gene_score_tables as tables
from annzarro.tests.browser import test_cell_group_plots as group_plots, test_group_table_column as group_tables
from annzarro.tests.browser import test_moments_cache_verify_browser as moments
from annzarro.tests.browser.test_cell_gene_panel import _url as _grouping_url
from annzarro.tests.browser.test_gene_plot_group_stat import G as GROUP_PLOT, GA, _grouping, _plot, _stat
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import DRAWN, page, saved  # noqa: F401  (page: a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import C as SCORE_TILE, GENES, N_OBS, SCORE, UMAP_Y, _cell, _served, _sig, _url
from annzarro.tests.browser.test_image_and_its_recipe import KINDS, _open, server  # noqa: F401  (server: a fixture)
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.core import grouping_store as gstore
from annzarro.tests.core.moments_helpers import settle
from annzarro.tests.ui_helpers import wait_until_settled

STORE, C, G = "fixture_small.zarr", "cell-plot-A", "gene-plot-A"
LAYER = {"type": "layer", "key": "X", "locked": True}
PLOTS = {C: {**KINDS[C], "x": {**LAYER, "column": "GENE004"}, "y": {**LAYER, "column": "GENE007"}, "color": {**LAYER, "column": "GENE005"}},
         G: {**KINDS[G], "color": {**LAYER, "column": "cell_0002"}}}
#: the sums of x and of the color, over the points of the plot
SUMS = """(id) => { const ts = document.getElementById(`plot-container-${id}`).data.filter((t) => t.customdata), sum = (vs) => vs.reduce((a, v) => a + (Number.isFinite(v) ? v : 0), 0);
    return [sum(ts.flatMap((t) => Array.from(t.x))), sum(ts.flatMap((t) => Array.from(t.marker.color)))]; }"""
#: x and color of every point of the plot by a score, in the order of the cells
POINTS = """(tile) => { const gd = document.querySelector(tile + ' .js-plotly-plot'), out = [];
    for (const d of (gd && gd.data) || []) { const c = d.marker && d.marker.color; if (!d.customdata || !c || typeof c === 'string') continue;
        for (let i = 0; i < d.x.length; i++) out.push([d.y[i], d.x[i], c[i]]); }
    return out.sort((a, b) => b[0] - a[0]).map((p) => p.slice(1)); }"""


def _in_file(path, plot):
    x = ad.read_zarr(path)
    matrix = np.asarray(x.X.todense() if hasattr(x.X, "todense") else x.X)
    rows = [matrix[:, x.var_names.get_loc(g)] for g in ("GENE004", "GENE005")] if plot == C else [matrix[x.obs_names.get_loc(c)] for c in ("cell_0000", "cell_0002")]
    return [float(np.nansum(r)) for r in rows]


def _first_cell(store):
    """The user's focus: a Refresh keeps it, and a page opened without one takes the first cell of the file."""
    return str(ad.read_zarr(store).obs_names[0])


def _written_anew(array):
    array[:] = np.asarray(array[:])[::-1] * 3


def _cells_turned(store):
    """The dataset written anew by another program: every value three times what it was, and the cells in the opposite order: as many as before, each at another place."""
    x = ad.read_zarr(store)[::-1].copy()
    for matrix in [x.X, *(x.layers[k] for k in x.layers if k)]:      # (a newer anndata names X among the layers too, without a name)
        values = matrix.data if hasattr(matrix, "indptr") else matrix
        values *= 3
    with ad.settings.override(zarr_write_format=2):
        x.write_zarr(f"{store}.anew")
    shutil.rmtree(store)
    os.rename(f"{store}.anew", store)


def _refresh(page, while_it_runs=lambda: None):  # noqa: F811
    """Refresh pressed; `while_it_runs` happens when it has let go of what the page held and reads the names."""
    names = []
    page.route("**/data/genes*", lambda route: names.append(route))
    page.click("#refresh-dataset")
    _wait(page, lambda: names, "the case: the Refresh reads the dataset again")
    while_it_runs()
    page.unroute("**/data/genes*")
    for route in names:
        route.continue_()


def _give(held):
    while held:
        route, answer = held.pop()
        route.fulfill(response=answer)


@pytest.mark.parametrize("comes", ["as the Refresh runs", "after the new load has begun"])
@pytest.mark.parametrize("held_roles", ["every value", "x", "color"])
@pytest.mark.parametrize("plot", [C, G], ids=["Cell Plot", "Gene Plot"])
def test_a_plot_that_waits_is_drawn_with_the_values_of_now(page, server, plot, held_roles, comes):  # noqa: F811
    root, data = server
    store, held, asked, open_ = data / STORE, [], [], []
    page.goto(root)
    link = _open(page, server, {plot: PLOTS[plot]}, store=STORE)
    page.goto("about:blank")
    names = ad.read_zarr(store)
    at = {C: [names.var_names.get_loc("GENE004"), names.var_names.get_loc("GENE005")], G: [names.obs_names.get_loc("cell_0000"), names.obs_names.get_loc("cell_0002")]}[plot]
    wanted = {"every value": r"/data/layer/", "x": r"/data/layer/.*[?&](cols|rows)=%d(&|$)" % at[0], "color": r"/data/layer/.*[?&](cols|rows)=%d(&|$)" % at[1]}[held_roles]

    def answer(route):
        asked.append(route.request.url)
        reply = route.fetch()
        if not open_ and re.search(wanted, route.request.url):
            held.append((route, reply))
        else:
            route.fulfill(response=reply)
    page.route(re.compile(r"/data/layer/"), answer)
    page.goto(link)
    _wait(page, lambda: held and len(asked) == {C: 3, G: 2}[plot], "the case: the plot has asked for all its values, and waits")
    old, before = _in_file(store, plot), len(asked)
    _written_anew(zarr.open(str(store), mode="r+")["X"]["data"])
    due = _in_file(store, plot)
    assert not np.allclose(old, due), "the case: the file has other values"
    open_.append(True)
    _refresh(page, (lambda: _give(held)) if comes == "as the Refresh runs" else (lambda: None))
    if held:
        _wait(page, lambda: len(asked) > before, "the new load asks for values of its own")
        _give(held)
    page.wait_for_function(DRAWN, arg=plot, timeout=60000)
    wait_until_settled(page)
    assert np.allclose(page.evaluate(SUMS, plot), due, rtol=1e-4)
    since = asked[before:]
    assert len(since) == len(set(since)), f"nothing is asked for twice: {since}"


@pytest.fixture
def scored(tmp_path_factory):
    proc, root, store = _served(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


def _score_in_file(store, method):
    x = np.asarray(zarr.open(str(store), mode="r")["X"][:]).astype(np.float64)
    genes = x[:, [GENES.index("GENE0001"), GENES.index("GENE0002")]]
    if method == "zscore_mean":
        genes = np.clip((genes - genes.mean(axis=0)) / genes.std(axis=0), -10, 10)
    return np.stack([x[:, GENES.index("GENE0001")], genes.sum(axis=1) if method == "sum" else genes.mean(axis=1)], 1)


WAITS = """(tile) => [...document.querySelectorAll(tile + ' .ps-tag[data-tag="wait"], ' + tile + ' .az-wait')].some((e) => e.offsetParent)"""


def _pixels(png):
    """The size of a saved picture and every pixel, in place of its bytes: Firefox writes a mark of its own into each PNG, another one in each window."""
    image = Image.open(io.BytesIO(png)).convert("RGBA")
    return image.size, image.tobytes()


def test_one_pixel_of_a_saved_picture_counts_and_a_mark_beside_the_pixels_does_not():
    def png(color, mark):
        image = Image.new("RGBA", (4, 3), (230, 127, 88, 255))
        image.putpixel((1, 2), color)
        note, out = PngImagePlugin.PngInfo(), io.BytesIO()
        note.add(b"deBG", mark)
        image.save(out, "PNG", pnginfo=note)
        return out.getvalue()
    one, other_mark = png((230, 127, 88, 255), b"0123456789ABCDEF"), png((230, 127, 88, 255), b"FEDCBA9876543210")
    assert one != other_mark and _pixels(one) == _pixels(other_mark)
    assert _pixels(png((231, 127, 88, 255), b"0123456789ABCDEF")) != _pixels(one)


@pytest.mark.parametrize("how", ["at rest", "at rest, pressed twice", "at rest, and the new score comes late", "being computed"])
@pytest.mark.parametrize("method", ["mean", "sum", "zscore_mean"])
def test_a_gene_score_is_that_of_the_file_as_it_is_now(page, scored, method, how):  # noqa: F811
    root, store = scored
    held, computed, late, under, most = [], [], [], set(), [0]

    def compute(route):
        if (route.request.post_data_json or {}).get("estimate_only"):
            return route.continue_()
        computed.append(route)
        under.add(route.request)
        most[0] = max(most[0], len(under))
        if how == "being computed" and len(computed) == 1:
            held.append((route, route.fetch()))
        elif "late" in how and len(computed) == 2:
            late.append(route)
        else:
            route.continue_()
    page.route("**/data/gene_score*", compute)
    for ended in ("requestfinished", "requestfailed"):
        page.on(ended, lambda request: under.discard(request))
    plot = _cell(x={**LAYER, "column": "GENE0001"}, y=UMAP_Y, color={**SCORE, "column": method, "layer": "X"})
    link = _url(scored, ["cell-plot-C"], {"cell-plot-C": plot, "gene-signature-S": _sig()})
    page.goto(link)
    if how == "being computed":
        _wait(page, lambda: held, "the case: the score is being computed")
    else:
        _wait(page, lambda: len(page.evaluate(POINTS, SCORE_TILE)) == N_OBS, "the score is drawn")
        wait_until_settled(page)
        assert np.allclose(page.evaluate(POINTS, SCORE_TILE), _score_in_file(store, method), atol=1e-3)
    _written_anew(zarr.open(str(store), mode="r+")["X"])
    due, before = _score_in_file(store, method), page.evaluate(POINTS, SCORE_TILE)
    _refresh(page)
    if "late" in how:
        _wait(page, lambda: late, "the case: the score is asked for again, and is not there yet")
        _wait(page, lambda: page.evaluate(WAITS, SCORE_TILE), "the plot says that it waits")
        expect_stays(lambda: page.evaluate(WAITS, SCORE_TILE) and page.evaluate(POINTS, SCORE_TILE) in ([], before),
                     "the answer is held by the test: no old score at the new places, for as long as it takes", page=page, seconds=5)
        late[0].continue_()
    if how == "at rest, pressed twice":
        wait_until_settled(page)
        _refresh(page)
    if held:
        _wait(page, lambda: len(computed) > 1, "the score is asked for again")
    _wait(page, lambda: len(page.evaluate(POINTS, SCORE_TILE)) == N_OBS and np.allclose(page.evaluate(POINTS, SCORE_TILE), due, atol=1e-3), "gene and score are the file's")
    for route, answer in held:
        try:
            route.fulfill(response=answer)
        except Exception as error:      # noqa: BLE001  (the page has let go of it)
            print("LET GO", str(error)[:80])
    wait_until_settled(page)
    assert np.allclose(page.evaluate(POINTS, SCORE_TILE), due, atol=1e-3)
    file, seen = saved(page, "cell-plot-C"), page.evaluate(FIGURES)
    anew = page.context.browser.new_context(viewport=page.viewport_size)
    try:
        other = anew.new_page()
        other.goto(link)
        _wait(other, lambda: len(other.evaluate(POINTS, SCORE_TILE)) == N_OBS, "a page opened anew draws the score")
        wait_until_settled(other)
        assert seen == other.evaluate(FIGURES), "points, hover and colors as on a page opened anew"
        assert file is None or _pixels(file[0]) == _pixels(saved(other, "cell-plot-C")[0]), "and the saved picture"
    finally:
        anew.close()
    # what is computed as the dataset opens again is let go of by its plot, which starts over, and is asked for anew: one more, never one beside the other
    due = 3 if how == "at rest, pressed twice" else 2
    print("COMPUTED", len(computed), "SIDE BY SIDE", most[0])
    assert due <= len(computed) <= due + (how == "being computed") and most[0] == 1, "once for each time the file is read, and never two at a time"


@pytest.fixture
def grouped(tmp_path_factory):
    def make(path):
        return gstore.make_store(str(path), "csr", "zarr", data=moments.DATA)
    proc, root, store = moments._serve_on(tmp_path_factory, make)
    settle(store)
    yield root, store
    proc.terminate()
    proc.wait(10)


def test_a_statistic_of_a_group_that_is_being_computed_is_that_of_the_file_as_it_is_now(page, grouped):  # noqa: F811
    root, store = grouped
    held, computed = [], []

    def compute(route):
        if (route.request.post_data_json or {}).get("estimate_only"):
            return route.continue_()
        computed.append(route)
        if len(computed) == 1:
            held.append((route, route.fetch()))
        else:
            route.continue_()
    page.route("**/data/cell_groups*", compute)
    page.goto(_grouping_url(grouped, [GROUP_PLOT, GA], {GROUP_PLOT: _plot(color=_stat(stat="mean")), GA: _grouping()}), wait_until="commit")
    _wait(page, lambda: held, "the case: the statistic is being computed")
    _written_anew(zarr.open_array(os.path.join(moments._logged_dir(store), "data"), mode="r+"))
    due = np.sort(moments._on_disk(store)[moments.B].astype(np.float64).mean(axis=0))
    _refresh(page)
    _wait(page, lambda: len(computed) > 1, "it is asked for again")
    for route, answer in held:
        try:
            route.fulfill(response=answer)
        except Exception as error:      # noqa: BLE001  (the page has let go of it)
            print("LET GO", str(error)[:80])
    _wait(page, lambda: len(moments._drawn(page)) == len(due) and np.allclose(moments._drawn(page), due, rtol=1e-5, atol=1e-6), "the statistic is the file's")
    wait_until_settled(page)
    assert np.allclose(moments._drawn(page), due, rtol=1e-5, atol=1e-6)


#: what every plot and table on the page shows
FIGURES = """() => { const list = (a) => (a == null || typeof a !== 'object' ? a : Array.from(a, list)), out = [];
    for (const gd of document.querySelectorAll('.js-plotly-plot')) for (const t of gd.data || [])
        out.push([t.name, t.type, list(t.hovertext), t.hovertemplate, list(t.x), list(t.y), list(t.z), list(t.q1), list(t.median), list(t.customdata), list(t.marker && t.marker.color), list(t.marker && t.marker.size)]);
    for (const b of document.querySelectorAll('.dataTables_scrollBody tbody')) out.push(['', 'rows', [...b.querySelectorAll('tr')].map((r) => r.innerText)]);
    return JSON.stringify(out); }"""
MARKERS = cell_gene._sig(cell_gene.S1, "Markers", cell_gene.GENES[:4])
MEASURE = {"kind": "measure"}
POINTS_BY_GROUPING = "the Cell points of a Cell Count, colored by a grouping"
OVER_CELLS = {f"a {mode} of genes over cells": mode for mode in ("box", "violin", "swarm")}
OVER_CELLS |= {f"a {mode} of a gene set as one score over cells": mode for mode in ("box", "violin")}


def _of_a_score(kind):
    """The panels of a link whose figures come from a score or a statistic: which are open, and the settings of all."""
    if kind == "a table's columns":
        return [tables.TID], {tables.TID: tables._table(columns=(tables.OBS, tables.SCORE_COL, tables.MEAN_COL)), tables.SIG: _sig()}
    if kind == "a plot that takes a table's filter on a score":
        above = {**tables.FILTERED, "value": ["0"]}
        name, plot = tables._plot()
        return [tables.TID, name], {tables.TID: tables._table(searchBuilderConfig={"logic": "AND", "criteria": [above]}), name: plot, tables.SIG: _sig()}
    if kind == "a plot that takes a closed table's filter on a column":
        above = {"condition": ">", "data": "score", "origData": "obs_score_main", "type": "num", "value": ["0"]}
        name, plot = tables._plot()
        return [name], {tables.TID: tables._table(columns=(tables.OBS,), searchBuilderConfig={"logic": "AND", "criteria": [above]}), name: plot}
    if kind == "a Cell Plot by scores":
        scores = {axis: {**SCORE, "column": method, "layer": "X"} for axis, method in (("x", "mean"), ("y", "sum"), ("color", "zscore_mean"))}
        return ["cell-plot-C"], {"cell-plot-C": _cell(**scores), tables.SIG: _sig()}
    if kind == "a Cell Count of a score's mean":
        score = {"type": "gene-score", "key": count.SIG, "column": "zscore_mean", "layer": "X"}
        return [count.CC], {count.CC: count._count(mode="bar", x=count.CELL_TYPE, split=count.CONDITION, value=MEASURE, measure={"stat": "mean", "source": score}),
                            count.SIG: {"id": count.SIG, "title": "B score", "genes": [gstore.gene(i) for i in range(12)]}}
    if kind == "a Cell Count of a gene's mean":
        gene = {"type": "layer", "key": "logged", "column": gstore.gene(3)}
        return [count.CC], {count.CC: count._count(mode="bar", x=count.CELL_TYPE, split=count.CONDITION, value=MEASURE, measure={"stat": "mean", "source": gene})}
    if kind == "the Cell points of a Cell Count":
        x, y = ({"source": {"type": "layer", "key": "X", "column": gstore.gene(i)}} for i in (3, 5))
        return [count.CC], {count.CC: count._count(mode="density2d", x=x, y=y, layers={"points": True})}
    if kind == POINTS_BY_GROUPING:
        x, y = ({"source": {"type": "layer", "key": "X", "column": gstore.gene(i)}} for i in (3, 5))
        return [count.CC, cell_gene.GA], {count.CC: count._count(mode="density2d", x=x, y=y, split={"source": {"type": "cell-group", "key": cell_gene.GA}}, layers={"points": True}),
                                          cell_gene.GA: {"id": cell_gene.GA, "title": "Grouping 1", "version": 1, "partitionings": [count.CONDITION]}}
    if kind == "a Cell-Gene Plot of genes by a grouping":
        return [cell_gene.P, cell_gene.GA], {cell_gene.P: cell_gene._plot(cellAxis={"type": "cell-group", "key": cell_gene.GA}, sections=[{"source": cell_gene.S1, "rows": "genes"}]),
                                             cell_gene.GA: {"id": cell_gene.GA, "title": "Grouping 1", "version": 1, "partitionings": [count.CELL_TYPE], "detect_above": 1}, cell_gene.S1: MARKERS}
    if kind in OVER_CELLS:
        rows, more = "set" if "gene set" in kind else "genes", {"mode": OVER_CELLS[kind], "boxes": "gene_cells"}
        return [cell_gene.P], {cell_gene.P: cell_gene._plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": cell_gene.S1, "rows": rows}], **more), cell_gene.S1: MARKERS}
    rows, more = {"a Cell-Gene Plot of genes": ("genes", {}), "a Cell-Gene Plot of a score": ("set", {}),
                  "a Cell-Gene Plot of a score, cell by cell": ("set", {"mode": "box", "boxes": "group_cells", "cellScore": "zscore_mean"})}[kind]
    return [cell_gene.P], {cell_gene.P: cell_gene._plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": cell_gene.S1, "rows": rows}], **more), cell_gene.S1: MARKERS}


def _apart(one, other):
    """Where two of FIGURES differ: which trace or table, which of its fields, and the first few places."""
    fields, out = ["name", "type", "hovertext", "hovertemplate", "x", "y", "z", "q1", "median", "customdata", "color", "size"], []
    for at, (a, b) in enumerate(zip(json.loads(one), json.loads(other))):
        for k, (u, v) in enumerate(zip(a, b)):
            if u != v:
                lists = isinstance(u, list) and isinstance(v, list)
                out.append((at, a[0], "rows" if a[1] == "rows" else fields[k], (len(u), len(v), [(i, m, n) for i, (m, n) in enumerate(zip(u, v)) if m != n][:3]) if lists else (str(u)[:80], str(v)[:80])))
    return out[:6]


def _csv(page, kind):  # noqa: F811
    """The rows of a table's CSV, or of a Cell-Gene Plot's."""
    table = kind == "a table's columns"
    if not table:
        page.click(".cgene-options-btn")
    with page.expect_download(timeout=30000) as got:
        page.click(f"#export-csv-{tables.TID}" if table else "[data-popover='plot-options'] .cgene-csv-btn")
    page.keyboard.press("Escape")
    with open(got.value.path(), encoding="utf-8") as file:
        return [line for line in file.read().splitlines() if not line.startswith("#")]


def _parts(figures):
    """What is drawn, by its kind: the points apart from the density under them."""
    parts = {}
    for one in json.loads(figures):
        parts.setdefault(one[1], []).append(one)
    return parts


def _is_whole(seen, before, due):
    """Whether each part of what is shown is that of before or that of the file as it is now, never one beside the other; a table's cell may say that it waits."""
    for part, marks in _parts(seen).items():
        old, new = before.get(part), due.get(part)
        if marks in (old, new):
            continue
        if part != "rows":
            return False
        was, comes = ({row.split("\t")[0]: row.split("\t") for one in rows or [] for row in one[2]} for rows in (old, new))
        for row in (row.split("\t") for one in marks for row in one[2]):
            if len(row) > 1 and not any(row[0] in of and all(a == b or "computing" in a for a, b in zip(row, of[row[0]])) for of in (was, comes)):
                return False
    return True


def _seen_for_a_while(page):  # noqa: F811
    """Every picture that stands on the page in five seconds."""
    seen = []

    def look():
        now = page.evaluate(FIGURES)
        if now not in seen:
            seen.append(now)
        return True
    expect_stays(look, "the answer is held by the test: what is shown for as long as it takes", page=page, seconds=5)
    return seen


def _at_rest(page):  # noqa: F811
    _wait(page, lambda: len(page.evaluate(FIGURES)) > 100, "something is drawn")
    wait_until_settled(page)
    return page.evaluate(FIGURES)


#: the cells a plot shows, and the words in its own tile
TAKEN = """(id) => { const tile = document.querySelector(`.tile[data-tile-id="${id}"]`), gd = tile.querySelector('.js-plotly-plot');
    return [((gd && gd.data) || []).flatMap((t) => Array.from(t.customdata || [])).map(String).sort(), [...tile.querySelectorAll('.filter-notice, .plot-status')].filter((e) => e.offsetParent).map((e) => e.innerText).join(' ')]; }"""
CLOSED = "a plot that takes a closed table's filter on a column"
KINDS_OF_PANEL = ["a table's columns", "a plot that takes a table's filter on a score", CLOSED, "a Cell Plot by scores", "a Cell Count of a score's mean", "a Cell Count of a gene's mean", "the Cell points of a Cell Count", POINTS_BY_GROUPING, *OVER_CELLS,
                  "a Cell-Gene Plot of genes", "a Cell-Gene Plot of genes by a grouping", "a Cell-Gene Plot of a score", "a Cell-Gene Plot of a score, cell by cell"]


#: of every point its cell's name, x, y and color
BY_NAME = """(id) => document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`).data.filter((t) => t.customdata && t.marker && typeof t.marker.color === 'object')
    .flatMap((t) => Array.from(t.customdata, (one, i) => [String(Array.isArray(one) ? one[0] : one), t.x[i], t.y[i], t.marker.color[i]]))"""


def _open_again(page):  # noqa: F811
    """The closed table opened again, its rows as they stand."""
    page.evaluate("(id) => { window.PanelManager.reopenClosedPanel(id); }", tables.TID)
    page.wait_for_selector(f".tile[data-tile-id='{tables.TID}'] .dataTables_scrollBody tbody tr", timeout=30000)
    wait_until_settled(page)
    return page.evaluate(FIGURES)


def _scores(store):
    """Of every cell in the file, by its name: the mean, the sum and the mean z-score of the two genes."""
    x = ad.read_zarr(store)
    genes = np.asarray(x[:, ["GENE0001", "GENE0002"]].X).astype(np.float64)
    z = np.clip((genes - genes.mean(0)) / genes.std(0), -10, 10)
    return dict(zip(map(str, x.obs_names), np.stack([genes.mean(1), genes.sum(1), z.mean(1)], 1)))


#: each read of values from now on: its address, its body, whether the dataset was there again as it was asked, and its load's signal
READS = """() => { const real = window.fetch; let there = false; window.__reads = [];
    document.addEventListener('datasetChanged', () => { there = true; }, { capture: true, once: true });
    window.fetch = (url, init) => { const body = init && init.body ? String(init.body) : '';
        if (/data\\/(gene_score|cell_groups|layer|genes)/.test(String(url)) && !body.includes('estimate_only')) window.__reads.push([String(url), body, there, init && init.signal]);
        return real(url, init); }; }"""


@pytest.mark.parametrize("anew", ["other values", "cells turned"])
@pytest.mark.parametrize("computing", ["at once", "for a while"])
@pytest.mark.parametrize("kind", KINDS_OF_PANEL)
def test_every_panel_at_rest_shows_the_file_as_it_is_now(page, request, kind, computing, anew):  # noqa: F811
    """Held against the same link opened anew, in a browser that has not seen the dataset; `computing`: what the Refresh has computed comes at once, or late."""
    has_csv = "Cell-Gene" in kind or kind in OVER_CELLS or kind == "a table's columns"
    root, store = request.getfixturevalue("scored" if "table" in kind or "scores" in kind else "grouped")
    link = _url((root, store), *_of_a_score(kind), constants={"focusedCell": _first_cell(store)})
    page.goto(link)
    before, held, late, asked, meanwhile = _at_rest(page), [], [computing == "for a while"], [], []
    taken = page.evaluate(TAKEN, "cell-plot-C")[0] if "filter on a score" in kind else None
    if kind == CLOSED:
        late[0] = computing == "for a while"

    def compute(route):
        estimate = "gene_score" in route.request.url or "cell_groups" in route.request.url
        if estimate and (route.request.post_data_json or {}).get("estimate_only"):
            return route.continue_()
        asked.append((route.request.url, route.request.post_data))
        return held.append(route) if late[0] else route.continue_()
    page.evaluate(READS)
    page.route(re.compile("/data/(gene_score|cell_groups" + ("|layer|genes" if "points" in kind else "") + ("|obs[?]" if kind == CLOSED else "") + ")"), compute)
    if anew == "cells turned":
        _cells_turned(store)
    file = zarr.open(str(store), mode="r+") if anew != "cells turned" else {}
    if kind == CLOSED and file:      # its filter asks for a column of the cells
        _written_anew(file["obs"]["score"])
    for matrix in ([file["X"]] if file else []) + ([file["layers"][k] for k in ("logged", "counts")] if file and "logged" in file["layers"] else []):
        _written_anew(matrix["data"] if hasattr(matrix, "keys") else matrix)
    _refresh(page)
    if late[0]:
        _wait(page, lambda: held, "the case: it is computed anew")
        says = "() => (document.body.innerText.match(/[^\\n]*(Updating|[Cc]omputing|Counting [0-9,]+ cells|is computed|not applied yet)[^\\n]*/g) || []).join(' | ')"
        _wait(page, lambda: page.evaluate(says), "the page says so meanwhile")
        print("SAID MEANWHILE", kind, page.evaluate(says))
        if taken:
            def waits():
                cells, words = page.evaluate(TAKEN, "cell-plot-C")
                return cells in ([], taken) and re.search("Updating|omputing|is computed|not applied yet", words)
            _wait(page, waits, "the plot itself says that its filter waits")
            print("THE PLOT MEANWHILE", len(page.evaluate(TAKEN, "cell-plot-C")[0]), "of", len(taken), page.evaluate(TAKEN, "cell-plot-C")[1])
            expect_stays(waits, "the answer is held by the test: the plot takes no filter of before without a word, for as long as it takes", page=page, seconds=5)
        meanwhile = _seen_for_a_while(page)
        late[0] = False
        for route in held:
            route.continue_()
    wait_until_settled(page)
    beside = page.context.browser.new_context(viewport=page.viewport_size)
    try:
        other = beside.new_page()
        other.goto(link)
        due = _at_rest(other)
        csv = _csv(other, kind) if has_csv else None
        opened = _open_again(other) if kind == CLOSED else None
    finally:
        beside.close()
    old, new = _parts(before), _parts(due)
    same = [k for k in old if old[k] == new.get(k)]
    # with its cells turned the filter lets the same cells through, by name: a row taken by its old place would be another cell
    assert old.keys() == new.keys() and (len(same) < len(old) or (anew == "cells turned" and "filter" in kind)), "the case: the file gives another picture"
    assert "points" not in kind or not [k for k in same if k != "scatter"], f"the case: the density under the points is another too: {same}"
    print("THE SAME IN BOTH FILES", kind, same)
    print("MEANWHILE", kind, [[k for k in _parts(one)] for one in meanwhile])
    assert not [one for one in meanwhile if not _is_whole(one, old, new)], "no value of before stands beside one of the file as it is now"
    for part in new:      # the points and the density under them, each by itself
        _wait(page, lambda: _parts(page.evaluate(FIGURES)).get(part) == new[part], f"the panel's {part} is what the file gives now")
    assert page.evaluate(FIGURES) == due
    if "points" in kind:
        reads = [tuple(one) for one in page.evaluate("() => window.__reads.filter((one) => !(one[3] && one[3].aborted)).map((one) => one.slice(0, 3))")]
        print("READS", len(reads), "OF", page.evaluate("() => window.__reads.length"), "BEGUN BEFORE THE DATASET WAS THERE", len([one for one in reads if not one[2]]))
        assert [one for one in reads if one[2]] and not [one for one in reads if reads.count(one) > 1], "each thing is read once when the dataset is there, and at most once before; what the page gives up for a newer read is none"
    if has_csv:
        assert csv and _csv(page, kind) == csv, "the CSV gives what the file gives now"
    if kind == "a table's columns":
        names, rows = _scores(store), list(csv_reader(csv))
        given = {row[0]: [float(row[-2]), float(row[-1])] for row in rows[1:]}
        print("CSV", rows[0], len(given))
        assert given.keys() == names.keys() and all(np.allclose(given[name], [names[name][2], names[name][0]], atol=1e-3) for name in given), "each cell has its own scores in the CSV"
    if kind == CLOSED:
        x = ad.read_zarr(store)
        assert page.evaluate(TAKEN, "cell-plot-C")[0] == sorted(map(str, x.obs_names[np.asarray(x.obs["score"]) > 0])), "the cells drawn are, by name, those the filter lets through"
        assert _open_again(page) == opened, "and the table opened again shows the same rows as on that page"
    if kind == "a Cell Plot by scores":
        shown, due_by_name = {name: values for name, *values in page.evaluate(BY_NAME, "cell-plot-C")}, _scores(store)
        assert shown.keys() == due_by_name.keys() and all(np.allclose(shown[name], due_by_name[name], atol=1e-3) for name in shown), "each cell has its own scores"


LOGGED = {"type": "layer", "key": "logged", "column": gstore.gene(3)}


def _by_a_group(kind):
    """The panels of a link that show the groups of a column, or a value of one: which are open, and the settings of all."""
    by, group = group_plots.by(group_plots.GA), {group_plots.GA: group_plots._grouping()}
    if kind == "the mean of a group colors a Gene Plot":
        return [GROUP_PLOT, GA], {GROUP_PLOT: _plot(color=_stat(stat="mean"), x={**LOGGED, "column": "CELL0000"}, y={**LOGGED, "column": "CELL0001"}), GA: _grouping()}
    if kind == "it colors a Cell Plot":
        return [group_plots.P, group_plots.GA], {group_plots.P: group_plots._plot(x={**LOGGED, "locked": True}, color=by), **group}
    if kind == "it splits the bars of a Cell Count":
        measure = {"stat": "mean", "source": LOGGED}
        return [count.CC, group_plots.GA], {count.CC: count._count(mode="bar", x=count.CONDITION, split={"source": {"type": "cell-group", "key": group_plots.GA}}, value=MEASURE, measure=measure), **group}
    table = {group_tables.TA: group_tables._table([LOGGED, by], pageLength=100, **({} if kind == "it is a table's column" else {"searchBuilderConfig": group_tables.equals(group_tables.GA, "Grouping 1", "NK cell")}))}
    if kind == "a plot takes a table's filter on it":
        return [group_plots.P, group_tables.TA], {group_plots.P: group_plots._plot(x=LOGGED, tableFilter=group_tables.TA, removeNonTableEntries=True), **table, **group}
    return [group_tables.TA, group_plots.GA], {**table, **group}


@pytest.mark.parametrize("kind", ["the mean of a group colors a Gene Plot", "it colors a Cell Plot", "it splits the bars of a Cell Count",
                                  "it is a table's column", "a table is filtered by it", "a plot takes a table's filter on it"])
@pytest.mark.parametrize("anew", ["other values", "cells turned"])
def test_groups_that_come_late_after_a_refresh_stand_beside_nothing_of_before(page, grouped, kind, anew):  # noqa: F811
    """At rest, the genes' values and the column of the groups written anew, Refresh, and the groups take their time."""
    root, store = grouped
    held, late, link = [], [False], _url(grouped, *_by_a_group(kind), constants={"focusedCell": _first_cell(store)})

    def compute(route):
        if not late[0] or (route.request.post_data_json or {}).get("estimate_only"):
            return route.continue_()
        held.append(route)
    page.route("**/data/cell_groups*", compute)
    page.goto(link)
    before, late[0] = _at_rest(page), True
    if anew == "cells turned":
        _cells_turned(store)
    else:
        file = zarr.open(str(store), mode="r+")
        _written_anew(file["layers"]["logged"]["data"])
        codes = file["obs"]["cell_type"]["codes"]
        codes[:] = np.asarray(codes[:])[::-1]
    _refresh(page)
    _wait(page, lambda: held, "the case: the groups are asked for again")
    meanwhile, late[0] = _seen_for_a_while(page), False
    for route in held:
        route.continue_()
    wait_until_settled(page)
    beside = page.context.browser.new_context(viewport=page.viewport_size)
    try:
        other = beside.new_page()
        other.goto(link)
        due = _at_rest(other)
    finally:
        beside.close()
    old, new = _parts(before), _parts(due)
    # with the cells turned a table gives the same rows, by name: one taken by its old place would be another cell's
    assert old.keys() == new.keys() and (anew == "cells turned" or not [k for k in old if old[k] == new[k]]), "the case: the file gives another picture"
    print("MEANWHILE", kind, [[k for k in _parts(one)] for one in meanwhile])
    assert not [one for one in meanwhile if not _is_whole(one, old, new)], "no value of before stands beside one of the file as it is now"
    wait_until_settled(page)
    now = page.evaluate(FIGURES)
    assert now == due, f"and then it is what the file gives now: {_apart(now, due)}"
    if "colors a" in kind:
        _held_against_the_file(page, store, kind)
    elif "table" in kind:
        x = ad.read_zarr(store)
        group = dict(zip(map(str, x.obs_names), map(str, x.obs["cell_type"])))
        rows = [row.split("\t") for one in _parts(page.evaluate(FIGURES))["rows"] for row in one[2]]
        assert rows and not [row for row in rows if group[row[0]] != row[2]], "each row of the table has its own cell's group"
        print("AGAINST THE FILE", kind, len(rows))


def _held_against_the_file(page, store, kind):  # noqa: F811
    """Each point by its own name: the values of the file, not of another page of this program."""
    x = ad.read_zarr(store)
    logged = np.asarray(x.layers["logged"].todense() if hasattr(x.layers["logged"], "todense") else x.layers["logged"], dtype=np.float64)
    points = page.evaluate("""(id) => document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`).data.filter((t) => (t.customdata || t.text) && !/^Focused/.test(t.name || '')).flatMap((t) =>
        Array.from(t.x, (v, i) => { const of = (t.customdata || t.text)[i], c = t.marker.color; return [t.name, String(Array.isArray(of) ? of[0] : of), v, t.y[i], typeof c === 'object' ? c[i] : null]; }))""",
                           GROUP_PLOT if "Gene" in kind else group_plots.P)
    if "Gene" in kind:
        mean = logged[np.asarray(x.obs["cell_type"] == "B cell")].mean(0)
        at = list(x.obs_names).index("CELL0000")
        due = {str(g): [logged[at, i], logged[at, i], mean[i]] for i, g in enumerate(x.var_names)}
        given = {name: values for _, name, *values in points}
        assert given.keys() == due.keys() and all(np.allclose(given[g], due[g], atol=1e-3) for g in due), f"each gene has the cell's values and the group's mean: {[(g, given.get(g), due[g]) for g in list(due)[:3]]}"
    else:
        value = dict(zip(map(str, x.obs_names), logged[:, list(x.var_names).index(LOGGED["column"])]))
        group = dict(zip(map(str, x.obs_names), map(str, x.obs["cell_type"])))
        assert sorted(name for _, name, *_ in points) == sorted(value), "every cell once"
        wrong = [(name, trace, v, value[name], group[name]) for trace, name, v, *_ in points if abs(v - value[name]) > 1e-3 or trace != group[name]]
        shown = page.evaluate("(id) => document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).data[0].hovertemplate", group_plots.P)
        assert LOGGED["column"] in shown, f"the case: the plot is of that gene: {shown}"
        assert not wrong, f"each cell has its own value and its own group: {len(wrong)} have not: {wrong[:3]}"
    print("AGAINST THE FILE", kind, len(points))
