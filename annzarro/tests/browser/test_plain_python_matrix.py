""""Save plain Python" of a Cell-Gene Plot, run as saved, holds the numbers the page drew.

The real button is pressed. A heatmap's cells are compared with the script's color matrix; a dot plot's dot widths with its size matrix.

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
from scipy import sparse  # noqa: E402

from annzarro import export  # noqa: E402
from annzarro.tests.browser.test_memory_guard import _serve, until  # noqa: E402
from annzarro.tests.server.test_plain_matrix import COLUMN, GENES, PID, made, run  # noqa: E402

POPOVER = "[data-popover='plot-options']"
CASES = {
    "mean": {"mode": "heatmap"},
    "scaled": {"mode": "heatmap", "scale": "var"},
    "pooled": {"mode": "heatmap", "scale": "z_pooled", "swap": True},
    "rest": {"mode": "heatmap", "color": {"stat": "mean_vs_rest", "layer": "X"}},
    "dots": {},
}
REFUSED = {"boxes": ({"mode": "box"}, "boxes, violins and swarms"), "trees": ({"cluster": {"genes": "sections", "groups": "all"}}, "a dendrogram")}
# a group in which no cell has a value of one gene, under every scaling and in a clustered order
GAPS = {
    "none": {"mode": "heatmap", "color": {"stat": "sum", "layer": "X"}},
    "genes": {"mode": "heatmap", "color": {"stat": "sum", "layer": "X"}, "scale": "var"},
    "groups": {"mode": "heatmap", "color": {"stat": "sd", "layer": "X"}, "scale": "group"},
    "z": {"mode": "heatmap", "color": {"stat": "mean_expressing", "layer": "X"}, "scale": "z_groups"},
    "clustered": {"mode": "heatmap", "color": {"stat": "sum", "layer": "X"},
                  "cluster": {"genes": "sections", "groups": "all", "dendrograms": {"genes": False, "groups": False}}},
    "sized": {"color": {"stat": "mean", "layer": "X"}, "size": {"stat": "sum", "layer": "X"}},
}
# the matrix as drawn, groups down and genes across (both reversed when the axes are swapped), and each dot's width
DRAWN = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const heat = g._fullData.find((t) => t.type === 'heatmap');
    const dots = g._fullData.filter((t) => t.type !== 'heatmap' && t.marker && Array.isArray(t.marker.size) && t.marker.colorscale);
    return { z: heat ? heat.z.map((row) => Array.from(row)) : null, range: heat ? [heat.zmin, heat.zmax] : null,
        rows: g._fullLayout.yaxis.ticktext ? Array.from(g._fullLayout.yaxis.ticktext) : null,
        sizes: dots.flatMap((t) => Array.from(t.marker.size)), x: g._fullLayout.xaxis.categoryarray || null }; }"""


def _link(root, store, more):
    config = {"id": PID, "cellAxis": {"type": "obs", "key": COLUMN, "column": ""}, "sections": [{"gene": gene} for gene in GENES], **more}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}], "controlState": {PID: True},
                               "panelConfigs": {PID: config}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def _gaps(folder):
    """Values in which the one cell of the group "one" has none of the second gene: 0 to 3 elsewhere, plus 2 so that no sum is near 0."""
    group = ["one"] + [name for name in ("B cells", "T cells", "Mono") for _ in range(12)]
    values = np.random.default_rng(4).poisson(2, size=(len(group), len(GENES))).astype("float32") + 2
    values[0, 1] = np.nan
    obs = pd.DataFrame({COLUMN: pd.Categorical(group)}, index=[f"c{i}" for i in range(len(group))])
    path = folder / "gaps.zarr"
    with anndata.settings.override(zarr_write_format=2):
        anndata.AnnData(X=sparse.csr_matrix(values), obs=obs, var=pd.DataFrame(index=GENES)).write_zarr(path)
    return path


