"""A long legend is whole in an exported image; the legend title's size and gap.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.

Export. A column of 64 entries (the clone column of the many-categories fixture) is taller than the plot, so
Plotly shows part of it in a box that scrolls. Both exports (FULL, AS SHOWN) in SVG and PNG must hold every
entry, at every legend position, and the image must be tall enough for the legend.

Title. Size and gap are Plot options, saved in the panel, the link and the layout.
"""
import base64
import json
import re

import pytest

from annzarro.tests.browser import test_many_categories as M
from annzarro.tests.browser.test_legend_columns import _still
from annzarro.tests.browser.test_many_categories import server  # noqa: F401  (the fixture)
from annzarro.tests.browser.test_plot_options import page  # noqa: F401  (the fixture)
from annzarro.tests.ui_helpers import expect_late_errors

TILE = '.tile[data-tile-id="cell-plot-M"] .js-plotly-plot'


def _go(page, root, store, **extra):
    link = M._link(root, store, colour="clone")
    head, enc = link.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["layout"]["panelConfigs"]["cell-plot-M"].update(extra)
    page.goto("about:blank")        # a link that differs only in its hash would not load afresh
    page.goto(head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("="))
    page.wait_for_function("() => document.querySelectorAll('%s .legend g.traces').length >= 20" % TILE, timeout=60000)
    _still(page)
    expect_late_errors(page, 1.5)


EXPORT = """async ([how, format]) => {
  const { exportImageData } = await import('/static/js/utils/plot-export.js');
  const gd = document.querySelector('%s');
  const names = gd.data.filter(t => t.meta === 'az-legend' && t.showlegend !== false).map(t => t.name);
  const image = await exportImageData(gd, how, { format, width: 700, height: 400, scale: 1 });
  let svg = image, png = null;
  if (format === 'png') {
    const img = new Image(); img.src = image; await img.decode();
    png = { w: img.naturalWidth, h: img.naturalHeight };
    svg = null;
  }
  const out = { names, png, clipped: gd._fullLayout.legend._height > gd._fullLayout.legend._effHeight + 1 };
  if (svg) {
    const doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
    const root = doc.documentElement, box = doc.querySelector('g.legend');
    out.text = [...doc.querySelectorAll('g.legend .legendtext')].map(n => n.textContent);
    out.height = parseFloat(root.getAttribute('height'));
    out.clip = !!(box && box.querySelector('.scrollbox[clip-path]'));
    const m = /translate\\(([-\\d.]+)[ ,]+([-\\d.]+)\\)/.exec(box.getAttribute('transform'));
    out.legendBottom = parseFloat(m[2]) + parseFloat(box.querySelector('rect.bg').getAttribute('height'));
  }
  return out;
}""" % TILE


@pytest.mark.parametrize("how", ["full", "shown"])
@pytest.mark.parametrize("position", ["right", "left", "top", "bottom"])
def test_the_exported_svg_holds_every_legend_entry(page, server, position, how):
    root, store = server
    _go(page, root, store, legendPosition=position)
    r = page.evaluate(EXPORT, [how, "svg"])
    if position in ("right", "left"):
        assert r["clipped"], "the fixture's legend is taller than the plot, or the test shows nothing"
    assert len(r["names"]) == 64 and r["text"] == r["names"], (len(r["text"]), len(r["names"]))
    if position in ("right", "left"):
        assert not r["clip"]
    assert r["legendBottom"] <= r["height"], r


@pytest.mark.parametrize("how", ["full", "shown"])
@pytest.mark.parametrize("position", ["right", "top"])
def test_the_exported_png_is_as_tall_as_the_legend(page, server, position, how):
    root, store = server
    _go(page, root, store, legendPosition=position)
    svg = page.evaluate(EXPORT, [how, "svg"])
    png = page.evaluate(EXPORT, [how, "png"])["png"]
    assert abs(png["h"] - svg["height"] * (2 if how == "shown" else 1)) <= 2 and png["h"] >= svg["legendBottom"], (png, svg)


