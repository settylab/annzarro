"""A change of a plot that was canceled or refused leaves its settings new and its picture old: such a picture is not saved, and every way that brings the two together
again makes it savable at once. A color that could not be read is said on the plot and in its image, and is saved."""
import contextlib
import re

import pytest

from annzarro import export
from annzarro.tests.browser import test_gene_score_plots as scores
from annzarro.tests.browser import test_large_refusal_clears as clears
from annzarro.tests.browser.figure_reads import DATA_OF, LAYOUT_OF
from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.map_picker import pick_map
from annzarro.tests.browser.test_computed_from_the_present_state import SAVE
from annzarro.tests.browser.test_gene_score_plots import served  # noqa: F401  (a fixture: a store with a signature)
from annzarro.tests.browser.test_image_and_its_recipe import A, GENE, GROUP, KINDS, PLOT, _file, _press, page, server  # noqa: F401  (fixtures: Chromium and WebKit)
from annzarro.tests.browser.test_image_and_its_recipe import _open as _open_view
from annzarro.tests.browser.test_large_refusal_clears import _open_refused, _toggle_off
from annzarro.tests.browser.test_large_refusal_clears import server as limited  # noqa: F401  (a fixture: 200 cells, large above 100, 3D asks above 100)
from annzarro.tests.browser.test_memory_guard import SET_FREE
from annzarro.tests.browser.test_names_are_of_the_values_drawn import PARTS
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.integration.test_export_headless import split_recipe
from annzarro.tests.ui_helpers import start_open_dataset, wait_until_settled

playwright = pytest.importorskip("playwright.sync_api")

SAYS = "([id, words]) => { const s = document.querySelector(`.tile[data-tile-id='${id}'] .plot-status`); return !!s && s.textContent.includes(words); }"
WHY = "The plot does not show its last change. Undo that change, or make it again."
FOCUS = "async (gene) => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedGene(gene); }"
NAMED = "([id, role, name]) => window.PanelManager.getPanel(id).getConfig()[role].column === name"


def _open(page, server, configs, **more):  # noqa: F811
    """The view with its focused gene named: the rows are written for a color that follows it, from GENE000 on."""
    return _open_view(page, server, configs, **{"constants": {"focusedGene": "GENE000"}, **more})


def _choose(page, gene):  # noqa: F811
    page.evaluate(FOCUS, gene)
    page.wait_for_function(NAMED, arg=[A, "color", gene])


#: Cancel, over the plot or behind the strip's tag
CANCEL = """(id) => { const tile = document.querySelector(`.tile[data-tile-id='${id}']`), seen = (e) => !!e && e.getClientRects().length > 0;
    const button = [...tile.querySelectorAll('button')].find((e) => e.textContent.trim() === 'Cancel' && seen(e)), tag = tile.querySelector('.ps-tag[data-tag="wait"]');
    if (button) { window.__tagged = false; button.click(); return true; }
    if (seen(tag) && !window.__tagged) { window.__tagged = true; tag.click(); }
    return false; }"""


def _cancel(page, choose, keys=("/data/layer",), plot=A, says="Loading canceled"):  # noqa: F811
    """`choose`, and Cancel while its values are read."""
    release = hold(page, keys)
    try:
        choose()
        page.wait_for_function(CANCEL, arg=plot, timeout=30000)
        if says:
            page.wait_for_function(SAYS, arg=[plot, says], timeout=20000)
    finally:
        release()
    wait_until_settled(page)


#: why a plot may not be saved, '' where it may: what every way of saving asks first
ASKED = "async (id) => (await import('/static/js/utils/load-scope.js')).notFinal(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`))"


def _bytes(download):
    with open(download.path(), "rb") as file:
        return file.read()


def _refresh(page, plot=A):  # noqa: F811
    """Refresh, until the plot is drawn again: the page is at rest for a moment before the plot loads."""
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate(ASKED, plot) == "", "drawn again after the Refresh")
    wait_until_settled(page)


def _no_memory(page, plot=A):  # noqa: F811
    """The plot says over itself that it was not drawn for want of memory, and Export gives that reason, which names a way out."""
    assert page.evaluate(SAYS, [plot, "Not drawn"]), "the case: refused for memory"
    why = page.evaluate(ASKED, plot)
    assert "memory" in why and "fewer cells" in why, why
    _no_file(page, plot=plot, says="Not exported")


def _no_file(page, format="png", how="full", plot=A, says=None):  # noqa: F811
    files = []
    page.on("download", lambda file: files.append(file))
    if how == "copy":
        box = page.locator(f".tile[data-tile-id='{plot}'] .js-plotly-plot").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.keyboard.press("ControlOrMeta+c")
    else:
        _press(page, plot, format, how)
    page.wait_for_function(SAYS, arg=[plot, says or WHY], timeout=20000)
    page.keyboard.press("Escape")
    expect_stays(lambda: not files, "a file would come within the two seconds a small image takes", page=page, seconds=2, interval=0.25)


def _comes(page, name, role="color", plot=A):  # noqa: F811
    """A press gives a file, and the file names what is drawn."""
    wait_until_settled(page)
    with page.expect_download(timeout=60000) as got:
        _press(page, plot, "png", "full")
    page.keyboard.press("Escape")
    picture, says = split_recipe(_file(got), "png")
    assert says["panel_set"]["view"]["layout"]["panelConfigs"][plot][role]["column"] == name
    return picture


@pytest.mark.parametrize("format, how", [("png", "full"), ("svg", "full"), ("png", "camera"), ("png", "shown"), ("png", "copy")], ids=["PNG", "SVG", "the camera", "as shown", "Copy"])
def test_a_canceled_color_is_not_saved_by_any_way(page, server, format, how):  # noqa: F811
    _open(page, server, {A: PLOT})
    _cancel(page, lambda: _choose(page, "GENE005"))
    _no_file(page, format, how)


def _load(page):  # noqa: F811
    page.locator(f".tile[data-tile-id='{A}'] .plot-status button:has-text('Loading canceled')").first.click()
    page.get_by_role("button", name="Load", exact=True).locator("visible=true").first.click()


BACK = {"the gene of before, chosen again": (lambda page: _choose(page, "GENE000"), "GENE000"), "another gene": (lambda page: _choose(page, "GENE006"), "GENE006"),
        "Undo": (lambda page: page.click("#view-undo"), "GENE000"), "Load": (_load, "GENE005")}


def _says_canceled(page):  # noqa: F811
    return page.locator(f".tile[data-tile-id='{A}'] .ps-tag[data-tag='cancelled']").filter(visible=True).count()


@pytest.mark.parametrize("way", BACK)
def test_the_word_of_a_cancel_goes_when_the_plot_shows_its_settings(page, server, way):  # noqa: F811
    """"Loading canceled" says that the plot may not match its settings. The user then chooses the gene of before, another one, goes back or loads: it matches."""
    act, name = BACK[way]
    _open(page, server, {A: PLOT})

    def canceled():
        _cancel(page, lambda: _choose(page, "GENE005"))
        assert _says_canceled(page), "the case"
    if way == "Undo":
        _undone(page, canceled)
    else:
        canceled()
        act(page)
    page.wait_for_function(NAMED, arg=[A, "color", name])
    _wait(page, lambda: page.evaluate(ASKED, A) == "", "the plot shows its settings")
    _wait(page, lambda: not _says_canceled(page), "AT THE QUESTION: the word is gone", timeout=10)


def test_the_word_of_a_cancel_stays_while_the_plot_does_not_show_its_settings(page, server):  # noqa: F811
    """A guard: another point size changes the plot in place, and its color is still not the one that was chosen."""
    _open(page, server, {A: PLOT})
    _cancel(page, lambda: _choose(page, "GENE005"))
    size = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().pointSize", A)
    page.fill(f"#point-size-input-{A}", "14")
    page.press(f"#point-size-input-{A}", "Tab")
    page.wait_for_function("([id, size]) => window.PanelManager.getPanel(id).getConfig().pointSize !== size", arg=[A, size])
    wait_until_settled(page)
    assert _says_canceled(page) and page.evaluate(ASKED, A), "the plot does not show its last change, and says so"


@pytest.mark.parametrize("way", BACK)
def test_every_way_back_after_a_cancel_makes_it_savable(page, server, way):  # noqa: F811
    _open(page, server, {A: PLOT})
    before = _comes(page, "GENE000")
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    entry = page.evaluate("() => history.state.azIdx || 0")
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == entry, "for 3 s a view just opened takes what no hand changed as its own", page=page, seconds=3.5, interval=0.5)
    _cancel(page, lambda: _choose(page, "GENE005"))
    _no_file(page)
    back, name = BACK[way]
    if way == "Undo":
        page.wait_for_function("(at) => (history.state.azIdx || 0) === at + 1", arg=entry, timeout=20000)
    back(page)
    page.wait_for_function(NAMED, arg=[A, "color", name], timeout=20000)
    after = _comes(page, name)
    assert (after == before) == (name == "GENE000"), "and the picture is that of the gene it names"


