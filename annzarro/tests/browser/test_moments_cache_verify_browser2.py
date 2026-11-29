"""The short pass of the w75 verify after the 0.8.2 fixes, in a real browser on a CSR store: a group statistic must be the
number NumPy computes fresh from the files on disk after a rewrite and a Refresh, for a plain Mean as for the z-score mean,
in a Gene Plot opened after the rewrite as in one open before it, and in a Gene Table column.

The server runs on a port in 8925-8926 (the verify agent's range). No fixed waits: every wait is for a condition.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests import zarr_compat  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import DATA, GENES, page  # noqa: E402,F401
from annzarro.tests.browser.test_gene_plot_group_stat import B, G, GA, _grouping, _open, _plot, _stat  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_moments_cache_verify_browser import _on_disk, _serve_on, _zmeans_of  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402
from annzarro.tests.core.moments_helpers import age_recent, overwrite_a_chunk, settle  # noqa: E402

pytestmark = pytest.mark.skipif(zarr_compat.SHARDED, reason="one shard is one chunk: nothing to rewrite part way")
TID = "gene-table-T"
BOX = f"#table-container-{TID}"
B_KEY = json.dumps(["c:B cell"], separators=(",", ":"))


@pytest.fixture
def served(tmp_path_factory):
    def make(path):
        gstore.make_store(str(path), "csr", "zarr", data=DATA)
        return str(path)
    proc, root, store = _serve_on(tmp_path_factory, make)
    settle(store)
    yield root, store
    proc.terminate()
    proc.wait(10)


def _rewrite(store):
    overwrite_a_chunk(store, "csr", 1, layer="logged")          # one data chunk, same size, other values
    age_recent(store, 400)


def _means_of(x):
    return np.sort(x.astype(np.float64)[B].mean(axis=0))


def _stat_of(stat, x):
    return _zmeans_of(x) if stat == "zscore_mean" else _means_of(x)


_COLOURS = """([t, want]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
    const v = ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number' && x === x).sort((a, b) => a - b);
    return v.length === want.length && v.every((x, i) => Math.abs(x - want[i]) < 1e-6 * Math.max(1, Math.abs(want[i])) + 1e-7); }"""


def _drawn_is(page, tile, want, timeout=60):
    try:
        until(page, _COLOURS, [tile, list(map(float, want))], timeout=timeout)
        return True
    except Exception:                                            # noqa: BLE001
        return False


def _drawn(page, tile):
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return ((gd && gd.data) || []).flatMap(d => Array.from((d.marker && d.marker.color) || [])).filter(x => typeof x === 'number' && x === x).sort((a, b) => a - b); }""", tile)


def _verdict(page, tile, before, after, what):
    drawn = np.asarray(_drawn(page, tile))
    old = drawn.size == before.size and np.allclose(drawn, before, rtol=1e-6, atol=1e-7)
    return f"{what}: drawn {'the OLD values' if old else 'values that are neither old nor new'} (n={drawn.size})"


def _genes_calls(page):
    return len([c for c in page.calls if c.get("shape") == "genes"])


# 2 ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("stat", ["mean", "zscore_mean"])
def test_refresh_redraws_a_gene_plot_of_a_group_statistic_with_the_values_on_disk(page, served, stat):
    root, store = served
    tile = f'.tile[data-tile-id="{G}"]'
    _open(page, (root, store), {G: _plot(color=_stat(stat=stat)), GA: _grouping()})
    before = _stat_of(stat, _on_disk(store))
    assert _drawn_is(page, tile, before), "the first draw is the statistic of the data on disk"
    _rewrite(store)
    after = _stat_of(stat, _on_disk(store))
    assert before.size != after.size or not np.allclose(before, after), "the rewrite changes the statistic"
    page.click("#refresh-dataset")
    assert _drawn_is(page, tile, after), _verdict(page, tile, before, after, f"{stat} after a rewrite and Refresh")


# 3 ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("refresh", [True, False], ids=["after-refresh", "no-refresh"])
@pytest.mark.parametrize("stat", ["mean", "zscore_mean"])
def test_a_gene_plot_opened_after_a_rewrite_draws_the_values_on_disk(page, served, stat, refresh):
    root, store = served
    tile = f'.tile[data-tile-id="{G}"]'
    _open(page, (root, store), {G: _plot(color=_stat(stat=stat)), GA: _grouping()})
    before = _stat_of(stat, _on_disk(store))
    assert _drawn_is(page, tile, before)
    _rewrite(store)
    after = _stat_of(stat, _on_disk(store))
    if refresh:
        page.click("#refresh-dataset")
        assert _drawn_is(page, tile, after), _verdict(page, tile, before, after, "the open plot after Refresh")
    asked = _genes_calls(page)
    other = "gene-plot-W"
    page.evaluate("([id, cfg]) => window.PanelManager.createPanelInLayout('gene-plot', cfg)",
                  [other, _plot(id=other, title="Gene Plot W", color=_stat(stat=stat))])
    new_tile = f'.tile[data-tile-id="{other}"]'
    page.wait_for_selector(f"{new_tile} .js-plotly-plot", timeout=60000)
    assert _drawn_is(page, new_tile, after), (
        _verdict(page, new_tile, before, after, f"a new Gene Plot of {stat} opened after the rewrite"
                 f"{' and Refresh' if refresh else ' (no Refresh)'}") + f"; genes requests it sent: {_genes_calls(page) - asked}")


