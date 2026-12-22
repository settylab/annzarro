"""A staged headless export: the plots are drawn one at a time, tables stay as the set saved them, nothing is pressed.

Real server and browser (ANNZARRO_BROWSER, what is installed, or Playwright's Chromium), the small fixture store.

1. only one plot is on the page at a time, and the open table stays open through the whole sequence;
2. two plots that share one table filter draw the filtered cells only, whether the table is open or saved closed;
3. a closed table that asks first (the ask tier) fails its plot with the app's own sentence, writes the other plot, and
   presses nothing;
4. `uses` is reported for each plot, by the page and by `--list`, and the two agree.

Needs a browser; skipped without one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro import export  # noqa: E402
from annzarro.headless.driver import Driver  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")

UMAP = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}}
TABLE = {"id": "cell-table-1", "title": "Few cells", "columns": [{"type": "obs", "key": "cell_type", "column": ""}],
         "searchText": "cell_019"}                                   # cell_0190 to cell_0199: 10 of the 200 cells


def make_set(table_open=True, plots=("cell-plot-1", "cell-plot-2"), extra=None):
    configs = {
        "cell-plot-1": {"id": "cell-plot-1", **UMAP, "color": {"type": "obs", "key": "cell_type", "column": ""},
                        "tableFilter": "cell-table-1", "removeNonTableEntries": True, "exportWidth": 500, "exportHeight": 400,
                        "scaleExport": False},
        "cell-plot-2": {"id": "cell-plot-2", **UMAP, "color": {"type": "layer", "key": "X", "column": "GENE004"},
                        "tableFilter": "cell-table-1", "removeNonTableEntries": True, "exportWidth": 500, "exportHeight": 400,
                        "scaleExport": False},
        "cell-plot-3": {"id": "cell-plot-3", **UMAP, "exportWidth": 500, "exportHeight": 400, "scaleExport": False},
        "cell-table-1": dict(TABLE), **(extra or {})}
    tiles = [{"type": "tile", "id": i} for i in [*plots, *(["cell-table-1"] if table_open else [])]]
    return {"name": "shared-filter", "view": {"v": 1, "constants": {}, "layout": {
        "v": 1, "controlState": {}, "hierarchy": [{"type": "split", "direction": "horizontal",
                                                   "panes": [{"percentage": 100 // len(tiles)}] * len(tiles), "children": tiles}],
        "panelConfigs": configs}}}


def cli(args, cwd):
    env = dict(os.environ, PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    return subprocess.run([sys.executable, "-m", "annzarro.cli", "export", *args], cwd=cwd, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=600)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    path = tmp_path_factory.mktemp("staged") / "bm.zarr"
    shutil.copytree(FIXTURE, path)
    return path


# the cells a plot's traces hold (each point carries its cell's name), without the focus markers' repeats
CELLS = """((id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
  if (!gd || !gd.data) return null;
  const names = gd.data.flatMap(t => Array.from(t.customdata || [])).map(v => String(Array.isArray(v) ? v[0] : v));
  return [...new Set(names)].sort(); })(%s)"""
ON_PAGE = """[...document.querySelectorAll('.tile .js-plotly-plot')].filter(gd => gd._fullLayout)
    .map(gd => gd.closest('.tile').dataset.tileId)"""
TILES = "[...document.querySelectorAll('.tile[data-tile-id]')].map(t => t.dataset.tileId)"


def session(store, document, script=None, timeout=120):
    """The staged calls of a run, one plot at a time: returns (driver context manager, dataset path)."""
    program = export.find_browser()
    data_dir = export._serving_dir(store)
    dataset_path = str(data_dir / store.name)
    return export.LocalServer(data_dir), program, dataset_path


def test_only_one_plot_is_on_the_page_at_a_time_and_the_open_table_stays_open(store):
    server, program, dataset_path = session(store, make_set())
    with server as s, Driver(program, s.root, s.token, timeout=120) as driver:
        export.store_fingerprint(s, dataset_path)
        driver.load(dataset_path)
        opened = driver.open_set(make_set(), dataset_path, staged=True)
        assert opened.status == "success", opened
        assert [(p["id"], p["open"]) for p in opened.plots] == [("cell-plot-1", True), ("cell-plot-2", True), ("cell-plot-3", False)]
        driver.settle([])
        assert driver.page.evaluate(ON_PAGE) == [], "no plot is drawn before it is staged"
        assert "cell-table-1" in driver.page.evaluate(TILES)
        for pid in ("cell-plot-1", "cell-plot-2", "cell-plot-3"):
            assert driver.stage(pid)["status"] == "success"
            assert driver.settle([pid])[pid]["state"] == "ready"
            assert driver.page.evaluate(ON_PAGE) == [pid]
            assert driver.page.evaluate(TILES).count(pid) == 1 and "cell-table-1" in driver.page.evaluate(TILES)
            driver.unstage(pid)
            assert driver.page.evaluate(ON_PAGE) == []
        cleared = driver.clear_cache()
        assert cleared["after"] == 0 and cleared["before"] >= cleared["after"]


@pytest.mark.parametrize("table_open", [True, False])
def test_two_plots_sharing_one_table_filter_draw_the_filtered_cells_only(store, table_open):
    document = make_set(table_open=table_open)
    server, program, dataset_path = session(store, document)
    with server as s, Driver(program, s.root, s.token, timeout=120) as driver:
        export.store_fingerprint(s, dataset_path)
        driver.load(dataset_path)
        assert driver.open_set(document, dataset_path, staged=True).status == "success"
        driver.settle([])
        for pid in ("cell-plot-1", "cell-plot-2"):
            driver.stage(pid)
            assert driver.settle([pid])[pid]["state"] == "ready"
            cells = driver.page.evaluate(CELLS % json.dumps(pid))
            assert cells == [f"cell_019{i}" for i in range(10)], f"{pid}: only the 10 filtered cells, got {cells}"
            driver.unstage(pid)


#: every request the page makes after `window.__azHold` is set waits that many milliseconds first (the filter's table is read late)
HOLD = """(() => { const real = window.fetch; window.__azHold = 0;
  window.fetch = async function (...args) { if (window.__azHold) await new Promise((r) => setTimeout(r, window.__azHold)); return real.apply(this, args); }; })();"""


@pytest.mark.parametrize("table_open", [True, False])
def test_a_filter_still_being_built_is_never_reported_as_no_data(store, table_open):
    """While a plot's table filter waits or builds (its last step holds the page with no load in flight), the figure is not final: polled
    all along, the page never answers 'nodata' with nothing left to wait for, and it ends ready with the filtered cells."""
    import time
    document = make_set(table_open=table_open)
    program = export.find_browser()
    data_dir = export._serving_dir(store)
    dataset_path = str(data_dir / store.name)
    with export.LocalServer(data_dir) as s, Driver(program, s.root, s.token, timeout=120, init_script=HOLD) as driver:
        export.store_fingerprint(s, dataset_path)
        driver.load(dataset_path)
        assert driver.open_set(document, dataset_path, staged=True).status == "success"
        driver.settle([])
        for pid in ("cell-plot-1", "cell-plot-2"):
            driver.page.evaluate("window.__azHold = 600")
            driver.stage(pid)
            seen = []
            deadline = time.time() + 60
            while time.time() < deadline:
                reply = driver.page.evaluate(f"window.annzarroHeadless.status([{json.dumps(pid)}])")
                state = (reply["panels"].get(pid) or {}).get("state")
                seen.append((state, [w["why"] for w in reply["waiting"]]))
                if state == "ready":
                    break
                time.sleep(0.03)
            driver.page.evaluate("window.__azHold = 0")
            assert seen[-1][0] == "ready", f"{pid}: {seen[-1]}"
            final_nodata = [x for x in seen if x[0] == "nodata" and not x[1]]      # a reply with nothing left to wait for is what settle() returns
            assert not final_nodata, f"{pid}: a filter still being built was final as no data ({len(final_nodata)} polls)"
            assert driver.page.evaluate(CELLS % json.dumps(pid)) == [f"cell_019{i}" for i in range(10)]
            driver.unstage(pid)


def test_the_run_reports_what_each_plot_uses_and_list_agrees(store, tmp_path):
    path = tmp_path / "set.json"
    path.write_text(json.dumps(make_set()))
    proc = cli([str(store), "--panel-set", str(path), "--out", str(tmp_path / "o"), "--json"], tmp_path)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    uses = {w["panel"]: w["uses"] for w in result["written"]}
    assert uses == {"cell-plot-1": ["cell-table-1"], "cell-plot-2": ["cell-table-1"]}
    assert all(isinstance(w["seconds"], (int, float)) and w["seconds"] > 0 for w in result["written"])     # the page sends exactly 2 s as 2
    listed = cli([str(store), "--panel-set", str(path), "--list", "--json"], tmp_path)
    page_uses = {p["id"]: p["uses"] for p in json.loads(listed.stdout)["panels"]}
    assert {k: page_uses[k] for k in uses} == uses and page_uses["cell-plot-3"] == [], "--list (read in Python) agrees with the page's own reference graph"
    assert "uses cell-table-1" in cli([str(store), "--panel-set", str(path), "--list"], tmp_path).stdout


def test_a_closed_table_that_asks_first_fails_its_plots_only_and_nothing_is_pressed(store, tmp_path):
    document = make_set(table_open=False)
    held = "window.__azTableLimits = { AUTO_ROWS: 0, ASK_ROWS: 1000000000 };"      # the ask tier: wait for a click
    result = export.export_panels(store, document, panels="all", out=tmp_path / "o", _page_script=held, timeout=60)
    failed = {f["panel"]: f["reason"] for f in result.failed}
    assert sorted(failed) == ["cell-plot-1", "cell-plot-2"], failed
    assert all("Build" in why for why in failed.values()), failed
    assert [w.panel for w in result.written] == ["cell-plot-3"]
    assert not (tmp_path / "o" / "cell-plot-1.png").exists()
