"""Large-plot mode in a real browser: on and off with the cell subset.

The committed 200-cell fixture is served with ``ui.defaults.large_plot_points``
lowered to 100, so every cell is "large" and a 50-cell subset is not. One
headless Chromium session then:

1. opens a Cell Plot on the 50-cell subset: the regular plot, hover and click
   work (a click focuses the cell under the pointer), every control enabled;
2. turns the subset off in the subset dialog: large-plot mode, the panel's
   notice, Plotly's own hover off, the obsp axis types, 3D and the Hover
   picker and table filter disabled with the tooltip (hover, click and the
   highlight work: test_large_plot_interact.py);
3. turns the subset on again: back to 1.;
4. opens a link with an x axis from obsp and every cell: no plot is drawn
   (the regular path would run out of memory at real sizes) and the panel says
   what is not available and the ways out.

Needs Playwright with Chromium (``pip install playwright && playwright install
chromium``); skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI),
where a missing Playwright is an error.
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

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(HERE), "data")
STORE = os.path.join(DATA_DIR, "fixture_small.zarr")
TOOLTIP = "Not available for more than 100 cells. Make a subset of up to 100 cells to use it."


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    cfg = home / "large.yaml"
    cfg.write_text("ui:\n  defaults:\n    large_plot_points: 100\n    three_d_max_points: 0\n")
    port = _free_port()
    exe = shutil.which("annzarro", path=os.path.dirname(sys.executable)) or shutil.which("annzarro")
    if not exe:
        (pytest.fail if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1" else pytest.skip)(
            "annzarro console script not found")
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1")
    proc = subprocess.Popen([exe, "start", "--config", str(cfg), "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", DATA_DIR, "--no-browser", "--auth-disabled"],
                            env=env, cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            time.sleep(min(0.5, 0.1 * (_ + 1)))
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield root
    proc.terminate()
    proc.wait(10)


def _link(root, colour, subset, x=None):
    x = x or {"type": "obsm", "key": "X_umap", "column": "0"}
    y = {"type": "obsm", "key": "X_umap", "column": "1"}
    cfg = {"cell-plot-L": {"id": "cell-plot-L", "title": "t", "x": x, "y": y, "z": None, "color": colour,
                           "pointSize": 8, "pointOpacity": 1}}
    view = {"v": 1, "subset": subset,
            "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-L", "controlsVisible": True}],
                       "controlState": {"cell-plot-L": True}, "panelConfigs": cfg}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={STORE}#view={enc}"


STATE = """() => {
  const tile = document.querySelector('.tile[data-tile-id="cell-plot-L"]');
  if (!tile) return {points: 0, busy: 1, notice: null, placeholder: null};
  const g = tile && tile.querySelector('.js-plotly-plot');
  const tag = tile && tile.querySelector('.plot-status .ps-tag[data-tag="large"]');
  const notice = tag ? {textContent: tag.getAttribute('title')} : null;
  const sel = (s) => tile.querySelector(s);
  const opt = (axis, v) => { const o = sel(`select.axis-type-select[data-axis="${axis}"] option[value="${v}"]`);
                             return o ? {disabled: o.disabled, title: o.getAttribute('title')} : null; };
  const ctl = (s) => { const e = sel(s); return e ? {disabled: e.disabled, title: e.getAttribute('title')} : null; };
  // the 3D toggle above the line a 3D plot is drawn only on request: not disabled, its reason in title or data-bs-title and a description
  const zt = sel('button[id^="z-axis-toggle-"]');
  const busy = [...document.querySelectorAll('.loading-overlay, .spinner-border')]
      .filter(e => e.offsetParent !== null).length;
  const placeholder = tile && tile.querySelector('.coverage-placeholder');
  return {
    // legend-only traces (one null point each, large-plot mode) are not points
    points: g && g._fullData ? g._fullData.filter(t => !/Focused/.test(t.name || '')
                                               && !(t.x && t.x.length === 1 && t.x[0] === null))
        .reduce((s, t) => s + (t.x ? t.x.length : 0), 0) : 0,
    hovermode: g && g._fullLayout ? g._fullLayout.hovermode : null,
    notice: notice ? notice.textContent.trim() : null,
    placeholder: placeholder ? placeholder.textContent.replace(/\\s+/g, ' ').trim() : null,
    colorObsp: opt('color', 'obsp'), xObsp: opt('x', 'obsp'), colorObs: opt('color', 'obs'),
    colorLayer: opt('color', 'layer'),
    hover: ctl('select.hover-columns-select'), table: ctl('select.table-filter-select'),
    z: zt ? {disabled: zt.disabled, aria: zt.getAttribute('aria-disabled'), disabledProp: zt.disabled,
              title: zt.getAttribute('title') || zt.getAttribute('data-bs-title'),
              why: (document.getElementById(zt.getAttribute('aria-describedby')) || {}).textContent || null} : null, highlight: ctl('button[id^="highlight-focused-cell-"]'),
    // the highlight toggle reads as on only when it is drawn in Bootstrap's primary blue
    highlightOn: (() => { const b = sel('button[id^="highlight-focused-cell-"]');
                          return b ? getComputedStyle(b).backgroundColor === 'rgb(13, 110, 253)' : null; })(),
    zeroline: g && g._fullLayout && g._fullLayout.xaxis ? g._fullLayout.xaxis.zeroline : null, busy
  };
}"""


def _wait(page, pred, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = page.evaluate(STATE)
        if pred(s):
            return s
        time.sleep(0.25)
    pytest.fail(f"timed out; last state {s}")


# The plot's data area lies inside its tile and the tile above the bottom
# chooser. A restored tile once sat bare in the flex column and shrank with
# the chooser; the plot ran under it and clicks on points hit the chooser.
GEOMETRY = """() => {
  const box = e => e.getBoundingClientRect();
  const tile = box(document.querySelector('.tile[data-tile-id="cell-plot-L"]'));
  const area = box(document.querySelector('.tile[data-tile-id="cell-plot-L"] .js-plotly-plot .nsewdrag'));
  const chooser = box(document.querySelector('.tile-container > .tile-selector'));
  return {inside: area.top >= tile.top - 1 && area.bottom <= tile.bottom + 1,
          aboveChooser: tile.bottom <= chooser.top + 1, area: area.height};
}"""


def _assert_fits(page):
    g = page.evaluate(GEOMETRY)
    assert g["inside"] and g["aboveChooser"] and g["area"] > 100, g


def _set_subset(page, on):
    page.click("#subset-button")
    page.wait_for_selector("#subset-enabled", state="visible")
    if page.is_checked("#subset-enabled") != on:
        page.click("#subset-enabled")
    if on:
        if page.is_checked("#subset-n-all"):
            page.click("#subset-n-all")
        page.fill("#subset-n", "50")
    page.click("#subset-apply")
    # the dialog's backdrop fades out; until then it takes the clicks
    page.wait_for_selector("#subset-modal", state="hidden")
    page.wait_for_selector(".modal-backdrop", state="detached")


def _assert_regular(page, s):
    assert s["points"] == 50
    assert s["notice"] is None
    assert s["hovermode"] == "closest"
    for c in ("colorObsp", "xObsp", "hover", "table", "z", "highlight"):
        assert s[c]["disabled"] is False, c
        assert s[c]["title"] != TOOLTIP, c
    assert s["highlightOn"] is True
    # click a point that is not the focused cell: the focus moves to a cell
    # under the pointer (overlapping points are stepped through, so which one
    # is not pinned)
    before = page.input_value("#focused-cell")
    box = page.evaluate("""(focused) => {
      const g = document.querySelector('.tile[data-tile-id="cell-plot-L"] .js-plotly-plot');
      const t = g._fullData.find(d => d.x && d.x.length && d.customdata), xa = g._fullLayout.xaxis, ya = g._fullLayout.yaxis;
      const i = t.customdata.findIndex(n => n !== focused);
      const r = g.querySelector('.nsewdrag').getBoundingClientRect();
      return {x: r.left + xa.l2p(t.x[i]), y: r.top + ya.l2p(t.y[i])};
    }""", before)
    page.mouse.move(box["x"], box["y"])
    time.sleep(0.3)
    page.mouse.click(box["x"], box["y"])
    try:
        page.wait_for_function("b => { const v = document.getElementById('focused-cell').value; return v && v !== b; }",
                               arg=before, timeout=10000)
    except Exception:
        dbg = page.evaluate("""() => { const g = document.querySelector('.tile[data-tile-id="cell-plot-L"] .js-plotly-plot');
          return {hover: (g._hoverdata || []).length, value: document.getElementById('focused-cell').value,
                  clickHandler: !!g.__azClickHandler, n: g._fullData.length}; }""")
        pytest.fail(f"click did not focus: before={before!r} box={box} {dbg}")


def _assert_large(s):
    assert s["points"] == 200
    assert s["notice"] == ("This plot shows 200 cells, more than the 100 that table filters and extra hover columns "
                           "can handle. Make a subset of up to 100 cells to use them.")
    assert s["hovermode"] is False
    for c in ("hover", "table"):
        assert s[c] == {"disabled": True, "title": TOOLTIP}, c
    # the server here sets three_d_max_points 0 (the 0.8.2 rule), so 200 cells are above the 3D ceiling of 100: the toggle is off
    # with the reason, and still focusable (not `disabled`)
    why = "3D plots above 100 cells are drawn only on request: little or nothing is tested beyond that size. This plot has 200. Click for the estimate and the choice to try it."
    assert s["z"] == {"disabled": False, "aria": None, "disabledProp": False, "title": why, "why": why}
    # an obsp row colors a large plot, and (operator, 0.8.2: "Yes, please", to obsp rows on a large plot's axes) places
    # its cells: the row of the cell clicked
    for c in ("colorObsp", "xObsp"):
        assert s[c]["disabled"] is False and s[c]["title"] != TOOLTIP, c
    assert s["highlight"]["disabled"] is False and s["highlight"]["title"] != TOOLTIP
    assert s["highlightOn"] is True
    for c in ("colorObs", "colorLayer"):
        assert s[c]["disabled"] is False, c


def test_subset_switches_large_plot_mode(server):
    """Also: both modes take the same axis layout (zero lines as the regular plot draws them)."""
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            colour = {"type": "obs", "key": "cell_type", "column": ""}
            page.goto(_link(server, colour, {"n": 50, "seed": 0}))
            _assert_regular(page, _wait(page, lambda s: s["points"] == 50 and not s["busy"]))
            _assert_fits(page)

            regular_zeroline = page.evaluate(STATE)["zeroline"]
            requests = []
            page.on("request", lambda r: requests.append(r.url))
            _set_subset(page, False)
            large = _wait(page, lambda s: s["points"] == 200 and s["notice"] and not s["busy"])
            _assert_large(large)
            _assert_fits(page)
            # every cell above the threshold: the names stay on the server
            assert not [u for u in requests if "/data/cells" in u], "large-plot mode downloaded every cell name"
            assert large["zeroline"] == regular_zeroline

            _set_subset(page, True)
            _assert_regular(page, _wait(page, lambda s: s["points"] == 50 and s["notice"] is None
                                        and not s["busy"]))
            _assert_fits(page)
        finally:
            browser.close()


def test_unsupported_setting_is_refused_not_drawn(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            colour = {"type": "obs", "key": "cell_type", "column": ""}
            link = _link(server, colour, None)
            view = json.loads(base64.urlsafe_b64decode(link.split("#view=")[1] + "=="))
            view["layout"]["panelConfigs"]["cell-plot-L"]["z"] = {"type": "obsm", "key": "X_umap", "column": "2"}
            enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
            page.goto(link.split("#view=")[0] + "#view=" + enc)
            s = _wait(page, lambda s: s["placeholder"] and "drawn only on request" in s["placeholder"])
            assert s["points"] == 0
            assert "3D plots above 100 cells are drawn only on request, and this plot has 200: show up to 100 cells, turn 3D off, or try it anyway" in s["placeholder"]
        finally:
            browser.close()


LEGEND = """() => {
  const g = document.querySelector('.tile[data-tile-id="cell-plot-L"] .js-plotly-plot');
  const vis = name => g._fullData.filter(t => t.name === name && t.meta !== 'az-legend').map(t => t.visible);
  const names = [...new Set(g._fullData.filter(t => t.meta === 'az-legend').map(t => t.name))];
  const symbol = g.querySelector('.legend .traces .legendpoints path');
  return {names, first: vis(names[0]), second: vis(names[1]),
          proxyOpacity: g._fullData.filter(t => t.meta === 'az-legend').map(t => t.marker.opacity),
          symbolOpacity: symbol ? Number(getComputedStyle(symbol).opacity) * Number(symbol.style.opacity || 1) : null};
}"""


@pytest.mark.parametrize("subset", [{"n": 50, "seed": 0}, None], ids=["regular", "large"])
def test_legend_full_opacity_and_toggling(server, subset):
    """At point opacity 0.2 the legend symbols are opaque, and clicking an entry
    still hides and shows that category, double-click isolates it -- in both modes."""
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            link = _link(server, {"type": "obs", "key": "cell_type", "column": ""}, subset)
            v = json.loads(base64.urlsafe_b64decode(link.split("#view=")[1] + "=="))
            v["layout"]["panelConfigs"]["cell-plot-L"]["pointOpacity"] = 0.2
            enc = base64.urlsafe_b64encode(json.dumps(v).encode()).decode().rstrip("=")
            page.goto(link.split("#view=")[0] + "#view=" + enc)
            want = 50 if subset else 200
            _wait(page, lambda s: s["points"] == want and not s["busy"])
            s = page.evaluate(LEGEND)
            assert len(s["names"]) >= 2
            assert set(s["proxyOpacity"]) == {1}
            assert s["symbolOpacity"] == 1
            toggles = page.locator('.tile[data-tile-id="cell-plot-L"] .legend .traces .legendtoggle')
            toggles.nth(0).click()
            page.wait_for_timeout(600)
            s1 = page.evaluate(LEGEND)
            assert set(s1["first"]) == {"legendonly"} and set(s1["second"]) == {True}
            toggles.nth(0).click()
            page.wait_for_timeout(600)
            assert set(page.evaluate(LEGEND)["first"]) == {True}
            toggles.nth(0).dblclick()
            page.wait_for_timeout(800)
            s3 = page.evaluate(LEGEND)
            assert set(s3["first"]) == {True} and set(s3["second"]) == {"legendonly"}
        finally:
            browser.close()


# Counts Plotly.relayout({autosize}) calls: the full re-render a resize makes.
RELAYOUT_COUNTER = """(() => { window.__autosize = 0; let P;
  Object.defineProperty(window, 'Plotly', { configurable: true, get() { return P; }, set(v) {
    if (v && v.relayout && !v.__counted) {
      const real = v.relayout.bind(v);
      v.relayout = (gd, upd, ...rest) => { if (upd && upd.autosize) window.__autosize++; return real(gd, upd, ...rest); };
      v.__counted = true;
    }
    P = v; } }); })()"""


def test_first_draw_fits_without_a_second_render(server):
    """The status strip under the graph is drawn before the graph, so the graph
    is drawn at its final height. Drawn after it, the strip took 24 px, the
    resize observer relayouted the whole plot: a second render, 0.8 s at 95.6M."""
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            ctx = browser.new_context(viewport={"width": 1300, "height": 900})
            ctx.add_init_script(RELAYOUT_COUNTER)
            page = ctx.new_page()
            page.goto(_link(server, {"type": "obs", "key": "cell_type", "column": ""}, None))   # large mode
            _wait(page, lambda s: s["points"] == 200 and s["notice"] and not s["busy"])
            time.sleep(1.5)                  # past the observer's debounce
            fit = page.evaluate("""() => { const g = document.querySelector('.tile[data-tile-id="cell-plot-L"] .js-plotly-plot');
              return {drawn: g._fullLayout.height, box: parseFloat(getComputedStyle(g).height), autosize: window.__autosize}; }""")
            assert abs(fit["drawn"] - fit["box"]) <= 1, fit
            assert fit["autosize"] == 0, f"a second render after the first draw: {fit}"
        finally:
            browser.close()


@pytest.mark.parametrize("colour", [{"type": "obs", "key": "total_counts", "column": ""},
                                    {"type": "obs", "key": "cell_type", "column": ""}], ids=["numeric", "category"])
def test_a_large_plot_is_drawn_once_on_load(server, colour):
    """v0.3.0 drew every large plot twice on load: the table-filter dropdown,
    set to 'none' over 'none', asked the plot for an update, and a large
    plot redraws on any update (+2.7 s at 50M cells by gene)."""
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            draws = []
            page.on("console", lambda m: draws.append(m.text) if m.text.startswith("Large cell plot") else None)
            page.goto(_link(server, colour, None))
            # 200 points, plus the colour bar's one-point trace when numeric
            _wait(page, lambda s: s["points"] >= 200 and s["notice"] and not s["busy"])
            time.sleep(2)
            assert len(draws) == 1, draws
        finally:
            browser.close()


@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_failed_point_request_says_what_to_do(server, engine):
    """A large plot whose point request gets no answer (Safari: "Load failed")
    says that the browser probably ran out of memory and offers the ways out;
    the browser's two words are not shown. Try again draws the plot."""
    colour = {"type": "obs", "key": "cell_type", "column": ""}
    with playwright.sync_playwright() as pw:
        try:
            browser = getattr(pw, engine).launch()
        except Exception as exc:  # the engine is not installed
            pytest.skip(f"{engine} not available: {exc}")
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            blocked = {"on": True}

            def route(r):
                r.abort() if blocked["on"] else r.continue_()
            page.route("**/obsm/**", route)
            page.goto(_link(server, colour, None))
            s = _wait(page, lambda s: s["placeholder"] and not s["busy"])
            text = s["placeholder"]
            assert "Could not load the 200 points for this plot" in text, text
            assert "The browser probably ran out of memory" in text, text
            assert "Close other plots, or plot a subset of cells, then try again." in text, text
            assert "failed to read" not in text and "Load failed" not in text and "Failed to fetch" not in text, text
            blocked["on"] = False
            page.locator('.tile[data-tile-id="cell-plot-L"] .coverage-placeholder__do button',
                         has_text="Try again").click()
            _wait(page, lambda s: s["points"] == 200 and not s["busy"])
        finally:
            browser.close()