#: the ends of the color bar on screen
RANGE = "(id) => { const m = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).data.map((t) => t.marker).find((m) => m && m.colorbar); return [m.cmin, m.cmax]; }"


@pytest.mark.parametrize("way", ["the gene of before, chosen again", "Undo", "Load"])
def test_after_a_way_back_the_file_has_the_color_range_on_screen(page, server, way):  # noqa: F811
    """The user had set limits of their own; another color, canceled, may have cost them. The file, opened again, has the range that was on screen as it was saved."""
    _open(page, server, {A: {**PLOT, "colorMin": 1, "colorMax": 2}})
    assert page.evaluate(RANGE, A) == [1, 2], "the case: limits of the user's own"
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    entry = page.evaluate("() => history.state.azIdx || 0")
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == entry, "for 3 s a view just opened takes what no hand changed as its own", page=page, seconds=3.5, interval=0.5)
    _cancel(page, lambda: _choose(page, "GENE005"))
    _no_file(page)
    back, name = BACK[way]
    if way == "Undo":
        page.wait_for_function("(at) => (history.state.azIdx || 0) === at + 1", arg=entry, timeout=20000)
    back(page)
    page.wait_for_function(NAMED, arg=[A, "color", name], timeout=20000)
    wait_until_settled(page)
    shown = page.evaluate(RANGE, A)
    with page.expect_download(timeout=60000) as got:
        _press(page, A, "png", "full")
    config = split_recipe(_file(got), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][A]
    print("RANGE", way, shown, config.get("colorMin"), config.get("colorMax"))
    page.goto("about:blank")
    _open(page, server, {A: {**config, "color": {**config["color"], "locked": True}}})
    assert page.evaluate(RANGE, A) == shown


@pytest.mark.parametrize("then", ["the point size", "an axis"])
def test_another_change_that_is_drawn_does_not_make_the_canceled_one_right(page, server, then):  # noqa: F811
    _open(page, server, {A: PLOT})
    _cancel(page, lambda: _choose(page, "GENE005"))
    if then == "an axis":
        page.select_option(f".tile[data-tile-id='{A}'] .axis-column-select[data-axis='x']", "1")
        page.wait_for_function(NAMED, arg=[A, "x", "1"])
        wait_until_settled(page)
        assert page.evaluate("(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return gd.data[0].x[0] === gd.data[0].y[0]; }", A), "the case: the axis was drawn"
        _no_file(page)
        return
    page.fill(f"#point-size-input-{A}", "14")
    page.press(f"#point-size-input-{A}", "Tab")
    page.wait_for_function("(id) => Math.abs(window.PanelManager.getPanel(id).getConfig().pointSize - 14) < 1", arg=A)
    wait_until_settled(page)
    _no_file(page)


def test_a_color_refused_for_memory_is_not_saved_and_the_one_before_is(page, server):  # noqa: F811
    _open(page, server, {A: PLOT})
    before = _comes(page, "GENE000")
    page.evaluate(SET_FREE, 1)
    _choose(page, "GENE005")
    page.wait_for_function(SAYS, arg=[A, "Color not changed"], timeout=20000)
    _no_file(page)
    page.evaluate(SET_FREE, 1)
    _choose(page, "GENE000")
    assert _comes(page, "GENE000") == before


def test_a_whole_drawing_refused_for_memory_leaves_the_old_one_which_is_not_saved(page, server):  # noqa: F811
    """The third dimension asks for the whole plot: with no memory for it the flat plot stays, under settings in space. The settings of before make it savable."""
    _open(page, server, {A: PLOT})
    before = _comes(page, "GENE000")
    page.evaluate(SET_FREE, 1)
    page.evaluate("([id, z]) => { const p = window.PanelManager.getPanel(id); p.updateConfig({ z }); if (p.refreshPlot) p.refreshPlot(); }", [A, {**PLOT["x"], "column": "0"}])
    wait_until_settled(page)
    assert page.evaluate(SHOWN, A)["points"] > 0 and page.evaluate("(id) => !!window.PanelManager.getPanel(id).getConfig().z", A), "the case: a drawing stands, and the settings name a third axis"
    _no_memory(page)
    flat = "(id) => { const p = window.PanelManager.getPanel(id); p.updateConfig({ z: null }); if (p.refreshPlot) p.refreshPlot(); }"
    page.evaluate(SET_FREE, 1)
    page.evaluate(flat, A)
    wait_until_settled(page)
    _no_memory(page)        # the settings of before, and the plot still says that it was not drawn
    page.evaluate(SET_FREE, 8e9)
    page.evaluate(flat, A)
    assert _comes(page, "GENE000") == before


#: Cancel is pressed once the next drawing stands and before its load has ended, as a user can where a drawing takes seconds
AS_DRAWN = """(id) => { const plotly = window.Plotly, made = plotly.react, cancel = PRESS; window.__pressed = false;
    plotly.react = async function (gd) { const out = await made.apply(this, arguments);
        if (gd.closest(`.tile[data-tile-id='${id}']`)) { plotly.react = made; for (let i = 0; i < 400 && !(window.__pressed = cancel(id)); i += 1) await new Promise((go) => setTimeout(go, 25)); }
        return out; }; }"""
WHOLE = "([id, color]) => { const p = window.PanelManager.getPanel(id); p.updateConfig({ color }); p.refreshPlot(); }"


def test_cancel_as_the_whole_plot_is_drawn_keeps_the_new_picture_with_its_name(page, server):  # noqa: F811
    """The picture that came is that of the new gene, and is saved as that. The gene of before, chosen again and refused for memory, is not on screen: no file."""
    old, new = {**GENE, "locked": True}, {**GENE, "column": "GENE005", "locked": True}
    _open(page, server, {A: {**PLOT, "color": old}})
    first = _comes(page, "GENE004")
    page.evaluate(AS_DRAWN.replace("PRESS", CANCEL), A)
    page.evaluate(WHOLE, [A, new])
    page.wait_for_function("() => window.__pressed", timeout=30000)
    page.wait_for_function(BAR, arg=[A, "GENE005"], timeout=30000)
    assert _comes(page, "GENE005") != first
    page.evaluate(SET_FREE, 1)
    page.evaluate(WHOLE, [A, old])
    wait_until_settled(page)
    assert page.evaluate(BAR, [A, "GENE005"]), "the case: the picture is still that of the other gene"
    _no_memory(page)


def test_a_plot_in_space_above_its_limit_keeps_the_old_one_which_is_not_saved(page, limited):  # noqa: F811
    """50 cells in space, then all 200: the plot of the 50 stays, with the reason over it. Without the third axis the 200 are drawn, and saved."""
    plot = "cell-plot-L"
    _open_refused(page, limited)
    assert page.evaluate(SHOWN, plot)["points"] > 0, "the case: a drawing stands"
    _no_file(page, plot=plot)
    _toggle_off(page)
    page.wait_for_function("(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return !!gd && !!gd.__isLarge && !gd.__azRefused; }", arg=plot, timeout=30000)
    _comes(page, "", plot=plot)


#: the next drawing waits after its legend, as it does where many names are measured, until window.__go(); those after it are counted
AFTER_LEGEND = """() => { const plotly = window.Plotly, made = plotly.react; window.__held = false; window.__later = 0; const go = new Promise((done) => { window.__go = done; });
    plotly.react = async function () { plotly.react = async function () { const out = await made.apply(this, arguments); window.__later += 1; return out; };
        const out = await made.apply(this, arguments); window.__held = true; await go; return out; }; }"""


FIRST = {"leiden": "0", "cell_type": "Endothelial"}
LEGEND = "(first) => ((" + clears.SEEN + ")()).names[0] === first"


def _is_right(page, plot, cells):  # noqa: F811
    """A press gives a file: its recipe, the picture and the settings name one color, and the picture has `cells` points."""
    wait_until_settled(page)
    key = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color.key", plot)
    assert page.evaluate(LEGEND, FIRST[key]), f"the picture is that of {key}"
    assert page.evaluate(SHOWN, plot)["points"] == cells(key), "the picture has the cells that are chosen"
    with page.expect_download(timeout=60000) as got:
        _press(page, plot, "png", "full")
    page.keyboard.press("Escape")
    assert split_recipe(_file(got), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][plot]["color"]["key"] == key
    return key


def _some_cells(page, n, first=None):  # noqa: F811
    """`first`: run in the page just before Apply."""
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    page.click('#subset-presets button[data-n="100"]')
    page.fill("#subset-n", str(n))
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    if first:
        page.evaluate(first)
    page.click("#subset-apply")


