"""A dataset switch and the header's Refresh redraw every Cell Plot, a Gene Signature panel open beside it.

Reported (0.8.3 test server, present since the Gene Signature panel came): open a dataset, switch to a
95.6M-cell one (large-plot mode), change the subset, close panels, switch back: the Cell Plot still showed the
other dataset's cells, and the header's Refresh did not help; a subset change did. The server's log had no
request for the plot's coordinates after the switch or the Refresh.

The cause: a Gene Signature panel tells its readers its genes from inside its own dataset update
(PanelManager.notifyPanels('tableFiltered') from onDataUpdate('datasetChanged')). That smaller notice came
before the dataset update was marked as running, so it cancelled the update of every panel: the Cell Plot's
load ended as an abort, silently, and the previous dataset's plot stayed.

Two synthetic stores told apart by their shape: A, 3,000 cells on a circle (a regular plot), B, 30,000 cells
filling a square (large-plot mode: the threshold is lowered to 10,000). One page with a Gene Signature, the
Cell Plot and a second Cell Plot: A, then B, B's subset of 20,000 cells, the second plot closed, A again,
then Refresh. After each step the Cell Plot draws the open dataset's cells, read from what Plotly draws.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import numpy as np
import pytest

from annzarro.tests.e2e.dsb_servers import Session, _require, start
from annzarro.tests.server.test_categorical_codes import _categorical
from annzarro.tests.server.test_focus_rows import _array, _dataframe
from annzarro.tests.ui_helpers import open_dataset
from annzarro.tests.zarr_compat import open_group

N_A, N_B, THRESHOLD, SIZE = 3_000, 30_000, 10_000, 20_000
PLOT, OTHER, SIGNATURE = "cell-plot-P", "cell-plot-Q", "gene-signature-S"


def _store(path, n_obs, shape):
    rng = np.random.default_rng(n_obs)
    root = open_group(str(path))
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    _array(root, "X", rng.random((n_obs, 3), dtype=np.float32))
    if shape == "circle":
        t = rng.random(n_obs) * 2 * np.pi
        xy = np.stack([np.cos(t), np.sin(t)], 1)
    else:
        xy = rng.random((n_obs, 2)) * 2 - 1
    _array(root.create_group("obsm"), "X_umap", xy.astype(np.float32))
    _dataframe(root, "obs", [f"c{i}" for i in range(n_obs)], {"score": np.arange(n_obs, dtype=np.float64)})
    _categorical(root["obs"], "kind", rng.integers(0, 4, n_obs), ["a", "b", "c", "d"])
    root["obs"].attrs["column-order"] = ["score", "kind"]
    _dataframe(root, "var", [f"g{i}" for i in range(3)], {"mean": np.zeros(3)})


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("switch_redraws")
    data = tmp / "data"
    data.mkdir()
    _store(data / "a.zarr", N_A, "circle")
    _store(data / "b.zarr", N_B, "square")
    cfg = tmp / "large.yaml"
    cfg.write_text(f"ui:\n  defaults:\n    large_plot_points: {THRESHOLD}\n")
    base, proc = start(tmp, data, extra=("--config", str(cfg)))
    yield base, str(data / "a.zarr"), str(data / "b.zarr")
    proc.terminate()
    proc.wait(20)


def _link(base, store):
    def plot(pid):
        return {"id": pid, "title": pid, "x": {"type": "obsm", "key": "X_umap", "column": "0"},
                "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None,
                "color": {"type": "obs", "key": "kind", "column": ""}, "pointSize": 3, "pointOpacity": 1}
    signature = {"id": SIGNATURE, "title": "Signature", "genes": ["g0", "g1"], "down": [], "input": "X",
                 "method": "zscore_mean", "clip": 10, "seed": None, "bins": 25, "controls": 50, "detect_above": 0,
                 "version": 1}
    tiles = [SIGNATURE, PLOT, OTHER]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [
        {"type": "split", "direction": "horizontal",
         "children": [{"type": "tile", "id": t, "controlsVisible": True} for t in (SIGNATURE, PLOT)],
         "panes": [{"percentage": 50}, {"percentage": 50}]},
        {"type": "tile", "id": OTHER, "controlsVisible": True}],
        "controlState": {t: True for t in tiles},
        "panelConfigs": {SIGNATURE: signature, PLOT: plot(PLOT), OTHER: plot(OTHER)}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{base}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


# What the Cell Plot draws: its points (legend-only traces of large-plot mode have one null point and are left
# out), their least and greatest distance from the origin (A's lie on the unit circle, B's fill the square), the
# dataset it was drawn for, and whether it is in large-plot mode.
DRAWN = """(pid) => {
  const gd = document.querySelector(`.tile[data-tile-id="${pid}"] .js-plotly-plot`);
  if (!gd || !gd._fullData || !gd._fullLayout) return null;
  let n = 0, lo = Infinity, hi = 0;
  for (const t of gd._fullData) {
    if (!t.x || t.x.length < 2 || /Focused/.test(t.name || '')) continue;
    n += t.x.length;
    for (let i = 0; i < t.x.length; i++) {
      const r = Math.hypot(t.x[i], t.y[i]);
      if (r < lo) lo = r;
      if (r > hi) hi = r;
    }
  }
  return {n, lo, hi, dataset: gd.__azDrawnDataset || null, large: gd.__isLarge === true, data: gd.data};
}"""


def _drawn(page, pid=PLOT):
    s = page.evaluate(f"(pid) => {{ const s = ({DRAWN})(pid); if (s) delete s.data; return s; }}", pid)
    return s


def _wait_drawn(page, store, n, large, timeout=60_000):
    """Until the Cell Plot shows `n` points of `store` (A's on the circle, B's across the square)."""
    circle = store.endswith("a.zarr")
    try:
        page.wait_for_function(
            f"""([pid, store, n, large, circle]) => {{
                const s = ({DRAWN})(pid);
                if (!s || s.n !== n || s.dataset !== store || s.large !== large) return false;
                return circle ? s.lo > 0.99 && s.hi < 1.01 : s.lo < 0.5 && s.hi > 1.2;
            }}""", arg=[PLOT, store, n, large, circle], timeout=timeout)
    except Exception:
        pytest.fail(f"the Cell Plot does not show the {n:,} cells of {os.path.basename(store)}: {_drawn(page)}")


def _choose_size(page, n):
    page.click("#subset-button")
    page.wait_for_selector("#subset-modal.show, .modal.show #subset-apply", timeout=10_000)
    if not page.is_checked("#subset-enabled"):
        page.check("#subset-enabled")
    if page.is_checked("#subset-n-all"):
        page.uncheck("#subset-n-all")
    page.fill("#subset-n", str(n))
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.click("#subset-apply")


def test_the_cell_plot_follows_every_switch_and_refresh_beside_a_gene_signature(stores):
    base, a, b = stores
    s = Session(base, width=1500, height=900)
    page = s.page
    try:
        page.goto(_link(base, a))
        page.wait_for_selector(f".tile[data-tile-id='{SIGNATURE}']", timeout=60_000)
        _wait_drawn(page, a, N_A, large=False)

        # another dataset: the Cell Plot draws its cells (large-plot mode), not the first dataset's
        open_dataset(page, b)
        _wait_drawn(page, b, N_B, large=True)

        # a subset of it, and a panel closed
        _choose_size(page, SIZE)
        _wait_drawn(page, b, SIZE, large=True)
        page.locator(f".tile[data-tile-id='{OTHER}'] .tile-close").first.click()
        page.wait_for_function("(id) => !document.querySelector(`.tile[data-tile-id=\"${id}\"]`)", arg=OTHER)

        # back: the first dataset's cells (every one: the size chosen is more than it has)
        open_dataset(page, a)
        _wait_drawn(page, a, N_A, large=False)

        # the header's Refresh reads the dataset again and draws it again
        page.evaluate(f"""(pid) => {{
            const gd = document.querySelector(`.tile[data-tile-id="${{pid}}"] .js-plotly-plot`);
            window.__drawnBeforeRefresh = gd.data;
        }}""", PLOT)
        page.click("#refresh-dataset")
        page.wait_for_function(f"""(pid) => {{
            const s = ({DRAWN})(pid);
            return !!s && s.data !== window.__drawnBeforeRefresh;
        }}""", arg=PLOT, timeout=60_000)
        _wait_drawn(page, a, N_A, large=False)
        assert s.errors == [], s.errors
    finally:
        s.close()
