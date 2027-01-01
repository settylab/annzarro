"""The gates of a staged export that are not file-for-file equality (that is test_export_exact.py).

G6  A fallback is announced: a plot whose class is not drawn once says so on stderr and in --json (`drawn`, `why`), the run counts
    them, the exit is 0, and the file is the FULL reference.
G7  Draws (every `Plotly.newPlot` and `Plotly.react`): the staged path makes the plot's own draw, then one react per format that recalculates
    nothing (calcdata unchanged); the fallback adds one full off-screen newPlot per format; only one plot
    has a drawn graph on the page at any time.
R   Refused only alone: with the heap limit between "one plot fits" and "two fit", the page refuses the second plot when both are
    open, and the staged run writes both. A plot too large for the limit alone is a failed panel with the app's own sentence.

Needs a browser; skipped without one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import shutil
import subprocess
import sys
import time

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro import export  # noqa: E402
from annzarro.headless.driver import Driver, image_bytes  # noqa: E402
from annzarro.tests.integration.test_export_exact import ROWS, make_set  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")
WINDOWS = [(1600, 1000), (900, 700), (2560, 1440)]
#: rows that were window-dependent in today's FULL (a legend below; Equal aspect with a saved rectangle) and a plain one
WINDOW_ROWS = ("legend-below", "zoomed-equal-aspect", "categorical-legend-right", "automatic-size-and-opacity")

#: every Plotly.newPlot / Plotly.react of the page, in order, with whether the call made Plotly calculate the traces again (the graph's
#: `calcdata` entries are no longer the same objects): a react with the same arrays recalculates nothing and uploads nothing
COUNT_DRAWS = """(() => {
  let current; window.__azDraws = [];
  Object.defineProperty(window, 'Plotly', { configurable: true, get() { return current; }, set(value) {
    current = value;
    if (value && !value.__azCounted) {
      value.__azCounted = true;
      for (const name of ['newPlot', 'react']) {
        const original = value[name];
        value[name] = function (gd, ...rest) {
          const before = gd && gd.calcdata ? gd.calcdata.slice() : null;
          const entry = { name, recalc: true };
          window.__azDraws.push(entry);
          return Promise.resolve(original.call(this, gd, ...rest)).then((made) => {
            const after = gd && gd.calcdata;
            entry.recalc = !before || !after || before.length !== after.length || before.some((c, i) => c !== after[i]);
            return made;
          });
        };
      }
    }
  } });
})();"""


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    path = tmp_path_factory.mktemp("gates") / "bm.zarr"
    shutil.copytree(FIXTURE, path)
    return path


def window_set():
    document = make_set(scale_export=False)
    configs = document["view"]["layout"]["panelConfigs"]
    keep = {f"cell-plot-{i}" for i, name in enumerate(ROWS, 1) if name in WINDOW_ROWS} | {"cell-table-1"}
    document["view"]["layout"]["panelConfigs"] = {k: v for k, v in configs.items() if k in keep}
    tiles = [{"type": "tile", "id": i} for i in document["view"]["layout"]["panelConfigs"]]
    document["view"]["layout"]["hierarchy"] = [{"type": "split", "direction": "horizontal",
                                                 "panes": [{"percentage": 100 // len(tiles)}] * len(tiles), "children": tiles}]
    return document


def cli(args, cwd, env_extra=None):
    env = dict(os.environ, PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""), **(env_extra or {}))
    return subprocess.run([sys.executable, "-m", "annzarro.cli", "export", *args], cwd=cwd, env=env, capture_output=True,
                          text=True, timeout=600)


def test_a_plot_that_is_drawn_twice_is_announced_and_its_file_is_the_reference(store, tmp_path):
    from annzarro.tests.integration.test_export_headless import make_set as small_set
    document = small_set()
    configs = document["view"]["layout"]["panelConfigs"]
    configs["cell-gene-1"] = {"id": "cell-gene-1", "title": "Genes", "version": 1, "mode": "dots",
                              "sections": [{"source": "gene-signature-S1", "rows": "genes"}],
                              "cellAxis": {"type": "obs", "key": "cell_type"}, "color": {"stat": "mean", "layer": "X"},
                              "size": {"stat": "fraction_of_cells", "layer": "X"}}
    configs["gene-signature-S1"] = {"id": "gene-signature-S1", "title": "Markers", "genes": ["GENE004", "GENE005", "GENE006"]}
    tiles = document["view"]["layout"]["hierarchy"][0]["children"] + [{"type": "tile", "id": "cell-gene-1"}]
    document["view"]["layout"]["hierarchy"][0]["children"] = tiles
    document["view"]["layout"]["hierarchy"][0]["panes"] = [{"percentage": 33}] * 3
    path = tmp_path / "set.json"
    path.write_text(json.dumps(document))
    proc = cli([str(store), "--panel-set", str(path), "--out", str(tmp_path / "o"), "--json", "--allow-other-store"], tmp_path)
    assert proc.returncode == 0, proc.stderr
    written = {w["panel"]: w for w in json.loads(proc.stdout)["written"]}
    assert written["cell-plot-1"]["drawn"] == "once" and written["cell-plot-2"]["drawn"] == "once"
    gene = written["cell-gene-1"]
    assert gene["drawn"] == "twice" and "Cell-Gene plots are not yet exported from a single drawing" in gene["why"]
    assert "cell-gene-1: drawn twice (Cell-Gene plots are not yet exported from a single drawing)" in proc.stderr
    assert "3 plots written, 1 drawn twice" in proc.stderr
    quiet = cli([str(store), "--panel-set", str(path), "--out", str(tmp_path / "q"), "--quiet", "--allow-other-store"], tmp_path)
    assert quiet.returncode == 0 and "drawn twice" not in quiet.stderr
    reference = cli([str(store), "--panel-set", str(path), "--out", str(tmp_path / "f"), "--allow-other-store"], tmp_path,
                    {"ANNZARRO_EXPORT_PATH": "full"})
    assert reference.returncode == 0
    assert (tmp_path / "o" / "cell-gene-1_Genes.png").read_bytes() == (tmp_path / "f" / "cell-gene-1_Genes.png").read_bytes()


def drive(store, document, path, monkeypatch, formats=("png", "svg")):
    """Stage, settle, export and unstage each plot in this process; returns {plot: {"draws": n, "alive": [plots with a graph]}}."""
    monkeypatch.setenv("ANNZARRO_EXPORT_PATH", path)
    program = export.find_browser()
    data_dir = export._serving_dir(store)
    dataset_path = str(data_dir / store.name)
    seen = {}
    with export.LocalServer(data_dir) as server, Driver(program, server.root, server.token, timeout=120, init_script=COUNT_DRAWS) as driver:
        export.store_fingerprint(server, dataset_path)
        driver.load(dataset_path)
        opened = driver.open_set(document, dataset_path, staged=True)
        assert opened.status == "success", opened
        driver.settle([])
        for plot in opened.plots:
            pid = plot["id"]
            size = driver.size_of(pid)
            driver.set_window(size["width"], size["height"])
            before = driver.page.evaluate("window.__azDraws.length")
            assert driver.stage(pid, size)["status"] == "success"
            assert driver.settle([pid])[pid]["state"] == "ready"
            alive = driver.page.evaluate("[...document.querySelectorAll('.js-plotly-plot')].filter(g => g._fullLayout).length")
            images = driver.export(pid, list(formats), {})
            assert images.get("drawn") == ("once" if path == "staged" else "twice"), images
            calls = driver.page.evaluate("window.__azDraws.slice(arguments[0] || 0)".replace("arguments[0] || 0", str(before)))
            seen[pid] = {"draws": len(calls), "calls": calls, "alive": alive}
            driver.unstage(pid)
    return seen


def test_the_staged_path_draws_a_plot_once_and_the_fallback_draws_it_again_for_each_format(store, monkeypatch):
    document = window_set()
    staged = drive(store, document, "staged", monkeypatch)
    full = drive(store, document, "full", monkeypatch)
    assert sorted(staged) == sorted(full) and len(staged) == len(WINDOW_ROWS)
    for pid in staged:
        assert staged[pid]["alive"] == 1 and full[pid]["alive"] == 1, "only the staged plot has a graph on the page"
        calcs = lambda seen: [c for c in seen[pid]["calls"] if c["recalc"]]
        quiet = lambda seen: [c for c in seen[pid]["calls"] if not c["recalc"]]
        # the plot's own draw is the same on both paths; the fallback adds a full draw (newPlot, every trace calculated again) per format
        assert len(calcs(full)) - len(calcs(staged)) == 2, f"{pid}: the fallback draws in full once more for each of the 2 formats"
        assert [c["name"] for c in calcs(full)][:-2] == [c["name"] for c in calcs(staged)], f"{pid}: the own draw is the same"
        assert [c["name"] for c in calcs(full)][-2:] == ["newPlot", "newPlot"]
        # the staged path puts the export's figure on the graph with a react per format that recalculates nothing: Plotly's calcdata
        # entries are the same objects after it (a figure of copied arrays would calculate, and upload, again)
        assert [c["name"] for c in quiet(staged)] == ["react", "react"] and quiet(full) == [], f"{pid}: {staged[pid]['calls']}"


def two_plots():
    """Two small plots (640 x 480 at scale 1: their images cost about 1 MB each), ids cell-plot-1 and cell-plot-2."""
    document = make_set(scale_export=False)
    layout = document["view"]["layout"]
    layout["panelConfigs"] = {k: v for k, v in layout["panelConfigs"].items() if k in ("cell-plot-1", "cell-plot-2")}
    layout["hierarchy"] = [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
                            "children": [{"type": "tile", "id": "cell-plot-1"}, {"type": "tile", "id": "cell-plot-2"}]}]
    return document


# --- refused only alone -------------------------------------------------------------

def heap_config(tmp_path, gb):
    path = tmp_path / f"heap-{gb}.yaml"
    path.write_text(f"ui:\n  memory:\n    heap_gb: {gb}\n")
    return str(path)


def states_with_both_open(store, document, config):
    program = export.find_browser()
    data_dir = export._serving_dir(store)
    dataset_path = str(data_dir / store.name)
    with export.LocalServer(data_dir, config=config) as server, Driver(program, server.root, server.token, timeout=60) as driver:
        driver.load(dataset_path)
        assert driver.open_set(document, dataset_path).status == "success"
        panels = driver.settle(["cell-plot-1", "cell-plot-2"])
    return {pid: panels[pid]["state"] for pid in panels}


@pytest.fixture(scope="module")
def between(store, tmp_path_factory):
    """A heap limit at which one plot fits and two do not (the first is drawn, the second refused), found by lowering it from 0.2 GB."""
    tmp = tmp_path_factory.mktemp("heap")
    document = two_plots()
    for step in range(0, 30):
        gb = round(0.2 - step * 0.001, 3)
        states = states_with_both_open(store, document, heap_config(tmp, gb))
        if states == {"cell-plot-1": "ready", "cell-plot-2": "refused"}:
            return gb, tmp, document
        if states == {"cell-plot-1": "refused", "cell-plot-2": "refused"}:
            break
    pytest.fail("no heap limit was found where one plot fits and two do not")


def test_the_second_plot_is_refused_when_both_are_open_and_a_staged_run_writes_both(store, between, tmp_path):
    gb, tmp, document = between
    result = export.export_panels(store, document, out=tmp_path / "o", config=heap_config(tmp, gb), timeout=120)
    assert result.ok, result.failed
    assert sorted(w.panel for w in result.written) == ["cell-plot-1", "cell-plot-2"]
    assert all((tmp_path / "o" / os.path.basename(w.path)).stat().st_size > 1000 for w in result.written)


def test_a_plot_too_large_for_the_limit_alone_fails_with_the_apps_sentence(store, between, tmp_path):
    gb, tmp, document = between
    result = export.export_panels(store, document, out=tmp_path / "o", config=heap_config(tmp, 0.1), timeout=120)
    assert sorted(f["panel"] for f in result.failed) == ["cell-plot-1", "cell-plot-2"] and not result.written
    assert all("not enough JS memory" in f["reason"] for f in result.failed), result.failed


def test_the_command_itself_ends_with_a_plot_that_is_too_large(store, between, tmp_path):
    """As typed: it does not wait for a plot that will not be drawn, says why, and its code is not 0."""
    gb, tmp, document = between
    path = tmp_path / "set.json"
    path.write_text(json.dumps(document))
    began = time.monotonic()
    proc = cli([str(store), "--panel-set", str(path), "--out", str(tmp_path / "o"), "--config", heap_config(tmp, 0.1), "--allow-other-store", "--timeout", "300"], tmp_path)
    took = time.monotonic() - began
    print(f"THE COMMAND: code {proc.returncode} after {took:.0f} s\n{proc.stderr}")
    last = [line for line in proc.stderr.splitlines() if line.startswith("annzarro export: ")]
    assert proc.returncode == 1 and len(last) == 2 and all("not enough JS memory" in line for line in last), proc.stderr
    assert not list((tmp_path / "o").glob("*.png")) and took < 150
