"""An image, and what its file says of itself, are of one moment, just after the user pressed Export: whatever is on screen when the file is done.

A large image takes seconds, and the user goes on: another point size, gene, filter or zoom, another dataset, the plot closed. The rows hold the image
once as its copy is drawn and once as it is written; by itself this comes about whenever an image takes longer than the user's next press. The measure is
the file made with no hand on the page just before: the picture and the recipe are the same.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import io
import json
import urllib.parse

import numpy as np
import pytest
import zarr
from PIL import Image

from annzarro.tests.browser.loading_helpers import hold, start_server
from annzarro.tests.browser.test_back_ends_the_load import page  # noqa: F401  (a fixture: Chromium and WebKit)
from annzarro.tests.browser.test_cell_group_plots import C, GA, P, TYPES, _plot, by
from annzarro.tests.browser.test_cell_group_plots import _grouping, _open as _open_grouped, _wait_legend
from annzarro.tests.browser.test_large_group_colour import large_served  # noqa: F401  (a fixture: every plot of it is a large one)
from annzarro.tests.browser.test_memory_guard import SET_FREE
from annzarro.tests.browser.test_status_strip import SUBSET
from annzarro.tests.browser.test_view_undo import _paste_link
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.integration.test_export_headless import cli, split_recipe
from annzarro.tests.ui_helpers import wait_until_settled

A, T = "cell-plot-A", "cell-table-T"
X, Y = ({"type": "obsm", "key": "X_umap", "column": c} for c in "01")
GROUP, GENE = {"type": "obs", "key": "cell_type", "column": ""}, {"type": "layer", "key": "X", "column": "GENE004"}
SMALL = {"exportWidth": 800, "exportHeight": 600, "scaleExport": False}
PLOT = {"x": X, "y": Y, "z": None, "color": GENE, "autoPointSize": False, "pointSize": 4, "autoPointOpacity": False, "pointOpacity": 1, **SMALL}
KINDS = {A: PLOT, "gene-plot-A": {"x": {"type": "layer", "key": "X", "column": "cell_0000"}, "y": {"type": "layer", "key": "X", "column": "cell_0001"}, "z": None, **SMALL},
         "cell-count-A": {"version": 1, "mode": "bar", "x": {"source": GROUP}}, "cell-gene-A": {"version": 1, "mode": "dots", "cellAxis": GROUP, "sections": [{"gene": "GENE004"}]}}
PNG = "[data-popover='plot-options'] .az-pop-export-btn[data-format='png'][data-how='full']"
HOLD = """(at) => { const go = new Promise((done) => { window.__letGo = done; }), plotly = window.Plotly, made = plotly.newPlot, written = plotly.Snapshot.svgToImg;
    window.__held = 0;
    if (at === 'drawn') plotly.newPlot = async function (div, data, layout, config) { const out = await made.apply(this, arguments);
        if (config && config._exportedPlot) { window.__held += 1; await go; } return out; };
    else plotly.Snapshot.svgToImg = async function () { window.__held += 1; await go; return written.apply(this, arguments); };
    window.__asBefore = () => { plotly.newPlot = made; plotly.Snapshot.svgToImg = written; }; }"""


def _gaps(data):
    """The other store has no value of GENE005 in half of the cells that express it: a plot by that gene that hides cells without a value leaves them out and says so."""
    x = zarr.open(str(data / "other_small.zarr"), mode="r+")["X"]
    by_cell = x.attrs["encoding-type"] == "csr_matrix"
    values, indices, ends = x["data"][:].astype("float32"), x["indices"][:], x["indptr"][:]
    at = np.flatnonzero(indices == 5) if by_cell else np.arange(ends[5], ends[6])
    values[at[::2]] = np.nan
    x["data"][:] = values


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=_gaps)
    yield root, data
    proc.terminate()
    proc.wait(10)


def _open(page, server, configs, store="fixture_small.zarr", **more):  # noqa: F811
    root, data = server
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in configs]
    layout = {"v": 1, "hierarchy": tiles if len(tiles) == 1 else [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 / len(tiles)}] * len(tiles), "children": tiles}],
              "controlState": {i: True for i in configs}, "panelConfigs": {i: {"id": i, **c} for i, c in configs.items()}}
    view = base64.urlsafe_b64encode(json.dumps({"v": 1, "layout": layout, **more}).encode()).decode().rstrip("=")
    link = f"{root}/?dataset_path={urllib.parse.quote(str(data / store), safe='/')}#view={view}"
    if page.url.startswith(root):
        return link
    page.goto(link)
    page.wait_for_function("(ids) => ids.every((id) => { const g = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return !!(g && g.calcdata && g.data && g.data.length); })",
                           arg=[i for i in configs if i != T and not i.startswith(('cell-grouping', 'gene-signature'))], timeout=60000)      # these draw nothing
    wait_until_settled(page)
    return link


def _press(page, plot, format, how):  # noqa: F811
    """The user's own press: a button of Plot options, or the camera of the plot's toolbar."""
    menu = page.locator("[data-popover='plot-options']")
    page.evaluate(SET_FREE, 1000 if how == "shown" else 8e9)      # "As shown" is offered where the full image does not fit
    if how == "camera":
        page.locator(f".tile[data-tile-id='{plot}'] .js-plotly-plot .main-svg").first.hover(force=True)
        page.locator(f".tile[data-tile-id='{plot}'] .modebar-btn[data-title='Download plot as a png']").click()
        return
    if not menu.is_visible():
        page.locator(f".tile[data-tile-id='{plot}'] button:has-text('Plot options')").first.click()
    menu.locator(f".az-pop-export-btn[data-format='{format}'][data-how='{how}']").first.click()


def _file(download):
    with open(download.value.path(), "rb") as file:
        return file.read()


def _quiet(page, plot=A, format="png", how="full"):  # noqa: F811
    with page.expect_download(timeout=60000) as got:
        _press(page, plot, format, how)
    page.keyboard.press("Escape")
    return _file(got)


def _meanwhile(page, change, at, plot=A, format="png", how="full"):  # noqa: F811
    """The file of a press after which the user does `change` while the image waits."""
    files = []
    page.on("download", lambda file: files.append(file))
    page.evaluate(HOLD, at)
    _press(page, plot, format, how)
    page.wait_for_function("() => window.__held === 1", timeout=60000)
    page.keyboard.press("Escape")
    change()
    assert not files, "the case: the image waited"
    with page.expect_download(timeout=60000) as got:
        page.evaluate("() => window.__letGo()")
    page.evaluate("() => window.__asBefore()")
    return _file(got)


def _same(file, quiet, format="png"):
    (picture, says), (was, said) = split_recipe(file, format), split_recipe(quiet, format)
    assert says == said, "the file says what was on screen at the press"
    assert picture == was, "the picture is the one of the press"


def _size(page):  # noqa: F811
    page.fill(f"#point-size-input-{A}", "14")
    page.press(f"#point-size-input-{A}", "Tab")
    page.wait_for_function("(id) => Math.abs(window.PanelManager.getPanel(id).getConfig().pointSize - 14) < 1", arg=A)      # a size snaps to the next one drawn


def _gene(page):  # noqa: F811
    page.evaluate("async () => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedGene('GENE005'); }")
    page.wait_for_function("(id) => window.PanelManager.getPanel(id).getConfig().color.column === 'GENE005'", arg=A)


def _filter(page):  # noqa: F811
    page.select_option(f".tile[data-tile-id='{A}'] select.table-filter-select", T)
    page.wait_for_function("([id, t]) => window.PanelManager.getPanel(id).getConfig().tableFilter === t", arg=[A, T])


def _zoom(page):  # noqa: F811
    box = page.locator(f".tile[data-tile-id='{A}'] .js-plotly-plot .nsewdrag").bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.3, box["y"] + box["height"] * 0.3)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.6, steps=6)
    page.mouse.up()
    page.wait_for_function("(id) => !!window.PanelManager.getPanel(id).getConfig().viewport2D", arg=A)


def _opacity(page):  # noqa: F811
    page.fill(f"#point-opacity-input-{A}", "0.3")
    page.press(f"#point-opacity-input-{A}", "Tab")
    page.wait_for_function("(id) => window.PanelManager.getPanel(id).getConfig().pointOpacity === 0.3", arg=A)


def _greyed(page):  # noqa: F811
    """The color of the cells the table leaves out, under Plot options."""
    page.locator(f".tile[data-tile-id='{A}'] button:has-text('Plot options')").first.click()
    page.wait_for_selector(f"#not-in-table-color-{A}", state="attached")
    page.evaluate("""([id, color]) => { const field = document.getElementById(`not-in-table-color-${id}`); field.value = color;
        for (const kind of ['input', 'change']) field.dispatchEvent(new Event(kind, { bubbles: true })); }""", [A, "#ff0000"])
    page.wait_for_function("(id) => window.PanelManager.getPanel(id).getConfig().notInTableColor === '#ff0000'", arg=A)
    page.keyboard.press("Escape")


def _turn(page):  # noqa: F811
    box = page.locator(f".tile[data-tile-id='{A}'] .js-plotly-plot").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 90, y + 30, steps=6)
    page.mouse.up()
    page.wait_for_function("(id) => !!window.PanelManager.getPanel(id).getConfig().viewport3D", arg=A)


CHANGES = {"point size": _size, "opacity": _opacity, "the color of the cells left out": _greyed, "gene": _gene, "filter": _filter, "zoom": _zoom, "a turn in space": _turn}
#: what the plot is before the change, beside PLOT
FIRST = {"the color of the cells left out": {"tableFilter": T}, "a turn in space": {"z": {"type": "obs", "key": "total_counts", "column": ""}}}


@pytest.mark.parametrize("at", ["drawn", "written"])
@pytest.mark.parametrize("change", CHANGES)
def test_a_change_while_the_image_is_made_is_not_in_the_file(page, server, change, at):  # noqa: F811
    _open(page, server, {A: {**PLOT, **FIRST.get(change, {})}, T: {"title": "Table", "columns": [GROUP], "searchText": "NK cell"}})
    quiet = _quiet(page)

    def go_on():
        CHANGES[change](page)
        wait_until_settled(page)
    file = _meanwhile(page, go_on, at)
    after = _quiet(page)
    assert split_recipe(after, "png")[0] != split_recipe(quiet, "png")[0], "the case: the change is one that is seen"
    _same(file, quiet)


@pytest.mark.parametrize("then", ["another dataset", "the plot closed", "the plot closed that says what it leaves out"])
def test_the_file_names_the_dataset_and_the_plot_of_the_press(page, server, then):  # noqa: F811
    less = then.endswith("leaves out")
    _open(page, server, {A: PLOT, T: {"title": "Table", "columns": [GROUP]}}, **({"subset": SUBSET} if less else {}))
    if less:
        assert page.evaluate("(id) => (document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).layout.annotations || []).some((one) => one.name === 'coverage-notice')", A), "the case: the image says what the plot leaves out"
    quiet = _quiet(page, format="svg")

    def go_on():
        if then.startswith("the plot closed"):
            page.locator(f".tile-container .tile[data-tile-id='{A}'] .tile-close").click()
            page.wait_for_function("(id) => !document.querySelector(`.tile-container .tile[data-tile-id='${id}']`)", arg=A)
            return
        _paste_link(page, _open(page, server, {A: PLOT}, "other_small.zarr"))
        page.click("#open-link-open")
        page.wait_for_function("() => window.annzarro.getDataset().status === 'open' && window.annzarro.getDataset().path.endsWith('other_small.zarr')", timeout=60000)
    _same(_meanwhile(page, go_on, "drawn", format="svg"), quiet, "svg")


WAYS = [(A, "svg", "full", "drawn"), (A, "png", "camera", "written"), (A, "png", "shown", "written"), ("gene-plot-A", "png", "full", "written"),
        ("cell-count-A", "png", "full", "written"), ("cell-gene-A", "png", "full", "written")]


@pytest.mark.parametrize("plot,format,how,at", WAYS, ids=["SVG", "the camera", "as shown", "a Gene Plot", "a Cell Count Plot", "a Cell-Gene Plot"])
def test_every_way_to_a_file_and_every_plot(page, server, plot, format, how, at):  # noqa: F811
    _open(page, server, {plot: KINDS[plot]})
    quiet = _quiet(page, plot, format, how)

    def go_on():
        page.evaluate(SET_FREE, 8e9)
        page.evaluate("async (id) => { const p = window.PanelManager.getPanel(id); if (p.refreshPlot) { p.updateConfig({ fontSize: 21 }); await p.refreshPlot(); } else p.updateConfig({ look: { ...(p.getConfig().look || {}), fontSize: 21 } }); }", plot)
        wait_until_settled(page)
        assert page.evaluate("(id) => JSON.stringify(window.PanelManager.saveLayout().panelConfigs[id]).includes('21')", plot), "the case: the text has another size"
    _same(_meanwhile(page, go_on, at, plot, format, how), quiet, format)


def test_the_automatic_size_of_one_image_is_not_told_of_the_next(page, server):  # noqa: F811
    """A full image, then the plot as shown: nobody changes anything."""
    _open(page, server, {A: {**PLOT, "autoPointSize": True, "exportWidth": 2400, "exportHeight": 1600}})
    first = _quiet(page, how="shown")
    full = split_recipe(_quiet(page), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][A]
    assert full["pointSize"] > 0, "the case: the full image tells the size it was drawn with"
    _same(_quiet(page, how="shown"), first)


@pytest.mark.parametrize("at", ["drawn", "written"])
def test_an_undo_that_draws_the_plot_anew_leaves_the_image_begun_before_it(page, server, at):  # noqa: F811
    """One step opens the other plot again and gives this one its size back: this plot's box is a new one while the image of the old is made."""
    other = "cell-plot-B"
    _open(page, server, {A: PLOT, other: {**PLOT, "color": GROUP}})
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    entry = page.evaluate("() => history.state.azIdx || 0")
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == entry, "for 3 s a view just opened takes what no hand changed as its own (LANDING_MS)", page=page, seconds=3.5, interval=0.5)
    page.evaluate("""([a, b]) => { const panel = window.PanelManager.getPanel(a); panel.updateConfig({ pointSize: 12 }); panel.refreshPlot();
        document.querySelector(`.tile-container .tile[data-tile-id="${b}"] .tile-close`).click(); document.dispatchEvent(new Event('change', { bubbles: true })); }""", [A, other])
    page.wait_for_function("([b, at]) => !document.querySelector(`.tile-container .tile[data-tile-id='${b}']`) && (history.state.azIdx || 0) === at + 1", arg=[other, entry], timeout=30000)
    wait_until_settled(page)
    quiet = _quiet(page)

    def undo():
        page.evaluate("(id) => { window.__box = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); }", A)
        page.click("#view-undo")
        page.wait_for_function("(at) => (history.state.azIdx || 0) === at", arg=entry, timeout=30000)
        page.wait_for_function("(b) => !!document.querySelector(`.tile-container .tile[data-tile-id='${b}'] .js-plotly-plot`)", arg=other, timeout=30000)
        page.wait_for_function("(a) => window.PanelManager.getPanel(a).getConfig().pointSize === 4", arg=A, timeout=30000)
        wait_until_settled(page)
        assert not page.evaluate("() => document.contains(window.__box)"), "the case: the plot was drawn anew in another box"
    _same(_meanwhile(page, undo, at), quiet)


