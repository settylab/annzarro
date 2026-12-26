"""G-SRC3 (aggregation-unify-080.md 16/17): the Venn / UpSet condition editor picks like a Count Plot row. Its first select is
obs, obsm, obsp and layer; a signature or gene table is picked under layer (a number per cell); a grouping is no number, so
none is listed and the obs list has no "Groupings" shortcut ("in a group" is its own set kind).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

served = cc.served
page = cc.page
CC, GA, SIG, S = cc.CC, cc.GA, cc.SIG, cc.S
DRAFT = "[data-popover='set-definition']"
SIGNATURE = {"id": SIG, "title": "B score", "genes": [gstore.gene(i) for i in range(12)]}
GROUPING = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [cc.CONDITION]}


def _condition(page, served, sets=()):
    cc._open(page, served, {CC: cc._count(mode="venn", **({"sets": list(sets)} if sets else {})), GA: GROUPING, SIG: SIGNATURE}, open_ids=(CC, GA))
    until(page, "(s) => document.querySelector(s + ' .ccnt-sets') && !document.querySelector(s + ' .ccnt-sets').hidden", S)
    page.click(f"{S} .ccnt-sets__add")
    page.click(f".cgrp-add-menu [data-entry='condition']")
    page.wait_for_selector(f"{DRAFT} .axis-type-select option[value='layer']", state="attached")


def test_the_condition_first_select_has_no_gene_score_or_cell_grouping_and_the_obs_list_no_groupings(page, served):
    _condition(page, served)
    types = page.eval_on_selector_all(f"{DRAFT} .axis-type-select option", "els => els.map(e => e.textContent)")
    assert "Gene score" not in types and "Cell Grouping" not in types and [t for t in types if t != "—"] == ["obs", "obsm", "obsp", "layer"], types
    page.select_option(f"{DRAFT} .axis-type-select", "obs")
    assert page.locator(f"{DRAFT} .axis-key-select optgroup").count() == 0
    assert page.locator(f"{DRAFT} .axis-key-select option:has-text('Grouping 1')").count() == 0


def test_a_signature_is_a_condition_under_layer_and_a_grouping_is_not_listed(page, served):
    _condition(page, served)
    page.select_option(f"{DRAFT} .axis-type-select", "layer")
    until(page, "(d) => document.querySelector(d + ' .axis-column-select').querySelectorAll('optgroup').length > 1", DRAFT)
    heads = page.eval_on_selector_all(f"{DRAFT} .axis-column-select optgroup", "els => els.map(g => g.label)")
    assert "Gene signatures" in heads and "Cell groupings" not in heads, heads
    value = page.evaluate("""(d) => [...document.querySelectorAll(d + ' .axis-column-select option')].find(o => o.textContent === 'B score').value""", DRAFT)
    page.select_option(f"{DRAFT} .axis-column-select", value)
    page.wait_for_selector(f"{DRAFT} .axis-agg-btn")
    page.select_option(f"{DRAFT} select[data-field='op']", ">")
    page.fill(f"{DRAFT} input[data-field='value']", "0")
    page.press(f"{DRAFT} input[data-field='value']", "Enter")
    until(page, f"() => (window.PanelManager.getPanel('{CC}').getConfig().sets || []).length === 1")
    source = cc._config(page)["sets"][0]["source"]
    assert source["type"] == "gene-score" and source["key"] == SIG and source["column"] == "zscore_mean", source


LEVELS = {"source": {"type": "obs", "key": "cell_type"}, "member": {"levels": ["c:T cell", "c:NK cell"]}}


def _count_of(page, index=0):
    title = page.evaluate("(a) => document.querySelector(a[0] + ' .ccnt-set[data-set-index=\"' + a[1] + '\"] .ccnt-set__count').title", [S, index])
    return int(title.split()[0].replace(",", ""))


def test_a_layer_condition_can_search_every_gene_and_counts_that_genes_cells(page, served):
    """Operator, 0.9.5: a set conditioned on a layer could only use the focused gene. Its condition now has the header's gene search
    (the focused gene stays the first entry of the list); a gene that is not focused is found by name and the set counts its cells."""
    focused, other = gstore.gene(3), gstore.gene(17)
    _condition(page, served, [LEVELS])
    page.evaluate("async (g) => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedGene(g); }", focused)
    page.select_option(f"{DRAFT} .axis-type-select", "layer")
    until(page, "(d) => document.querySelector(d + ' .axis-column-select').options.length > 1", DRAFT)
    first = page.evaluate("(d) => document.querySelector(d + ' .axis-column-select option').textContent", DRAFT)
    assert focused in first, first                                      # the focused gene stays first
    page.wait_for_selector(f"{DRAFT} input[data-field='item-search']", state="visible")
    page.fill(f"{DRAFT} input[data-field='item-search']", "GENE01")
    # typing narrows the list: GENE010 to GENE019 (the first list, shown on focus, holds every gene)
    until(page, "(d) => [...document.querySelectorAll(d + ' .name-picker-option')].length === 10", DRAFT)
    names = page.eval_on_selector_all(f"{DRAFT} .name-picker-option", "els => els.map(e => e.textContent)")
    assert names == [gstore.gene(i) for i in range(10, 20)], names
    # the list is shown in full inside the pop-over, not cut by it (its rows are inside the pop-over's body)
    box = page.evaluate("""(d) => { const b = document.querySelector(d + ' .name-picker-list').getBoundingClientRect();
        const body = document.querySelector(d + ' .az-popover-body').getBoundingClientRect();
        return { listHeight: b.height, scrollable: document.querySelector(d + ' .name-picker-list').scrollHeight, inside: b.bottom <= body.bottom + 1 && b.top >= body.top - 1 }; }""", DRAFT)
    assert box["inside"] and box["listHeight"] >= min(box["scrollable"], 150), box
    page.fill(f"{DRAFT} input[data-field='item-search']", other)
    until(page, "(d) => document.querySelectorAll(d + ' .name-picker-option').length === 1", DRAFT)
    page.click(f"{DRAFT} .name-picker-option:has-text('{other}')")
    until(page, "([d, g]) => document.querySelector(d + ' .axis-column-select').value === g", [DRAFT, other])
    page.select_option(f"{DRAFT} select[data-field='op']", ">")
    page.fill(f"{DRAFT} input[data-field='value']", "0")
    page.press(f"{DRAFT} input[data-field='value']", "Enter")
    until(page, f"() => (window.PanelManager.getPanel('{CC}').getConfig().sets || []).length === 2")
    source = cc._config(page)["sets"][1]["source"]
    assert source["type"] == "layer" and source["column"] == other, source
    want = int((cc.DATA.layer("X")[:, cc.DATA.var_names.index(other)].astype("float64") > 0).sum())
    assert 0 < want < cc.N, want
    until(page, "([s]) => !!document.querySelector(s + ' .ccnt-set[data-set-index=\"1\"] .ccnt-set__count').title", [S])
    assert _count_of(page, 1) == want
    other_focused = int((cc.DATA.layer("X")[:, cc.DATA.var_names.index(focused)].astype("float64") > 0).sum())
    assert other_focused != want, "the fixture tells the two genes apart"


def test_changing_the_source_of_a_condition_set_commits_at_once_as_one_undo_step(page, served):
    """Sets review, polish 3: the number was the only thing that committed; a new column (or a gene from the search) was lost until
    the number was touched. The pick is stored and the set redrawn at once, as one step."""
    cond = {"source": {"type": "obs", "key": "pseudotime"}, "member": {"op": ">", "value": 0.5}}
    _condition(page, served, [LEVELS, cond])
    page.click(f"{S} .ccnt-set[data-set-index='1'] .ccnt-set__letter")
    page.wait_for_selector(f"{DRAFT} .axis-key-select")
    steps = page.evaluate(f"() => window.PanelManager.getPanel('{CC}')._debugState().undo")
    page.select_option(f"{DRAFT} .axis-key-select", "score")
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().sets[1].source.key === 'score'")
    assert cc._config(page)["sets"][1]["member"] == {"op": ">", "value": 0.5}
    assert page.evaluate(f"() => window.PanelManager.getPanel('{CC}')._debugState().undo") == steps + 1
    # a gene found by the search, read on a layer: also stored at once
    if not page.query_selector(f"{DRAFT} .axis-type-select"):      # the pop-over stays open on the set it edits
        page.click(f"{S} .ccnt-set[data-set-index='1'] .ccnt-set__letter")
    page.wait_for_selector(f"{DRAFT} .axis-type-select")
    page.select_option(f"{DRAFT} .axis-type-select", "layer")
    until(page, "(d) => document.querySelector(d + ' .axis-column-select').options.length > 1", DRAFT)
    page.fill(f"{DRAFT} input[data-field='item-search']", gstore.gene(17))
    until(page, "(d) => document.querySelectorAll(d + ' .name-picker-option').length === 1", DRAFT)
    page.click(f"{DRAFT} .name-picker-option")
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().sets[1].source.column === '{gstore.gene(17)}'")


def test_what_is_typed_in_the_gene_search_stays_when_the_drawing_before_it_lands(page, served):
    """The rows are drawn again when the plot is there, and with them the open definition: the search keeps its text, its list and the focus."""
    held, seen, slow = [], [], {"on": False}

    def route(r):
        asked = f"{r.request.url} {r.request.post_data or ''}"
        if slow["on"]:
            seen.append(asked)
        if slow["on"] and "score" in asked:      # the values of the new column, which the drawing waits for
            held.append(r)
        else:
            r.continue_()
    page.route("**/api/v1/data/**", route)
    _condition(page, served, [LEVELS, {"source": {"type": "obs", "key": "pseudotime"}, "member": {"op": ">", "value": 0.5}}])
    until(page, "([s]) => !!document.querySelector(s + ' .ccnt-set[data-set-index=\"1\"] .ccnt-set__count').title", [S])
    page.click(f"{S} .ccnt-set[data-set-index='1'] .ccnt-set__letter")
    page.wait_for_selector(f"{DRAFT} .axis-key-select")
    slow["on"] = True
    page.select_option(f"{DRAFT} .axis-key-select", "score")
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().sets[1].source.key === 'score'")
    page.wait_for_selector(f"{DRAFT} .axis-type-select")
    page.select_option(f"{DRAFT} .axis-type-select", "layer")
    search = f"{DRAFT} input[data-field='item-search']"
    page.fill(search, gstore.gene(17))
    one = "(d) => document.querySelectorAll(d + ' .name-picker-option').length === 1"
    until(page, one, DRAFT)
    page.evaluate("(q) => { document.querySelector(q).__before = true; }", search)
    assert held, f"the drawing of the new source is still on its way: {seen}"
    slow["on"] = False
    for r in held:
        r.continue_()
    until(page, "(q) => { const e = document.querySelector(q); return !!e && !e.__before; }", search)
    until(page, one, DRAFT)
    assert page.input_value(search) == gstore.gene(17)
    assert page.evaluate("(q) => document.activeElement === document.querySelector(q)", search)


def _draw_held_while(page, served, typed):
    """Open set B (`pseudotime > 0.5`), change its column, and hold the drawing that follows while `typed()` types in the pop-over.
    Ends when the drawing is done: its count stands in the row of the set."""
    cond = {"source": {"type": "obs", "key": "pseudotime"}, "member": {"op": ">", "value": 0.5}}
    cc._open(page, served, {CC: cc._count(mode="venn", sets=[LEVELS, cond]), GA: GROUPING, SIG: SIGNATURE}, open_ids=(CC, GA))
    count = f"{S} .ccnt-set[data-set-index='1'] .ccnt-set__count"
    until(page, "(c) => !!(document.querySelector(c) || {}).title", count)
    page.click(f"{S} .ccnt-set[data-set-index='1'] .ccnt-set__letter")
    page.wait_for_selector(f"{DRAFT} .axis-key-select")
    held, holding = [], [True]
    page.route("**/data/cell_groups*", lambda route: held.append(route) if holding[0] else route.continue_())
    with page.expect_request("**/data/cell_groups*"):                   # sent a moment after the change
        page.select_option(f"{DRAFT} .axis-key-select", "score")
    until(page, "(c) => !document.querySelector(c).title", count)       # the row waits for the size of the new set
    typed()
    assert held, "the drawing waits for its counts"
    holding[0] = False
    for route in held:
        route.continue_()
    until(page, "(c) => !!document.querySelector(c).title", count)


def _field(page, field):
    return page.evaluate("""([d, f]) => { const e = document.querySelector(`${d} input[data-field='${f}']`);
        return { text: e.value, focused: document.activeElement === e, caret: e.selectionStart }; }""", [DRAFT, field])


def test_a_gene_being_typed_is_kept_when_a_drawing_ends(page, served):
    """The end of a drawing builds the open pop-over again: the search field came back empty, without the focus, and the gene was never listed."""
    def typed():
        page.select_option(f"{DRAFT} .axis-type-select", "layer")
        page.locator(f"{DRAFT} input[data-field='item-search']").press_sequentially("GENE01")
    _draw_held_while(page, served, typed)
    assert _field(page, "item-search") == {"text": "GENE01", "focused": True, "caret": 6}
    until(page, "(d) => document.querySelectorAll(d + ' .name-picker-option').length === 10", DRAFT)
    page.keyboard.type("7")
    until(page, "(d) => document.querySelectorAll(d + ' .name-picker-option').length === 1", DRAFT)
    page.click(f"{DRAFT} .name-picker-option")
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().sets[1].source.column === '{gstore.gene(17)}'")


def test_a_number_being_typed_is_kept_and_not_stored_when_a_drawing_ends(page, served):
    """The same for the number of the condition: half of it was stored, as a step of its own, when the drawing ended."""
    def typed():
        number = page.locator(f"{DRAFT} input[data-field='value']")
        number.select_text()
        number.press_sequentially("0.7")
    _draw_held_while(page, served, typed)
    assert cc._config(page)["sets"][1]["member"] == {"op": ">", "value": 0.5}, "an unfinished number is not stored"
    assert _field(page, "value") == {"text": "0.7", "focused": True, "caret": 3}
    page.keyboard.type("5")
    page.keyboard.press("Enter")
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().sets[1].member.value === 0.75")
