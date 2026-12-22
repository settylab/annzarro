"""The polish of the sets interface (design-sets-order-ux.md 4), each item first as a repro in a real browser.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import csv
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: F401,E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_cell_count_panel import (  # noqa: E402,F401  (fixtures: served, page)
    CC, S, served, page, _count, _open, _config,
)
from annzarro.tests.browser.test_count_sets import (  # noqa: E402
    LEVELS_SET, COND_SET, BOOL_SET, _drawn, _undo_steps, _grouping,
)
from annzarro.tests.browser.test_cell_count_panel import GA  # noqa: E402
from annzarro.tests.browser.test_count_sets_order import DEPTH_SET, FOUR, LIST, _open_upset  # noqa: E402
from annzarro.tests.browser.test_count_sets_rows import _grid_requests  # noqa: E402

DRAFT = "[data-popover='set-definition']"
ONE_LEVEL = {"source": {"type": "obs", "key": "cell_type"}, "member": {"levels": ["c:T cell"]}}


def _sets(page):
    return _config(page)["sets"]


# ------------------------------------------------------------------ 7. an untouched draft stays behind

def test_closing_the_definition_of_a_draft_with_nothing_chosen_discards_the_draft(page, served):
    _open_upset(page, served, sets=[LEVELS_SET, COND_SET])
    page.click(f"{S} .ccnt-sets__add")
    page.click(".cgrp-add-menu [data-entry='condition']")
    page.wait_for_selector(DRAFT)
    assert page.locator(f"{LIST} .ccnt-set--draft").count() == 1
    page.keyboard.press("Escape")
    until(page, "([s]) => !document.querySelector(s + ' .ccnt-set--draft')", [S])
    assert len(_sets(page)) == 2

    # also for Levels of a column, and a click elsewhere
    page.click(f"{S} .ccnt-sets__add")
    page.click(".cgrp-add-menu [data-entry='levels']")
    page.wait_for_selector(DRAFT)
    page.click(f"{S} .ccnt-mode")
    until(page, "([s]) => !document.querySelector(s + ' .ccnt-set--draft')", [S])


# ------------------------------------------------------------------ 8. unticking the last level

def test_unticking_the_last_level_ticks_it_again_and_says_a_set_needs_one(page, served):
    _open_upset(page, served, sets=[ONE_LEVEL, COND_SET])
    steps = _undo_steps(page)
    page.click(f"{LIST} .ccnt-set:nth-child(1) .ccnt-set__letter")
    page.wait_for_selector(DRAFT)
    box = f"{DRAFT} .ccnt-set__levels input[value='c:T cell']"
    assert page.is_checked(box)
    page.click(box)
    page.wait_for_selector(f"{DRAFT} .ccnt-set__problem:not([hidden])")
    assert page.inner_text(f"{DRAFT} .ccnt-set__problem") == "A set needs at least one level."
    assert page.is_checked(box), "the box is ticked again"
    assert _sets(page)[0] == ONE_LEVEL or _sets(page)[0]["member"] == ONE_LEVEL["member"]
    assert _undo_steps(page) == steps


# ------------------------------------------------------------------ the UpSet controls block

def test_the_upset_controls_are_one_compact_row_like_the_other_count_plot_rows(page, served):
    _open_upset(page, served)
    boxes = page.evaluate("""(s) => [...document.querySelectorAll(s + ' .ccnt-sets__upset > *')].filter(e => !e.hidden && e.offsetParent).map(e => {
        const b = e.getBoundingClientRect(); return [e.tagName, Math.round(b.top), Math.round(b.height), Math.round(b.width)]; })""", S)
    tops = {b[1] // 8 for b in boxes}
    assert len(tops) <= 2, f"the line wraps no more than once at this width: {boxes}"
    widest = max(b[3] for b in boxes)
    assert widest < 400, f"no control runs across the panel: {boxes}"


# ------------------------------------------------------------------ 6, 2. the second line of a row and the definition

def test_the_source_line_is_there_only_for_a_named_set_or_another_panels_source_and_opens_the_definition(page, served):
    named = {**COND_SET, "name": "late cells"}
    _open_upset(page, served, sets=[LEVELS_SET, named, BOOL_SET])
    lines = page.evaluate("(s) => [...document.querySelectorAll(s + ' .ccnt-set')].map(e => { const l = e.querySelector('.ccnt-set__source'); return l ? l.textContent : null; })", S)
    assert lines == [None, "obs pseudotime", None], lines
    page.click(f"{LIST} .ccnt-set:nth-child(2) .ccnt-set__source-link")
    page.wait_for_selector(DRAFT)
    assert page.text_content(f"{DRAFT} summary").strip() == "Definition"
    # the tooltip of an unnamed set holds its source
    assert "obs cell_type" in page.get_attribute(f"{LIST} .ccnt-set:nth-child(1) .ccnt-set__name", "title")


def test_a_long_list_scrolls_inside_its_own_box(page, served):
    sets = [{"source": {"type": "obs", "key": "pseudotime"}, "member": {"op": ">", "value": i / 20}} for i in range(16)]
    _open_upset(page, served, sets=sets)
    box = page.evaluate("(s) => { const l = document.querySelector(s + ' .ccnt-sets__list'); return [l.clientHeight, l.scrollHeight, getComputedStyle(l).overflowY]; }", S)
    assert box[2] == "auto" and box[1] > box[0], box
    assert box[0] <= 0.45 * 1100 + 1


# ------------------------------------------------------------------ 4. Duplicate, 11. Reset color and the words

def _menu(page, place, op):
    page.click(f"{LIST} .ccnt-set:nth-child({place}) .ccnt-set__more")
    page.click(f"[data-popover='set-row'] [data-op='{op}']")


def test_duplicate_adds_a_copy_below_with_its_definition_open_in_one_step(page, served):
    _open_upset(page, served, sets=[LEVELS_SET, {**COND_SET, "name": "late"}])
    steps = _undo_steps(page)
    _menu(page, 2, "duplicate")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().sets.length === 3" % CC)
    sets = _sets(page)
    assert sets[2]["source"] == sets[1]["source"] and sets[2]["member"] == sets[1]["member"] and "name" not in sets[2]
    assert len({s["color"] for s in sets}) == 3, "the copy has a colour of its own"
    assert _undo_steps(page) == steps + 1
    page.wait_for_selector(DRAFT)
    assert page.locator(f"{LIST} .ccnt-set").count() == 3
    assert page.get_attribute(f"{S} .ccnt-undo", "aria-label") == "Undo: duplicate set late"
    _drawn(page, "upset")


def test_reset_color_returns_the_default_and_the_edit_label_reads_as_a_noun_phrase(page, served):
    _open_upset(page, served, sets=[LEVELS_SET, COND_SET, BOOL_SET])
    page.click(f"{LIST} .ccnt-set:nth-child(1) .ccnt-set__more")
    assert page.get_attribute("[data-popover='set-row'] [data-op='reset-color']", "aria-disabled") == "true", "a default colour has nothing to reset"
    page.keyboard.press("Escape")
    page.evaluate("""(s) => { const i = document.querySelector(s + ' .ccnt-set:nth-child(1) .ccnt-set__swatch'); i.value = '#123456'; i.dispatchEvent(new Event('change', { bubbles: true })); }""", S)
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().sets[0].color === '#123456'" % CC)
    _menu(page, 1, "reset-color")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().sets[0].color !== '#123456'" % CC)
    assert page.get_attribute(f"{S} .ccnt-undo", "aria-label") == "Undo: reset color cell_type is T cell, NK cell"
    colours = [s["color"].lower() for s in _sets(page)]
    assert len(set(colours)) == 3 and colours[0] == "#0072b2"
    # an edit of a set's definition is "edit set X"
    page.click(f"{LIST} .ccnt-set:nth-child(2) .ccnt-set__letter")
    page.wait_for_selector(DRAFT)
    page.select_option(f"{DRAFT} select[data-field='op']", ">=")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().sets[1].member.op === '>='" % CC)
    assert page.get_attribute(f"{S} .ccnt-undo", "aria-label") == "Undo: edit set pseudotime ≥ 0.5"


def test_the_rename_hint_says_empty_restores_the_generated_name(page, served):
    _open_upset(page, served, sets=[LEVELS_SET, COND_SET])
    assert "Empty restores the generated name." in page.get_attribute(f"{LIST} .ccnt-set:nth-child(1) .ccnt-set__name", "title")
    page.dblclick(f"{LIST} .ccnt-set:nth-child(1) .ccnt-set__name")
    page.fill(f"{LIST} input.ccnt-set__name", "Alpha")
    page.press(f"{LIST} input.ccnt-set__name", "Enter")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().sets[0].name === 'Alpha'" % CC)
    page.dblclick(f"{LIST} .ccnt-set:nth-child(1) .ccnt-set__name")
    page.fill(f"{LIST} input.ccnt-set__name", "")
    page.press(f"{LIST} input.ccnt-set__name", "Enter")
    until(page, "() => !window.PanelManager.getPanel('%s').getConfig().sets[0].name" % CC)


# ------------------------------------------------------------------ 5. the CSV of a Venn or UpSet

def _csv(page):
    with page.expect_download() as info:
        page.click(f"{S} .ccnt-toolbar .ccnt-options-btn")
        page.click("[data-popover='plot-options'] [data-section='export'] .ccnt-csv")
    return list(csv.reader(open(info.value.path(), encoding="utf-8", newline="")))


def test_the_csv_of_an_upset_is_one_row_for_each_region_with_a_column_for_each_set(page, served):
    from annzarro.tests.browser.test_count_sets import _regions
    _open_upset(page, served, sets=FOUR[:3], top=4)
    rows = _csv(page)
    assert rows[0] == ["cell_type is T cell, NK cell", "pseudotime > 0.5", "is_doublet", "Degree", "Cells", "Fraction", "Drawn"], rows[0]
    blank = rows.index([])
    regions = rows[1:blank]
    brute = _regions(FOUR[:3])
    got = {tuple(int(x) for x in r[:3]): int(r[4]) for r in regions}
    assert got == {tuple((code >> s) & 1 for s in range(3)): n for code, n in brute.items() if code and n}, "every region that holds a cell, once"
    assert [r[6] for r in regions] == ["1"] * 4 + ["0"] * (len(regions) - 4), "the four drawn come first, then the rest"
    counts = [int(r[4]) for r in regions[:4]]
    assert counts == sorted(counts, reverse=True)
    assert rows[blank + 1] == ["Set", "Cells", "Without a value"]
    assert rows[blank + 2][1:] == ["500", "0"] and rows[blank + 3][2] == "20"
    assert [r[0] for r in rows[-2:]] == ["In no set", "Cells shown"] and rows[-1][1] == "1200"


# ------------------------------------------------------------------ 9, 10. UpSet Labels, Log count axis, set sizes

def _bar_texts(page):
    return page.evaluate("(s) => Array.from(document.querySelector(s + ' .ccnt-plot').data.find(d => d.name === 'intersections').text).filter(Boolean)", S)


def test_an_upset_has_labels_and_a_log_count_axis_and_its_set_bars_carry_numbers(page, served):
    _open_upset(page, served)
    labels = f"{S} .ccnt-labels"
    assert page.is_visible(labels)
    assert page.eval_on_selector_all(f"{labels} option", "els => els.map(e => e.textContent)") == ["Count", "Percent", "None"]
    assert page.input_value(labels) == "count" and "labels" not in _config(page)
    requests = _grid_requests(page)
    page.select_option(labels, "percent")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().labels === 'percent'" % CC)
    _drawn(page, "upset")
    assert all(t.endswith("%") for t in _bar_texts(page))
    page.select_option(labels, "none")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().labels === 'none'" % CC)
    _drawn(page, "upset")
    assert _bar_texts(page) == []
    page.select_option(labels, "count")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().labels === undefined" % CC)
    # the log count axis
    assert page.is_visible(f"{S} .ccnt-log")
    page.click(f"{S} .ccnt-log")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().log === true" % CC)
    assert page.get_attribute(f"{S} .ccnt-log", "aria-pressed") == "true"
    _drawn(page, "upset")
    types = page.evaluate("(s) => { const l = document.querySelector(s + ' .ccnt-plot').layout; return [l.yaxis.type, l.xaxis2.type]; }", S)
    assert types == ["log", "log"]
    assert _grid_requests(page) == requests, "labels and the axis ask the server nothing"
    # the set-size bars carry their cells, their hover the share and the cells without a value
    texts = page.evaluate("""(s) => { const b = document.querySelector(s + ' .ccnt-plot').data.find(d => d.name === 'set sizes');
        return [Array.from(b.text), Array.from(b.hovertext)]; }""", S)
    assert texts[0] == ["500", "565", "63", "468"]
    assert any("20 without a value, counted as out" in h for h in texts[1]) and all("%" in h for h in texts[1])


# ------------------------------------------------------------------ 1. the letters of the list and of the plot

def test_the_letters_of_the_list_and_the_plot_agree_when_a_group_set_is_off(page, served):
    """Polish item 1: with a set turned off, the row once said C where the Venn said B."""
    group_set = {"source": {"type": "cell-group", "key": GA}, "member": {"group": ["bin:1"], "groupWas": ["pseudotime ≥ 0.5"]}}
    grouping = {**_grouping([0.5]), "groupOverrides": [{"name": "bin one", "key": ["bin:1"], "off": True}]}
    # the set that is off comes first, so every letter after it is one place off if the list counts by its index
    _open(page, served, {CC: _count(mode="venn", sets=[group_set, LEVELS_SET, COND_SET]), GA: grouping}, open_ids=(CC, GA))
    _drawn(page, "venn")
    until(page, "(s) => document.querySelector(s + ' .ccnt-set[data-set-index=\"0\"]').dataset.state === 'off'", S)
    rows = page.evaluate("(s) => [...document.querySelectorAll(s + ' .ccnt-set')].map(r => [r.dataset.state, r.querySelector('.ccnt-set__letter').textContent, r.querySelector('.ccnt-set__name').textContent])", S)
    drawn = [r for r in rows if r[0] != "off"]
    assert [r[1] for r in drawn] == ["A", "B"], rows
    assert rows[0][:2] == ["off", "\u2013"], "a set that is off has no letter (under Manual it keeps its place)"
    notes = page.evaluate("(s) => document.querySelector(s + ' .ccnt-plot').layout.annotations.map(a => a.text)", S)
    for _, letter, name in drawn:
        assert any(t.startswith(f"{letter} \u00b7 ") and name[:8] in t for t in notes), (letter, name, notes)


def test_a_click_on_another_sets_letter_closes_an_untouched_draft_and_opens_that_set(page, served):
    _open_upset(page, served, sets=[LEVELS_SET, COND_SET])
    page.click(f"{S} .ccnt-sets__add")
    page.click(".cgrp-add-menu [data-entry='condition']")
    page.wait_for_selector(DRAFT)
    page.click(f"{LIST} .ccnt-set:nth-child(2) .ccnt-set__letter")
    until(page, "([s]) => !document.querySelector(s + ' .ccnt-set--draft')", [S])
    page.wait_for_selector(f"{DRAFT} .axis-key-select")
    assert page.locator(f"{LIST} .ccnt-set__letter.az-popover-anchor-open").count() == 1
    assert page.evaluate("(s) => document.querySelector(s + ' .ccnt-set__letter.az-popover-anchor-open').closest('.ccnt-set').dataset.setIndex", S) == "1"
