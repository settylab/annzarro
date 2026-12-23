"""An obsp row colors a plot in large-plot mode: the row of the cell clicked, read as the cells that have a value.

The 200-cell fixture is served with ``ui.defaults.large_plot_points`` lowered to 100, so every cell is "large". An obsp matrix
is added to a copy of it: ``knn`` (csr, each cell connected to the next three, none for cell 150), ``knn_csc`` (the same, by
column) and the server's limit on the entries scanned for a csc row lowered below its size. The plot:

1. before a cell is clicked the item list says "Click a cell first" (a disabled entry) and the strip says to click one;
2. a click draws the plot again with that cell's row: the three cells it is connected to and nothing else have a value,
   the strip says "3 of 200 cells have a value", and the request was one sparse row (no dense row of 200);
3. Hide NaN hides the cells with no value;
4. a cell with no entries colors nothing and says so; three clicks are three row requests and no more;
5. a csc matrix over the scan limit is refused with the reason, and the plot stays drawn grey.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import urllib.parse
import urllib.request

import numpy as np
import pytest
from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
import scipy.sparse as sp

from annzarro.tests import zarr_compat
from annzarro.tests.browser.test_axis_title_restore import _start
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.core.cell_sources_store import _sparse

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(HERE), "data")
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
N = 200
EMPTY_ROW = 150
TILE = '.tile[data-tile-id="cell-plot-L"]'


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _knn(ks=(1, 2, 3)):
    rows, cols, vals = [], [], []
    for i in range(N):
        if i == EMPTY_ROW:
            continue
        for k in ks:
            rows.append(i)
            cols.append((i + k) % N)
            vals.append(float(i % 5 + k))
    return sp.csr_matrix((vals, (rows, cols)), shape=(N, N), dtype=np.float32)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    store = data / "knn.zarr"
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    root = zarr_compat.open_group(str(store), mode="r+")
    obsp = root["obsp"] if "obsp" in root else root.create_group("obsp")
    _sparse(obsp, "knn", _knn(), "csr")
    _sparse(obsp, "knn_csc", _knn(), "csc")
    _sparse(obsp, "knn2", _knn((1, 2)), "csr")             # shares two of the three cells of each row of knn
    zarr_compat.consolidate(str(store))
    home = tmp_path_factory.mktemp("home")
    proc, url = _start(home, 100, data_dir=str(data), extra_config="    three_d_max_points: 0\nlimits:\n  obsp_row_scan_max_entries: 100\n")
    yield url, str(store)
    proc.terminate()
    proc.wait(10)


def _link(server, key="knn", **extra):
    root, store = server
    cfg = {"id": "cell-plot-L", "title": "L", "pointSize": 12, "pointOpacity": 1, "z": None,
           "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
           "color": {"type": "obsp", "key": key, "column": ""}, **extra}
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-L", "controlsVisible": True}],
                                               "controlState": {"cell-plot-L": True}, "panelConfigs": {"cell-plot-L": cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.errors, page.rows = [], []
            page.on("pageerror", lambda e: page.errors.append(str(e)))
            page.on("request", lambda r: page.rows.append(r.url) if "/data/obsp/" in r.url else None)
            yield page
            wait_for_late_errors(page)
            assert not page.errors, page.errors
        finally:
            browser.close()


READY = """() => { const g = document.querySelector('%s .js-plotly-plot');
  return !!(g && g.__largeState && g.__largeState.index && g._fullLayout && g.__isLarge); }""" % TILE
SUMMARY = "() => (document.querySelector('%s .plot-status') || {getAttribute: () => ''}).getAttribute('data-summary') || ''" % TILE
POINTS = """(i) => { const g = document.querySelector('%s .js-plotly-plot'), idx = g.__largeState.index;
  const xa = g._fullLayout.xaxis, ya = g._fullLayout.yaxis, r = g.querySelector('.nsewdrag').getBoundingClientRect();
  const px = Array.from(idx.X, (v, p) => [xa.l2p(v), ya.l2p(idx.Y[p])]);
  const out = [];
  for (let p = 0; p < px.length; p++) {
    let ok = true;
    for (let q = 0; q < px.length && ok; q++) if (q !== p && Math.hypot(px[q][0] - px[p][0], px[q][1] - px[p][1]) < 26) ok = false;
    if (ok) out.push({row: idx.rows[p], x: r.left + px[p][0], y: r.top + px[p][1]});
  }
  return out; }""" % TILE
COLORED = """() => { const g = document.querySelector('%s .js-plotly-plot'); if (!g || !g.data) return null;
  const count = (pred) => g.data.filter(t => t.meta !== 'az-colorbar' && pred(t.name || '')).reduce((s, t) => s + (t.x ? t.x.length : 0), 0);
  return { withValue: count(n => /^bin /.test(n)), none: count(n => n === 'no value'),
           bar: g.data.some(t => t.meta === 'az-colorbar'), cell: document.getElementById('focused-cell').value }; }""" % TILE


def _read(page, js):
    """What `js` (a `() => value|null` reading the figure) answers once the plot has one: a read between a purge and the next draw is
    not an answer (the element has no `data` then), so it is asked again."""
    return until(page, "() => { const r = (" + js + ")(); return r === null || r === undefined ? null : { v: r }; }", timeout=30)["v"]


def _ready(page, server, **kw):
    page.goto(_link(server, **kw))
    page.wait_for_function(READY, timeout=60000)


def _click(page, row_wanted=None, k=0):
    pts = page.evaluate(POINTS, 0)
    assert len(pts) >= 3, f"only {len(pts)} isolated points; the fixture changed?"
    p = pts[k] if row_wanted is None else next(q for q in pts if q["row"] == row_wanted)
    page.mouse.click(p["x"], p["y"])
    return p["row"]


def _sparse_requests(page):
    return [u for u in page.rows if "format=sparse" in u]


def _have(page, text):
    until(page, f"(t) => ({SUMMARY})().includes(t)", text, timeout=30)


def _clicked(page, row):
    page.wait_for_function("(n) => document.getElementById('focused-cell').value === n", arg=f"cell_{row:04d}", timeout=15000)


def test_the_focused_cell_colors_the_plot_and_with_none_the_item_list_says_click_a_cell_first(page, server):
    _ready(page, server)
    _have(page, "3 of 200 cells have a value")                     # the focus at load, cell_0000
    assert len(_sparse_requests(page)) == 1
    page.evaluate("""async () => { (await import('/static/js/data-manager.js')).DataManager.setFocusedCell('', false); }""")
    _have(page, "click a cell")
    option = page.evaluate("""() => { const s = document.querySelector('%s select.axis-column-select[data-axis="color"]');
                              const o = s && s.options[0]; return o ? {text: o.text, disabled: o.disabled, value: o.value} : null; }""" % TILE)
    assert option == {"text": "Click a cell first", "disabled": True, "value": ""}, option
    page.wait_for_function(READY, timeout=30000)
    state = _read(page, COLORED)
    assert state["withValue"] == 0 and not state["bar"], state     # drawn grey
    assert len(_sparse_requests(page)) == 1                         # nothing to ask for


def test_a_click_colors_the_cells_the_row_has_a_value_for_and_says_how_many(page, server):
    _ready(page, server)
    row = _click(page, k=0)
    while row in (EMPTY_ROW, 0):
        row = _click(page, k=1)
    _clicked(page, row)
    page.wait_for_function("(n) => document.querySelector('%s .plot-status').dataset.summary.length > 0 && true" % TILE, arg=0, timeout=30000)
    until(page, "(c) => { const g = document.querySelector('%s .js-plotly-plot'); return g.__isLarge && g.data.some(t => /^bin /.test(t.name || '')) && c; }" % TILE, True, timeout=30)
    _have(page, "3 of 200 cells have a value")
    page.wait_for_function(READY, timeout=30000)
    state = _read(page, COLORED)
    assert state["withValue"] == 3 and state["none"] == N - 3 and state["bar"], state
    sparse = _sparse_requests(page)
    assert len(sparse) == 2 and all("rows=" in u for u in sparse), sparse
    assert all("format=f32" not in u for u in page.rows), page.rows      # never the dense row


def test_hide_nan_hides_the_cells_with_no_value(page, server):
    _ready(page, server, hideNaN=True)
    _have(page, "3 of 200 cells have a value")
    state = _read(page, COLORED)
    assert state["withValue"] == 3 and state["none"] == 0, state


def test_three_clicks_are_three_row_requests_and_no_more(page, server):
    _ready(page, server)
    _have(page, "3 of 200 cells have a value")
    base = len(_sparse_requests(page))
    seen = []
    for k in range(3):
        pts = [p for p in page.evaluate(POINTS, 0) if p["row"] not in seen + [EMPTY_ROW, 0]]
        with page.expect_request(lambda r: "format=sparse" in r.url, timeout=30000):
            page.mouse.click(pts[0]["x"], pts[0]["y"])
        seen.append(pts[0]["row"])
        _clicked(page, pts[0]["row"])
        page.wait_for_function(READY, timeout=30000)
    assert len(_sparse_requests(page)) == base + 3, page.rows
    expect_stays(lambda: len(_sparse_requests(page)) == base + 3,
                 "a redraw after the last row arrived would ask for the row again", page=page, seconds=1.5)


def test_a_cell_with_no_entries_colors_nothing_and_says_so(page, server):
    _ready(page, server)
    page.evaluate("""async (n) => { (await import('/static/js/data-manager.js')).DataManager.setFocusedCell(n, false); }""",
                  f"cell_{EMPTY_ROW:04d}")
    _have(page, "0 of 200 cells have a value")
    page.wait_for_function(READY, timeout=30000)
    state = _read(page, COLORED)
    assert state["withValue"] == 0 and state["none"] == N, state


def test_a_csc_matrix_over_the_scan_limit_is_refused_and_the_plot_stays_drawn(page, server):
    _ready(page, server, key="knn_csc")
    until(page, f"() => /stored by column/i.test(({SUMMARY})())", timeout=30)
    state = _read(page, COLORED)
    assert state["withValue"] == 0, state


# ---- an obsp row on an axis (0.8.2): only the cells it has a value for are drawn --------------------------------------------

DRAWN = """() => { const g = document.querySelector('%s .js-plotly-plot'); if (!g || !g.data) return null;
  return g.data.filter(t => t.meta !== 'az-colorbar' && !/Focused/.test(t.name || '') && !(t.x && t.x.length === 1 && t.x[0] === null))
              .reduce((s, t) => s + (t.x ? t.x.length : 0), 0); }""" % TILE
UMAP_Y = {"type": "obsm", "key": "X_umap", "column": "1"}


def _axis_link(server, x, y=UMAP_Y, color=None):
    return _link(server, x=x, y=y, color=color or {"type": "none"})


def _open_axis(page, server, **kw):
    page.goto(_axis_link(server, **kw))
    page.wait_for_function("() => { const g = document.querySelector('%s .js-plotly-plot'); return !!(g && g.__isLarge && g._fullLayout); }" % TILE,
                           timeout=60000)


def _summary_lines(page):
    return page.evaluate(SUMMARY).splitlines()


def _status_is(page, headline):
    until(page, f"(t) => ({SUMMARY})().split('\\n')[0].startsWith(t)", headline, timeout=30)


def test_an_obsp_x_draws_only_the_cells_with_a_value_and_the_status_bar_says_why(page, server):
    _open_axis(page, server, x={"type": "obsp", "key": "knn", "column": ""})
    _status_is(page, "3 of 200 cells shown")
    assert _read(page, DRAWN) == 3
    lines = _summary_lines(page)[1:]
    # one reason, counted once: the cells with no entry in the focused cell's row of knn
    assert len(lines) == 1, lines
    assert "obsp.knn.cell_0000" in lines[0] and "(197 cells)" in lines[0] and "no value in obsp.knn for cell_0000" in lines[0], lines
    assert len(_sparse_requests(page)) == 1


def test_an_obsp_y_draws_only_the_cells_with_a_value_and_the_status_bar_says_why(page, server):
    _open_axis(page, server, x={"type": "obsm", "key": "X_umap", "column": "0"}, y={"type": "obsp", "key": "knn2", "column": ""})
    _status_is(page, "2 of 200 cells shown")
    assert _read(page, DRAWN) == 2
    lines = _summary_lines(page)[1:]
    assert len(lines) == 1 and "obsp.knn2.cell_0000" in lines[0] and "(198 cells)" in lines[0], lines


def test_both_axes_from_obsp_draw_the_cells_with_both_values(page, server):
    _open_axis(page, server, x={"type": "obsp", "key": "knn", "column": ""}, y={"type": "obsp", "key": "knn2", "column": ""})
    _status_is(page, "2 of 200 cells shown")
    assert _read(page, DRAWN) == 2
    lines = _summary_lines(page)[1:]
    assert len(lines) == 2, lines                                 # one reason per axis, no extra coordinate line
    assert "obsp.knn.cell_0000" in lines[0] and "(197 cells)" in lines[0], lines
    assert "obsp.knn2.cell_0000" in lines[1] and "(198 cells)" in lines[1], lines
    assert len(_sparse_requests(page)) == 2                      # one row of each matrix


def test_each_focus_change_sends_one_row_request_per_obsp_axis(page, server):
    _open_axis(page, server, x={"type": "obsp", "key": "knn", "column": ""}, y={"type": "obsp", "key": "knn2", "column": ""},
               color={"type": "obsp", "key": "knn", "column": ""})
    _status_is(page, "2 of 200 cells shown")
    # the color and the x axis read the same row of the same matrix: one reply
    base = len(_sparse_requests(page))
    assert base == 2, page.rows
    for k in range(3):
        with page.expect_request(lambda r: "format=sparse" in r.url, timeout=30000):
            page.evaluate("""async (n) => { (await import('/static/js/data-manager.js')).DataManager.setFocusedCell(n, false); }""",
                          f"cell_{10 + 7 * k:04d}")
        _status_is(page, "2 of 200 cells shown")
        page.wait_for_function(READY, timeout=30000)
        assert len(_sparse_requests(page)) == base + 2 * (k + 1), (k, page.rows)
    expect_stays(lambda: len(_sparse_requests(page)) == base + 6,
                 "a redraw after the last rows arrived would ask for a row again", page=page, seconds=1.5)


XS = """() => { const g = document.querySelector('%s .js-plotly-plot'); if (!g || !g.data) return null;
  return g.data.filter(t => t.meta !== 'az-colorbar' && !/Focused/.test(t.name || '') && t.x).flatMap(t => Array.from(t.x)).filter(v => v !== null && v === v).sort((a, b) => a - b); }""" % TILE
FOCUS = """async (n) => { (await import('/static/js/data-manager.js')).DataManager.setFocusedCell(n, false); }"""


def test_a_locked_obsp_axis_keeps_its_cell_and_an_unlocked_one_follows_the_focus(page, server):
    _open_axis(page, server, x={"type": "obsp", "key": "knn", "column": ""})
    page.evaluate(FOCUS, "cell_0010")
    page.wait_for_function("(n) => document.querySelector('%s select.axis-column-select[data-axis=\"x\"]').value === n" % TILE, arg="cell_0010", timeout=30000)
    _status_is(page, "3 of 200 cells shown")
    page.wait_for_function(READY, timeout=30000)
    at_10 = _read(page, XS)
    assert len(at_10) == 3
    # unlocked: another focus moves the cells (and reads one row)
    seen = len(_sparse_requests(page))
    with page.expect_request(lambda r: "format=sparse" in r.url, timeout=30000):
        page.evaluate(FOCUS, "cell_0050")
    page.wait_for_function("(js) => { const g = document.querySelector('%s .js-plotly-plot'); return !!g && g.__isLarge; }" % TILE, timeout=30000)
    until(page, f"(a) => {{ const r = ({XS})(); return !!r && JSON.stringify(r) !== a; }}", json.dumps(at_10), timeout=30)
    assert len(_sparse_requests(page)) == seen + 1
    at_50 = _read(page, XS)
    # lock the axis to cell_0050 (the lock button, as a user presses it), focus another cell: no row is read, nothing moves
    page.click(TILE + ' .axis-lock-btn[data-axis="x"]')
    page.wait_for_function("() => !!document.querySelector('%s .axis-lock-btn[data-axis=\"x\"].active, %s .axis-lock-btn[data-axis=\"x\"].btn-primary')" % (TILE, TILE), timeout=15000)
    locked = len(_sparse_requests(page))
    page.evaluate(FOCUS, "cell_0120")
    page.wait_for_function("(n) => document.getElementById('focused-cell').value === n", arg="cell_0120", timeout=15000)
    expect_stays(lambda: len(_sparse_requests(page)) == locked and _read(page, XS) == at_50,
                 "a locked axis keeps its cell: no row is read and the cells stay where they are", page=page, seconds=2.0)


def test_a_focus_change_reads_only_the_obsp_row(page, server):
    """The columns of x, y and color are served from the page's cache: of every request a focus change makes, the obsp row is the only one."""
    _open_axis(page, server, x={"type": "obsp", "key": "knn", "column": ""}, y={"type": "obsm", "key": "X_umap", "column": "1"},
               color={"type": "obs", "key": "cell_type", "column": ""})
    _status_is(page, "3 of 200 cells shown")
    page.wait_for_function(READY, timeout=30000)
    api = []
    page.on("request", lambda r: api.append(r.url) if "/api/v1/data/" in r.url and "/data/fingerprint" not in r.url else None)      # that one is the page's own, 5 s after a load
    for n in ("cell_0030", "cell_0070"):
        with page.expect_request(lambda r: "format=sparse" in r.url, timeout=30000):
            page.evaluate(FOCUS, n)
        page.wait_for_function("(n) => document.getElementById('focused-cell').value === n", arg=n, timeout=15000)
        page.wait_for_function(READY, timeout=30000)
    waited = len(api)
    expect_stays(lambda: len(api) == waited, "the redraw after a focus change asks for no more once the row is in", page=page, seconds=1.5)
    kinds = sorted({u.split("/api/v1/data/")[1].split("?")[0].split("/")[0] for u in api})
    # the cell's name is looked up (a typed name has no row yet), and its one row is read: no obsm, obs or layer column again
    assert kinds == ["names", "obsp"], api
    assert sum("/data/obsp/knn" in u and "format=sparse" in u for u in api) == 2, api


