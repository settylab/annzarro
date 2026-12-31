""""Save plain Python" of a Cell Plot, run as saved, draws what the page drew: the same points per group, the same names, the same titles.

The store has group names that a file or matplotlib would read as something else, and one group the user has hidden. The real button is
pressed, the saved file is run without AnnZarro's help (server/test_plain_python.py's runner reads the figure back), and each group's points
and color are compared with the page's own traces. ``ANNZARRO_SHOTS`` names a folder for pictures of the two pairs of buttons.

Needs Playwright with Chromium and matplotlib; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import html
import json
import os
import re
import urllib.parse
from pathlib import Path

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

pytest.importorskip("matplotlib", reason="the file that is written draws with matplotlib (the test extra carries it)")

import anndata  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import sparse  # noqa: E402

from annzarro import export  # noqa: E402
from annzarro.tests.browser.test_memory_guard import _serve, until  # noqa: E402
from annzarro.tests.server.test_plain_python import (  # noqa: E402
    COLUMN, EMBEDDING, GENE, HIDDEN, HOSTILE, made, run, sorted_points)

SHOTS = os.environ.get("ANNZARRO_SHOTS")
POPOVER = "[data-popover='plot-options']"
PLOTS = {
    "cell-plot-groups": {"color": {"type": "obs", "key": COLUMN, "column": "", "hiddenLevels": [HIDDEN]}},
    "cell-plot-gene": {"color": {"type": "layer", "key": "X", "column": "", "locked": False}},       # follows the focused gene
}
DRAWN = """(ids) => ids.every((id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return !!(g && g._fullLayout && g.data && g.data.length); })
    && JSON.parse(window.annzarroPlotState()).pending === 0 && !JSON.parse(window.annzarroPlotState()).loading"""
TRACES = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const ring = g.data.find((t) => t.name === 'Focused cell');
    return { ring: ring ? { at: [ring.x[0], ring.y[0]], size: ring.marker.size } : null, x: g._fullLayout.xaxis.title.text, size: g.data.find((t) => t.x.length && t.x[0] !== null).marker.size,
        traces: g.data.filter((t, i) => g._fullData[i].visible === true && t.x.length && t.x[0] !== null
            && (t._azName !== undefined || t.marker.colorscale)).map((t) => ({ name: t._azName, missing: !!t._azMissing,
            color: t.marker.color && !t.marker.color.length ? null : t.marker.color, scale: !!t.marker.colorscale,
            points: Array.from(t.x, (v, i) => [v, t.y[i]]) })) }; }"""


