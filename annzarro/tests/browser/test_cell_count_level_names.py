"""A categorical column whose levels are 0, 1, 2, ... shows plain names in a count plot (v0.9.6).

v0.9.5 read "leiden=0" and "leiden=1" in the "Levels of leiden" pop-over (and on the axis) but "2", "3", "4" for the rest, because a
split by a column whose levels are also 0 and 1 made the two labels collide and SHR-9's `column=name` form was applied to the lists
of one axis. A level is its own name in the pop-over, the ticks and the legend; the hover line that joins two axes qualifies a shared one.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pandas as pd
import pytest

from annzarro.tests.browser import test_cell_count_panel as cc
from annzarro.tests.browser.test_cell_count_panel import S, _count, _drawn, _open, _plot, page  # noqa: F401
from annzarro.tests.browser import test_focus_outside_subset as _focus
from annzarro.tests.browser.test_names_dataset_scope import _serve
from annzarro.tests.core import grouping_store as gstore

LEIDEN = {"source": {"type": "obs", "key": "leiden"}}
TWIN = {"source": {"type": "obs", "key": "twin"}}


def _make_store(path):
    data = gstore.make_data()
    n = gstore.N_OBS
    obs = data.obs.copy()
    obs["leiden"] = pd.Categorical([str(i % 5) for i in range(n)], categories=["0", "1", "2", "3", "4"])
    obs["twin"] = pd.Categorical([str(i % 2) for i in range(n)], categories=["0", "1"])
    data.obs = obs
    gstore.make_store(str(path), "csc", "zarr", data=data)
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


def test_levels_zero_and_one_read_as_their_names_in_the_popover_and_on_the_axis(page, served):  # noqa: F811
    cc._open(page, served, {cc.CC: _count(mode="bar", x=LEIDEN, split=TWIN)})
    cc._drawn(page, "bar")
    assert _plot(page)["layout"]["xaxis"]["ticktext"] == ["0", "1", "2", "3", "4"]
    page.click(f"{S} [data-row='x'] .ccnt-choose")
    page.wait_for_selector("[data-popover='levels'] .ccnt-level__label")
    names = page.eval_on_selector_all("[data-popover='levels'] .ccnt-level__label", "els => els.map(e => e.textContent.trim())")
    assert names == ["0", "1", "2", "3", "4"], names
    shot = os.environ.get("LEVELNAMES_SHOT")
    if shot:
        page.locator("[data-popover='levels']").screenshot(path=shot)


def test_the_legend_of_the_split_reads_its_own_names(page, served):  # noqa: F811
    cc._open(page, served, {cc.CC: _count(mode="bar", x=LEIDEN, split=TWIN)})
    cc._drawn(page, "bar")
    assert sorted(t["name"] for t in _plot(page)["data"]) == ["0", "1"]
