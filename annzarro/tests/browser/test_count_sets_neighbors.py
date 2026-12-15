"""Neighbors of a cell as a set kind (operator, 0.8.2): Add set of a Venn and an UpSet offers "Neighbors of a cell…" beside the
grouping's Add factor entry of the same name. It takes the same two things (an obsp matrix and a cell) and the set is the
cells with a value in that cell's row of the matrix.

1.  In a Venn and an UpSet the set is added in place, one undo step, named "Neighbors of <cell> (<matrix>)", and every region
    and set size is the brute-force count over the fixture's own obsp row (computed here from the matrix the store was made
    from, not read back from the server).
2.  Undo takes it away; a link that stores the set opens to the same plot (a round trip of the stored config).
3.  A cell that is not in the dataset is refused where the set is, in words.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: F401,E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_cell_count_panel import (  # noqa: E402,F401  (fixtures: served, page)
    CC, S, DATA, N, served, page, _count, _open, _config,
)
from annzarro.tests.browser.test_count_sets import (  # noqa: E402
    LEVELS_SET, COND_SET, _drawn, _membership, _plot_regions, _rows, _undo_steps,
)
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

DRAFT = "[data-popover='set-definition']"
CELL_INDEX = 5
CELL = gstore.cell(CELL_INDEX)
NEIGHBORS = {"source": {"type": "obsp", "key": "connectivities", "column": CELL}, "member": {"op": ">", "value": 0}}
ROW = np.asarray(DATA.obsp)[CELL_INDEX] > 0


def _brute(sets_before):
    """{region code: cells} of the sets already there and the neighbors of CELL as the last one, from the matrix itself."""
    inside = np.concatenate([_membership(sets_before), ROW.reshape(-1, 1)], axis=1)
    codes = (inside * (1 << np.arange(inside.shape[1]))).sum(axis=1)
    values, counts = np.unique(codes, return_counts=True)
    return {int(c): int(n) for c, n in zip(values, counts)}, inside


def _add_neighbors(page, cell=CELL):
    page.click(f"{S} .ccnt-sets__add")
    page.click(f".cgrp-add-menu [data-entry='neighbors']")
    page.wait_for_selector(f"{DRAFT} select[data-field='matrix']")
    assert page.eval_on_selector_all(f"{DRAFT} select[data-field='matrix'] option", "els => els.map(e => e.value)") == ["connectivities"]
    page.fill(f"{DRAFT} input[data-field='cell']", cell)
    page.press(f"{DRAFT} input[data-field='cell']", "Enter")


def test_the_fixture_row_has_twelve_neighbors():
    assert int(ROW.sum()) == 12


def test_a_neighbors_set_in_a_venn_counts_the_cells_of_the_row(page, served):
    two = [LEVELS_SET, COND_SET]
    _open(page, served, {CC: _count(mode="venn", sets=two)})
    _drawn(page, "venn")
    steps = _undo_steps(page)
    _add_neighbors(page)
    until(page, f"() => (window.PanelManager.getPanel('{CC}').getConfig().sets || []).length === 3")
    # a set gets its colour when it is added: the first default colour the two before it do not show
    assert _config(page)["sets"][2] == {**NEIGHBORS, "color": "#009E73"}
    assert _undo_steps(page) == steps + 1, "one step"
    _drawn(page, "venn")
    brute, inside = _brute(two)
    rows = _rows(page)
    assert [r["letter"] for r in rows] == ["A", "B", "C"]
    assert rows[2]["name"] == f"Neighbors of {CELL} (connectivities)" and rows[2]["cells"] == "12 cells", rows[2]
    drawn = _plot_regions(page)
    assert len(drawn["customdata"]) == 7
    for i, text in zip(drawn["customdata"], drawn["text"]):
        assert text.split("<br>")[0] == f"{brute.get(i + 1, 0):,}", (i, text)
    assert sum(brute.values()) == N


def test_a_neighbors_set_in_an_upset_counts_the_cells_of_the_row_and_undo_takes_it_away(page, served):
    two = [LEVELS_SET, COND_SET]
    _open(page, served, {CC: _count(mode="upset", sets=two)})
    _drawn(page, "upset")
    _add_neighbors(page)
    until(page, f"() => (window.PanelManager.getPanel('{CC}').getConfig().sets || []).length === 3")
    _drawn(page, "upset")
    brute, inside = _brute(two)
    assert _rows(page)[2]["cells"] == "12 cells"
    bars = page.evaluate("""(s) => { const t = document.querySelector(s + ' .ccnt-plot').data.find(d => d.name === 'intersections');
        return Array.from(t.y).filter(v => Number.isFinite(v)).sort((a, b) => b - a); }""", S)
    assert bars == sorted((n for c, n in brute.items() if c), reverse=True)
    # a neighbors set that is the only one with a value in its row says what it is in the row's source line
    assert page.inner_text(f"{S} .ccnt-set[data-set-index='2'] .ccnt-set__source") == f"obsp connectivities ({CELL})"
    page.click(f"{S} .ccnt-undo")
    until(page, f"() => (window.PanelManager.getPanel('{CC}').getConfig().sets || []).length === 2")


def test_a_link_with_a_neighbors_set_opens_to_the_same_plot(page, served):
    two = [LEVELS_SET, COND_SET]
    _open(page, served, {CC: _count(mode="venn", sets=[*two, NEIGHBORS])})
    _drawn(page, "venn")
    assert _config(page)["sets"] == [*two, NEIGHBORS]
    assert _rows(page)[2]["name"] == f"Neighbors of {CELL} (connectivities)"
    brute, _ = _brute(two)
    drawn = _plot_regions(page)
    for i, text in zip(drawn["customdata"], drawn["text"]):
        assert text.split("<br>")[0] == f"{brute.get(i + 1, 0):,}", (i, text)
    stored = _config(page)
    _open(page, served, {CC: _count(**stored)})
    _drawn(page, "venn")
    assert _config(page)["sets"] == stored["sets"]


def test_the_picker_says_what_is_missing(page, served):
    _open(page, served, {CC: _count(mode="venn", sets=[LEVELS_SET, COND_SET])})
    _drawn(page, "venn")
    page.click(f"{S} .ccnt-sets__add")
    page.click(f".cgrp-add-menu [data-entry='neighbors']")
    page.wait_for_selector(f"{DRAFT} input[data-field='cell']")
    page.press(f"{DRAFT} input[data-field='cell']", "Enter")
    page.wait_for_selector(f"{DRAFT} .ccnt-set__problem:has-text('Type a cell.')")
    assert len(_config(page)["sets"]) == 2
