"""A part step still reading its cells when the user goes to another dataset must not write them into the new one.

`DataManager.reloadSubset` captured the dataset when it started and, after its reads, wrote the cells and the subset into the
module state without asking whether that dataset was still the current one: a part step on a large store, then Back to a small
one while the step's cells were still on their way, left the small store open with the large store's 10,000 cells and subset
(the count read "10,000 of 30,000" on a 3,000 cell dataset). The reads of the large store are held here for a moment, so the
step always ends after the switch.

Needs Playwright with Chromium; skipped without it, or failed when ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

from annzarro.tests.ui_helpers import open_dataset

from .dsb_servers import Session
from .test_subset_size_carry import SIZE, _choose_size, _wait_count, stores  # noqa: F401  (the fixture)

HOLD = """() => {
  window.__held = 0;
  const real = window.fetch;
  window.fetch = (input, init) => {
    const url = String(input && input.url || input);
    if (window.__holdLarge && url.includes('/api/v1/data/') && url.includes('large_b')) {
      window.__held++;
      return new Promise(r => setTimeout(r, 1500)).then(() => real(input, init)).finally(() => { window.__held--; });
    }
    return real(input, init);
  };
}"""


def test_a_part_step_that_ends_after_the_switch_does_not_touch_the_new_dataset(stores):  # noqa: F811
    """DataManager's contract, without the UI's own aborts: a subset reload of the large store still reading when the small one
    becomes the current dataset ends in an abort and writes nothing (before: it wrote the large store's cells and subset)."""
    base, data = stores
    small, large_a, large_b = (os.path.join(data, n) for n in ("small.zarr", "large_a.zarr", "large_b.zarr"))
    s = Session(base, width=1280, height=800)
    page = s.page
    try:
        open_dataset(page, large_a)
        _wait_count(page, "30,000")
        _choose_size(page, SIZE)
        _wait_count(page, "10,000 of 30,000")
        open_dataset(page, large_b)
        _wait_count(page, "10,000 of 30,000")
        page.evaluate(HOLD)
        state = page.evaluate("""async (small) => {
            const dm = (await import('/static/js/data-manager.js')).DataManager;
            window.__holdLarge = true;                    // the reads of the large store are slow from here on
            dm.setSubsetRequest({n: 10000, part: 1, seed: 0});
            const stale = dm.reloadSubset().then(() => 'finished', (e) => e.name);
            while (!window.__held) await new Promise(r => setTimeout(r, 20));
            await dm.setCurrentDataset(small);            // the small store takes over while those reads are on their way
            window.__holdLarge = false;
            const ended = await stale;                    // the held reads of the large store finish now
            return {ended, dataset: (dm.getCurrentDataset() || '').split('/').pop(), cells: (dm.getCells() || []).length,
                    subset: dm.getSubset(), reply: dm.getSubsetReply() && dm.getSubsetReply().n_total};
        }""", small)
        assert state["ended"] == "AbortError", state
        assert state["dataset"] == "small.zarr" and state["cells"] == 3000 and state["subset"] is None and state["reply"] == 3000, state
    finally:
        s.close()
