"""The Plot Options text colour reaches every text a plot draws, not only the legend (0.8.2).

The Count Plot's builders colour an axis with the axis colour, which Plotly also uses for the axis title and tick labels,
and its colour bars were made without the colour set: only the legend (layout font) followed.

The colour set in Plot Options (Text, Text color) is read from the panel's config (`look.textColor`) and must colour
the axis titles, tick labels, legend, colour-bar, annotations and titles of the Cell Count Plot (every 2D mode) and the
Cell-Gene Plot, on screen and in the export. With no colour set the theme's colour stays, and a theme switch follows.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import test_cell_gene_panel as cg  # noqa: E402
from annzarro.tests.browser import test_cell_group_plots as gp  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served = cc.served
page = cc.page
CC, S = cc.CC, cc.S
P, TP = cg.P, cg.TP
RED = "#ff0000"
RED_CSS = "rgb(255, 0, 0)"
DEPTH = {"source": {"type": "obs", "key": "depth"}}
SCORE = {"source": {"type": "obs", "key": "score"}}
SETS = [{"source": {"type": "obs", "key": "cell_type"}, "member": {"levels": ["c:T cell", "c:NK cell"]}},
        {"source": {"type": "obs", "key": "pseudotime"}, "member": {"op": ">", "value": 0.5}}]

# the text of a drawn plot, by the part it belongs to: the colour each part is painted with
TEXTS = """(sel) => {
  const root = document.querySelector(sel);
  const parts = { axisTitles: '.xtitle, .ytitle, .x2title, .y2title', ticks: '.xtick text, .ytick text', legend: '.legendtext',
                  title: '.gtitle', annotations: '.annotation-text', colourBar: '.cbtitle text, .cbaxis text' };
  const out = {};
  for (const [k, q] of Object.entries(parts)) {
    const els = [...root.querySelectorAll(q)].filter((e) => (e.textContent || '').trim() !== '');
    out[k] = els.length ? [...new Set(els.map((e) => getComputedStyle(e).fill))] : null;
  }
  return out;
}"""


def _texts(page, tile_plot):
    return page.evaluate(TEXTS, tile_plot)


def _only(found, part):
    assert found[part] is not None, f"{part}: nothing drawn, {found}"
    return found[part]


COUNT = [
    ("bar", dict(mode="bar", x=cc.CONDITION, split=cc.CELL_TYPE), ["axisTitles", "ticks", "legend"]),
    ("histogram", dict(mode="histogram", x=DEPTH), ["axisTitles", "ticks"]),
    ("hist2d", dict(mode="hist2d", x=DEPTH, y=SCORE), ["axisTitles", "ticks", "colourBar"]),
    ("density", dict(mode="density", x=DEPTH), ["axisTitles", "ticks"]),
    ("density2d", dict(mode="density2d", x=DEPTH, y=SCORE), ["axisTitles", "ticks", "colourBar"]),
    ("pie", dict(mode="pie", x=cc.CELL_TYPE), ["legend"]),
    ("venn", dict(mode="venn", sets=SETS), ["annotations"]),
    ("upset", dict(mode="upset", sets=SETS), ["axisTitles", "ticks"]),
    ("hist2d-3d", dict(mode="hist2d", x=DEPTH, y=SCORE, view="3d"), ["colourBar", "annotations"]),
]
THEME_BUTTON = '#theme-toggle button[data-theme-mode="{}"]'


@pytest.mark.parametrize("mode, config, parts", COUNT, ids=[c[0] for c in COUNT])
def test_the_count_plot_text_colour_reaches_every_text(page, served, mode, config, parts):
    cc._open(page, served, {CC: cc._count(look={"textColor": RED}, **config)})
    cc._drawn(page, config["mode"])
    found = _texts(page, f"{S} .ccnt-plot")
    for part in parts:
        assert _only(found, part) == [RED_CSS], (mode, part, found)


def test_the_count_plot_title_follows_the_text_colour(page, served):
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CONDITION, look={"textColor": RED}, titles={"plot": "Counts"})})
    cc._drawn(page, "bar")
    assert _only(_texts(page, f"{S} .ccnt-plot"), "title") == [RED_CSS]


def test_a_3d_count_plot_colours_its_scene_axes_with_the_text_colour(page, served):
    cc._open(page, served, {CC: cc._count(mode="hist2d", x=DEPTH, y=SCORE, view="3d", look={"textColor": RED})})
    cc._drawn(page, "hist2d", "c.view === '3d'")
    fonts = page.evaluate("""(sel) => { const s = document.querySelector(sel)._fullLayout.scene;
        return ['xaxis', 'yaxis', 'zaxis'].map((a) => [s[a].title.font.color, s[a].color]); }""", f"{S} .ccnt-plot")
    assert fonts == [[RED, RED]] * 3, fonts


def test_the_count_plot_without_a_text_colour_follows_the_theme(page, served):
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CONDITION, split=cc.CELL_TYPE)})
    cc._drawn(page, "bar")
    light = _texts(page, f"{S} .ccnt-plot")
    assert [_only(light, p) for p in ("axisTitles", "ticks", "legend")] == [["rgb(0, 0, 0)"]] * 3, light
    page.click(THEME_BUTTON.format("dark"))
    page.wait_for_function("(sel) => { const e = document.querySelector(sel + ' .legendtext'); return !!e && getComputedStyle(e).fill === 'rgb(255, 255, 255)'; }",
                           arg=f"{S} .ccnt-plot")
    dark = _texts(page, f"{S} .ccnt-plot")
    assert [_only(dark, p) for p in ("axisTitles", "ticks", "legend")] == [["rgb(255, 255, 255)"]] * 3, dark


def test_the_svg_export_of_a_count_plot_carries_the_text_colour(page, served):
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CONDITION, split=cc.CELL_TYPE, look={"textColor": RED})})
    cc._drawn(page, "bar")
    page.click(f"{S} .ccnt-options-btn")
    page.wait_for_selector("[data-popover='plot-options']")
    with page.expect_download(timeout=30000) as dl:
        page.click("[data-popover='plot-options'] .az-pop-export-btn[data-format='svg']")
    with open(dl.value.path(), encoding="utf-8") as fh:
        svg = fh.read()
    import re
    texts = re.findall(r"<text[^>]*>([^<]*)</text>", svg)
    assert "condition" in texts, texts
    title = re.search(r"<text[^>]*>condition</text>", svg).group(0)
    assert re.search(r"fill: ?(rgb\(255, 0, 0\)|#ff0000)", title), title


def _cg(page, served, **fields):
    page.goto(cg._url(served, [P, cg.S1], {
        P: cg._plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": cg.S1, "rows": "genes"}], **fields),
        cg.S1: cg._sig(cg.S1, "Markers", cg.GENES[:4])}))
    until(page, "(id) => { const e = document.querySelector(`.tile[data-tile-id='${id}'] .cgene-panel`); return e && e.dataset.state === 'ready'; }",
          P, timeout=60)


@pytest.mark.parametrize("extra", [{}, {"mode": "heatmap"}, {"view": "3d"}], ids=["dots", "heatmap", "3d"])
def test_the_cell_gene_plot_text_colour_reaches_every_text(page, served, extra):
    _cg(page, served, look={"textColor": RED}, **extra)
    found = _texts(page, f"{TP} .cgene-plot")
    for part in ("annotations", "colourBar") + (() if extra.get("view") == "3d" else ("ticks",)):
        assert _only(found, part) == [RED_CSS], (part, found)


def test_the_cell_plot_text_colour_reaches_every_text(page, served):
    cfg = gp._plot(textColor=RED, color={"type": "obs", "key": "cell_type", "column": ""})
    page.goto(gp._url(served, [gp.P], {gp.P: cfg}))
    tile = f".tile[data-tile-id='{gp.P}'] .js-plotly-plot"
    page.wait_for_selector(f"{tile} .legendtext", timeout=60000)
    found = _texts(page, tile)
    for part in ("axisTitles", "ticks", "legend"):
        assert _only(found, part) == [RED_CSS], (part, found)
