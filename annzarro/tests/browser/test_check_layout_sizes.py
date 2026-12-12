"""M2-CONTRACT 3f: a check's tile sizes are the page's own rows (static/js/agents/draw-plan.js, `rowRects`), held to the real page here.

Seven sets (the four documentation sets, the compatibility corpus' layout-shapes, a three-level split and two rows without saved heights) are opened at 1440 by 900
in the real page and the tile container is scrolled to the top. The test holds:
1. the tile container's client size equals CHECK_ROOM within 2 px (the one number of the stylesheet the plan uses; it fails when the page's bars change it);
2. for every pair of tiles, the plan and `getBoundingClientRect` agree on the order along x and along y (table tiles included);
3. for every plot tile, width and height are within BOUND of the real tile. BOUND is CHOSEN (the measured worst case plus a margin), and may not exceed 0.10: a set above it
   goes back to the design, the bound is not raised. Table tiles are held to order only (their height is their content's).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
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
BOUND = 0.10
CEILING = 0.10      # a row height taken as 900 instead of the measured room is 0.14 off and must fail

SETS = ["docs/_snippets/agents/one-row.json", "docs/_snippets/agents/two-rows.json", "docs/_snippets/agents/two-by-two.json",
        "docs/_snippets/agents/with-slips.json", "annzarro/tests/compat/v0.8.4/layout-shapes.panelset.json"]


def _two_rows_no_height():
    tile = lambda i: {"type": "tile", "id": i}
    return {"name": "two rows", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [tile("cell-plot-a"), tile("cell-plot-b")], "panelConfigs": {}}}}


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


MEASURE = """async ([doc, store]) => {
    const { rowRects, CHECK_ROOM } = await import('/static/js/agents/draw-plan.js');
    const hierarchy = ((doc.view || {}).layout || {}).hierarchy || ((doc.layout || {}).hierarchy) || [];
    const opened = await window.annzarroHeadless.open({ ...doc, dataset: store }, { dataset: store, timeoutMs: 60000, answerYes: true }).catch((e) => ({ status: String(e) }));
    await new Promise((r) => setTimeout(r, 1500));
    const container = document.getElementById('tile-container');
    window.scrollTo(0, 0); container.scrollTop = 0;
    const origin = container.getBoundingClientRect();
    const planned = rowRects(hierarchy).rects;
    const real = {};
    for (const id of Object.keys(planned)) {
        const el = document.querySelector('.tile[data-tile-id="' + id + '"]');
        if (el) { const r = el.getBoundingClientRect(); real[id] = { x: r.x - origin.x, y: r.y - origin.y + container.scrollTop, width: r.width, height: r.height }; }
    }
    return { status: opened.status, planned, real, window: [window.innerWidth, window.innerHeight], room: [container.clientWidth, container.clientHeight], CHECK_ROOM };
}"""


def _doc_of(path):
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
        got = page.evaluate(MEASURE, [_doc_of(path), STORE])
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
