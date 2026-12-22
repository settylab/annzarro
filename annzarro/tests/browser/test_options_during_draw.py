"""An option changed while a plot is being drawn is in the figure that lands.

A Cell Plot coloured by a column with stored colours waits for them before it draws. The read is held here, Plot
options are changed meanwhile, and the figure drawn must be the one a fresh load of the same settings draws. Regular
and large-plot mode, 2D and 3D, the first draw and a redraw (Refresh dataset).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import shutil
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_colour_controls import DATA_DIR, _serve  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

A = "cell-plot-A"
TILE = f".tile[data-tile-id='{A}'] "
PALETTE = "**/api/v1/data/uns/**"
GD = f"document.querySelector(\".tile[data-tile-id='{A}'] .js-plotly-plot\")"
DRAWN = f"() => {{ const g = {GD}; return !!g && !!g._fullLayout && (g.data || []).some(t => t.x && t.x.length > 1); }}"
# what the changes below move: each axis, the text, the margins and the legend
FIGURE = f"""() => {{ const f = {GD}._fullLayout;
  const axis = a => [String(a.autorange), a.showgrid, a.linecolor, a.title && a.title.text, a.tickfont && a.tickfont.size];
  const axes = f.scene ? [f.scene.xaxis, f.scene.yaxis, f.scene.zaxis] : [f.xaxis, f.yaxis];
  return {{axes: axes.map(axis), font: f.font.size, margins: [f.margin.l, f.margin.r, f.margin.t, f.margin.b],
    legend: f.showlegend && [f.legend.orientation, f.legend.x, f.legend.y]}}; }}"""


@pytest.fixture(scope="module", params=[5_000_000, 10], ids=["regular", "large-plot"])
def server(request, tmp_path_factory):
    """The fixture with stored colours for cell_type, so that its draw has a read to wait for."""
    import numpy as np
    import zarr
    data = tmp_path_factory.mktemp("palette-data")
    store = data / "fixture_small.zarr"
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    g = zarr.open_group(str(store), mode="r+")
    n = g["obs"]["cell_type"]["categories"].shape[0]
    colors = g["uns"].create_array("cell_type_colors", shape=(n,), dtype=str)
    colors[:] = np.array(["#%02x40a0" % (40 * i + 20) for i in range(n)], dtype=object)
    colors.attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
    zarr.consolidate_metadata(str(store))
    home = tmp_path_factory.mktemp("home-during-draw")
    cfg = home / "large.yaml"
    cfg.write_text(f"ui:\n  defaults:\n    large_plot_points: {request.param}\n")
    proc, root = _serve(home, "--config", str(cfg), data_dir=data)
    yield root, str(store)
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def page(browser):
    pg = browser.new_page(viewport={"width": 1400, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    yield pg
    pg.close()
    assert not errors, errors


def _config(three_d):
    axis = lambda c: {"type": "obsm", "key": "X_umap", "column": c}
    return {"id": A, "x": axis("0"), "y": axis("1"), "z": {"type": "obs", "key": "total_counts", "column": ""} if three_d else None,
            "color": {"type": "obs", "key": "cell_type", "column": ""}}


def _url(server, config):
    root, store = server
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": A, "controlsVisible": True}],
                               "controlState": {A: True}, "panelConfigs": {A: config}}}
    payload = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}"


def _section(page, name):
    if not page.query_selector(f"details[data-panel='{A}']"):
        page.click(f"#aesthetics-menu-btn-{A}")
    group = page.wait_for_selector(f"details[data-panel='{A}'][data-section='{name}']", state="visible")
    if not group.evaluate("e => e.open"):
        group.query_selector("summary").click()


def _change_options(page):
    """One option of each kind: a view of the axes, their look, the text, the legend and the margins."""
    _section(page, "axes")
    page.check(f"#flip-y-{A}")
    page.uncheck(f"#grid-toggle-{A}")
    page.fill(f"#axis-color-{A}", "#ff0000")
    page.dispatch_event(f"#axis-color-{A}", "change")
    _section(page, "text")
    page.fill(f"#font-size-{A}", "20")
    page.dispatch_event(f"#font-size-{A}", "change")
    _section(page, "legend")
    page.select_option(f"#legend-position-{A}", "bottom")
    _section(page, "margins")
    box = f"details[data-panel='{A}'][data-section='margins'] input[type=number] >> nth=0"
    page.fill(box, "150")
    page.dispatch_event(box, "change")


def _held_palette(page, start):
    """Hold the read of the stored colours, do `start`, and return the held requests once there is one."""
    held = []
    page.route(PALETTE, lambda route: held.append(route))
    with page.expect_request(PALETTE, timeout=60000):
        start()
    return held


def _release(page, held):
    for route in held:
        route.continue_()
    page.unroute(PALETTE)


@pytest.mark.parametrize("draw", ["first draw", "redraw"])
@pytest.mark.parametrize("dim", ["2d", "3d"])
def test_an_option_changed_while_the_plot_is_drawn_is_not_lost(server, page, dim, draw):
    config = _config(dim == "3d")
    if draw == "redraw":
        page.goto(_url(server, config))
        page.wait_for_function(DRAWN, timeout=60000)
        page.evaluate(f"() => {{ window.__old = {GD}.data[0]; }}")
        held = _held_palette(page, lambda: page.click("#refresh-dataset"))
    else:
        held = _held_palette(page, lambda: page.goto(_url(server, config)))
    _change_options(page)
    _release(page, held)
    page.wait_for_function(DRAWN, timeout=60000)
    if draw == "redraw":
        until(page, f"() => {GD}.data[0] !== window.__old")
    got = page.evaluate(FIGURE)
    final = {"id": A, **page.evaluate("id => window.PanelManager.getPanel(id).getConfig()", A)}
    page.goto("about:blank")
    page.goto(_url(server, final))
    page.wait_for_function(DRAWN, timeout=60000)
    assert got == page.evaluate(FIGURE)


def test_a_newer_request_still_ends_the_draw_that_waits(server, page):
    """Another colour chosen while the stored colours are read: the older draw is dropped, the newer one stands."""
    held = _held_palette(page, lambda: page.goto(_url(server, _config(False))))
    page.select_option(TILE + ".axis-key-select[data-axis='color']", "total_counts")
    numeric = f"() => {{ const g = {GD}; return !!g && !!g.data && g.data.some(t => t.marker && t.marker.showscale); }}"
    _release(page, held)
    page.wait_for_function(numeric, timeout=60000)
    page.wait_for_load_state("networkidle")
    assert page.evaluate(numeric), "the older, categorical draw came back over the newer one"


# every point trace's and legend entry's marker, as drawn (the focused cell's trace grows with the point size)
MARKERS = f"""() => [...new Set({GD}.data.map(t => JSON.stringify([t.meta || t.name, t.marker.size, t.meta === 'az-legend' ? null : t.marker.opacity])))].sort()"""


def _point_style(page, name, value):
    page.fill(f"#point-{name}-input-{A}", value)
    page.dispatch_event(f"#point-{name}-input-{A}", "change")


# set once the large plot's draw itself asks for the stored colors (large-colour-entries.js loadStored): by then it has read its series
# and sorted them into traces. Other readers of the same colors ask earlier, so a held request alone does not say the draw is there
WATCH_COLOUR_READ = """document.addEventListener('DOMContentLoaded', async () => { const { DataManager } = await import('/static/js/data-manager.js');
  const load = DataManager.loadUns;
  DataManager.loadUns = (o) => { if (/loadStored|createPlot/.test(new Error().stack)) window.__drawReadsColours = true; return load(o); }; });"""


@pytest.mark.parametrize("opacities", [["0.4"], ["0.4", "1"]], ids=["changed", "changed and back"])
@pytest.mark.parametrize("dim", ["2d", "3d"])
def test_a_point_size_and_opacity_changed_while_the_plot_is_drawn_are_not_lost(server, page, dim, opacities):
    """Changed while the first draw waits for the stored colors."""
    page.add_init_script(WATCH_COLOUR_READ)
    held = _held_palette(page, lambda: page.goto(_url(server, {**_config(dim == "3d"), "pointOpacity": 1})))
    until(page, "() => window.__drawReadsColours === true")
    _point_style(page, "size", "11")
    for value in opacities:
        _point_style(page, "opacity", value)
    # the edits' own restyle runs on the next frame: let it pass over the plot not yet drawn, before the draw goes on
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    _release(page, held)
    page.wait_for_function(DRAWN, timeout=60000)
    got = page.evaluate(MARKERS)
    final = {"id": A, **page.evaluate("id => window.PanelManager.getPanel(id).getConfig()", A)}
    assert final["pointSize"] == 11 and final["pointOpacity"] == float(opacities[-1])
    page.goto("about:blank")
    page.goto(_url(server, final))
    page.wait_for_function(DRAWN, timeout=60000)
    assert got == page.evaluate(MARKERS)
