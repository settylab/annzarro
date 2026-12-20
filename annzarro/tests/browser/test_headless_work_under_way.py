"""A headless export takes a figure only when it shows the page's present state (static/js/app/headless.js, utils/settle-bus.js).

A Cell Table keeps one cell type, a grouping is made of the table and the cell types, a Count Plot counts its groups (a Cell Plot is
coloured by them). The page draws the groups once before the table has its rows and again with them. Until the second answer is drawn
the plot shows numbers of the first, so the page must not call it final, must not hand out its image, and must end the wait when the
answer is a failure. The committed 200-cell fixture: 79 Endothelial, 55 Hepatocyte and 66 Kupffer cells, and the table keeps Kupffer.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import re

import anndata
import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_dark_theme import browser, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_headless_api import OPEN, SETTLED, page  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_memory_guard import STORE  # noqa: E402

TABLE, GROUPING, COUNT, PLOT = "cell-table-a", "cell-grouping-b", "cell-count-d", "cell-plot-c"
DENSITY = "cell-count-e"
KEPT = 66
RIGHT = {"in Cell Table | Kupffer": 66, "not in Cell Table | Endothelial": 79, "not in Cell Table | Hepatocyte": 55}
CONFIGS = {
    TABLE: {"id": TABLE, "columns": [{"type": "obs", "key": "cell_type", "column": ""}], "searchBuilderEnabled": True,
            "searchBuilderConfig": {"logic": "AND", "criteria": [{"condition": "=", "data": "cell_type", "origData": "obs_cell_type_main",
                                                                  "type": "string", "value": ["Kupffer"]}]}},
    GROUPING: {"id": GROUPING, "version": 1, "partitionings": [{"source": {"type": "table", "key": TABLE}},
                                                               {"source": {"type": "obs", "key": "cell_type"}}]},
    COUNT: {"id": COUNT, "version": 1, "mode": "bar", "x": {"source": {"type": "cell-group", "key": GROUPING}}},
    DENSITY: {"id": DENSITY, "version": 1, "mode": "density2d", "x": {"source": {"type": "obsm", "key": "X_umap", "column": "0"}},
              "y": {"source": {"type": "obs", "key": "total_counts"}}, "layers": {"points": True}},
    PLOT: {"id": PLOT, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
           "z": None, "color": {"type": "cell-group", "key": GROUPING}},
}
BARS = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`); const names = gd._fullLayout.xaxis.ticktext;
    const out = {}; gd.data[0].y.forEach((n, i) => { out[names ? names[i] : gd.data[0].x[i]] = n; }); return out; }"""
NAMES = """(id) => document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`).data
    .filter((t) => t.customdata && t.x && t.x.length && [undefined, null, 'az-points'].includes(t.meta) && t.name !== 'Focused Cell').map((t) => [t.name, t.x.length])"""


def _doc(*plots, reads=(TABLE, GROUPING)):
    ids = [*reads, *plots]
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": i} for i in ids], "controlState": {}, "panelConfigs": {i: CONFIGS[i] for i in ids}}
    return {"name": "work under way", "dataset": STORE, "view": {"v": 1, "subset": None, "layout": layout}}


def _is_final(route):
    """Whether a request of the groups is made with the rows the table keeps, so its answer is the one the figure must show."""
    sets = json.loads(route.request.post_data).get("sets") or {}
    return any(_count(s) == KEPT for s in sets.values())


def _count(one):
    """How many cells a set of a request keeps: its bitset (static/js/utils/cell-grouping.js), bit by bit."""
    assert one["encoding"] == "bitset-base64"
    return sum(bin(byte).count("1") for byte in base64.b64decode(one["data"]))


def _estimates_only(route):
    return bool(json.loads(route.request.post_data).get("estimate_only"))


@pytest.mark.parametrize("held_back", ["values", "estimate"])
@pytest.mark.parametrize("plot", [COUNT, PLOT])
def test_a_plot_that_waits_for_its_final_groups_is_not_final_and_is_not_exported(page, plot, held_back):  # noqa: F811
    held, released = [], []

    def hold(route):
        if not released and _is_final(route) and _estimates_only(route) == (held_back == "estimate"):
            held.append(route)
        else:
            route.continue_()

    page.route("**/api/v1/data/cell_groups*", hold)
    assert page.evaluate(OPEN, [_doc(plot), {"dataset": STORE, "timeoutMs": 60000}])["status"] == "success"
    early = page.evaluate(SETTLED, [[plot], {"timeoutMs": 6000}])
    assert early["ok"] is False, f"called final while the final groups are on their way: {early}"
    assert any("new values of" in w["why"] for w in early["waiting"]), early
    assert held, "the final groups were never asked for"
    made = page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, {formats: ['svg'], waitMs: 300})", plot)
    assert "svg" not in made and ("present state" in made.get("refused", "") or "no plot" in made.get("error", "")), list(made)

    released.append(True)
    for route in held:
        route.continue_()
    done = page.evaluate(SETTLED, [[plot], {"timeoutMs": 60000}])
    assert done["ok"] is True and done["panels"][plot]["state"] == "ready", done
    if plot == COUNT:
        assert page.evaluate(BARS, COUNT) == RIGHT
    else:
        assert dict(page.evaluate(NAMES, PLOT)) == RIGHT


