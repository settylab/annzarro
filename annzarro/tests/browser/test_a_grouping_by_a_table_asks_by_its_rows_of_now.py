"""A grouping by a table's filter sends the cells that pass by their places. Other cells are shown, or the file is read again in another order, while the
table's own rows are slow: from then on no request may leave with the places of before, and each plot comes to show its cells by their names.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import base64
import os
import shutil
import time

import anndata as ad
import numpy as np
import pytest

from annzarro.tests.browser import test_cell_group_plots as group_plots, test_moments_cache_verify_browser as moments
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import _url
from annzarro.tests.browser.test_image_and_its_recipe import _press, split_recipe
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.core import grouping_store as gstore
from annzarro.tests.core.moments_helpers import settle
from annzarro.tests.ui_helpers import wait_until_settled

TABLE, KIND = "cell-table-T", "B cell"
FILTER = {"logic": "AND", "criteria": [{"condition": "=", "data": "cell_type", "origData": "obs_cell_type_main", "type": "string", "value": [KIND]}]}
LOGGED = {"type": "layer", "key": "logged", "column": gstore.gene(3)}
TALL = {"width": 1400, "height": 1700}      # a plot out of the window asks nothing before it is seen
SECOND = [None, "condition", "batch", "sample"]
PLOTS, GROUPINGS = [f"cell-plot-{one}" for one in "PQRS"], [f"cell-grouping-{one}" for one in "ABCD"]
#: of every point the name of its cell and its trace's name
POINTS = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return ((gd && gd.data) || []).filter((t) => t.customdata).flatMap((t) => Array.from(t.customdata, (one) => [String(Array.isArray(one) ? one[0] : one), String(t.name)])); }"""


@pytest.fixture
def grouped(tmp_path_factory):
    proc, root, store = moments._serve_on(tmp_path_factory, lambda path: gstore.make_store(str(path), "csr", "zarr", data=moments.DATA))
    settle(store)
    yield root, store
    proc.terminate()
    proc.wait(10)


def _panels():
    panels = {TABLE: {"id": TABLE, "title": "Table 1", "columns": [{"type": "obs", "key": "cell_type", "column": ""}], "searchBuilderConfig": FILTER}}
    for i, (plot, grouping, second) in enumerate(zip(PLOTS, GROUPINGS, SECOND)):
        more = [{"source": {"type": "obs", "key": second}}] if second else []
        panels[grouping] = group_plots._grouping(grouping, f"Grouping {i + 1}", [{"source": {"type": "table", "key": TABLE}}, *more])
        panels[plot] = group_plots._plot(id=plot, title=f"Cell Plot {i + 1}", x=LOGGED, color=group_plots.by(grouping))
    return panels


def _turned(store):
    """The file written anew: the same cells the other way round, each with its own values."""
    x = ad.read_zarr(store)[::-1].copy()
    with ad.settings.override(zarr_write_format=2):
        x.write_zarr(f"{store}.anew")
    shutil.rmtree(store)
    os.rename(f"{store}.anew", store)


def _passing(store):
    return (ad.read_zarr(store).obs["cell_type"].astype(str) == KIND).to_numpy()


def _places(body):
    packed = next(iter((body.get("sets") or {}).values()), None)
    return packed and np.unpackbits(np.frombuffer(base64.b64decode(packed["data"]), np.uint8), bitorder="little")[:packed["length"]].astype(bool)


@pytest.mark.parametrize("change", ["the file in another order", "a part of the cells"])
def test_no_request_leaves_with_the_places_of_before(page, grouped, change):  # noqa: F811
    _root, store = grouped
    x = ad.read_zarr(store)
    kinds = dict(zip(map(str, x.obs_names), x.obs["cell_type"].astype(str)))
    sent, held, hold = [], [], []

    def note(request):
        if "/data/cell_groups" in request.url and request.method == "POST":
            body = request.post_data_json or {}
            places = _places(body)
            if places is not None:
                sent.append((round(time.time() * 1000), "estimate" if "estimate_only" in body else "compute", len(places), places))
    page.on("request", note)

    def right():
        seen = [page.evaluate(POINTS, plot) for plot in PLOTS]
        return all(points and any(name.startswith("in ") for _cell, name in points) and all(name.startswith("in ") == (kinds[cell] == KIND) for cell, name in points)
                   for points in seen)
    page.set_viewport_size(TALL)      # a plot out of the window asks nothing before it is seen
    page.goto(_url(grouped, [TABLE, *PLOTS], _panels()))
    _wait(page, right, "the case: each plot shows its groups", timeout=60)
    wait_until_settled(page)
    hold.append(True)
    page.route("**/data/obs?**", lambda route: held.append(route) if hold else route.continue_())
    page.evaluate("() => { window.__there = 0; for (const kind of ['datasetChanged', 'cellsChanged']) document.addEventListener(kind, () => { window.__there++; }); }")
    was, first = _passing(store), len(sent)      # nothing of before is on its way
    if change == "a part of the cells":
        page.click("#subset-button")
        page.wait_for_selector("#subset-apply", state="visible")
        page.check("#subset-enabled")
        page.fill("#subset-n", "600")
        page.press("#subset-n", "Tab")
        page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
        page.click("#subset-apply")
    else:
        _turned(store)
        page.click("#refresh-dataset")
    _wait(page, lambda: held and page.evaluate("() => window.__there"), "the case: the page has its new cells, the table's rows are on their way")
    expect_stays(lambda: len(sent) == first, "nothing is asked by places while the table has no rows of these cells", page=page, seconds=3)
    names = page.evaluate("async () => [...(await import('/static/js/data-manager.js')).DataManager.getCells()].map(String)")
    due = np.array([kinds[name] == KIND for name in names])
    assert len(due) != len(was) or (due != was).any(), "the case: the places of now are not those of before"
    hold.clear()
    for route in held:
        route.continue_()
    try:
        _wait(page, lambda: len(page.evaluate(POINTS, PLOTS[0])) == len(names) and right(), "each plot shows its cells by their names", timeout=60)
    finally:
        after = [(at, kind, "now" if n == len(due) and (places == due).all() else "before" if n == len(was) and (places == was).all() else "other") for at, kind, n, places in sent[first:]]
        print("SENT", change, *after, sep="\n  ")
    wait_until_settled(page)
    assert right(), "and stays so"
    wrong = [one for one in after if one[2] != "now"]
    assert after and not wrong, "every request since the change has the places of now"



