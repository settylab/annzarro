"""A Gene Plot that is still loading as the user chooses other cells: it reads nothing along the cells, so the page starts no load for them, and the one
under way is drawn. By itself this comes about whenever a gene plot takes longer than the user's next choice: a link just opened, 3D just turned on.

A plot that does read the cells is drawn anew with the new ones, and a dataset opened meanwhile, the same one again too, drops what was read before it.
The answers of the server are held until the moment a row is about, and each row looks that the load was under way as the cells changed.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more
engines (default chromium).
"""
import json
import os
import re

import anndata as ad
import numpy as np
import pytest
import zarr

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_gene_plot_group_stat as stat
from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.test_cell_gene_panel import served  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_image_and_its_recipe import KINDS, _file, _open, _press, server  # noqa: F401  (server: a fixture)
from annzarro.tests.browser.test_view_undo import _paste_link
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.integration.test_export_headless import split_recipe
from annzarro.tests.ui_helpers import wait_until_settled

ENGINES = [e for e in os.environ.get("ANNZARRO_BROWSERS", "chromium").split(",") if e]
P = "gene-plot-A"
PLOT = KINDS[P]
LAYER = ("/data/layer",)
VALUES = re.compile(r"/data/layer/")
LOADS = """async (id) => { const box = document.getElementById(`plot-container-${id}`);
    return !!box && (await import('/static/js/utils/load-scope.js')).hasLoads(box); }"""
READY = "async () => (await import('/static/js/data-manager.js')).DataManager.getCells()?.length > 0"
CELLS = "async (n) => (await import('/static/js/data-manager.js')).DataManager.getCells()?.length === n"
NUMBER = "async () => (await import('/static/js/data-manager.js')).DataManager.getDatasetGeneration()"
DRAWN = "(id) => { const gd = document.getElementById(`plot-container-${id}`); return !!(gd && gd._fullLayout && gd.data && gd.data.length); }"
CLEAR = "async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()"
#: what the plot shows and what its settings say
SEEN = """async (id) => { const gd = document.getElementById(`plot-container-${id}`), c = window.PanelManager.getPanel(id).getConfig(), l = gd && gd._fullLayout;
    const drawn = !!l && (gd.data || []).length > 0, title = (a) => (a && a.title && a.title.text) || '', points = drawn ? gd.data.filter((t) => Array.isArray(t.customdata)) : [];
    return { drawn, kind: drawn ? gd.data[0].type : '', xTitle: drawn ? title(l.scene ? l.scene.xaxis : l.xaxis) : '', n: points.reduce((n, t) => n + t.x.length, 0),
             x: points.flatMap((t) => Array.from(t.x)).sort((a, b) => a - b), hover: points.map((t) => [t.hovertemplate || '', Array.from(t.hovertext || []).slice(0, 3)]),
             colors: points.map((t) => [t.name || '', JSON.stringify(t.marker.color).slice(0, 2000)]).sort(), says: (document.querySelector(`.tile[data-tile-id="${id}"] .plot-status`) || {}).textContent || '',
             column: c.x.column, xKey: c.x.key, z: !!c.z, focus: (await import('/static/js/data-manager.js')).DataManager.getFocusedCell() }; }"""


