"""The values a plot draws and the name they have, where the source is computed: another statistic of the same group, another method of the same score,
chosen and canceled; a grouping that is renamed; a score of a link from before a score had a layer. (Plain columns and genes: test_names_are_of_the_values_drawn.py.)
"""
import pytest

from annzarro.tests.browser import test_cell_group_plots as grouped
from annzarro.tests.browser import test_gene_plot_group_stat as stats
from annzarro.tests.browser import test_gene_table_source as scores
from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.test_cell_gene_panel import served  # noqa: F401  (the store of the groupings)
from annzarro.tests.browser.test_names_are_of_the_values_drawn import CANCEL, FRAMES, WHOLE, _saved, _step
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

playwright = pytest.importorskip("playwright.sync_api")

SHOWN = """(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`);
    const t = ((gd && gd.data) || []).find((one) => one.marker && one.marker.colorbar && typeof one.marker.color !== 'string' && one.x && one.x.length);
    return t ? { bar: String((t.marker.colorbar.title || {}).text || ''), values: Array.from(t.marker.color).sort((a, b) => a - b), hover: String(t.hovertemplate) } : null; }"""
CELL = "cell-plot-C"


@pytest.fixture(scope="module")
def scored(tmp_path_factory):
    proc, root, store = scores._served(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture(params=["chromium", "webkit"])
def page(request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        yield scores._new_page(browser)
        browser.close()


def _statistic(page, served):  # noqa: F811
    stats._open(page, served, {stats.G: stats._plot(color=stats._stat()), stats.GA: stats._grouping()})
    return stats.G, {"color": stats._stat(stat="fraction_of_cells"), "hoverInfo": [{"type": "var", "key": "gene_name"}]}, "gene_name"


def _method(page, scored):
    score = {**scores.TABLE_SCORE, "column": "mean", "layer": "X"}
    scores._open_table_link(page, scored, plots={CELL: scores._cell(color=score)})
    return CELL, {"color": {**score, "column": "sum"}, "hoverInfo": [{"type": "obs", "key": "score"}]}, "/data/obs"


@pytest.mark.parametrize("kind", ["a group's statistic", "a gene table's score"])
def test_another_statistic_of_the_same_source_is_canceled(page, served, scored, kind):  # noqa: F811
    plot, change, key = _statistic(page, served) if kind == "a group's statistic" else _method(page, scored)
    _wait(page, lambda: page.evaluate(SHOWN, plot), "the plot is drawn, colored by the first statistic", 60)
    wait_until_settled(page)
    before, asked = page.evaluate(SHOWN, plot), []
    page.on("request", lambda request: asked.append(request.url) if key in request.url or key in (request.post_data or "") else None)
    release = hold(page, (key,))
    try:
        page.evaluate(WHOLE, [plot, change])
        _wait(page, lambda: asked, "the case: the hover text is asked for, and held", 20)
        page.evaluate(FRAMES)
        page.wait_for_function(CANCEL, arg=plot, timeout=15000)
    finally:
        release()
    wait_until_settled(page)
    canceled = page.evaluate(SHOWN, plot)
    assert canceled == before, "canceled: the picture of before, under its own name"
    _step(page, plot, "map")
    _wait(page, lambda: (page.evaluate(SHOWN, plot) or before)["bar"] != before["bar"], "the option loads the plot, as it is chosen", 30)
    wait_until_settled(page)
    after = page.evaluate(SHOWN, plot)
    assert after["values"] != before["values"], f"the bar says {after['bar']!r} over the values of {before['bar']!r}"


def test_a_grouping_that_is_renamed_renames_the_legend(page, served):  # noqa: F811
    grouped._open(page, served, {grouped.P: grouped._plot(color=grouped.by(grouped.GA)), grouped.GA: grouped._grouping()}, open_ids=(grouped.P, grouped.GA))
    grouped._wait_legend(page, grouped.TYPES)
    assert grouped._legend(page) == "Grouping 1"
    title = page.locator(f".tile[data-tile-id='{grouped.GA}'] .tile-title")
    title.fill("Named again")
    title.press("Tab")
    _wait(page, lambda: grouped._legend(page) == "Named again", "the legend has the new name, with nothing else done", 20)


def test_a_score_of_a_link_without_its_layer_keeps_its_title(page, scored):
    scores._open_table_link(page, scored, plots={CELL: scores._cell(color={"type": "gene-score", "key": scores.TAB, "column": "mean"})})
    _wait(page, lambda: page.evaluate(SHOWN, CELL), "the plot is drawn", 60)
    wait_until_settled(page)
    opened = page.evaluate(SHOWN, CELL)["bar"]
    assert "Gene Table 1" in opened, opened
    _step(page, CELL, "map")
    wait_until_settled(page)
    assert page.evaluate(SHOWN, CELL)["bar"] == opened, "after the map"
    page.fill(f"#point-size-input-{CELL}", "14")
    page.press(f"#point-size-input-{CELL}", "Tab")
    wait_until_settled(page)
    assert page.evaluate(SHOWN, CELL)["bar"] == opened, "after a point size"
    file = _saved(page, CELL)
    assert file is None or "Gene Table 1" in str(file[0]), "the file has the title"


def test_a_score_of_a_link_without_its_layer_is_savable_after_undo(page, scored):
    """Another color, canceled, and Undo: the entry of before may name no layer, the picture's own source does."""
    scores._open_table_link(page, scored, plots={CELL: scores._cell(color={"type": "gene-score", "key": scores.TAB, "column": "mean"})})
    _wait(page, lambda: page.evaluate(SHOWN, CELL), "the plot is drawn", 60)
    wait_until_settled(page)
    before = page.evaluate(SHOWN, CELL)
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    entry = page.evaluate("() => history.state.azIdx || 0")
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == entry, "for 3 s a view just opened takes what no hand changed as its own", page=page, seconds=3.5, interval=0.5)
    asked = []
    page.on("request", lambda request: asked.append(1) if "/data/obs" in request.url else None)
    release = hold(page, ("/data/obs",))
    try:
        page.evaluate(WHOLE, [CELL, {"color": {"type": "obs", "key": "score", "column": ""}}])
        _wait(page, lambda: asked, "the case: the other color is asked for, and held", 20)
        page.wait_for_function(CANCEL, arg=CELL, timeout=15000)
    finally:
        release()
    page.wait_for_function("(at) => (history.state.azIdx || 0) === at + 1", arg=entry, timeout=20000)
    page.click("#view-undo")
    page.wait_for_function("(at) => (history.state.azIdx || 0) === at", arg=entry, timeout=20000)
    wait_until_settled(page)
    assert page.evaluate(SHOWN, CELL) == before
    file = _saved(page, CELL)
    assert file is None or "Gene Table 1" in str(file[0]), "a file, with the title"
