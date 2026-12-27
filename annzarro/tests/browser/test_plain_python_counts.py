""""Save plain Python" of a Cell Count Plot, run as saved, holds the counts the page drew.

The real button is pressed. Every bar's height or tile's value on the page is compared with the script's.

Needs Playwright with Chromium and matplotlib; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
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
from annzarro.tests.server.test_plain_counts import BATCHES, COLUMN, HOSTILE, NUMBER, PID, SPLIT, made, run  # noqa: E402

POPOVER = "[data-popover='plot-options']"


def _obs(key, **more):
    return {"source": {"type": "obs", "key": key}, **more}


X, B = _obs(COLUMN), _obs(SPLIT)
CASES = {
    "bar": {"mode": "bar", "x": X},
    "stack": {"mode": "bar", "x": X, "split": B, "labels": "count"},
    "share": {"mode": "bar", "x": X, "split": B, "value": {"kind": "share", "of": "x"}},
    "unticked": {"mode": "bar", "x": X, "split": _obs(SPLIT, unticked=[f"c:{BATCHES[1]}"], rest="exclude"), "value": {"kind": "share", "of": "all"}},
    # a level switched off is gathered into "other" unless one says to leave it out
    "gathered": {"mode": "bar", "x": _obs(COLUMN, unticked=[f"c:{HOSTILE[0]}", f"c:{HOSTILE[1]}"]), "split": B},
    "gathered-tiles": {"mode": "heatmap", "x": X, "y": _obs(SPLIT, unticked=[f"c:{BATCHES[1]}"])},
    "gathered-numbers": {"mode": "bar", "x": _obs("whole", binning={"method": "categories"}, unticked=["c:1", "c:2"])},
    "min-past-all": {"mode": "heatmap", "x": X, "y": B, "color": {"min": 500}},
    "bins": {"mode": "histogram", "x": _obs(NUMBER, binning={"method": "equal_count", "bins": 9}), "split": B},
    "tiles": {"mode": "heatmap", "x": X, "y": B, "value": {"kind": "share", "of": "column"}},
    "titled": {"mode": "bar", "x": X, "titles": {"plot": 'Cells <b> & "more"'}, "look": {"tickLabels": False}},
}
REFUSED = {"pie": ({"mode": "pie", "x": X}, "only bars")}
# each bar's height (its width when the bars lie) or each tile's value
DRAWN = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return g._fullData.filter((t) => t.type === 'bar' || t.type === 'heatmap').flatMap((t) => {
        const d = g.data[t.index];
        const v = t.type === 'heatmap' ? Array.from(t.z, (r) => Array.from(r)).flat() : Array.from(t.orientation === 'h' ? d.x : d.y);
        return v.filter((x) => x !== null && Number.isFinite(Number(x))).map(Number); }); }"""
LOADED = ("(id) => !!document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot .main-svg`)"
          " && JSON.parse(window.annzarroPlotState()).pending === 0 && !JSON.parse(window.annzarroPlotState()).loading")


def _link(root, store, more):
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}], "controlState": {PID: True},
                               "panelConfigs": {PID: {"id": PID, "version": 1, **more}}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def _press(page):
    page.locator(f".tile[data-tile-id='{PID}']").get_by_role("button", name="Plot options").first.click()
    return page.locator(POPOVER).locator("[data-plain-python='save']")


def _said(page, button):
    button.click()
    until(page, "(s) => document.querySelector(s + ' .az-pop-python-note').textContent", POPOVER)
    return page.locator(POPOVER).locator(".az-pop-python-note").inner_text()


def _script(page, button):
    got = []
    page.on("download", lambda d: got.append(d))
    said = _said(page, button)
    assert said.startswith("Saved"), said
    for _ in range(100):
        if got:
            break
        page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    return Path(got[0].path()).read_text(encoding="utf-8")