@pytest.mark.parametrize("then", ["another gene", "the plot closed", "the plot closed that says what it leaves out"])
def test_no_file_where_the_plot_changed_before_its_data_were_taken(page, server, then):  # noqa: F811
    """Between the press and the copy the page waits for its fonts (here they are held; not known how often a font is late once the page stands)."""
    less = then.endswith("leaves out")
    _open(page, server, {A: PLOT, T: {"title": "Table", "columns": [GROUP]}}, **({"subset": SUBSET} if less else {}))
    if less:
        assert page.evaluate("(id) => (document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).layout.annotations || []).some((one) => one.name === 'coverage-notice')", A), "the case: the image says what is left out"
    files = []
    page.on("download", lambda file: files.append(file))
    page.evaluate("""() => { const own = document.fonts.load.bind(document.fonts); window.__asked = 0;
        const go = new Promise((done) => { window.__fonts = done; }); document.fonts.load = async (...a) => { window.__asked += 1; await go; return own(...a); }; }""")
    _press(page, A, "png", "full")
    page.wait_for_function("() => window.__asked > 0", timeout=20000)
    page.keyboard.press("Escape")
    release = hold(page, ("/data/layer",))        # the values of a gene
    if then == "another gene":
        page.evaluate("async () => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedGene('GENE005'); }")
        page.wait_for_function("(id) => window.PanelManager.getPanel(id).getConfig().color.column === 'GENE005'", arg=A)
    else:
        page.locator(f".tile-container .tile[data-tile-id='{A}'] .tile-close").click()
        page.wait_for_function("(id) => !document.querySelector(`.tile-container .tile[data-tile-id='${id}']`)", arg=A)
    page.evaluate("() => { window.__fonts(); }")
    if then == "another gene":
        page.wait_for_function("(id) => { const s = document.querySelector(`.tile[data-tile-id='${id}'] .plot-status`); return !!s && s.textContent.includes('Save it again when it is drawn.'); }",
                               arg=A, timeout=30000)
    else:
        page.wait_for_function("() => [...document.querySelectorAll('.notification')].some((one) => one.textContent.includes('The plot was closed or replaced, so nothing was saved. Press Export again if you still want it.'))", timeout=30000)
    release()
    wait_until_settled(page)
    assert not files, "nothing was saved"
    if then == "another gene":
        assert split_recipe(_quiet(page), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][A]["color"]["column"] == "GENE005", "pressed again it is saved"


