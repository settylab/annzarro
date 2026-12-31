"""The subset filter travels with a dataset switch (keep-growth-guard S3), in a real browser.

Three synthetic stores: A, 300 cells with `cell_type` in {B, T, NK}; B, 400 cells with `cell_type` in {B, T} (no NK); C, 500 cells with no
`cell_type` at all. On A the user applies the filter `cell_type in {T, NK}` (every cell, in the subset dialog). Then:

- a switch to B opens on the filter as far as B allows (`in {T}`), and a toast says that NK is not in B (`Filter partly kept`);
- a switch to C keeps nothing (`Filter not kept`, no column cell_type there) and shows the default for C;
- the way back to A opens on the whole filter again, `in {NK, T}`: the intent is kept apart from the subset applied to the dataset;
- a reload of the page keeps the intent (it is in the tab's storage);
- a share link that names its own subset leaves the intent alone.

Needs Playwright with Chromium and a server with the `carry` feature of GET /data/subset; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import numpy as np
import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.subset_menu_helpers import tick_levels
from annzarro.tests.e2e.dsb_servers import Session, _require, start
from annzarro.tests.server.test_categorical_codes import _categorical
from annzarro.tests.server.test_focus_rows import _array, _dataframe
from annzarro.tests.ui_helpers import open_dataset
from annzarro.tests.zarr_compat import open_group

PLOT = "cell-plot-P"
OPEN_COUNT = "300"      # A, opened on every cell


def _store(path, n_obs, types):
    rng = np.random.default_rng(n_obs)
    root = open_group(str(path))
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    _array(root, "X", rng.random((n_obs, 3), dtype=np.float32))
    _array(root.create_group("obsm"), "X_umap", (rng.random((n_obs, 2)) * 2 - 1).astype(np.float32))
    _dataframe(root, "obs", [f"c{i}" for i in range(n_obs)], {"score": np.arange(n_obs, dtype=np.float64)})
    order = ["score"]
    if types:
        _categorical(root["obs"], "cell_type", np.arange(n_obs) % len(types), types)
        order.append("cell_type")
    root["obs"].attrs["column-order"] = order
    _dataframe(root, "var", [f"g{i}" for i in range(3)], {"mean": np.zeros(3)})


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("subset_carry")
    data = tmp / "data"
    data.mkdir()
    _store(data / "a.zarr", 300, ["B", "T", "NK"])
    _store(data / "b.zarr", 400, ["B", "T"])
    _store(data / "c.zarr", 500, None)
    base, proc = start(tmp, data)
    yield base, [str(data / f"{n}.zarr") for n in "abc"]
    proc.terminate()
    proc.wait(20)


def _link(base, store, **extra):
    plot = {"id": PLOT, "title": PLOT, "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None,
            "color": {"type": "none", "key": "", "column": ""}, "pointSize": 3, "pointOpacity": 1}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PLOT, "controlsVisible": True}],
                               "controlState": {PLOT: True}, "panelConfigs": {PLOT: plot}}, **extra}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{base}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


# what the header says is applied: the count and the tooltip (utils/subset.js describeSubset) name the cells and the filter
TITLE = "() => document.getElementById('cell-count').title"
COUNT = "() => document.getElementById('cell-count').textContent"
INTENT = "() => { const k = Object.keys(sessionStorage).find((x) => x.startsWith('annzarro.subsetSize:')); return k ? JSON.parse(sessionStorage.getItem(k)) : null; }"


def _filter_by_hand(page, values, size=None):
    """The user's own Apply: every cell (or `size` cells), with the filter `cell_type in {values}`."""
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible", timeout=10_000)
    if not page.is_checked("#subset-enabled"):
        page.check("#subset-enabled")
    if size is None:
        if not page.is_checked("#subset-n-all"):
            page.check("#subset-n-all")
    else:
        if page.is_checked("#subset-n-all"):
            page.uncheck("#subset-n-all")
        page.fill("#subset-n", str(size))
    page.click("#subset-add-condition")
    row = page.locator("#subset-conditions .subset-condition").first
    row.locator(".subset-col").select_option("cell_type")
    row = page.locator("#subset-conditions .subset-condition").first
    tick_levels(page, 0, on=[v.strip() for v in values.split(",")])
    page.wait_for_function("() => /pass the filter/.test(document.getElementById('subset-total').textContent)", timeout=15_000)
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.click("#subset-apply")
    page.wait_for_function("() => document.querySelector('#subset-button[aria-busy=\"true\"]') === null", timeout=30_000)