@pytest.mark.parametrize("has,says", [({}, "To draw this plot: Choose groups, Add genes."),
                                      ({"cellAxis": {"type": "obs", "key": "cell_type"}}, "To draw this plot: Add genes.")], ids=["empty", "no-genes"])
def test_a_plot_that_asks_for_its_groups_or_genes_ends_the_wait_with_what_it_asks(page, has, says):  # noqa: F811
    plot = "cell-gene-a"
    config = {"id": plot, "title": "Cell-Gene Plot 1", "version": 1, "mode": "dots", "sections": [], **has}
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": plot}], "controlState": {}, "panelConfigs": {plot: config}}
    doc = {"name": "asks", "dataset": STORE, "view": {"v": 1, "subset": None, "layout": layout}}
    assert page.evaluate(OPEN, [doc, {"dataset": STORE, "timeoutMs": 60000}])["status"] == "success"
    done = page.evaluate(SETTLED, [[plot], {"timeoutMs": 15000}])
    assert done["ok"] is True, f"waited for a plot that nothing will draw: {done}"
    assert done["panels"][plot] == {"state": "nodata", "message": says}, done


@pytest.mark.parametrize("has,says", [({"mode": "bar"}, "Choose X to count cells."),
                                      ({"mode": "density", "x": {"source": {"type": "obs", "key": "cell_type"}}}, "needs a numeric X")], ids=["no-axis", "needs-a-number"])
def test_a_count_plot_that_draws_nothing_ends_the_wait_with_what_it_says(page, has, says):  # noqa: F811
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": COUNT}], "controlState": {}, "panelConfigs": {COUNT: {"id": COUNT, "version": 1, **has}}}
    doc = {"name": "asks", "dataset": STORE, "view": {"v": 1, "subset": None, "layout": layout}}
    assert page.evaluate(OPEN, [doc, {"dataset": STORE, "timeoutMs": 60000}])["status"] == "success"
    done = page.evaluate(SETTLED, [[COUNT], {"timeoutMs": 15000}])
    assert done["ok"] is True and done["panels"][COUNT]["state"] == "nodata" and says in done["panels"][COUNT]["message"], done


def test_a_failed_answer_ends_the_wait_and_the_plot_says_so(page):  # noqa: F811
    def fail(route):
        if _is_final(route) and not _estimates_only(route):
            route.fulfill(status=500, content_type="application/json", body='{"error": {"code": "broken", "message": "broken for the test"}}')
        else:
            route.continue_()

    page.route("**/api/v1/data/cell_groups*", fail)
    assert page.evaluate(OPEN, [_doc(COUNT), {"dataset": STORE, "timeoutMs": 60000}])["status"] == "success"
    done = page.evaluate(SETTLED, [[COUNT], {"timeoutMs": 30000}])
    assert done["ok"] is True and done["panels"][COUNT]["state"] == "error", done


def test_an_edit_that_would_wait_for_update_is_applied_where_nobody_can_press_it(page):  # noqa: F811
    """On a large dataset the second answer takes long enough for the page to wait for a press of Update. A headless run has nobody to press it."""
    slowed = []

    def slow(route):
        if not (_is_final(route) and _estimates_only(route)):
            route.continue_()
            return
        answer = route.fetch()
        body = answer.json()
        body["estimate"].update(seconds=1000.0, live_max_s=5.0)
        slowed.append(body["estimate"].get("tier"))
        route.fulfill(response=answer, json=body)

    page.route("**/api/v1/data/cell_groups*", slow)
    assert page.evaluate(OPEN, [_doc(COUNT), {"dataset": STORE, "timeoutMs": 60000}])["status"] == "success"
    done = page.evaluate(SETTLED, [[COUNT], {"timeoutMs": 60000}])
    assert done["ok"] is True and done["panels"][COUNT]["state"] == "ready", done
    assert page.evaluate(BARS, COUNT) == RIGHT
    assert slowed and set(slowed) == {"auto"}