def test_an_obsp_axis_says_click_a_cell_first_without_a_focus(page, server):
    _open_axis(page, server, x={"type": "obsp", "key": "knn", "column": ""})
    page.evaluate("""async () => { (await import('/static/js/data-manager.js')).DataManager.setFocusedCell('', false); }""")
    page.wait_for_function("""() => { const s = document.querySelector('%s select.axis-column-select[data-axis="x"]');
                               return s && s.options[0] && s.options[0].text === 'Click a cell first' && s.options[0].disabled; }""" % TILE, timeout=30000)


def test_a_csc_matrix_over_the_scan_limit_is_refused_on_an_axis_too(page, server):
    page.goto(_axis_link(server, x={"type": "obsp", "key": "knn_csc", "column": ""}))
    page.wait_for_function("() => /stored by column/i.test((document.querySelector('%s') || {innerText: ''}).innerText)" % TILE, timeout=60000)
    assert page.evaluate("() => !document.querySelector('%s .js-plotly-plot') || !document.querySelector('%s .js-plotly-plot').__isLarge" % (TILE, TILE))


def test_a_plot_released_while_its_focused_cell_is_located_leaves_no_page_error(page, server):
    """The flake of the full suites: highlightLargeFocus awaits the cell's place, and a redraw or release of the plot in that moment had taken the
    point index away, so the read of its rows after the await threw (`Cannot read properties of null (reading 'rows')`). Here the locate is held
    and the plot released in between, deterministically; the fixture's `page.errors` check fails it on the unfixed code."""
    _ready(page, server)
    page.evaluate("""async () => {
        const { DataManager } = await import('/static/js/data-manager.js');
        const li = await import('/static/js/panels/plot-utilities/large-interact.js');
        const gd = document.querySelector('%s .js-plotly-plot');
        let release; const held = new Promise((r) => { release = r; });
        const real = DataManager.locateCell;
        DataManager.locateCell = async (name) => { const cell = await real.call(DataManager, name); await held; return cell; };
        // a cell other than the last one the plot highlighted, so the locate is asked
        gd.__largeState.lastFocus = null;
        const running = li.highlightLargeFocus(gd, { highlightFocusedCell: true });
        li.detachLargeInteraction(gd);                  // the plot is released while the cell is located
        release();
        await running;
        DataManager.locateCell = real;
    }""" % TILE)