def _link(root, store):
    ids = list(PLOTS)
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in ids]
    tree = {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}] * 2, "children": tiles}
    configs = {i: {"id": i, "x": {"type": "obsm", "key": EMBEDDING, "column": "0"}, "y": {"type": "obsm", "key": EMBEDDING, "column": "1"},
                   "z": None, **PLOTS[i]} for i in ids}
    view = {"v": 1, "constants": {"focusedGene": GENE},
            "layout": {"v": 1, "hierarchy": [tree], "controlState": {i: True for i in ids}, "panelConfigs": configs}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    """{plot: {"page": its traces, "script", "note"}}."""
    folder = tmp_path_factory.mktemp("plaindata")
    path, _ = made(folder, "p.zarr")
    root, proc = _serve(tmp_path_factory, data_dir=str(folder))
    out = {}
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=export.find_browser().path, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                for width, height in ((1440, 900), (390, 844)) if SHOTS else ((1440, 900),):
                    context = browser.new_context(viewport={"width": width, "height": height}, accept_downloads=True)
                    page = context.new_page()
                    page.goto(_link(root, str(path)))
                    for pid in PLOTS:
                        page.locator(f".tile[data-tile-id='{pid}']").evaluate("(tile) => tile.scrollIntoView({ block: 'end' })")
                        until(page, DRAWN, [pid], timeout=180)
                    for pid in PLOTS:
                        tile = page.locator(f".tile[data-tile-id='{pid}']")
                        tile.evaluate("(tile) => tile.scrollIntoView({ block: 'start' })")
                        tile.get_by_role("button", name="Plot options").first.click()
                        pop = page.locator(POPOVER)
                        if SHOTS:
                            pop.locator("[data-plain-python='save']").scroll_into_view_if_needed()
                            page.screenshot(path=os.path.join(SHOTS, f"plain-python-{width}-{pid}.png"))
                        assert "and the name of the focused cell" in pop.inner_text()
                        with page.expect_download() as download:
                            pop.locator("[data-plain-python='save']").click()
                            until(page, "(s) => document.querySelector(s + ' .az-pop-python-note').textContent", POPOVER)
                            said = pop.locator(".az-pop-python-note").inner_text()
                            assert said.startswith("Saved "), said
                            # the file holds no view: the notice about what a figure holds would be untrue
                            assert page.get_by_text("The figure file holds more than the picture").count() == 0
                        assert download.value.suggested_filename == f"{pid}_plain.py"
                        out[pid] = {"page": page.evaluate(TRACES, pid), "script": Path(download.value.path()).read_text(encoding="utf-8")}
                        page.keyboard.press("Escape")
                        page.locator(POPOVER).wait_for(state="detached")
                    # what Export draws at its own size: automatic point size and opacity are not those of the screen. After every
                    # plain save, for a figure file raises the notice that those must not
                    for pid in PLOTS:
                        tile = page.locator(f".tile[data-tile-id='{pid}']")
                        tile.evaluate("(tile) => tile.scrollIntoView({ block: 'start' })")
                        tile.get_by_role("button", name="Plot options").first.click()
                        with page.expect_download(timeout=120000):
                            page.locator(POPOVER).locator(".az-pop-export-btn[data-format='png'][data-how='full']").click()
                        out[pid]["export"] = page.evaluate("(id) => document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).__azExportStyle", pid)
                        page.keyboard.press("Escape")
                        page.locator(POPOVER).wait_for(state="detached")
                    context.close()
            finally:
                browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    return out


def test_each_group_holds_the_pages_points_under_the_pages_name(saved, tmp_path):
    got = saved["cell-plot-groups"]
    assert HIDDEN not in got["script"] and ascii(HIDDEN) not in got["script"]
    figure, said = run(got["script"], tmp_path / "run", name="cell-plot-groups")
    assert "UserWarning" not in said, said
    theirs = {("NA" if t["missing"] else t["name"]): t["points"] for t in got["page"]["traces"]}
    assert set(theirs) == {*HOSTILE, "NA"}, "control: the page shows every group but the hidden one"
    assert sorted(figure["legend"]) == sorted(theirs)
    assert figure["legend"][-1] == "NA", "the cells without a group are listed last, as on the page"
    assert figure["x"] == got["page"]["x"]
    ours = dict(zip(figure["legend"], figure["points"]))
    for name in theirs:
        assert sorted_points(ours[name]) == sorted_points(theirs[name]), name


def test_a_gene_colour_is_the_pages_values_at_the_pages_points(saved, tmp_path):
    got = saved["cell-plot-gene"]
    figure, _ = run(got["script"], tmp_path / "run", name="cell-plot-gene")
    trace = next(t for t in got["page"]["traces"] if t["scale"])
    assert sorted_points(figure["points"][0]) == sorted_points(trace["points"])
    by_point = lambda points, values: sorted(zip(np.round(np.asarray(points, dtype=float), 5).tolist(), values))     # noqa: E731
    assert by_point(figure["points"][0], figure["values"][0]) == by_point(trace["points"], trace["color"])


@pytest.mark.parametrize("plot", list(PLOTS))
def test_the_point_size_and_opacity_are_those_of_the_export(saved, plot):
    got = saved[plot]
    written = {name: float(re.search(rf"^{name} = (.+)$", got["script"], re.M)[1]) for name in ("POINT_SIZE", "OPACITY")}
    assert written == pytest.approx({"POINT_SIZE": got["export"]["pointSize"], "OPACITY": got["export"]["pointOpacity"]}, abs=0.006)


def test_the_legend_title_is_the_column_and_nothing_of_the_pages_markup(saved):
    assert f"\nCOLOR_TITLE = {ascii(COLUMN)}\n" in saved["cell-plot-groups"]["script"]


@pytest.mark.parametrize("plot", list(PLOTS))
def test_the_ring_around_the_focused_cell_is_the_pages(saved, tmp_path, plot):
    got = saved[plot]
    ring = got["page"]["ring"]
    assert ring, "control: the page opens with the focused cell ringed"
    figure, _ = run(got["script"], tmp_path / "run", name=plot)
    assert sorted_points(figure["points"][-1]) == sorted_points([ring["at"]])
    size = float(re.search(r"^RING_SIZE = (.+)$", got["script"], re.M)[1])
    assert size == pytest.approx(ring["size"] * got["export"]["pointSize"] / got["page"]["size"], abs=0.02)


TWINS = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const ring = g.data.find((t) => (t.meta === 'az-focus' || t.meta === 'focused-ring') && t.x && t.x.length);
    const points = g.data.find((t) => t.marker && t.marker.colorscale);
    return { ring: ring ? [ring.x[0], ring.y[0]] : null, points: Array.from(points.x, (v, i) => [v, points.y[i]]), color: Array.from(points.marker.color) }; }"""


def test_of_two_cells_or_genes_of_one_name_the_file_takes_the_pages(tmp_path_factory, tmp_path):
    folder = tmp_path_factory.mktemp("twins")
    rng = np.random.default_rng(3)
    cells, genes = [f"c{i}" for i in range(300)], [f"g{i}" for i in range(40)]
    cells[10] = cells[200] = "twin"
    genes[3] = genes[20] = "pair"
    data = anndata.AnnData(X=rng.normal(size=(300, 40)).astype("float32"), obs=pd.DataFrame(index=cells), var=pd.DataFrame(index=genes))
    data.obsm["X_umap"] = rng.normal(size=(300, 2)).astype("float32")
    data.varm["PCs"] = rng.normal(size=(40, 2)).astype("float32")
    with anndata.settings.override(zarr_write_format=2, allow_write_nullable_strings=True):
        data.write_zarr(folder / "twins.zarr")

    def config(pid, slot, key, name):
        axes = {a: {"type": slot, "key": key, "column": str(n)} for n, a in enumerate("xy")}
        return {"id": pid, **axes, "z": None, "color": {"type": "layer", "key": "X", "column": name, "locked": True}}

    configs = {"cell-plot-1": config("cell-plot-1", "obsm", "X_umap", "pair"), "gene-plot-1": config("gene-plot-1", "varm", "PCs", "twin")}
    tree = {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}] * 2,
            "children": [{"type": "tile", "id": i, "controlsVisible": True} for i in configs]}
    view = {"v": 1, "constants": {"focusedCell": "twin", "focusedGene": "pair"},
            "layout": {"v": 1, "hierarchy": [tree], "controlState": {i: True for i in configs}, "panelConfigs": configs}}
    link = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    words = {"cell-plot-1": "and the name of the focused cell:",
             "gene-plot-1": "and the names of the focused gene and of the cell whose values it shows:"}
    root, proc = _serve(tmp_path_factory, data_dir=str(folder))
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=export.find_browser().path, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
                page = context.new_page()
                page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(folder / 'twins.zarr'), safe='/')}#view={link}")
                for pid in configs:
                    until(page, DRAWN, [pid], timeout=180)
                got = {}
                for pid in configs:
                    page.locator(f".tile[data-tile-id='{pid}']").get_by_role("button", name="Plot options").first.click()
                    pop = page.locator(POPOVER)
                    with page.expect_download() as download:
                        pop.locator("[data-plain-python='save']").click()
                    assert words[pid] in pop.inner_text(), pop.inner_text()
                    got[pid] = (page.evaluate(TWINS, pid), Path(download.value.path()).read_text(encoding="utf-8"))
                    page.keyboard.press("Escape")
                    pop.wait_for(state="detached")
            finally:
                browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    by_point = lambda points, values: sorted(zip(np.round(np.asarray(points, dtype=float), 5).tolist(), values))     # noqa: E731
    for pid, (theirs, script) in got.items():
        figure, _ = run(script, tmp_path / pid, name=pid)
        assert theirs["ring"], pid
        assert figure["points"][-1] == [pytest.approx(theirs["ring"], abs=1e-5)], pid
        ours = by_point(figure["points"][0], figure["values"][0])
        assert [v for _, v in ours] == pytest.approx([v for _, v in by_point(theirs["points"], theirs["color"])], abs=1e-6), pid


# one plot per setting or kind of column: (the panel's settings, the reason it is refused, or None where it is written)
def _obs(key, **more):
    return {"type": "obs", "key": key, "column": "", **more}


def _gene(**more):
    return {"type": "layer", "key": "X", "column": "g1", "locked": True, **more}


ZOOM = {"xrange": [0, 1], "yrange": [0, 1]}
SETTINGS = {
    "a gradient": ({"color": _obs("depth"), "colorScale": "Viridis"}, None),
    "a reversed scale": ({"color": _obs("depth"), "colorScale": "Viridis", "colorReversed": True}, None),
    "a centered scale": ({"color": _obs("depth"), "colorScale": "RdBu", "centeringActive": True}, None),
    "a range set": ({"color": _obs("depth"), "colorMin": 0, "colorMax": 1, "colorRangeUnits": "data"}, None),
    "a column of whole numbers": ({"color": _obs("count")}, None),
    "a gene as color": ({"color": _gene()}, None),
    "a gene as axis": ({"color": _obs("few"), "y": _gene()}, None),
    "a column of whole numbers as axis": ({"color": _obs("few"), "x": _obs("count")}, None),
    "no color": ({"color": {"type": "none", "key": "", "column": ""}}, None),
    "flipped axes": ({"color": _obs("few"), "flipX": True, "flipY": True}, None),
    "zoomed": ({"color": _obs("few"), "viewport2D": ZOOM}, None),
    "zoomed and flipped": ({"color": _obs("few"), "viewport2D": ZOOM, "flipX": True}, None),
    "a zoom of other axes": ({"color": _obs("few"), "viewport2D": {"xrange": [100, 200], "yrange": [100, 200], "axes": "other"}}, None),
    "equal aspect": ({"color": _obs("few"), "equalAspect": True}, None),
    "no ring and no legend": ({"color": _obs("few"), "highlightFocusedCell": False, "showLegend": False}, None),
    "a gradient without its color bar": ({"color": _obs("depth"), "showLegend": False}, None),
    "no legend title": ({"color": _obs("few"), "showLegendTitle": False}, None),
    "a column of words": ({"color": _obs("words")}, None),
    "words, no value hidden": ({"color": _obs("words"), "hideNaN": True}, None),
    "a column of text": ({"color": _obs("strings")}, None),
    "true and false": ({"color": _obs("flags")}, None),
    "whole numbers as groups": ({"color": _obs("ints")}, None),
    "numbers as groups": ({"color": _obs("floats")}, None),
    "short numbers as groups": ({"color": _obs("floats32")}, None),
    "a group hidden": ({"color": _obs("few", hiddenLevels=["b"])}, None),
    "a group with the ring's name": ({"color": _obs("ringname")}, None),
    "a group with the ring's name, no ring": ({"color": _obs("ringname"), "highlightFocusedCell": False}, None),
    "cells without a value hidden": ({"color": _obs("naword", hiddenLevels=["NA (no value)"])}, None),
    "a group NA beside cells without a value": ({"color": _obs("naword")}, None),
    "the outermost without a value, taken away": ({"color": _obs("naword"), "hideNaN": True}, None),
    "the outermost without a number, taken away": ({"color": _obs("gaps"), "hideNaN": True}, None),
    "axes taken away": ({"color": _obs("few"), "showAxisLines": False, "showAxisLabels": False, "showAxisTitles": False,
                         "showTickMarks": False, "showZeroLines": True}, None),
    "a title typed": ({"color": _obs("few"), "xaxisTitle": 'My <b>x</b> & $a$'}, None),
    "numbers far from one": ({"color": _obs("tiny")}, "very large or very small"),
    "seventy groups": ({"color": _obs("many")}, "more than 64 groups"),
    "seventy groups, twenty hidden": ({"color": _obs("many", hiddenLevels=[f"m{i:02d}" for i in range(20)])}, "more than 64 groups"),
    "an axis of groups": ({"color": _obs("few"), "x": _obs("few")}, "the x axis is a column of groups"),
    "a log scale": ({"color": _gene(log=True)}, None),
    "a log scale of a column": ({"color": _obs("depth", log=True)}, None),
    "a log scale with a floor": ({"color": _obs("count", log=True, logFloor=2)}, None),
    "a shortened legend": ({"color": _obs("few"), "legendMax": 2}, "the legend is shortened"),
}
def _for_genes(value):
    """The same settings on a Gene Plot: the genes' columns for the cells', one cell across the genes for one gene across the cells."""
    if not isinstance(value, dict):
        return value
    if value.get("type") == "obs":
        return {**value, "type": "var"}
    if value.get("type") == "layer":
        return {**value, "column": "c1"}
    return {("highlightFocusedGene" if k == "highlightFocusedCell" else k): _for_genes(v) for k, v in value.items()}


# every setting once more on a Gene Plot, and what only a Gene Plot has
SETTINGS.update({f"genes: {case}": (_for_genes(more), why) for case, (more, why) in list(SETTINGS.items())})
SETTINGS.update({
    "genes: two matrices stored in different ways": ({"x": {"type": "layer", "key": "X", "column": "c1", "locked": True},
                                                      "y": {"type": "layer", "key": "sparse", "column": "c2", "locked": True},
                                                      "color": {"type": "var", "key": "few", "column": ""}}, None),
    "genes: a row of gene pairs": ({"color": {"type": "varp", "key": "pairs", "column": "g3", "locked": True}}, None),
})


# all a figure holds, as the page's graph and drawing have it
PAGE = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`), L = g._fullLayout;
    const s = g._fullData.find((t) => t.marker && t.marker.colorscale && t.x && t.x[0] !== null);
    const ring = g.data.find((t) => (t.meta === 'az-focus' || t.meta === 'focused-ring') && t.x && t.x.length);
    const text = (sel) => Array.from(g.querySelectorAll(sel), (t) => t.textContent);
    return { x: L.xaxis.range, y: L.yaxis.range, titles: [L.xaxis.title.text || '', L.yaxis.title.text || ''],
        reversed: !!(s && s.marker.reversescale),
        stops: s ? s.marker.colorscale : null,
        at: s ? (() => { const v = s.marker.color.filter((q) => typeof q === 'number' && isFinite(q)); const lo = s.marker.cmin, hi = s.marker.cmax;
            const f = (q) => Math.min(1, Math.max(0, (q - lo) / (hi - lo))); return [f(v.reduce((a, q) => Math.min(a, q))), f(v.reduce((a, q) => Math.max(a, q)))]; })() : null,
        bar: s && s.marker.showscale !== false ? [s.marker.colorbar.title.text || ''] : [],\n        ticks: s && s.marker.showscale !== false && s.marker.colorbar.tickvals ? Array.from(s.marker.colorbar.ticktext, String) : null,
        legend: L.showlegend ? text('.legendtext') : [],
        legendTitle: L.showlegend ? text('.legendtitletext').join('').replace(/\\u00a0/g, '').trim() : '',
        ring: ring ? [ring.x[0], ring.y[0]] : null,
        groups: g.data.filter((t, i) => g._fullData[i].visible === true && t._azName !== undefined && t.x.length && t.x[0] !== null)
            .map((t) => [String(t._azName), t.x.length, t.marker.color]) }; }"""