@pytest.fixture(scope="module")
def gaps(tmp_path_factory):
    folder = tmp_path_factory.mktemp("gapdata")
    path = _gaps(folder)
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
                    until(page, "(id) => !!document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot .main-svg`)"
                          " && JSON.parse(window.annzarroPlotState()).pending === 0 && !JSON.parse(window.annzarroPlotState()).loading", PID, timeout=180)
                    page.locator(f".tile[data-tile-id='{PID}']").get_by_role("button", name="Plot options").first.click()
                    with page.expect_download() as download:
                        page.locator(POPOVER).locator("[data-plain-python='save']").click()
                    out[case] = {"page": page.evaluate(DRAWN, PID), "script": Path(download.value.path()).read_text(encoding="utf-8")}
                    context.close()
            finally:
                browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    return out


@pytest.mark.parametrize("case", [c for c in GAPS if c != "sized"])
def test_a_gap_is_a_gap_and_takes_no_part_in_scaling_or_range(gaps, tmp_path, case):
    page, script = gaps[case]["page"], gaps[case]["script"]
    figure, said = run(script, tmp_path)
    assert "Warning" not in said, said
    want = np.asarray([[np.nan if v is None else v for v in row] for row in page["z"]], dtype=float)
    got = np.asarray(figure["color"], dtype=float)
    assert np.isnan(want).sum() == np.isnan(got).sum() == 1
    assert any(np.allclose(got, z, rtol=1e-5, atol=1e-6, equal_nan=True) for z in (want, want[::-1])), (got, want)
    np.testing.assert_allclose(figure["range"], page["range"], rtol=1e-5, atol=1e-6)


def test_the_dot_sizes_around_a_gap_span_what_the_page_spans(gaps, tmp_path):
    page, script = gaps["sized"]["page"], gaps["sized"]["script"]
    figure, said = run(script, tmp_path)
    assert "Warning" not in said, said
    size = np.asarray(figure["size"], dtype=float).ravel()
    size = np.sort(size[np.isfinite(size)])
    width = np.sort(np.asarray([w for w in page["sizes"] if w], dtype=float))
    assert len(width) == size.size
    small, big = figure["span"]
    assert small == size[0] and big == size[-1] and small > 0                 # a 0 for the gap would be the smallest
    np.testing.assert_allclose((width - width[0]) / (width[-1] - width[0]), (size - small) / (big - small), atol=1e-4)


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    """{case: {"page", "script"} or {"said"}}."""
    folder = tmp_path_factory.mktemp("matrixdata")
    path, _, _ = made(folder, "m.zarr", "dense", names=["B cells", "T cells", "Mono", "rare one", None])
    root, proc = _serve(tmp_path_factory, data_dir=str(folder))
    out = {}
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=export.find_browser().path, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                for case, more in {**CASES, **{k: v for k, (v, _) in REFUSED.items()}}.items():
                    context = browser.new_context(viewport={"width": 1300, "height": 900}, accept_downloads=True)
                    page = context.new_page()
                    page.goto(_link(root, str(path), more))
                    until(page, "(id) => !!document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot .main-svg`)"
                          " && JSON.parse(window.annzarroPlotState()).pending === 0 && !JSON.parse(window.annzarroPlotState()).loading", PID, timeout=180)
                    page.locator(f".tile[data-tile-id='{PID}']").get_by_role("button", name="Plot options").first.click()
                    button = page.locator(POPOVER).locator("[data-plain-python='save']")
                    if case in REFUSED:
                        button.click()
                        until(page, "(s) => document.querySelector(s + ' .az-pop-python-note').textContent", POPOVER)
                        out[case] = {"said": page.locator(POPOVER).locator(".az-pop-python-note").inner_text()}
                    else:
                        with page.expect_download() as download:
                            button.click()
                        out[case] = {"page": page.evaluate(DRAWN, PID), "script": Path(download.value.path()).read_text(encoding="utf-8")}
                    context.close()
                # a zoom made by dragging over the matrix, then taken back
                context = browser.new_context(viewport={"width": 1300, "height": 900}, accept_downloads=True)
                page = context.new_page()
                page.goto(_link(root, str(path), {"mode": "heatmap"}))
                until(page, "(id) => !!document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot .nsewdrag`)"
                      " && JSON.parse(window.annzarroPlotState()).pending === 0 && !JSON.parse(window.annzarroPlotState()).loading", PID, timeout=180)
                area = page.locator(f".tile[data-tile-id='{PID}'] .js-plotly-plot .nsewdrag").first
                box = area.bounding_box()
                span = "(id) => JSON.stringify(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)._fullLayout.xaxis.range)"
                whole = page.evaluate(span, PID)
                page.mouse.move(box["x"] + box["width"] * 0.1, box["y"] + box["height"] * 0.1)
                page.mouse.down()
                page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.6, steps=8)
                page.mouse.up()
                until(page, f"([id, whole]) => ({span})(id) !== whole", [PID, whole])
                page.locator(f".tile[data-tile-id='{PID}']").get_by_role("button", name="Plot options").first.click()
                button, note = page.locator(POPOVER).locator("[data-plain-python='save']"), page.locator(POPOVER).locator(".az-pop-python-note")
                button.click()
                until(page, "(s) => document.querySelector(s + ' .az-pop-python-note').textContent", POPOVER)
                out["zoomed"] = {"said": note.inner_text()}
                page.keyboard.press("Escape")
                area.dblclick()
                until(page, f"([id, whole]) => ({span})(id) === whole", [PID, whole])
                page.locator(f".tile[data-tile-id='{PID}']").get_by_role("button", name="Plot options").first.click()
                with page.expect_download() as download:
                    button.click()
                out["unzoomed"] = {"script": Path(download.value.path()).read_text(encoding="utf-8")}
                context.close()
            finally:
                browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
    return out


