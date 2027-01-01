"""A fraction of cells that is not 0 does not read as 0: 10,000 cells in four groups of 2,500; `rare` is found in 1, 2, 5 and 10
cells of them (0.0004, 0.0008, 0.002, 0.004), `common` in all of g3 and half of the others.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import re

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import test_cell_gene_panel as cg  # noqa: E402
from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402

page = cc.page
GROUP = {"source": {"type": "obs", "key": "group"}}
CELLS = 2500


def _make_store(path):
    import anndata as ad
    import numpy as np
    import pandas as pd
    x = np.zeros((4 * CELLS, 2), dtype="float32")
    for g, found in enumerate((1, 2, 5, 10)):
        x[g * CELLS:g * CELLS + found, 0] = 1
        x[g * CELLS:g * CELLS + (CELLS if g == 3 else CELLS // 2), 1] = 1
    obs = pd.DataFrame({"group": pd.Categorical([f"g{i // CELLS}" for i in range(4 * CELLS)]),
                        "side": pd.Categorical(["left" if i % 2 else "right" for i in range(4 * CELLS)])}, index=[f"cell_{i}" for i in range(4 * CELLS)])
    ad.AnnData(X=x, obs=obs, var=pd.DataFrame(index=["rare", "common"])).write_zarr(str(path))
    return str(path)


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def _fraction(gene):
    return {"value": {"kind": "measure"}, "measure": {"stat": "fraction_of_cells", "source": {"type": "layer", "key": "X", "column": gene}, "locked": True}}


def test_the_labels_and_the_hover_of_a_count_plot(page, served):
    cc._open(page, served, {cc.CC: cc._count(mode="bar", x=GROUP, labels="measure", **_fraction("rare"))})
    cc._drawn(page, "bar")
    labels, hover = page.evaluate("""(s) => { const d = document.querySelector(s + ' .ccnt-plot').data;
        return [d.flatMap((t) => t.text || []), d.flatMap((t) => t.hovertext || [])]; }""", cc.S)
    assert labels == ["0.0004", "0.001", "0.002", "0.004"], labels
    assert [h.split(": ")[-1] for h in hover] == labels, hover


def test_the_legend_of_the_dots_and_the_hover_of_a_cell_gene_plot(page, served):
    page.asked = []
    cg._open(page, served, {cg.P: cg._plot(cellAxis={"type": "obs", "key": "group"}, sections=[{"source": cg.S1, "rows": "genes"}],
                                           color={"stat": "mean", "layer": "X"}, size={"stat": "fraction_of_cells", "layer": "X"}),
                            cg.S1: cg._sig(cg.S1, "Rare", ["rare"])}, open_ids=(cg.P, cg.S1))
    cg._drawn(page)
    legend, hover = page.evaluate("""(s) => { const d = document.querySelector(s + ' .js-plotly-plot').data;
        return [d.filter((t) => t.name === 'size legend').flatMap((t) => t.text), d.filter((t) => t.name !== 'size legend').flatMap((t) => t.hovertext || t.text || [])]; }""", cg.TP)
    assert len(legend) > 1 and all(float(t) > 0 for t in legend) and len(set(legend)) == len(legend), legend
    assert any("0.0004" in h for h in hover), hover


PLOT = f"{cc.S} .ccnt-plot"
#: the ticks drawn at `where`: [text, the value it stands at]
TICKS = "([s, where]) => [...document.querySelector(s).querySelectorAll(where)].map((t) => [t.textContent, t.__data__.x])"
AXIS, BAR = ".yaxislayer-above .ytick text", ".cbaxis text"


def _ticks(page, where):
    """The ticks' texts; each says the value it stands at."""
    until(page, "([s, where]) => document.querySelector(s).querySelectorAll(where).length > 1", [PLOT, where], timeout=30)
    ticks = page.evaluate(TICKS, [PLOT, where])
    assert all(abs(float(text) - at) < 1e-9 for text, at in ticks), ticks
    return [text for text, _ in ticks]


@pytest.mark.parametrize("gene, highest", [("rare", 0.004), ("common", 1)])
def test_the_ticks_of_an_axis_and_of_its_svg_file(page, served, tmp_path, gene, highest):
    cc._open(page, served, {cc.CC: cc._count(mode="bar", x=GROUP, **_fraction(gene))})
    cc._drawn(page, "bar")
    ticks = _ticks(page, AXIS)
    assert float(ticks[-1]) == highest and all(re.fullmatch(r"\d(\.\d+)?", t) for t in ticks), ticks
    page.click(f"{cc.S} .ccnt-options-btn")
    with page.expect_download() as file:
        page.click("[data-popover='plot-options'] .az-pop-export-btn[data-format='svg']")
    file.value.save_as(tmp_path / "plot.svg")
    svg = (tmp_path / "plot.svg").read_text(encoding="utf-8")
    drawn = re.findall(r">([\d.]+)</text>", svg[svg.index("yaxislayer-above"):])
    assert drawn[:2] == ["0", ticks[1]] and ticks[-1] in drawn, (ticks, drawn)


def test_the_ticks_above_one_and_of_a_narrow_range(page, served):
    # each side's groups by the share of the group: four halves on each side
    cc._open(page, served, {cc.CC: cc._count(mode="bar", x={"source": {"type": "obs", "key": "side"}}, split=GROUP, arrangement="stack", value={"kind": "share", "of": "split"})})
    cc._drawn(page, "bar")
    assert float(_ticks(page, AXIS)[-1]) == 2
    for low, high in ((0.95, 1.05), (0.998, 1.002)):
        page.evaluate("([s, range]) => window.Plotly.relayout(document.querySelector(s), {'yaxis.range': range})", [PLOT, [low, high]])
        texts = _ticks(page, AXIS)
        assert len(texts) > 2 and len(set(texts)) == len(texts), texts


@pytest.mark.parametrize("view", ["2d", "3d"])
def test_the_ticks_of_a_color_bar(page, served, view):
    cc._open(page, served, {cc.CC: cc._count(mode="heatmap", x=GROUP, y={"source": {"type": "obs", "key": "side"}}, **({"view": "3d"} if view == "3d" else {}), **_fraction("rare"))})
    cc._drawn(page, "heatmap")
    ticks = _ticks(page, BAR)
    assert len(set(ticks)) == len(ticks) and 0 < float(ticks[-1]) <= 0.004, ticks