@pytest.fixture(scope="module")
def tried(tmp_path_factory):
    """{case: {"said": the line under the buttons, "page": what the plot shows, "script" where one was saved}}."""
    folder = tmp_path_factory.mktemp("settings")
    n, rng = 700, np.random.default_rng(1)
    depth = rng.normal(0.5, 1, n)
    depth[::50] = np.nan
    cat = lambda values: pd.Categorical([values[i % len(values)] for i in range(n)])      # noqa: E731
    obs = pd.DataFrame({"depth": depth, "count": rng.integers(0, 9, n), "few": cat("abc"), "many": cat([f"m{i:02d}" for i in range(70)]),
                        "words": cat(["T", "nan", "B", "NaN", ""]), "floats": cat([1.0, 2.0, 2.5]), "ints": cat([1, 2, 10]),
                        "floats32": pd.Categorical(np.array([[1, 2, 2.5, 0.1][i % 4] for i in range(n)], dtype="float32")),
                        "tiny": cat([1e-7, 1e21, 1e16, 0.5]), "flags": cat([True, False]),
                        "strings": [f"u{i % 4}" for i in range(n)], "ringname": cat(["Focused cell", "Not in table", "z"]),
                        "naword": pd.Categorical([("NA", "B", None)[i % 3] for i in range(n)]),
                        "gaps": np.where(np.arange(n) == 2, np.nan, depth)}, index=[f"c{i}" for i in range(n)])
    data = anndata.AnnData(X=rng.poisson(1, (n, n)).astype("float32"), obs=obs, var=pd.DataFrame(index=[f"g{i}" for i in range(n)]))
    data.obsm["X_umap"] = rng.normal(size=(n, 2)).astype("float32")
    data.obsm["X_umap"][1] = 6, 6           # the frame's corners: a cell of the group "b" of "few" ...
    data.obsm["X_umap"][2] = -6, -6         # ... and one without a value in "naword"
    # the genes hold the same columns, for the same settings on a Gene Plot
    data.var = obs.set_axis([f"g{i}" for i in range(n)])
    data.varm["PCs"] = data.obsm["X_umap"][::-1].copy()
    data.varp["pairs"] = rng.normal(size=(n, n)).astype("float32")
    data.layers["sparse"] = sparse.csr_matrix(data.X)
    data.strings_to_categoricals = lambda *a, **k: None       # keep the column of text as text
    with anndata.settings.override(allow_write_nullable_strings=True):
        data.write_zarr(folder / "s.zarr")
    root, proc = _serve(tmp_path_factory, data_dir=str(folder))
    out = {}
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=export.find_browser().path, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            for case, (more, why) in SETTINGS.items():
                context = browser.new_context(viewport={"width": 1300, "height": 900}, accept_downloads=True)
                page = context.new_page()
                pid = _panel(case)
                slot, key = ("varm", "PCs") if pid.startswith("gene") else ("obsm", "X_umap")
                config = {"id": pid, "x": {"type": slot, "key": key, "column": "0"}, "y": {"type": slot, "key": key, "column": "1"}, "z": None, **more}
                view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": pid, "controlsVisible": True}],
                                           "controlState": {pid: True}, "panelConfigs": {pid: config}}}
                enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
                page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(folder / 's.zarr'), safe='/')}#view={enc}")
                until(page, DRAWN, [pid], timeout=120)
                hide = more.get("color", {}).get("hiddenLevels", []) if pid.startswith("gene") else []
                for name in hide if not why else []:      # a Gene Plot stores no hidden groups: they are hidden by a click in its legend
                    page.locator(f".tile[data-tile-id='{pid}'] .legend .traces", has_text=name).locator(".legendtoggle").click()
                    until(page, "([id, n]) => document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)._fullData.some((t) => t.name === n && t.visible === 'legendonly')",
                          [pid, name])
                got = {"page": page.evaluate(PAGE, pid)}
                page.locator(f".tile[data-tile-id='{pid}']").get_by_role("button", name="Plot options").first.click()
                pop = page.locator(POPOVER)
                noted = "(s) => document.querySelector(s + ' .az-pop-python-note').textContent"
                downloads = []
                page.on("download", lambda d: downloads.append(d))
                pop.locator("[data-plain-python='save']").click()      # a sentence under the buttons, and a file unless refused
                until(page, noted, POPOVER, timeout=120)
                if not why and pop.locator(".az-pop-python-note").inner_text().startswith("Saved"):
                    file = downloads[0] if downloads else page.wait_for_event("download", timeout=60000)
                    got["script"] = Path(file.path()).read_text(encoding="utf-8")
                got["said"] = pop.locator(".az-pop-python-note").inner_text()
                out[case] = got
                context.close()
            browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    return out


