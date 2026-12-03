"""End to end, in a real browser (w75 verify of the 0.8.2 moments cache): a Gene Plot coloured by the z-score mean of the
B cells on a CSR layer, the layer rewritten underneath while the plot is open, then the header Refresh. The colours drawn
must be the z-score means NumPy computes fresh from the files on disk, or the panel must say it cannot draw them.

1. An ordinary rewrite of one ``data`` chunk (same size, mtime moved): after Refresh the plot draws the new values.
2. The same layer with ``indices`` chunked three times as long as ``data`` (as zarr's auto chunking makes them when the item
   sizes differ), one ``indices`` chunk rewritten: after Refresh the plot must draw the new values too.

The server runs on a port in 8925-8929 (the verify agent's range).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import socket

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests import zarr_compat  # noqa: E402
from annzarro.tests.browser import test_focus_outside_subset as focus  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import DATA, page  # noqa: E402,F401
from annzarro.tests.browser.test_gene_plot_group_stat import B, C, G, GA, _grouping, _open, _plot, _stat  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402
from annzarro.tests.core.moments_helpers import age_recent, overwrite_a_chunk, settle  # noqa: E402

pytestmark = pytest.mark.skipif(zarr_compat.SHARDED, reason="one shard is one chunk: nothing to rewrite part way")
INDICES_CHUNKS = 192                       # data is chunked by 64 entries (gene_score_store._write_matrix)


def _whole_rows(ptr, chunk):
    """The last indices chunk ``k`` that holds whole rows, and those rows (each starts and ends inside chunk ``k``)."""
    ptr = np.asarray(ptr, dtype=np.int64)
    for k in range(int(ptr[-1] - 1) // chunk, -1, -1):
        rows = np.flatnonzero((ptr[:-1] >= k * chunk) & (ptr[1:] <= (k + 1) * chunk) & (ptr[1:] > ptr[:-1]))
        if rows.size:
            return k, rows
    raise AssertionError("no indices chunk holds a whole row")


def _port():
    """A free port the system chooses: workers that start servers together cannot pick the same one."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _logged_dir(store):
    return os.path.join(store, "layers", "logged")


def _rechunk_indices(store):
    """``layers/logged/indices`` written again with longer chunks than ``data`` (the bytes and values are the same)."""
    import zarr
    folder = _logged_dir(store)
    values = np.asarray(zarr.open_array(os.path.join(folder, "indices"), mode="r")[:])
    group = zarr_compat.open_group(folder, mode="r+")
    del group["indices"]
    zarr_compat.write_array(group, "indices", values, chunks=(INDICES_CHUNKS,))
    zarr_compat.consolidate(store)


def _serve_on(tmp_path_factory, make):
    original_store, original_port = focus._make_store, focus._free_port
    focus._make_store = make
    focus._free_port = _port
    try:
        return _serve(tmp_path_factory)
    finally:
        focus._make_store, focus._free_port = original_store, original_port


@pytest.fixture(params=["aligned", "indices-chunked-3x"])
def served(request, tmp_path_factory):
    def make(path):
        gstore.make_store(str(path), "csr", "zarr", data=DATA)
        if request.param != "aligned":
            _rechunk_indices(str(path))
        return str(path)
    proc, root, store = _serve_on(tmp_path_factory, make)
    settle(store)
    yield root, store, request.param
    proc.terminate()
    proc.wait(10)


def _on_disk(store):
    import scipy.sparse as sp
    import zarr
    folder = _logged_dir(store)
    part = {n: np.asarray(zarr.open_array(os.path.join(folder, n), mode="r")[:]) for n in ("data", "indices", "indptr")}
    return sp.csr_matrix((part["data"], part["indices"], part["indptr"]), shape=(gstore.N_OBS, gstore.N_VAR)).toarray()


def _zmeans_of(x):
    """The mean over the B cells of each gene's clipped z-score over all cells, by NumPy; genes with no spread have none."""
    x = x.astype(np.float64)
    sd = x.std(axis=0)
    ok = sd > 0
    z = np.clip((x[:, ok] - x[:, ok].mean(axis=0)) / sd[ok], -10, 10)
    return np.sort(z[B].mean(axis=0))


_DRAWN = """(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
    return ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || []))
        .filter(x => typeof x === 'number' && x === x).sort((a, b) => a - b); }"""


def _drawn(page):
    return np.asarray(page.evaluate(_DRAWN, C))


