"""A share link written by 0.8.3 holds `visible` (which groups are shown): the Cell-Gene Plot over such a grouping draws the columns that
are on, for both modes (panels-groups-083.md 3). The same link with the old form is covered by test_cell_gene_group_off.py.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    GA, GENES, P, S1, TP, _drawn, _open, _plot, _sig, page, served)

AXIS = {"type": "cell-group", "key": GA}
NK = [["c:NK cell"]]


def _link(page, served, visible):
    grouping = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}], "visible": visible}
    cfg = {P: _plot(cellAxis=AXIS, mode="heatmap", sections=[{"source": S1, "rows": "genes"}]), S1: _sig(S1, "Markers", [GENES[5]]), GA: grouping}
    _open(page, served, cfg, open_ids=(P, S1))
    _drawn(page)


def _ticks(page):
    return page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').layout.yaxis.ticktext", TP)


def test_an_except_list_in_the_link_leaves_those_groups_out_of_the_plot(page, served):
    _link(page, served, {"mode": "except", "keys": NK})
    ticks = _ticks(page)
    assert "NK cell" not in ticks and len(ticks) == 5, ticks


def test_an_only_list_in_the_link_draws_only_those_groups(page, served):
    _link(page, served, {"mode": "only", "keys": NK})
    assert list(_ticks(page)) == ["NK cell"]
