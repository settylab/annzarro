"""Other cells are chosen and do not come: Cancel, or the read of them fails. The cells of before are still shown, and the plots at rest go on
following their settings: Hide NaN, a table's filter, another color map. By itself: Cancel at "Updating…" where other cells take long.

Each row makes the same change on the same plot twice, without and after such a change of cells, and holds the points and the saved picture side by side. (The table is
chosen as the plot's filter; another filter in a table that a Cell Plot takes already goes another way, and was right before.)

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more
engines (default chromium).
"""
import anndata as ad
import numpy as np
import pytest

from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import CELLS, CLEAR, DRAWN, LOADS, _dialog, _until, page, saved  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_image_and_its_recipe import KINDS, _open, server  # noqa: F401  (server: a fixture)
from annzarro.tests.browser.test_render_drift import _menu_control
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_until_settled

STORE = "other_small.zarr"      # GENE005 has no value in some of its cells
C, G = "cell-plot-A", "gene-plot-A"
TABLE = {C: "cell-table-T", G: "gene-table-T"}
#: of each trace the points it draws, those without a color and those that are hidden; and the colors they are drawn in
SEEN = """(id) => { const gd = document.getElementById(`plot-container-${id}`), points = gd.data.filter((t) => Array.isArray(t.customdata)), axis = gd._fullLayout.coloraxis || {};
    const list = (v) => (v && typeof v === 'object' ? Array.from(v) : []), none = (v) => v === null || (typeof v === 'number' && !Number.isFinite(v));
    return { points: points.map((t) => [list(t.x).filter((v) => !none(v)).length, list(t.marker.color).filter(none).length, list(t.marker.opacity).filter((v) => v === 0).length]),
             map: JSON.stringify(points.map((t) => [t.marker.colorscale, !!t.marker.reversescale, axis.colorscale, !!axis.reversescale])) }; }"""


def _plot(server, plot):  # noqa: F811
    """A plot colored by values some of which are missing, and a table that lets some of its rows through."""
    if plot == C:
        return {**KINDS[C], "color": {"type": "layer", "key": "X", "column": "GENE005", "locked": True}}
    x = ad.read_zarr(server[1] / STORE)
    values = np.asarray(x.X[:, x.var_names.get_loc("GENE005")].todense()).ravel()
    return {**KINDS[G], "color": {"type": "layer", "key": "X", "column": x.obs_names[int(np.flatnonzero(np.isnan(values))[0])], "locked": True}, "removeNonTableEntries": True}


def _table(plot):
    kind, key, asks = ("obs", "total_counts", {"type": "num", "condition": ">", "value": ["5578"]}) if plot == C else ("var", "gene_name", {"type": "string", "condition": "contains", "value": ["1"]})
    return {"columns": [{"type": kind, "key": key, "column": ""}], "searchBuilderConfig": {"logic": "AND", "criteria": [{"data": key, "origData": f"{kind}_{key}_main", **asks}]}}


def _show(page, server, views, plot):  # noqa: F811
    page.goto(server[0])
    link = _open(page, server, views, store=STORE)
    page.goto("about:blank")
    page.goto(link)
    page.wait_for_function(DRAWN, arg=plot, timeout=60000)
    wait_until_settled(page)


def _filter(plot):
    def act(page):  # noqa: F811
        page.select_option(f".tile[data-tile-id='{plot}'] select.table-filter-select", TABLE[plot])
    return act


CHANGES = {"Hide NaN": lambda plot: _menu_control(plot, "hide-nan", "toggle"), "the map reversed": lambda plot: _menu_control(plot, "reverse-colormap", "toggle"), "another map": lambda plot: _menu_control(plot, "color-scale", "select", "Viridis"), "a table's filter": _filter}


def _given_up(page, how, first=lambda: None):  # noqa: F811
    """Other cells chosen by the dialog, which do not come."""
    asked, number = [], page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length")

    def cells(route):
        asked.append(route)
        if how == "failed":
            route.fulfill(status=500, content_type="application/json", body='{"detail": "made to fail"}')
    page.route("**/data/cells*", cells)
    _dialog(page, 50)
    page.click("#subset-apply")
    _wait(page, lambda: len(asked) > 0, "the case: the new cells are asked for")
    if how == "canceled":
        # the change's own Cancel, behind the strip's "Updating…": a plot in its first load has another one, of its own, in its middle
        page.locator('.ps-tag[data-tag="wait"]').filter(visible=True).first.click()
        cancel = page.locator(".ps-pop button").filter(has_text="Cancel").filter(visible=True).first
        if not page.locator(".no-webgl").filter(visible=True).count():
            cancel.click()
        else:       # a browser without graphics (WebGL): Plotly's message over the whole drawn plot takes the pointer, so the mouse's way is not asked here
            assert not page.evaluate("() => document.createElement('canvas').getContext('webgl')"), "the case: this browser has no graphics"
            cancel.evaluate("(button) => button.click()")
            print("NO WEBGL HERE: Cancel is pressed by the page, not by the mouse")
    else:
        page.wait_for_function("() => document.body.innerText.includes('Cell subset not changed')", timeout=30000)
    first()
    page.unroute("**/data/cells*")
    wait_until_settled(page)
    _until(page, CELLS, number, "the case: the cells of before are still the ones shown")


@pytest.mark.parametrize("how", ["canceled", "failed"])
@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("plot", [C, G], ids=["Cell Plot", "Gene Plot"])
def test_a_plot_at_rest_follows_its_settings(page, server, plot, change, how):  # noqa: F811
    views = {plot: _plot(server, plot), TABLE[plot]: _table(plot)}
    if plot == G:
        views[C] = KINDS[C]      # a Gene Plot reads no cells: the plot beside it has the Cancel
    _show(page, server, views, plot)
    before = page.evaluate(SEEN, plot)
    assert CHANGES[change](plot)(page) is not False, "the case: the change is made"
    wait_until_settled(page)
    due, file = page.evaluate(SEEN, plot), saved(page, plot)
    assert due != before, "the case: the change is seen"
    _show(page, server, views, plot)
    _given_up(page, how)
    assert CHANGES[change](plot)(page) is not False, "the case: the change is made"
    wait_until_settled(page)
    assert page.evaluate(SEEN, plot) == due
    assert file is None or saved(page, plot)[0] == file[0], "the file is the picture that is due"
    _dialog(page, 50)
    page.click("#subset-apply")
    _until(page, CELLS, 50, "a change of cells after it goes through")
    wait_until_settled(page)
    assert plot == G or sum(n for n, _, _ in page.evaluate(SEEN, plot)["points"]) <= 50


@pytest.mark.parametrize("how", ["canceled", "failed"])
def test_a_cell_plot_still_loading_beside_it_is_drawn(page, server, how):  # noqa: F811
    """What was read for it is of the cells that stay."""
    plot = {C: KINDS[C]}
    page.goto(server[0])
    link = _open(page, server, plot, store=STORE)
    page.goto("about:blank")
    release = hold(page, ("/data/layer",))
    page.goto(link)
    _until(page, "async () => (await import('/static/js/data-manager.js')).DataManager.getCells()?.length > 0", None, "the dataset is open")
    _until(page, LOADS, C, "the case: the plot loads")

    def lands():
        assert not page.evaluate(DRAWN, C), "the case: nothing is drawn yet"
        release()
    page.evaluate(CLEAR)
    _given_up(page, how, lands)
    page.wait_for_function(DRAWN, arg=C, timeout=30000)