def _until_drawn(page, want, timeout=60):
    try:
        until(page, """([t, want]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
            const v = ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number' && x === x).sort((a, b) => a - b);
            return v.length === want.length && v.every((x, i) => Math.abs(x - want[i]) < 1e-6 * Math.max(1, Math.abs(want[i])) + 1e-7); }""",
              [C, list(map(float, want))], timeout=timeout)
        return True
    except Exception:                                                  # noqa: BLE001
        return False


def _notice(page):
    return page.evaluate("""(t) => { const el = document.querySelector(t + ' .score-notice');
        return el ? el.textContent.replace(/\\s+/g, ' ').trim() : null; }""", C)


def _rewrite(store, kind):
    if kind == "aligned":
        overwrite_a_chunk(store, "csr", 1, layer="logged")             # one data chunk, same size, other values
    else:
        import zarr
        ia = zarr.open_array(os.path.join(_logged_dir(store), "indices"), mode="r+")
        k = (ia.shape[0] - 1) // INDICES_CHUNKS                         # the last indices chunk: its entries to other genes
        # whole rows only (gene j -> N_VAR-1-j within a row is a bijection: no (cell, gene) pair stored twice)
        ptr = np.asarray(zarr.open_array(os.path.join(_logged_dir(store), "indptr"), mode="r")[:])
        k, rows = _whole_rows(ptr, INDICES_CHUNKS)
        sl = slice(int(ptr[rows[0]]), int(ptr[rows[-1] + 1]))
        ia[sl] = (gstore.N_VAR - 1 - np.asarray(ia[sl])).astype(ia.dtype)
    age_recent(store, 400)                                             # written a while ago: settled


def test_after_a_rewrite_and_refresh_the_gene_plot_draws_the_z_score_means_of_the_data_on_disk(page, served):
    root, store, kind = served
    _open(page, (root, store), {G: _plot(color=_stat(stat="zscore_mean")), GA: _grouping()})
    before = _zmeans_of(_on_disk(store))
    assert _until_drawn(page, before), f"the first draw is the z-score mean (drawn {_drawn(page)[:5]}...)"
    _rewrite(store, kind)
    after = _zmeans_of(_on_disk(store))
    assert before.size != after.size or not np.allclose(before, after), "the rewrite changes the statistic"
    asked = len([c for c in page.calls if c.get("shape") == "genes"])
    refreshes = []
    page.on("response", lambda r: refreshes.append(r.status) if "/data/refresh" in r.url else None)
    page.click("#refresh-dataset")
    if _until_drawn(page, after):
        return
    drawn = _drawn(page)
    sent = len([c for c in page.calls if c.get("shape") == "genes"]) - asked
    still_old = drawn.size == before.size and np.allclose(drawn, before, rtol=1e-6, atol=1e-7)
    pytest.fail(f"[{kind}] after a rewrite of layer 'logged' and Refresh, the Gene Plot draws "
                f"{'the OLD values' if still_old else 'values'} that differ from NumPy of the files on disk "
                f"(max |diff| {np.abs(drawn - after).max() if drawn.size == after.size else 'n/a'}; notice: {_notice(page)!r}; "
                f"genes requests sent after Refresh: {sent}; POST /data/refresh answered {refreshes})")


def test_after_a_rewrite_a_reload_draws_the_z_score_means_of_the_data_on_disk(page, served):
    """The control for the Refresh test: the same link opened again asks the server again."""
    root, store, kind = served
    _open(page, (root, store), {G: _plot(color=_stat(stat="zscore_mean")), GA: _grouping()})
    before = _zmeans_of(_on_disk(store))
    assert _until_drawn(page, before)
    _rewrite(store, kind)
    after = _zmeans_of(_on_disk(store))
    # a fresh browser context on the same link (a reload of this tab straight after the draw is refused by the unfinished-link guard,
    # session-manager.js linkDidNotFinishHere, which strips the view: that is not what this test is about)
    fresh = page.context.browser.new_page(viewport={"width": 1500, "height": 1100})   # its own storage
    _open(fresh, (root, store), {G: _plot(color=_stat(stat="zscore_mean")), GA: _grouping()})
    if _until_drawn(fresh, after):
        return
    drawn = _drawn(fresh)
    page = fresh
    still_old = drawn.size == before.size and np.allclose(drawn, before, rtol=1e-6, atol=1e-7)
    pytest.fail(f"[{kind}] after a rewrite and the link opened again in a new tab, the Gene Plot draws {'the OLD values' if still_old else 'values'} "
                f"that differ from NumPy of the files on disk (notice: {_notice(page)!r})")