@pytest.mark.parametrize("plot, config, role, chosen", [(A, PLOT, "color", "GENE005"), (A, {**PLOT, "x": GENE, "color": GROUP}, "x", "GENE005"), ("gene-plot-A", KINDS["gene-plot-A"], "x", "cell_0002"),
                                                        (A, {**PLOT, "leaves": "out"}, "color", "GENE005"), (A, {**PLOT, "leaves": "out", "margins": {"l": 80, "r": 80, "t": 150, "b": 60, "pad": 4}}, "color", "GENE005"),
                                                        (A, {**PLOT, "hideNaN": True, "store": "other_small.zarr"}, "color", "GENE005")],
                         ids=["a color", "an axis", "a Gene Plot", "a color of a plot that says what it leaves out", "and has more room above than that needs", "a color that some cells lack"])
def test_the_first_moment_an_image_may_be_taken_after_another_choice_the_plot_shows_it(page, server, plot, config, role, chosen):  # noqa: F811
    """The user chooses another gene (or cell) while an image waits for its fonts, and its turn comes just as the values have: picture and recipe are of one view."""
    _open(page, server, {plot: {k: v for k, v in config.items() if k not in ("leaves", "store")}}, config.get("store", "fixture_small.zarr"), **({"subset": SUBSET} if "leaves" in config else {}))
    says_so = "() => (document.querySelector('.tile .js-plotly-plot').layout.annotations || []).some((one) => one.name === 'coverage-notice')"
    before, was_there = _quiet(page, plot), page.evaluate(says_so)
    if "margins" in config:
        assert page.evaluate("() => document.querySelector('.tile .js-plotly-plot').layout.margin.t") == 150, "the case: the plot's own room above"
    page.evaluate("""() => { const own = document.fonts.load.bind(document.fonts); window.__asked = 0;
        const go = new Promise((done) => { window.__fonts = done; }); document.fonts.load = async (...a) => { window.__asked += 1; await go; return own(...a); }; }""")
    with page.expect_download(timeout=60000) as got:
        _press(page, plot, "png", "full")
        page.wait_for_function("() => window.__asked > 0", timeout=20000)
        asked = page.evaluate("""async (chosen) => { const { notFinal } = await import('/static/js/utils/load-scope.js'), { DataManager } = await import('/static/js/data-manager.js');
            const gd = document.querySelector('.tile .js-plotly-plot'), task = () => new Promise((go) => { const c = new MessageChannel(); c.port1.onmessage = go; c.port2.postMessage(0); });
            if (chosen.startsWith('GENE')) DataManager.setFocusedGene(chosen); else DataManager.setFocusedCell(chosen);
            const first = notFinal(gd), until = performance.now() + 20000;
            while (notFinal(gd) && performance.now() < until) await task();
            const last = notFinal(gd); window.__fonts(); return [first, last]; }""", chosen)
    assert asked[0] and not asked[1], f"the case: it was under way, and then no more: {asked}"
    (picture, says), (was, _) = split_recipe(_file(got), "png"), split_recipe(before, "png")
    assert says["panel_set"]["view"]["layout"]["panelConfigs"][plot][role]["column"] == chosen and picture != was, "the file names the new choice, and its picture is not the old one's"
    wait_until_settled(page)
    assert (was_there, page.evaluate(says_so)) == ("leaves" in config, "leaves" in config or "store" in config), "the case: what the plot leaves out, before and now"
    assert picture == split_recipe(_quiet(page, plot), "png")[0], "it is the plot as it stands now"