POINTS = """(id) => document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`).data.filter((t) => t.type === 'scattergl')
    .flatMap((t) => Array.from(t.x, (x, i) => [x, t.y[i]]))"""
OBS = re.compile(r"/api/v1/data/(obs|by_path)\b")       # what the cells of the points are read from; the density itself is counted by the server


def test_a_density_is_final_only_with_its_cell_points(page):  # noqa: F811
    """No table and no grouping: the density is drawn first, its cells are read beside it."""
    held, released = [], []
    page.route(OBS, lambda route: route.continue_() if released else held.append(route))
    assert page.evaluate(OPEN, [_doc(DENSITY, reads=()), {"dataset": STORE, "timeoutMs": 60000}])["status"] == "success"
    early = page.evaluate(SETTLED, [[DENSITY], {"timeoutMs": 6000}])
    assert early["ok"] is False, f"called final without its cell points: {early}"
    assert held, "the cells were never asked for"
    made = page.evaluate("(id) => window.annzarroHeadless.exportPanel(id, {formats: ['svg'], waitMs: 300})", DENSITY)
    assert "svg" not in made and "cell points" in made["refused"], list(made)

    released.append(True)
    for route in held:
        route.continue_()
    done = page.evaluate(SETTLED, [[DENSITY], {"timeoutMs": 60000}])
    assert done["ok"] is True and done["panels"][DENSITY]["state"] == "ready", done
    store = anndata.read_zarr(STORE)
    cells = np.column_stack([np.asarray(store.obsm["X_umap"])[:, 0], store.obs["total_counts"]]).astype(np.float32)
    drawn = np.array(page.evaluate(POINTS, DENSITY), dtype=np.float32)
    assert len(drawn) > 0.9 * len(cells), "a cell where the density is next to nothing is left out, not more"
    assert {tuple(p) for p in drawn} <= {tuple(p) for p in cells}, "each point is a cell of the store"


def test_a_density_whose_cell_points_failed_is_an_error_not_a_figure(page):  # noqa: F811
    page.route(OBS, lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": {"code": "broken", "message": "broken for the test"}}'))
    assert page.evaluate(OPEN, [_doc(DENSITY, reads=()), {"dataset": STORE, "timeoutMs": 60000}])["status"] == "success"
    done = page.evaluate(SETTLED, [[DENSITY], {"timeoutMs": 60000}])
    assert done["ok"] is True and done["panels"][DENSITY]["state"] == "error", done


def test_an_export_waits_for_work_that_began_after_the_plot_was_final(page):  # noqa: F811
    """A window resized for the image paints its notices again: the export waits for that, and refuses only when the work does not end."""
    assert page.evaluate(OPEN, [_doc(COUNT), {"dataset": STORE, "timeoutMs": 60000}])["status"] == "success"
    assert page.evaluate(SETTLED, [[COUNT], {"timeoutMs": 60000}])["ok"] is True
    export = """async ([id, endsAfter]) => {
        const { beginWork } = await import('/static/js/utils/settle-bus.js');
        const end = beginWork('a notice to show');
        if (endsAfter) setTimeout(end, endsAfter);
        const made = await window.annzarroHeadless.exportPanel(id, { formats: ['svg'], waitMs: endsAfter ? 10000 : 300 });
        end();
        return made;
    }"""
    made = page.evaluate(export, [COUNT, 120])
    assert "<svg" in made.get("svg", ""), made
    never = page.evaluate(export, [COUNT, 0])
    assert "svg" not in never and "a notice to show" in never["refused"], list(never)


def test_a_plot_that_is_no_longer_final_while_its_image_is_made_gives_none(page):  # noqa: F811
    """A Cell Plot is exported from its own drawing: work that begins in between and does not end is a refusal, not an image."""
    assert page.evaluate(OPEN, [_doc(PLOT), {"dataset": STORE, "timeoutMs": 60000}])["status"] == "success"
    assert page.evaluate(SETTLED, [[PLOT], {"timeoutMs": 60000}])["ok"] is True
    export = """async ([id, begins]) => {
        const { beginWork } = await import('/static/js/utils/settle-bus.js');
        const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
        const figure = gd.__azExportFigure;
        let end = null;
        if (begins) gd.__azExportFigure = (...args) => { end = beginWork('a plot to draw again'); return figure(...args); };
        const made = await window.annzarroHeadless.exportPanel(id, { formats: ['svg'], width: gd._fullLayout.width, height: gd._fullLayout.height, stagedWaitMs: 500 });
        if (end) end();
        return { ...made, began: !!end };
    }"""
    never = page.evaluate(export, [PLOT, True])
    assert never["began"] and "svg" not in never and "a plot to draw again" in never["refused"], list(never)