# the boxes of the legends, the plot area and the white behind all, in the image's own coordinates
PLACES = """async ([how, columns, scale]) => {
  const { exportImageData } = await import('/static/js/utils/plot-export.js');
  const svg = await exportImageData(document.querySelector('%s'), how, { format: 'svg', width: 700, height: 400, scale });
  const host = document.createElement('div'); host.innerHTML = svg; document.body.append(host);
  try {
    const root = host.querySelector('svg'), at = root.getBoundingClientRect();
    const box = (el) => { const b = el.getBoundingClientRect(); return [b.left - at.left, b.top - at.top, b.right - at.left, b.bottom - at.top].map(Math.round); };
    const area = () => {          // the plot area is the clip of what is drawn in it
      const clip = [...root.querySelectorAll('clipPath')].find((c) => /plot$/.test(c.id)), size = clip.querySelector('rect');
      const m = [...root.querySelectorAll('[clip-path]')].find((e) => e.getAttribute('clip-path').includes(clip.id)).getCTM();
      return [m.e, m.f, m.e + m.a * parseFloat(size.getAttribute('width')), m.f + m.d * parseFloat(size.getAttribute('height'))].map(Math.round);
    };
    const ids = Array.from({ length: columns }, (_, i) => 'legend' + (i ? i + 1 : ''));
    return { image: [Math.round(at.width), Math.round(at.height)], back: box(root.querySelector(':scope > rect')), plot: area(),
             legends: ids.map((id) => box(root.querySelector(`g.${id} rect.bg`))) };
  } finally { host.remove(); }
}""" % TILE


@pytest.mark.parametrize("how, scale", [("full", 1), ("full", 2), ("shown", 1)])
@pytest.mark.parametrize("position, columns", [("top", 1), ("top", 2), ("bottom", 1), ("right", 1), ("left", 1)])
def test_a_long_legend_lies_beside_the_plot_and_never_over_it(page, server, position, columns, how, scale):
    root, store = server
    _go(page, root, store, legendPosition=position, **({"legendColumns": columns} if columns > 1 else {}))
    r = page.evaluate(PLACES, [how, columns, scale])
    left, top, right, bottom = r["plot"]
    for box in r["legends"]:
        assert box[2] <= left + 1 or box[0] >= right - 1 or box[3] <= top + 1 or box[1] >= bottom - 1, ("the legend covers the plot", box, r)
        assert box[1] >= 0 and box[3] <= r["image"][1], ("all of the legend is in the image", box, r)
    assert r["back"] == [0, 0, *r["image"]], ("the background is as large as the image", r)


# how many pixels of each row are not white, of the PNG and of the SVG drawn at the same size
INK = """async (how) => {
  const { exportImageData } = await import('/static/js/utils/plot-export.js');
  const rows = async (format, size) => {
    const made = await exportImageData(document.querySelector('%s'), how, { format, width: 700, height: 400, scale: 1 });
    const img = new Image(); img.src = format === 'svg' ? 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(made) : made; await img.decode();
    const [w, h] = size || [img.naturalWidth, img.naturalHeight];
    const c = Object.assign(document.createElement('canvas'), { width: w, height: h }).getContext('2d');
    c.fillStyle = '#fff'; c.fillRect(0, 0, w, h); c.drawImage(img, 0, 0, w, h);
    const d = c.getImageData(0, 0, w, h).data, ink = new Array(h).fill(0);
    for (let i = 0; i < d.length; i += 4) if (Math.min(d[i], d[i + 1], d[i + 2]) < 200) ink[Math.floor(i / 4 / w)] += 1;
    return { size: [w, h], ink };
  };
  const svg = await rows('svg'), png = await rows('png', svg.size);
  return { svg: svg.ink, png: png.ink };
}""" % TILE