@pytest.mark.parametrize("change", ["point size", "gene"])
def test_a_change_just_before_the_press_is_in_both_or_nothing_is_saved(page, server, change):  # noqa: F811
    """The user changes the plot and presses Export in the same breath: the plot may still show the old view."""
    _open(page, server, {A: PLOT, T: {"title": "Table", "columns": [GROUP]}})
    before, files = _quiet(page), []
    page.on("download", lambda file: files.append(file))
    page.locator(f".tile[data-tile-id='{A}'] button:has-text('Plot options')").first.click()
    page.wait_for_selector(PNG)
    page.evaluate("""async ([change, id, png]) => { const { DataManager } = await import('/static/js/data-manager.js');
        if (change === 'gene') DataManager.setFocusedGene('GENE005');
        else { const field = document.getElementById(`point-size-input-${id}`); field.value = '14'; field.dispatchEvent(new Event('input', { bubbles: true })); field.dispatchEvent(new Event('change', { bubbles: true })); }
        document.querySelector(png).click(); }""", [change, A, PNG])
    page.wait_for_function("() => !document.querySelector(\".az-pop-export-btn[aria-busy='true']\")", timeout=60000)
    page.keyboard.press("Escape")
    wait_until_settled(page)
    refused = "Save it again when it is drawn." in (page.text_content(f".tile[data-tile-id='{A}'] .plot-status") or "")
    if not refused and not files:      # the browser tells of a file a moment after the button is free again
        page.wait_for_event("download", timeout=60000)
    if files:
        with open(files[0].path(), "rb") as file:
            made = file.read()
        after = _quiet(page)
        assert split_recipe(after, "png")[0] != split_recipe(before, "png")[0], "the case: the change is one that is seen"
        assert made in (before, after), "the picture and what the file says of itself are of one view"
    else:
        assert refused, "no file, and the plot says so"