def _large(page, limited, monkeypatch, plot="cell-plot-L"):  # noqa: F811
    """A large plot of all cells, each of the two colors drawn once; returns how many points a color's picture has, by the cells chosen."""
    monkeypatch.setattr(clears, "Z_AXIS", None)
    page.goto(clears._link(limited, {"type": "obs", "key": "cell_type", "column": ""}, None))
    page.wait_for_function(LARGE, arg=plot, timeout=60000)
    points = {}
    for key in ("leiden", "cell_type"):
        clears._pick(page, "color", "obs", key)
        page.wait_for_function(LEGEND, arg=FIRST[key], timeout=60000)
        wait_until_settled(page)
        points[key] = page.evaluate(SHOWN, plot)["points"]
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    return points


LARGE = "(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return !!gd && !!gd.__isLarge; }"
#: the second change, made while the first one's drawing is under way: (it, the points of the picture it draws)
SECOND = {"the color of before": lambda page: clears._pick(page, "color", "obs", "cell_type"), "some of the cells": lambda page: _some_cells(page, 150)}


@pytest.mark.parametrize("out", ["again", "Undo", "Refresh"])
@pytest.mark.parametrize("second", list(SECOND))
def test_an_older_large_drawing_let_go_after_a_newer_one_paints_nothing_and_no_file_comes(page, limited, monkeypatch, second, out):  # noqa: F811
    """Another color, and at once a second change, whose drawing is the faster one: the first one's picture stands under the second's settings."""
    plot = "cell-plot-L"
    points = _large(page, limited, monkeypatch)
    page.wait_for_function("() => history.state.azIdx === 2", timeout=10000)      # an entry is written a moment after its change: the second color's too
    entry = page.evaluate("() => history.state.azIdx || 0")
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == entry, "for 3 s a view just changed is still being written", page=page, seconds=3.5, interval=0.5)
    page.evaluate(AFTER_LEGEND)
    clears._pick(page, "color", "obs", "leiden")
    page.wait_for_function("() => window.__held", timeout=30000)
    SECOND[second](page)
    page.wait_for_function("() => window.__later > 0", timeout=30000)      # not at rest: the older drawing is held
    drawn = "([id, all]) => { const n = (" + SHOWN + ")(id).points; return n > 0 && n < all; }"
    if second == "some of the cells":
        page.wait_for_function(drawn, arg=[plot, points["leiden"]], timeout=30000)
    else:
        page.wait_for_function(LEGEND, arg="Endothelial", timeout=30000)
    expect_stays(lambda: page.evaluate(LEGEND, "0" if second == "some of the cells" else "Endothelial"), "the newer drawing ends within the second a small plot takes", page=page, seconds=2, interval=0.25)
    _no_file(page, plot=plot, says="Not exported")      # the older one is still under way
    page.evaluate("() => window.__go()")

    def the_newer_stands():      # the older one, all of the cells by leiden, asks just before its points whether another took its place
        if second == "some of the cells":
            assert page.evaluate(drawn, [plot, points["leiden"]])
        else:
            assert page.evaluate(LEGEND, "Endothelial")
        return True
    expect_stays(the_newer_stands, "an older drawing that goes on paints at no moment one can wait for", page=page, seconds=3)
    wait_until_settled(page)
    _no_file(page, plot=plot)
    some = page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length")
    print("OVERLAPPED", second, "cells chosen", some, "Undo offered", page.locator("#view-undo").is_enabled(), "entry", page.evaluate("() => history.state.azIdx || 0"))
    cells = lambda key: points[key]      # noqa: E731
    if out == "again" and second == "some of the cells":
        _some_cells(page, 140)
        cells = lambda key: points[key] - 60      # noqa: E731
    elif out == "again":
        clears._pick(page, "color", "obs", "leiden")
        wait_until_settled(page)
        assert _is_right(page, plot, cells) == "leiden"
        clears._pick(page, "color", "obs", "cell_type")
    elif out == "Undo":
        page.click("#view-undo")
    else:
        page.click("#refresh-dataset")
        if second == "some of the cells":
            cells = lambda key: points[key] - 50      # noqa: E731
    wait_until_settled(page)
    print("OUT", second, out, _is_right(page, plot, cells))


def test_a_large_plot_changed_twice_is_saved_each_time(page, limited, monkeypatch):  # noqa: F811
    """One change after the other is drawn: a file each time. In quick turn, no hand on the drawings: a right file, or the sentence; how often it is that is printed."""
    plot = "cell-plot-L"
    points = _large(page, limited, monkeypatch)
    for key in ("leiden", "cell_type"):
        clears._pick(page, "color", "obs", key)
        assert _is_right(page, plot, lambda key: points[key]) == key
    for gap in (0, 50, 100, 200, 400):
        met = 0
        for _ in range(4):
            page.evaluate("""async ([id, gap]) => { const box = document.querySelector(`.tile[data-tile-id='${id}'] .axis-key-select[data-axis='color']`);
                for (const key of ['leiden', 'cell_type']) { box.value = key; box.dispatchEvent(new Event('change', { bubbles: true })); await new Promise((done) => setTimeout(done, gap)); } }""", [plot, gap])
            wait_until_settled(page)
            why = page.evaluate(ASKED, plot)
            assert why in ("", WHY), why
            met += why == WHY
            if not why:
                _is_right(page, plot, lambda key: points[key])
            else:      # a drawing alone, so that the next turn counts by itself
                clears._pick(page, "color", "obs", "leiden")
                _is_right(page, plot, lambda key: points[key])
                clears._pick(page, "color", "obs", "cell_type")
                _is_right(page, plot, lambda key: points[key])
        print("QUICK", gap, "ms between two colors: overlapped", met, "of 4")


def test_a_color_that_could_not_be_read_is_said_and_saved(page, server):  # noqa: F811
    _open(page, server, {A: PLOT})
    page.route("**/data/layer**", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "made up"}'))
    _choose(page, "GENE005")
    page.wait_for_function(SAYS, arg=[A, "failed to read"], timeout=30000)
    _comes(page, "GENE005")


def _gives_none(page, plot, reason):  # noqa: F811
    """Export and Copy (by the key) give nothing where a card stands in the plot's place, and each press says so with the card's reason."""
    files, seen, new = [], "() => document.querySelectorAll('.notification').forEach((one) => { one.dataset.seen = '1'; })", ".notification:not([data-seen])"      # a notice of before answers no press
    page.on("download", lambda download: files.append(download))
    page.evaluate("() => { window.__written = 0; if (navigator.clipboard) navigator.clipboard.write = async () => { window.__written += 1; }; }")
    page.evaluate(seen)
    _press(page, plot, "svg", "full")
    page.locator(new, has_text="Not exported").filter(has_text=reason).first.wait_for(timeout=10000)
    page.keyboard.press("Escape")
    page.hover(f".tile[data-tile-id='{plot}']")
    page.evaluate(seen)
    page.keyboard.press("ControlOrMeta+c")
    page.locator(new, has_text="Not copied").filter(has_text=reason).first.wait_for(timeout=10000)
    assert not files and page.evaluate("window.__written") == 0, "nothing was given"


def test_an_axis_that_cannot_be_read_is_said_on_the_page_and_at_the_press(page, server):  # noqa: F811
    """Nothing is drawn, so there is no file of empty axes: the panel says why, before the press and after it, and the press says it too."""
    _open(page, server, {A: PLOT})
    page.evaluate("(id) => { const p = window.PanelManager.getPanel(id); p.updateConfig({ x: { type: 'obs', key: 'not_there', column: '' } }); p.refreshPlot(); }", A)
    said = page.locator(f".tile[data-tile-id='{A}'] .coverage-placeholder", has_text="No obs column 'not_there' in this dataset")
    said.wait_for(timeout=30000)
    wait_until_settled(page)
    _gives_none(page, A, "No obs column 'not_there' in this dataset")
    assert said.is_visible()


@pytest.mark.parametrize("color", [{"type": "obs", "key": "not_there", "column": ""}, {**GENE, "column": "NOBODY", "locked": True}, {**GROUP, "column": "0", "auto": True, "label": "Types", "history": {}}, {"type": "none"}],
                         ids=["a column that is not there", "a locked gene that is not there", "a column with what older sets keep beside it", "no color"])
def test_a_view_that_opens_is_savable_as_it_stands(page, server, color):  # noqa: F811
    _open(page, server, {A: {**PLOT, "color": color}})
    with page.expect_download(timeout=60000):
        _press(page, A, "png", "full")