# combinations that hold no cell, as a tile and as a share of nothing within a bin
GAPS = {
    "count": {"mode": "heatmap", "x": _obs("a"), "y": _obs("b")},
    "of-column": {"mode": "heatmap", "x": _obs("a"), "y": _obs("b"), "value": {"kind": "share", "of": "column"}},
    "of-row": {"mode": "heatmap", "x": _obs("a"), "y": _obs("b"), "value": {"kind": "share", "of": "row"}, "labels": "share"},
    "stacked": {"mode": "bar", "x": _obs("a"), "split": _obs("b")},
    "filled": {"mode": "histogram", "x": _obs("n", binning={"method": "equal_width", "bins": 8}), "split": _obs("b"), "arrangement": "fill"},
}
# each trace's numbers as the page holds them, the empty ones too, and a heatmap's color range
WHOLE = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const num = (x) => x === null || !Number.isFinite(Number(x)) ? null : Number(x);
    const heat = g._fullData.find((t) => t.type === 'heatmap');
    if (heat) return { z: heat.z.map((r) => Array.from(r, num)), range: [heat.zmin, heat.zmax] };
    return { norm: g._fullLayout.barnorm || '', bars: g._fullData.filter((t) => t.type === 'bar').map((t) => Array.from(t.orientation === 'h' ? g.data[t.index].x : g.data[t.index].y, num)) }; }"""


@pytest.fixture(scope="module")
def gaps(tmp_path_factory):
    folder = tmp_path_factory.mktemp("countgaps")
    pairs = [("p", "u")] * 5 + [("q", "u")] * 3 + [("q", "v")] * 9 + [("r", "v")] * 4        # no (p, v), no (r, u)
    obs = pd.DataFrame({"a": pd.Categorical([a for a, _ in pairs]), "b": pd.Categorical([b for _, b in pairs]),
                        "n": [0.0, 1.0] * 8 + [9.0, 10.0] * 2 + [10.0]}, index=[f"c{i}" for i in range(len(pairs))])     # empty bins between
    path = folder / "g.zarr"
    with anndata.settings.override(zarr_write_format=2):
        anndata.AnnData(X=np.zeros((len(pairs), 1), dtype="float32"), obs=obs).write_zarr(path)
    root, proc = _serve(tmp_path_factory, data_dir=str(folder))
    out = {}
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=export.find_browser().path, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                for case, more in GAPS.items():
                    context = browser.new_context(viewport={"width": 1300, "height": 900}, accept_downloads=True)
                    page = context.new_page()
                    page.goto(_link(root, str(path), more))
                    until(page, LOADED, PID, timeout=180)
                    out[case] = {"page": page.evaluate(WHOLE, PID), "script": _script(page, _press(page))}
                    context.close()
            finally:
                browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    return out


@pytest.mark.parametrize("case", list(GAPS))
def test_an_empty_tile_or_bar_is_what_the_page_has(gaps, tmp_path, case):
    page, script = gaps[case]["page"], gaps[case]["script"]
    figure, said = run(script, tmp_path)
    assert "Warning" not in said, said
    got = np.asarray(figure["value"], dtype=float)
    if "z" in page:
        want = np.asarray(page["z"], dtype=float)                    # None, a tile without a number, reads as NaN
        assert any(np.allclose(got.T, z, equal_nan=True) for z in (want, want[::-1])), (got.T, want)
        np.testing.assert_allclose(figure["range"], page["range"])
    else:                                                            # one trace a group, in either order; an empty bar is 0 or nothing
        want = np.nan_to_num(np.asarray(page["bars"], dtype=float))
        if page["norm"]:                                             # the page holds counts and Plotly makes them fractions of each bin
            total = want.sum(axis=0)
            want = np.divide(want, total, out=np.zeros_like(want), where=total > 0)
        got = np.nan_to_num(got.T)
        assert got.shape == want.shape and (np.allclose(got, want) or np.allclose(got, want[::-1])), (got, want)


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    folder = tmp_path_factory.mktemp("countdata")
    path, _ = made(folder, "c.zarr")
    root, proc = _serve(tmp_path_factory, data_dir=str(folder))
    out = {}
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=export.find_browser().path, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])

            def opened(more):
                context = browser.new_context(viewport={"width": 1300, "height": 900}, accept_downloads=True)
                page = context.new_page()
                page.goto(_link(root, str(path), more))
                until(page, LOADED, PID, timeout=180)
                return context, page

            try:
                for case, more in {**CASES, **{k: v for k, (v, _) in REFUSED.items()}}.items():
                    context, page = opened(more)
                    if case in REFUSED:
                        out[case] = {"said": _said(page, _press(page))}
                    else:
                        try:
                            out[case] = {"page": page.evaluate(DRAWN, PID), "script": _script(page, _press(page))}
                        except AssertionError as exc:
                            raise AssertionError(f"{case}: {exc}") from exc
                    context.close()
                # a group hidden by a click on its legend entry
                context, page = opened(CASES["stack"])
                page.locator(f".tile[data-tile-id='{PID}'] .js-plotly-plot .legendtoggle").first.click()
                until(page, "(id) => document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)._fullData.some((t) => t.visible !== true)", PID)
                out["hidden"] = {"said": _said(page, _press(page))}
                context.close()
                # a zoom made by dragging
                context, page = opened(CASES["bar"])
                area = page.locator(f".tile[data-tile-id='{PID}'] .js-plotly-plot .nsewdrag").first
                box = area.bounding_box()
                span = "(id) => JSON.stringify(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)._fullLayout.yaxis.range)"
                whole = page.evaluate(span, PID)
                page.mouse.move(box["x"] + box["width"] * 0.1, box["y"] + box["height"] * 0.2)
                page.mouse.down()
                page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.7, steps=8)
                page.mouse.up()
                until(page, f"([id, whole]) => ({span})(id) !== whole", [PID, whole])
                out["zoomed"] = {"said": _said(page, _press(page))}
                context.close()
            finally:
                browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    return out


@pytest.mark.parametrize("case", list(CASES))
def test_the_bars_and_tiles_are_the_scripts(saved, tmp_path, case):
    page, script = saved[case]["page"], saved[case]["script"]
    figure, said = run(script, tmp_path)
    assert "Warning" not in said, said
    some = lambda a: np.sort([v for v in np.ravel(np.asarray(a, dtype=float)) if np.isfinite(v) and v != 0])      # noqa: E731
    np.testing.assert_allclose(some(figure["value"]), some(page), rtol=1e-6)
    if case == "titled":
        assert figure["title"] == 'Cells <b> & "more"' and figure["x"] == [] and figure["y"] == []


@pytest.mark.parametrize("case,reason", [("pie", "only bars"), ("hidden", "switched off in its legend"), ("zoomed", "it is zoomed")])
def test_a_plot_the_file_cannot_draw_is_refused_on_the_page(saved, case, reason):
    assert saved[case]["said"].startswith("No plain Python for this plot: ") and reason in saved[case]["said"], saved[case]
