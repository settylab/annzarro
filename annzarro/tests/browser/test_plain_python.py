""""Save plain Python" of a Cell Plot, run as saved, draws what the page drew: the same points per group, the same names, the same titles.

The store has group names that a file or matplotlib would read as something else, and one group the user has hidden. The real button is
pressed, the saved file is run without AnnZarro's help (server/test_plain_python.py's runner reads the figure back), and each group's points
and color are compared with the page's own traces. ``ANNZARRO_SHOTS`` names a folder for pictures of the two pairs of buttons.

Needs Playwright with Chromium and matplotlib; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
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


# one plot per setting or kind of column: (the panel's settings, the reason it is refused, or None where it is written)
def _obs(key, **more):
    return {"type": "obs", "key": key, "column": "", **more}


SETTINGS = {
    "a gradient": ({"color": _obs("depth"), "colorScale": "Viridis"}, None),
    "a reversed scale": ({"color": _obs("depth"), "colorScale": "Viridis", "colorReversed": True}, None),
    "a centered scale": ({"color": _obs("depth"), "colorScale": "RdBu", "centeringActive": True}, None),
    "flipped axes": ({"color": _obs("few"), "flipX": True, "flipY": True}, None),
    "zoomed": ({"color": _obs("few"), "viewport2D": {"xrange": [0, 1], "yrange": [0, 1]}}, None),
    "no ring and no legend": ({"color": _obs("few"), "highlightFocusedCell": False, "showLegend": False}, None),
    "a column of words": ({"color": _obs("words")}, None),
    "a column of text": ({"color": _obs("strings")}, None),
    "a column of numbers as groups": ({"color": _obs("floats")}, None),
    "a group hidden": ({"color": _obs("few", hiddenLevels=["b"])}, None),
    "seventy groups": ({"color": _obs("many")}, "more than 64 groups"),
    "seventy groups, twenty hidden": ({"color": _obs("many", hiddenLevels=[f"m{i:02d}" for i in range(20)])}, "more than 64 groups"),
    "an axis of groups": ({"color": _obs("few"), "x": _obs("few")}, "the x axis is a column of groups"),
    "a log scale": ({"color": {"type": "layer", "key": "X", "column": "g0", "locked": True, "log": True}}, "log scale"),
    "axes taken away": ({"color": _obs("few"), "showAxisLines": False, "showAxisLabels": False, "showAxisTitles": False,
                         "showTickMarks": False, "showZeroLines": True}, None),
    "a title typed": ({"color": _obs("few"), "xaxisTitle": 'first "$" axis'}, None),
    "a shortened legend": ({"color": _obs("few"), "legendMax": 2}, "the legend is shortened"),
}
PAGE = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`), L = g._fullLayout;
    const s = g._fullData.find((t) => t.marker && t.marker.colorscale && t.x && t.x[0] !== null);
    return { x: L.xaxis.range, y: L.yaxis.range, reversed: !!(s && s.marker.reversescale),
        stops: s ? [s.marker.colorscale[0][1], s.marker.colorscale[s.marker.colorscale.length - 1][1]] : null,
        legend: Array.from(g.querySelectorAll('.legendtext'), (t) => t.textContent),
        titles: [L.xaxis.title.text || '', L.yaxis.title.text || ''],
        counts: g.data.filter((t, i) => g._fullData[i].visible === true && t._azName !== undefined && t.x.length && t.x[0] !== null)
            .map((t) => [t._azMissing ? 'NA' : t._azName, t.x.length]) }; }"""


