"""A legend in columns is one Plotly legend per column, side by side; the legend title's gap is in real pixels.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.

Columns. The fixture's `lineage` column has 14 categories with 40-character labels. In 2 and 3 columns
the legends (`g.legend`, `g.legend2`, ...) are read from the DOM: side by side, in order, none over
another, none past the graph's edge, the title once above the first, every entry whole where the room
allows, cut with an ellipsis where it does not. Hide and isolate work from any column, an export of two
columns holds both whole, and one column is the legend it always was.

Title. At a gap of 0, 1 and 10 px the whole title lies inside its legend box, and the space between the
title and the first entry grows by the pixels asked.
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

import numpy as np
import pytest
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
import zarr

from annzarro.tests.browser.test_many_categories import DATA_DIR, N, _categorical, _free_port
from annzarro.tests.ui_helpers import expect_late_errors, wait_for_late_errors, wait_still
from annzarro.tests.zarr_compat import open_group

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

LINEAGES = 14
LABELS = [f"Haematopoietic lineage {i:02d} progenitor" for i in range(LINEAGES)]    # 40 characters
GENE_GROUPS = [f"Gene group {i:02d}" for i in range(LINEAGES)]
GENE_TILE = '.tile[data-tile-id="gene-plot-M"] .js-plotly-plot'
LONG_NAME = "a_colour_column_with_a_very_long_name_for_its_title"
TILE = '.tile[data-tile-id="cell-plot-M"] .js-plotly-plot'


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    data = tmp_path_factory.mktemp("data")
    store = str(data / "fixture_columns.zarr")
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    obs = open_group(os.path.join(store, "obs"), mode="a")
    _categorical(obs, "lineage", np.arange(N) % LINEAGES, LABELS)
    _categorical(obs, LONG_NAME, np.arange(N) % 3, ["a", "b", "c"])
    var = open_group(os.path.join(store, "var"), mode="a")          # 20 genes: a categorical column for a Gene Plot
    _categorical(var, "gene_group", np.arange(20) % LINEAGES, GENE_GROUPS)
    zarr.consolidate_metadata(store)
    (home / "c.yaml").write_text("ui: {}\n")
    exe = shutil.which("annzarro", path=os.path.dirname(sys.executable)) or shutil.which("annzarro")
    if not exe:
        (pytest.fail if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1" else pytest.skip)("annzarro console script not found")
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1")
    proc = subprocess.Popen([exe, "start", "--config", str(home / "c.yaml"), "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", str(data), "--no-browser", "--auth-disabled"],
                            env=env, cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for i in range(120):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            time.sleep(min(0.5, 0.1 * (i + 1)))
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page():
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _link(root, store, **extra):
    colour = extra.pop("colour", "lineage")
    cfg = {"id": "cell-plot-M", "title": "umap", "z": None,
           "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
           "color": {"type": "obs", "key": colour, "column": ""}, **extra}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-M", "controlsVisible": True}],
                               "controlState": {"cell-plot-M": True}, "panelConfigs": {"cell-plot-M": cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={store}#view={enc}"


def _open(page, server, columns=None, entries=LINEAGES, **extra):
    root, store = server
    if columns:
        extra["legendColumns"] = columns
    page.goto("about:blank")        # a link that differs only in its hash would not load afresh
    page.goto(_link(root, store, **extra))
    page.wait_for_function("(sel) => { const g = document.querySelector(sel); return !!g && !!g._fullLayout && g.querySelectorAll('g.legend g.traces, g.legend2 g.traces, g.legend3 g.traces').length >= %d; }" % entries,
                           arg=TILE, timeout=60000)
    if columns and columns > 1:
        _settled(page, columns)
    else:
        _still(page)
    expect_late_errors(page, 2.0 if columns and columns > 1 else 0.8)


SETTLED = """([sel, k]) => { const g = document.querySelector(sel); const fl = g._fullLayout;
    for (let i = 1; i <= k; i++) { const lg = fl[i === 1 ? 'legend' : 'legend' + i]; if (!lg || !(lg._width > 0)) return false; }
    return (g.layout.meta || {}).azColPlaced === true && !fl['legend' + (k + 1)]; }"""


def _settled(page, k):
    """The columns are placed: every legend drawn and the placement recorded, and nothing moves any more."""
    page.wait_for_function(SETTLED, arg=[TILE, k], timeout=30000)
    _still(page)


# margins, legend boxes, entries, title and annotations as drawn: unchanged for 20 frames
STILL = """([sel, token]) => { const gd = document.querySelector(sel);
    const rects = [...gd.querySelectorAll('g.legend, g.legend2, g.legend3, g.legend rect.bg, g.legend2 rect.bg, g.legend3 rect.bg, g.traces, text[class$="titletext"], g.infolayer g.annotation text')]
        .map(n => { const r = n.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; });
    const seen = JSON.stringify([gd._fullLayout._size, rects]);
    const s = window.__still && window.__still.token === token && window.__still.seen === seen ? window.__still : { token, seen, frames: 0 };
    s.frames += 1; window.__still = s;
    return s.frames > 20; }"""


def _still(page):
    page.wait_for_function(STILL, arg=[TILE, str(time.monotonic())], polling="raf", timeout=30000)


READ = """(sel) => { const gd = document.querySelector(sel);
    const root = gd.getBoundingClientRect();
    const boxes = [...gd.querySelectorAll('g.legend, g.legend2, g.legend3, g.legend4')].map(g => {
        const bg = g.querySelector('rect.bg').getBoundingClientRect();
        const items = [...g.querySelectorAll('g.traces')].map(t => t.getBoundingClientRect());
        const title = g.querySelector('text[class$="titletext"]');
        const tb = title ? [...title.querySelectorAll('tspan')].filter(n => n.textContent.trim()).map(n => n.getBoundingClientRect()) : [];
        return { id: g.getAttribute('class'), left: bg.left - root.left, right: bg.right - root.left, top: bg.top - root.top, bottom: bg.bottom - root.top,
                 items: items.length, firstTop: items.length ? Math.min(...items.map(r => r.top)) - root.top : null,
                 itemRight: items.length ? Math.max(...items.map(r => r.right)) - root.left : null,
                 texts: [...g.querySelectorAll('g.traces text')].map(n => n.textContent),
                 title: title ? title.textContent.replace(/\\u00a0/g, '').trim() : '',
                 titleTop: tb.length ? Math.min(...tb.map(r => r.top)) - root.top : null,
                 titleBottom: tb.length ? Math.max(...tb.map(r => r.bottom)) - root.top : null };
    });
    const fl = gd._fullLayout;
    return { boxes, width: root.width, height: root.height, plot: { left: fl._size.l, right: fl._size.l + fl._size.w, top: fl._size.t, bottom: fl._size.t + fl._size.h },
             hasLegend2: !!gd.layout.legend2, xref: gd.layout.legend.xref ?? null }; }"""


def _read(page):
    return page.evaluate(READ, TILE)


@pytest.mark.parametrize("columns", [2, 3])
def test_long_labels_give_side_by_side_columns(page, server, columns):
    _open(page, server, columns)
    r = _read(page)
    per = -(-LINEAGES // columns)
    used = -(-LINEAGES // per)
    boxes = sorted(r["boxes"], key=lambda b: b["left"])
    assert len(boxes) == used, r
    assert [b["items"] for b in boxes] == [min(per, LINEAGES - per * i) for i in range(used)], boxes
    for a, b in zip(boxes, boxes[1:]):
        assert a["right"] <= b["left"] + 0.5, ("columns overlap or wrap", a, b)
        assert abs(a["top"] - b["top"]) < 1 and abs(a["firstTop"] - b["firstTop"]) < 1, ("columns not aligned", a, b)
    assert boxes[0]["left"] >= r["plot"]["right"] - 1, ("the legend lies over the plot", boxes[0], r["plot"])
    assert boxes[-1]["right"] <= r["width"] + 0.5, ("a column past the graph's edge", boxes[-1], r["width"])
    assert r["plot"]["right"] - r["plot"]["left"] >= 0.3 * r["width"], ("the plot is crushed", r["plot"])
    # the entries read in order, down each column
    texts = [t for b in boxes for t in b["texts"]]
    assert len(texts) == LINEAGES
    assert all(t == LABELS[i] or (t.endswith("…") and LABELS[i].startswith(t[:-1])) for i, t in enumerate(texts)), texts
    if columns == 2:
        assert texts == LABELS, "two columns of 40 characters fit the graph whole"
    # the title once, above the first column; the others blank
    assert [bool(b["title"]) for b in boxes] == [True] + [False] * (used - 1), [b["title"] for b in boxes]
    assert boxes[0]["titleBottom"] <= boxes[0]["firstTop"] + 4


def test_one_column_is_the_legend_it_always_was(page, server):
    _open(page, server)
    r = _read(page)
    assert len(r["boxes"]) == 1 and r["boxes"][0]["items"] == LINEAGES and not r["hasLegend2"], r
    # 3 columns and back leaves the single legend, the margin and the position it had
    root, store = server
    before = page.evaluate("(sel) => { const g = document.querySelector(sel); return { x: g.layout.legend.x, y: g.layout.legend.y, xa: g.layout.legend.xanchor, r: g._fullLayout._size.r }; }", TILE)
    page.evaluate("(sel) => Plotly.relayout(document.querySelector(sel), { 'meta.azLegendColumns': 3 })", TILE)
    _settled(page, 3)
    assert len(_read(page)["boxes"]) == 3
    page.evaluate("(sel) => Plotly.relayout(document.querySelector(sel), { 'meta.azLegendColumns': 1 })", TILE)
    page.wait_for_function("(sel) => !document.querySelector(sel).layout.legend2 && document.querySelector(sel).layout.meta.azColPlaced === false", arg=TILE, timeout=30000)
    _still(page)
    after = page.evaluate("(sel) => { const g = document.querySelector(sel); return { x: g.layout.legend.x, y: g.layout.legend.y, xa: g.layout.legend.xanchor, r: g._fullLayout._size.r }; }", TILE)
    assert after == before, (before, after)
    r = _read(page)
    assert len(r["boxes"]) == 1 and r["boxes"][0]["items"] == LINEAGES


@pytest.mark.parametrize("position", ["bottom", "top", "left"])
def test_columns_at_every_position_stay_side_by_side_inside_the_graph(page, server, position):
    _open(page, server, 2, legendPosition=position)
    r = _read(page)
    boxes = sorted(r["boxes"], key=lambda b: b["left"])
    assert len(boxes) == 2, r
    assert boxes[0]["right"] <= boxes[1]["left"] + 0.5, boxes
    assert boxes[0]["left"] >= -0.5 and boxes[1]["right"] <= r["width"] + 0.5, (boxes, r["width"])
    plot = r["plot"]
    for b in boxes:
        if position == "bottom":
            assert b["top"] >= plot["bottom"] - 1 and b["bottom"] <= r["height"] + 0.5, (b, plot)
        elif position == "top":
            assert b["bottom"] <= plot["top"] + 1 and b["top"] >= -0.5, (b, plot)
        else:
            assert b["right"] <= plot["left"] + 1, (b, plot)


def test_the_column_gap_is_in_pixels(page, server):
    gaps = {}
    for gap in (0, 24, 60):
        _open(page, server, 2, legendColumnGap=gap)
        boxes = sorted(_read(page)["boxes"], key=lambda b: b["left"])
        gaps[gap] = boxes[1]["left"] - boxes[0]["right"]
    assert abs(gaps[0]) < 1.5 and abs(gaps[24] - 24) < 1.5 and abs(gaps[60] - 60) < 1.5, gaps


def _items(page):
    return page.evaluate("""(sel) => [...document.querySelector(sel).querySelectorAll('g.legend g.traces, g.legend2 g.traces, g.legend3 g.traces')].map(g => {
        const r = g.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2, text: g.textContent }; })""", TILE)


STATE = """(sel) => { const gd = document.querySelector(sel);
    const out = {};
    for (const t of gd.data) { const key = t.legendgroup; if (!key) continue; (out[key] = out[key] || []).push(t.visible === 'legendonly' ? 0 : 1); }
    return Object.fromEntries(Object.entries(out).map(([k, v]) => [k, v.every(x => x === 1) ? 'shown' : v.every(x => x === 0) ? 'hidden' : 'mixed'])); }"""


HIDDEN = "() => window.PanelManager.saveLayout().panelConfigs['cell-plot-M'].color.hiddenLevels || []"


def _stored(page, count):
    """The Color row's hidden levels once there are `count` of them. Plotly's own toggle hides points too and stores nothing."""
    page.wait_for_function("n => (%s)().length === n" % HIDDEN, arg=count, timeout=10000)
    return page.evaluate(HIDDEN)


def test_hide_and_isolate_work_from_any_column(page, server):
    _open(page, server, 3)
    items = _items(page)
    assert len(items) == LINEAGES
    last = items[-1]                                   # in the last column
    first = items[0]                                   # in the first
    assert last["x"] > first["x"] + 100
    state = page.evaluate(STATE, TILE)
    assert set(state.values()) == {"shown"} and len(state) >= LINEAGES, state
    # a click hides the category's entry and its points, in the column it is in
    page.mouse.click(last["x"], last["y"])
    until(page, "([sel, n]) => document.querySelector(sel).data.filter(t => t.visible === 'legendonly' && t.meta === 'az-points').length === n", [TILE, 1], timeout=10)
    state = page.evaluate(STATE, TILE)
    assert list(state.values()).count("hidden") == 1 and "mixed" not in state.values(), state
    assert len(_stored(page, 1)) == 1
    page.mouse.click(last["x"], last["y"])
    page.wait_for_function("([sel]) => !document.querySelector(sel).data.some(t => t.visible === 'legendonly')", arg=[TILE], timeout=10000)
    _stored(page, 0)
    # a double click isolates it among the categories of every column; another shows all again
    page.mouse.dblclick(last["x"], last["y"])
    until(page, "([sel, n]) => document.querySelector(sel).data.filter(t => t.visible === 'legendonly' && t.meta === 'az-points').length === n", [TILE, LINEAGES - 1], timeout=10)
    state = page.evaluate(STATE, TILE)
    assert list(state.values()).count("shown") == 1 and list(state.values()).count("hidden") == LINEAGES - 1, state
    alone_last = _stored(page, LINEAGES - 1)
    page.mouse.dblclick(first["x"], first["y"])        # from another column: that one alone now
    page.wait_for_function("([sel]) => { const d = document.querySelector(sel).data; const shown = d.filter(t => t.meta === 'az-points' && t.visible !== 'legendonly'); return shown.length === 1 && shown[0].legendgroup === d.find(t => t.meta === 'az-legend').legendgroup; }", arg=[TILE], timeout=10000)
    assert _stored(page, LINEAGES - 1) != alone_last
    page.mouse.dblclick(first["x"], first["y"])
    page.wait_for_function("([sel]) => !document.querySelector(sel).data.some(t => t.visible === 'legendonly')", arg=[TILE], timeout=10000)
    _stored(page, 0)


def test_isolate_reaches_every_column_of_a_gene_plot(page, server):
    """A Gene Plot stores no hidden levels: the columns' own double-click handler is what isolates an entry across them
    (Plotly would isolate it within its own legend and leave the other columns shown)."""
    root, store = server
    cfg = {"id": "gene-plot-M", "title": "genes", "z": None, "legendColumns": 3,
           "x": {"type": "layer", "key": "X", "column": "CELL0000"}, "y": {"type": "layer", "key": "X", "column": "CELL0001"},
           "color": {"type": "var", "key": "gene_group", "column": ""}}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "gene-plot-M", "controlsVisible": True}],
                               "controlState": {"gene-plot-M": True}, "panelConfigs": {"gene-plot-M": cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={store}#view={enc}")
    page.wait_for_function("(sel) => { const g = document.querySelector(sel); return !!g && !!g._fullLayout && g.querySelectorAll('g.legend g.traces, g.legend2 g.traces, g.legend3 g.traces').length >= %d; }" % LINEAGES,
                           arg=GENE_TILE, timeout=60000)
    page.wait_for_function(SETTLED, arg=[GENE_TILE, 3], timeout=30000)
    wait_still(page, "() => [...document.querySelectorAll('g.legend g.traces, g.legend2 g.traces, g.legend3 g.traces')]"
                     ".map(g => { const r = g.getBoundingClientRect(); return [r.x, r.y]; })")
    items = page.evaluate("""(sel) => [...document.querySelector(sel).querySelectorAll('g.legend g.traces, g.legend2 g.traces, g.legend3 g.traces')].map(g => {
        const r = g.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })""", GENE_TILE)
    assert len(items) == LINEAGES
    last, first = items[-1], items[0]
    assert last["x"] > first["x"] + 100
    hidden = "([sel, n]) => document.querySelector(sel).data.filter(t => t.meta === 'az-points' && t.visible === 'legendonly').length === n"
    page.mouse.click(last["x"], last["y"])
    until(page, hidden, [GENE_TILE, 1], timeout=10)
    page.mouse.click(last["x"], last["y"])
    until(page, hidden, [GENE_TILE, 0], timeout=10)
    page.mouse.dblclick(last["x"], last["y"])
    until(page, hidden, [GENE_TILE, LINEAGES - 1], timeout=10)
    page.mouse.dblclick(last["x"], last["y"])
    until(page, hidden, [GENE_TILE, 0], timeout=10)


EXPORT = """async ([sel, how, width, height]) => {
  const { exportImageData } = await import('/static/js/utils/plot-export.js');
  const gd = document.querySelector(sel);
  const svg = await exportImageData(gd, how, { format: 'svg', width, height, scale: 1 });
  const doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
  const root = doc.documentElement;
  const W = parseFloat(root.getAttribute('width')), H = parseFloat(root.getAttribute('height'));
  const boxes = [...doc.querySelectorAll('g.legend, g.legend2, g.legend3')].map(g => {
    const m = /translate\\(([-\\d.]+)[ ,]+([-\\d.]+)\\)/.exec(g.getAttribute('transform'));
    const bg = g.querySelector('rect.bg');
    return { x: parseFloat(m[1]), y: parseFloat(m[2]), w: parseFloat(bg.getAttribute('width')), h: parseFloat(bg.getAttribute('height')),
             texts: [...g.querySelectorAll('g.traces text')].map(n => n.textContent), clipped: !!g.querySelector('.scrollbox[clip-path]') };
  });
  return { W, H, boxes };
}"""


@pytest.mark.parametrize("how,size", [("full", (1600, 700)), ("full", (700, 400)), ("shown", (700, 400)), ("full", (1600, 220))])
def test_an_export_of_two_columns_holds_both_whole(page, server, how, size):
    _open(page, server, 2)
    r = page.evaluate(EXPORT, [TILE, how, *size])
    boxes = sorted(r["boxes"], key=lambda b: b["x"])
    assert len(boxes) == 2, r
    assert boxes[0]["x"] + boxes[0]["w"] <= boxes[1]["x"] + 0.5, ("columns overlap", boxes)
    for b in boxes:
        assert b["x"] >= -0.5 and b["x"] + b["w"] <= r["W"] + 0.5, ("clipped at the side", b, r["W"])
        assert b["y"] >= -0.5 and b["y"] + b["h"] <= r["H"] + 0.5, ("clipped at the bottom", b, r["H"])
    texts = [t for b in boxes for t in b["texts"]]
    assert len(texts) == LINEAGES
    if how == "full" and size[0] >= 1600:
        assert texts == LABELS


TITLE = """(sel) => { const gd = document.querySelector(sel);
    const g = gd.querySelector('g.legend');
    const bg = g.querySelector('rect.bg').getBoundingClientRect();
    const text = g.querySelector('text[class$="titletext"]');
    // the rows of the title's glyphs: the text nodes with something to read in them
    const walker = document.createTreeWalker(text, NodeFilter.SHOW_TEXT);
    const rects = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        if (!/\\S/.test(n.textContent.replace(/\\u00a0/g, ''))) continue;
        const range = document.createRange(); range.selectNodeContents(n); rects.push(range.getBoundingClientRect());
    }
    const entry = Math.min(...[...g.querySelectorAll('g.traces')].map(n => n.getBoundingClientRect().top));
    const root = gd.getBoundingClientRect();
    const bottom = Math.max(...rects.map(r => r.bottom));
    return { top: Math.min(...rects.map(r => r.top)) - bg.top, entry, gap: entry - bottom, boxTop: bg.top - root.top,
             text: text.textContent.replace(/\\u00a0/g, '').trim() }; }"""


@pytest.mark.parametrize("columns", [None, 2])
def test_the_title_is_whole_at_every_gap(page, server, columns):
    gaps = {}
    for gap in (0, 1, 2, 5, 10, 25):
        _open(page, server, columns, legendTitleGap=gap, legendPosition="top")
        r = page.evaluate(TITLE, TILE)
        assert r["text"] == "lineage", r
        assert r["top"] >= -0.5, (gap, "the top of the title is above its legend", r)
        assert r["boxTop"] >= -0.5, (gap, "the legend is above the graph", r)
        gaps[gap] = r["gap"]
    # real pixels: each step moves the first entry by about the step (Plotly rounds a line to whole pixels)
    for a, b in ((0, 10), (10, 25), (1, 10), (5, 25)):
        assert abs((gaps[b] - gaps[a]) - (b - a)) <= 2.5, (a, b, gaps)
    assert gaps[0] <= gaps[1] <= gaps[2] + 1.5 <= gaps[5] + 3 <= gaps[10] + 6, gaps


def test_a_cut_label_keeps_what_tells_it_apart_and_has_the_full_name_on_hover(page, server):
    page.set_viewport_size({"width": 700, "height": 800})
    _open(page, server, 3)
    r = page.evaluate("""(sel) => [...document.querySelector(sel).querySelectorAll('g.traces')].map(g => [g.textContent, (g.querySelector(':scope > title') || {}).textContent || null])""", TILE)
    assert len(r) == LINEAGES
    shown = [t for t, _ in r]
    assert len(set(shown)) == LINEAGES, shown                                  # every label still differs
    assert all(any(c.isdigit() for c in t) for t in shown), shown               # and keeps its number
    cut = [(t, full) for t, full in r if t.endswith("\u2026") or t.startswith("\u2026")]
    assert cut and all(full in LABELS for _, full in cut), r


ALIGN = """(sel) => { const gd = document.querySelector(sel);
    const root = gd.getBoundingClientRect();
    const rel = (r) => ({ left: r.left - root.left, right: r.right - root.left, top: r.top - root.top, bottom: r.bottom - root.top });
    const textRect = (el) => { const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
        for (let n = w.nextNode(); n; n = w.nextNode()) if (/\\S/.test(n.textContent.replace(/\\u00a0/g, ''))) { const r = document.createRange(); r.setStart(n, n.textContent.search(/[^\\u00a0 ]/)); r.setEnd(n, n.textContent.length); return rel(r.getBoundingClientRect()); }
        return null; };
    const note = [...gd.querySelectorAll('g.infolayer g.annotation text')].find(t => t.textContent.trim() === 'lineage');
    const title = note ? textRect(note) : textRect(gd.querySelector('g.legend text[class$="titletext"]'));
    const bgs = [...gd.querySelectorAll('g.legend, g.legend2, g.legend3')].map(g => rel(g.querySelector('rect.bg').getBoundingClientRect()));
    const dot = rel(gd.querySelector('g.legend g.traces .scatterpts').getBoundingClientRect());
    return { title, dot, annotated: !!note, ink: note ? [getComputedStyle(note).fill, getComputedStyle(note).fillOpacity] : null, left: Math.min(...bgs.map(b => b.left)), right: Math.max(...bgs.map(b => b.right)), width: root.width, height: root.height }; }"""


def test_markers_alignment_puts_the_title_on_the_markers(page, server):
    _open(page, server, None, legendTitleAlign="markers")
    r = page.evaluate(ALIGN, TILE)
    assert abs(r["title"]["left"] - r["dot"]["left"]) <= 1, r
    _open(page, server, 2, legendTitleAlign="markers")
    r = page.evaluate(ALIGN, TILE)
    assert abs(r["title"]["left"] - r["dot"]["left"]) <= 1, r
    # the default beside the plot is the markers, above it the centre; labels is the title as it was, over the labels
    _open(page, server)
    d = page.evaluate(ALIGN, TILE)
    assert abs(d["title"]["left"] - d["dot"]["left"]) <= 1, d
    _open(page, server, None, legendTitleAlign="labels")
    lab = page.evaluate(ALIGN, TILE)
    assert lab["title"]["left"] > lab["dot"]["left"] + 20, lab


@pytest.mark.parametrize("position", ["right", "top"])
@pytest.mark.parametrize("columns", [None, 2, 3])
def test_centre_alignment_centres_the_title_across_all_columns(page, server, columns, position):
    # a legend that fits beside the plot: one taller than the plot area gets a scrollbar inside its box, which moves its
    # centre by the bar's width. The plot is 44 px shorter since the toolbar row of WP-5b, so the window is 100 px taller.
    size = page.viewport_size
    page.set_viewport_size({"width": size["width"], "height": size["height"] + 100})
    _open(page, server, columns, legendTitleAlign="centre", legendPosition=position)
    assert page.evaluate("(sel) => { const L = document.querySelector(sel)._fullLayout; return L.legend._height <= L._size.h; }", TILE), \
        "the legend fits beside the plot"
    r = page.evaluate(ALIGN, TILE)
    assert r["annotated"] == (columns is not None), r
    if columns:
        assert r["ink"][1] != "0" and r["ink"][0].replace(" ", "") != "rgba(0,0,0,0)", ("the title is invisible", r)
    assert abs((r["title"]["left"] + r["title"]["right"]) / 2 - (r["left"] + r["right"]) / 2) <= 1.5, r
    assert r["title"]["top"] >= 0 and r["title"]["right"] <= r["width"], r


def test_the_default_follows_the_position_and_a_choice_sticks(page, server):
    _open(page, server, 2, legendPosition="top")
    r = page.evaluate(ALIGN, TILE)
    assert r["annotated"] and abs((r["title"]["left"] + r["title"]["right"]) / 2 - (r["left"] + r["right"]) / 2) <= 1.5, r
    _open(page, server, 2, legendPosition="top", legendTitleAlign="markers")
    r = page.evaluate(ALIGN, TILE)
    assert not r["annotated"] and abs(r["title"]["left"] - r["dot"]["left"]) <= 1, r


def test_right_alignment_ends_at_the_last_column(page, server):
    _open(page, server, 2, legendTitleAlign="right")
    r = page.evaluate(ALIGN, TILE)
    assert r["annotated"] and abs(r["title"]["right"] - r["right"]) <= 4, r


@pytest.mark.parametrize("align", ["markers", "labels", "centre", "right"])
@pytest.mark.parametrize("columns", [None, 2])
def test_title_gap_and_size_work_with_every_alignment(page, server, columns, align):
    seen = []
    for gap in (0, 1, 10):
        _open(page, server, columns, legendTitleAlign=align, legendTitleGap=gap, legendTitleSize=20, legendPosition="top")
        r = page.evaluate(ALIGN, TILE)
        assert r["title"] and r["title"]["top"] >= -0.5 and r["title"]["bottom"] - r["title"]["top"] >= 18, (gap, r)
        seen.append(r["title"]["top"])
    assert seen[0] <= seen[2] + 12, seen


def test_the_menu_sets_and_resets_the_alignment(page, server):
    _open(page, server, 2)
    page.click("#aesthetics-menu-btn-cell-plot-M")
    page.click("details[data-panel='cell-plot-M'][data-section='legend'] summary")
    assert page.input_value("#legend-title-align-cell-plot-M") == ""            # Auto
    page.select_option("#legend-title-align-cell-plot-M", "centre")
    page.wait_for_function("(sel) => [...document.querySelector(sel).querySelectorAll('g.infolayer g.annotation text')].some(t => t.textContent.trim() === 'lineage')", arg=TILE, timeout=15000)
    page.select_option("#legend-title-align-cell-plot-M", "")                   # back to Auto: the choice that writes absent
    assert page.evaluate("() => window.PanelManager.saveLayout().panelConfigs['cell-plot-M'].legendTitleAlign ?? null") is None
    page.wait_for_function("(sel) => ![...document.querySelector(sel).querySelectorAll('g.infolayer g.annotation text')].some(t => t.textContent.trim() === 'lineage')", arg=TILE, timeout=15000)
    _still(page)
    r = page.evaluate(ALIGN, TILE)
    assert abs(r["title"]["left"] - r["dot"]["left"]) <= 1, r


EXPORT_NOTE = """async ([sel, how]) => {
  const { exportImageData } = await import('/static/js/utils/plot-export.js');
  const gd = document.querySelector(sel);
  const svg = await exportImageData(gd, how, { format: 'svg', width: 1600, height: 700, scale: 1 });
  const host = document.createElement('div');
  host.style.cssText = 'position:absolute;left:0;top:0';
  host.innerHTML = svg;
  document.body.appendChild(host);
  try {
    const root = host.querySelector('svg').getBoundingClientRect();
    const note = [...host.querySelectorAll('g.annotation')].find(g => g.textContent.trim() === 'lineage');
    const t = note && note.querySelector('text').getBoundingClientRect();
    const legends = [...host.querySelectorAll('g.legend, g.legend2')].map(g => g.querySelector('rect.bg').getBoundingClientRect());
    return { note: !!note, title: t ? [t.left - root.left, t.right - root.left] : null, legends: legends.map(r => [r.left - root.left, r.right - root.left]), W: root.width };
  } finally { host.remove(); }
}"""


@pytest.mark.parametrize("how", ["full", "shown"])
def test_an_export_of_a_centred_title_over_two_columns(page, server, how):
    _open(page, server, 2, legendTitleAlign="centre")
    r = page.evaluate(EXPORT_NOTE, [TILE, how])
    assert r["note"] and len(r["legends"]) == 2, r
    left = min(lg[0] for lg in r["legends"])
    right = max(lg[1] for lg in r["legends"])
    assert abs((r["title"][0] + r["title"][1]) / 2 - (left + right) / 2) <= 1.5, r


OVER = """(sel) => { const gd = document.querySelector(sel); const root = gd.getBoundingClientRect();
    const text = gd.querySelector('g.legend text[class$="titletext"]');
    let right = -1, left = 1e9;
    const w = document.createTreeWalker(text, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) if (/\\S/.test(n.textContent.replace(/\\u00a0/g, ''))) { const r = document.createRange(); r.selectNodeContents(n); const b = r.getBoundingClientRect(); right = Math.max(right, b.right - root.left); left = Math.min(left, b.left - root.left); }
    const bg = gd.querySelector('g.legend rect.bg').getBoundingClientRect();
    const plot = gd._fullLayout._size;
    return { titleRight: right, titleLeft: left, boxRight: bg.right - root.left, width: root.width, plotRight: plot.l + plot.w }; }"""


@pytest.mark.parametrize("columns", [None, 2])
def test_a_long_title_over_short_labels_stays_inside_the_graph(page, server, columns):
    _open(page, server, columns, entries=3, colour=LONG_NAME, legendTitleAlign="markers", legendPosition="right")
    r = page.evaluate(OVER, TILE)
    assert r["titleRight"] <= r["width"] - 8, ("the title is at or past the graph's edge: no room was made for it", r)
    assert r["titleLeft"] >= r["plotRight"], ("the title lies over the plot", r)
    # exported: as shown and full, the title's right edge is inside the image
    for how in ("shown", "full"):
        e = page.evaluate("""async ([sel, how, name]) => {
            const { exportImageData } = await import('/static/js/utils/plot-export.js');
            const gd = document.querySelector(sel);
            const svg = await exportImageData(gd, how, { format: 'svg', width: 1000, height: 500, scale: 1 });
            const host = document.createElement('div'); host.style.cssText = 'position:absolute;left:0;top:0'; host.innerHTML = svg; document.body.appendChild(host);
            try {
                const root = host.querySelector('svg').getBoundingClientRect();
                const t = [...host.querySelectorAll('g.legend text')].find(n => n.textContent.replace(/\\u00a0/g, '').trim() === name);
                const b = t.getBoundingClientRect();
                return { right: b.right - root.left, width: root.width };
            } finally { host.remove(); } }""", [TILE, how, LONG_NAME])
        # as shown is the drawn graph with its room; a full export is laid out anew and only has to hold the title
        assert e["right"] <= e["width"] - (8 if how == "shown" else 2), (how, e)
