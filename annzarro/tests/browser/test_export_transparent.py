"""Image export backgrounds in a real browser (design-next/transparent-export.md): an opaque export is opaque, and, with the option on, a
transparent one has alpha 0 where nothing is drawn.

The pixels are read in the page: the image is decoded onto a 2D canvas and `getImageData` reads it. The page is the server-less one
of test_count_plot_draw.py (the app's modules and its bundled Plotly).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, str(data / "fixture_small.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    root, store = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 900, "height": 700})
            problems = []
            page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
            page.goto(root + "/?dataset_path=" + urllib.parse.quote(store, safe="/"))
            page.wait_for_function("() => typeof Plotly !== 'undefined'")
            yield page
            assert not problems, problems
        finally:
            browser.close()


#: In the page: `px(url)` decodes an image (data URL or SVG text) and returns its four corner pixels and the pixel at (x, y) as RGBA.
HELPERS = """
const px = async (image, at) => {
  const url = String(image).startsWith('data:') ? image : 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(image);
  const img = new Image();
  await new Promise((ok, no) => { img.onload = ok; img.onerror = () => no(new Error('image did not decode')); img.src = url; });
  const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight;
  const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0);
  const at4 = (x, y) => Array.from(g.getImageData(x, y, 1, 1).data);
  const w = c.width, h = c.height;
  return { w, h, corners: [at4(0, 0), at4(w - 1, 0), at4(0, h - 1), at4(w - 1, h - 1)], at: at ? at(w, h).map(([x, y]) => at4(x, y)) : [] };
};
"""

# A default-look Count Plot bar chart as the Count Plot panel draws it: its own layout, whose paper is transparent
COUNT_BAR = HELPERS + """
async ([format]) => {
  const M = await import('/static/js/utils/count-plot-model.js');
  const D = await import('/static/js/panels/cell-count/draw.js');
  const X = await import('/static/js/utils/plot-export.js');
  const T = await import('/static/js/utils/plot-theme.js');
  const norm = (c) => M.normalizeCountPlot({version: 1, ...c}).config;
  const obs = (key) => ({source: {type: 'obs', key}});
  const reply = {n_shown: 18, n_counted: 18, axes: [{levels: ['c:a', 'c:b'], n_outside: [0, 0]}, {levels: ['c:p', 'c:q'], n_outside: [0, 0]}]};
  const config = norm({mode: 'bar', x: obs('k'), split: obs('s')});
  const table = M.countTable(config, M.readGrid({reply, counts: [3, 4, 5, 6], measures: null}), [{input: 'x'}, {input: 'split'}]);
  const words = {count: 'Cell count', fill: 'Fill', hoverCount: 'Cells', hoverShare: 'Share', share: () => 'Share', measure: () => 'Measure', topLevel: () => 'Top level'};
  const fig = D.countFigure(config, table, {options: {labels: 'count', fade: true}, words, inputNames: {x: 'kind', y: 'row', split: 'row', factor: 'f'},
    palette: ['#1b9e77', '#d95f02'], theme: T.PLOT_PALETTES.light});
  const div = document.createElement('div');
  div.style.width = '600px'; div.style.height = '400px';
  document.body.appendChild(div);
  await Plotly.newPlot(div, fig.data, fig.layout);
  const image = await X.exportImageData(div, 'full', {format, width: 600, height: 400, scale: 1});
  const out = {paper: div.layout.paper_bgcolor, ...(await px(image))};
  Plotly.purge(div); div.remove();
  return out;
}"""


def _count_bar(page, fmt):
    helpers, body = COUNT_BAR.split("\nasync ([format]) =>", 1)
    return page.evaluate("async ([format]) => {" + helpers + "\nconst run = async ([format]) =>" + body + "\nreturn run([format]); }", [fmt])


def test_slice0_a_default_count_plot_exports_an_opaque_paper_in_png(page):
    got = _count_bar(page, "png")
    assert got["paper"].replace(" ", "") == "rgba(0,0,0,0)", "the Count Plot's own paper is transparent: the export must not inherit that"
    assert [c[3] for c in got["corners"]] == [255, 255, 255, 255], got["corners"]


def test_slice0_a_default_count_plot_exports_a_jpeg_without_black_margins(page):
    got = _count_bar(page, "jpeg")
    for corner in got["corners"]:
        assert sum(corner[:3]) > 3 * 200, f"a black margin: {corner}"


# ------------------------------------------------------------------------------------------------- S1: the core, on plain figures

#: One big red marker at the centre of a 400 x 300 plot, drawn by the trace type asked (scatter: SVG, scattergl: WebGL, bar: SVG).
FIGURE = HELPERS + """
const figure = (kind) => {
  const layout = { paper_bgcolor: '#1e1e1e', plot_bgcolor: '#2a2a2a', margin: { l: 0, r: 0, t: 0, b: 0 }, xaxis: { range: [0, 2], visible: false }, yaxis: { range: [0, 2], visible: false },
    showlegend: true, legend: { x: 0.02, y: 0.98 } };
  if (kind === 'bar') return { data: [{ type: 'bar', x: [1], y: [2], width: 1.2, marker: { color: 'rgb(255,0,0)' }, name: 'b' }], layout };
  return { data: [{ type: kind, mode: 'markers', x: [1], y: [1], marker: { size: 120, color: 'rgb(255,0,0)', opacity: 1 }, name: 'm' }], layout };
};
const run = async ({ kind, format, how, transparent, size = [400, 300] }) => {
  const X = await import('/static/js/utils/plot-export.js');
  const fig = figure(kind);
  const div = document.createElement('div');
  div.style.width = size[0] + 'px'; div.style.height = size[1] + 'px';
  document.body.appendChild(div);
  await Plotly.newPlot(div, fig.data, fig.layout);
  const before = JSON.stringify(div.layout);
  const image = await X.exportImageData(div, how, { format, width: size[0], height: size[1], scale: 1, transparent });
  const same = JSON.stringify(div.layout) === before;
  const out = { same, text: format === 'svg' ? String(image) : '' };
  if (format !== 'svg') Object.assign(out, await px(image, (w, h) => [[Math.floor(w / 2), Math.floor(h / 2)]]));
  Plotly.purge(div); div.remove();
  return out;
};
"""


def _figure(page, **opts):
    opts.setdefault("how", "full")
    opts.setdefault("format", "png")
    opts.setdefault("transparent", True)
    return page.evaluate("async (o) => {" + FIGURE + "\nreturn run(o); }", opts)


@pytest.mark.parametrize("kind", ["scatter", "scattergl", "bar"])
@pytest.mark.parametrize("how, format", [("full", "png"), ("full", "webp"), ("shown", "png")], ids=["full-png", "full-webp", "shown-png"])
def test_transparent_corners_have_alpha_zero_and_the_mark_is_opaque(page, kind, how, format):
    got = _figure(page, kind=kind, format=format, how=how)
    assert [c[3] for c in got["corners"]] == [0, 0, 0, 0], got["corners"]
    assert got["at"][0][3] == 255 and got["at"][0][0] > 240, got["at"]
    assert got["same"], "the live plot's layout is untouched"


@pytest.mark.parametrize("kind", ["scatter", "scattergl", "bar"])
def test_without_the_option_the_background_is_opaque_as_drawn(page, kind):
    got = _figure(page, kind=kind, transparent=False)
    assert [c[3] for c in got["corners"]] == [255, 255, 255, 255]
    assert got["corners"][0][:3] == [42, 42, 42], "the plot area's colour: the margins are 0"


@pytest.mark.parametrize("how", ["full", "shown"])
def test_a_transparent_svg_has_no_background_rect(page, how):
    got = _figure(page, kind="scatter", format="svg", how=how)
    svg = got["text"]
    assert "<svg" in svg
    check = page.evaluate("""(text) => {
      const root = new DOMParser().parseFromString(text, 'image/svg+xml').documentElement;
      const bad = [...root.querySelectorAll('rect')].filter((r) => (r.parentNode === root || r.classList.contains('bg')));
      return { rects: bad.map((r) => [r.getAttribute('class'), r.getAttribute('fill'), r.getAttribute('fill-opacity'), r.getAttribute('style')]), first: root.firstElementChild && root.firstElementChild.tagName };
    }""", svg)
    assert check["rects"] == [], check
    opaque = _figure(page, kind="scatter", format="svg", how=how, transparent=False)["text"]
    assert opaque.count("<rect") > svg.count("<rect"), "the opaque SVG keeps its background rects"


def test_jpeg_ignores_the_option_and_is_never_black(page):
    got = _figure(page, kind="scatter", format="jpeg")
    for corner in got["corners"]:
        assert corner[3] == 255 and sum(corner[:3]) > 3 * 20, corner      # the plot area's colour (#2a2a2a), not black


def test_strip_background_rects_keeps_an_opaque_svg_byte_for_byte_and_drops_transparent_ones(page):
    got = page.evaluate("""async () => {
      const B = await import('/static/js/utils/export-background.js');
      const wrap = (rects) => '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">' + rects + '<g class="plot"><rect class="bg" x="1" y="1" width="5" height="5" fill="#fff"/></g></svg>';
      const opaque = wrap('<rect x="0" y="0" width="10" height="10" fill="#1e1e1e"/>');
      const clear = wrap('<rect x="0" y="0" width="10" height="10" fill="#000" fill-opacity="0"/><g><rect class="bg" fill="#fff" fill-opacity="0" width="3" height="3"/></g>');
      return { same: B.stripBackgroundRects(opaque) === opaque, text: B.stripBackgroundRects(clear), junk: B.stripBackgroundRects('not svg') };
    }""")
    assert got["same"] and got["junk"] == "not svg"
    assert got["text"].count("<rect") == 1 and 'fill="#fff"' in got["text"]
