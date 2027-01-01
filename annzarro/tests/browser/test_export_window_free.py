"""The app's Export is the first draw of the panel's saved view at the export's size: it does not depend on the window (design-091
Amendment 4, G2b).

One set of six plots (the browser keeps 16 WebGL canvases: eight plots is the most a page can export from) is loaded as a user loads it (all panels open) in windows of 1600 x 1000, 900 x 700 and 2560 x 1440, and each
plot is exported through the Export button's own function (`annzarroExport`). The file of a plot must be identical from the three
windows; a picture inside it is compared by its pixels, for Firefox writes a mark of its own into each PNG, another one in each window. The rows are those that used to depend on the tile the plot lived in:

  equal    zoomed under Equal aspect, a saved rectangle of another aspect than the export (W1)
  tiny     a fitted plot exported small with big points: its plot area is under 220 px, so its fit margin is in px (W2)
  narrow   three legend columns in an export narrower than the wide window's tile (W5)
  zoomed   automatic size and opacity in a zoomed view (W3)
  below    a legend below the plot (W4)
  columns  three legend columns with labels long enough to be cut (W5)

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import hashlib
import io
import json
import os
import re

import pytest
from PIL import Image, PngImagePlugin

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_legend_columns import server  # noqa: E402,F401  (fixture: the fixture store with 40-character labels)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

WINDOWS = [(1600, 1000), (900, 700), (2560, 1440)]
X = {"type": "obsm", "key": "X_umap", "column": "0"}
Y = {"type": "obsm", "key": "X_umap", "column": "1"}


AXES = "obsm.X_umap.0|obsm.X_umap.1|-"      # what a saved zoom records of the fields it was made on


def _cfg(pid, colour, **extra):
    return {"id": pid, "title": pid, "z": None, "x": X, "y": Y, "color": {"type": "obs", "key": colour, "column": ""}, **extra}


# rectangles inside the fixture's UMAP, of another aspect than the export's 1200 x 800 (3 : 2) and than the tiles'
ZOOM = {"xrange": [-3, 1.5], "yrange": [-2, 1.5]}
PANELS = {
    "cell-plot-equal": _cfg("cell-plot-equal", "cell_type", equalAspect=True, viewport2D={"axes": AXES, **ZOOM}),
    "cell-plot-zoomed": _cfg("cell-plot-zoomed", "cell_type", equalAspect=True, autoPointSize=True, autoPointOpacity=True,
                             viewport2D={"axes": AXES, "xrange": [-1, 2], "yrange": [-3, 1.2]}),
    "cell-plot-below": _cfg("cell-plot-below", "cell_type", legendPosition="bottom"),
    "cell-plot-columns": _cfg("cell-plot-columns", "lineage", legendColumns=3),
    # W2: an export drawn small with big points, where the fit margin is the marker radius in px (the export's plot area is under 220 px)
    "cell-plot-tiny": _cfg("cell-plot-tiny", "total_counts", exportWidth=300, exportHeight=240, autoPointSize=False, pointSize=30),
    # W5: three columns in an export narrower than the tile of the wide window, labels cut for the export's own width
    "cell-plot-narrow": _cfg("cell-plot-narrow", "lineage", legendColumns=3, exportWidth=620, exportHeight=500),
}


def _link(root, store):
    ids = list(PANELS)
    third = 3
    row = lambda part: {"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 / len(part)}] * len(part),
                        "children": [{"type": "tile", "id": i, "controlsVisible": False} for i in part]}
    layout = {"v": 1, "hierarchy": [{"type": "split", "direction": "vertical", "panes": [{"percentage": 50}, {"percentage": 50}],
                                     "children": [row(ids[:third]), row(ids[third:])]}],
              "controlState": {i: False for i in ids}, "panelConfigs": PANELS}
    enc = base64.urlsafe_b64encode(json.dumps({"v": 1, "layout": layout}).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={store}#view={enc}"


DRAWN = """(ids) => ids.every((id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return !!(g && g._fullLayout && g.calcdata && g.data && g.data.length && g._fullLayout.xaxis && g._fullLayout.xaxis.range); })
    && JSON.parse(window.annzarroPlotState()).pending === 0 && !JSON.parse(window.annzarroPlotState()).loading"""
EXPORT = "([id, format]) => window.annzarroExport(id, format)"


@pytest.fixture(scope="module")
def files(server):
    """{window: {panel id: svg text}}: every plot exported from each window."""
    root, store = server
    out = {}
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for width, height in WINDOWS:
                context = browser.new_context(viewport={"width": width, "height": height})
                page = context.new_page()
                page.goto(_link(root, store))
                until(page, DRAWN, list(PANELS), timeout=120)
                out[(width, height)] = {pid: page.evaluate(EXPORT, [pid, "svg"]) for pid in PANELS}
                context.close()
        finally:
            browser.close()
    return out


def _pixels(embedded):
    """The size and every pixel of a PNG inside the file, in place of its bytes."""
    image = Image.open(io.BytesIO(base64.b64decode(embedded[1]))).convert("RGBA")
    return f"pixels {image.width}x{image.height} {hashlib.sha256(image.tobytes()).hexdigest()}"


def _split(svg):
    """The picture and the recipe of a file: the recipe is compared apart so a difference says which of the two it is."""
    svg = re.sub(r"data:image/png;base64,([A-Za-z0-9+/=]+)", _pixels, svg)
    start = svg.find('<metadata id="annzarro-recipe">')
    end = svg.find("</metadata>", start) + len("</metadata>") if start >= 0 else -1
    return (svg[:start] + svg[end:], svg[start:end]) if start >= 0 else (svg, "")


def test_one_pixel_counts_and_a_mark_beside_the_pixels_does_not():
    def svg(color, mark):
        image = Image.new("RGBA", (4, 3), (230, 127, 88, 255))
        image.putpixel((1, 2), color)
        note = PngImagePlugin.PngInfo()
        note.add(b"deBG", mark)
        out = io.BytesIO()
        image.save(out, "PNG", pnginfo=note)
        return f'<svg><image href="data:image/png;base64,{base64.b64encode(out.getvalue()).decode()}"/></svg>'
    one = svg((230, 127, 88, 255), b"0123456789ABCDEF")
    other_mark = svg((230, 127, 88, 255), b"FEDCBA9876543210")
    assert one != other_mark and _split(one) == _split(other_mark)
    assert _split(svg((231, 127, 88, 255), b"0123456789ABCDEF")) != _split(one)


@pytest.mark.parametrize("pid", list(PANELS))
def test_the_picture_does_not_depend_on_the_window(files, pid):
    pictures = {w: _split(f[pid])[0] for w, f in files.items()}
    base = pictures[WINDOWS[0]]
    for window in WINDOWS[1:]:
        assert pictures[window] == base, f"{pid}: the picture from {window} differs from {WINDOWS[0]}"


@pytest.mark.parametrize("pid", list(PANELS))
def test_the_recipe_does_not_depend_on_the_window(files, pid):
    recipes = {w: _split(f[pid])[1] for w, f in files.items()}
    base = recipes[WINDOWS[0]]
    for window in WINDOWS[1:]:
        assert recipes[window] == base, f"{pid}: the recipe from {window} differs from {WINDOWS[0]}"


PLOTLY_W1 = """async (cases) => {
    const { equalAspectRanges } = await import('/static/js/panels/plot-utilities/export-layout.js');
    const out = [];
    for (const c of cases) {
        const div = document.createElement('div');
        div.style.cssText = 'position:absolute;left:-5000px';
        document.body.appendChild(div);
        await Plotly.newPlot(div, [{ type: 'scatter', x: [0], y: [0] }],
            { width: c.w + 100, height: c.h + 100, margin: { l: 50, r: 50, t: 50, b: 50 }, xaxis: { range: c.x }, yaxis: { range: c.y, scaleanchor: 'x', scaleratio: 1 } },
            { staticPlot: true });
        const fl = div._fullLayout;
        const formula = equalAspectRanges(c.x, c.y, fl.xaxis._length, fl.yaxis._length);
        out.push({ drawn: [fl.xaxis.range, fl.yaxis.range], formula: [formula.x, formula.y], lengths: [fl.xaxis._length, fl.yaxis._length] });
        Plotly.purge(div);
        div.remove();
    }
    return out;
}"""


def test_the_equal_aspect_formula_is_what_plotly_draws(server):
    root, store = server
    cases = [{"x": [0, 10], "y": [0, 10], "w": 600, "h": 400}, {"x": [0, 10], "y": [0, 2], "w": 300, "h": 500},
             {"x": [-3, 1.5], "y": [-2, 1.5], "w": 1000, "h": 700}, {"x": [10, 0], "y": [0, 10], "w": 600, "h": 400},
             {"x": [0, 10], "y": [10, 0], "w": 250, "h": 800}, {"x": [5, -5], "y": [3, -3], "w": 120, "h": 120}]
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(f"{root}/?dataset_path={store}")
            until(page, "() => typeof Plotly !== 'undefined'", None, timeout=60)
            got = page.evaluate(PLOTLY_W1, cases)
        finally:
            browser.close()
    for case, one in zip(cases, got):
        for drawn, formula in zip(one["drawn"], one["formula"]):
            assert drawn == pytest.approx(formula, rel=1e-6, abs=1e-9), (case, one)
