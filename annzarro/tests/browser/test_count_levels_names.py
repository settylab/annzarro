"""Choose levels of a Count Plot input that is a Cell Grouping lists each group once, by its display name, before and after the
grouping is edited (0.8.2 operator report: after an update the list showed raw keys, g:["bin:0"], twice).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served = cc.served
page = cc.page
CC, GA, S = cc.CC, cc.GA, cc.S
BY_GROUPING = {"source": {"type": "cell-group", "key": GA}}
POP = "[data-popover='levels']"
BINNED = {"source": {"type": "obs", "key": "score"}, "binning": {"method": "equal_count", "bins": 3}}


def _grouping(partitioning, **extra):
    return {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [partitioning], **extra}


def _update(page, **fields):
    page.evaluate("([id, f]) => window.PanelManager.getPanel(id).updateConfig(f)", [GA, fields])


def _names_after(page, want_count):
    """Open Choose levels of X and read its rows' names once the list has `want_count` rows."""
    page.click(f"{S} [data-row='x'] .ccnt-choose")
    page.wait_for_selector(f"{POP} .ccnt-level", timeout=10000)
    until(page, "(n) => { const p = document.querySelector(\"[data-popover='levels']\"); return !!p && (p.querySelectorAll('.ccnt-level').length >= n || !!p.querySelector('.ccnt-levels__note')); }", want_count)
    names = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='levels'] .ccnt-level .ccnt-level__label\")].map((e) => e.textContent)")
    page.keyboard.press("Escape")
    page.wait_for_selector(POP, state="detached")
    return names


def _clean(names, want_count):
    assert len(names) == want_count and len(set(names)) == want_count, f"each level once: {names}"
    assert not any("g:[" in n or n.startswith(("bin:", "c:")) for n in names), f"names, not keys: {names}"


def _open(page, served, partitioning, **extra):
    cc._open(page, served, {CC: cc._count(mode="bar", x=BY_GROUPING), GA: _grouping(partitioning, **extra)}, open_ids=(CC, GA))
    cc._drawn(page, "bar")


@pytest.mark.parametrize("edit", ["bins", "rename"])
def test_a_binned_grouping_lists_its_levels_by_name_once_after_an_update(page, served, edit):
    _open(page, served, BINNED)
    _clean(_names_after(page, 3), 3)
    if edit == "bins":
        _update(page, partitionings=[{**BINNED, "binning": {"method": "equal_count", "bins": 4}}])
        count = 4
    else:
        _update(page, groupOverrides=[{"name": "bin 1", "key": ["bin:0"], "label": "lowest"}])
        count = 3
    cc._drawn(page, "bar")
    names = _names_after(page, count)
    _clean(names, count)
    if edit == "rename":
        assert "lowest" in names, names


@pytest.mark.parametrize("edit", ["rename", "off"])
def test_a_categorical_grouping_lists_its_levels_by_name_once_after_an_update(page, served, edit):
    _open(page, served, cc.CELL_TYPE)
    first = _names_after(page, 6)
    _clean(first, 6)
    if edit == "rename":
        _update(page, groupOverrides=[{"name": "NK cell", "key": ["c:NK cell"], "label": "Natural killer"}])
    else:
        _update(page, groupOverrides=[{"name": "NK cell", "key": ["c:NK cell"], "off": True}])
    cc._drawn(page, "bar")
    names = _names_after(page, 6)
    _clean(names, 6)
    if edit == "rename":
        assert "Natural killer" in names and "NK cell" not in names, names


def _hold_grid_back(page):
    """From now on the grid of the plot is refused, as when the plot is not drawn: Choose levels then asks for the levels alone."""
    state = {"on": False}

    def handle(route):
        body = json.loads(route.request.post_data or "{}") if route.request.method == "POST" else {}
        if state["on"] and route.request.method == "POST" and body.get("shape") == "grid" and not body.get("estimate_only"):
            route.fulfill(status=422, content_type="application/json", body=json.dumps(
                {"error": "Partitioning 1 has 46 levels; a bar takes 8 there.", "reason": "too_many_levels", "axis": 0, "count": 46, "limit": 8, "mode": "bar"}))
        else:
            route.continue_()
    page.route("**/data/cell_groups*", handle)
    return state


def test_the_levels_asked_for_alone_after_an_update_are_names_once(page, served):
    state = _hold_grid_back(page)
    _open(page, served, BINNED)
    _clean(_names_after(page, 3), 3)
    state["on"] = True
    _update(page, partitionings=[{**BINNED, "binning": {"method": "equal_count", "bins": 4}}], groupOverrides=[{"name": "bin 1", "key": ["bin:0"], "label": "lowest"}])
    until(page, "(s) => { const r = document.querySelector(s + ' .ccnt-panel'); return r && r.dataset.state === 'refused'; }", S)
    names = _names_after(page, 4)
    _clean(names, 4)
    assert "lowest" in names, names


def test_a_categorical_grouping_with_a_factor_added_lists_names_once_when_asked_for_alone(page, served):
    state = _hold_grid_back(page)
    _open(page, served, cc.CELL_TYPE)
    _clean(_names_after(page, 6), 6)
    state["on"] = True
    _update(page, partitionings=[cc.CELL_TYPE, cc.CONDITION])
    until(page, "(s) => { const r = document.querySelector(s + ' .ccnt-panel'); return r && r.dataset.state === 'refused'; }", S)
    names = _names_after(page, 12)
    _clean(names, 12)
    assert any("B cell" in n for n in names), names


def _off_block(page):
    """Open Choose levels of X; the names under its Turned off heading, and the grouping panel's own rows for them."""
    page.click(f"{S} [data-row='x'] .ccnt-choose")
    page.wait_for_selector(f"{POP} .ccnt-levels__off-head", timeout=10000)
    names = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='levels'] .ccnt-level--off .ccnt-level__label\")].map((e) => e.textContent)")
    page.keyboard.press("Escape")
    page.wait_for_selector(POP, state="detached")
    return names


def test_groups_turned_off_are_listed_by_name_whether_or_not_the_levels_hold_them(page, served):
    off = {"name": "NK cell", "key": ["c:NK cell"], "off": True}
    _open(page, served, cc.CELL_TYPE, groupOverrides=[off])
    names = _off_block(page)
    assert names == ["NK cell"], names
    # the grouping now reads a column that has no such group: the record is held, the group is off still
    _update(page, partitionings=[BINNED])
    cc._drawn(page, "bar")
    names = _off_block(page)
    assert names and not any("g:[" in n for n in names), names
    assert names == ["NK cell"], names


def test_groups_turned_off_are_listed_by_name_when_the_levels_are_asked_for_alone(page, served):
    state = _hold_grid_back(page)
    off = {"name": "NK cell", "key": ["c:NK cell"], "off": True}
    _open(page, served, cc.CELL_TYPE, groupOverrides=[off])
    assert _off_block(page) == ["NK cell"]
    state["on"] = True
    _update(page, partitionings=[BINNED])
    until(page, "(s) => { const r = document.querySelector(s + ' .ccnt-panel'); return r && r.dataset.state === 'refused'; }", S)
    names = _off_block(page)
    assert names == ["NK cell"], names
