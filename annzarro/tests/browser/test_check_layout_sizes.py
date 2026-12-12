"""M2-CONTRACT 3e item 5: the check's tile sizes are computed from the layout tree (static/js/agents/draw-plan.js, `layoutRects`) and are held to the real page here.

The five sets of the documentation and the compatibility corpus, and one set with a three-level split, are opened at 1440 by 900 in the real page. For every
tile, `layoutRects` and the tile's `getBoundingClientRect` agree on the order of the tiles along both directions, and on width and height within a bound.
The bound is what these sets measure plus a margin, and it is CHOSEN: it is not derived. The rectangle of `layoutRects` is the tile's share of the whole window,
so it includes what the real tile gives to the page's bars, the gutters and its own header; a change of the page's layout that moves the real tiles beyond the
bound fails here.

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

#: CHOSEN, not derived: the largest relative difference of a tile's width or height between `layoutRects` and the real tile, plus a margin
BOUND = 0.0

SETS = ["docs/_snippets/agents/one-row.json", "docs/_snippets/agents/two-rows.json", "docs/_snippets/agents/two-by-two.json",
        "docs/_snippets/agents/with-slips.json", "annzarro/tests/compat/v0.8.4/layout-shapes.panelset.json"]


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
    const { layoutRects } = await import('/static/js/agents/draw-plan.js');
    const hierarchy = ((doc.view || {}).layout || {}).hierarchy || ((doc.layout || {}).hierarchy) || [];
    const opened = await window.annzarroHeadless.open({ ...doc, dataset: store }, { dataset: store, timeoutMs: 60000, answerYes: true }).catch((e) => ({ status: String(e) }));
    await new Promise((r) => setTimeout(r, 1500));
    const planned = layoutRects(hierarchy, window.innerWidth, window.innerHeight);
    const real = {};
    for (const id of Object.keys(planned)) {
        const el = document.querySelector('.tile[data-tile-id="' + id + '"]');
        if (el) { const r = el.getBoundingClientRect(); real[id] = { x: r.x, y: r.y, width: r.width, height: r.height }; }
    }
    return { status: opened.status, planned, real, window: [window.innerWidth, window.innerHeight] };
}"""


def _doc_of(path):
    if path == "three":
        return _three_level()
    with open(os.path.join(REPO, path), encoding="utf-8") as f:
        doc = json.load(f)
    if "view" not in doc and "layout" in doc:
        doc = {**doc, "view": {"v": 1, "layout": doc["layout"]}}
    return doc


@pytest.mark.parametrize("path", SETS + ["three"])
def test_layout_rects_agree_with_the_real_tiles_in_order_and_size(browser, server, path):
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
    assert len(planned) >= 1 and set(planned) == set(real), (path, got["status"], sorted(planned), sorted(real))
    ids = sorted(planned)
    for i, a in enumerate(ids):                      # the order of the tiles along both directions
        for b in ids[i + 1:]:
            for axis in ("x", "y"):
                p = (planned[a][axis] > planned[b][axis]) - (planned[a][axis] < planned[b][axis])
                r = (real[a][axis] > real[b][axis] + 1) - (real[a][axis] < real[b][axis] - 1)
                assert p == r, f"{path}: {a} and {b} are ordered differently along {axis}: planned {planned[a]} {planned[b]}, real {real[a]} {real[b]}"
    worst = max(max(abs(planned[i]["width"] - real[i]["width"]) / real[i]["width"], abs(planned[i]["height"] - real[i]["height"]) / real[i]["height"]) for i in ids)
    assert worst <= BOUND, f"{path}: the largest relative difference is {worst:.3f}: " + json.dumps({i: [planned[i], real[i]] for i in ids})
