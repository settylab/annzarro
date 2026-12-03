"""Groups turned off do not count for a Count Plot axis's level limit (roadmap 0.8.3): a Bar by a grouping of the 30 samples on a server
whose categorical limit is 25 is refused with its count; turning six groups off leaves 24 drawn, the refusal goes and the bars draw. The
server counts what is drawn (``groups_off`` in the grid request); below the limit a toggle still asks nothing.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_cell_count_states import (  # noqa: E402,F401
    CC, S, _count, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

GA = cc.GA
BY_GROUPING = {"source": {"type": "cell-group", "key": GA}}
GROUPING = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "sample"}}]}
SAMPLES = gstore.sample_names()


@pytest.fixture
def served_25(tmp_path_factory):
    from annzarro.tests.browser import test_focus_outside_subset as focus
    from annzarro.tests.browser.test_names_dataset_scope import _serve
    original = focus._make_store
    focus._make_store = cc._make_store
    try:
        proc, root, store = _serve(tmp_path_factory, config="limits:\n  grid_categorical_levels: 25\n")
    finally:
        focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def _hide(page, names):
    keys = [[f"c:{n}"] for n in names]
    page.evaluate("([id, keys]) => window.PanelManager.getPanel(id).updateConfig({ visible: keys.length ? { mode: 'except', keys } : undefined })", [GA, keys])


def _refused_state(page):
    until(page, "(s) => document.querySelector(s + ' .ccnt-panel').dataset.state === 'refused'", cc.S, timeout=60)


def _grids(page):
    return [r for r in cc._requests(page) if r.get("shape") == "grid"]


def test_hiding_groups_below_the_limit_removes_the_refusal(page, served_25):
    cc._open(page, served_25, {CC: _count(mode="bar", x=BY_GROUPING), GA: GROUPING}, open_ids=(CC, GA))
    _refused_state(page)
    assert not _grids(page)[-1].get("groups_off"), "no group is off yet"
    # six of the 30 off: 24 are drawn, within the limit of 25
    _hide(page, SAMPLES[:6])
    cc._drawn(page, "bar")
    sent = _grids(page)
    assert sent[-1]["groups_off"] == [[f'g:["c:{n}"]' for n in SAMPLES[:6]]], sent[-1]
    ticks = page.evaluate("(s) => document.querySelector(s + ' .ccnt-plot').layout.xaxis.ticktext", cc.S)
    assert len(ticks) == 24 and SAMPLES[0] not in ticks, ticks
    # showing them again is over the limit again
    _hide(page, [])
    _refused_state(page)