SEEN = """(id) => { const r = document.querySelector(`.tile[data-tile-id="${id}"] .plot-container`).getBoundingClientRect(); return r.top < innerHeight && r.bottom > 0; }"""
REFUSED = "Save it again when it is drawn."
NO_GRAPHICS = "graphics (WebGL) are off for this page"


@pytest.mark.parametrize("height", [600, 900])      # below the window from the start; pushed out of it as the controls above it grow
def test_a_plot_out_of_the_window_gives_no_old_picture_and_comes_right_when_it_is_seen(page, grouped, height):  # noqa: F811
    _root, store = grouped
    x = ad.read_zarr(store)
    kinds, files = dict(zip(map(str, x.obs_names), x.obs["cell_type"].astype(str))), []

    def wrong(plot):
        """The cells drawn in a group that is not theirs. A plot that shows no groups at all while it waits has none."""
        points = page.evaluate(POINTS, plot)
        return any(name.startswith("in ") for _cell, name in points) and [one for one in points if one[1].startswith("in ") != (kinds[one[0]] == KIND)]

    def grouped_now(plot):
        return any(name.startswith("in ") for _cell, name in page.evaluate(POINTS, plot))

    def new(plot):
        """The cells stand in the order of the file as it is now, the other way round: the names of a trace go down."""
        names = [cell for cell, _name in page.evaluate(POINTS, plot)]
        return len(names) == x.n_obs and names[0] > names[1]
    page.set_viewport_size(TALL)
    page.goto(_url(grouped, [TABLE, *PLOTS], _panels()))
    _wait(page, lambda: all(len(page.evaluate(POINTS, plot)) == x.n_obs and grouped_now(plot) and not wrong(plot) for plot in PLOTS), "the case: each plot shows its groups", timeout=60)
    wait_until_settled(page)
    page.set_viewport_size({**TALL, "height": height})
    _wait(page, lambda: not any(page.evaluate(SEEN, plot) for plot in PLOTS), "the case: the plots are below the window")
    _turned(store)
    page.evaluate("() => { window.__there = 0; document.addEventListener('datasetChanged', () => { window.__there++; }); }")
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate("() => window.__there"), "the case: the dataset is read again")
    expect_stays(lambda: not any(wrong(plot) for plot in PLOTS), "no cell stands in the groups of another", page=page, seconds=6)
    page.on("download", lambda file: files.append(file))

    graphics = page.evaluate("() => !!document.createElement('canvas').getContext('webgl')")
    if not graphics:
        print("NO WEBGL HERE: a press for a file gives a word, and no file")
    failures = []      # of this press: the word of an earlier one stays in the status line until an image is made
    page.on("console", lambda message: failures.append(message.text) if message.text.startswith("Error exporting plot") else None)

    def made(plot, refused=False):
        """The file of a press, or None where the plot says why it gives none. (To reach its button the page is scrolled: it may be seen by then.)"""
        files.clear()
        failures.clear()
        _press(page, plot, "png", "full")
        page.keyboard.press("Escape")
        says = f".tile[data-tile-id='{plot}'] .plot-status"
        _wait(page, lambda: files or (refused and REFUSED in (page.text_content(says) or "")) or (not graphics and failures and NO_GRAPHICS in (page.text_content(says) or "")),
              "a file, or a word why there is none", timeout=60)
        assert graphics or not files, "a browser without graphics draws no points: no file"
        if not files:
            return None
        with open(files[0].path(), "rb") as file:
            return split_recipe(file.read(), "png")[0]
    early = {plot: made(plot, refused=True) for plot in PLOTS[:2]}
    for plot in PLOTS:
        page.evaluate("(id) => document.querySelector(`.tile[data-tile-id=\"${id}\"] .plot-container`).scrollIntoView({ block: 'center' })", plot)
        _wait(page, lambda: new(plot) and grouped_now(plot) and not wrong(plot), "seen, it shows its new cells by their names", timeout=60)
    wait_until_settled(page)
    for plot, picture in early.items():
        assert picture in (None, made(plot)), "refused, or the picture of its cells of now"
