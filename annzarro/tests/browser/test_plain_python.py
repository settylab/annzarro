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

import numpy as np  # noqa: E402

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