def test_a_turn_of_the_wheel_just_before_the_press_is_in_both(page, server):  # noqa: F811
    """A plot in space takes the wheel's camera at once, its settings some 150 ms later."""
    _open(page, server, {A: {**PLOT, "z": {"type": "obs", "key": "total_counts", "column": ""}}})
    page.locator(f".tile[data-tile-id='{A}'] button:has-text('Plot options')").first.click()
    page.wait_for_selector(PNG)
    with page.expect_download(timeout=60000) as got:
        page.evaluate("""([id, png]) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), scene = gd._fullLayout.scene._scene, camera = scene.getCamera();
            camera.eye = { x: camera.eye.x * 0.6, y: camera.eye.y * 0.6, z: camera.eye.z * 0.6 }; scene.setViewport({ ...gd._fullLayout.scene, camera });
            window.__eye = scene.getCamera().eye.x; document.querySelector(png).click(); }""", [A, PNG])
    page.keyboard.press("Escape")
    camera = split_recipe(_file(got), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][A].get("viewport3D") or {}
    assert camera.get("eye", {}).get("x") == pytest.approx(page.evaluate("() => window.__eye"), abs=2e-3), camera
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().viewport3D.eye.x", A) == pytest.approx(camera["eye"]["x"], abs=2e-3), "and the plot keeps it"
    wait_until_settled(page)
    _same(_file(got), _quiet(page))