def _toast(page, title):
    page.wait_for_function("(t) => [...document.querySelectorAll('.notification .notification-title')].some((e) => e.textContent.trim() === t)",
                           arg=title, timeout=30_000)
    return page.evaluate("(t) => [...document.querySelectorAll('.notification')].find((n) => n.querySelector('.notification-title').textContent.trim() === t)"
                         ".querySelector('.notification-message').textContent", title)


def test_the_filter_travels_as_far_as_each_dataset_allows_and_comes_back_whole(stores):
    base, (a, b, c) = stores
    s = Session(base, width=1400, height=900)
    page = s.page
    try:
        page.goto(_link(base, a))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("(n) => document.getElementById('cell-count').textContent === n", arg=OPEN_COUNT, timeout=60_000)
        _filter_by_hand(page, "T, NK")
        assert page.evaluate(INTENT)["where"] == [{"col": "cell_type", "op": "in", "values": ["NK", "T"]}]
        assert "cell_type in {NK, T}" in page.evaluate(TITLE)

        # B has no NK: the filter is kept as far as B allows, and the toast says what was lost
        open_dataset(page, b)
        page.wait_for_function("() => document.getElementById('cell-count').title.includes('cell_type in {T}')", timeout=60_000)
        assert "NK" not in page.evaluate(TITLE).split("\n")[0]
        assert page.evaluate(COUNT) == "200 of 400", page.evaluate(COUNT)
        said = _toast(page, "Filter partly kept")
        assert "Kept: cell_type in {T}" in said and "Not in this dataset: NK (cell_type)" in said, said
        assert page.evaluate(INTENT)["where"][0]["values"] == ["NK", "T"], "the intent is not shrunk to what B applied"
        assert "filtered" in page.inner_text("#subset-button")

        # C has no cell_type: nothing is kept, and C shows the default
        open_dataset(page, c)
        said = _toast(page, "Filter not kept")
        assert "No column 'cell_type' here." in said and "500 of 500 cells" in said, said
        page.wait_for_function("() => document.getElementById('cell-count').textContent === '500'", timeout=60_000)
        title = page.evaluate(TITLE)
        assert title.startswith("Every cell is shown."), title
        assert "Your filter also names cell_type; it applies again on a dataset that has it." in title, title
        assert page.evaluate(INTENT)["where"][0]["values"] == ["NK", "T"]

        # back to A: the whole filter again
        open_dataset(page, a)
        page.wait_for_function("() => document.getElementById('cell-count').title.includes('cell_type in {NK, T}')", timeout=60_000)
        assert page.evaluate(COUNT) == "200 of 300", page.evaluate(COUNT)
        assert _toast(page, "Filter kept").startswith("cell_type in {NK, T}")

        # a reload keeps the intent (it is in the tab's storage); a link that names its own subset leaves it alone
        page.goto(_link(base, b, subset={"n": None, "seed": 0}))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => document.getElementById('cell-count').textContent.startsWith('400')", timeout=60_000)
        assert page.evaluate(INTENT)["where"][0]["values"] == ["NK", "T"]
        assert s.errors == [], s.errors
    finally:
        s.close()


WHERE_TNK = [{"col": "cell_type", "op": "in", "values": ["T", "NK"]}]


@pytest.mark.parametrize("how", ["browser", "api"])
def test_a_filter_that_a_link_applied_travels_too(stores, how):
    """The operator's report: a view that carries `subset.where` is opened, then the dataset is switched; the filter must follow like a hand-applied one."""
    base, (a, b, c) = stores
    s = Session(base, width=1400, height=900)
    page = s.page
    try:
        page.goto(_link(base, a, subset={"n": None, "seed": 0, "where": WHERE_TNK}))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => document.getElementById('cell-count').title.includes('cell_type in {NK, T}')", timeout=60_000)
        assert page.evaluate(INTENT)["where"] == [{"col": "cell_type", "op": "in", "values": ["NK", "T"]}], "the link's filter is the kept intent"
        if how == "browser":
            open_dataset(page, b)
        else:
            page.wait_for_function("() => !!(window.annzarro && window.annzarro.openDataset)")
            page.evaluate("p => { window.__opened = window.annzarro.openDataset(p); }", b)
            page.wait_for_function("() => document.getElementById('cell-count').title.includes('cell_type in {T}')", timeout=60_000)
        page.wait_for_function("() => document.getElementById('cell-count').title.includes('cell_type in {T}')", timeout=60_000)
        assert page.evaluate(COUNT) == "200 of 400", page.evaluate(COUNT)
        assert "Kept: cell_type in {T}" in _toast(page, "Filter partly kept")
        assert s.errors == [], s.errors
    finally:
        s.close()


