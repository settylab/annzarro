"""A Count Plot input that is a grouping draws the bars its column draws (category-order 0.8.2): the cells the grouping itself
leaves out (a factor's rest 'exclude', small groups hidden) are in no bar, as with a column of the same rest. The same grouping
as a Cell Plot colour keeps them in grey, and the Cell-Gene Plot's groups never held them.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402

served, page = cc.served, cc.page
CC, GA = cc.CC, cc.GA
KEPT = {"source": {"type": "obs", "key": "cell_type"}, "levels": ["c:B cell", "c:T cell"], "rest": "exclude"}


def _grouping(recipe):
    return {"id": GA, "title": "Grouping 1", "version": 1, **recipe}


def _bars_of(page, served, x, **panels):
    configs = {CC: cc._count(mode="bar", x=x), **panels}
    cc._open(page, served, configs, open_ids=(CC, GA) if panels else (CC,))
    cc._drawn(page, "bar")
    return sorted(cc._bars(page).items())


def test_a_grouping_with_rest_exclude_draws_the_bars_its_column_draws(page, served):
    column = _bars_of(page, served, KEPT)
    assert [(k[0], v) for k, v in column] == [("B cell", 500), ("T cell", 300)], column
    page.goto("about:blank")
    grouping = _bars_of(page, served, {"source": {"type": "cell-group", "key": GA}}, **{GA: _grouping({"partitionings": [KEPT]})})
    assert [(k[0], v) for k, v in grouping] == [("B cell", 500), ("T cell", 300)], grouping


def test_a_grouping_with_the_small_groups_hidden_draws_the_bars_its_column_draws(page, served):
    hide = {"partitionings": [cc.CELL_TYPE], "small": {"threshold": 100, "mode": "hide"}}
    grouping = _bars_of(page, served, {"source": {"type": "cell-group", "key": GA}}, **{GA: _grouping(hide)})
    heights = sorted(v for _, v in grouping)
    assert heights == [150, 200, 300, 500], grouping
    assert not any("no value" in k[0] for k, _ in grouping), grouping


@pytest.mark.parametrize("grouping_open", [True, False])
def test_the_strip_names_the_grouping_for_the_cells_in_no_group_and_lists_its_reasons_under_the_row(page, served, grouping_open):
    """B2/B3 (the reasons come from the grouping's own reply, so they show with its panel open or closed): cells in no group of a grouping used as X are 'in no group of <title>', not 'in levels left out'; the details list
    the grouping's own reasons under that row, and the rows add up to the cells not counted."""
    two = {"partitionings": [KEPT, {"source": {"type": "obs", "key": "condition"}}], "small": {"threshold": 200, "mode": "hide"}}
    obs = cc.DATA.obs
    in_kept = obs["cell_type"].isin(["B cell", "T cell"])
    size = obs.groupby(["cell_type", "condition"], observed=True)["cell_type"].transform("size")
    grouped = int((in_kept & (size >= 200)).sum())
    no_group = cc.N - grouped
    assert no_group > 400, "the case holds both causes"
    cc._open(page, served, {CC: cc._count(mode="bar", x={"source": {"type": "cell-group", "key": GA}}), GA: _grouping(two)}, open_ids=(CC, GA) if grouping_open else (CC,))
    cc._drawn(page, "bar")
    read = """(s) => { const t = document.querySelector(s + ' .plot-status');
        return { chips: [...t.querySelectorAll('.ps-chip')].map(e => e.textContent),
                 rows: [...t.querySelectorAll('.ps-rows tr[data-kind]')].map(r => ({ kind: r.dataset.kind, why: r.querySelector('.ps-why').firstChild.textContent,
                     n: Number(r.querySelector('.ps-n').textContent.replace(/,/g, '')), notes: [...r.querySelectorAll('.ps-row-notes li')].map(l => l.textContent) })),
                 total: t.querySelector('.ps-total .ps-n') ? Number(t.querySelector('.ps-total .ps-n').textContent.replace(/,/g, '')) : null }; }"""
    cc.until(page, "(s) => { const t = document.querySelector(s + ' .ps-rows'); return !!t && t.querySelector('tr[data-kind=no-group] .ps-row-notes li'); }", cc.S)
    got = page.evaluate(read, cc.S)
    row = next(r for r in got["rows"] if r["kind"] == "no-group")
    assert row["why"] == "X: in no group of 'Grouping 1'" and row["n"] == no_group
    assert got["chips"][0] == f"{no_group:,} in no group of 'Grouping 1'" or got["chips"][0].endswith("in no group of 'Grouping 1'")
    assert row["notes"][0] == "Of the cells shown, in that grouping:"
    assert any("are in no ticked level of cell_type" in n for n in row["notes"]) and any("hidden" in n for n in row["notes"])
    assert not any("levels left out" in r["why"] for r in got["rows"]), got
    assert sum(r["n"] for r in got["rows"]) == got["total"] == no_group, "the rows add up to the cells not counted"
    # Open grouping: the way out is in the grouping, one click away
    assert page.locator(f"{cc.S} .plot-status tr[data-kind=no-group] .ps-action").text_content() == "Open grouping"
