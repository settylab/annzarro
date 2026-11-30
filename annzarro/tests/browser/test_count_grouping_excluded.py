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
