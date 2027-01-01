"""A change that is not drawn, for other reasons than a Cancel while a whole plot loads: the names a Cell Plot shows are still those of the
values it draws, and the next change of an option gives the plot what its settings say.

A color refused for memory, then a new axis; a grouping canceled, then Hide NaN (each column has colors of its own in the dataset); a source
chosen by its type alone; another statistic of the same group; a Refresh that cannot reach the server; a plot at rest, which asks for nothing.
"""

import base64
import json
import re
import urllib.parse

import anndata
import numpy as np
import pandas as pd
import pytest

from annzarro.tests.browser import test_names_are_of_the_values_drawn as names
from annzarro.tests.browser.loading_helpers import hold, start_server
from annzarro.tests.browser.test_memory_guard import SET_FREE
from annzarro.tests.browser.test_names_are_of_the_values_drawn import CANCEL, CELLS, COUNTS, DRAWN, FRAMES, GENES, PARTS, WHOLE, _agrees, _in_the_file, _saved, _named, _open, _step, layer, page  # noqa: F401
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_until_settled

OWN = {"cell_type": ["#112233", "#445566", "#778899"], "batch": ["#aa0000", "#00aa00", "#0000aa"]}
GROUPS = """(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), seen = {};
    for (const t of gd.data || []) if (t.customdata && t.x && t.x.length && typeof t.marker.color === 'string') seen[t.name] = t.marker.color;
    return { seen, title: String((((gd.layout.legend || {}).title) || {}).text || '') }; }"""


POINT = """([id, i]) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), st = gd && gd.__largeState;
    if (!st || !st.index || !gd._fullLayout) return null;
    const full = gd._fullLayout, box = gd.getBoundingClientRect();
    const { X, Y } = st.index, put = (axis, v) => axis._offset + axis.d2p(v);
    return { x: X[i], y: Y[i], at: [box.left + put(full.xaxis, X[i]), box.top + put(full.yaxis, Y[i])], title: String(((full.xaxis || {}).title || {}).text || '') }; }"""
BAR = """(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), t = ((gd && gd.data) || []).find((one) => one.marker && one.marker.colorbar);
    return String((t && t.marker.colorbar.title && t.marker.colorbar.title.text) || ''); }"""