def test_the_axis_of_a_gene_plot(page, server):  # noqa: F811
    plot, focus = "gene-plot-A", "async (cell) => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedCell(cell); }"
    _open(page, server, {plot: KINDS[plot]})
    _cancel(page, lambda: page.evaluate(focus, "cell_0002"), plot=plot)
    assert page.evaluate(NAMED, [plot, "x", "cell_0002"]), "the case"
    _no_file(page, plot=plot)
    page.evaluate(focus, "cell_0003")
    page.wait_for_function(NAMED, arg=[plot, "x", "cell_0003"])
    _comes(page, "cell_0003", "x", plot)


SHOWN = """(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), m = gd && gd.data && gd.data[0] ? gd.data[0].marker : null;
    return { points: gd && gd.data ? gd.data.reduce((n, t) => n + (t.x || []).length, 0) : 0, bar: m && m.colorbar && m.colorbar.title ? m.colorbar.title.text : '' }; }"""
BAR = """([id, gene]) => { const data = (""" + DATA_OF + """)(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return !!data && !!data[0].marker.colorbar && data[0].marker.colorbar.title.text.includes(gene); }"""


def _part(page):  # noqa: F811
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    page.click('#subset-presets button[data-n="100"]')
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.click("#subset-apply")


def test_a_part_of_the_cells_that_was_canceled(page, server):  # noqa: F811
    """The plot keeps every cell while the page names a part of them."""
    _open(page, server, {A: PLOT})
    before = page.evaluate(SHOWN, A)["points"]
    _cancel(page, lambda: _part(page), ("/data/layer", "/data/obsm"), says=None)
    assert page.evaluate(SHOWN, A)["points"] == before, "the case: the drawing of before stands"
    assert page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length") == 100
    _no_file(page)
    _choose(page, "GENE006")
    _comes(page, "GENE006")
    assert page.evaluate(SHOWN, A)["points"] < before, "drawn on the part"


def test_another_dataset_whose_plot_was_canceled(page, server):  # noqa: F811
    """The drawing kept is of the dataset before; both have the same columns."""
    _open(page, server, {A: PLOT})
    _cancel(page, lambda: start_open_dataset(page, str(server[1] / "other_small.zarr")), ("/data/layer", "/data/obsm"))
    assert page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCurrentDataset()").endswith("other_small.zarr")
    assert page.evaluate(SHOWN, A)["points"] > 0, "the case: a drawing stands"
    _no_file(page)


def test_a_plot_left_empty_by_a_refresh_that_failed(page, server):  # noqa: F811
    """The server goes away as the plot is read for the first time: nothing is drawn. A file of it, where one comes, is a bare frame: no point, no name."""
    _open(page, server, {A: PLOT})
    link = _open(page, server, {A: {**PLOT, "color": {**GENE, "column": "GENE005", "locked": True}}})
    page.goto("about:blank")
    held, away = [], []

    def server_goes(route):
        with contextlib.suppress(playwright.Error):      # the page itself may have given this one up
            if away:
                route.abort()
            elif "/data/layer" in route.request.url or "/data/obsm" in route.request.url:
                held.append(route)
            else:
                route.continue_()
    page.route("**/api/v1/**", server_goes)
    page.goto(link)
    page.wait_for_function("() => !!window.PanelManager && !document.getElementById('refresh-dataset').disabled", timeout=60000)
    page.locator(f".tile[data-tile-id='{A}'] .az-wait").first.wait_for(timeout=60000)
    assert held, "the case: the plot is being read"
    away.append(True)
    page.click("#refresh-dataset")
    page.locator(".notification:has-text('Dataset not opened')").first.wait_for(timeout=30000)
    for route in held:
        server_goes(route)
    wait_until_settled(page)
    assert not page.evaluate("(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return !!gd && !!(gd.data || []).length; }", A), "the case: nothing is drawn"
    files = []
    page.on("download", lambda file: files.append(file))
    _press(page, A, "svg", "full")
    expect_stays(lambda: all('class="point"' not in open(file.path(), encoding="utf-8").read() for file in files),
                 "a file comes within the three seconds a small image takes", page=page, seconds=3, interval=0.25)
    for file in files:
        text = open(file.path(), encoding="utf-8").read()
        assert text.count("<image") == 0 and 'class="xtitle"' not in text and "GENE000" not in text, "a bare frame"
    print("EMPTY, files:", len(files), "| recipe's color:", [split_recipe(_bytes(file), "svg")[1]["panel_set"]["view"]["layout"]["panelConfigs"][A]["color"] for file in files])


#: a load that has its place in memory, and offers Cancel, and has read nothing yet: held there until window.__go()
BEFORE_IT_READS = """async () => { const { DataManager } = await import('/static/js/data-manager.js'), own = DataManager.getDatasetStructure;
    const { drawsInFlight } = await import('/static/js/utils/memory-guard-ui.js');
    const go = new Promise((done) => { window.__go = () => { DataManager.getDatasetStructure = own; done(); }; });
    DataManager.getDatasetStructure = async function (...a) { if (drawsInFlight() > 0) await go; return own.apply(this, a); }; }"""


def _in_space(page):  # noqa: F811
    page.locator(f"#z-axis-toggle-{A}").evaluate("(e) => e.click()")


def _in_space_canceled(page):  # noqa: F811
    page.evaluate(BEFORE_IT_READS)
    try:
        _in_space(page)
        page.wait_for_function(CANCEL, arg=A, timeout=30000)
    finally:
        page.evaluate("() => window.__go()")
    wait_until_settled(page)
    assert page.evaluate("(id) => !!window.PanelManager.getPanel(id).getConfig().z", A) and page.evaluate(SHOWN, A)["points"] > 0, "the case: a flat drawing under settings in space"


def _refused(page):  # noqa: F811
    page.evaluate(SET_FREE, 1)
    _choose(page, "GENE005")
    page.wait_for_function(SAYS, arg=[A, "Color not changed"], timeout=20000)


#: by what a change ended without its picture, and the change made again
ENDED = {"a color, canceled": (lambda page, other: _cancel(page, lambda: _choose(page, "GENE005")), lambda page, other: (_choose(page, "GENE006"), _choose(page, "GENE005")), "GENE005"),
         "a color, refused for memory": (lambda page, other: _refused(page), lambda page, other: (_choose(page, "GENE006"), _choose(page, "GENE005")), "GENE005"),
         "other cells": (lambda page, other: _cancel(page, lambda: _part(page), ("/data/layer", "/data/obsm"), says=None), None, "GENE000"),
         "another dataset": (lambda page, other: _cancel(page, lambda: start_open_dataset(page, other), ("/data/layer", "/data/obsm")), None, "GENE000"),
         "in space, before it reads": (lambda page, other: _in_space_canceled(page), lambda page, other: (_in_space(page), wait_until_settled(page), _in_space(page)), "GENE000")}


#: the same cells and the same dataset cannot be chosen again, and a refusal offers no Load
WAYS = [(ended, way) for ended, (_, again, _) in ENDED.items() for way in ("Undo", "again", "Load", "Refresh") if (way != "again" or again) and (way != "Load" or "memory" not in ended)]


@pytest.mark.parametrize("ended, way", WAYS)
def test_the_sentence_leads_out(page, server, ended, way):  # noqa: F811
    """No file, and the sentence: what it advises, done by the page's own controls, gives one."""
    end, again, name = ENDED[ended]
    _open(page, server, {A: PLOT})
    before = _comes(page, "GENE000")
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    entry = page.evaluate("() => history.state.azIdx || 0")
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == entry, "for 3 s a view just opened takes what no hand changed as its own", page=page, seconds=3.5, interval=0.5)
    end(page, str(server[1] / "other_small.zarr"))
    _no_file(page)
    if way == "Undo":
        page.wait_for_function("(at) => (history.state.azIdx || 0) === at + 1", arg=entry, timeout=20000)
        page.click("#view-undo")
        page.wait_for_function("(at) => (history.state.azIdx || 0) === at", arg=entry, timeout=20000)
        assert _comes(page, "GENE000") == before, "the picture of before"
        return
    page.evaluate(SET_FREE, 8e9)
    if way == "Refresh":
        _refresh(page)
    else:
        again(page, None) if way == "again" else _load(page)
    _comes(page, name)


def test_the_flat_plot_after_a_third_axis_that_was_canceled_as_it_waited(page, server):  # noqa: F811
    """The third axis is taken back by its own button, and not by Undo."""
    _open(page, server, {A: PLOT})
    before = _comes(page, "GENE000")
    _in_space_canceled(page)
    _no_file(page)
    _in_space(page)
    assert _comes(page, "GENE000") == before


def test_another_color_drawn_after_a_refusal_for_memory_is_saved(page, server):  # noqa: F811
    """First the whole plot is refused, and says so over itself; then there is memory again."""
    _open(page, server, {A: PLOT})
    page.evaluate(SET_FREE, 1)
    page.evaluate(WHOLE, [A, {**GENE, "column": "GENE005", "locked": True}])
    wait_until_settled(page)
    _no_memory(page)
    page.evaluate(SET_FREE, 8e9)
    page.evaluate(PARTS, [A, {"color": {**GENE, "column": "GENE006", "locked": True}}])
    page.wait_for_function(BAR, arg=[A, "GENE006"], timeout=30000)
    _comes(page, "GENE006")


