"""A Cell-Gene Plot on a grouping whose group is turned off (group-off-rev3-082.md 3): the group does not exist for the plot.
Its column is gone, every statistic across groups (Scale, clustering) is of the groups that are on, a toggle asks the server for
nothing, and turning the group on restores every number. Values are checked against NumPy over the fixture's own arrays.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import csv
import io
import os

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    DATA, GENES, GA, P, S1, TP, _config, _drawn, _features, _open, _plot, _sig, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

CELL_TYPE = {"source": {"type": "obs", "key": "cell_type"}}
AXIS = {"type": "cell-group", "key": GA}
OFF = {"name": "NK cell", "key": ["c:NK cell"], "off": True}
GENE = GENES[5]
TYPES = list(DATA.obs["cell_type"].cat.categories)
MENU = ".cgene-group-menu"      # a pop-over surface in the body layer


def _grouping(entries=(), pid=GA, levels=None):
    part = {**CELL_TYPE, **({"levels": levels, "rest": "exclude"} if levels else {})}
    return {"id": pid, "title": "Grouping 1", "version": 1, "partitionings": [part],
            **({"groupOverrides": list(entries)} if entries else {})}


def _toggle(page, entries):
    """The groups turned off, as the grouping's menu writes them: an except list in `visible` (`entries` are in the 0.8.2 seed form)."""
    keys = [e["key"] for e in entries if e.get("off")]
    page.evaluate("([id, keys]) => window.PanelManager.getPanel(id).updateConfig({ visible: keys.length ? { mode: 'except', keys } : undefined })", [GA, keys])


def _csv(page):
    page.click(f"{TP} .cgene-options-btn")
    page.wait_for_selector("[data-popover='plot-options']")
    with page.expect_download() as got:
        page.click("[data-popover='plot-options'] .cgene-export .cgene-csv-btn")
    rows = list(csv.reader(io.StringIO(open(got.value.path(), encoding="utf-8").read())))
    page.keyboard.press("Escape")
    return rows


def _groups(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().groups", P)


def _plot_cfg(**fields):
    return _plot(cellAxis=AXIS, mode="heatmap", sections=[{"source": S1, "rows": "genes"}], **fields)


def _means():
    x = DATA.logged[:, GENES.index(GENE)].astype(np.float64)
    ct = DATA.obs["cell_type"].astype(str).to_numpy()
    return {t: x[ct == t].mean() for t in TYPES}


def test_a_group_that_is_off_has_no_column_and_nothing_is_asked_and_turning_it_on_restores_it(page, served):
    _open(page, served, {P: _plot_cfg(scale="z_groups"), S1: _sig(S1, "Markers", [GENE]), GA: _grouping()}, open_ids=(P, S1, GA))
    _drawn(page)
    before = _csv(page)
    assert [r[2] for r in before[1:]] == TYPES and _groups(page) == len(TYPES)
    asked = len(page.calls)
    _toggle(page, [OFF])
    until(page, "(id) => window.PanelManager.getPanel(id)._debugState().groups === 5", P)
    _drawn(page)
    waits.expect_stays(lambda: len(page.calls) == asked, "turning a group off asks the server for nothing", page=page, seconds=0.8)
    rows = _csv(page)
    assert [r[2] for r in rows[1:]] == [t for t in TYPES if t != "NK cell"], "no NK cell row"
    # z-score across groups of the mean, over the groups that are on, by NumPy from the fixture's arrays
    m = _means()
    on = [t for t in TYPES if t != "NK cell"]
    v = np.array([m[t] for t in on])
    want = (v - v.mean()) / v.std()
    assert np.allclose([float(r[4]) for r in rows[1:]], v, atol=1e-6), 'the unscaled mean is NumPy over the cells'
    got = [float(r[5]) for r in rows[1:]]
    assert np.allclose(got, want, atol=1e-3), (got, want)
    _toggle(page, [])
    until(page, "(id) => window.PanelManager.getPanel(id)._debugState().groups === 6", P)
    back = _csv(page)
    assert back == before, "turned on, every number is back"


def test_with_clustering_on_the_order_is_that_of_a_grouping_that_never_had_the_group(page, served):
    levels = [f"c:{t}" for t in TYPES if t != "NK cell"]
    cluster = {"groups": "all", "genes": "off"}
    genes = GENES[5:11]
    order = {}
    for name, grouping, off in (("off", _grouping([OFF]), True), ("never", _grouping(levels=levels), False)):
        _open(page, served, {P: _plot_cfg(cluster=cluster), S1: _sig(S1, "Markers", genes), GA: grouping}, open_ids=(P, S1))
        _drawn(page)
        rows = _csv(page)[1:]
        order[name] = [r[2] for r in rows if r[1] == genes[0]]
    assert order["off"] == order["never"] and "NK cell" not in order["off"], order


def test_the_group_axis_names_only_the_groups_that_are_on(page, served):
    _open(page, served, {P: _plot_cfg(), S1: _sig(S1, "Markers", [GENE]), GA: _grouping([OFF])}, open_ids=(P, S1))
    _drawn(page)
    ticks = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').layout.yaxis.ticktext", TP)
    assert "NK cell" not in ticks and len(ticks) == 5, ticks


def test_every_group_off_says_so_with_open_grouping_and_turning_one_on_draws_again(page, served):
    everything = [{"name": t, "key": [f"c:{t}"], "off": True} for t in TYPES]
    _open(page, served, {P: _plot_cfg(), S1: _sig(S1, "Markers", [GENE]), GA: _grouping(everything)}, open_ids=(P, S1, GA))
    until(page, "(s) => document.querySelector(s + ' .cgene-panel').dataset.state === 'alloff'", TP, timeout=60)
    text = page.inner_text(f"{TP} .cgene-alloff")
    assert text.startswith("Every group of 'Grouping 1' is turned off") and "Open grouping" in text, text
    _toggle(page, everything[:-1])
    _drawn(page)
    assert _groups(page) == 1 and page.locator(f"{TP} .cgene-alloff").is_hidden()


def test_3d_draws_the_columns_that_are_on(page, served):
    _open(page, served, {P: _plot_cfg(view="3d"), S1: _sig(S1, "Markers", [GENE]), GA: _grouping([OFF])}, open_ids=(P, S1))
    _drawn(page)
    assert _groups(page) == 5


def test_a_click_on_the_column_where_the_group_that_is_off_stood_opens_the_group_drawn_there(page, served):
    from annzarro.tests.browser.test_cell_gene_clicks import _tick  # noqa: E402
    _open(page, served, {P: _plot_cfg(), S1: _sig(S1, "Markers", [GENE]), GA: _grouping([OFF])}, open_ids=(P, S1))
    _drawn(page)
    ticks = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').layout.yaxis.ticktext", TP)
    at = TYPES.index("NK cell")
    drawn = ticks[at]
    assert drawn == TYPES[at + 1] and "NK cell" not in ticks, "the group after NK cell stands where NK cell would"
    page.mouse.click(*_tick(page, "y", index=at))
    page.wait_for_selector(MENU)
    assert page.inner_text(f"{MENU} .cgene-group-menu__head").lower() == drawn.lower()
    page.click(f"{MENU} [role='menuitem']")
    page.wait_for_selector(f'.tile[data-tile-id="{GA}"]', timeout=30000)
    assert page.locator(MENU).count() == 0
