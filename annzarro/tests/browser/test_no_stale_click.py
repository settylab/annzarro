"""While a plot is resized it takes nothing from the pointer, and afterwards a click takes the point under it.

A plot that is costly to draw follows a resize by stretching the picture it has (resize-stretch.js). The axes are laid out anew only by the fit
that follows, so a click in between took another point, and a label named another one. The points here stand on a grid, each alone, so
that a click has one right answer. ``HOLD`` keeps the fit back until the test lets it go, so every step below meets the stretched picture.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import urllib.parse

import pytest

from annzarro.tests.browser.test_memory_guard import _serve
from annzarro.tests.browser.waits import expect_stays

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright
else:
    playwright = pytest.importorskip("playwright.sync_api")

SIDE = 34                       # the grid: 34 x 34 cells, and as many genes: over the number from which a plot is stretched
CELL, GENE = "cell-plot-A", "gene-plot-B"
KINDS = {"cell plot": (CELL, "cell", False), "gene plot": (GENE, "gene", False), "large cell plot": (CELL, "cell", True)}

HOLD = """window.__held = null; const later = window.setTimeout;
window.setTimeout = (fn, ms, ...rest) => (window.__held && ms === 130 ? (window.__held.push(fn), 0) : later(fn, ms, ...rest));
window.__letGo = () => { const all = window.__held || []; window.__held = null; all.forEach((fn) => fn()); };
window.__plot = (id) => document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
window.__picture = (id) => window.__plot(id).querySelector(':scope > .plot-container');
// where a point of the grid is seen: through the scale the picture has now
window.__seen = (id, n) => { const g = window.__plot(id), f = g._fullLayout, at = g.getBoundingClientRect(), p = g.querySelector('.main-svg').getBoundingClientRect();
    const place = (axis, v) => axis._offset + axis.c2p(v);
    return [at.left + place(f.xaxis, n %% %d) * p.width / f.width, at.top + place(f.yaxis, Math.floor(n / %d)) * p.height / f.height]; };""" % (SIDE, SIDE)
READY = """(ids) => ids.every((id) => { const g = window.__plot && window.__plot(id); return g && g._fullLayout && (g.data || []).length && !g.closest('.tile').querySelector('.az-wait')
    && Math.abs(g._fullLayout.width - g.clientWidth) <= 1 && Math.abs(g._fullLayout.height - g.clientHeight) <= 1 && !window.__picture(id).style.transform
    && !g.classList.contains('az-refitting') && (!g.__isLarge || (g.__largeState && g.__largeState.index)); })"""
VIEW = "(id) => { const f = window.__plot(id)._fullLayout; return [...f.xaxis.range, ...f.yaxis.range]; }"
LABELS = "(id) => window.__plot(id).querySelectorAll('.hoverlayer > *').length + [...document.querySelectorAll('.large-plot-tip')].filter((t) => t.style.display !== 'none').length"


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    import anndata as ad
    import numpy as np
    import pandas as pd
    import scipy.sparse as sp
    n = SIDE * SIDE
    grid = np.c_[np.arange(n) % SIDE, np.arange(n) // SIDE].astype("float32")
    made = ad.AnnData(X=sp.random(n, n, density=0.002, format="csr", dtype="float32", random_state=3),
                      obs=pd.DataFrame(index=[f"cell_{i}" for i in range(n)]), var=pd.DataFrame(index=[f"gene_{i}" for i in range(n)]))
    made.obsm["X_umap"], made.varm["PCs"] = grid, grid
    folder = tmp_path_factory.mktemp("grid")
    made.write_zarr(str(folder / "grid.zarr"))
    return str(folder)


def _server(tmp_path_factory, data, config):
    root, proc = _serve(tmp_path_factory, config, data)
    yield f"{root}/?dataset_path={urllib.parse.quote(data + '/grid.zarr', safe='/')}#view="
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def ordinary(tmp_path_factory, data):
    yield from _server(tmp_path_factory, data, None)


@pytest.fixture(scope="module")
def large(tmp_path_factory, data):
    yield from _server(tmp_path_factory, data, "ui:\n  defaults:\n    large_plot_points: 100\n")


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def view_link():
    def config(tile, kind, key):
        axis = lambda column: {"type": kind, "key": key, "column": column}  # noqa: E731
        return {"id": tile, "title": tile, "x": axis("0"), "y": axis("1"), "z": None, "color": {"type": "none"}, "pointSize": 4, "pointOpacity": 1}
    configs = {CELL: config(CELL, "obsm", "X_umap"), GENE: config(GENE, "varm", "PCs")}
    row = {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
           "children": [{"type": "tile", "id": tile, "controlsVisible": False} for tile in configs]}
    view = {"v": 1, "constants": {"focusedCell": "cell_0", "focusedGene": "gene_0"},
            "layout": {"v": 1, "hierarchy": [row], "controlState": {tile: False for tile in configs}, "panelConfigs": configs}}
    return base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


@pytest.fixture
def opened(request, browser):
    """``opened(kind)``: the page with a Cell Plot and a Gene Plot side by side, and the plot the test is about."""
    pages = []

    def open_page(kind):
        plot, entity, is_large = KINDS[kind]
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        pages.append(page)
        page.add_init_script(HOLD)
        page.goto(request.getfixturevalue("large" if is_large else "ordinary") + view_link())
        page.wait_for_function(READY, arg=[CELL, GENE], timeout=60000)
        assert page.evaluate("(id) => !!window.__plot(id).__isLarge", plot) == is_large
        return page, plot, f"#focused-{entity}"
    yield open_page
    for page in pages:
        page.close()


def _window(page, plot):
    page.set_viewport_size({"width": 1000, "height": 900})


def _divider(page, plot, by=-220):
    box = page.locator(".split-handle").first.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + 60
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + by, y)
    page.mouse.up()


RESIZES = {"window": _window, "divider": _divider}


def stretch(page, plot, resize):
    """Resize and stay in the moment before the fit."""
    page.evaluate("() => { window.__held = []; }")
    resize(page, plot)
    page.wait_for_function("(id) => !!window.__picture(id).style.transform", arg=plot, timeout=10000)


def let_go(page, plot):
    page.evaluate("() => window.__letGo()")
    page.wait_for_function(READY, arg=[plot], timeout=30000)


def click(page, plot, n):
    page.mouse.click(*page.evaluate("([id, n]) => window.__seen(id, n)", [plot, n]))


def takes(page, plot, field, n):
    """A click on point ``n`` takes point ``n``."""
    click(page, plot, n)
    page.wait_for_function("([field, name]) => document.querySelector(field).value === name", arg=[field, f"{field[9:]}_{n}"], timeout=10000)


def nothing_taken(page, field, before):
    expect_stays(lambda: page.input_value(field) == before, "a click is taken only after the time for a second one; there is no event for none", page=page, seconds=0.9)


POINT = 20 * SIDE + 25          # right of the middle, where a stretch moves the picture far


def nothing_from_the_pointer(page, plot, field, resize):
    takes(page, plot, field, 5 * SIDE + 7)
    page.mouse.move(*page.evaluate("([id, n]) => window.__seen(id, n)", [plot, 9 * SIDE + 9]))
    page.wait_for_function(f"(id) => ({LABELS})(id) > 0", arg=plot, timeout=10000)
    chosen, view = page.input_value(field), page.evaluate(VIEW, plot)
    stretch(page, plot, resize)
    assert page.evaluate(LABELS, plot) == 0, "the label of the hover before is gone"
    assert page.evaluate("(id) => getComputedStyle(window.__plot(id)).cursor", plot) == "wait"
    at = page.evaluate("([id, n]) => window.__seen(id, n)", [plot, POINT])
    page.mouse.move(at[0] - 2, at[1])
    page.mouse.move(*at)
    expect_stays(lambda: page.evaluate(LABELS, plot) == 0, "no label of another point", page=page)
    page.mouse.down()                               # a zoom box
    page.mouse.move(at[0] - 90, at[1] - 90, steps=4)
    page.mouse.up()
    page.mouse.move(*at)
    page.mouse.wheel(0, -240)
    button = page.evaluate("(id) => { const b = window.__plot(id).querySelector('.modebar-btn[data-attr=\"zoom\"][data-val=\"in\"]').getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }", plot)
    page.mouse.click(*button)
    click(page, plot, POINT)
    nothing_taken(page, field, chosen)
    assert page.evaluate(VIEW, plot) == pytest.approx(view), "no zoom"
    let_go(page, plot)
    nothing_taken(page, field, chosen)
    takes(page, plot, field, POINT)


@pytest.mark.parametrize("resize", list(RESIZES))
@pytest.mark.parametrize("kind", list(KINDS))
def test_a_stretched_plot_takes_nothing_from_the_pointer_and_the_right_point_after(opened, kind, resize):
    page, plot, field = opened(kind)
    nothing_from_the_pointer(page, plot, field, RESIZES[resize])


@pytest.mark.parametrize("moved", [False, True], ids=["click", "drag"])
@pytest.mark.parametrize("kind", list(KINDS))
def test_a_press_that_meets_a_resize_takes_nothing(opened, kind, moved):
    page, plot, field = opened(kind)
    chosen, view = page.input_value(field), page.evaluate(VIEW, plot)
    at = page.evaluate("([id, n]) => window.__seen(id, n)", [plot, POINT])
    page.mouse.move(*at)
    page.mouse.down()                               # it begins before the stretch and ends in it
    if moved:
        page.mouse.move(at[0] - 90, at[1] - 90, steps=4)
    stretch(page, plot, _window)
    page.mouse.up()
    at = page.evaluate("([id, n]) => window.__seen(id, n)", [plot, POINT])
    page.mouse.move(*at)
    page.mouse.down()                               # it begins in the stretch and ends after it
    let_go(page, plot)
    if moved:
        page.mouse.move(at[0] - 90, at[1] - 90, steps=4)
    page.mouse.up()
    nothing_taken(page, field, chosen)
    assert page.evaluate(VIEW, plot) == pytest.approx(view), "no zoom"
    assert page.locator(f'.tile[data-tile-id="{plot}"] .zoombox, .dragcover').count() == 0, "nothing of the press stays"
    takes(page, plot, field, POINT)


@pytest.mark.parametrize("change", ["window", "split", "close the neighbour"])
@pytest.mark.parametrize("kind", list(KINDS))
def test_a_click_made_while_the_page_draws_the_fit_is_not_taken_for_a_place_in_the_new_picture(opened, kind, change):
    """A split and a close fit the plots at once (layout-manager.js), without a stretch; the page can stand still there all the same."""
    page, plot, field = opened(kind)
    chosen = page.input_value(field)
    page.evaluate("""(id) => { const own = window.Plotly.relayout, plot = window.__plot(id); window.Plotly.relayout = function (gd, keys) {
        const done = own.apply(this, arguments);
        if (gd === plot && keys && keys.autosize && !window.__stood) {          // the page stands still, as with many cells
            window.__stood = [performance.now()]; console.log('drawing now');
            while (performance.now() < window.__stood[0] + 700); window.__stood.push(performance.now());
        }
        return done; };
        window.addEventListener('pointerdown', (e) => { window.__pressed = e.timeStamp; }, true); }""", plot)
    if change == "window":
        stretch(page, plot, _window)
    page.mouse.move(*page.evaluate("([id, n]) => window.__seen(id, n)", [plot, 20 * SIDE + 8]))
    tile = plot if change == "split" else GENE if plot == CELL else CELL
    begin = {"window": "() => window.__letGo()", "split": f"() => window.__plot('{tile}').closest('.tile').querySelector('.tile-split-h').click()",
             "close the neighbour": f"() => window.__plot('{tile}').closest('.tile').querySelector('.tile-close').click()"}[change]
    with page.expect_console_message(lambda m: m.text == "drawing now"):
        page.evaluate(f"() => {{ setTimeout({begin}, 0); }}")
    page.mouse.down()
    page.mouse.up()
    assert page.evaluate("() => window.__stood[0] < window.__pressed && window.__pressed < window.__stood[1]"), "pressed while the page stood still"
    nothing_taken(page, field, chosen)
    page.wait_for_function(READY, arg=[plot], timeout=30000)
    takes(page, plot, field, POINT)


@pytest.mark.parametrize("broken", ["throws", "rejects"])
@pytest.mark.parametrize("kind", ["cell plot", "large cell plot"])
def test_a_fit_that_fails_leaves_the_plot_its_pointer(opened, kind, broken):
    page, plot, field = opened(kind)
    page.evaluate("""(how) => { const own = window.Plotly.relayout; window.Plotly.relayout = function (gd, keys) {
        if (!keys || !keys.autosize) return own.apply(this, arguments);
        window.__broken = true; if (how === 'throws') throw new Error('no fit'); return Promise.reject(new Error('no fit')); }; }""", broken)
    stretch(page, plot, _window)
    page.evaluate("() => window.__letGo()")
    page.wait_for_function("(id) => window.__broken && !window.__plot(id).classList.contains('az-refitting') && !window.__picture(id).style.transform", arg=plot, timeout=10000)
    takes(page, plot, field, 12 * SIDE + 6)


def test_the_pointer_comes_back_after_a_second_resize_a_hidden_plot_and_an_export(opened):
    page, plot, field = opened("cell plot")
    stretch(page, plot, _window)
    page.set_viewport_size({"width": 1250, "height": 900})      # overtaken by the next one
    page.evaluate("""async (id) => { const tile = window.__plot(id).closest('.tile'), frame = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
        tile.style.display = 'none'; await frame(); tile.style.display = ''; await frame(); }""", plot)
    size = page.evaluate("""async (id) => { const { exportImageData } = await import('/static/js/utils/plot-export.js');
        return (await exportImageData(window.__plot(id), 'full', { format: 'png', width: 300, height: 200, scale: 1 })) ? 1 : 0; }""", plot)
    assert size == 1
    let_go(page, plot)
    takes(page, plot, field, POINT)


def test_the_field_of_the_focused_cell_works_while_a_plot_is_stretched(opened):
    page, plot, field = opened("cell plot")
    stretch(page, plot, _window)
    page.fill(field, "cell_77")
    page.press(field, "Enter")
    page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js'), end = performance.now() + 10000;
        while (DataManager.getFocusedCell() !== 'cell_77') { if (performance.now() > end) throw new Error('not taken'); await new Promise((r) => setTimeout(r, 20)); } }""")
    let_go(page, plot)
    assert page.input_value(field) == "cell_77"