@pytest.mark.parametrize("hand", ["the wheel", "a drag"])
def test_a_plot_turned_by_hand_and_saved_at_once_gives_a_file(page, server, hand):  # noqa: F811
    """The press right behind the turn records the camera and is not refused for it; the other plot in space stands as it was."""
    space, other = {**PLOT, "z": {"type": "obs", "key": "total_counts", "column": ""}}, "cell-plot-B"
    _open(page, server, {A: space, other: space})
    before = _quiet(page, how="camera")
    opened = page.evaluate("(id) => JSON.stringify(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)._fullLayout.scene._scene.getCamera().eye)", A)
    stood = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().viewport3D || null", other)
    box = page.locator(f".tile[data-tile-id='{A}'] .js-plotly-plot").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    with page.expect_download(timeout=60000) as got:
        if hand == "a drag":
            page.mouse.down()
            page.mouse.move(x + 90, y + 30, steps=6)
            page.mouse.up()
        else:
            page.mouse.wheel(0, -300)
        page.evaluate("""([id, was]) => { const tile = document.querySelector(`.tile[data-tile-id='${id}']`), scene = tile.querySelector('.js-plotly-plot')._fullLayout.scene._scene;
            const press = () => { if (JSON.stringify(scene.getCamera().eye) === was) { requestAnimationFrame(press); return; }
                tile.querySelector(".modebar-btn[data-title='Download plot as a png']").click(); }; press(); }""", [A, opened])
    (picture, says), (was, _) = split_recipe(_file(got), "png"), split_recipe(before, "png")
    panels = says["panel_set"]["view"]["layout"]["panelConfigs"]
    eye, was_eye = (panels[A].get("viewport3D") or {}).get("eye") or {}, json.loads(opened)
    assert eye and max(abs(eye[k] - was_eye[k]) for k in "xyz") > 0.01, f"the file tells the camera of the turn: {eye}"
    assert picture != was, "and shows it"
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().viewport3D || null", other) == stood, "the other plot was not turned"


