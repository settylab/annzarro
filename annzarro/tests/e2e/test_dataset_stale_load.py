"""A dataset load that ends after another dataset took over must not write its cells, subset or genes over the new one.

`DataManager.setCurrentDataset` committed `_subset`, `_cells` and `_genes` after its reads while checking only its caller's abort
signal, and on a failure reverted or cleared the module state whatever had become current meanwhile (the same gap as the part
step's reload, test_subset_stale_swap.py). Here the reads of the first load are held, a second dataset is made current, the held
reads finish: the second dataset's state must be untouched, and the first load must end in an abort.

Needs Playwright with Chromium; skipped without it, or failed when ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

from annzarro.tests.ui_helpers import open_dataset

from .dsb_servers import Session
from .test_subset_size_carry import _wait_count, stores  # noqa: F401  (the fixture)
from .test_subset_stale_swap import HOLD

STATE = """async () => {
    const dm = (await import('/static/js/data-manager.js')).DataManager;
    return {dataset: (dm.getCurrentDataset() || '').split('/').pop(), cells: (dm.getCells() || []).length,
            genes: (dm.getGenes() || []).length, subset: dm.getSubset()};
}"""


def test_a_load_that_ends_after_a_newer_one_writes_nothing(stores):  # noqa: F811
    base, data = stores
    small, large_a, large_b = (os.path.join(data, n) for n in ("small.zarr", "large_a.zarr", "large_b.zarr"))
    s = Session(base, width=1280, height=800)
    page = s.page
    try:
        open_dataset(page, large_a)
        _wait_count(page, "30,000")
        page.evaluate(HOLD)
        outcome = page.evaluate("""async ([large, small]) => {
            const dm = (await import('/static/js/data-manager.js')).DataManager;
            window.__holdLarge = true;                              // the reads of large_b are slow from here on
            dm.setSubsetRequest({n: 7000, part: 0, seed: 3});       // a request no cache has answered
            const slow = dm.setCurrentDataset(large, true).then(() => 'finished', (e) => e.name);
            while (!window.__held) await new Promise(r => setTimeout(r, 20));
            await dm.setCurrentDataset(small, true);                // the small store takes over while those reads are on their way
            window.__holdLarge = false;
            return await slow;                                      // the held reads finish now
        }""", [large_b, small])
        assert outcome == "AbortError", outcome
        state = page.evaluate(STATE)
        assert state == {"dataset": "small.zarr", "cells": 3000, "genes": 3, "subset": None}, state
    finally:
        s.close()
