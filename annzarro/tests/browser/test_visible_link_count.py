"""A share link written by 0.8.3 holds `visible` (which groups are shown), not `off: true` in the entries: the Cell Count Plot over such a
grouping honours it as it opens, for both modes, with every share over the cells left (panels-groups-083.md 3). The same link with the
old form is covered by test_count_plot_group_off.py.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402

served = cc.served
page = cc.page
CC, GA = cc.CC, cc.GA
BY_GROUPING = {"source": {"type": "cell-group", "key": GA}}
NK = [["c:NK cell"]]


def _open(page, served, visible):
    grouping = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [cc.CELL_TYPE], "visible": visible}
    count = cc._count(mode="bar", x=BY_GROUPING, value={"kind": "share", "of": "all"})
    cc._open(page, served, {CC: count, GA: grouping}, open_ids=(CC, GA))
    cc._drawn(page, "bar")


def test_an_except_list_in_the_link_leaves_those_groups_out(page, served):
    _open(page, served, {"mode": "except", "keys": NK})
    bars = cc._bars(page)
    assert not any(k[0] == "NK cell" for k in bars) and any(k[0] == "B cell" for k in bars), bars
    counts = cc.DATA.obs["cell_type"].value_counts()
    left = cc.N - int(counts["NK cell"])
    assert abs(bars[("B cell", None)] - int(counts["B cell"]) / left) < 1e-12, "every share is over the cells left"
    assert abs(sum(bars.values()) - 1) < 1e-12


def test_an_only_list_in_the_link_draws_only_those_groups(page, served):
    _open(page, served, {"mode": "only", "keys": NK})
    bars = cc._bars(page)
    assert {k[0] for k in bars} == {"NK cell"}, bars
    assert abs(sum(bars.values()) - 1) < 1e-12, "the one group that is on is the whole"
