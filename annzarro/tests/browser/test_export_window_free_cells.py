"""The app's Export of the Cell-Gene Plot over cells (Box, Violin and Swarm: the 0.9.1 mode) and of the server's boxes above the matrix
limit does not depend on the window (design-091 Amendment 4, G2b; the operator's rule: GUI Export is the same from any window).

Three sets are loaded as a user loads them (all panels open) in windows of 1600 x 1000, 900 x 700 and 2560 x 1440, and each plot is
exported through the Export button's own function (`annzarroExport`); the picture and the recipe must be the same from the three windows:

  over cells        Gene, over cells (`boxes: gene_cells`): box, violin, swarm
  groups' cells     Group, over cells (`boxes: group_cells`): box, violin, swarm
  server boxes      Gene, over groups on a server whose matrix limit is below the plot (`matrix_values: 20`): box, violin, swarm

The store is the grouping fixture of test_cell_gene_panel.py (1,200 cells, 6 cell types, 40 genes), small enough to run in seconds; the server's
limit is lowered by configuration, as test_cell_gene_box_beyond_limit.py does.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_box_cells import _serve_limits  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import GENES, S1, served  # noqa: E402,F401  (fixture: the grouping store)
from annzarro.tests.browser.test_export_window_free import WINDOWS, _split  # noqa: E402
from annzarro.tests.browser.test_export_window_free_groups import CTYPE, EXPORT, _gene, _link  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

MODES = ("box", "violin", "swarm")


def _set(tag, boxes, genes, **extra):
    """A panel's id is its type and one word: `cell-gene-<tag><mode>`."""
    configs = {f"cell-gene-{tag}{m}": _gene(f"cell-gene-{tag}{m}", mode=m, boxes=boxes, **extra) for m in MODES}
    configs[S1] = {"id": S1, "title": "Markers", "genes": genes}
    return configs


OVER_CELLS = _set("gc", "gene_cells", GENES[:3])
GROUPS_CELLS = _set("pc", "group_cells", GENES[:3])
SERVER_BOXES = _set("sb", "gene_groups", GENES[:6])

# every plot is ready and has drawn its boxes, violins or swarm points, and nothing automatic is pending
DRAWN = """(ids) => ids.every((id) => { const t = document.querySelector(`.tile[data-tile-id="${id}"]`);
    const panel = t && t.querySelector('.cgene-panel'); const g = t && t.querySelector('.js-plotly-plot');
    return !!(panel && panel.dataset.state === 'ready' && g && g._fullLayout && g.data
        && g.data.some((d) => ['boxes', 'violins', 'swarm points'].includes(d.name))); })
    && JSON.parse(window.annzarroPlotState()).pending === 0 && !JSON.parse(window.annzarroPlotState()).loading"""


def _files(root_store, configs):
    root, store = root_store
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
def over_cells_files(served):
    return _files(served, OVER_CELLS)


@pytest.fixture(scope="module")
def groups_cells_files(served):
    return _files(served, GROUPS_CELLS)


@pytest.fixture(scope="module")
def server_boxes_files(tmp_path_factory):
    proc, root, store = _serve_limits(tmp_path_factory, "limits:\n  matrix_values: 20\n")
    try:
        yield _files((root, store), SERVER_BOXES)
    finally:
        proc.terminate()
        proc.wait(10)


def _same(files, pid, part):
    values = {w: _split(f[pid])[part] for w, f in files.items()}
    base = values[WINDOWS[0]]
    for window in WINDOWS[1:]:
        assert values[window] == base, f"{pid}: the {'picture' if part == 0 else 'recipe'} from {window} differs from {WINDOWS[0]}"


@pytest.mark.parametrize("part", [0, 1], ids=["picture", "recipe"])
@pytest.mark.parametrize("mode", MODES)
def test_gene_over_cells_exports_the_same_from_any_window(over_cells_files, mode, part):
    _same(over_cells_files, f"cell-gene-gc{mode}", part)


@pytest.mark.parametrize("part", [0, 1], ids=["picture", "recipe"])
@pytest.mark.parametrize("mode", MODES)
def test_group_over_cells_exports_the_same_from_any_window(groups_cells_files, mode, part):
    _same(groups_cells_files, f"cell-gene-pc{mode}", part)


@pytest.mark.parametrize("part", [0, 1], ids=["picture", "recipe"])
@pytest.mark.parametrize("mode", MODES)
def test_server_boxes_above_the_matrix_limit_export_the_same_from_any_window(server_boxes_files, mode, part):
    _same(server_boxes_files, f"cell-gene-sb{mode}", part)
