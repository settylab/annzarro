""""Save Python" of a plot, run as saved, makes the picture of the plot's own Export button.

One view with every plot kind, filtered and coloured through other panels, is opened as a user opens it. For each plot the real
buttons are pressed: **Save Python**, then **PNG**. The saved file is run as it is, and its PNG is compared with the button's.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import ast
import base64
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro import export  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import GENES, served  # noqa: E402,F401  (fixture: the grouping store)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.integration.test_export_headless import split_recipe  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
CELLS, GENE_ROWS, GROUPING, SIG = "cell-table-T", "gene-table-G", "cell-grouping-G", "gene-signature-S"
UNRELATED = ["cell-table-Z", "gene-signature-Z"]
TITLE = 'Zellen "é" \\ 細胞\nsecond line \u2028 ${x} \'\'\''


def _obs(key):
    return {"type": "obs", "key": key, "column": ""}


def _is(column, prefix, condition, value):
    return {"logic": "AND", "criteria": [{"condition": condition, "data": column, "origData": f"{prefix}_{column}_main", "type": "string",
                                          "value": [value]}]}


def _size(**more):
    return {"exportWidth": 700, "exportHeight": 500, **more}


FILTERED = {"tableFilter": CELLS, "removeNonTableEntries": True}
#: plot -> (its settings, the panels of the view it reads)
PLOTS = {
    "cell-plot-2d": ({"title": TITLE, "x": _obs("depth"), "y": _obs("score"), "z": None,
                      "color": {"type": "cell-group", "key": GROUPING, "column": ""}, **FILTERED, **_size()}, {CELLS, GROUPING}),
    "cell-plot-3d": ({"x": _obs("depth"), "y": _obs("score"), "z": _obs("signed"),
                      "color": {"type": "gene-score", "key": SIG, "column": "zscore_mean"}, **_size(exportTransparent=False)}, {SIG}),
    "gene-plot-G": ({"x": {"type": "layer", "key": "logged", "column": "CELL0000"}, "y": {"type": "layer", "key": "logged", "column": "CELL0001"},
                     "z": None, "color": {"type": "var", "key": "gene_name", "column": ""}, "tableFilter": GENE_ROWS,
                     "removeNonTableEntries": True, **_size(scaleExport=False)}, {GENE_ROWS}),
    # no size of its own: Export takes the size on screen, and the file has to say it
    "cell-gene-C": ({"version": 1, "mode": "dots", "cellAxis": {"type": "cell-group", "key": GROUPING},
                     "sections": [{"source": SIG, "rows": "genes"}], "color": {"stat": "mean", "layer": "logged"},
                     "size": {"stat": "fraction_of_cells", "layer": "logged"}}, {GROUPING, SIG}),
    "cell-gene-V": ({"version": 1, "mode": "violin", "boxes": "gene_cells", "box": {"violinPoints": "all"}, "sections": [{"gene": GENES[0]}, {"gene": GENES[1]}],
                     "color": {"stat": "mean", "layer": "logged"}}, set()),
    "cell-count-N": ({"version": 1, "mode": "bar", "x": {"source": {"type": "table", "key": CELLS}},
                      "split": {"source": {"type": "cell-group", "key": GROUPING}}}, {CELLS, GROUPING}),
}
OTHERS = {
    CELLS: {"columns": [_obs("condition")], "searchBuilderConfig": _is("condition", "obs", "=", "treated")},
    GENE_ROWS: {"columns": [{"type": "var", "key": "gene_name", "column": ""}],
                "searchBuilderConfig": _is("gene_name", "var", "contains", "GENE00")},
    GROUPING: {"version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]},
    SIG: {"genes": GENES[:6]},
    UNRELATED[0]: {"columns": [_obs("sample")]},
    UNRELATED[1]: {"genes": GENES[20:25]},
}
OPEN = [*PLOTS, CELLS, GENE_ROWS]

DRAWN = """(ids) => ids.every((id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return !!(g && g._fullLayout && g.data && g.data.length); })
    && JSON.parse(window.annzarroPlotState()).pending === 0 && !JSON.parse(window.annzarroPlotState()).loading"""
POPOVER = "[data-popover='plot-options']"


def _link(root, store):
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in OPEN]
    row = lambda part: {"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 / len(part)}] * len(part), "children": part}
    tree = {"type": "split", "direction": "vertical", "panes": [{"percentage": 34}, {"percentage": 33}, {"percentage": 33}],
            "children": [row(tiles[:3]), row(tiles[3:5]), row(tiles[5:])]}
    configs = {pid: {"id": pid, **config} for pid, config in [*((p, c) for p, (c, _) in PLOTS.items()), *OTHERS.items()]}
    view = {"v": 1, "constants": {"focusedGene": GENES[2], "focusedCell": "CELL0007"},
            "layout": {"v": 1, "hierarchy": [tree], "controlState": {i: True for i in OPEN}, "panelConfigs": configs}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def view_of(script):
    """The view the file holds."""
    literal = re.search(r"^VIEW = json\.loads\((.*)\)  # this plot's view$", script, re.M).group(1)
    return json.loads(ast.literal_eval(literal))["view"]


def run(script, folder):
    """The file run as saved; the one PNG it wrote."""
    folder.mkdir()
    (folder / "plot.py").write_text(script, encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(REPO) + os.pathsep + os.environ.get("PYTHONPATH", ""),
               ANNZARRO_BROWSER=export.find_browser().path)
    proc = subprocess.run([sys.executable, "plot.py"], cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8", timeout=600)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    written = list((folder / "figures").iterdir())
    assert len(written) == 1, written
    return written[0].read_bytes()


@pytest.fixture(scope="module")
def saved(served):
    """{plot: {"script", "copied", "png"}}: what the two buttons of each plot gave."""
    root, store = served
    out = {}
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=export.find_browser().path,
                                    args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--force-color-profile=srgb",
                                          "--disable-lcd-text", "--font-render-hinting=none"])
        try:
            context = browser.new_context(viewport={"width": 1800, "height": 1400}, accept_downloads=True)
            context.grant_permissions(["clipboard-read", "clipboard-write"], origin=root)
            page = context.new_page()
            page.goto(_link(root, store))
            for pid in PLOTS:            # a plot below the window is drawn when it is seen
                page.locator(f".tile[data-tile-id='{pid}']").evaluate("(tile) => tile.scrollIntoView({ block: 'end' })")
                until(page, DRAWN, [pid], timeout=180)
            until(page, DRAWN, list(PLOTS), timeout=180)
            for pid in PLOTS:
                page.locator(f".tile[data-tile-id='{pid}']").get_by_role("button", name=re.compile("Plot options")).first.click()
                pop = page.locator(POPOVER)
                with page.expect_download() as script:
                    pop.locator("[data-python='save']").click()
                pop.locator("[data-python='copy']").click()
                until(page, "(s) => /Python copied/.test(document.querySelector(s + ' .az-pop-python-note').textContent)", POPOVER)
                copied = page.evaluate("() => navigator.clipboard.readText()")
                with page.expect_download(timeout=120000) as png:
                    pop.locator(".az-pop-export-btn[data-format='png'][data-how='full']").click()
                assert script.value.suggested_filename == f"{pid}.py"
                out[pid] = {"script": Path(script.value.path()).read_text(encoding="utf-8"), "copied": copied,
                            "png": Path(png.value.path()).read_bytes(), "store": store}
                page.keyboard.press("Escape")
                page.locator(POPOVER).wait_for(state="detached")
        finally:
            browser.close()
    return out


@pytest.mark.parametrize("pid", list(PLOTS))
def test_the_saved_file_draws_the_picture_of_the_export_button(saved, tmp_path, pid):
    got = saved[pid]
    theirs, button = split_recipe(got["png"], "png")
    ours, mine = split_recipe(run(got["script"], tmp_path / "run"), "png")
    assert ours == theirs
    # the same filter, colours and settings: every panel the file holds is as the button's figure records it
    whole = button["panel_set"]["view"]
    cut = view_of(got["script"])
    reads = PLOTS[pid][1]
    assert set(cut["layout"]["panelConfigs"]) == {pid, *reads}
    for panel in cut["layout"]["panelConfigs"]:
        theirs_config = dict(whole["layout"]["panelConfigs"][panel])
        # an automatic size or opacity is worked out again when drawn: the figure records what it was drawn with, the file may not
        for automatic, drawn in (("autoPointSize", "pointSize"), ("autoPointOpacity", "pointOpacity")):
            if theirs_config.get(automatic) and drawn not in cut["layout"]["panelConfigs"][panel]:
                del theirs_config[drawn]
        assert cut["layout"]["panelConfigs"][panel] == theirs_config, panel
    assert cut["constants"] == whole["constants"] and cut.get("subset") == whole.get("subset")
    assert mine["export"] == button["export"]


@pytest.mark.parametrize("pid", list(PLOTS))
def test_copy_and_save_give_one_file_with_the_path_of_this_computers_dataset(saved, pid):
    got = saved[pid]
    assert got["copied"] == got["script"]
    assert got["script"].isascii()
    assert f"DATASET = {ascii(os.path.abspath(got['store']))}  #" in got["script"]


def test_the_comparison_sees_a_filter_that_is_lost(saved, tmp_path):
    """The control: the same file without the table filter draws another picture."""
    got = saved["cell-plot-2d"]
    view = view_of(got["script"])
    view["layout"]["panelConfigs"]["cell-plot-2d"]["tableFilter"] = "none"
    changed = re.sub(r"^VIEW = .*$", lambda _: f"VIEW = json.loads({ascii(json.dumps({'name': 'figure', 'view': view}))})", got["script"],
                     flags=re.M)
    assert split_recipe(run(changed, tmp_path / "run"), "png")[0] != split_recipe(got["png"], "png")[0]
