"""The shared binning editor in a Cell Count Plot, in a real browser, against the real grid route (design-shared-binning-editor.md).

The store is the grouping fixture (tests/core/grouping_store.py): ``depth`` has 60% exact zeros, ``signed`` both signs,
``score`` is continuous.

1.  The distribution with the edges, the bins with their cells, thresholds that move by the keyboard as one undo step.
2.  A zero-heavy input the user chooses gets the zero bin once, as one undoable step; a link, a reload and an undo never
    decide it again (A1).
3.  (step 4) A range typed on a plot keeps the cells outside it in the end bins, and a stored plot keeps leaving them out (A2).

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
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import _captured_url  # noqa: E402

served = cc.served
page = cc.page

CC, S = cc.CC, cc.S
_count, _open, _drawn, _config = cc._count, cc._open, cc._drawn, cc._config


def obs(key, **extra):
    return {"source": {"type": "obs", "key": key}, **extra}


def _row(field):
    return f"{S} [data-row='{field}']"


def _choose(page, field, key):
    """Choose an obs column for an input, as a user does: the type, then the column."""
    page.select_option(f"{_row(field)} select.axis-type-select", "obs")
    page.select_option(f"{_row(field)} select.axis-key-select", key)


def _undo_label(page):
    return page.get_attribute(f"{S} .ccnt-undo", "aria-label")


# ------------------------------------------------------------------ 1. the distribution and the thresholds

LINES = "[data-popover='binning'] .pbc-line"


def _wait_chart(page):
    until(page, "() => { const h = document.querySelector(\"[data-popover='binning'] .pbc-hist\"); return !!h && !h.classList.contains('is-empty') && h.querySelectorAll('.pbc-bar').length === 100; }")


def test_the_editor_draws_the_distribution_with_the_edges_and_lists_the_bins_with_their_cells(page, served):
    _open(page, served, {CC: _count(mode="histogram", x=obs("score", binning={"method": "equal_width", "bins": 20}))})
    _drawn(page, "histogram")
    grids = lambda: [c for c in page.calls if c.get("shape") == "grid" and not c.get("estimate_only")]
    asked = lambda: [c for c in page.calls if (c.get("want") or {}).get("histograms") and not c.get("estimate_only")]
    assert not asked(), "a closed editor asks for no distribution"
    before = len(grids())
    _open_bins(page)
    _wait_chart(page)
    assert len(asked()) == 1 and asked()[0]["shape"] == "grouping" and len(asked()[0]["partitionings"]) == 1, "one light request for the input alone"
    assert len(grids()) == before, "opening the editor does not compute the grid again"
    assert page.locator(LINES).count() == 19, "an edge between every two of 20 bins"
    rows = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='binning'] .ccnt-bin-list .cgrp-level\")].map((e) => e.querySelector('.cgrp-level__n').textContent)")
    assert len(rows) == 20 and sum(int(n.replace(",", "")) for n in rows) == int(cc.DATA.obs["score"].notna().sum())
    assert page.locator("[data-popover='binning'] .ccnt-bin-list input, [data-popover='binning'] .ccnt-bin-list button").count() == 0, "the list is read-only"


def test_a_manual_threshold_moves_by_the_keyboard_as_one_undo_step_and_the_plot_redraws(page, served):
    _open(page, served, {CC: _count(mode="histogram", x=obs("score", binning={"method": "manual", "thresholds": [3, 5, 7]}))})
    _drawn(page, "histogram")
    _open_bins(page)
    _wait_chart(page)
    assert page.locator(f"{LINES}[role=slider]").count() == 3
    page.focus(f"{LINES}[role=slider] >> nth=0")
    page.keyboard.press("ArrowRight")
    _drawn(page, "histogram", "c.x.binning.thresholds[0] > 3 && c.x.binning.thresholds[0] < 3.5 && c.x.binning.thresholds.length === 3")
    assert _undo_label(page) == "Undo: move threshold 1 of score"
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "histogram", "JSON.stringify(c.x.binning.thresholds) === '[3,5,7]'")


# ------------------------------------------------------------------ 2. the zero bin of a new input

def test_a_zero_heavy_input_the_user_chooses_gets_the_zero_bin_once_as_one_undoable_step(page, served):
    _open(page, served, {CC: _count(mode="histogram", x=obs("score"))})
    _drawn(page, "histogram")
    _choose(page, "x", "depth")
    _drawn(page, "histogram", "c.x.source.key === 'depth' && c.x.binning && c.x.binning.zero_bin === true")
    assert _config(page)["x"]["binning"] == {"method": "equal_width", "zero_bin": True}
    assert _undo_label(page) == "Undo: zero as its own bin of depth"
    # one step: Undo takes the zero bin away and the column stays; it is not put back on by the redraw
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "histogram", "c.x.source.key === 'depth' && !c.x.binning")
    waits.expect_stays(lambda: "binning" not in _config(page)["x"], "an undone zero bin is not decided again", page=page)
    assert _undo_label(page) != "Undo: zero as its own bin of depth"


def test_unticking_the_zero_bin_and_reloading_keeps_it_off(page, served):
    _open(page, served, {CC: _count(mode="histogram", x=obs("score"))})
    _drawn(page, "histogram")
    _choose(page, "x", "depth")
    _drawn(page, "histogram", "c.x.binning && c.x.binning.zero_bin === true")
    page.click(f"{_row('x')} .ccnt-bins")
    page.wait_for_selector("[data-popover='binning'] .pbc-zero")
    page.uncheck("[data-popover='binning'] .pbc-zero")
    _drawn(page, "histogram", "!c.x.binning")
    page.keyboard.press("Escape")
    link = _captured_url(page, served)
    page.goto("about:blank")
    page.goto(link)
    page.wait_for_selector(f"{S} .ccnt-panel[data-state]", timeout=30000)
    _drawn(page, "histogram", "c.x.source.key === 'depth'")
    waits.expect_stays(lambda: "binning" not in _config(page)["x"], "a reload does not decide the zero bin", page=page)


def test_a_link_with_the_same_input_and_no_binning_opens_with_no_zero_bin_and_a_signed_input_offers_none(page, served):
    _open(page, served, {CC: _count(mode="histogram", x=obs("depth"))})
    _drawn(page, "histogram", "c.x.source.key === 'depth'")
    waits.expect_stays(lambda: "binning" not in _config(page)["x"], "a link's input is the link's", page=page)
    _choose(page, "x", "signed")
    _drawn(page, "histogram", "c.x.source.key === 'signed'")
    page.click(f"{_row('x')} .ccnt-bins")
    page.wait_for_selector("[data-popover='binning'] .pbc")
    assert page.locator("[data-popover='binning'] .pbc-zero").count() == 0, "a negative value: no zero bin to offer"
    assert "binning" not in _config(page)["x"]


# ------------------------------------------------------------------ 3. values outside a range

def _open_bins(page, field="x"):
    page.click(f"{_row(field)} .ccnt-bins")
    page.wait_for_selector("[data-popover='binning'] .pbc")


def _type_range(page, lo):
    """What a user does: type the low side and tab away (no Enter)."""
    page.fill("[data-popover='binning'] .pbc-range-lo", lo)
    page.press("[data-popover='binning'] .pbc-range-lo", "Tab")


def _first_hover(page):
    return page.evaluate("(s) => { const t = document.querySelector(s + ' .ccnt-plot').data.find((d) => d.meta !== 'az-legend'); return Array.from(t.hovertext)[0]; }", S)


def _sentence(page):
    return page.evaluate("() => { const e = document.querySelector(\"[data-popover='binning'] .pbc-outside-help\"); return e ? e.textContent : null; }")


def test_a_range_typed_keeps_the_cells_outside_it_and_left_out_takes_the_choice_away(page, served):
    below = int((cc.DATA.obs["score"] < 3.0).sum())
    _open(page, served, {CC: _count(mode="histogram", x=obs("score"))})
    _drawn(page, "histogram")
    _open_bins(page)
    _wait_chart(page)
    assert page.locator("[data-popover='binning'] .pbc-outside").count() == 0, "no range, nothing outside it"
    _type_range(page, "3")
    _drawn(page, "histogram", "c.x.binning && c.x.binning.outside === 'clamp'")
    assert _config(page)["x"]["binning"] == {"method": "equal_width", "range": [3, None], "outside": "clamp"}
    assert page.is_checked("[data-popover='binning'] .pbc-outside-clamp")
    until(page, "() => /cells are outside the range: they are in the first and last bin/.test(document.querySelector(\"[data-popover='binning'] .pbc-outside-help\").textContent)")
    assert f"{below:,} cells are outside the range" in _sentence(page)
    assert _first_hover(page).startswith("score &lt;"), "the end bin is open: it holds the cells below the range"
    page.click("[data-popover='binning'] .pbc-outside-exclude")
    _drawn(page, "histogram", "c.x.binning && !('outside' in c.x.binning) && c.x.binning.range")
    assert _config(page)["x"]["binning"] == {"method": "equal_width", "range": [3, None]}
    until(page, "(s) => { const t = document.querySelector(s + ' .ccnt-plot').data.find((d) => d.meta !== 'az-legend'); return Array.from(t.hovertext)[0].startsWith('score 3'); }", S)
    until(page, "() => /cells are outside the range and are left out of this plot/.test(document.querySelector(\"[data-popover='binning'] .pbc-outside-help\").textContent)")
    # the strip names the input whose range leaves cells out
    until(page, "(s) => (document.querySelector(s + ' .plot-status').dataset.summary || '').includes('outside the range of score')", S)


def test_a_stored_ranged_plot_with_no_choice_opens_with_left_out_selected(page, served):
    above = int((cc.DATA.obs["score"] > 7.0).sum()) + int((cc.DATA.obs["score"] < 3.0).sum())
    _open(page, served, {CC: _count(mode="histogram", x=obs("score", binning={"method": "equal_width", "range": [3, 7]}))})
    _drawn(page, "histogram")
    _open_bins(page)
    assert page.is_checked("[data-popover='binning'] .pbc-outside-exclude")
    until(page, "() => /left out of this plot/.test(document.querySelector(\"[data-popover='binning'] .pbc-outside-help\").textContent)")
    assert f"{above:,} cells are outside the range" in _sentence(page)
    waits.expect_stays(lambda: "outside" not in _config(page)["x"]["binning"], "opening the editor stores nothing", page=page)


def test_a_range_typed_while_the_distribution_arrives_is_entered_when_the_user_tabs_away(page, served):
    """The editor is drawn again when its distribution arrives. Text typed into Range before that, with the field still focused, must
    not be lost: the field that replaces it holds the draft and enters it on the same Tab. The reply is held until the low side is
    typed, then released, so the race is not left to timing."""
    held = []

    def hold(route):
        body = json.loads(route.request.post_data or "{}")
        if (body.get("want") or {}).get("histograms") and not body.get("estimate_only"):
            held.append(route)
            page.evaluate("() => { window.__heldHistograms = (window.__heldHistograms || 0) + 1; }")
        else:
            route.continue_()

    _open(page, served, {CC: _count(mode="histogram", x=obs("score"))})
    _drawn(page, "histogram")
    page.route("**/data/cell_groups*", hold)
    _open_bins(page)
    page.wait_for_function("() => window.__heldHistograms === 1")      # the editor is drawn without a chart, its distribution on hold
    page.fill("[data-popover='binning'] .pbc-range-lo", "3")
    held.pop().continue_()               # the distribution arrives, the editor is drawn again, around the typed text
    _wait_chart(page)
    assert page.input_value("[data-popover='binning'] .pbc-range-lo") == "3", "the draft is kept"
    assert page.evaluate("() => document.activeElement.classList.contains('pbc-range-lo')"), "and the field has the focus"
    assert "binning" not in _config(page)["x"], "nothing is entered yet"
    page.keyboard.press("Tab")
    _drawn(page, "histogram", "c.x.binning && c.x.binning.outside === 'clamp'")
    assert _config(page)["x"]["binning"] == {"method": "equal_width", "range": [3, None], "outside": "clamp"}


# ------------------------------------------------------------------ 4. the bin for what is at or below 0 under log-spaced bins

def test_log_spaced_bins_of_a_signed_column_get_the_bin_at_or_below_0_in_one_step_and_the_gap_goes(page, served):
    from annzarro.tests.browser.method_menu import pick_method
    summary = "(s) => document.querySelector(s + ' .plot-status').dataset.summary || ''"
    _open(page, served, {CC: _count(mode="histogram", x=obs("signed"))})
    _drawn(page, "histogram")
    _open_bins(page)
    _wait_chart(page)
    assert page.locator("[data-popover='binning'] .pbc-zero").count() == 0, "a negative value: no zero bin under equal width"
    pick_method(page.locator("[data-popover='binning'] .pbc-method"), "log")
    _drawn(page, "histogram", "c.x.binning && c.x.binning.method === 'log' && c.x.binning.zero_bin === true")
    assert _undo_label(page) == "Undo: log-spaced bins of signed, with a bin for values at or below 0"
    assert page.is_checked("[data-popover='binning'] .pbc-zero")
    assert "At or below 0 as its own bin" in page.inner_text("[data-popover='binning'] .pbc-zero-field")
    until(page, "(s) => { const t = document.querySelector(s + ' .ccnt-plot').data.find((d) => d.meta !== 'az-legend'); return Array.from(t.hovertext)[0].startsWith('signed ≤ 0'); }", S)
    until(page, "(s) => !(document.querySelector(s + ' .plot-status').dataset.summary || '').includes('at or below 0')", S)
    # unticking: the cells have no bin again, and the strip and the note say so
    page.uncheck("[data-popover='binning'] .pbc-zero")
    _drawn(page, "histogram", "c.x.binning && c.x.binning.method === 'log' && !c.x.binning.zero_bin")
    until(page, "(s) => (document.querySelector(s + ' .plot-status').dataset.summary || '').includes('at or below 0, with no log-spaced bin of signed')", S)
    until(page, "() => /cells at or below 0 have no bin\\. Turn on At or below 0 as its own bin/.test(document.querySelector(\"[data-popover='binning'] .pbc-notes\").textContent)")


# ------------------------------------------------------------------ 5. a grouping of one binned input

def test_make_a_grouping_of_these_bins_opens_a_grouping_beside_the_plot_and_use_it_switches_the_input(page, served):
    binning = {"method": "equal_width", "bins": 4}
    _open(page, served, {CC: _count(mode="histogram", x=obs("score", binning=binning))})
    _drawn(page, "histogram")
    before = _config(page)["x"]
    hover = page.evaluate("(s) => Array.from(document.querySelector(s + ' .ccnt-plot').data.find((d) => d.meta !== 'az-legend').hovertext).map((t) => t.split('<br>'))", S)
    names = [h[0].replace("&lt;", "<").replace("&gt;", ">") for h in hover]
    cells = [h[1] for h in hover]
    assert len(names) == 4
    _open_bins(page)
    _wait_chart(page)
    page.click("[data-popover='binning'] .ccnt-bins-grouping")
    until(page, "() => window.PanelManager.getPanelsByType('cell-grouping').length === 1")
    gid = page.evaluate("() => window.PanelManager.getPanelsByType('cell-grouping')[0].getId()")
    edit = f".tile[data-tile-id='{gid}'] .az-card[data-index='0'] .az-card__edit"
    page.wait_for_selector(edit)
    page.click(edit)
    until(page, "() => document.querySelectorAll(\"[data-popover='binning'] .cgrp-level__label\").length === 4")
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getRecipe().partitionings[0].binning", gid) == {"method": "equal_width", "bins": 4, "edges_from": "shown"}
    grouping_names = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='binning'] .cgrp-level__label\")].map((e) => e.textContent)")
    assert grouping_names[1:3] == names[1:3], "the inner bins carry the names the plot's bins have"
    assert grouping_names[0].startswith("score <") and grouping_names[3].startswith("score ≥"), "the end bins are open, as a grouping's are"
    # the counts come with the grouping's reply, after its levels
    counts = until(page, "() => { const n = [...document.querySelectorAll(\"[data-popover='binning'] .cgrp-level__n\")].map((e) => e.textContent); return n.length && n.every(Boolean) && n; }")
    assert [f"Cells: {c}" for c in counts] == cells, "and hold the plot's cells"
    page.keyboard.press("Escape")
    assert _config(page)["x"] == before, "the plot stays as it is"
    page.click(f"{S} .ccnt-switch-note__use")
    _drawn(page, "bar", f"c.x.source.type === 'cell-group' && c.x.source.key === '{gid}'")        # a histogram of groups is a bar chart
    assert _undo_label(page) == "Undo: use grouping score bins for X"
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "histogram", "c.x.source.key === 'score'")


# ------------------------------------------------------------------ 4. the tick labels under the distribution

TICKS_BOXES = """() => [...document.querySelectorAll("[data-popover='binning'] .pbc-tick")]
    .filter((t) => !t.hidden).map((t) => { const r = t.getBoundingClientRect(); return [r.left, r.right, t.textContent]; })"""


def test_the_tick_labels_under_the_distribution_never_overlap(page, served):
    for bins in (12, 50):
        _open(page, served, {CC: _count(mode="histogram", x=obs("score", binning={"method": "equal_width", "bins": bins}))})
        _drawn(page, "histogram")
        _open_bins(page)
        _wait_chart(page)
        page.set_viewport_size({"width": 1000, "height": 1000})
        boxes = page.evaluate(TICKS_BOXES)
        for (_, right, _a), (left, _r, _b) in zip(boxes, boxes[1:]):
            assert right <= left, (bins, boxes)
        if bins == 12:
            assert len(boxes) >= 3, boxes
            folder = os.environ.get("ANNZARRO_SHOTS")
            if folder:
                os.makedirs(folder, exist_ok=True)
                page.locator("[data-popover='binning']").screenshot(path=os.path.join(folder, "bins-ticks.png"))