def _sorted(a):
    a = np.asarray([[np.nan if v is None else v for v in row] for row in a], dtype=float)
    return np.sort(np.nan_to_num(a.ravel(), nan=1e30))


@pytest.mark.parametrize("case", [c for c in CASES if c != "dots"])
def test_the_heatmaps_cells_are_the_scripts(saved, tmp_path, case):
    page, script = saved[case]["page"], saved[case]["script"]
    figure, said = run(script, tmp_path)
    assert "Warning" not in said, said
    want = np.asarray([[np.nan if v is None else v for v in row] for row in page["z"]], dtype=float)
    got = np.asarray(figure["color"], dtype=float)
    assert got.shape == want.shape
    # Plotly's first row is the lowest one on screen where the axis is reversed by range, not by data: either way up, never mixed
    assert any(np.allclose(got, z, rtol=1e-5, atol=1e-6, equal_nan=True) for z in (want, want[::-1])), (got, want)


def test_the_dots_are_as_wide_as_the_pages_relative_to_each_other(saved, tmp_path):
    page, script = saved["dots"]["page"], saved["dots"]["script"]
    figure, _ = run(script, tmp_path)
    size = np.asarray(figure["size"], dtype=float).ravel()
    width = np.sort(np.asarray([w for w in page["sizes"] if w], dtype=float))
    assert len(width) == size.size
    # both go straight from the smallest to the largest value: the same share of the way for each dot, in order
    share = lambda a: (a - a.min()) / (a.max() - a.min())      # noqa: E731
    np.testing.assert_allclose(share(width), share(np.sort(size)), atol=1e-4)


def test_a_zoomed_matrix_is_refused_until_the_zoom_is_taken_back(saved):
    assert "it is zoomed" in saved["zoomed"]["said"], saved["zoomed"]
    assert saved["unzoomed"]["script"].startswith('"""Cell-Gene Plot')


@pytest.mark.parametrize("case", list(REFUSED))
def test_a_matrix_the_file_cannot_draw_is_refused_on_the_page(saved, case):
    assert saved[case]["said"].startswith("No plain Python for this plot: ") and REFUSED[case][1] in saved[case]["said"]