def test_colors_order_and_focus_changed_in_place_leave_the_image_of_a_large_plot(page, large_served):  # noqa: F811
    """These three are written into the drawn plot itself, with no new draw: the image shares the points' arrays with it."""
    _open_grouped(page, large_served, {P: _plot(color=by(GA), **SMALL), GA: _grouping(order={"by": "name"})}, open_ids=(P, GA))
    _wait_legend(page, TYPES)
    page.wait_for_function("(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !!gd.__isLarge; }", arg=C, timeout=60000)
    wait_until_settled(page)
    quiet = _quiet(page, P, how="camera")

    def go_on():
        page.evaluate("""async ([id, entry]) => { window.__xs = document.querySelector(`.tile[data-tile-id='${entry.plot}'] .js-plotly-plot`).data.filter((d) => d.showlegend === false).map((d) => d.x);
            window.PanelManager.getPanel(id).updateConfig({ groupOverrides: [entry.group], order: { by: 'name', reverse: true } });
            const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedCell(DataManager.getCells()[7], false); }""",
                      [GA, {"plot": P, "group": {"name": "NK cell", "key": ["c:NK cell"], "color": "#123456"}}])
        page.wait_for_function("""(t) => { const data = document.querySelector(t + ' .js-plotly-plot').data, named = data.filter((d) => d.showlegend !== false && d.legendgroup && d.legendrank < 1000)
            .sort((a, b) => a.legendrank - b.legendrank).map((d) => d.name);
            return data.filter((d) => d.name === 'NK cell').every((d) => d.marker.color === '#123456') && named.length > 1 && named[0] > named[1]; }""", arg=C, timeout=30000)
        wait_until_settled(page)
        assert page.evaluate("(t) => document.querySelector(t + ' .js-plotly-plot').data.filter((d) => window.__xs.includes(d.x)).length === window.__xs.length", C), "the case: the points' arrays are the ones the image holds"
    file = _meanwhile(page, go_on, "drawn", P, how="camera")
    assert split_recipe(_quiet(page, P, how="camera"), "png")[0] != split_recipe(quiet, "png")[0], "the case: the change is one that is seen"
    _same(file, quiet)