def _open_dialog(page):
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible", timeout=10_000)
    page.wait_for_function("() => /pass the filter|cells/.test(document.getElementById('subset-total').textContent)", timeout=15_000)


def _apply_dialog(page):
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled", timeout=15_000)
    page.click("#subset-apply")
    page.wait_for_function("() => document.querySelector('#subset-button[aria-busy=\"true\"]') === null", timeout=30_000)


def test_editing_a_partly_applied_filter_keeps_what_the_dataset_lacks(stores):
    """The operator's report (s32): on B, where the filter applies in part, changing it must not erode the kept filter. The dialog lists what B lacks."""
    base, (a, b, c) = stores
    s = Session(base, width=1400, height=900)
    page = s.page
    try:
        page.goto(_link(base, a))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("(n) => document.getElementById('cell-count').textContent === n", arg=OPEN_COUNT, timeout=60_000)
        _filter_by_hand(page, "T, NK")
        open_dataset(page, b)
        page.wait_for_function("() => document.getElementById('cell-count').title.includes('cell_type in {T}')", timeout=60_000)

        # the dialog on B shows the part B lacks, ticked, in the block of the level lists
        _open_dialog(page)
        shown = page.locator("#subset-conditions .subset-levels__absent").count() and page.locator("#subset-conditions .subset-levels__absent").inner_text()
        if os.environ.get("S32_SHOT"):
            page.wait_for_function("() => getComputedStyle(document.getElementById('subset-modal-title').closest('.modal')).opacity === '1'")
            page.screenshot(path=os.environ["S32_SHOT"])

        # the user changes the applied part (T becomes B): NK stays in the intent
        row = page.locator("#subset-conditions .subset-condition").first
        tick_levels(page, 0, on=["B"], off=["T"])
        page.wait_for_function("() => /pass the filter/.test(document.getElementById('subset-total').textContent)", timeout=15_000)
        _apply_dialog(page)
        assert "cell_type in {B}" in page.evaluate(TITLE).split("\n")[0], page.evaluate(TITLE)
        assert page.evaluate(INTENT)["where"] == [{"col": "cell_type", "op": "in", "values": ["B", "NK"]}], page.evaluate(INTENT)

        # the dialog on B had shown the part B lacks, ticked, in the block of the level lists
        assert "Not in this dataset" in shown and "NK" in shown, shown

        # and it applies again where it exists
        open_dataset(page, a)
        page.wait_for_function("() => document.getElementById('cell-count').title.includes('cell_type in {B, NK}')", timeout=60_000)

        # forgetting the remembered value in the dialog on B is the user's own removal: it leaves the intent
        open_dataset(page, b)
        page.wait_for_function("() => document.getElementById('cell-count').title.includes('cell_type in {B}')", timeout=60_000)
        _open_dialog(page)
        page.locator("#subset-conditions .subset-levels__forget").first.click()
        assert page.locator("#subset-conditions .subset-levels__absent").count() == 0
        _apply_dialog(page)
        assert page.evaluate(INTENT)["where"] == [{"col": "cell_type", "op": "in", "values": ["B"]}], page.evaluate(INTENT)
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_condition_on_a_column_the_dataset_lacks_stays_when_another_is_added(stores):
    base, (a, b, c) = stores
    s = Session(base, width=1400, height=900)
    page = s.page
    try:
        page.goto(_link(base, a))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("(n) => document.getElementById('cell-count').textContent === n", arg=OPEN_COUNT, timeout=60_000)
        _filter_by_hand(page, "T, NK")
        open_dataset(page, c)
        page.wait_for_function("() => document.getElementById('cell-count').textContent === '500'", timeout=60_000)
        _open_dialog(page)
        block = page.locator("#subset-conditions .subset-levels__absent")
        block.wait_for(state="visible", timeout=10_000)
        assert "cell_type in {NK, T}" in block.inner_text(), block.inner_text()
        page.check("#subset-enabled")
        page.check("#subset-n-all")
        page.click("#subset-add-condition")
        row = page.locator("#subset-conditions .subset-condition").first
        row.locator(".subset-col").select_option("score")
        row = page.locator("#subset-conditions .subset-condition").first
        row.locator(".subset-op").select_option(">")
        row = page.locator("#subset-conditions .subset-condition").first
        row.locator(".subset-num").fill("100")
        page.wait_for_function("() => /pass the filter/.test(document.getElementById('subset-total').textContent)", timeout=15_000)
        _apply_dialog(page)
        cols = sorted(c["col"] for c in page.evaluate(INTENT)["where"])
        assert cols == ["cell_type", "score"], page.evaluate(INTENT)

        # Every cell (the switch off) is an explicit no filter: the dialog says it clears the kept part too, and it does
        _open_dialog(page)
        page.uncheck("#subset-enabled")
        assert "cleared too" in page.inner_text("#subset-dormant-note")
        _apply_dialog(page)
        assert "where" not in (page.evaluate(INTENT) or {}), page.evaluate(INTENT)
        assert s.errors == [], s.errors
    finally:
        s.close()


