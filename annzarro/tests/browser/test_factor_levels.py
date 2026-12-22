"""A Cell Grouping factor's levels in the one level-state model (design-091-cgene-levels.md, Amendments 3 to 3c).

1.  Unticking a category remembers it as `unticked` (never a kept list), and the grouping's request carries the effective list: `unticked`
    in the default mode. New levels start ticked.
2.  New levels > Start unticked keeps the picture (the same groups), stores `fixed` and the ticked set, sends `levels`, and is one undo step;
    swapping back and Undo return what was.
3.  A level the data lacks and the factor remembers is listed under "Not in this dataset", greyed, makes no group; Forget removes it
    (and Undo brings it back); a pre-0.9.1 link with `levels` opens as a fixed list, with Start unticked selected, and is not rewritten.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import (  # noqa: E402,F401
    A, CELL_TYPE, GA, LEVELS, _cards, _grouping, _open, _ready, _recipe, _state, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

EDIT = f"{A} .az-card[data-index='0'] .az-card__edit"
TYPES = ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
ID = lambda name: f"c:{name}"                       # noqa: E731


# every groups request the page makes, its body as sent (window.__groupBodies)
RECORD = """(() => { window.__groupBodies = []; const f = window.fetch;
  window.fetch = function (url, init) { try { if (String(url).includes('/data/cell_groups') && init && typeof init.body === 'string') window.__groupBodies.push(JSON.parse(init.body)); } catch (e) { /* not json */ }
    return f.apply(this, arguments); }; })();"""


@pytest.fixture
def page(served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1100})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script(RECORD)
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _factor(page):
    return _recipe(page)["partitionings"][0]


def _open_editor(page):
    page.click(EDIT)
    page.wait_for_selector(LEVELS, timeout=10000)


def _first_factor_sent(page, test):
    """Wait for a groups request whose first factor satisfies the JS predicate `test` (a function of the factor's body); return that factor's body."""
    until(page, f"() => window.__groupBodies.some((b) => !b.estimate_only && b.partitionings && ({test})(b.partitionings[0]))", None)
    return page.evaluate(f"() => [...window.__groupBodies].reverse().find((b) => !b.estimate_only && b.partitionings && ({test})(b.partitionings[0])).partitionings[0]")


def _group_title(page):
    return page.inner_text(f"{A} .cgg__title")


def test_unticking_is_remembered_as_unticked_and_the_request_sends_that_list(page, served):
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE])})
    _ready(page)
    _open_editor(page)
    page.uncheck(f"{LEVELS} .cgrp-level[data-id='{ID('T cell')}'] input[type=checkbox]")
    until(page, "() => !!window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].unticked")
    factor = _factor(page)
    assert factor["unticked"] == [ID("T cell")] and "levels" not in factor and "fixed" not in factor
    body = _first_factor_sent(page, "(p) => !!p.unticked")
    assert body.get("unticked") == [ID("T cell")] and "levels" not in body, body
    # a re-ticked level is remembered as ticked, out of the unticked set; nothing is sent for it (all ticked again)
    page.check(f"{LEVELS} .cgrp-level[data-id='{ID('T cell')}'] input[type=checkbox]")
    until(page, "() => !window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].unticked")
    assert _factor(page)["ticked"] == [ID("T cell")]
    last = _first_factor_sent(page, "(p) => !p.unticked && !p.levels")
    assert "ticked" not in last and "fixed" not in last, last


def test_new_levels_start_unticked_keeps_the_picture_and_is_one_undo_step(page, served):
    _open(page, served, {GA: _grouping(partitionings=[{**CELL_TYPE, "unticked": [ID("T cell")]}])})
    _ready(page)
    before = _cards(page)[0]["preview"]
    _open_editor(page)
    undo = _state(page)["undo"]
    page.click(f"{LEVELS} .cgrp-levels__mode [data-fixed='true']")
    until(page, "() => window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].fixed === true")
    factor = _factor(page)
    assert factor["fixed"] is True
    assert set(factor["ticked"]) == {ID(t) for t in TYPES} - {ID("T cell")}, "the present levels that were ticked are recorded"
    assert factor["unticked"] == [ID("T cell")], "the unticked set stays"
    assert _state(page)["undo"] == undo + 1, "one swap, one undo step"
    assert _first_factor_sent(page, "(p) => !!p.levels")["levels"] == factor["ticked"], "the wire carries the ticked set as levels"
    assert _cards(page)[0]["summary"].endswith("fixed list")
    # its counts are shown once its reply has come: the same groups, the picture did not change
    until(page, "([s, b]) => (document.querySelector(s) || {}).textContent === b", [f"{A} .az-card[data-index='0'] .az-card__preview", before])
    assert page.get_attribute(f"{LEVELS} .cgrp-levels__mode [data-fixed='true']", "aria-checked") == "true"
    assert page.locator(f"{LEVELS} .cgrp-levels__pinned").count() == 1, "a fixed list pins its line"
    # back: the picture is the same and the default is back; Undo returns the fixed list
    page.click(f"{LEVELS} .cgrp-levels__mode [data-fixed='false']")
    until(page, "() => window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].fixed === undefined")
    until(page, "([s, b]) => (document.querySelector(s) || {}).textContent === b", [f"{A} .az-card[data-index='0'] .az-card__preview", before])
    page.click(f"{A} .cgrp-undo")
    until(page, "() => window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].fixed === true")


def test_levels_the_data_lacks_are_listed_greyed_make_no_group_and_can_be_forgotten(page, served):
    ghosts = {"unticked": [ID("Plasma cell"), ID("pDC")], "ticked": [ID("Doublet")],
              "labels": {ID("pDC"): "plasmacytoid DC"}, "colors": {"overrides": {ID("Plasma cell"): "#112233"}}}
    _open(page, served, {GA: _grouping(partitionings=[{**CELL_TYPE, **ghosts}])})
    _ready(page)
    summary = _cards(page)[0]["summary"]
    assert "2 unticked not in this dataset" in summary and "1 ticked not in this dataset" in summary, summary
    groups_before = _group_title(page)
    _open_editor(page)
    assert page.inner_text(f"{LEVELS} .cgrp-levels__absent-head") == "Not in this dataset (3)"
    rows = page.locator(f"{LEVELS} .cgrp-levels__absent-row")
    assert rows.count() == 3
    assert page.locator(f"{LEVELS} .cgrp-levels__absent-row input[type=checkbox]").evaluate_all("els => els.map(e => [e.checked, e.disabled])") == [[False, True], [False, True], [True, True]]
    assert "plasmacytoid DC" in page.inner_text(f"{LEVELS} .cgrp-levels__absent-row[data-id='{ID('pDC')}']")
    assert "unticked, not in this dataset" in page.inner_text(f"{LEVELS} .cgrp-levels__absent-row[data-id='{ID('Plasma cell')}']")
    assert _group_title(page) == groups_before, "an absent level makes no group, not even an empty one"
    undo = _state(page)["undo"]
    page.click(f"{LEVELS} .cgrp-levels__absent-row[data-id='{ID('Plasma cell')}'] .cgrp-levels__forget")
    until(page, "() => window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].unticked.length === 1")
    factor = _factor(page)
    assert factor["unticked"] == [ID("pDC")] and ID("Plasma cell") not in factor.get("colors", {}).get("overrides", {}), "Forget drops the tick and the color"
    assert factor["labels"] == {ID("pDC"): "plasmacytoid DC"}, "and only that level's"
    assert _state(page)["undo"] == undo + 1
    page.click(f"{A} .cgrp-undo")
    until(page, "() => window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].unticked.length === 2")
    assert _factor(page)["colors"]["overrides"][ID("Plasma cell")] == "#112233", "Undo brings the color back with the tick"
    _open_editor(page) if page.locator(LEVELS).count() == 0 else None
    page.click(f"{LEVELS} .cgrp-levels__forget-all")
    until(page, "() => { const p = window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0]; return !p.unticked && !p.ticked && !p.labels; }")


def test_a_link_from_before_0_9_1_with_levels_opens_as_a_fixed_list_and_is_not_rewritten(page, served):
    kept = [ID("T cell"), ID("B cell")]
    _open(page, served, {GA: _grouping(partitionings=[{**CELL_TYPE, "levels": kept}])})
    _ready(page)
    assert _factor(page)["levels"] == kept and "fixed" not in _factor(page) and "ticked" not in _factor(page), "read as it was stored"
    assert _cards(page)[0]["summary"].endswith("fixed list")
    _open_editor(page)
    assert page.get_attribute(f"{LEVELS} .cgrp-levels__mode [data-fixed='true']", "aria-checked") == "true", "Start unticked is selected"
    # the first change writes the three keys and removes `levels`
    page.check(f"{LEVELS} .cgrp-level[data-id='{ID('NK cell')}'] input[type=checkbox]")
    until(page, "() => !window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].levels")
    factor = _factor(page)
    assert factor["fixed"] is True and factor["ticked"] == kept + [ID("NK cell")], "a re-ticked level goes last in a fixed list"


# ---- over the level limit (Amendment 3d): the factor needs levels, the grouping waits ----------------------------------------

@pytest.fixture(scope="module")
def served_low_limit(tmp_path_factory):
    """The grouping fixture on a server whose `groups` limit is 5: cell_type has 6 levels, so it is over the limit."""
    from annzarro.tests.browser import test_focus_outside_subset as focus
    from annzarro.tests.browser.test_cell_grouping_panel import _make_store
    from annzarro.tests.browser.test_names_dataset_scope import _serve
    original = focus._make_store
    focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory, "limits:\n  groups: 5\n")
    finally:
        focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def test_a_factor_over_the_limit_makes_the_grouping_wait_and_a_ticked_subset_wakes_it(page, served_low_limit):
    _open(page, served_low_limit, {GA: _grouping(partitionings=[CELL_TYPE])})
    until(page, "() => { const e = document.querySelector('.cgrp-status'); return !!e && e.dataset.state === 'refused'; }", None)
    text = page.inner_text(f"{A} .cgrp-status__text")
    assert text == "cell_type has 6 levels. More than 5 can't be drawn; choose a subset.", text
    assert page.locator(f"{A} .cgrp-action[data-action='levels:0']").count() == 1, "the way out is the factor's levels"
    asked = lambda: [b for b in page.evaluate("() => window.__groupBodies") if not b.get("estimate_only")]      # noqa: E731
    assert len(asked()) == 1, "the one request the server refused is how the page learns the factor is over the limit"
    page.click(f"{A} .cgrp-action[data-action='levels:0']")
    page.wait_for_selector(f"{LEVELS} .cgrp-level", timeout=15000)
    assert len(asked()) == 1, "nothing more is asked of the server while the factor needs levels"
    assert page.locator(f"{LEVELS} .cgrp-levels__pinned").inner_text().lstrip("\u2691 ").startswith("Fixed list (required)")
    assert page.get_attribute(f"{LEVELS} .cgrp-levels__mode [data-fixed='true']", "aria-disabled") == "true", "no swap over the limit"
    assert page.locator(f"{LEVELS} .cgrp-levels__actions button").first.is_disabled(), "Tick all is off"
    page.check(f"{LEVELS} .cgrp-level[data-id='{ID('B cell')}'] input[type=checkbox]")
    page.check(f"{LEVELS} .cgrp-level[data-id='{ID('T cell')}'] input[type=checkbox]")
    until(page, "() => (window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].ticked || []).length === 2")
    factor = _factor(page)
    assert factor["ticked"] == [ID("B cell"), ID("T cell")] and "fixed" not in factor, "a tick over the limit writes ticked and never fixed"
    body = _first_factor_sent(page, "(p) => !!p.levels && p.levels.length === 2")
    assert body["levels"] == [ID("B cell"), ID("T cell")] and "unticked" not in body and body.get("rest") == "exclude", body
    _ready(page)
    assert _group_title(page) == "Groups 2", "the two ticked levels; the rest is left out over the limit, so no other group can take the count past the cap"


def test_an_over_limit_factor_card_shows_a_warning_link_that_opens_its_list_and_reads_fixed_list_once_ticked(page, served_low_limit):
    _open(page, served_low_limit, {GA: _grouping(partitionings=[CELL_TYPE])})
    until(page, "() => { const e = document.querySelector('.cgrp-status'); return !!e && e.dataset.state === 'refused'; }", None)
    link = page.locator(f"{A} .az-card__over")
    assert link.count() == 1
    assert link.inner_text() == "⚠ Choose levels ▾", "a factor that needs levels is marked on its card"
    assert page.locator(f"{A} .az-card__note").inner_text().strip(), "the card's own sentence stays beside the link"
    link.click()
    page.wait_for_selector(f"{LEVELS} .cgrp-level", timeout=15000)
    page.check(f"{LEVELS} .cgrp-level[data-id='{ID('B cell')}'] input[type=checkbox]")
    until(page, "() => (window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].ticked || []).length === 1")
    _ready(page)
    assert page.locator(f"{A} .az-card__over").inner_text() == "Choose levels (fixed list) ▾", "ticked: no warning, and the list is a fixed one"


def test_a_plot_waiting_for_an_over_limit_grouping_offers_choose_levels_that_opens_the_factor_list(page, served_low_limit):
    from annzarro.tests.browser.test_cell_group_plots import C as PLOT, P, _plot, _url, by
    page.goto(_url(served_low_limit, [P, GA], {P: _plot(color=by(GA)), GA: _grouping(partitionings=[CELL_TYPE])}))
    notice = f"{PLOT} .score-notice"
    until(page, "(s) => { const n = document.querySelector(s); return !!n && n.dataset.state === 'refused'; }", notice, timeout=60)
    text = page.inner_text(notice)
    assert "cell_type has 6 levels. More than 5 can't be drawn; choose a subset." in text, text
    way = page.locator(f"{notice} [data-ps-action='group-choose-levels']")
    assert way.inner_text() == "Choose levels of cell_type"
    way.click()
    page.wait_for_selector(f"{LEVELS} .cgrp-level", timeout=15000)
    page.check(f"{LEVELS} .cgrp-level[data-id='{ID('B cell')}'] input[type=checkbox]")
    page.check(f"{LEVELS} .cgrp-level[data-id='{ID('T cell')}'] input[type=checkbox]")
    until(page, "(s) => !document.querySelector(s)", notice, timeout=60)


# ---- a tick keeps the list where it was (0.9.8)
from annzarro.tests.browser.level_scroll import scroll_and_pick, click_box, assert_kept  # noqa: E402

SCROLLER = f"{LEVELS} .az-popover-body"
ROW = f"{LEVELS} .cgrp-level"


def test_unticking_two_neighbouring_levels_keeps_the_list_scrolled_and_the_focus(page, served):
    page.set_viewport_size({"width": 1500, "height": 620})
    _open(page, served, {GA: _grouping(partitionings=[{"source": {"type": "obs", "key": "sample"}}])})
    _ready(page)
    _open_editor(page)
    top, ids = scroll_and_pick(page, SCROLLER, ROW)
    done = []
    for id_ in ids:
        click_box(page, ROW, id_)
        done.append(id_)
        until(page, "(want) => { const u = window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].unticked || []; return want.every((i) => u.includes(i)); }", done)
        _ready(page)
        assert_kept(page, SCROLLER, ROW, id_, top, in_view=ids[1] if id_ == ids[0] else False)      # an unticked level moves to the end of the list; its neighbour stays


def test_the_list_keeps_its_place_when_the_groups_reply_arrives_later(page, served):
    page.set_viewport_size({"width": 1500, "height": 620})
    _open(page, served, {GA: _grouping(partitionings=[{"source": {"type": "obs", "key": "sample"}}])})
    _ready(page)
    _open_editor(page)
    top, (first, second) = scroll_and_pick(page, SCROLLER, ROW)
    held, gate = [], {"open": False}
    page.route("**/data/cell_groups*", lambda route: route.continue_() if gate["open"] else held.append(route))      # the reply is held until the test lets it go
    with page.expect_request("**/data/cell_groups*"):
        click_box(page, ROW, first)
    assert_kept(page, SCROLLER, ROW, first, top, in_view=second)             # the paint before the reply
    gate["open"] = True
    for route in held:
        route.continue_()
    _ready(page)
    assert_kept(page, SCROLLER, ROW, first, top, in_view=second)             # the paint after it
    click_box(page, ROW, second)
    _ready(page)
    assert_kept(page, SCROLLER, ROW, second, top, in_view=False)
