"""A categorical column whose levels are 0, 1, 2, ... shows plain names in a count plot (v0.9.6).

v0.9.5 read "leiden=0" and "leiden=1" in the "Levels of leiden" pop-over (and on the axis) but "2", "3", "4" for the rest, because a
split by a column whose levels are also 0 and 1 made the two labels collide and SHR-9's `column=name` form was applied to the lists
of one axis. A level is its own name in the pop-over, the ticks and the legend; the hover line that joins two axes qualifies a shared one.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import copy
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
AB = {"source": {"type": "obs", "key": "ab"}}


def _make_store(path):
    data = copy.copy(gstore.make_data())      # the fixture is one object for the whole process: its obs is another test's too
    n = gstore.N_OBS
    obs = data.obs.copy()
    obs["leiden"] = pd.Categorical([str(i % 5) for i in range(n)], categories=["0", "1", "2", "3", "4"])
    obs["twin"] = pd.Categorical([str(i % 2) for i in range(n)], categories=["0", "1"])
    obs["ab"] = pd.Categorical(["AB"[i % 2] for i in range(n)], categories=["A", "B"])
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


def _popover_names(page, row):
    page.click(f"{S} [data-row='{row}'] .ccnt-choose")
    page.wait_for_selector("[data-popover='levels'] .ccnt-level__label")
    names = page.eval_on_selector_all("[data-popover='levels'] .ccnt-level__label", "els => els.map(e => e.textContent.trim())")
    page.keyboard.press("Escape")
    return names


def _hovers(page):
    return page.evaluate("""(s) => { const p = document.querySelector(s + ' .ccnt-plot');
        return p.data.filter(t => t.meta !== 'az-legend').flatMap(t => Array.from(t.hovertext || [])); }""", S)


@pytest.mark.parametrize("colour, levels", [(AB, ["A", "B"]), (TWIN, ["0", "1"])])
def test_a_two_level_categorical_colour_column_is_not_boolean(page, served, colour, levels):  # noqa: F811
    """Two levels are not a flag: only a boolean dtype column gets its own words (annzarro/core/cell_groups.py sets `boolean` for it alone)."""
    cc._open(page, served, {cc.CC: _count(mode="bar", x=LEIDEN, split=colour)})
    cc._drawn(page, "bar")
    assert sorted(t["name"] for t in _plot(page)["data"]) == levels
    assert _popover_names(page, "split") == levels
    hovers = [h.split("<br>")[0] for h in _hovers(page)]
    assert hovers
    if colour is AB:        # nothing shared: no hover line is qualified
        assert not [h for h in hovers if "=" in h], hovers
    else:                   # only a line whose two names are the same is: "leiden=0 \u00d7 twin=0", but "2 \u00d7 1"
        assert {"leiden=0 \u00d7 twin=0", "leiden=1 \u00d7 twin=1", "0 \u00d7 1", "2 \u00d7 1"} <= set(hovers), hovers


GROUPING = {"id": cc.GA, "title": "Leiden by twin", "version": 1, "partitionings": [LEIDEN, TWIN]}
PIES = """(s) => { const p = document.querySelector(s + ' .ccnt-plot');
    return p.data.filter(t => t.type === 'pie').map(t => ({ labels: Array.from(t.labels), hover: Array.from(t.hovertext || []).map(h => String(h).split('<br>')[0]) })); }"""


def test_a_pie_labels_its_slices_with_plain_names_and_qualifies_only_a_joined_hover(page, served):  # noqa: F811
    cc._open(page, served, {cc.CC: _count(mode="pie", x=LEIDEN, split=TWIN)})
    cc._drawn(page, "pie")
    pies = page.evaluate(PIES, S)
    assert pies
    labels = {label for t in pies for label in t["labels"]}
    assert labels and not [x for x in labels if "=" in x], labels
    assert {"0", "1", "2", "3", "4"} <= labels, labels
    hovers = {h for t in pies for h in t["hover"]}
    assert not [h for h in hovers if "=" in h and h.split(" × ")[0].split("=")[-1] != h.split(" × ")[-1].split("=")[-1]], hovers
    assert all(h.count("=") in (0, 2) for h in hovers), hovers


def test_rings_by_factor_name_their_levels_plainly_in_the_hover_and_the_legend(page, served):  # noqa: F811
    """A ring's slices are keyed by group; what names them is the hover (under the ring's own title) and the legend."""
    cc._open(page, served, {cc.CC: _count(mode="pie", x={"source": {"type": "cell-group", "key": cc.GA}}, rings={"by": "factors"}),
                            cc.GA: GROUPING}, open_ids=(cc.CC, cc.GA))
    cc._drawn(page, "pie", "c.rings && c.rings.by === 'factors'")
    seen = page.evaluate("""(s) => { const p = document.querySelector(s + ' .ccnt-plot');
        return { hover: p.data.filter(t => t.type === 'pie').flatMap(t => Array.from(t.hovertext || [])).flatMap(h => String(h).split('<br>')),
                 legend: p.data.filter(t => t.meta === 'az-legend' || t.showlegend).map(t => String(t.name)) }; }""", S)
    named = [h for h in seen["hover"] if h.startswith(("leiden: ", "twin: "))]
    assert {"leiden: 0", "leiden: 1", "leiden: 2", "twin: 0", "twin: 1"} <= set(named), sorted(set(named))
    assert not [x for x in seen["hover"] + seen["legend"] if "leiden=" in x or "twin=" in x], seen
