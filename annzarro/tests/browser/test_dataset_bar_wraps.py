"""The dataset bar never overflows or hides anything: when it does not fit, it breaks onto a second line.

A dataset with a cell subset and its part stepper (the widest the bar gets) is opened at several
window widths. At each: every visible item of the bar is whole inside the bar and the window (nothing
clipped, no sideways scroll), the dataset button with its back, refresh and info buttons stays on one
line, a wide window has the one-line bar it always had, a narrow one has two lines, and the tile
container starts below the bar and ends inside the window.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import pytest

from annzarro.tests.browser.test_memory_guard import STORE, _serve  # noqa: E402

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory, "ui:\n  defaults:\n    three_d_max_points: 100000\n")
    yield root
    proc.terminate()
    proc.wait(10)


def _link(root):
    plot = {"id": "cell-plot-K",
            "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "color": {"type": "obs", "key": "cell_type", "column": ""}}
    view = {"v": 1, "subset": {"n": 50, "seed": 1, "part": 0},
            "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-K", "controlsVisible": True}],
                       "controlState": {"cell-plot-K": True}, "panelConfigs": {"cell-plot-K": plot}}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={payload}"


MEASURE = """() => {
  const box = (e) => { const b = e.getBoundingClientRect(); return {l: b.left, r: b.right, t: b.top, b: b.bottom}; };
  const bar = document.querySelector('.dataset-bar');
  const shown = (e) => e.offsetParent !== null || getComputedStyle(e).position === 'fixed';
  const bb = box(bar);
  const items = [];
  for (const e of bar.querySelectorAll('*')) {
    if (!shown(e) || e.closest('.visually-hidden')) continue;
    const b = box(e);
    if (b.r - b.l < 1 || b.b - b.t < 1) continue;
    items.push({id: e.id || e.className, ...b});
  }
  const own = ['dataset-button', 'dataset-back', 'refresh-dataset', 'dataset-info'].map(i => document.getElementById(i)).filter(shown);
  const group = box(own[0]);
  const grp = document.querySelector('.dataset-group');
  const gbox = grp ? box(grp) : null;
  const lastRight = Math.max(...own.map(e => box(e).r));
  const tops = own.map(e => Math.round(box(e).t));
  const tiles = document.getElementById('tile-container');
  return {gbox, lastRight, bar: bb, items, group, groupOneLine: Math.max(...tops) - Math.min(...tops) <= 1,
          barScrollW: bar.scrollWidth, barClientW: bar.clientWidth,
          stats: box(document.getElementById('dataset-stats')),
          tiles: box(tiles), win: {w: window.innerWidth, h: window.innerHeight},
          sideways: document.documentElement.scrollWidth > window.innerWidth,
          facts: [...bar.querySelectorAll('.dataset-fact, #load-progress, #theme-toggle')].filter(shown).map(box),
          barHeight: bb.b - bb.t};
}"""


def _settled(page):
    try:
        page.wait_for_function("() => document.getElementById('cell-count').textContent.trim() !== '-' "
                               "&& document.querySelector('.js-plotly-plot')", timeout=30000)
    except playwright.TimeoutError:
        pytest.fail("the dataset did not open: " + page.evaluate(
            "() => JSON.stringify([document.getElementById('cell-count').textContent, document.title, "
            "document.getElementById('dataset-button-name').textContent, document.body.innerText.slice(0, 400)])"))


def test_the_bar_breaks_into_two_lines_instead_of_hiding_things(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_context(viewport={"width": 1600, "height": 900}).new_page()
            page.goto(_link(server))
            _settled(page)
            # the worst case for width: every optional item shown (the subset badge with its part stepper, the
            # info button, the format, a load message), whatever the data and the state of the load
            page.evaluate("""() => { for (const id of ['subset-button', 'subset-parts', 'dataset-info', 'dataset-back', 'dataset-format-fact', 'load-progress'])
                document.getElementById(id).hidden = false;
                document.getElementById('load-progress').textContent = 'Loading the panel set and its plots';
                document.getElementById('dataset-format').textContent = 'AnnZarro Zarr v3'; }""")
            lines = {}
            for width in (1600, 1400, 1000, 800, 700, 500, 360):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_function("(w) => window.innerWidth === w", arg=width)
                page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
                m = page.evaluate(MEASURE)
                bar, win = m["bar"], m["win"]
                for it in m["items"]:
                    assert it["l"] >= bar["l"] - 1 and it["r"] <= bar["r"] + 1, f"{width}: clipped sideways {it} in {bar}"
                    assert it["t"] >= bar["t"] - 1 and it["b"] <= bar["b"] + 1, f"{width}: outside the bar {it} in {bar}"
                    assert it["l"] >= -1 and it["r"] <= win["w"] + 1, f"{width}: outside the window {it}"
                assert m["barScrollW"] <= m["barClientW"], f"{width}: the bar scrolls sideways"
                assert not m["sideways"], f"{width}: the page scrolls sideways"
                for f in m["facts"]:
                    if f["t"] < m["group"]["b"] and f["b"] > m["group"]["t"]:   # on the group's line
                        assert f["l"] >= m["lastRight"] - 1, f"{width}: a fact overlaps the dataset buttons {f} {m['lastRight']} {m['gbox']}"
                assert m["groupOneLine"], f"{width}: the dataset button and its companions split"
                assert m["group"]["t"] - bar["t"] < 2, f"{width}: the dataset button is not on the first line"
                lines[width] = 2 if m["barHeight"] > 40 else 1
                assert m["tiles"]["t"] >= m["stats"]["b"] - 1, f"{width}: the tiles start under the bar"
                assert m["tiles"]["b"] <= win["h"] + 1, f"{width}: the tiles end inside the window"
            assert lines[1600] == 1, lines
            assert lines[500] == 2 and lines[360] == 2, lines
            assert lines[700] == 2 and lines[800] in (1, 2), lines
            # wide: the bar is as tall as it always was (a 26 px button and 2 px padding each side)
            page.set_viewport_size({"width": 1600, "height": 900})
            page.wait_for_function("() => document.getElementById('dataset-stats').getBoundingClientRect().height < 40")
            h = page.evaluate("() => document.getElementById('dataset-stats').getBoundingClientRect().height")
            assert 30 <= h <= 34, h
        finally:
            browser.close()
