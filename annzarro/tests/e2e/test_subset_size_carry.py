"""The subset size the user chose, carried across dataset switches, in a real (headless) browser.

Three synthetic stores: a small one (3,000 cells) and two large ones (30,000 cells each). The size
chosen is 10,000. The user chooses it by hand on a large store; the small one then shows every cell
and its badge says the size is still in effect; the other large one opens on 10,000 cells; the back
button returns to the rule (not to the part the dataset was left on); a reload keeps the size; a
share link applies its own subset and leaves the size unchanged. The size is the tab's (sessionStorage):
a fresh visit to the bare address starts on the server's default, and a size an earlier version kept in
localStorage is dropped, not carried.

A second server (threshold 1,000) shows when every cell chosen is a new intent: see
test_every_cell_is_carried_only_from_a_dataset_above_the_threshold.

Needs Playwright with Chromium; skipped without it, or failed when ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import re

import numpy as np
import pytest

from annzarro.tests.server.test_focus_rows import _array, _dataframe
from annzarro.tests.ui_helpers import open_dataset, wait_for_open
from annzarro.tests.zarr_compat import open_group

from .dsb_servers import SHOTS, Session, _require, start

SIZE = 10_000
SMALL, LARGE = 3_000, 30_000
KEY = "annzarro.subsetSize:"


def _store(path, n_obs, n_var=3):
    rng = np.random.default_rng(n_obs)
    root = open_group(str(path))
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    _array(root, "X", rng.random((n_obs, n_var), dtype=np.float32))
    _array(root.create_group("obsm"), "X_umap", rng.random((n_obs, 2), dtype=np.float32))
    _dataframe(root, "obs", [f"c{i}" for i in range(n_obs)], {"score": np.arange(n_obs, dtype=np.float64)})
    _dataframe(root, "var", [f"g{i}" for i in range(n_var)], {"mean": np.zeros(n_var)})


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("carry")
    data = tmp / "data"
    data.mkdir()
    for name, n in (("small.zarr", SMALL), ("large_a.zarr", LARGE), ("large_b.zarr", LARGE)):
        _store(data / name, n)
    base, proc = start(tmp, data)
    yield base, str(data)
    proc.terminate()
    proc.wait(20)


def _count(page):
    return page.inner_text("#cell-count").strip()


def _badge(page):
    return page.get_attribute("#subset-button", "aria-label")


def _wait_count(page, text, timeout=60_000):
    page.wait_for_function("(t) => document.getElementById('cell-count').textContent.trim() === t"
                           " && !document.querySelector('#subset-button[aria-busy=\"true\"]')",
                           arg=text, timeout=timeout)


def _kept(page):
    """The size this tab keeps (sessionStorage); none is ever in localStorage."""
    return page.evaluate(f"""() => {{
        if (Object.keys(localStorage).some(k => k.startsWith('{KEY}'))) return 'in localStorage';
        const k = Object.keys(sessionStorage).filter(k => k.startsWith('{KEY}'));
        return k.length === 1 ? JSON.parse(sessionStorage.getItem(k[0])).size : (k.length ? 'several' : null); }}""")


def _choose_size(page, n):
    """The dialog, as the user uses it: turn the subset on, type the size, Apply."""
    page.click("#subset-button")
    page.wait_for_selector("#subset-modal.show, .modal.show #subset-apply", timeout=10_000)
    if not page.is_checked("#subset-enabled"):
        page.check("#subset-enabled")
    if page.is_checked("#subset-n-all"):
        page.uncheck("#subset-n-all")
    page.fill("#subset-n", str(n))
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.click("#subset-apply")


def _shot(page, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, name), clip={"x": 0, "y": 0, "width": 1280, "height": 110})


def test_the_size_chosen_follows_the_user_across_datasets(stores):
    base, data = stores
    small, large_a, large_b = (os.path.join(data, n) for n in ("small.zarr", "large_a.zarr", "large_b.zarr"))
    s = Session(base, width=1280, height=800)
    page = s.page
    try:
        # never chosen: the server's default (30,000 cells is under its threshold: every cell)
        open_dataset(page, large_a)
        _wait_count(page, "30,000")
        assert _badge(page) == "All cells"
        assert _kept(page) is None

        # chosen by hand on a large store: 10,000 of 30,000, and kept
        _choose_size(page, SIZE)
        _wait_count(page, "10,000 of 30,000")
        assert _kept(page) == SIZE

        # a smaller store: every cell, and the badge says the size still holds for larger ones
        open_dataset(page, small)
        _wait_count(page, "3,000")
        assert _badge(page) == "All cells (≤ 10,000)"
        title = page.get_attribute("#subset-button", "title")
        assert "subset of 10,000 cells" in title, title
        assert _kept(page) == SIZE, "a small dataset does not change the size"
        _shot(page, "carry-small-light.png")

        # another large store: subsampled to the size again
        open_dataset(page, large_b)
        _wait_count(page, "10,000 of 30,000")
        # a part step is not a choice of size
        page.click("#subset-part-next")
        page.wait_for_function("() => document.querySelector('#subset-part-input').value === '2'", timeout=60_000)
        _wait_count(page, "10,000 of 30,000")
        assert _kept(page) == SIZE

        # back (to the small store) and on to large_b again by the back button: the rule, not part 2
        page.click("#dataset-back")
        wait_for_open(page, small)
        _wait_count(page, "3,000")
        page.click("#dataset-back")
        wait_for_open(page, large_b)
        _wait_count(page, "10,000 of 30,000")
        assert page.input_value("#subset-part-input") == "1", "the back button opens on the size, at part 1"

        # a reload keeps the size: the next switch to a large store is subsampled to it
        page.reload()
        page.wait_for_function("() => !!(window.annzarro && window.annzarro.openDataset)", timeout=60_000)
        assert _kept(page) == SIZE
        open_dataset(page, small)
        _wait_count(page, "3,000")
        page.wait_for_function("() => document.getElementById('subset-button').getAttribute('aria-label') === 'All cells (≤ 10,000)'",
                               timeout=10_000)
        open_dataset(page, large_a)
        _wait_count(page, "10,000 of 30,000")

        # a share link applies its own subset exactly, and leaves the size alone
        view = {"v": 1, "subset": {"n": 5000, "seed": 2}}
        enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
        page.goto(f"{base}/?dataset_path={large_b}#view={enc}")
        wait_for_open(page, large_b)
        _wait_count(page, "5,000 of 30,000")
        assert "seed 2" in _badge(page)
        assert _kept(page) == SIZE, "a link does not change the size"
        # and the next switch is on the size again
        open_dataset(page, large_a)
        _wait_count(page, "10,000 of 30,000")

        # every cell, chosen on a store the server shows in full anyway (30,000 is under its threshold):
        # not a statement about large datasets, so the size is forgotten and the default applies again
        page.click("#subset-button")
        page.wait_for_selector(".modal.show #subset-apply", timeout=10_000)
        page.uncheck("#subset-enabled")
        page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
        page.click("#subset-apply")
        _wait_count(page, "30,000")
        assert _kept(page) is None
        open_dataset(page, large_b)
        _wait_count(page, "30,000")
        assert _badge(page) == "All cells"
        assert not s.errors, s.errors
    finally:
        s.close()


NO_AUTOSAVE = "localStorage.removeItem('annzarro_autosave')"


def test_a_reload_keeps_the_size_a_fresh_visit_and_close_all_forget_it(stores):
    """The size is the tab's: the reload of the tab (whose address names the dataset, no panel open) opens
    on it; a link keeps its own subset and leaves the size alone; a fresh visit to the bare address opens
    no dataset and forgets it (the operator: "returning to a blank URL should not retain the dataset or
    the subsetting"; until 0.6.0 the bare URL reopened the last dataset on the size, from localStorage);
    Close all with the tick box forgets it too."""
    base, data = stores
    large_a, large_b = (os.path.join(data, n) for n in ("large_a.zarr", "large_b.zarr"))
    # the autosave is dropped before every load: no load is a restore
    s = Session(base, width=1280, height=800, init_script=NO_AUTOSAVE)
    page = s.page
    try:
        open_dataset(page, large_a)
        _wait_count(page, "30,000")
        _choose_size(page, SIZE)
        _wait_count(page, "10,000 of 30,000")
        assert _kept(page) == SIZE

        # (a) the reload of the tab: the address names the dataset, which opens on the size kept
        page.wait_for_function("() => new URLSearchParams(location.search).get('dataset_path') === 'large_a.zarr'",
                               timeout=10_000)
        page.reload()
        wait_for_open(page, large_a)
        _wait_count(page, "10,000 of 30,000")
        assert _kept(page) == SIZE

        # (c) a link without a subset takes the server's default, one with a subset its own; neither
        # changes the size
        for view, count in (({"v": 1}, "30,000"), ({"v": 1, "subset": {"n": 5000, "seed": 2}}, "5,000 of 30,000")):
            enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
            page.evaluate("() => { window.__before = true; }")
            page.goto(f"{base}/?dataset_path={large_b}#view={enc}")
            page.wait_for_function("() => !window.__before", timeout=30_000)      # only the part behind the # differs the second time: the page loads itself anew
            wait_for_open(page, large_b)
            _wait_count(page, count)
            assert _kept(page) == SIZE

        # (d) a fresh visit to the bare address: no dataset, and the next open is on the server's default
        page.goto(base + "/")
        page.evaluate("() => window.annzarro.ready")
        page.wait_for_timeout(1000)
        assert page.evaluate("() => window.annzarro.getDataset().status") == "none"
        assert _kept(page) is None
        open_dataset(page, large_a)
        _wait_count(page, "30,000")
        assert _badge(page) == "All cells"

        # (b) Close all, with the tick box: the size is forgotten and nothing writes it back
        _choose_size(page, SIZE)
        _wait_count(page, "10,000 of 30,000")
        assert _kept(page) == SIZE
        page.click("#btn-close-all")
        ask = page.locator(".notification-ask").filter(has_text="Close all panels?")
        ask.locator("input[type=checkbox]").check()
        with page.expect_navigation(timeout=30_000):
            ask.get_by_role("button", name="Close all", exact=True).click()
        page.wait_for_function("() => !!(window.annzarro && window.annzarro.openDataset)", timeout=60_000)
        assert _kept(page) is None
        assert page.evaluate("() => Object.keys(localStorage).concat(Object.keys(sessionStorage)).filter(k => k.includes('subsetSize'))") == []
        open_dataset(page, large_a)
        _wait_count(page, "30,000")
        assert _badge(page) == "All cells"
        assert _kept(page) is None
        # and a reload still starts on the default
        page.reload()
        page.wait_for_function("() => !!(window.annzarro && window.annzarro.openDataset)", timeout=60_000)
        assert _kept(page) is None
        assert not s.errors, s.errors
    finally:
        s.close()


def test_a_size_kept_in_local_storage_by_an_earlier_version_is_dropped(stores):
    """0.5.5 to 0.6.0 kept the size in localStorage, for every later visit: it is removed at the first
    load and not applied."""
    base, data = stores
    s = Session(base, width=1280, height=800,
                init_script=f"if (!sessionStorage.getItem('seeded')) {{ sessionStorage.setItem('seeded', '1'); "
                            f"localStorage.setItem('{KEY}' + location.origin + '|local', JSON.stringify({{size: {SIZE}}})); }}")
    page = s.page
    try:
        assert page.evaluate("() => Object.keys(localStorage).filter(k => k.includes('subsetSize'))") == []
        assert _kept(page) is None
        open_dataset(page, os.path.join(data, "large_a.zarr"))
        _wait_count(page, "30,000")
        assert _badge(page) == "All cells"
        assert not s.errors, s.errors
    finally:
        s.close()


def test_the_badge_with_the_size_in_effect_light_and_dark(stores):
    """The screenshots of the dataset bar on the small store with the size in effect (DATASET_SHOTS)."""
    base, data = stores
    for scheme in ("light", "dark"):
        s = Session(base, width=1280, height=800, scheme=scheme)
        page = s.page
        try:
            # the tab's size, then the reload of the tab (a fresh visit would start on the default)
            page.evaluate(f"() => sessionStorage.setItem('{KEY}' + location.origin + '|local', JSON.stringify({{size: {SIZE}}}))")
            page.reload()
            page.evaluate("() => window.annzarro.ready")
            open_dataset(page, os.path.join(data, "small.zarr"))
            _wait_count(page, "3,000")
            assert _badge(page) == "All cells (≤ 10,000)"
            # the badge is not cut: the whole note is visible
            fits = page.eval_on_selector("#subset-button", "e => e.scrollWidth <= e.clientWidth + 1")
            assert fits
            _shot(page, f"carry-small-{scheme}.png")
            assert not s.errors, s.errors
        finally:
            s.close()


# The read of a plot's coordinates fails as a browser out of memory does: the arrayBuffer of an obsm
# reply rejects with V8's RangeError while window.__oom is set
OOM = """window.__oom = true;
const read = Response.prototype.arrayBuffer;
Response.prototype.arrayBuffer = function () {
    if (window.__oom && /\\/data\\/obsm/.test(this.url)) return Promise.reject(new RangeError('Array buffer allocation failed'));
    return read.call(this);
};"""


def test_a_read_out_of_memory_says_so_and_offers_fewer_cells(stores):
    base, data = stores
    large = os.path.join(data, "large_a.zarr")
    x = {"type": "obsm", "key": "X_umap", "column": "0"}
    y = {"type": "obsm", "key": "X_umap", "column": "1"}
    plot = {"id": "cell-plot-M", "title": "umap", "x": x, "y": y, "z": None,
            "color": {"type": "obs", "key": "score", "column": ""}}
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-M"}],
              "controlState": {"cell-plot-M": False}, "panelConfigs": {"cell-plot-M": plot}}
    enc = base64.urlsafe_b64encode(json.dumps({"v": 1, "layout": layout}).encode()).decode().rstrip("=")
    s = Session(base, width=1280, height=800, init_script=OOM)
    page = s.page
    try:
        page.goto(f"{base}/?dataset_path={large}#view={enc}")
        wait_for_open(page, large)
        tile = '.tile[data-tile-id="cell-plot-M"]'
        place = page.wait_for_selector(f"{tile} .coverage-placeholder", timeout=60_000)
        text = place.inner_text()
        assert re.search(r"obsm\.X_umap\.\d: the browser ran out of memory \(30,000 cells\): "
                         r"Close a plot, or show fewer cells \(a smaller subset\), and try again\.", text), text
        assert "allocation" not in text, "the engine's words are not shown"
        assert page.locator(f"{tile} .coverage-placeholder__hints").count() == 0, "no hints about a missing embedding"
        assert page.locator(f"{tile} .coverage-placeholder [data-ps-action='subset']").count() == 1
        half = page.locator(f"{tile} .coverage-placeholder [data-ps-action='subset-half']")
        assert half.inner_text() == "Half the cells"
        if SHOTS:
            page.locator(tile).screenshot(path=os.path.join(SHOTS, "oom-placeholder.png"))

        # memory again: half the cells, a choice of size like any other
        page.evaluate("() => { window.__oom = false; }")
        half.click()
        _wait_count(page, "15,000 of 30,000")
        page.wait_for_function(f"""() => {{ const g = document.querySelector('{tile} .js-plotly-plot');
            return !!(g && g._fullData && g._fullData.length); }}""", timeout=60_000)
        assert page.locator(f"{tile} .coverage-placeholder").count() == 0
        assert _kept(page) == LARGE // 2, "half the cells is the size kept"
        assert not s.errors, s.errors
    finally:
        s.close()


THRESHOLD = 1_000
TINY, BIG = 500, 3_000


@pytest.fixture(scope="module")
def low_threshold(tmp_path_factory):
    """A server that subsamples above 1,000 cells to 1,000: 3,000-cell stores are 'large' on it."""
    _require()
    tmp = tmp_path_factory.mktemp("carry_low")
    data = tmp / "data"
    data.mkdir()
    for name, n in (("tiny.zarr", TINY), ("big_a.zarr", BIG), ("big_b.zarr", BIG)):
        _store(data / name, n)
    (tmp / "site.yaml").write_text(f"ui:\n  defaults:\n    subset_threshold: {THRESHOLD}\n    subset_size: {THRESHOLD}\n")
    base, proc = start(tmp, data, extra=("--config", str(tmp / "site.yaml")))
    yield base, str(data)
    proc.terminate()
    proc.wait(20)


def _choose_every_cell(page):
    """The dialog, as the user uses it: turn the subset on, tick every cell, Apply."""
    page.click("#subset-button")
    page.wait_for_selector(".modal.show #subset-apply", timeout=10_000)
    if not page.is_checked("#subset-enabled"):
        page.check("#subset-enabled")
    if not page.is_checked("#subset-n-all"):
        page.check("#subset-n-all")
    # Apply, or, when every cell would be far more than the ones shown, the growth question's own "Load all" (it applies the same spec)
    page.wait_for_function("() => ['subset-apply', 'subset-load-all'].some((id) => { const b = document.getElementById(id); return b && !b.hidden && !b.disabled; })")
    page.locator("#subset-apply:visible, #subset-load-all:visible").first.click()


def test_every_cell_is_carried_only_from_a_dataset_above_the_threshold(low_threshold):
    base, data = low_threshold
    tiny, big_a, big_b = (os.path.join(data, n) for n in ("tiny.zarr", "big_a.zarr", "big_b.zarr"))
    s = Session(base, width=1280, height=800)
    page = s.page
    try:
        # every cell on a store the server shows in full anyway: nothing is kept
        open_dataset(page, tiny)
        _wait_count(page, "500")
        _choose_every_cell(page)
        _wait_count(page, "500")
        assert _kept(page) is None
        # a large store opens on the server's default subset, not on every cell
        open_dataset(page, big_a)
        _wait_count(page, "1,000 of 3,000")

        # every cell on a large store: the intent is kept, and the next large store opens with every cell
        _choose_every_cell(page)
        _wait_count(page, "3,000")
        assert _kept(page) == "all"
        open_dataset(page, big_b)
        _wait_count(page, "3,000")
        # a small store, then every cell there again: the kept 'all' stays (it was chosen on a large store)
        open_dataset(page, tiny)
        _wait_count(page, "500")
        assert _kept(page) == "all"
        assert not s.errors, s.errors
    finally:
        s.close()