def test_a_source_the_settings_left_empty_is_savable_after_undo(page, server):  # noqa: F811
    """A color by a table of coordinates without its column, as an older link names it: the read fills in the first one."""
    _open(page, server, {A: {**PLOT, "color": {"type": "obsm", "key": "X_umap", "column": ""}}})
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    entry = page.evaluate("() => history.state.azIdx || 0")
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == entry, "for 3 s a view just opened takes what no hand changed as its own", page=page, seconds=3.5, interval=0.5)
    _cancel(page, lambda: page.evaluate(WHOLE, [A, {**GENE, "column": "GENE005", "locked": True}]))
    _no_file(page)
    page.wait_for_function("(at) => (history.state.azIdx || 0) === at + 1", arg=entry, timeout=20000)
    page.click("#view-undo")
    page.wait_for_function("(at) => (history.state.azIdx || 0) === at", arg=entry, timeout=20000)
    wait_until_settled(page)
    with page.expect_download(timeout=60000) as got:
        _press(page, A, "png", "full")
    assert split_recipe(_file(got), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][A]["color"]["key"] == "X_umap"


def test_a_load_replaced_by_a_newer_one_takes_nothing_from_its_picture(page, server):  # noqa: F811
    """The older load's answer comes last, after the newer one is drawn."""
    _open(page, server, {A: PLOT})
    release = hold(page, ("GENE005",))
    try:
        page.evaluate(WHOLE, [A, {**GENE, "column": "GENE005", "locked": True}])
        page.evaluate(WHOLE, [A, {**GENE, "column": "GENE006", "locked": True}])
        page.wait_for_function(BAR, arg=[A, "GENE006"], timeout=30000)
    finally:
        release()
    _comes(page, "GENE006")


def test_a_color_canceled_twice_does_not_lose_the_limits_in_silence(page, server):  # noqa: F811
    """Another color, canceled, cost the user's own limits; the color of before, read anew and canceled too, leaves names that agree and a picture with the old limits."""
    _open(page, server, {A: {**PLOT, "colorMin": 1, "colorMax": 2}})
    _cancel(page, lambda: _choose(page, "GENE005"))
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")
    _cancel(page, lambda: _choose(page, "GENE000"))
    assert page.evaluate(RANGE, A) == [1, 2] and page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().colorMin", A) is None, "the case: the limits are in the picture alone"
    _no_file(page)
    _choose(page, "GENE006")
    _choose(page, "GENE000")
    _comes(page, "GENE000")
    assert page.evaluate(RANGE, A) != [1, 2]


#: how the ends of the color bar come about beside the values as they are
RANGES = {"log": {"color": {**GENE, "column": "GENE000", "locked": True, "log": True}}, "centered": {"centeringActive": True},
          "outliers hidden": {"hideOutliers": True, "colorMin": 0.1, "colorMax": 1.7}, "limits of three decimals": {"colorMin": 0.123, "colorMax": 1.987}}


def _undone(page, change):  # noqa: F811
    """`change`, canceled, and Undo."""
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    entry = page.evaluate("() => history.state.azIdx || 0")
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == entry, "for 3 s a view just opened takes what no hand changed as its own", page=page, seconds=3.5, interval=0.5)
    change()
    page.wait_for_function("(at) => (history.state.azIdx || 0) === at + 1", arg=entry, timeout=20000)
    page.click("#view-undo")
    page.wait_for_function("(at) => (history.state.azIdx || 0) === at", arg=entry, timeout=20000)
    wait_until_settled(page)


@pytest.mark.parametrize("made", RANGES)
def test_a_range_reckoned_from_the_values_refuses_no_good_plot(page, server, made):  # noqa: F811
    _open(page, server, {A: {**PLOT, **RANGES[made]}})
    before, shown = _comes(page, "GENE000"), page.evaluate(RANGE, A)
    gene = lambda name: page.evaluate(PARTS, [A, {"color": {**GENE, **RANGES[made].get("color", {}), "column": name, "locked": True}}])      # noqa: E731
    _undone(page, lambda: _cancel(page, lambda: gene("GENE005")))
    assert _comes(page, "GENE000") == before and page.evaluate(RANGE, A) == shown
    _cancel(page, lambda: gene("GENE007"))
    _no_file(page)
    gene("GENE006")
    page.wait_for_function(BAR, arg=[A, "GENE006"], timeout=30000)
    _comes(page, "GENE006")


def _typed(page, box, value):  # noqa: F811
    page.locator(f"#{box}-{A}").evaluate("(e, value) => { e.value = value; e.dispatchEvent(new Event(e.type === 'range' ? 'input' : 'change', { bubbles: true })); }", value)


#: the changes of a color's range and map that need no load, by their own controls
IN_PLACE = {"the lower limit": lambda page: _typed(page, "color-min", "0.123"), "the upper limit": lambda page: _typed(page, "color-max", "1.987"),
            "the slider, which moves over percentiles": lambda page: _typed(page, "color-max-slider", "700"), "log": lambda page: page.locator(f"#log-color-{A}").evaluate("(e) => e.click()"),
            "the map reversed": lambda page: page.locator(f"#reverse-colormap-{A}").evaluate("(e) => e.click()"), "another map": lambda page: pick_map(page, A, "Reds")}


def test_a_change_of_the_range_beside_a_right_plot_is_saved_each_time(page, server):  # noqa: F811
    """A color, canceled, and the one of before, read anew and canceled too: the picture is that of the settings, and stays so with each change that is drawn in place."""
    _open(page, server, {A: PLOT})
    before = _comes(page, "GENE000")
    _cancel(page, lambda: _choose(page, "GENE005"))
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")
    _cancel(page, lambda: _choose(page, "GENE000"))
    assert _comes(page, "GENE000") == before
    loads = []
    page.on("request", lambda request: loads.append(request.url) if "/data/layer" in request.url else None)
    for name, change in IN_PLACE.items():
        was = before
        change(page)
        before = _comes(page, "GENE000")
        assert before != was, f"the case: {name} is drawn"
    assert not loads, "the case: nothing is read for them"


def test_a_large_plot_is_savable_after_undo_and_after_another_color(page, limited, monkeypatch):  # noqa: F811
    plot = "cell-plot-L"
    monkeypatch.setattr(clears, "Z_AXIS", None)
    page.goto(clears._link(limited, {"type": "obs", "key": "total_counts", "column": ""}, None))
    page.wait_for_function("(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return !!gd && !!gd.__isLarge; }", arg=plot, timeout=60000)
    wait_until_settled(page)
    _comes(page, "", plot=plot)
    pick = lambda key: clears._pick(page, "color", "obs", key)      # noqa: E731
    _undone(page, lambda: _cancel(page, lambda: pick("leiden"), ("/data/",), plot=plot))
    _comes(page, "", plot=plot)
    _cancel(page, lambda: pick("cell_type"), ("/data/",), plot=plot)
    _no_file(page, plot=plot)
    pick("leiden")
    page.wait_for_function("(first) => ((" + clears.SEEN + ")()).names[0] === first", arg="0", timeout=30000)
    _comes(page, "", plot=plot)


def test_no_later_look_makes_a_canceled_color_right(page, server):  # noqa: F811
    """The color was asked with a hover text that was still on its way at the Cancel. Another size leaves the color of before, and there is no file. Another color map loads the plot as it is chosen, with the new gene, and the file has it."""
    _open(page, server, {A: PLOT})
    both = """async ([id, gene]) => { const { DataManager } = await import('/static/js/data-manager.js'), panel = window.PanelManager.getPanel(id);
        panel.updateConfig({ hoverInfo: [{ type: 'obs', key: 'leiden' }] }); DataManager.setFocusedGene(gene); if (panel.refreshPlot) panel.refreshPlot(); }"""
    _cancel(page, lambda: page.evaluate(both, [A, "GENE005"]), ("/data/obs?", "/data/obs/"))
    assert "GENE005" not in page.evaluate(SHOWN, A)["bar"], "the case: the picture has the old color"
    page.fill(f"#point-size-input-{A}", "14")
    page.press(f"#point-size-input-{A}", "Tab")
    wait_until_settled(page)
    _no_file(page)
    pick_map(page, A, "Reds")
    wait_until_settled(page)
    assert "GENE005" in page.evaluate(SHOWN, A)["bar"], "the color map loads the plot as it is chosen"
    _comes(page, "GENE005")
    _choose(page, "GENE000")
    _comes(page, "GENE000")