@pytest.mark.parametrize("how", ["full", "shown"])
@pytest.mark.parametrize("position", ["top", "right"])
def test_the_png_shows_what_the_svg_shows_row_by_row(page, server, position, how):
    root, store = server
    _go(page, root, store, legendPosition=position)
    r = page.evaluate(INK, how)
    total = sum(r["svg"])
    assert total > 2000 and sum(r["svg"][:len(r["svg"]) // 4]) > 0.05 * total, "there is something to compare, in the upper quarter too"
    bands = [[sum(ink[i:i + 20]) for i in range(0, len(ink), 20)] for ink in (r["svg"], r["png"])]
    assert sum(abs(a - b) for a, b in zip(*bands)) < 0.1 * total, bands


def test_a_legend_that_fits_exports_as_it_did(page, server):
    root, store = server
    _go(page, root, store)
    page.evaluate("async () => { const gd = document.querySelector('%s'); await Plotly.relayout(gd, { height: 3000 }); }" % TILE)
    r = page.evaluate(EXPORT, ["full", "svg"])
    # the export is 400 high; a legend that needed more would have grown it
    assert r["height"] >= 400


SIZES = """() => { const gd = document.querySelector('%s');
  const t = gd.querySelector('.legend .legendtitletext');
  const first = gd.querySelector('.legend g.traces').getBoundingClientRect();
  const lines = [...t.querySelectorAll('tspan.line')];     // the title's text is on the first line with something in it
  return { size: Math.max(...[t, ...t.querySelectorAll('tspan')].map(n => parseFloat(getComputedStyle(n).fontSize) || 0)), gap: first.top - (lines.find(n => /\\S/.test(n.textContent.replace(/\\u00a0/g, ''))) || t).getBoundingClientRect().bottom,
           layout: gd._fullLayout.legend.title.font.size }; }""" % TILE


def _set_gap(page, value):
    """Type a gap and wait until the title is redrawn with it and nothing moves."""
    text = "() => document.querySelector('%s').layout.legend.title.text" % TILE
    before = page.evaluate(text)
    page.fill("#legend-title-gap-cell-plot-M", value)
    page.press("#legend-title-gap-cell-plot-M", "Tab")
    page.wait_for_function("(before) => { const gd = document.querySelector('%s'); return !!gd && !!gd.layout && gd.layout.legend.title.text !== before; }" % TILE,
                           arg=before, timeout=15000)
    _still(page)


def test_title_size_and_gap(page, server):
    root, store = server
    _go(page, root, store)
    base = page.evaluate(SIZES)
    assert base["size"] == 14
    page.click("#aesthetics-menu-btn-cell-plot-M")
    page.click("details[data-panel='cell-plot-M'][data-section='legend'] summary")
    page.fill("#legend-title-size-cell-plot-M", "24")
    page.press("#legend-title-size-cell-plot-M", "Tab")
    page.wait_for_function("() => document.querySelector('%s')._fullLayout.legend.title.font.size === 24" % TILE, timeout=15000)
    _still(page)
    big = page.evaluate(SIZES)
    assert big["size"] == 24, big
    _set_gap(page, "30")
    gap30 = page.evaluate(SIZES)
    _set_gap(page, "0")
    gap0 = page.evaluate(SIZES)
    assert gap30["gap"] > gap0["gap"] + 15, (gap30, gap0)
    _set_gap(page, "30")
    # saved with the panel, and drawn again from the layout
    s = page.evaluate("() => window.PanelManager.saveLayout().panelConfigs['cell-plot-M']")
    assert (s["legendTitleSize"], s["legendTitleGap"]) == (24, 30), s
    link = page.evaluate("""() => { const l = window.PanelManager.saveLayout(); return btoa(JSON.stringify({ v: 1, subset: null, layout: l })); }""")
    enc = link.replace("+", "-").replace("/", "_").rstrip("=")
    page.goto("about:blank")
    page.goto(f"{root}/?dataset_path={store}#view={enc}")
    page.wait_for_function("() => document.querySelectorAll('%s .legend g.traces').length >= 20" % TILE, timeout=60000)
    _still(page)
    expect_late_errors(page, 1.5)
    again = page.evaluate(SIZES)
    assert again["size"] == 24 and abs(again["gap"] - gap30["gap"]) < 2, (again, gap30)
    # Reset puts the box and the look back
    page.click("#aesthetics-menu-btn-cell-plot-M")
    page.click("details[data-panel='cell-plot-M'][data-section='legend'] summary")
    page.click("#reset-section-legend-cell-plot-M")             # the Legend group's one Reset (the title size and gap were all that was set)
    page.wait_for_function("() => document.querySelector('%s')._fullLayout.legend.title.font.size === 14" % TILE, timeout=15000)
    _still(page)
    back = page.evaluate(SIZES)
    assert back["size"] == 14 and abs(back["gap"] - base["gap"]) < 2, (back, base)


@pytest.mark.parametrize("title_size", [None, 24])
def test_title_gap_is_pixels_and_linear(page, server, title_size):
    """The distance from the title's text to the first entry grows by the gap set, within 2 px, for every value."""
    root, store = server
    extra = {"legendTitleSize": title_size} if title_size else {}
    seen = {}
    for n in (0, 1, 5, 10, 20, 40, 80):
        _go(page, root, store, legendTitleGap=n, **extra)
        seen[n] = page.evaluate(SIZES)["gap"]
    for n, gap in seen.items():
        assert abs((gap - seen[0]) - n) <= 2, (n, seen)
    # unset is the blank line it always was: the same as a gap of one line
    _go(page, root, store, **extra)
    base = page.evaluate(SIZES)
    line = round(1.3 * (title_size or 14))
    assert abs((base["gap"] - seen[0]) - line) <= 2, (base, seen, line)
