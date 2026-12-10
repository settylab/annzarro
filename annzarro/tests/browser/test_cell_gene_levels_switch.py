"""Choose levels across a dataset switch (design-091-cgene-levels, Amendment 3c, H1 and H6): the operator's main scenario.

Two stores that differ in one categorical column: `other.zarr` has no "Dendritic" cell type and has a new one, "Plasma". A plot that unticked
"Dendritic" is opened on the other store: Dendritic is listed greyed as unticked and not in this grouping, Plasma is new and starts ticked
(drawn); unticking Plasma there is remembered; back on the first store the state is the one left, Dendritic still unticked.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
from pathlib import Path

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    page, _open, _plot, _sig, _drawn, _config, _make_store, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

GROUPS = """(s) => { const p = document.querySelector(s + ' .cgene-plot');
  const main = (p.data || []).filter((t) => !t.name && ['scatter', 'scattergl'].includes(t.type));
  return new Set(main.flatMap((t) => Array.from(t.y || []))).size; }"""
LINK = f"{TP} .cgene-choose"
POP = "[data-popover='cgene-levels']"


def _other_store(path):
    """The fixture with one cell type renamed: Dendritic is gone, Plasma is new."""
    data = gstore.make_data()
    obs = data.obs.copy()
    obs["cell_type"] = obs["cell_type"].cat.rename_categories({"Dendritic": "Plasma"})
    return gstore.make_store(path, "csc", "zarr", data=gstore.GroupingData(obs, data.x, data.logged, data.counts, data.obsm, data.obsp))


def _declared_store(path):
    """The fixture with 2,100 more declared cell types that no cell has: more declared levels than the server's limit, as many with cells as before."""
    import pandas as pd
    data = gstore.make_data()
    obs = data.obs.copy()
    obs["cell_type"] = pd.Categorical(obs["cell_type"], categories=list(obs["cell_type"].cat.categories) + [f"unused{i}" for i in range(2100)])
    return gstore.make_store(path, "csc", "zarr", data=gstore.GroupingData(obs, data.x, data.logged, data.counts, data.obsm, data.obsp))


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory)
    finally:
        _focus._make_store = original
    other = _other_store(Path(store).parent / "other.zarr")
    declared = _declared_store(Path(store).parent / "declared.zarr")
    yield root, store, other, declared
    proc.terminate()
    proc.wait(10)


def _on(page, served, store, axis_extra):
    root = served[0]
    _open(page, (root, store), {P: _plot(cellAxis={"type": "obs", "key": "cell_type", **axis_extra}, sections=[{"source": S1, "rows": "genes"}]),
                                S1: _sig(S1, "Markers", GENES[:3])}, open_ids=(P, S1))
    _drawn(page)


def test_switching_to_a_store_with_another_category_set_greys_the_absent_level_ticks_the_new_one_and_switching_back_restores_the_state(page, served):
    root, first, other, _ = served
    _on(page, served, first, {})
    all_groups = page.evaluate(GROUPS, TP)
    _on(page, served, first, {"unticked": ["c:Dendritic"]})
    assert page.evaluate(GROUPS, TP) == all_groups - 1
    # the other store: Dendritic is not there, Plasma is new and starts ticked
    _on(page, served, other, {"unticked": ["c:Dendritic"]})
    assert page.evaluate(GROUPS, TP) == all_groups, "the absent level draws nothing, the new one is drawn"
    page.click(LINK)
    page.wait_for_selector(f"{POP} .cgene-level__tick")
    plasma = page.locator(f"{POP} .cgene-level__tick", has_text="Plasma").locator("input")
    assert plasma.is_checked() and plasma.is_enabled()
    absent = page.locator(f"{POP} .cgene-levels__absent-row")
    assert absent.count() == 1
    assert "Dendritic" in absent.inner_text() and "unticked, not in this grouping" in absent.inner_text()
    assert absent.locator("input").is_disabled() and not absent.locator("input").is_checked()
    assert _config(page)["cellAxis"]["unticked"] == ["c:Dendritic"], "opening another store rewrote nothing"
    # a choice made here is remembered with the rest
    plasma.click()
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().cellAxis.unticked || []).length === 2", P)
    until(page, f"(s) => ({GROUPS})(s) === {all_groups - 1}", TP)
    remembered = _config(page)["cellAxis"]
    assert sorted(remembered["unticked"]) == ["c:Dendritic", "c:Plasma"]
    page.keyboard.press("Escape")
    # back on the first store with the state as it was left: Dendritic unticked, Plasma absent
    _on(page, served, first, {k: v for k, v in remembered.items() if k not in ("type", "key", "label")})
    assert page.evaluate(GROUPS, TP) == all_groups - 1
    page.click(LINK)
    page.wait_for_selector(f"{POP} .cgene-level__tick")
    absent = page.locator(f"{POP} .cgene-levels__absent-row")
    assert absent.count() == 1 and "Plasma" in absent.inner_text() and "unticked, not in this grouping" in absent.inner_text()
    dendritic = page.locator(f"{POP} .cgene-level__tick", has_text="Dendritic").locator("input")
    assert not dendritic.is_checked()


def test_a_column_that_declares_more_levels_than_the_limit_but_has_cells_in_fewer_draws_normally(page, served):
    """The structure's n_categories counts declared levels; the server limits the ones with cells, so the row is not inactive for the declaration."""
    _on(page, served, served[3], {})
    assert page.evaluate(GROUPS, TP) >= 3
    assert page.locator(f"{TP} .cgene-inactive").evaluate("e => e.hidden")
    assert page.inner_text(LINK) == "Choose levels ▾"
