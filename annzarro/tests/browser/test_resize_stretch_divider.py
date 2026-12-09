"""Two plots of about a thousand points side by side are stretched while a divider is dragged, and fitted once after.

static/js/panels/plot-utilities/resize-stretch.js: a plot whose fit is costly (here the page's CPU is slowed 6 times, so a fit of 1,200
points is far over the 8 ms limit; unmeasured, a plot of a thousand points or more is stretched at once) follows a drag of the divider
with a CSS scale of its picture and one relayout once the size has been still. The tiny plot (200 points) that keeps its live fit is
in test_large_plot_resize_stretch.py.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser import test_focus_outside_subset as _focus
from annzarro.tests.browser.test_large_plot_resize_stretch import page  # noqa: F401 (the fixture)
from annzarro.tests.browser.test_names_dataset_scope import _serve
from annzarro.tests.core import grouping_store as gstore

DATA = gstore.make_data()
A, B = "cell-plot-A", "cell-plot-B"
GDS = "document.querySelectorAll('.js-plotly-plot')"


def _make_store(path):
    gstore.make_store(str(path), "csc", "zarr", data=DATA)
    return str(path)


@pytest.fixture(scope="module")
def two(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def _row_link(root, store):
    emb = lambda c: {"type": "obsm", "key": "X_umap", "column": str(c)}   # noqa: E731
    cfgs = {i: {"id": i, "title": i, "x": emb(0), "y": emb(1), "z": None, "pointSize": 6, "pointOpacity": 1,
                "color": {"type": "none"}, "equalAspect": False} for i in (A, B)}
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in (A, B)]
    view = {"v": 1, "constants": {}, "layout": {"v": 1, "controlState": {A: True, B: True}, "panelConfigs": cfgs,
            "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}], "children": tiles}]}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


STATE = """() => [...%s].map(g => ({ w: g._fullLayout.width, box: Math.round(g.getBoundingClientRect().width), relayouts: g.__n || 0,
  tr: g.querySelector(':scope > .plot-container').style.transform,
  x: [...g._fullLayout.xaxis.range], y: [...g._fullLayout.yaxis.range] }))""" % GDS


def test_two_plots_are_stretched_while_a_divider_is_dragged_and_fitted_once_after(page, two):
    root, store = two
    page.goto(_row_link(root, store))
    page.wait_for_function("() => { const g = [...%s]; return g.length === 2 && g.every(x => x._fullLayout && (x.data || []).length && !x.__isLarge); }" % GDS, timeout=60000)
    page.evaluate("""() => { const o = Plotly.relayout; Plotly.relayout = function (...a) { if (a[0] && a[0].classList) a[0].__n = (a[0].__n || 0) + 1; return o.apply(this, a); }; }""")
    page.context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": 6})
    handle = page.locator(".split-handle").first
    box = handle.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + 60
    page.mouse.move(x, y)
    page.mouse.down()
    for i in range(1, 9):
        before = page.evaluate("() => document.querySelector('.js-plotly-plot').getBoundingClientRect().width")
        page.mouse.move(x + 25 * i, y)
        page.wait_for_function("(w) => document.querySelector('.js-plotly-plot').getBoundingClientRect().width !== w", arg=before, timeout=5000)
    mid = page.evaluate(STATE)
    assert all(m["tr"] for m in mid), mid                 # both pictures stretched, mid drag
    assert [m["relayouts"] for m in mid] == [0, 0], mid   # and neither redrawn yet
    page.mouse.up()
    page.wait_for_function("() => [...%s].every(g => !g.querySelector(':scope > .plot-container').style.transform"
                           " && Math.abs(g._fullLayout.width - g.getBoundingClientRect().width) <= 1)" % GDS, timeout=30000)
    done = page.evaluate(STATE)
    assert [d["relayouts"] for d in done] == [1, 1], done  # one fit each, after the release
    # the picture is what a fresh fit gives
    page.evaluate("async () => { for (const g of %s) await Plotly.relayout(g, {autosize: true}); }" % GDS)
    fresh = page.evaluate(STATE)
    for d, f in zip(done, fresh):
        assert d["w"] == f["w"]
        assert d["x"] == pytest.approx(f["x"], rel=1e-9) and d["y"] == pytest.approx(f["y"], rel=1e-9)

