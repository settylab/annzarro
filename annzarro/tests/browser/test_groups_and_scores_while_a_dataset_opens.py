"""Scores beside a dataset that is being opened: nothing is asked by the cells of before, what was held for them goes as the new ones come, and
however the opening ends, a score chosen beside it or after it is computed. Each cell has its own score of the file, by its name.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import shutil

import anndata
import numpy as np
import pytest

from annzarro.tests.browser import test_gene_score_tables as tables
from annzarro.tests.browser.test_a_grouping_by_a_table_asks_by_its_rows_of_now import NO_GRAPHICS, _press
from annzarro.tests.browser.test_after_a_refresh_the_user_goes_on import COLOR, FOCUS, PLOT, SHOWN, X
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import C as TILE, N_OBS, SCORE, UMAP_Y, _cell, _choose_score, _sig, _url
from annzarro.tests.browser.test_refresh_reads_the_file_again import LAYER, _cells_turned, _scores, scored  # noqa: F401  (scored: a fixture)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import start_open_dataset, wait_for_open, wait_until_settled

MEAN = {**SCORE, "layer": "X", "column": "mean"}
GENE = {**LAYER, "locked": False, "column": COLOR}
#: the gene in focus these rows are written with, the dataset's first: an unlocked column follows the focus, so GENE draws this one
FIRST_GENE = {"focusedGene": "ACTB"}
STRUCTURE, CELLS, GENES = "**/data/dataset_structure?**", "**/data/cells*", "**/data/genes*"
#: the rows on screen: a cell's name and its last value, the score's
ROWS = "() => [...document.querySelectorAll('.dataTables_scrollBody tbody tr')].map((r) => r.innerText.split('\\t')).filter((r) => r.length > 1).map((r) => [r[0].trim(), r[r.length - 1].trim()])"


@pytest.fixture(autouse=True)
def _one_dataset_is_open_at_the_end(page):  # noqa: F811
    """However a row goes, its last word is a dataset that is open: the header does not say for good that one is being opened."""
    yield
    page.wait_for_function("() => window.annzarro.getDataset().status === 'open'", timeout=30000)


def _means(store):
    return {name: row[0] for name, row in _scores(store).items()}


def _drawn(page):  # noqa: F811
    return {name: color for name, _x, _y, _z, color in page.evaluate(SHOWN, TILE)}


def _is(seen, due):
    return len(seen) == len(due) == N_OBS and all(name in due and value is not None and np.isclose(value, due[name], atol=1e-3) for name, value in seen.items())


def _opened(page, served, color, also=(), panels=None):  # noqa: F811
    page.goto(_url(served, [PLOT, *also], {PLOT: _cell(x={**LAYER, "column": X}, y=UMAP_Y, color=color), tables.SIG: _sig(), **(panels or {})}, constants=FIRST_GENE))
    _wait(page, lambda: len(_drawn(page)) == N_OBS, "the case: the plot is drawn")
    wait_until_settled(page)


def _asked(page):  # noqa: F811
    """The addresses of scores asked from now on."""
    asked = []
    page.on("request", lambda one: asked.append(one.url) if "/data/gene_score" in one.url else None)
    return asked


def _stands(page, path):  # noqa: F811
    """Open and at rest; the word of an opening that failed before it may still stand."""
    page.wait_for_function("(want) => { const s = window.annzarro.getDataset(); return s.status === 'open' && s.path === want; }", arg=str(path), timeout=60000)
    wait_until_settled(page)


@pytest.mark.parametrize("overtaken", ["another dataset is chosen before it ends", "it fails"])
def test_a_dataset_whose_refresh_did_not_come_has_its_scores_of_the_file_when_it_is_opened_again(page, scored, overtaken):  # noqa: F811
    _root, store = scored
    beside = str(store).replace(".zarr", "_beside.zarr")
    shutil.copytree(store, beside)
    _opened(page, scored, MEAN)
    before = _means(store)
    assert _is(_drawn(page), before), "the case: the score of the file as it was"
    _cells_turned(store)
    held = []
    fails = overtaken == "it fails"
    page.route(GENES if fails else STRUCTURE, lambda route: (held.append(route), route.fulfill(status=500, body="{}") if fails else None))
    page.click("#refresh-dataset")
    _wait(page, lambda: bool(held), "the case: the Refresh is under way")
    if fails:
        _wait(page, lambda: "Dataset not opened" in page.inner_text("body"), "the case: it failed")
    page.unroute(GENES if fails else STRUCTURE)
    start_open_dataset(page, beside)
    _stands(page, beside)
    assert _is(_drawn(page), before), "the other dataset has its own"
    start_open_dataset(page, str(store))
    wait_for_open(page, str(store))
    wait_until_settled(page)
    due = _means(store)
    assert not _is(before, due), "the case: other scores"
    assert _is(_drawn(page), due), "each cell has its score of the file as it is now"


@pytest.mark.parametrize("chosen", ["while it opens", "after it"])
@pytest.mark.parametrize("fails", ["the structure", "the cells", "the genes"])
def test_a_score_chosen_beside_an_opening_that_fails_is_computed(page, scored, fails, chosen):  # noqa: F811
    """The user presses Refresh and the server does not answer it: the page goes on with the dataset that is open."""
    _root, store = scored
    _opened(page, scored, GENE)
    held, let = [], []
    address = {"the structure": STRUCTURE, "the cells": CELLS, "the genes": GENES}[fails]
    page.route(address, lambda route: route.continue_() if let else held.append(route))      # what is asked after the failure is answered
    page.click("#refresh-dataset")
    _wait(page, lambda: bool(held), "the case: the opening waits")
    if chosen == "while it opens":
        _choose_score(page, "color")
    let.append(1)
    for route in held:
        route.fulfill(status=500, body="{}")
    _wait(page, lambda: "Dataset not opened" in page.inner_text("body"), "the case: it failed")
    if chosen == "after it":
        _choose_score(page, "color")
    _wait(page, lambda: _of_a_score(page) and _is(_drawn(page), _means_of_the_plot(store)), "the score is computed and drawn")


def _of_a_score(page):  # noqa: F811
    return "T cell score" in page.evaluate("(tile) => { const gd = document.querySelector(tile + ' .js-plotly-plot'); return JSON.stringify([(gd.data || []).map((t) => t.marker && t.marker.colorbar), gd.layout.coloraxis || null]); }", TILE)


def _means_of_the_plot(store):
    """A score chosen in the menu is the default one, the mean z-score."""
    return {name: row[2] for name, row in _scores(store).items()}


def test_nothing_is_asked_by_the_cells_of_before_while_a_refresh_reads_the_file(page, scored):  # noqa: F811
    _root, store = scored
    _opened(page, scored, MEAN)
    before = _means(store)
    _cells_turned(store)
    held, hold = [], [1]
    page.route(STRUCTURE, lambda route: held.append(route) if hold else route.continue_())
    asked = _asked(page)
    page.click("#refresh-dataset")
    _wait(page, lambda: bool(held), "the case: the file is being read")
    page.evaluate("() => new Promise((done) => setTimeout(done, 1500))")      # as long as a score takes many times over
    assert not asked, "no score is asked before the cells are there"
    assert _is(_drawn(page), before), "the picture is the one of before, whole"
    hold.clear()
    for route in held:
        route.continue_()
    due = _means(store)
    _wait(page, lambda: _is(_drawn(page), due), "each cell has its score of the file as it is now")
    assert asked


@pytest.mark.parametrize("waits", ["the structure", "the genes"])
@pytest.mark.parametrize("chosen", ["a score in the menu", "another gene in focus"])
def test_a_color_chosen_between_the_press_and_the_new_cells_is_that_of_the_file_as_it_is_now(page, scored, chosen, waits):  # noqa: F811
    """The file is written anew, the user presses Refresh and chooses another color before the dataset is there."""
    _root, store = scored
    _opened(page, scored, GENE)
    places, colors = [_places(store)], {"X · ACTB": [_places(store, "ACTB")], "the new color": [_places(store, "GENE0003"), _means_of_the_plot(store)]}
    _cells_turned(store)
    places.append(_places(store))
    colors["X · ACTB"].append(_places(store, "ACTB"))
    colors["the new color"] += [_places(store, "GENE0003"), _means_of_the_plot(store)]
    held, hold, wrong = [], [1], []

    def look():
        """Each cell at its place of one of the two files, and no two files in one picture."""
        rows = page.evaluate(SHOWN, TILE)
        of = [sum(bool(np.isclose(x, at[name], atol=1e-3)) for name, x, *_rest in rows) for at in places]
        if rows and len(rows) not in of:
            wrong.append(("places", len(rows), of))
        valued = [(name, color) for name, _x, _y, _z, color in rows if isinstance(color, (int, float))]
        now = len(rows) == of[1]
        due = [one[i] for one in (colors["X · ACTB"], colors["the new color"][::2], colors["the new color"][1::2]) for i in ([1] if now else [0])]
        if valued and not any(all(np.isclose(value, one[name], atol=1e-3) for name, value in valued) for one in due):
            wrong.append(("colors", len(valued), "new places" if now else "old places", valued[:2]))
        return rows

    page.route(STRUCTURE if waits == "the structure" else GENES, lambda route: held.append(route) if hold else route.continue_())
    page.click("#refresh-dataset")
    _wait(page, lambda: bool(held), "the case: the file is being read")
    if chosen == "a score in the menu":
        _choose_score(page, "color")
    else:
        page.evaluate(FOCUS, "GENE0003")      # what a click on the gene's row in a table does
    for _ in range(20):
        look()
        page.evaluate("() => new Promise((done) => setTimeout(done, 100))")
    hold.clear()
    for route in held:
        route.continue_()
    last = colors["the new color"][3 if chosen == "a score in the menu" else 2]
    try:
        _wait(page, lambda: look() and _is(_drawn(page), last), "each cell has the color chosen, of the file as it is now")
    finally:
        print("CHOSEN", chosen, "while", waits, "waits: wrong", wrong[:4], "at the end", list(_drawn(page).items())[:2], "due", list(last.items())[:2])
    wait_until_settled(page)
    look()
    assert not wrong, "no picture of two files"


def test_no_value_stands_at_another_cell_while_the_genes_of_the_new_file_are_read(page, scored):  # noqa: F811
    """In the plot and in a table's column; every look, till all are the file's."""
    _root, store = scored
    _opened(page, scored, MEAN, [tables.TID], {tables.TID: tables._table(columns=(tables.OBS, tables.MEAN_COL))})
    before = _means(store)
    _cells_turned(store)
    due = _means(store)
    held, hold, wrong = [], [1], []

    def look(_n=None):
        for where, seen in (("plot", _drawn(page).items()), ("table", page.evaluate(ROWS))):
            for name, value in seen:
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    continue
                if not any(np.isclose(value, one[name], atol=2e-3, rtol=2e-3) for one in (before, due) if name in one):
                    wrong.append((where, name, value))
        return bool(held)

    page.route(GENES, lambda route: held.append(route) if hold else route.continue_())
    page.click("#refresh-dataset")
    _wait(page, look, "the case: the genes are being read")
    for _ in range(20):
        look()
        page.evaluate("() => new Promise((done) => setTimeout(done, 100))")
    hold.clear()
    for route in held:
        route.continue_()
    _wait(page, lambda: look() and _is(_drawn(page), due), "each cell has its score of the file as it is now")
    wait_until_settled(page)
    look()
    rows = [(name, value) for name, value in page.evaluate(ROWS)]
    print("ROWS", len(rows), rows[:2], "WRONG", len(wrong), wrong[:3])
    assert not wrong
    assert rows and all(np.isclose(float(value), due[name], atol=2e-3, rtol=2e-3) for name, value in rows), "and in the table"


def _release(held, hold):
    hold.clear()
    for route in held:
        try:
            route.continue_()
        except Exception:      # its load was ended meanwhile
            pass


@pytest.mark.parametrize("held_at", ["the structure", "the cells", "the genes", "the focus"])
def test_back_while_another_dataset_opens_asks_nothing_of_it_and_keeps_each_cells_score(page, scored, held_at):  # noqa: F811
    """The other one has the same cells the other way round, as many: an answer of it would fit by its length."""
    _root, store = scored
    beside = str(store).replace(".zarr", "_beside.zarr")
    shutil.copytree(store, beside)
    _cells_turned(beside)
    _opened(page, scored, GENE)
    _choose_score(page, "color")
    due = _means_of_the_plot(store)
    _wait(page, lambda: _is(_drawn(page), due), "the case: the plot by the score")
    wait_until_settled(page)
    held, hold, asked = [], [1], []
    page.on("request", lambda one: asked.append(one.post_data) if "/data/gene_score" in one.url and "_beside" in str(one.post_data) else None)
    address = {"the structure": STRUCTURE, "the cells": CELLS, "the genes": GENES, "the focus": "**/data/names*"}[held_at]
    page.route(address, lambda route: held.append(route) if hold else route.continue_())
    start_open_dataset(page, beside)
    _wait(page, lambda: bool(held), "the case: the other one is being opened")
    page.evaluate("() => { history.back(); }")
    page.wait_for_function("() => { const s = window.annzarro.getDataset(); return s && s.path && !s.path.includes('_beside'); }", timeout=30000)
    _release(held, hold)
    wait_for_open(page, str(store))
    wait_until_settled(page)
    if held_at != "the focus":      # there its cells had come, and it may ask for them
        assert not asked, "nothing was asked of the one that did not open"
    _choose_score(page, "color")
    _wait(page, lambda: _is(_drawn(page), due), "each cell has its own score of the dataset that is open")


#: which cells the page holds
PART = "async () => (await import('/static/js/data-manager.js')).DataManager.getSubsetParam()"


def test_a_part_asked_for_before_a_refresh_does_not_stand_for_it(page, scored):  # noqa: F811
    _root, store = scored
    page.goto(_url(scored, [PLOT], {PLOT: _cell(x={**LAYER, "column": X}, y=UMAP_Y, color=MEAN), tables.SIG: _sig()}, subset={"n": N_OBS // 2, "seed": 0, "where": []}))
    _wait(page, lambda: len(_drawn(page)) == N_OBS // 2, "the case: a part is drawn")
    wait_until_settled(page)
    first = page.evaluate(PART)
    parts, part, held, hold = [], [1], [], [1]
    page.route(CELLS, lambda route: parts.append((route, route.fetch())) if part else route.continue_())      # answered by the file of then, on its way until the Refresh waits
    page.route(STRUCTURE, lambda route: held.append(route) if hold and part_asked else route.continue_())
    part_asked = []
    page.click("#subset-part-next")
    _wait(page, lambda: bool(parts), "the case: the names of the next part are awaited")
    part_asked.append(1)
    _cells_turned(store)
    page.click("#refresh-dataset")
    _wait(page, lambda: bool(held), "the case: the Refresh reads the structure")
    part.clear()
    for route, answer in parts:
        route.fulfill(response=answer)
    _wait(page, lambda: page.evaluate(PART) != first, "the case: the later part is there")      # its picture waits for the dataset that opens
    _release(held, hold)
    due = _means(store)
    chosen = page.evaluate("() => JSON.stringify(window.sessionManager.captureView().subset)")
    _stands(page, store)
    seen = _drawn(page)
    assert page.evaluate("() => JSON.stringify(window.sessionManager.captureView().subset)") == chosen, "the later part stays the one that is shown"
    assert len(seen) == N_OBS // 2 and all(np.isclose(value, due[name], atol=1e-3) for name, value in seen.items()), "each cell has its score of the file as it is now"


def test_a_table_alone_has_the_scores_of_the_file_after_a_refresh(page, scored):  # noqa: F811
    _root, store = scored
    page.goto(_url(scored, [tables.TID], {tables.TID: tables._table(columns=(tables.OBS, tables.MEAN_COL)), tables.SIG: _sig()}))
    right = lambda due: (lambda rows: len(rows) > 5 and all(_near(value, due[name]) for name, value in rows))(page.evaluate(ROWS))      # noqa: E731
    _wait(page, lambda: right(_means(store)), "the case: the table shows the score")
    wait_until_settled(page)
    _cells_turned(store)
    page.click("#refresh-dataset")
    due = _means(store)
    _wait(page, lambda: right(due), "each row has its score of the file as it is now")


def _near(shown, value):
    try:
        return np.isclose(float(shown), value, atol=2e-3, rtol=2e-3)
    except ValueError:
        return False


@pytest.mark.parametrize("ends", ["it fails", "Back"])
def test_a_plot_out_of_sight_gives_its_file_once_seen_after_an_opening_that_ended(page, scored, ends):  # noqa: F811
    """Out of sight by a shift of its tile (forced: a user scrolls)."""
    _root, store = scored
    beside = str(store).replace(".zarr", "_beside.zarr")
    shutil.copytree(store, beside)
    _opened(page, scored, GENE)
    _choose_score(page, "color")
    due = _means_of_the_plot(store)
    _wait(page, lambda: _is(_drawn(page), due), "the case: the plot by the score")
    wait_until_settled(page)
    page.evaluate("(tile) => { document.querySelector(tile).style.transform = 'translateY(5000px)'; }", TILE)
    held, hold = [], [1]
    page.route(STRUCTURE, lambda route: held.append(route) if hold else route.continue_())
    start_open_dataset(page, beside)
    _wait(page, lambda: bool(held), "the case: the other one is being opened")
    if ends == "it fails":
        hold.clear()
        for route in held:
            route.fulfill(status=500, body="{}")
        _wait(page, lambda: "Dataset not opened" in page.inner_text("body"), "the case: it failed")
    else:
        page.evaluate("() => { history.back(); }")
    page.wait_for_function("() => document.getElementById('load-progress').hidden", timeout=30000)
    _release(held if ends != "it fails" else [], hold)
    page.evaluate("(tile) => { document.querySelector(tile).style.transform = ''; }", TILE)
    wait_until_settled(page)
    assert len(_drawn(page)) == N_OBS
    files, failures = [], []
    page.on("download", lambda one: files.append(one.suggested_filename))
    page.on("console", lambda message: failures.append(message.text) if message.text.startswith("Error exporting plot") else None)
    _press(page, PLOT, "svg", "full")
    if page.evaluate("() => !!document.createElement('canvas').getContext('webgl')"):
        _wait(page, lambda: bool(files), "its file is given")
        assert files[0].endswith(".svg")
    else:
        says = f".tile[data-tile-id='{PLOT}'] .plot-status"
        _wait(page, lambda: failures and NO_GRAPHICS in (page.text_content(says) or ""), "a browser without graphics says why there is none")
        assert not files


def _other_values(store):
    """The same cells in their order, with nine times the values: turned round twice."""
    _cells_turned(store)
    _cells_turned(store)


@pytest.mark.parametrize("written", ["its cells the other way round", "the same cells with other values"])
@pytest.mark.parametrize("way", ["Back", "chosen again"])
def test_a_dataset_written_anew_while_another_was_open_is_read_whole_when_it_is_opened_again(page, scored, way, written):  # noqa: F811
    """No Refresh. Within the minute in which the page keeps the answers it has."""
    _root, store = scored
    beside = str(store).replace(".zarr", "_beside.zarr")
    shutil.copytree(store, beside)
    _opened(page, scored, MEAN, [tables.TID], {tables.TID: tables._table(columns=(tables.OBS, tables.MEAN_COL))})
    before = _means(store)
    was = {name: x for name, x, _y, _z, _c in page.evaluate(SHOWN, TILE)}
    start_open_dataset(page, beside)
    _stands(page, beside)
    (_cells_turned if written.startswith("its") else _other_values)(store)
    if way == "Back":
        page.go_back()
    else:
        start_open_dataset(page, str(store))
    _stands(page, store)
    due = _means(store)
    seen = page.evaluate(SHOWN, TILE)
    at = _places(store)
    assert not _is(before, due) and any(not np.isclose(was[name], at[name]) for name in at), "the case: other values"
    assert len(seen) == N_OBS and all(np.isclose(x, at[name], atol=1e-3) for name, x, _y, _z, _c in seen), "each cell is at the value the file has for it now"
    assert _is(_drawn(page), due), "and has its score of it"
    rows = page.evaluate(ROWS)
    assert len(rows) > 5 and all(_near(value, due[name]) for name, value in rows), "in the table too"


def _places(store, gene=X):
    """The value of `gene` (the x of the plot) in each cell, as the file has it now."""
    adata = anndata.read_zarr(store)
    values = adata.layers[LAYER["key"]] if LAYER.get("key") not in (None, "", "X") else adata.X
    values = values[:, adata.var_names.get_loc(gene)]
    return dict(zip(adata.obs_names, np.asarray(values.todense() if hasattr(values, "todense") else values).ravel(), strict=True))
