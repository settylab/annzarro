"""A Venn or UpSet condition on a layer follows the focused gene until it is locked, as a plot's axis does (0.9.4).

A condition stored with `follows: true` (what "Focused gene X" writes) takes the new gene when the focus moves, with no undo step
of its own; locked, it keeps its gene; a set saved before this (neither key) keeps the gene it holds.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: F401,E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.core import grouping_store as gstore  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_cell_count_panel import (  # noqa: E402,F401  (fixtures: served, page)
    CC, S, DATA, served, page, _count, _open, _config, _focus_gene,
)
from annzarro.tests.browser.test_count_sets import LEVELS_SET, _drawn, _undo_steps  # noqa: E402

POP = "[data-popover='set-definition']"
G3, G7, G10 = gstore.gene(3), gstore.gene(7), gstore.gene(10)


def _values(gene):
    return np.asarray(DATA.layer("X")[:, DATA.var_names.index(gene)], dtype=np.float64)


THRESHOLD = float(np.median(np.concatenate([_values(G3), _values(G7), _values(G10)])))


def _above(gene):
    """The brute force of "gene > THRESHOLD": the cells above it (a cell without a value is out)."""
    v = _values(gene)
    return int(np.sum(np.isfinite(v) & (v > THRESHOLD)))


def _condition(gene, **keys):
    return {"source": {"type": "layer", "key": "X", "column": gene}, "member": {"op": ">", "value": THRESHOLD}, **keys}


def _count_of_first(page):
    return page.evaluate("(s) => Number(document.querySelector(s + ' .ccnt-set__count').textContent.replace(/,/g, ''))", S)


def _first_set(page):
    return _config(page)["sets"][0]


def _open_with(page, served, first):
    _open(page, served, {CC: _count(mode="venn", sets=[first, LEVELS_SET])})
    _drawn(page, "venn")


def test_the_genes_differ_so_the_counts_can_tell_them_apart():
    assert len({_above(G3), _above(G7), _above(G10)}) == 3


def test_a_following_condition_takes_the_new_focused_gene_and_redraws_until_it_is_locked(page, served):
    _open_with(page, served, _condition(G3, follows=True))
    _focus_gene(page, G3)
    until(page, f"() => document.querySelector('{S} .ccnt-set__count').textContent !== ''")
    assert _count_of_first(page) == _above(G3)
    steps = _undo_steps(page)

    # the focus moves: the set reads the new gene, the plot redraws, and there is no step of its own
    _focus_gene(page, G7)
    _drawn(page, "venn", f"c.sets[0].source.column === '{G7}'")
    until(page, f"(want) => Number(document.querySelector('{S} .ccnt-set__count').textContent.replace(/,/g, '')) === want", _above(G7))
    assert _count_of_first(page) == _above(G7)
    assert _undo_steps(page) == steps
    assert _first_set(page).get("follows") is True and "locked" not in _first_set(page)
    row = page.inner_text(f"{S} .ccnt-set[data-set-index='0'] .ccnt-set__name")
    assert row.startswith(f"Focused gene ({G7})"), row
    assert page.get_attribute(f"{S} .ccnt-set[data-set-index='0']", "data-source") == f"layer X: Focused gene ({G7})"

    # locked from the set's own pop-over, it stays
    page.click(f"{S} .ccnt-set[data-set-index='0'] .ccnt-set__letter")
    page.click(f"{POP} .axis-lock-btn")
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().sets[0].locked === true")
    assert "follows" not in _first_set(page) and _first_set(page)["source"]["column"] == G7
    _focus_gene(page, G10)
    waits.expect_stays(lambda: _first_set(page)["source"]["column"] == G7 and _count_of_first(page) == _above(G7),
                       "a locked set keeps its gene: there is no event to wait for", page=page)
    assert page.get_attribute(f"{S} .ccnt-set[data-set-index='0']", "data-source") == f"layer X ({G7})"


def test_a_set_saved_before_following_keeps_its_gene(page, served):
    _open_with(page, served, _condition(G3))
    _focus_gene(page, G7)
    waits.expect_stays(lambda: _first_set(page)["source"]["column"] == G3 and _count_of_first(page) == _above(G3),
                       "an old link's set keeps its gene: there is no event to wait for", page=page)
    assert _first_set(page) == _condition(G3)


def test_unlocking_a_locked_focused_gene_follows_the_focus_again(page, served):
    _open_with(page, served, _condition(G3, locked=True))
    _focus_gene(page, G3)
    page.click(f"{S} .ccnt-set[data-set-index='0'] .ccnt-set__letter")
    page.click(f"{POP} .axis-lock-btn")
    _drawn(page, "venn", "c.sets[0].follows === true && c.sets[0].locked === undefined")
    _focus_gene(page, G7)
    _drawn(page, "venn", f"c.sets[0].source.column === '{G7}'")
    until(page, f"(want) => Number(document.querySelector('{S} .ccnt-set__count').textContent.replace(/,/g, '')) === want", _above(G7))


def test_a_new_condition_on_the_focused_gene_follows_and_editing_an_old_one_keeps_it_pinned(page, served):
    _open_with(page, served, _condition(G3))
    _focus_gene(page, G7)
    # editing the old set (its number) keeps its gene and pins it: what it was before this
    page.click(f"{S} .ccnt-set[data-set-index='0'] .ccnt-set__letter")
    page.fill(f"{POP} [data-field=value]", "0.5")
    page.press(f"{POP} [data-field=value]", "Enter")
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().sets[0].member.value === 0.5")
    assert _first_set(page)["source"]["column"] == G3 and _first_set(page).get("locked") is True and "follows" not in _first_set(page)
    page.keyboard.press("Escape")

    # a new condition on "Focused gene" follows
    page.click(f"{S} .ccnt-sets__add")
    page.click(".cgrp-add-menu [data-entry='condition']")
    page.select_option(f"{POP} .axis-type-select", "layer")
    page.select_option(f"{POP} .axis-key-select", "X")
    page.fill(f"{POP} [data-field=value]", "0.5")
    page.press(f"{POP} [data-field=value]", "Enter")
    until(page, f"() => (window.PanelManager.getPanel('{CC}').getConfig().sets || []).length === 3")
    added = _config(page)["sets"][2]
    assert added["source"] == {"type": "layer", "key": "X", "column": G7} and added.get("follows") is True and "locked" not in added
    _focus_gene(page, G10)
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().sets[2].source.column === '{G10}'")
    assert _config(page)["sets"][0]["source"]["column"] == G3