def test_a_draw_that_failed_once_and_came_again(page, server):  # noqa: F811
    _open(page, server, {A: PLOT})
    page.evaluate("""() => { const P = window.Plotly; window.__threw = 0; for (const one of ['react', 'restyle', 'update']) { const own = P[one];
        P[one] = function (...a) { if (!window.__threw) { window.__threw = 1; throw new Error('made up'); } return own.apply(this, a); }; } }""")
    _choose(page, "GENE005")
    page.wait_for_function(BAR, arg=[A, "GENE005"], timeout=30000)
    _comes(page, "GENE005")


def test_a_draw_that_fails_every_time_is_not_saved_as_the_new_gene(page, server):  # noqa: F811
    """Nothing can be drawn any more, for as long as `__fails` stands. The settings have the new gene: a file, where one comes, is a bare frame, never the old picture."""
    _open(page, server, {A: PLOT})
    page.evaluate("""() => { const P = window.Plotly; window.__fails = true; window.__threw = 0; for (const one of ['react', 'restyle', 'update']) { const own = P[one];
        P[one] = function (...a) { if (window.__fails) { window.__threw += 1; throw new Error('made up'); } return own.apply(this, a); }; } }""")
    _choose(page, "GENE005")
    page.wait_for_function("() => window.__threw > 0", timeout=30000)
    wait_until_settled(page)
    files = []
    page.on("download", lambda file: files.append(file))
    _press(page, A, "svg", "full")
    expect_stays(lambda: all(not any(one in split_recipe(_bytes(file), "svg")[0] for one in ("GENE000", "<image", 'class="point"', 'class="xtitle"')) for file in files), "no point, no title, no gene of before in it", page=page, seconds=3, interval=0.25)
    print("FAILS EVERY TIME: files", len(files), "| said:", page.evaluate("(id) => document.querySelector(`.tile[data-tile-id='${id}']`).innerText.replace(/\\s+/g, ' ').slice(-300)", A))
    page.keyboard.press("Escape")
    page.evaluate("() => { window.__fails = false; }")
    _choose(page, "GENE006")
    page.wait_for_function(BAR, arg=[A, "GENE006"], timeout=30000)
    _comes(page, "GENE006")


@pytest.mark.parametrize("way", ["Refresh", "Undo", "again"])
def test_no_color_chosen_while_an_axis_is_read_and_canceled(page, server, way):  # noqa: F811
    """Two loads: the axis, and the whole plot without a color. Once both are canceled the picture has the axis and the color of before, and there is no file."""
    _open(page, server, {A: PLOT})
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    entry = page.evaluate("() => history.state.azIdx || 0")
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == entry, "for 3 s a view just opened takes what no hand changed as its own", page=page, seconds=3.5, interval=0.5)
    release = hold(page, ("/data/obsm", "/data/layer", "/data/obs?", "/data/obs/"))
    try:
        page.select_option(f".tile[data-tile-id='{A}'] select.axis-type-select[data-axis='x']", "obs")
        page.wait_for_function("(id) => !!document.querySelector(`.tile[data-tile-id='${id}'] .ps-tag[data-tag='wait']`)", arg=A, timeout=20000)
        page.select_option(f".tile[data-tile-id='{A}'] select.axis-type-select[data-axis='color']", "none")
        presses = 0
        while presses < 4:        # each press ends one load; between two the word may stand for a moment
            page.wait_for_function(CANCEL, arg=A, timeout=30000)
            presses += 1
            try:
                expect_stays(lambda: page.evaluate(SAYS, [A, "Loading canceled"]), "a load that is still under way says so within a second", page=page, seconds=1.5, interval=0.1)
                break
            except AssertionError:
                continue
        print("CANCELED by", presses, "presses")
        assert page.evaluate(SAYS, [A, "Loading canceled"]) and presses <= 2, f"two loads, two presses: {presses}"
    finally:
        release()
    wait_until_settled(page)
    assert "GENE000" in page.evaluate(SHOWN, A)["bar"], "the case: the picture has the color of before"
    _no_file(page)
    if way == "Undo":             # back to the view that was opened, one entry or two
        page.wait_for_function("(at) => (history.state.azIdx || 0) > at", arg=entry, timeout=20000)
        for at in range(page.evaluate("() => history.state.azIdx || 0") - 1, entry - 1, -1):
            page.click("#view-undo")
            page.wait_for_function("(at) => (history.state.azIdx || 0) === at", arg=at, timeout=20000)
            wait_until_settled(page)
        assert _comes(page, "GENE000")
        return
    if way == "Refresh":
        _refresh(page)
    else:                         # the last change once more, by its own control
        for kind in ("layer", "none"):
            page.select_option(f".tile[data-tile-id='{A}'] select.axis-type-select[data-axis='color']", kind)
            wait_until_settled(page)
        _wait(page, lambda: page.evaluate(ASKED, A) == "", "the plot shows its settings")
    assert _comes(page, "", role="x")


@pytest.fixture
def score_page(served):  # noqa: F811
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser.new_page(viewport={"width": 1500, "height": 900})
        browser.close()


@pytest.mark.parametrize("end, says", [("canceled", "was canceled"), ("failed", "could not be computed"), ("asks", "will take about")])
def test_a_score_that_did_not_come_is_said_and_saved(score_page, served, end, says):  # noqa: F811
    """The plot is drawn without a color, which is what its settings give now: its notice says so, on the page and in the image."""
    page, plot = score_page, "cell-plot-C"
    page.add_init_script(scores.INIT)
    scores._slow(page, "confirm" if end == "asks" else "auto", 130 if end == "asks" else 30)
    scores._open(page, served, plots=((plot, scores._cell(plot, color={"type": "obs", "key": "score"})),))
    wait_until_settled(page)
    scores.axis_sets.pick_set(page, scores.C, "color", scores.SIG)
    if end != "asks":
        page.wait_for_function("() => window.__ctls.length === 1", timeout=30000)
        scores._frame(page, 0, type="progress", done=61, total=200, entries_done=3, entries_total=10, running_s=60, queue={"ahead": 0, "sharing": 0})
        page.evaluate("() => window.__error(0, 'failed', 'made up')") if end == "failed" else page.wait_for_function(CANCEL, arg=plot, timeout=30000)
    page.wait_for_function("([id, words]) => (((" + LAYOUT_OF + ")(`.tile[data-tile-id='${id}'] .js-plotly-plot`) || {}).annotations || []).some((one) => one.text.includes(words))", arg=[plot, says], timeout=30000)
    wait_until_settled(page)
    with page.expect_download(timeout=60000) as got:
        _press(page, plot, "svg", "full")
    assert says in split_recipe(_file(got), "svg")[0], "the image says it too"


def _menu(part, value):
    return lambda page: page.select_option(scores.axis_sets.sel(scores.C, "color", part), value)


#: another color, in the plot's own menu, and the one of before
CHOSEN = {"a score": (lambda page: scores.axis_sets.pick_set(page, scores.C, "color", scores.SIG), None), "another layer": (_menu("key", "counts"), _menu("key", "X")),
          "another source": (_menu("type", "obs"), _menu("type", "layer"))}
COLOR = "(id) => { const c = window.PanelManager.getPanel(id).getConfig().color; return [c.type, c.key, c.column]; }"
STANDS = """(id) => { const sel = `.tile[data-tile-id='${id}']`, data = (""" + DATA_OF + """)(sel + ' .js-plotly-plot') || [];
    return { points: data.reduce((n, t) => n + ((t.x && t.x.length) || 0), 0), bar: data.map((t) => t.marker?.colorbar?.title?.text || '').join(' '), says: document.querySelector(sel).innerText.replace(/\\s+/g, ' ').slice(-400) }; }"""
DRAWN = "(id) => { const s = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)?.__azDrawnSources; return s ? [s.color.type, s.color.key, s.color.column] : null; }"


def _file_or_none(page, plot, before):  # noqa: F811
    """A file and a copy of what the menu names, or neither: never the picture of before."""
    out, drawn, named = page.evaluate(SAVE, plot), page.evaluate(DRAWN, plot), page.evaluate(COLOR, plot)
    print("ASKED", out, "drawn", drawn, "named", named, "|", page.evaluate(ASKED, plot))
    assert named != before, "the case: the settings are changed"
    assert drawn == named or (out["saved"], out["copied"], out["copy"]) == (0, 0, False), f"the picture of before was given: {out}"