@pytest.fixture(scope="module")
def tried(tmp_path_factory):
    """{case: {"said": the line under the buttons, "page": what the plot shows, "script" where one was saved}}."""
    folder = tmp_path_factory.mktemp("settings")
    n, rng = 700, np.random.default_rng(1)
    depth = rng.normal(0.5, 1, n)
    depth[::50] = np.nan
    obs = pd.DataFrame({"depth": depth, "few": pd.Categorical(["abc"[i % 3] for i in range(n)]),
                        "many": pd.Categorical([f"m{i % 70:02d}" for i in range(n)]),
                        "words": pd.Categorical([["T", "nan", "B", "NaN", ""][i % 5] for i in range(n)]),
                        "floats": pd.Categorical([[1.0, 2.0, 2.5][i % 3] for i in range(n)]),
                        "strings": [f"u{i % 4}" for i in range(n)]}, index=[f"c{i}" for i in range(n)])
    data = anndata.AnnData(X=rng.poisson(1, (n, 3)).astype("float32"), obs=obs, var=pd.DataFrame(index=["g0", "g1", "g2"]))
    data.obsm["X_umap"] = rng.normal(size=(n, 2)).astype("float32")
    data.strings_to_categoricals = lambda *a, **k: None       # keep the column of text as text
    with anndata.settings.override(allow_write_nullable_strings=True):
        data.write_zarr(folder / "s.zarr")
    root, proc = _serve(tmp_path_factory, data_dir=str(folder))
    out = {}
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=export.find_browser().path, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            for case, (more, _) in SETTINGS.items():
                context = browser.new_context(viewport={"width": 1300, "height": 900}, accept_downloads=True)
                page = context.new_page()
                config = {"id": "cell-plot-1", "x": {"type": "obsm", "key": "X_umap", "column": "0"},
                          "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None, **more}
                view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-1", "controlsVisible": True}],
                                           "controlState": {"cell-plot-1": True}, "panelConfigs": {"cell-plot-1": config}}}
                enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
                page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(folder / 's.zarr'), safe='/')}#view={enc}")
                until(page, DRAWN, ["cell-plot-1"], timeout=120)
                got = {"page": page.evaluate(PAGE, "cell-plot-1")}
                page.locator(".tile[data-tile-id='cell-plot-1']").get_by_role("button", name="Plot options").first.click()
                pop = page.locator(POPOVER)
                noted = "(s) => document.querySelector(s + ' .az-pop-python-note').textContent"
                if SETTINGS[case][1]:       # refused: a sentence under the buttons, no file
                    pop.locator("[data-plain-python='save']").click()
                    until(page, noted, POPOVER, timeout=120)
                else:
                    with page.expect_download(timeout=120000) as download:
                        pop.locator("[data-plain-python='save']").click()
                    got["script"] = Path(download.value.path()).read_text(encoding="utf-8")
                    until(page, noted, POPOVER, timeout=120)
                got["said"] = pop.locator(".az-pop-python-note").inner_text()
                out[case] = got
                context.close()
            browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    return out


def _rgb(color):
    if color.startswith("#"):
        return [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    return [round(float(v)) for v in color[color.index("(") + 1:-1].split(",")[:3]]


@pytest.mark.parametrize("case", [c for c, (_, why) in SETTINGS.items() if why])
def test_a_plot_the_file_cannot_draw_is_refused_with_the_reason(tried, case):
    assert tried[case]["said"].startswith("No plain Python for this plot: ") and SETTINGS[case][1] in tried[case]["said"], tried[case]["said"]


@pytest.mark.parametrize("case", [c for c, (_, why) in SETTINGS.items() if not why])
def test_what_is_written_shows_each_group_and_each_setting_as_the_page_does(tried, tmp_path, case):
    got = tried[case]
    assert "script" in got, got["said"]
    figure, said = run(got["script"], tmp_path / "run", name="cell-plot-1")
    assert "Warning" not in said, said
    page = got["page"]
    if page["counts"]:
        drawn_counts = [len(p) for p in figure["points"]]
        if case == "no ring and no legend":
            assert figure["legend"] == []
            assert sorted(drawn_counts) == sorted(n for _, n in page["counts"])
        else:
            assert dict(zip(figure["legend"], drawn_counts)) == dict(page["counts"])
            assert figure["legend"] == page["legend"], "the legend's order is the page's"
    else:
        low, high = page["stops"][::-1] if page["reversed"] else page["stops"]
        assert figure["colors"] == [pytest.approx(_rgb(low), abs=3), pytest.approx(_rgb(high), abs=3)]
    assert [figure["x"], figure["y"]] == page["titles"]
    assert figure["axes"] == ([False, False, False, 2] if case == "axes taken away" else [True, True, True, 0]), figure["axes"]
    if case in ("flipped axes", "zoomed"):
        assert (figure["xlim"][0] > figure["xlim"][1]) == (page["x"][0] > page["x"][1])
        assert (figure["ylim"][0] > figure["ylim"][1]) == (page["y"][0] > page["y"][1])
    if case == "zoomed":
        assert figure["xlim"] == pytest.approx(page["x"], abs=0.02) and figure["ylim"] == pytest.approx(page["y"], abs=0.02)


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
    page.goto(f"{world.root}/?dataset_path=a.zarr#view={enc}")
    page.reload()
    until(page, DRAWN, ["cell-plot-1"], timeout=90)
    page.locator(".tile[data-tile-id='cell-plot-1']").get_by_role("button", name="Plot options").first.click()
    pop = page.locator(POPOVER)
    assert pop.locator("[data-python='save']").count() == 1, "control: the guest has the Export options with the other pair"
    assert pop.locator("[data-plain-python]").count() == 0
    assert "matplotlib" not in pop.inner_text()