@pytest.fixture(scope="module")
def large(tmp_path_factory):
    """Every plot of this server is a large one: a picture of its points, with a way of its own to draw and to hover."""
    root, proc, data = start_server(tmp_path_factory, config="ui:\n  defaults:\n    large_plot_points: 10\n")
    yield root, data, anndata.read_zarr(data / "fixture_small.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    path = data / "fixture_small.zarr"
    store = anndata.read_zarr(path)
    store.obs["batch"] = pd.Categorical([f"batch {i % 3}" for i in range(store.n_obs)])
    store.uns.update({f"{key}_colors": np.array(colors) for key, colors in OWN.items()})
    store.write_zarr(path)
    yield root, data, store
    proc.terminate()
    proc.wait(10)


def _rgb(color):
    if color.startswith("#"):
        return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    return tuple(round(float(v)) for v in color[color.index("(") + 1:-1].split(",")[:3])


def _own_colors(page, store, key):
    said = page.evaluate(GROUPS, CELLS)
    levels = [str(v) for v in store.obs[key].cat.categories]
    drawn = {name.split(" (")[0]: _rgb(color) for name, color in said["seen"].items()}
    assert drawn == {name: _rgb(color) for name, color in zip(levels, OWN[key])}, f"every group of {key} in its own color"
    assert key in said["title"], said["title"]


def test_a_color_refused_for_memory_then_a_new_axis(page, server):  # noqa: F811
    _open(page, server, CELLS)
    page.evaluate(SET_FREE, 1)
    page.evaluate(PARTS, [CELLS, {"color": layer("GENE005")}])
    _wait(page, lambda: page.locator(f".tile[data-tile-id='{CELLS}']").get_by_text("Color not changed").count() > 0, "the case: the color is refused", 20)
    page.evaluate(SET_FREE, 8e9)
    page.evaluate(PARTS, [CELLS, {"x": COUNTS}])
    wait_until_settled(page)
    assert _agrees(page, server, CELLS, "the axis has come") == ["total_counts", "GENE000"]
    _step(page, CELLS, "map")
    wait_until_settled(page)
    assert _agrees(page, server, CELLS, "another color map")[0] == "total_counts"


def test_a_canceled_grouping_leaves_the_groups_their_own_colors(page, server):  # noqa: F811
    _open(page, server, CELLS)
    page.evaluate(WHOLE, [CELLS, {"color": {"type": "obs", "key": "cell_type", "column": ""}, "categoryPalette": "uns"}])
    wait_until_settled(page)
    _own_colors(page, server[2], "cell_type")
    asked = []
    page.on("request", lambda request: asked.append(request.url) if "batch" in request.url else None)
    release = hold(page, ("batch",))
    try:
        page.evaluate(PARTS, [CELLS, {"color": {"type": "obs", "key": "batch", "column": ""}}])
        _wait(page, lambda: asked, "the case: the other column is asked for, and held", 20)
        page.wait_for_function(CANCEL, arg=CELLS, timeout=15000)
    finally:
        release()
    wait_until_settled(page)
    _own_colors(page, server[2], "cell_type")
    _step(page, CELLS, "hide")
    wait_until_settled(page)
    _own_colors(page, server[2], "cell_type")


@pytest.mark.parametrize("role, chosen", [("color", ("layer", "X")), ("x", ("layer", "X")), ("color", ("cell-grouping", "")), ("x", ("cell-grouping", ""))])
def test_a_source_chosen_by_its_type_alone(page, server, role, chosen):  # noqa: F811
    _open(page, server, CELLS)
    before = _agrees(page, server, CELLS, "opened")
    # what the menu leaves in the settings where the new type has nothing to read yet: nothing is drawn, the plot stays
    page.evaluate("([id, role, [type, key]]) => { Object.assign(window.PanelManager.getPanel(id).getConfig()[role], { type, key, column: '' }); }", [CELLS, role, chosen])
    page.evaluate("([id, role, [type, key]]) => window.PanelManager.getPanel(id).updateConfig({ [role]: { type, key, column: '' } })", [CELLS, role, chosen])
    _step(page, CELLS, "map")
    wait_until_settled(page)
    assert _agrees(page, server, CELLS, "another color map") == before
    file = _saved(page, CELLS)      # its recipe has the half chosen source
    assert file is None or ("X_umap" in str(file[0]) and "GENE000" in str(file[0])), "the file names what it draws"


def test_a_refresh_without_a_server_then_an_option(page, server):  # noqa: F811
    _open(page, server, CELLS)
    page.evaluate(PARTS, [CELLS, {"color": {"type": "obs", "key": "total_counts", "column": ""}}])
    wait_until_settled(page)
    before = page.evaluate(DRAWN, CELLS)
    page.route("**/api/v1/**", lambda route: route.abort())
    page.click("#refresh-dataset")
    page.locator(".notification:has-text('Dataset not opened')").first.wait_for(timeout=30000)
    page.unroute("**/api/v1/**")
    wait_until_settled(page)
    after = page.evaluate(DRAWN, CELLS)
    assert after["x"] == before["x"] and after["color"] == before["color"], "the picture stays"
    first = page.evaluate("(id) => { const t = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).data[0]; return !!t.marker.reversescale; }", CELLS)
    _step(page, CELLS, "map")
    _wait(page, lambda: page.evaluate("(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return !!gd.data[0].marker.reversescale; }", CELLS) != first,
          "the color map follows its button", 20)
    wait_until_settled(page)
    assert _agrees(page, server, CELLS, "after the option") == ["X_umap.0", "total_counts"]


@pytest.mark.parametrize("plot", [CELLS, GENES])
@pytest.mark.parametrize("end", ["fails", "opens"])
def test_an_option_while_another_dataset_opens(page, server, end, plot):  # noqa: F811
    _open(page, server, plot)
    before = _agrees(page, server, plot, "opened")
    page.evaluate("(id) => { window.__first = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).data[0].marker.reversescale; }", plot)
    held, answers = [], {"fails": lambda route: route.abort(), "opens": lambda route: route.continue_()}
    page.route("**/data/genes*", lambda route: held.append(route) if held is not None else answers[end](route))
    page.click("#refresh-dataset")
    _wait(page, lambda: held, "the case: the dataset is being opened again, its genes are held", 30)
    _step(page, plot, "map")
    page.evaluate(FRAMES)
    waiting, held = held, None
    for route in waiting:
        answers[end](route)
    if end == "fails":
        page.locator(".notification:has-text('Dataset not opened')").first.wait_for(timeout=30000)
    turned = "(id) => !!document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).data[0].marker.reversescale !== !!window.__first"
    _wait(page, lambda: page.evaluate(turned, plot), "the picture follows the option without another press", 30)
    wait_until_settled(page)
    assert _agrees(page, server, plot, "at rest") == before
    _in_the_file(page, plot, before)


def _large_agrees(page, large, when):
    """The hover label of a large plot names what its axis and its bar name, and its values are the store's. Returns the two names."""
    page.mouse.move(5, 5)
    _wait(page, lambda: page.evaluate(POINT, [CELLS, 0]), f"{when}: the points can be hovered", 30)
    point = page.evaluate(POINT, [CELLS, 0])
    page.mouse.move(*point["at"], steps=4)
    tip = page.locator(".large-plot-tip")
    _wait(page, lambda: tip.is_visible() and len(tip.locator("div").all_inner_texts()) == 4, f"{when}: the label names the cell and its color", 20)
    cell, x, _, color = tip.locator("div").all_inner_texts()
    named = _named(large[2], CELLS, [cell])
    said = []
    for line, title in ((x, point["title"]), (color, page.evaluate(BAR, CELLS))):
        name, value = line.rsplit(": ", 1)
        source = next(one for one in named if name.endswith(one))
        assert title.endswith(source), f"{when}: the label says {name!r}, the plot {title!r}"
        assert np.isclose(float(value.replace(",", "")), named[source][0], rtol=1e-2, atol=1e-2), f"{when}: {line!r}, the store has {named[source][0]}"
        said.append(source)
    return said


@pytest.mark.parametrize("end", ["canceled", "refused"])
@pytest.mark.parametrize("role, chosen, key", [("x", names.COUNTS, "total_counts"), ("color", layer("GENE005"), "GENE005")])
def test_a_large_plot_whose_change_was_not_drawn(page, large, role, chosen, key, end):  # noqa: F811
    root, data, _ = large
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": CELLS, "controlsVisible": True}], "controlState": {CELLS: True}, "panelConfigs": {CELLS: {"id": CELLS, **names.PLOTS[CELLS]}}}
    view = base64.urlsafe_b64encode(json.dumps({"v": 1, "layout": layout}).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(data / 'fixture_small.zarr'), safe='/')}#view={view}")
    _wait(page, lambda: page.evaluate(POINT, [CELLS, 0]), "the large plot is drawn", 60)
    wait_until_settled(page)
    before = _large_agrees(page, large, "opened")
    if end == "canceled":
        read = key if role == "x" else "/data/layer"      # a large plot asks for a gene by its number
        asked, ended = [], []
        page.on("request", lambda request: asked.append(request.url) if read in request.url else None)
        page.on("requestfailed", lambda request: ended.append(request.url) if read in request.url else None)
        release = hold(page, (read,))
        try:
            page.evaluate(WHOLE, [CELLS, {role: chosen}])
            _wait(page, lambda: asked, "the case: the new values are asked for, and held", 20)
            page.wait_for_function(CANCEL, arg=CELLS, timeout=15000)
            _wait(page, lambda: ended, "the canceled read has ended (a large plot lets it go on for a moment, for a caller that comes back)", 20)
        finally:
            release()
    else:
        page.evaluate(SET_FREE, 1)
        page.evaluate(WHOLE, [CELLS, {role: chosen}])
        _wait(page, lambda: page.locator(f".tile[data-tile-id='{CELLS}']").get_by_text(re.compile("Not drawn|not changed")).count() > 0, "the case: the plot is refused", 20)
        page.evaluate(SET_FREE, 8e9)
    wait_until_settled(page)
    assert _large_agrees(page, large, end) == before
    cell = page.locator(".large-plot-tip div").first.inner_text()
    page.mouse.click(*page.evaluate(POINT, [CELLS, 0])["at"])
    _wait(page, lambda: page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getFocusedCell()") == cell, "a click takes the cell under the label", 20)
    _step(page, CELLS, "map")
    due = [key, before[1]] if role == "x" else [before[0], key]
    _wait(page, lambda: page.evaluate(BAR, CELLS).endswith(due[1]) and page.evaluate(POINT, [CELLS, 0]) and page.evaluate(POINT, [CELLS, 0])["title"].endswith(due[0]), "the option loads the plot, as it is chosen", 30)
    wait_until_settled(page)
    assert _large_agrees(page, large, "after the map") == due
    _in_the_file(page, CELLS, due)


def test_a_plot_at_rest_asks_for_nothing_and_a_canceled_one_loads_once(page, server):  # noqa: F811
    _open(page, server, CELLS)
    reads = []
    page.on("request", lambda request: reads.append(request.url) if "/data/" in request.url else None)
    for step in ("map", "hide", "map", "hide"):
        _step(page, CELLS, step)
        page.evaluate(FRAMES)
        wait_until_settled(page)
    assert reads == [], "an option of a plot that is drawn is a restyle"
    release = hold(page, ("leiden",))
    try:
        page.evaluate(WHOLE, [CELLS, {"color": layer("GENE005"), "hoverInfo": names.HOVER}])
        _wait(page, lambda: any("leiden" in url for url in reads), "the case: the hover text is asked for, and held", 20)
        page.wait_for_function(CANCEL, arg=CELLS, timeout=15000)
    finally:
        release()
    wait_until_settled(page)
    asked = len([url for url in reads if "leiden" in url])
    page.evaluate(FRAMES)
    wait_until_settled(page)
    assert len([url for url in reads if "leiden" in url]) == asked, "after a Cancel nothing loads by itself"
    # four choices in a row while it loads: one plot at the end, of what was chosen
    for step in ("map", "hide", "map", "hide"):
        _step(page, CELLS, step)
    wait_until_settled(page)
    assert len([url for url in reads if "leiden" in url]) <= asked + 1, "one load for the four"
    assert _agrees(page, server, CELLS, "at rest") == ["X_umap.0", "GENE005"]