def _chosen_as_a_refresh_fails(page, served, choose, once=True):  # noqa: F811
    """A plot by a gene. The user presses Refresh, chooses another color in the plot's menu, and the server fails: the menu waits for the same answer. `once`: it answers what is asked after that."""
    plot = "cell-plot-C"
    scores._open(page, served, plots=((plot, scores._cell(plot, color={**GENE, "key": "X", "column": "GENE0005", "locked": True})),))
    page.wait_for_function(BAR, arg=[plot, "GENE0005"], timeout=60000)
    wait_until_settled(page)
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    entry = page.evaluate("() => history.state.azIdx || 0")
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == entry, "for 3 s a view just opened takes what no hand changed as its own", page=page, seconds=3.5, interval=0.5)
    before, held, fails = page.evaluate(COLOR, plot), [], []
    page.route("**/data/dataset_structure?**", lambda route: held.append(route) if not fails else route.continue_() if fails[-1] == "over" else route.fulfill(status=500, body="{}"))
    page.click("#refresh-dataset")
    _wait(page, lambda: bool(held), "the case: the Refresh waits")
    choose(page)
    _file_or_none(page, plot, before)
    fails.append("over" if once else "again")
    for route in held:
        route.fulfill(status=500, body="{}")
    page.locator(".notification:has-text('Dataset not opened')").first.wait_for(timeout=30000)
    return plot, before, fails


def _color_of_a_file(page, plot):  # noqa: F811
    with page.expect_download(timeout=60000) as got:
        _press(page, plot, "png", "full")
    page.keyboard.press("Escape")
    color = split_recipe(_file(got), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][plot]["color"]
    return [color["type"], color["key"], color["column"]]


@pytest.mark.parametrize("chosen", CHOSEN)
def test_a_color_chosen_while_a_refresh_waits_that_fails_is_drawn(page, served, chosen):  # noqa: F811
    plot, before, _ = _chosen_as_a_refresh_fails(page, served, CHOSEN[chosen][0])
    _file_or_none(page, plot, before)
    _wait(page, lambda: page.evaluate(DRAWN, plot) == page.evaluate(COLOR, plot) != before and page.evaluate(ASKED, plot) == "", "the plot shows what was chosen", 60)
    wait_until_settled(page)
    assert _color_of_a_file(page, plot) == page.evaluate(COLOR, plot) == page.evaluate(DRAWN, plot)


@pytest.mark.parametrize("chosen", CHOSEN)
def test_a_color_chosen_while_the_menu_reads_the_dataset(page, served, chosen):  # noqa: F811
    """The page keeps what a dataset holds for a minute; the next change in a menu after that asks for it anew, and on a slow disk that takes a while."""
    plot = "cell-plot-C"
    page.add_init_script("const now = Date.now.bind(Date); window.__later = 0; Date.now = () => now() + window.__later;")
    scores._open(page, served, plots=((plot, scores._cell(plot, color={**GENE, "key": "X", "column": "GENE0005", "locked": True})),))
    page.wait_for_function(BAR, arg=[plot, "GENE0005"], timeout=60000)
    wait_until_settled(page)
    before, held, let = page.evaluate(COLOR, plot), [], []
    page.route("**/data/dataset_structure?**", lambda route: route.continue_() if let else held.append(route))
    page.evaluate("() => { window.__later = 120000; }")
    CHOSEN[chosen][0](page)
    _wait(page, lambda: bool(held), "the case: the menu asks what the dataset holds")
    expect_stays(lambda: _file_or_none(page, plot, before) is None, "three seconds of a slow disk", page=page, seconds=3, interval=0.5)
    let.append(True)
    for route in held:
        route.continue_()
    _wait(page, lambda: page.evaluate(DRAWN, plot) == page.evaluate(COLOR, plot) != before and page.evaluate(ASKED, plot) == "", "the plot shows what was chosen", 60)
    wait_until_settled(page)
    assert _color_of_a_file(page, plot) == page.evaluate(COLOR, plot) == page.evaluate(DRAWN, plot)


def test_a_plot_that_waits_for_a_gene_to_be_picked_is_saved(page, served):  # noqa: F811
    """A layer chosen with no gene yet: nothing is drawn from it and the plot stays as it was, until one is picked. Its file is refused only while the menu reads what the dataset holds."""
    plot = "cell-plot-C"
    page.add_init_script("const now = Date.now.bind(Date); window.__later = 0; Date.now = () => now() + window.__later;")
    scores._open(page, served, plots=((plot, scores._cell(plot, color={"type": "obs", "key": "score", "column": ""})),))
    page.wait_for_function(BAR, arg=[plot, "score"], timeout=60000)
    page.evaluate(FOCUS, None)      # forced: the page opens with a gene in focus
    wait_until_settled(page)
    before, held, let = page.evaluate(COLOR, plot), [], []
    page.route("**/data/dataset_structure?**", lambda route: route.continue_() if let else held.append(route))
    page.evaluate("() => { window.__later = 120000; }")
    _menu("type", "layer")(page)
    _wait(page, lambda: bool(held), "the case: the menu asks what the dataset holds")
    _file_or_none(page, plot, before)
    let.append(True)
    for route in held:
        route.continue_()
    _wait(page, lambda: page.evaluate(ASKED, plot) == "", "nothing is waited for", 30)
    out = page.evaluate(SAVE, plot)
    print("GIVEN", out, page.evaluate(DRAWN, plot), page.evaluate(COLOR, plot))
    assert page.evaluate(BAR, [plot, "score"]) and page.evaluate(COLOR, plot)[0] == "layer", "the case: a layer is chosen and the plot is as it was"
    assert (out["saved"], out["copied"]) == (1, 1), out


@pytest.mark.parametrize("way", ["Refresh", "Undo", "again"])
def test_a_score_chosen_while_a_refresh_waits_that_fails_twice(page, served, way):  # noqa: F811
    """The server does not come back for the menu's second question. A score is whole without it and is drawn all the same; where that fails too the plot says so in its place, and a file has none of the gene of before. Each way out gives one of what the menu says."""
    plot, before, fails = _chosen_as_a_refresh_fails(page, served, CHOSEN["a score"][0], once=False)
    wait_until_settled(page)
    out, stands = page.evaluate(SAVE, plot), page.evaluate(STANDS, plot)
    print("TWICE", out, stands, "|", page.evaluate(ASKED, plot), "| drawn", page.evaluate(DRAWN, plot))
    assert page.evaluate(COLOR, plot) != before, "the case: the settings say the score"
    if out["saved"]:
        with page.expect_download(timeout=60000) as got:
            _press(page, plot, "svg", "full")
        page.keyboard.press("Escape")
        drawing = re.sub(r"<metadata.*?</metadata>", "", _file(got).decode("utf-8"), flags=re.S)
        marks = drawing.count('<path class="point"') + drawing.count("<image")
        print("ITS FILE", re.findall(r"<(?:text|tspan)[^>]*>([^<]+)<", drawing), "marks", marks)
        assert "GENE0005" not in drawing and "GENE0005" not in stands["bar"], "the gene of before is in the file"
        shown = page.evaluate(DRAWN, plot) == page.evaluate(COLOR, plot) and stands["points"] > 0
        assert shown, f"a file, and it is not of the score: {stands}"
    else:
        assert "failed to read" in stands["says"], f"a plot that is refused says why: {stands}"
        _gives_none(page, plot, "failed to read")
    fails.append("over")
    if way == "Refresh":
        page.click("#refresh-dataset")
    elif way == "Undo":
        page.click("#view-undo")
    else:
        _menu("type", "obs")(page)
        CHOSEN["a score"][0](page)
    try:
        _wait(page, lambda: page.evaluate(DRAWN, plot) == page.evaluate(COLOR, plot) and page.evaluate(STANDS, plot)["points"] > 0 and page.evaluate(ASKED, plot) == "", "the plot shows its settings", 60)
    finally:
        print("AFTER", way, page.evaluate(COLOR, plot), "drawn", page.evaluate(DRAWN, plot), page.evaluate(STANDS, plot))
    assert (page.evaluate(COLOR, plot) == before) == (way == "Undo")
    wait_until_settled(page)
    assert page.evaluate(COLOR, plot) == page.evaluate(DRAWN, plot) == _color_of_a_file(page, plot)


@pytest.mark.parametrize("way", ["Refresh", "Undo", "again"])
@pytest.mark.parametrize("chosen", ["another layer", "another source"])
def test_a_color_the_menu_could_not_make_up_is_not_saved(page, served, chosen, way):  # noqa: F811
    """The server does not come back for the menu's second question either: the plot of before stands, and there is no file or copy of it. Each way out gives one."""
    choose, other = CHOSEN[chosen]
    plot, before, fails = _chosen_as_a_refresh_fails(page, served, choose, once=False)
    wait_until_settled(page)
    assert page.evaluate(DRAWN, plot) == before, "the case: the plot shows the gene of before"
    _file_or_none(page, plot, before)
    assert page.evaluate(SAYS, [plot, WHY])
    fails.append("over")
    if way == "Refresh":
        page.click("#refresh-dataset")
    elif way == "Undo":
        page.click("#view-undo")
    else:
        other(page)
        choose(page)
    # Undo builds the panel anew: a plot that is not there yet refuses nothing, so the wait asks for it as well
    _wait(page, lambda: page.evaluate(ASKED, plot) == "" and page.evaluate(STANDS, plot)["points"] > 0, "the plot shows its settings", 60)
    wait_until_settled(page)
    now = page.evaluate(COLOR, plot)
    # the page can count as settled before the plot is drawn again after Undo; a file pressed before that was the right one, 40 of 40
    _wait(page, lambda: page.evaluate(DRAWN, plot) == page.evaluate(COLOR, plot), "the plot shows its settings", 60)
    print("AFTER", chosen, way, now, page.evaluate(DRAWN, plot))
    assert now == page.evaluate(DRAWN, plot) == _color_of_a_file(page, plot) and (now == before) == (way == "Undo"), now