@pytest.fixture(params=ENGINES)
def page(request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        print("ENGINE", browser.browser_type.name, browser.version)
        page = browser.new_context(viewport={"width": 1400, "height": 900}).new_page()
        yield page
        page.unroute_all(behavior="ignoreErrors")
        browser.close()


def _until(page, asks, arg, what):
    """An async question, asked again until it is so (wait_for_function takes the promise itself for a yes)."""
    _wait(page, lambda: page.evaluate(asks, arg), what)


def _dialog(page, n=None):
    """The user's own choice of cells, ready to be applied: `n` of them, or the first number that is offered."""
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    page.locator(f'#subset-presets button[data-n="{n}"]' if n else "#subset-presets button[data-n]").first.click()
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")


def _choose(page, n=100):
    _dialog(page, n)
    page.click("#subset-apply")
    _until(page, CELLS, n, "the new cells are there")


def _under(page, plot=P):
    _until(page, READY, None, "the dataset is open")
    _until(page, LOADS, plot, "the plot loads")


def _layers(page):
    asked = []
    page.on("request", lambda request: asked.append(request.url) if "/data/layer" in request.url else None)
    return asked


def _first_load(page, server, plot=PLOT, keys=LAYER, **more):  # noqa: F811
    """A link just opened, its plot still loading. Returns what lets the answers go."""
    page.goto(server[0])
    link = _open(page, server, {P: plot, **more})
    page.goto("about:blank")
    release = hold(page, keys)
    page.goto(link)
    _under(page)
    return release


def _turning_3d(page, server):  # noqa: F811
    """A plot that stands, and 3D just turned on: everything is read again and held."""
    _open(page, server, {P: PLOT})
    page.evaluate(CLEAR)
    release = hold(page, (*LAYER, "/data/var"))
    page.click(f"#z-axis-toggle-{P}")
    _under(page)
    return release


def _open_link(page, link):
    _paste_link(page, link)
    page.click("#open-link-open")


def _let_go(page, release):
    assert page.evaluate(LOADS, P), "the case: the plot was still loading"
    release()
    wait_until_settled(page)
    return page.evaluate(SEEN, P)


def saved(page, plot=P):
    """The picture of a plot's PNG and its recipe. None in a browser without graphics (WebGL), whose page refuses the file and says so."""
    if not page.evaluate("() => !!document.createElement('canvas').getContext('webgl')"):
        _press(page, plot, "png", "full")
        solid = page.evaluate("(id) => (document.getElementById(`plot-container-${id}`).data || []).some((t) => t.type === 'scatter3d')", plot)
        said = "The image could not be made; try again, or at a smaller size." if solid else "This browser draws no points now: graphics (WebGL) are off for this page."
        page.wait_for_function("(said) => document.body.textContent.includes(said)", arg=said, timeout=60000)
        page.keyboard.press("Escape")
        print("NO WEBGL HERE: no file, and the page says so:", said)
        return None
    with page.expect_download(timeout=60000) as got:
        _press(page, plot, "png", "full")
    page.keyboard.press("Escape")
    return split_recipe(_file(got), "png")


def _names(page, word):
    """Whether the recipe of the saved file names it, where a file is given."""
    file = saved(page)
    return file is None or word in json.dumps(file[1])


@pytest.mark.parametrize("sizes", [[], [100], [100, 50, 100]], ids=["the same cells", "other cells", "three times"])
def test_a_link_just_opened_draws_its_gene_plot(page, server, sizes):  # noqa: F811
    asked = _layers(page)
    release = _first_load(page, server)
    _wait(page, lambda: asked, "the case: both axes are asked for, in one request")
    before = len(asked)
    for n in sizes:
        _choose(page, n)
    seen = _let_go(page, release)
    assert seen["drawn"] and seen["n"] == 20 and seen["xTitle"].endswith("cell_0000"), seen
    assert seen["hover"][0][0], "with its hover"
    assert len(asked) == before, "no request more for the cells"
    assert _names(page, '"cell_0000"')


def test_three_dimensions_turned_on_are_drawn(page, server):  # noqa: F811
    release = _turning_3d(page, server)
    _choose(page)
    seen = _let_go(page, release)
    assert (seen["kind"], seen["z"]) == ("scatter3d", True), seen


def _gene_name(page, axis):
    row = f'.tile[data-tile-id="{P}"] .axis-%s-select[data-axis="{axis}"]'
    page.select_option(row % "type", "var")
    page.wait_for_function("(s) => [...(document.querySelector(s) || { options: [] }).options].some((o) => o.value === 'gene_name')", arg=row % "key")
    page.select_option(row % "key", "gene_name")


@pytest.mark.parametrize("axis", ["x", "color"])
def test_an_axis_chosen_in_the_menus_while_it_loads_is_drawn(page, server, axis):  # noqa: F811
    """As where the same is chosen on a plot at rest, and no other cells after it."""
    _open(page, server, {P: PLOT})
    before = page.evaluate(SEEN, P)
    page.click(f"#z-axis-toggle-{P}")
    wait_until_settled(page)
    _gene_name(page, axis)
    wait_until_settled(page)
    due = page.evaluate(SEEN, P)
    assert due[axis if axis == "x" else "colors"] != before[axis if axis == "x" else "colors"], "the case: the choice changes the points"
    page.goto("about:blank")
    release = _turning_3d(page, server)
    _gene_name(page, axis)
    _choose(page)
    seen = _let_go(page, release)
    assert [seen[k] for k in ("kind", "xTitle", "x", "colors")] == [due[k] for k in ("kind", "xTitle", "x", "colors")]
    assert seen["kind"] == "scatter3d"
    assert _names(page, '"gene_name"')


def test_a_load_that_lands_before_the_panels_are_told_of_the_cells_is_drawn(page, server):  # noqa: F811
    """The page looks for the focused cell in the new ones first, and tells the panels then."""
    release = _first_load(page, server)
    found = hold(page, ("/subset/locate",))
    _dialog(page, 100)
    before = page.evaluate(NUMBER)
    page.click("#subset-apply")
    _until(page, f"async (n) => (await ({NUMBER})()) > n", before, "the cells have changed")
    assert page.evaluate(LOADS, P), "the case: the plot was still loading"
    release()
    page.wait_for_function(DRAWN, arg=P, timeout=60000)
    found()
    wait_until_settled(page)
    assert page.evaluate(SEEN, P)["n"] == 20


def test_cells_chosen_as_its_hover_column_is_read_leave_its_hover_whole(page, server):  # noqa: F811
    """The series are there and the drawing waits for a hover column: what follows the drawing comes as without other cells."""
    hover, came = [], []
    page.on("requestfinished", lambda request: came.append(request.url) if "/data/layer" in request.url else None)
    for other in (False, True):
        came.clear()
        release = _first_load(page, server, {**PLOT, "hoverInfo": [{"type": "var", "key": "gene_name"}]}, ("/data/var",))
        _wait(page, lambda: came, "the case: both axes are in, only the hover column is waited for")
        if other:
            _choose(page)
        hover.append(_let_go(page, release)["hover"])
        page.unroute_all(behavior="ignoreErrors")
    assert "gene_name" in json.dumps(hover[0]), hover[0]
    assert hover[1] == hover[0]


def test_the_cell_in_focus_need_not_be_among_the_new_ones(page, server):  # noqa: F811
    """The axis, the title, the file and the focus name one and the same cell."""
    release = _turning_3d(page, server)
    focus = page.evaluate(SEEN, P)["focus"]
    _choose(page, 50)
    assert not page.evaluate("async (name) => (await import('/static/js/data-manager.js')).DataManager.getCells().includes(name)", focus), "the case: it is not shown"
    seen = _let_go(page, release)
    assert seen["kind"] == "scatter3d" and seen["column"] == seen["focus"] and seen["xTitle"].endswith(seen["focus"]), seen
    assert _names(page, json.dumps(seen["focus"]))


def test_a_gene_plot_by_the_mean_of_a_group_is_of_the_new_cells(page, served):  # noqa: F811
    """It reads the cells: its values are those of the cells shown, as where they were chosen beside a plot at rest."""
    colors = []
    for held in (False, True):
        page.goto("about:blank")
        release = hold(page, LAYER) if held else None
        page.goto(stat._url(served, [stat.G, stat.GA], {stat.G: stat._plot(color=stat._stat()), stat.GA: stat._grouping()}), wait_until="commit")
        if held:
            _under(page, stat.G)
        else:
            page.wait_for_function(DRAWN, arg=stat.G, timeout=60000)
            wait_until_settled(page)
            whole = stat._colours(page)
        before = page.evaluate(NUMBER)
        _dialog(page)
        page.click("#subset-apply")
        _until(page, f"async (n) => (await ({NUMBER})()) > n", before, "the cells have changed")
        if held:
            assert page.evaluate(LOADS, stat.G), "the case: the plot was still loading"
            release()
        page.wait_for_function(DRAWN, arg=stat.G, timeout=60000)
        wait_until_settled(page)
        colors.append(stat._colours(page))
    assert colors[0] and colors[0] != whole, "the case: the mean of these cells is another one"
    assert colors[1] == colors[0]


def test_a_gene_plot_with_a_table_filter_is_loaded_anew(page, server):  # noqa: F811
    asked = _layers(page)
    release = _first_load(page, server, {**PLOT, "tableFilter": "gene-table-T"}, **{"gene-table-T": {}})
    _wait(page, lambda: asked, "the case: both axes are asked for, in one request")
    before = len(asked)
    _choose(page)
    seen = _let_go(page, release)
    assert seen["drawn"] and seen["n"] == 20, seen
    assert len(asked) > before, "it asks for its values again"


def _in_file(path, cell=0):
    x = ad.read_zarr(path).X
    return sorted(float(v) for v in np.asarray(x[cell].todense() if hasattr(x, "todense") else x[cell]).ravel())


@pytest.mark.parametrize("ends", ["it opens", "it fails"])
def test_a_refresh_drops_what_was_read_before_it(page, server, ends):  # noqa: F811
    """The answers of before the Refresh come while it runs, and the file has changed between: nothing of them is drawn."""
    root, data = server
    store = data / "other_small.zarr"
    old, genes = [], []

    def layer(route):
        answer = route.fetch()
        if not old:
            old.append((route, answer))
        else:
            route.fulfill(response=answer)
    page.goto(root)
    link = _open(page, server, {P: PLOT}, store="other_small.zarr")
    page.goto("about:blank")
    page.route(VALUES, layer)
    page.goto(link)
    _under(page)
    _wait(page, lambda: old, "the case: both axes were read of the file as it was, in one request")
    was = _in_file(store)
    values = zarr.open(str(store), mode="r+")["X"]["data"]
    values[:] = values[:] * 3
    assert _in_file(store) != was, "the case: the file is another one"
    page.route("**/data/genes*", lambda route: genes.append(route))
    page.evaluate("() => document.getElementById('refresh-dataset').click()")
    _wait(page, lambda: len(genes) > 0, "the case: the Refresh has taken over")
    assert page.evaluate(LOADS, P), "the case: the plot was still loading"
    for route, answer in old:
        route.fulfill(response=answer)
    nothing = "a drawing of the old answers would come by itself"
    expect_stays(lambda: not page.evaluate(DRAWN, P), nothing, page=page, seconds=2)
    page.unroute("**/data/genes*")
    for route in genes:
        if ends == "it opens":
            route.continue_()
        else:
            route.fulfill(status=500, content_type="application/json", body='{"detail": "made to fail"}')
    if ends == "it opens":
        page.wait_for_function(DRAWN, arg=P, timeout=60000)
        wait_until_settled(page)
        assert np.allclose(page.evaluate(SEEN, P)["x"], _in_file(store), rtol=1e-5)
    else:
        expect_stays(lambda: not page.evaluate(DRAWN, P), nothing, page=page, seconds=2)
        print("AFTER a Refresh that failed:", page.evaluate(SEEN, P)["says"], "|", page.evaluate("() => [...document.querySelectorAll('.notification')].map((e) => e.textContent.trim())"))


def test_another_dataset_opened_meanwhile_has_its_own_values(page, server):  # noqa: F811
    release = _first_load(page, server)
    other = _open(page, server, {P: PLOT}, store="other_small.zarr")
    _choose(page)
    _open_link(page, other)
    release()
    _until(page, "async () => (await import('/static/js/data-manager.js')).DataManager.getCurrentDataset()?.endsWith('other_small.zarr')", None, "that dataset is open")
    page.wait_for_function(DRAWN, arg=P, timeout=60000)
    wait_until_settled(page)
    assert np.allclose(page.evaluate(SEEN, P)["x"], _in_file(server[1] / "other_small.zarr"), rtol=1e-5)


@pytest.mark.parametrize("ends", ["it fails", "the first is opened again"])
@pytest.mark.parametrize("change", ["3D", "the genes' names on x"])
def test_what_is_read_while_another_dataset_opens_is_gone_with_it(page, server, change, ends):  # noqa: F811
    """A plot at rest is changed as another dataset is being opened, which then does not open: the plot is of the one that stays."""
    data = server[1]
    names = zarr.open(str(data / "other_small.zarr"), mode="r+")["var"]["gene_name"]
    names[:] = np.array([f"other {i}" for i in range(names.shape[0])], dtype=object)
    due = _in_file(data / "fixture_small.zarr") if change == "3D" else sorted(ad.read_zarr(data / "fixture_small.zarr").var["gene_name"].astype(str))
    _open(page, server, {P: PLOT})
    genes, layers = [], []
    page.route("**/data/genes*", lambda route: genes.append(route) if "other_small" in route.request.url else route.continue_())
    page.route(re.compile("/data/var[?/]"), lambda route: layers.append((route, route.fetch())) if "other_small" in route.request.url else route.continue_())
    page.evaluate("(path) => { window.annzarro.openDataset(path); }", str(data / "other_small.zarr"))
    _wait(page, lambda: len(genes) > 0, "the case: the other dataset is being opened")
    if change == "3D":
        page.click(f"#z-axis-toggle-{P}")
        _until(page, LOADS, P, "the case: the plot loads")
    else:
        _gene_name(page, "x")
        _wait(page, lambda: len(layers) > 0, "the case: values of the other dataset were read for the plot")
    if ends == "it fails":
        genes[0].fulfill(status=500, content_type="application/json", body='{"detail": "made to fail"}')
    else:
        page.evaluate("(path) => { window.annzarro.openDataset(path); }", str(data / "fixture_small.zarr"))
    _until(page, "async () => (await import('/static/js/data-manager.js')).DataManager.getCurrentDataset()?.endsWith('fixture_small.zarr')", None, "that dataset is open")
    for route, answer in layers:
        route.fulfill(response=answer)
    wait_until_settled(page)
    seen = page.evaluate(SEEN, P)
    print("AFTER", change, ends, seen["kind"], seen["column"], seen["says"])
    assert np.allclose(seen["x"], due, rtol=1e-5) if change == "3D" else sorted(seen["x"]) == due, seen
    assert (seen["kind"] == "scatter3d") == seen["z"] == (change == "3D"), seen
    assert seen["xTitle"].endswith("cell_0000" if change == "3D" else "gene_name"), seen


CANCEL = """(id) => { const tile = document.querySelector(`.tile[data-tile-id='${id}']`), seen = (e) => !!e && e.getClientRects().length > 0;
    const button = [...tile.querySelectorAll('button')].find((e) => e.textContent.trim() === 'Cancel' && seen(e)), tag = tile.querySelector('.ps-tag[data-tag="wait"]');
    if (button) { button.click(); return true; }
    if (seen(tag) && !window.__tagged) { window.__tagged = true; tag.click(); }
    return false; }"""


def test_a_load_the_user_canceled_stays_canceled(page, server):  # noqa: F811
    asked = _layers(page)
    release = _first_load(page, server)
    page.wait_for_function(CANCEL, arg=P, timeout=30000)
    page.wait_for_function("(id) => document.querySelector(`.tile[data-tile-id='${id}']`).textContent.includes('Loading canceled')", arg=P, timeout=20000)
    release()
    before = len(asked)
    _choose(page)
    wait_until_settled(page)
    expect_stays(lambda: not page.evaluate(DRAWN, P), "a load begun for the new cells would draw by itself", page=page, seconds=2)
    assert len(asked) == before, "nothing is asked for it"
    assert "Loading canceled" in page.locator(f".tile[data-tile-id='{P}']").inner_text()


def test_a_plot_at_rest_asks_nothing_for_other_cells(page, server):  # noqa: F811
    _open(page, server, {P: PLOT})
    asked = _layers(page)
    _choose(page)
    wait_until_settled(page)
    assert asked == [] and page.evaluate(SEEN, P)["n"] == 20
