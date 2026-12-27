"""M2-CONTRACT 3f and 3g: a check's tile sizes are the page's own rows (static/js/agents/draw-plan.js, `rowRects`), held to the real page here.

Seven sets (the four documentation sets, the compatibility corpus' layout-shapes, a three-level split and two rows without saved heights) are opened at 1440 by 900
in the real page with the controls of every tile HIDDEN (a check promises the tile as the layout gives it: open controls take room from the plot, and a row too short for
them grows; M2-CONTRACT 3g item 1). The test holds:
1. the tile container's client size equals CHECK_ROOM within 2 px (the one number of the stylesheet the plan uses; it fails when the page's bars change it);
2. for every pair of tiles, the plan and `getBoundingClientRect` agree on the order along x and along y (table tiles included);
3. for every plot tile, width and height are within BOUND of the real tile. BOUND is CHOSEN (the measured worst case plus a margin), and may not exceed 0.10: a set above it
   goes back to the design, the bound is not raised. Table tiles are held to order only (their height is their content's);
4. PLOT_TILE_MIN (a table by kind of plot) is the height of the least plot tile (the 5 percent pane of a vertical split) within 2 px, for each kind of plot a check draws;
5. layout-shapes as saved (controls shown): its first row carries --panel-height 500px and is at least 500 high (the page applies a saved height, and it is a floor).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import copy
import json
import os
import re
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: E402,F401
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_memory_guard import STORE, _serve  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

#: CHOSEN, not derived: the largest relative difference of a plot tile's width or height between `rowRects` and the real tile, plus a margin. Never above CEILING.
BOUND = 0.03    # worst measured 0.009 (three-level set; job 13977960, controls hidden, 1440 by 900) plus 0.02, rounded up: CHOSEN
CEILING = 0.10      # a row height taken as 900 instead of the measured room is 0.14 off and must fail

SETS = ["docs/_snippets/agents/one-row.json", "docs/_snippets/agents/two-rows.json", "docs/_snippets/agents/two-by-two.json",
        "docs/_snippets/agents/with-slips.json", "annzarro/tests/compat/v0.8.4/layout-shapes.panelset.json"]


def _two_rows_no_height():
    tile = lambda i: {"type": "tile", "id": i}
    return {"name": "two rows", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [tile("cell-plot-a"), tile("cell-plot-b")], "panelConfigs": {}}}}


def _controls_off(doc):
    """A copy of the set with the controls of every tile hidden: the tile as the layout gives it."""
    doc = copy.deepcopy(doc)
    lay = doc["view"]["layout"]
    ids = []

    def walk(n):
        if isinstance(n, dict):
            if "controlsVisible" in n:
                n["controlsVisible"] = False
            if n.get("type") == "tile":
                n["controlsVisible"] = False
                ids.append(n["id"])
            for p in n.get("panes", []):
                p["controlsVisible"] = False
            for c in n.get("children", []):
                walk(c)
    for n in lay["hierarchy"]:
        walk(n)
    lay["controlState"] = {i: False for i in ids}
    for i in ids:
        if i in lay.get("panelConfigs", {}):
            lay["panelConfigs"][i]["controlsVisible"] = False
    return doc


def _three_level():
    tile = lambda i: {"type": "tile", "id": i}
    pane = lambda *p: [{"percentage": x} for x in p]
    inner = {"type": "split", "direction": "horizontal", "panes": pane(40, 60), "children": [tile("cell-plot-d"), tile("cell-plot-e")]}
    mid = {"type": "split", "direction": "vertical", "panes": pane(35, 65), "children": [tile("cell-plot-c"), inner]}
    top = {"type": "split", "direction": "horizontal", "panes": pane(30, 70), "children": [tile("cell-plot-a"), mid]}
    return {"name": "three levels", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [top], "panelConfigs": {}}}}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


MEASURE = """async ([doc, store, plots]) => {
    const { rowRects, CHECK_ROOM } = await import('/static/js/agents/draw-plan.js');
    const hierarchy = ((doc.view || {}).layout || {}).hierarchy || ((doc.layout || {}).hierarchy) || [];
    const opened = await window.annzarroHeadless.open({ ...doc, dataset: store }, { dataset: store, timeoutMs: 60000, answerYes: true }).catch((e) => ({ status: String(e) }));
    await new Promise((r) => setTimeout(r, 1500));
    const container = document.getElementById('tile-container');
    window.scrollTo(0, 0); container.scrollTop = 0;
    const origin = container.getBoundingClientRect();
    const planned = rowRects(hierarchy, CHECK_ROOM, new Set(plots)).rects;
    const real = {};
    for (const id of Object.keys(planned)) {
        const el = document.querySelector('.tile[data-tile-id="' + id + '"]');
        if (el) { const r = el.getBoundingClientRect(); real[id] = { x: r.x - origin.x, y: r.y - origin.y + container.scrollTop, width: r.width, height: r.height }; }
    }
    return { status: opened.status, planned, real, window: [window.innerWidth, window.innerHeight], room: [container.clientWidth, container.clientHeight], CHECK_ROOM };
}"""


def _plot_ids(doc):
    """The tiles a check draws: every tile that is not a table (the plot kinds are plots, counts and gene plots)."""
    return sorted(set(i for i in re.findall(r'"id": "([^"]+)"', json.dumps(doc["view"]["layout"]["hierarchy"])) if "table" not in i))


def _doc_of(path, hidden=True):
    doc = _raw_doc_of(path)
    return _controls_off(doc) if hidden else doc


def _raw_doc_of(path):
    if path == "three":
        return _three_level()
    if path == "tworows":
        return _two_rows_no_height()
    with open(os.path.join(REPO, path), encoding="utf-8") as f:
        doc = json.load(f)
    if "view" not in doc and "layout" in doc:
        doc = {**doc, "view": {"v": 1, "layout": doc["layout"]}}
    return doc


def test_the_bound_is_chosen_within_the_ceiling():
    assert 0 < BOUND <= CEILING


@pytest.mark.parametrize("path", SETS + ["three", "tworows"])
def test_the_planned_rows_agree_with_the_real_tiles(browser, server, path):
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    try:
        page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}")
        page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
        doc = _doc_of(path)
        got = page.evaluate(MEASURE, [doc, STORE, _plot_ids(doc)])
    finally:
        context.close()
    planned, real = got["planned"], got["real"]
    assert got["window"] == [1440, 900]
    assert abs(got["room"][0] - got["CHECK_ROOM"][0]) <= 2 and abs(got["room"][1] - got["CHECK_ROOM"][1]) <= 2, (
        f"the tile container is {got['room']} in a 1440 by 900 window; CHECK_ROOM says {got['CHECK_ROOM']}")
    assert len(planned) >= 1 and set(planned) == set(real), (path, got["status"], sorted(planned), sorted(real))
    ids = sorted(planned)
    for i, a in enumerate(ids):                      # the order of the tiles along both directions
        for b in ids[i + 1:]:
            for axis in ("x", "y"):
                p = (planned[a][axis] > planned[b][axis] + 1) - (planned[a][axis] < planned[b][axis] - 1)
                r = (real[a][axis] > real[b][axis] + 1) - (real[a][axis] < real[b][axis] - 1)
                assert p == r, f"{path}: {a} and {b} are ordered differently along {axis}: planned {planned[a]} {planned[b]}, real {real[a]} {real[b]}"
    plots = [i for i in ids if "table" not in i]
    worst = max(max(abs(planned[i]["width"] - real[i]["width"]) / real[i]["width"], abs(planned[i]["height"] - real[i]["height"]) / real[i]["height"]) for i in plots)
    print(f"MEASURED {path}: worst plot difference {worst:.3f}")
    assert worst <= BOUND, f"{path}: the largest relative difference is {worst:.3f}: " + json.dumps({i: [planned[i], real[i]] for i in plots})


def test_a_saved_row_height_is_applied_and_is_a_floor(browser, server):
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    try:
        page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}")
        page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
        got = page.evaluate("""async ([doc, store]) => {
            await window.annzarroHeadless.open({ ...doc, dataset: store }, { dataset: store, timeoutMs: 60000, answerYes: true }).catch(() => null);
            await new Promise((r) => setTimeout(r, 1500));
            const wrapper = document.querySelector('.tile[data-tile-id="cell-plot-1"]').closest('.panel-wrapper');
            return { variable: wrapper.style.getPropertyValue('--panel-height'), height: wrapper.getBoundingClientRect().height };
        }""", [_raw_doc_of("annzarro/tests/compat/v0.8.4/layout-shapes.panelset.json"), STORE])
    finally:
        context.close()
    assert got["variable"] == "500px" and got["height"] >= 500, got


@pytest.mark.parametrize("kind", ["cell-plot-m", "cell-count-m", "cell-gene-m"])
def test_the_least_plot_tile_is_PLOT_TILE_MIN_for_each_kind_a_check_draws(browser, server, kind):
    tile = lambda i: {"type": "tile", "id": i}   # noqa: E731
    small = {"type": "split", "direction": "vertical", "panes": [{"percentage": 5}, {"percentage": 95}], "children": [tile(kind), tile("cell-plot-big")]}
    doc = _controls_off({"name": "least", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
                                                                                          "children": [small, tile("cell-plot-side")]}], "panelConfigs": {}}}})
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    try:
        page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}")
        page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
        got = page.evaluate("""async ([doc, store, kind]) => {
            const { plotTileMin } = await import('/static/js/agents/draw-plan.js');
            await window.annzarroHeadless.open({ ...doc, dataset: store }, { dataset: store, timeoutMs: 60000, answerYes: true }).catch(() => null);
            await new Promise((r) => setTimeout(r, 1500));
            const el = document.querySelector('.tile[data-tile-id="' + kind + '"]');
            return { PLOT_TILE_MIN: plotTileMin(kind), height: el ? el.getBoundingClientRect().height : null };
        }""", [doc, STORE, kind])
    finally:
        context.close()
    print(f"MEASURED least {kind}: {got['height']}")
    assert got["height"] is not None and abs(got["height"] - got["PLOT_TILE_MIN"]) <= 2, got


COMPOSE = """async () => {
    const { composeLayout } = await import('/static/js/agents/check-layout.js');
    const tall = Object.assign(document.createElement('canvas'), { width: 400, height: 1200 });
    const c = tall.getContext('2d');
    for (let y = 0; y < 1200; y += 100) { c.fillStyle = `rgb(${y / 10}, 0, 200)`; c.fillRect(0, y, 400, 100); }
    const places = { 'cell-plot-a': { x: 0, y: 0, width: 400, height: 350 } };
    const others = { 'cell-table-b': { x: 0, y: 350, width: 400, height: 350 } };
    const laid = await composeLayout({ 'cell-plot-a': tall.toDataURL() }, places, { width: 400, height: 700, others });
    const img = new Image(); img.src = laid.png; await img.decode();
    const out = Object.assign(document.createElement('canvas'), { width: img.naturalWidth, height: img.naturalHeight }).getContext('2d');
    out.drawImage(img, 0, 0);
    const at = (x, y) => [...out.getImageData(x, y, 1, 1).data].slice(0, 3);
    let ink = 0;
    const words = out.getImageData(100, 500, 200, 50).data;
    for (let i = 0; i < words.length; i += 4) ink += words[i] < 200;
    return { size: [img.naturalWidth, img.naturalHeight], bands: [50, 150, 250, 320].map((y) => at(20, y)), line: at(20, 349), below: at(20, 360), ink, cut: laid.cut };
}"""


def test_a_long_picture_is_cut_at_its_tile_and_never_squeezed_and_an_empty_place_is_named(browser, server):
    context = browser.new_context()
    page = context.new_page()
    try:
        page.goto(server)
        got = page.evaluate(COMPOSE)
    finally:
        context.close()
    assert got["size"] == [400, 700]
    assert got["bands"] == [[0, 0, 200], [10, 0, 200], [20, 0, 200], [30, 0, 200]], "each band of the picture at its own height"
    assert got["line"] == [68, 68, 68] and got["below"] == [255, 255, 255], "the line at the edge, and nothing of the picture under it"
    assert got["ink"] > 50, "the words in the empty place"
    assert got["cut"] == 1