def _panel(case):
    return "gene-plot-1" if case.startswith("genes: ") else "cell-plot-1"


def _rgb(color):
    if color.startswith("#"):
        return [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    return [round(float(v)) for v in color[color.index("(") + 1:-1].split(",")[:3]]


def _along(stops, at):
    """The color of a Plotly scale ([[position, color], ...]) at a position from 0 to 1."""
    for (a, low), (b, high) in zip(stops, stops[1:]):
        if a <= at <= b:
            part = (at - a) / (b - a) if b > a else 0
            return [round(u + (v - u) * part) for u, v in zip(_rgb(low), _rgb(high))]
    return _rgb(stops[-1][1])


@pytest.mark.parametrize("case", [c for c, (_, why) in SETTINGS.items() if why])
def test_a_plot_the_file_cannot_draw_is_refused_with_the_reason(tried, case):
    assert tried[case]["said"].startswith("No plain Python for this plot: ") and SETTINGS[case][1] in tried[case]["said"], tried[case]["said"]


@pytest.mark.parametrize("case", [c for c, (_, why) in SETTINGS.items() if not why])
def test_what_is_written_holds_all_the_figure_holds(tried, tmp_path, case):
    got = tried[case]
    assert "script" in got, got["said"]
    figure, said = run(got["script"], tmp_path / "run", name=_panel(case))
    assert "Warning" not in said, said
    page = got["page"]
    plain_case = case.removeprefix("genes: ")
    # the ring, where the page has one: the last thing drawn
    points, faces = figure["points"], figure["faces"]
    if page["ring"]:
        assert points[-1] == [pytest.approx(page["ring"], abs=1e-5)]
        points, faces = points[:-1], faces[:-1]
    # the color bar and its title
    assert figure["bar"] == page["bar"]
    if page["ticks"]:
        assert figure["ticks"] == page["ticks"]
    if plain_case == "a group NA beside cells without a value":
        assert sorted(figure["legend"]) == ["B", "NA", "NA (no value)"]
    if plain_case.startswith("a group with the ring's name"):
        assert sorted(figure["legend"]) == ["Focused cell", "Not in table", "z"], figure["legend"]
        assert bool(page["ring"]) == ("no ring" not in plain_case)
    if plain_case in ("a group hidden", "cells without a value hidden") or "taken away" in plain_case and "outermost" in plain_case:      # the page frames all cells, the hidden ones too
        assert figure["xlim"] == pytest.approx(page["x"], abs=0.1) and figure["ylim"] == pytest.approx(page["y"], abs=0.1)
    # the legend, its title and its lines in the page's order
    hidden = SETTINGS[case][0]["color"].get("hiddenLevels", [])
    assert figure["legend"] == [name for name in page["legend"] if name not in hidden]
    assert "".join(figure["legend_title"]) == page["legendTitle"]
    # the points, group by group, and their colors
    if page["groups"]:
        ours = [(len(p), face) for p, face in zip(points, faces) if len(p)]
        theirs = {name: (count, _rgb(color)) for name, count, color in page["groups"]}
        if figure["legend"]:
            ours = dict(zip(figure["legend"], ours))
            assert {k: n for k, (n, _) in ours.items()} == {k: n for k, (n, _) in theirs.items()}
            for name, (_, face) in ours.items():
                assert face == pytest.approx(theirs[name][1], abs=2), name
        else:
            assert sorted(n for n, _ in ours) == sorted(n for n, _ in theirs.values())
            assert sorted(f for _, f in ours) == sorted(c for _, c in theirs.values())
    elif page["stops"]:
        expected = [_along(page["stops"], 1 - at if page["reversed"] else at) for at in page["at"]]
        assert figure["colors"] == [pytest.approx(color, abs=4) for color in expected]
        assert len(points[0]) > 600
    # axis titles, frame and ranges
    assert [figure["x"], figure["y"]] == [html.unescape(t) for t in page["titles"]]
    assert figure["axes"] == ([False, False, False, 2] if plain_case == "axes taken away" else [True, True, True, 0]), figure["axes"]
    assert (figure["xlim"][0] > figure["xlim"][1]) == (page["x"][0] > page["x"][1])
    assert (figure["ylim"][0] > figure["ylim"][1]) == (page["y"][0] > page["y"][1])
    if plain_case.startswith("zoomed"):
        assert figure["xlim"] == pytest.approx(page["x"], abs=0.02) and figure["ylim"] == pytest.approx(page["y"], abs=0.02)
    if plain_case == "a zoom of other axes":
        assert figure["xlim"][1] < 50, "the page dropped that zoom, so does the file"
    if hidden:      # the frame is that of all points, hidden ones too, as on the page
        shown_all, _ = run(tried[case.replace("a group hidden", "no legend title")]["script"], tmp_path / "all", name=_panel(case))
        assert figure["xlim"] == pytest.approx(shown_all["xlim"]) and figure["ylim"] == pytest.approx(shown_all["ylim"])


# last in the file: its browser is the module's, and a second Playwright cannot start while it runs
from annzarro.tests.browser.test_agents_levels import World, _agent_name, browser, login_server  # noqa: E402,F401
from annzarro.tests.browser.test_share_open import BUTTON, _guest  # noqa: E402


@pytest.fixture
def world(login_server, browser, request, tmp_path):  # noqa: F811
    w = World(login_server, browser, _agent_name(request), tmp_path)
    yield w
    w.close()


def test_the_page_of_a_share_guest_has_no_plain_python_buttons(world):
    token = world.user("POST", "/api/v1/share/links?dataset_path=a.zarr", {"for": "Jane"})["token"]
    page, _ = _guest(world, token)
    page.click(BUTTON)
    page.wait_for_url(f"{world.root}/?dataset_path=**")
    config = {"id": "cell-plot-1", "x": {"type": "obsm", "key": "X_umap", "column": "0"},
              "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-1", "controlsVisible": True}],
                               "controlState": {"cell-plot-1": True}, "panelConfigs": {"cell-plot-1": config}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    # a fresh tab of the guest's browser: one load, waited for. A new fragment in the old tab would make the page reload itself,
    # and a reload of ours beside it is aborted
    page = page.context.new_page()
    page.goto(f"{world.root}/?dataset_path=a.zarr#view={enc}")
    until(page, DRAWN, ["cell-plot-1"], timeout=90)
    page.locator(".tile[data-tile-id='cell-plot-1']").get_by_role("button", name="Plot options").first.click()
    pop = page.locator(POPOVER)
    assert pop.locator("[data-python='save']").count() == 1, "control: the guest has the Export options with the other pair"
    assert pop.locator("[data-plain-python]").count() == 0
    assert "matplotlib" not in pop.inner_text()
