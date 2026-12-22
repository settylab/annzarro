"""A number read by its values (binning method `categories`) in a Count Plot draws. The engine answers it as a categorical partitioning
(levels `c:<value>`, no edges), and the browser once labelled it as bins, threw inside the draw, and left the plot "computing" for ever.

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


@pytest.mark.parametrize("mode", ["bar", "pie"])
@pytest.mark.parametrize("key", ["batch", "pseudotime"])
def test_a_number_read_by_its_values_draws_in_bar_and_pie(page, served, mode, key):
    cc._open(page, served, {cc.CC: cc._count(mode=mode, x={"source": {"type": "obs", "key": key}, "binning": {"method": "categories"}})})
    cc._drawn(page, mode)
    values = int(cc.DATA.obs[key].nunique())
    drawn = page.evaluate("(s) => { const t = document.querySelector(s + ' .ccnt-plot').data.find((d) => d.meta !== 'az-legend'); return (t.values || t.y || t.x).length; }", cc.S)
    assert drawn >= min(values, 12)


def test_a_pie_sorts_its_slices_by_size_not_by_height(page, served):
    cc._open(page, served, {cc.CC: cc._count(mode="pie", x={"source": {"type": "obs", "key": "batch"}, "binning": {"method": "categories"}})})
    cc._drawn(page, "pie")
    assert page.inner_text(f"{cc.S} .ccnt-sort") == "Sort by size"
