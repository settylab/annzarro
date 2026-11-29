"""A cell plot whose load is replaced by a newer one does not report "Error loading plot data" after it has drawn.

Reported by the docs shoot of a view with three Cell Plots that share one Cell Table as their **Table** and keep a
locked colour range: opening it logged ``TypeError: Cannot read properties of null (reading 'values')`` at
plot-make.js ``loadDataAndCreatePlot``, after the plots had drawn. A load of a plot wipes the panel's series and builds
them again (``Object.keys(data).forEach(delete)``). When the table answers while the first load is still in its
draw steps, the newer load wipes the series under the older one, which then read ``data.x.values`` for its load
record and threw into the error handler. The older load must stop quietly once a newer load has replaced it.

The committed 200-cell fixture, three Cell Plots on ``X_umap`` coloured by ``total_counts`` on a locked range, all
linked to one Cell Table. Opening the link must draw all three plots and log no error; and a plot whose series are
released while its draw is in flight (the panel closed, or a newer load) must not log one either.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing
Playwright is an error.
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import urllib.parse
import urllib.request

import pytest

from annzarro.tests.browser.waits import expect_stays

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
DATA_DIR = os.path.join(os.path.dirname(HERE), "data")
PLOTS = ["cell-plot-R1", "cell-plot-R2", "cell-plot-R3"]
TABLE = "cell-table-R"
PORTS = range(8885, 8890)
ERROR = "Error loading plot data"


def _free_port():
    for port in PORTS:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    pytest.skip("no free port in 8885-8889")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    data = tmp_path_factory.mktemp("data")
    store = str(data / "fixture_race.zarr")
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    port = _free_port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", str(data), "--no-browser", "--auth-disabled"],
                            env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for i in range(120):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            threading.Event().wait(min(0.5, 0.1 * (i + 1)))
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
            page = browser.new_page(viewport={"width": 1800, "height": 1000})
            page.errors = []
            page.on("pageerror", lambda e: page.errors.append(str(e)))
            page.on("console", lambda m: page.errors.append(m.text) if m.type == "error" else None)
            yield page
        finally:
            browser.close()


def _link(root, store):
    x = {"type": "obsm", "key": "X_umap", "column": "0"}
    y = {"type": "obsm", "key": "X_umap", "column": "1"}
    cfgs = {pid: {"id": pid, "x": x, "y": y, "z": None, "tableFilter": TABLE, "removeNonTableEntries": False,
                  "color": {"type": "obs", "key": "total_counts", "column": ""}, "colorScale": "Viridis",
                  "colorMin": 0, "colorMax": 100000, "lockColorRange": True} for pid in PLOTS}
    cfgs[TABLE] = {"id": TABLE, "title": "Both ages sampled", "columns": [{"type": "obs", "key": "cell_type", "column": ""}],
                   "searchBuilderEnabled": True,
                   "searchBuilderConfig": {"logic": "AND", "criteria": [
                       {"condition": ">", "data": "total_counts", "origData": "obs_total_counts_main", "type": "num",
                        "value": ["0"]}]}}
    tiles = [{"type": "tile", "id": pid, "controlsVisible": False} for pid in PLOTS]
    hierarchy = [{"type": "split", "direction": "horizontal",
                  "panes": [{"percentage": 20}, {"percentage": 80}],
                  "children": [{"type": "tile", "id": TABLE, "controlsVisible": False},
                               {"type": "split", "direction": "horizontal",
                                "panes": [{"percentage": 34}, {"percentage": 66}],
                                "children": [tiles[0], {"type": "split", "direction": "horizontal",
                                                        "panes": [{"percentage": 50}, {"percentage": 50}],
                                                        "children": tiles[1:]}]}]}]
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": hierarchy,
            "controlState": {i: False for i in cfgs}, "panelConfigs": cfgs}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


DRAWN = """(ids) => ids.every(id => { const gd = document.querySelector('.tile[data-tile-id="' + id + '"] .js-plotly-plot');
    return !!gd && (gd.data || []).some(t => t.x && t.x.length > 100); })"""


def _errors(page):
    return [e for e in page.errors if ERROR in e or "Cannot read properties" in e]


def test_three_plots_on_one_table_log_no_load_error(page, server):
    root, store = server
    page.goto(_link(root, store))
    page.wait_for_function(DRAWN, arg=PLOTS, timeout=60000)
    expect_stays(lambda: not _errors(page), "an error from a load that finishes after the draw has nothing to wait for",
                 page=page, seconds=2.0)
    assert not _errors(page), _errors(page)


OVERLAP = """async ([pid, cfg]) => {
  const { loadDataAndCreatePlot } = await import('/static/js/panels/plot-utilities/plot-make.js');
  const { beginLoad } = await import('/static/js/utils/load-scope.js');
  const tile = document.querySelector('.tile[data-tile-id="' + pid + '"]');
  const plotContainer = tile.querySelector('.js-plotly-plot');
  const container = plotContainer.closest('.tile-content') || tile;
  const settings = Object.assign({ pointSize: 5, pointOpacity: 0.7, colorScale: 'Viridis', colorMin: null, colorMax: null,
    colorReversed: false, hoverInfo: [{ type: 'obs', key: '_index' }], showGrid: true, flipX: false, flipY: false,
    highlightFocusedCell: true, categoryPalette: 'uns', autoPointSize: true, autoPointOpacity: true }, cfg);
  const tick = () => new Promise(r => setTimeout(r, 5));
  // the first draw of the older load returns only when released: the newer load starts, and wipes `data`, meanwhile
  let release, held = false, first = true;
  const gate = new Promise(r => { release = r; });
  // the older load is let go in the very task in which the newer one wipes the series (its first act on them)
  // and the newer load has not refilled them yet while the older one finishes (its network reads take time):
  // assignments of `x` are held back until the older load is done
  let wiped = false;
  const data = new Proxy({ x: null, y: null, z: null, color: null }, {
    deleteProperty(t, k) { if (held && k === 'generation') { wiped = true; release(); } return Reflect.deleteProperty(t, k); },
    set(t, k, v) { if (wiped && k === 'x') return true; return Reflect.set(t, k, v); }
  });
  const real = { react: Plotly.react, newPlot: Plotly.newPlot };
  for (const name of ['react', 'newPlot']) {
    Plotly[name] = async function (...a) {
      const out = await real[name].apply(Plotly, a);
      if (first && a[0] === plotContainer) { first = false; held = true; await gate; }
      return out;
    };
  }
  try {
    const s1 = beginLoad(plotContainer, 'plot');
    const p1 = loadDataAndCreatePlot(container, plotContainer, settings, data, pid, false, s1);
    for (let i = 0; !held && i < 400; i++) await tick();
    if (!held) return 'the older load never reached its draw';
    const s2 = beginLoad(plotContainer, 'plot');
    const p2 = loadDataAndCreatePlot(container, plotContainer, settings, data, pid, false, s2);
    await p1;
    wiped = false;
    await p2;
  } finally {
    Plotly.react = real.react;
    Plotly.newPlot = real.newPlot;
  }
  return 'ok';
}"""


def test_a_load_replaced_while_it_draws_stops_quietly(page, server):
    """The race made deterministic: a newer load of the plot starts and wipes the panel's series while the older
    load is still in its draw step. The older one must not read them (it threw, into "Error loading plot data")."""
    root, store = server
    page.goto(_link(root, store))
    page.wait_for_function(DRAWN, arg=PLOTS, timeout=60000)
    expect_stays(lambda: not _errors(page), "an error from a load that finishes after the draw has nothing to wait for",
                 page=page, seconds=1.0)
    cfg = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
           "z": None, "color": {"type": "obs", "key": "total_counts", "column": ""}}
    page.errors.clear()
    assert page.evaluate(OVERLAP, [PLOTS[0], cfg]) == "ok"
    expect_stays(lambda: not _errors(page), "an error from a load that finishes after the draw has nothing to wait for",
                 page=page, seconds=1.0)
    assert not _errors(page), _errors(page)
