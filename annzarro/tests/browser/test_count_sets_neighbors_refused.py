"""Neighbors of a cell, over the obsp limit (0.8.2): a dataset with more cells than `limits.obsp_source_max_cells` cannot read
a cell's row, and the plot says so in the server's words, as the Cell Grouping's Neighbors factor does, instead of drawing a
set of nothing.

A server started with `limits: {obsp_source_max_cells: 1199}` over the 1,200-cell fixture.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: F401,E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as panel  # noqa: E402
from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_cell_count_panel import CC, S, N, page, _count, _open  # noqa: E402,F401
from annzarro.tests.browser.test_count_sets import LEVELS_SET, COND_SET  # noqa: E402
from annzarro.tests.browser.test_count_sets_neighbors import NEIGHBORS  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

LIMITS = f"limits:\n  obsp_source_max_cells: {N - 1}\n"


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = panel._make_store
    try:
        proc, root, store = _focus._serve(tmp_path_factory, config=LIMITS)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.mark.parametrize("mode", ["venn", "upset"])
def test_a_neighbors_set_over_the_obsp_limit_is_refused_in_the_servers_words(page, served, mode):
    _open(page, served, {CC: _count(mode=mode, sets=[LEVELS_SET, COND_SET, NEIGHBORS])})
    until(page, "(s) => { const r = document.querySelector(s + ' .ccnt-panel'); return !!r && r.dataset.state === 'failed'; }", S, timeout=60)
    said = page.inner_text(f"{S} .ccnt-panel")
    # the sentence the Cell Grouping's Neighbors factor and a Count plot's obsp axis say for this refusal, from the same place
    assert "A row of an obsp matrix can be a source for up to" in said and "Use a subset of up to" in said and "'Count 1' was not computed." in said, said
    assert page.evaluate("(s) => !document.querySelector(s + ' .ccnt-panel').dataset.drawn", S), "no plot is drawn from a refused set"