OTHER = """([id, count]) => { const p = window.PanelManager.getPanel(id), other = { type: 'obs', key: 'leiden', column: '' };
    p.updateConfig(count ? { x: { source: other } } : { cellAxis: other }); if (p.refreshPlot) p.refreshPlot(); }"""


@pytest.mark.parametrize("end", ["cancelled", "failed"])
@pytest.mark.parametrize("plot", ["cell-count-A", "cell-gene-A"])
def test_a_count_that_did_not_come_keeps_no_drawing(page, server, plot, end):  # noqa: F811
    """These plots take their drawing away with the count it was of: nothing is left that could be saved for the new column."""
    _open(page, server, {plot: KINDS[plot]})
    files = []
    page.on("download", lambda file: files.append(file))
    if end == "failed":
        page.route("**/api/v1/data/cell_groups**", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "made up"}'))
        page.evaluate(OTHER, [plot, plot == "cell-count-A"])
    else:
        _cancel(page, lambda: page.evaluate(OTHER, [plot, plot == "cell-count-A"]), ("/data/cell_groups",), plot, says=None)
    page.wait_for_selector(f".tile[data-tile-id='{plot}'] [data-state='{end}']", timeout=20000)
    assert page.evaluate("""async (id) => { const { notFinal } = await import('/static/js/utils/load-scope.js'), gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`);
        return !gd || !(gd.data || []).some((t) => (t.x || []).length) || !!notFinal(gd); }""", plot), "while the drawing of before still stands it is not saved"
    page.wait_for_function("(id) => ((" + DATA_OF + ")(`.tile[data-tile-id='${id}'] .js-plotly-plot`) || []).every((t) => !(t.x || []).length)", arg=plot, timeout=20000)
    page.locator(f".tile[data-tile-id='{plot}'] button:has-text('Plot options')").first.click()
    button = page.locator("[data-popover='plot-options'] .az-pop-export-btn[data-format='png'][data-how='full']").first
    if button.is_visible() and button.is_enabled():
        button.click()
    expect_stays(lambda: not files, "a file would come within the two seconds a small image takes", page=page, seconds=2, interval=0.25)


def test_the_command_makes_the_image_of_the_sound_plot_alone(server, tmp_path):  # noqa: F811
    """It draws each plot from its settings: a gene has its file; a column that is not there has none, and is named."""
    colors = {"cell-plot-B": {"type": "obs", "key": "not_there", "column": ""}, "cell-plot-C": {**GENE, "column": "GENE005"}}
    layout = {"v": 1, "controlState": {}, "panelConfigs": {name: {"id": name, "title": name, **PLOT, "color": color} for name, color in colors.items()},
              "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}] * 2, "children": [{"type": "tile", "id": name} for name in colors]}]}
    result = export.export_panels(server[1] / "fixture_small.zarr", {"name": "two", "view": {"v": 1, "layout": layout}}, formats="png", out=tmp_path, timeout=240)
    print("FAILED", result.failed)
    assert [file.name for file in tmp_path.glob("*.png")] == ["cell-plot-C.png"]
    assert [one["panel"] for one in result.failed] == ["cell-plot-B"] and "not_there" in result.failed[0]["reason"]


@pytest.mark.parametrize("press", ["Export", "Copy"])
def test_a_press_while_the_plot_is_drawn_again_after_undo_is_answered(page, served, press):  # noqa: F811
    """Undo on a slow disk: the panel says "Drawing", and there is no plot yet. A press for its image then gives none and says so (a copy made before stays in the clipboard); pressed again when the plot is there, it gives one."""
    plot = "cell-plot-C"
    scores._open(page, served, plots=((plot, scores._cell(plot, color={**GENE, "key": "X", "column": "GENE0005", "locked": True})),))
    page.wait_for_function(BAR, arg=[plot, "GENE0005"], timeout=60000)
    wait_until_settled(page)
    before = page.evaluate(COLOR, plot)
    expect_stays(lambda: page.evaluate(COLOR, plot) == before, "the view just opened takes a change as its own for three seconds", page=page, seconds=4)
    CHOSEN["another source"][0](page)
    _wait(page, lambda: page.evaluate(DRAWN, plot) == page.evaluate(COLOR, plot) != before, "the case: another color is drawn")
    wait_until_settled(page)
    page.evaluate("async () => { (await import('/static/js/data-manager.js')).DataManager.clearCache(); window.__written = 0; if (navigator.clipboard) navigator.clipboard.write = async () => { window.__written += 1; }; }")
    files, word = [], "Not exported" if press == "Export" else "Not copied"
    page.on("download", lambda download: files.append(download))
    release = hold(page, ("/data/obsm/",))
    try:
        page.click("#view-undo")
        _wait(page, lambda: "Drawing" in page.evaluate(STANDS, plot)["says"] and page.evaluate(STANDS, plot)["points"] == 0, "the case: the panel says Drawing and there is no plot")
        if press == "Export":
            _press(page, plot, "png", "full")
            page.keyboard.press("Escape")
        else:
            page.hover(f".tile[data-tile-id='{plot}']")
            page.keyboard.press("ControlOrMeta+c")
        page.locator(".notification", has_text=word).first.wait_for(timeout=10000)
        assert not files and page.evaluate("window.__written") == 0, "nothing was given"
    finally:
        release()
    _wait(page, lambda: page.evaluate(DRAWN, plot) == page.evaluate(COLOR, plot) == before and page.evaluate(STANDS, plot)["points"] > 0, "the plot is there again")
    wait_until_settled(page)
    assert word not in page.evaluate(STANDS, plot)["says"], "the word does not stay on a plot that can be saved"
    assert _color_of_a_file(page, plot) == before


#: what a panel that has drawn nothing yet waits for: said of its own place for the plot, or of the page
WAITS = """async (id) => { const { notFinal } = await import('/static/js/utils/load-scope.js'), tile = document.querySelector(`.tile[data-tile-id='${id}']`);
    return tile ? [...tile.querySelectorAll('*')].map(notFinal).find(Boolean) || '' : ''; }"""


@pytest.mark.parametrize("plot, press", [("cell-plot-A", "Export"), ("cell-plot-A", "Copy"), ("gene-plot-A", "Export"), ("gene-plot-A", "Copy"), ("cell-count-A", "Copy"), ("cell-gene-A", "Copy")])
def test_a_press_while_a_view_opens_is_answered_by_every_plot(page, server, plot, press):  # noqa: F811
    """A view is opened on a slow disk and a plot is still on its way: the press gives nothing and says so, in each kind of panel (Export of the last two is gray till they are drawn)."""
    page.goto(server[0])
    link, files, word = _open(page, server, {plot: {**KINDS[plot], "color": {**GENE, "column": "GENE004", "locked": True}} if plot == "cell-plot-A" else KINDS[plot]}), [], "Not exported" if press == "Export" else "Not copied"
    page.on("download", lambda download: files.append(download))
    release = hold(page, ("/data/layer", "/data/cell_groups"))
    try:
        page.goto("about:blank")
        page.goto(link)
        tile = f".tile[data-tile-id='{plot}']"
        _wait(page, lambda: page.evaluate(WAITS, plot) != "", "the case: the plot is on its way", 60)
        assert page.evaluate(STANDS, plot)["points"] == 0, "the case: there is no plot"
        page.evaluate("() => { window.__written = 0; if (navigator.clipboard) navigator.clipboard.write = async () => { window.__written += 1; }; }")
        if press == "Export":
            _press(page, plot, "png", "full")
            page.keyboard.press("Escape")
        else:
            page.hover(tile)
            page.keyboard.press("ControlOrMeta+c")
        _wait(page, lambda: word in page.inner_text(tile) or page.locator(".notification", has_text=word).count(), f"AT THE QUESTION: the press is answered in {plot}", 10)
        assert not files and page.evaluate("window.__written") == 0, "nothing was given"
    finally:
        release()
    wait_until_settled(page)
    assert page.evaluate(STANDS, plot)["points"] > 0, "the plot is there"