# 5 ------------------------------------------------------------------------------------------------------------------

def _table_column(page):
    """{gene: text} of the table's group-statistic column, once no column is computing."""
    until(page, """(box) => { const h = [...document.querySelectorAll(box + ' .dataTables_scrollHead th')].map(th => th.textContent);
        return h.some(t => t.includes('B cell')) && !h.some(t => t.includes('(computing)')); }""", BOX, timeout=60)
    return page.evaluate("""(box) => { const heads = [...document.querySelectorAll(box + ' .dataTables_scrollHead th')].map(th => th.textContent);
        const i = heads.findIndex(t => t.includes('B cell'));
        return Object.fromEntries([...document.querySelectorAll(box + ' .dataTables_scrollBody tbody tr')]
            .map(tr => [tr.children[0].textContent.trim(), (tr.children[i] || {}).textContent.trim()])); }""", BOX)


def _per_gene(stat, x):
    x = x.astype(np.float64)
    if stat == "mean":
        out = x[B].mean(axis=0)
    else:
        sd = x.std(axis=0)
        z = np.clip((x - x.mean(axis=0)) / np.where(sd > 0, sd, 1), -10, 10)
        out = np.where(sd > 0, z[B].mean(axis=0), np.nan)
    return dict(zip(GENES, out))


def _table_is(page, want, timeout=60):
    """Every finite expected value is the one the table shows (to the table's 3 to 4 significant digits)."""
    script = """([box, want]) => { const heads = [...document.querySelectorAll(box + ' .dataTables_scrollHead th')].map(th => th.textContent);
        const i = heads.findIndex(t => t.includes('B cell'));
        if (i < 0 || heads.some(t => t.includes('(computing)'))) return false;
        const rows = [...document.querySelectorAll(box + ' .dataTables_scrollBody tbody tr')];
        const got = Object.fromEntries(rows.map(tr => [tr.children[0].textContent.trim(), parseFloat((tr.children[i] || {}).textContent)]));
        return Object.entries(want).every(([g, v]) => g in got && Math.abs(got[g] - v) <= 2e-3 * Math.abs(v) + 2e-4); }"""
    finite = {g: float(v) for g, v in want.items() if np.isfinite(v)}
    try:
        until(page, script, [BOX, finite], timeout=timeout)
        return True
    except Exception:                                            # noqa: BLE001
        return False


@pytest.mark.parametrize("stat", ["mean", "zscore_mean"])
def test_refresh_refills_a_gene_table_column_of_a_group_statistic_with_the_values_on_disk(page, served, stat):
    root, store = served
    from annzarro.tests.browser.test_cell_gene_panel import _url
    column = {"type": "group-stat", "key": GA, "column": B_KEY, "stat": stat, "layer": "logged", "groupWas": ["B cell"],
              "label": "Cell types"}
    configs = {TID: {"id": TID, "title": "Gene Table 1", "columns": [column], "pageLength": 100}, GA: _grouping()}
    page.goto(_url((root, store), [TID], configs))
    page.wait_for_selector(f"{BOX} .dataTables_scrollBody", state="attached", timeout=30000)
    before = _per_gene(stat, _on_disk(store))
    assert _table_is(page, before), f"the first fill is the statistic of the data on disk: {dict(list(_table_column(page).items())[:4])}"
    _rewrite(store)
    after = _per_gene(stat, _on_disk(store))
    visible = [g for g in GENES if np.isfinite(after[g]) and np.isfinite(before[g])
               and abs(after[g] - before[g]) > 3 * (2e-3 * abs(before[g]) + 2e-4)]
    assert visible, "the rewrite changes the statistic by more than the table shows"
    page.click("#refresh-dataset")
    if _table_is(page, after):
        return
    shown = _table_column(page)
    stale = [g for g in visible if abs(float(shown.get(g, "nan")) - before[g]) <= 2e-3 * abs(before[g]) + 2e-4]
    pytest.fail(f"{stat} column after a rewrite and Refresh: {len(stale)} genes still show the OLD value "
                f"(e.g. {stale[:3]}); first values shown {dict(list(shown.items())[:3])}")
