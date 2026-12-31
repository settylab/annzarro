"""A dataset whose groups have the names of the page's own traces is drawn like any other.

The marker on the focused cell and the grey points of a table filter are known by a mark, not by their name
(static/js/utils/trace-marks.js). Here one column has groups named "Focused cell", "Not in table", "Focused ultrasound" and
"NA", and cells without a value beside them: every group keeps its cells, its color and its legend entry while a cell of
the first group is focused, when the focus moves, and when the marker is switched off and on; in 2D and 3D, in the normal
plot and the large one. The cells without a value are "NA (no value)" there, and a click on a legend entry hides it alone.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import urllib.parse

import anndata
import numpy as np
import pandas as pd
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_focus_outside_subset as own_store  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

PID = "cell-plot-a"
GD = f'.tile[data-tile-id="{PID}"] .js-plotly-plot'
COUNTS = {"Focused cell": 12, "Not in table": 10, "Focused ultrasound": 9, "NA": 8, "B": 7}
BLANK = 4
ALL = {**COUNTS, "NA (no value)": BLANK}


def _make_store(path):
    kinds = [name for name, n in COUNTS.items() for _ in range(n)] + [None] * BLANK
    n = len(kinds)
    at = np.array([[i % 10, i // 10, i % 7] for i in range(n)], dtype="float32")
    obs = pd.DataFrame({"kind": pd.Categorical(kinds, categories=list(COUNTS))}, index=[f"c{i:02d}" for i in range(n)])
    anndata.AnnData(X=np.ones((n, 3), dtype="float32"), obs=obs, var=pd.DataFrame(index=["g0", "g1", "g2"]),
                    obsm={"X_umap": at}).write_zarr(path)
    return str(path)


@pytest.fixture(scope="module", params=["normal", "large"])
def server(request, tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(own_store, "_make_store", _make_store)
        proc, root, store = own_store._serve(tmp_path_factory, "ui:\n  defaults:\n    large_plot_points: 10\n" if request.param == "large" else None)
    yield request.param, root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page():
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1200, "height": 850})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            assert not errors, errors
        finally:
            browser.close()


def _link(root, store, three_d, hidden=None):
    axis = lambda c: {"type": "obsm", "key": "X_umap", "column": c}  # noqa: E731
    plot = {"id": PID, "title": "A", "x": axis("0"), "y": axis("1"), "z": axis("2") if three_d else None, "pointSize": 8,
            "color": {"type": "obs", "key": "kind", "column": "", **({"hiddenLevels": hidden} if hidden else {})}, "highlightFocusedCell": True}
    view = {"v": 1, "subset": None, "constants": {"focusedCell": "c02"},
            "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}],
                       "controlState": {PID: True}, "panelConfigs": {PID: plot}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


#: where the focused cell is marked: a trace of the page's, or the large 2D plot's shape; null while it is not
MARKED = """(g) => { const gd = document.querySelector(g); if (!gd || !gd.data) return null;
    const t = gd.data.find((d) => d.showlegend === false && d.x && d.x.length === 1 && d.x[0] !== null && d.meta !== 'az-points');
    const s = ((gd.layout || {}).shapes || []).find((d) => d.name === 'Focused cell');
    return t ? [t.x[0], t.y[0]] : s ? [s.xanchor, s.yanchor] : null; }"""
#: the points and the color of each legend entry, by its key; the entries by name
GROUPS = """(g) => { const gd = document.querySelector(g); const groups = {};
    for (const t of gd.data.filter((d) => d.meta === 'az-points')) {
        const own = groups[t.legendgroup] ??= { name: t.name, n: 0, color: t.marker.color };
        own.n += t.x.length; }
    return { groups: Object.values(groups).sort((a, b) => b.n - a.n),
             entries: gd.data.filter((d) => d.meta === 'az-legend').map((d) => d.name).sort() }; }"""


def _whole(page, when):
    got = page.evaluate(GROUPS, GD)
    assert [(g["name"], g["n"]) for g in got["groups"]] == list(ALL.items()), f"{when}: {got}"
    assert len({g["color"] for g in got["groups"]}) == len(ALL), f"{when}, a color each: {got}"
    assert got["entries"] == sorted(ALL), f"{when}: {got}"


@pytest.mark.parametrize("three_d", [False, True], ids=["2d", "3d"])
def test_a_group_with_the_name_of_a_mark_is_drawn_whole(page, server, three_d):
    mode, root, store = server
    page.goto(_link(root, store, three_d))
    until(page, f"(g) => {{ const at = ({MARKED})(g); return !!at && at[0] === 2 && at[1] === 0; }}", GD)
    assert page.evaluate("(g) => !!document.querySelector(g).__isLarge", GD) is (mode == "large")
    _whole(page, "a cell of the group is focused")
    if mode == "normal":
        hover = page.evaluate("(g) => document.querySelector(g).data.find((d) => d.name === 'Focused ultrasound' && d.meta === 'az-points').hovertemplate", GD)
        assert "kind: Focused ultrasound" in hover, hover

    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.setFocusedCell('c45')")
    until(page, f"(g) => {{ const at = ({MARKED})(g); return !!at && at[0] === 5 && at[1] === 4; }}", GD)
    _whole(page, "the focus moved")

    button = page.locator(f"#highlight-focused-cell-{PID}")
    button.click()
    until(page, f"(g) => ({MARKED})(g) === null", GD)
    _whole(page, "the marker is off")
    button.click()
    until(page, f"(g) => {{ const at = ({MARKED})(g); return !!at && at[0] === 5 && at[1] === 4; }}", GD)
    _whole(page, "and on again")


#: the entries and the points drawn, by name, once the plot stands; what the panel stores
HIDDEN = """(g) => { const gd = document.querySelector(g); const of = (meta) => gd.data.filter((d) => d.meta === meta && d.visible === 'legendonly').map((d) => d.name).sort();
    return [of('az-legend'), of('az-points')]; }"""
STORED = "(id) => window.PanelManager.getPanel(id).getConfig().color.hiddenLevels || []"


def _hides(page, names):
    until(page, f"([g, want]) => JSON.stringify(({HIDDEN})(g)) === JSON.stringify([want, want])", [GD, sorted(names)])
    left = sum(n for name, n in ALL.items() if name not in names)
    until(page, """([g, n]) => { const gd = document.querySelector(g);
        return gd.data.filter((d) => d.meta === 'az-points' && d.visible !== 'legendonly').reduce((s, d) => s + d.x.length, 0) === n; }""", [GD, left])


def _click(page, name):
    entry = page.locator(f"{GD} .legend .traces").filter(has=page.locator(".legendtext").get_by_text(name, exact=True))
    entry.locator(".legendtoggle").click()


@pytest.mark.parametrize("three_d", [False, True], ids=["2d", "3d"])
def test_a_click_hides_the_entry_it_was_on_alone(page, server, three_d):
    _, root, store = server
    page.goto(_link(root, store, three_d))
    until(page, f"(g) => !!({MARKED})(g)", GD)
    for name, stored in (("NA", "c:NA"), ("NA (no value)", "NA (no value)"), ("Focused cell", "Focused cell"), ("Not in table", "Not in table")):
        _click(page, name)
        _hides(page, [name])
        assert page.evaluate(STORED, PID) == [stored]
        _click(page, name)
        _hides(page, [])


def test_a_view_that_stored_the_shared_entry_opens_as_it_did(page, server):
    _, root, store = server
    page.goto(_link(root, store, False, hidden=["NA"]))
    until(page, f"(g) => !!({MARKED})(g)", GD)
    _hides(page, ["NA", "NA (no value)"])
    assert page.evaluate(STORED, PID) == ["NA"], "opening writes nothing"
    _click(page, "NA")
    _hides(page, ["NA (no value)"])
    assert page.evaluate(STORED, PID) == ["NA (no value)"]
