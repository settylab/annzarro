"""The Count Plot's bottom edge and top-left corner, and its empty 2D-histogram tiles:

- the coverage banner renders as the Cell Plot's does (same computed style) and sits flush with the bottom of the panel,
  with nothing under it;
- what the plot is doing while it recounts ("Counting N cells…") is the loading display along the top of the plot, over
  the old drawing, which is faded and blurred under it, and it is gone when the plot is ready;
- an empty 2D-histogram tile is a real 0 for a count, with a hover that says so.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import test_cell_group_plots as gp  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served = cc.served
page = cc.page
CC, S, P = cc.CC, cc.S, gp.P
PT = f'.tile[data-tile-id="{P}"]'
DEPTH = {"source": {"type": "obs", "key": "depth"}}
SCORE = {"source": {"type": "obs", "key": "score"}}
RANGED = dict(mode="histogram", x={"source": {"type": "obs", "key": "depth"}, "binning": {"method": "equal_width", "range": [1, None]}})

BANNER = """(t) => { const tile = document.querySelector(t);
    const b = tile.querySelector('.plot-status');
    const cs = getComputedStyle(b);
    const body = tile.querySelector('.tile-content').getBoundingClientRect();
    const r = b.getBoundingClientRect();
    return { style: { className: b.className.replace(/plot-status--\\w+/, ''), fontSize: cs.fontSize, fontFamily: cs.fontFamily, padding: cs.padding,
        backgroundColor: cs.backgroundColor, borderTop: cs.borderTopWidth + ' ' + cs.borderTopColor, borderLeft: cs.borderLeftWidth,
        height: Math.round(r.height), color: cs.color }, gap: Math.round(body.bottom - r.bottom) }; }"""


def test_the_banner_renders_as_the_cell_plots_and_sits_flush_with_the_panel_bottom(page, served):
    # both complete, so both banners are in the same state (a banner with gaps is drawn in its warning colours)
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CELL_TYPE), P: gp._plot()}, open_ids=(CC, P))
    cc._drawn(page, "bar")
    page.wait_for_selector(f"{PT} .plot-status")
    page.wait_for_selector(f"{S} .plot-status")
    folder = os.environ.get("ANNZARRO_BANNER_SHOTS")
    if folder:
        for name, tile in (("count", S), ("cell", PT)):
            box = page.locator(f"{tile} .tile-content").bounding_box()
            page.screenshot(path=os.path.join(folder, f"{name}.png"),
                            clip={"x": box["x"], "y": box["y"] + box["height"] - 90, "width": min(box["width"], 700), "height": 100})
    cell, count = page.evaluate(BANNER, PT), page.evaluate(BANNER, S)
    assert count["style"] == cell["style"], (count["style"], cell["style"])
    assert cell["gap"] == 0, cell
    assert count["gap"] == 0, "nothing sits between the banner and the bottom of the panel: %s" % count
    assert page.query_selector(f"{S} .ccnt-strip") is None
    # and with something to say the banner is still flush at the bottom
    cc._open(page, served, {CC: cc._count(**RANGED)})
    cc._drawn(page, "histogram")
    assert page.evaluate(BANNER, S)["gap"] == 0


GEOM = """(s) => { const plot = document.querySelector(s + ' .ccnt-plot'); const w = plot.querySelector(':scope > .az-wait');
    if (!w || !w.getClientRects().length) return { work: null };
    const r = w.getBoundingClientRect(), p = plot.getBoundingClientRect();
    const old = getComputedStyle(plot.querySelector(':scope > :not(.az-wait)'));
    return { work: { l: r.left - p.left, t: r.top - p.top, r: p.right - r.right, text: w.querySelector('.az-wait__text').textContent },
             wait: plot.dataset.wait, old: [old.opacity, old.filter] }; }"""


def test_what_the_plot_is_doing_is_the_loading_line_along_its_top_over_a_faded_drawing(page, served):
    held = []
    slow = {"on": False}

    def route(r):
        body = r.request.post_data or ""
        if slow["on"] and "estimate_only" not in body:
            held.append(r)
        else:
            r.continue_()
    page.route("**/data/cell_groups*", route)
    cc._open(page, served, {CC: cc._count(mode="histogram", x=DEPTH)})
    cc._drawn(page, "histogram")
    assert page.evaluate(GEOM, S)["work"] is None, "nothing is shown while the plot is ready"
    slow["on"] = True
    page.evaluate(f"""() => window.PanelManager.getPanel('{CC}').updateConfig({{ x: {{ source: {{ type: 'obs', key: 'depth' }}, binning: {{ method: 'equal_width', bins: 20 }} }} }})""")
    until(page, "(s) => { const w = document.querySelector(s + ' .ccnt-plot > .az-wait'); return !!w && /Counting/.test(w.textContent); }", S)
    until(page, "(s) => getComputedStyle(document.querySelector(s + ' .ccnt-plot > :not(.az-wait)')).opacity === '0.18'", S)
    g = page.evaluate(GEOM, S)
    assert g["wait"] == "over" and g["old"] == ["0.18", "blur(4px)"], g
    assert g["work"]["t"] == 0 and g["work"]["l"] == 0 and g["work"]["r"] == 0, "along the top of the plot, over its full width: %s" % g
    slow["on"] = False
    for r in held:
        r.continue_()
    cc._drawn(page, "histogram", "c.x.binning && c.x.binning.bins === 20")
    until(page, "(s) => !document.querySelector(s + ' .ccnt-plot > .az-wait')", S)


def test_an_empty_tile_of_a_2d_histogram_is_a_zero_and_its_hover_says_so(page, served):
    cc._open(page, served, {CC: cc._count(mode="hist2d", x=DEPTH, y=SCORE)})
    cc._drawn(page, "hist2d")
    got = page.evaluate("""(s) => { const t = document.querySelector(s + ' .ccnt-plot').data[0];
        const full = document.querySelector(s + ' .ccnt-plot')._fullData[0];
        let at = null;
        t.z.forEach((row, j) => row.forEach((v, i) => { if (v === 0 && !at) at = [j, i]; }));
        return { nulls: t.z.flat().filter(v => v === null).length, zeros: t.z.flat().filter(v => v === 0).length,
                 hover: at ? t.hovertext[at[0]][at[1]] : null, zmin: full.zmin }; }""", S)
    assert got["nulls"] == 0 and got["zeros"] > 0, got
    assert "Cells: 0" in got["hover"], got
    assert got["zmin"] == 0, "the auto range starts at the real minimum, 0"