def test_a_copy_made_beside_an_export_does_not_tell_its_size_to_the_file(page, server):  # noqa: F811
    """The automatic size follows the image's own. Copy is pressed at another size while the file is made."""
    _open(page, server, {A: {**PLOT, "autoPointSize": True, "exportWidth": 2400, "exportHeight": 1600}})
    quiet = _quiet(page)

    def copy():
        page.evaluate("""async (id) => { window.__asBefore(); const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`);
            const { fullImage } = await import('/static/js/utils/plot-export.js'); window.__copied = await fullImage(gd, { width: 500, height: 400 }); }""", A)
        assert page.evaluate("() => window.__copied.length > 1000"), "the case: the copy is made"
    _same(_meanwhile(page, copy, "written"), quiet)


def test_what_an_image_keeps_of_the_plot_is_a_copy_down_to_the_innermost(page, server):  # noqa: F811
    """The settings are one object that changes in place: nothing in what is kept may be a part of it."""
    _open(page, server, {A: {**PLOT, "viewport2D": {"axes": "obsm.X_umap.0|obsm.X_umap.1|-", "xrange": [-3, 1.5], "yrange": [-2, 1.5]}}})
    said = page.evaluate("""(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), live = gd.__azSettings, seen = new Set();
        const walk = (value, each) => { if (value && typeof value === 'object') { each(value); Object.values(value).forEach((v) => walk(v, each)); } };
        walk(live, (o) => seen.add(o)); const kept = gd.__azExportStill(), shared = []; walk(kept.settings, (o) => { if (seen.has(o)) shared.push(o); });
        const was = [live.color.column, live.viewport2D.xrange[0]]; live.viewport2D.xrange[0] = 99; live.color.column = 'another';
        return { inside: seen.size, shared: shared.length, was, is: [kept.settings.color.column, kept.settings.viewport2D.xrange[0]] }; }""", A)
    assert said["inside"] > 5 and said["shared"] == 0 and said["is"] == said["was"] and said["was"][1] == -3, said


def test_the_command_makes_the_picture_in_the_file(page, server, tmp_path):  # noqa: F811
    """`annzarro export --from` on a file the user went on beside."""
    _open(page, server, {A: PLOT, T: {"title": "Table", "columns": [GROUP]}})
    file = _meanwhile(page, lambda: (_size(page), wait_until_settled(page)), "written")
    (tmp_path / "figure.png").write_bytes(file)
    done = cli([str(server[1] / "fixture_small.zarr"), "--from", str(tmp_path / "figure.png"), "--out", str(tmp_path / "again.png")], tmp_path)
    assert done.returncode == 0, done.stderr

    def colored(data):
        rgb = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype(int)
        return int(((rgb.max(-1) - rgb.min(-1)) > 40).sum())
    was, now = colored(file), colored((tmp_path / "again.png").read_bytes())
    assert was > 500 and abs(now - was) < 0.1 * was, (was, now)