#: what the page packs for its address waits until `letGo` is called
HOLD_THE_ADDRESS = """() => { const Real = window.CompressionStream, gate = new Promise((go) => { window.letGo = go; });
    window.CompressionStream = class { constructor(format) {
        const wait = new TransformStream({ async transform(chunk, out) { await gate; out.enqueue(chunk); } });
        this.writable = wait.writable; this.readable = wait.readable.pipeThrough(new Real(format)); } }; }"""
TILE = f".tile[data-tile-id='{PLOT}']"


def test_the_kept_number_of_a_link_that_back_ended_does_not_reach_the_next_view(stores):
    """A link without a view opens on the kept number of cells. Back ends it before it opens: the view opened next names no cells and shows all."""
    base, (a, b, c) = stores
    s = Session(base, width=1300, height=900)
    page = s.page
    try:
        page.goto(_link(base, a))
        page.wait_for_function(f"() => ({COUNT})() === '300' && document.querySelector('.js-plotly-plot')?._fullLayout", timeout=60_000)
        page.evaluate("async () => { (await import('/static/js/utils/subset-carry.js')).saveKept(null, { size: 100 }); }")
        page.click(f"{TILE} .tile-split-h")
        page.wait_for_function("() => (history.state || {}).azIdx === 1", timeout=20_000)
        page.evaluate(HOLD_THE_ADDRESS)
        page.click(f"{TILE} .tile-close")
        page.wait_for_selector(TILE, state="detached", timeout=20_000)
        page.click("#btn-open-link")
        page.fill("#open-link-field", _link(base, b).split("#")[0])
        page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=30_000)
        page.click("#open-link-open")
        waits.expect_stays(lambda: page.evaluate(COUNT) == "300", "the case: the link waits for the entry of the view before it, which is held", page=page, seconds=2)
        page.go_back()
        page.evaluate("() => window.letGo()")
        # the change was on its way to the history: it is written as its entry, and Back shows that one
        page.wait_for_function("() => (history.state || {}).azIdx === 2", timeout=20_000)
        waits.expect_stays(lambda: page.evaluate(COUNT) == "300" and "a.zarr" in page.inner_text("#dataset-button"),
                           "the case: Back ended the link, so its dataset must not open", page=page, seconds=2)
        page.click("#btn-open-link")
        page.fill("#open-link-field", _link(base, c))
        page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=30_000)
        page.click("#open-link-open")
        page.wait_for_function("() => /^\\s*c\\.zarr/.test(document.getElementById('dataset-button').textContent)"
                               " && /\\d/.test(document.getElementById('cell-count').textContent)", timeout=60_000)
        assert page.evaluate(COUNT) == "500", "every cell of the view opened next"
        assert s.errors == [], s.errors
    finally:
        s.close()
