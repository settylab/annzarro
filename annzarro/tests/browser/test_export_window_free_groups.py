"""The app's Export of the Cell-Gene and Count Plots does not depend on the window (design-091 Amendment 4, G2b; the operator's rule:
GUI Export is the same from any window for every plot).

Two sets are loaded as a user loads them (all panels open) in windows of 1600 x 1000, 900 x 700 and 2560 x 1440, and each plot is
exported through the Export button's own function (`annzarroExport`); the picture and the recipe of a plot must be the same from the
three windows:

  Cell-Gene Plot   dots, heatmap, box, violin, swarm
  Count Plot       bars, heatmap, hist2d

The store is the grouping fixture of test_cell_gene_panel.py (1,200 cells, 40 genes).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import GENES, S1, served  # noqa: E402,F401  (fixture: the grouping store)
from annzarro.tests.browser.test_export_window_free import WINDOWS, _split  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

CTYPE = {"type": "obs", "key": "cell_type"}


def _gene(pid, **fields):
    return {"id": pid, "title": pid, "version": 1, "mode": "dots", "cellAxis": CTYPE, "sections": [{"source": S1, "rows": "genes"}],
            "color": {"stat": "mean", "layer": "logged"}, "size": {"stat": "fraction_of_cells", "layer": "logged"}, **fields}


GENE_SET = {
    "cell-gene-dots": _gene("cell-gene-dots"),
    "cell-gene-heatmap": _gene("cell-gene-heatmap", mode="heatmap"),
    "cell-gene-box": _gene("cell-gene-box", mode="box", boxes="gene_groups"),
    "cell-gene-violin": _gene("cell-gene-violin", mode="violin", boxes="gene_groups"),
    "cell-gene-swarm": _gene("cell-gene-swarm", mode="swarm"),
    S1: {"id": S1, "title": "Markers", "genes": GENES[:4]},          # a closed panel: the rows' source
}
COUNT_SET = {
    "cell-count-bars": cc._count("cell-count-bars", "Bars", mode="bar", x=cc.CELL_TYPE),
    "cell-count-heatmap": cc._count("cell-count-heatmap", "Heatmap", mode="heatmap", x=cc.CELL_TYPE, y=cc.CONDITION),
    "cell-count-hist2d": cc._count("cell-count-hist2d", "Hist2d", mode="hist2d", x={"source": {"type": "obs", "key": "depth"}},
                                   y={"source": {"type": "obs", "key": "score"}}),
}


def _link(root, store, configs):
    ids = [i for i in configs if i != S1]
    tile = lambda i: {"type": "tile", "id": i, "controlsVisible": True}
    first, rest = ids[:3], ids[3:]
    rows = [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 / len(r)}] * len(r), "children": [tile(i) for i in r]}
            for r in (first, rest) if r]
    root_node = rows[0] if len(rows) == 1 else {"type": "split", "direction": "vertical", "panes": [{"percentage": 50}, {"percentage": 50}],
                                                "children": rows}
    layout = {"v": 1, "hierarchy": [root_node], "controlState": {i: True for i in ids}, "panelConfigs": configs}
    enc = base64.urlsafe_b64encode(json.dumps({"v": 1, "layout": layout}).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


# every plot panel is ready and drawn, and nothing automatic is pending
DRAWN = """(ids) => ids.every((id) => { const t = document.querySelector(`.tile[data-tile-id="${id}"]`);
    const panel = t && t.querySelector('.cgene-panel, .ccnt-panel'); const g = t && t.querySelector('.js-plotly-plot');
    return !!(panel && panel.dataset.state === 'ready' && g && g._fullLayout && g.data && g.data.length); })
    && JSON.parse(window.annzarroPlotState()).pending === 0 && !JSON.parse(window.annzarroPlotState()).loading"""
EXPORT = "([id, format]) => window.annzarroExport(id, format)"


def _files(served, configs):
    root, store = served
    ids = [i for i in configs if i != S1]
    out = {}
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for width, height in WINDOWS:
                context = browser.new_context(viewport={"width": width, "height": height})
                page = context.new_page()
                page.goto(_link(root, store, configs))
                until(page, DRAWN, ids, timeout=120)
                out[(width, height)] = {pid: page.evaluate(EXPORT, [pid, "svg"]) for pid in ids}
                context.close()
        finally:
            browser.close()
    return out


@pytest.fixture(scope="module")
def gene_files(served):
    return _files(served, GENE_SET)


@pytest.fixture(scope="module")
def count_files(served):
    return _files(served, COUNT_SET)


def _same(files, pid, part):
    values = {w: _split(f[pid])[part] for w, f in files.items()}
    base = values[WINDOWS[0]]
    for window in WINDOWS[1:]:
        assert values[window] == base, f"{pid}: the {'picture' if part == 0 else 'recipe'} from {window} differs from {WINDOWS[0]}"


@pytest.mark.parametrize("part", [0, 1], ids=["picture", "recipe"])
@pytest.mark.parametrize("pid", [i for i in GENE_SET if i != S1])
def test_a_cell_gene_plot_exports_the_same_from_any_window(gene_files, pid, part):
    _same(gene_files, pid, part)


@pytest.mark.parametrize("part", [0, 1], ids=["picture", "recipe"])
@pytest.mark.parametrize("pid", list(COUNT_SET))
def test_a_count_plot_exports_the_same_from_any_window(count_files, pid, part):
    _same(count_files, pid, part)
