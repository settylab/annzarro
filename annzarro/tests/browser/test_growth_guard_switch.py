"""The growth guard asks before a dataset switch loads many more cells than are shown (keep-growth-guard S4), in a real browser.

Three synthetic stores and a server whose subset threshold is 500 cells, default size 200, large-plot mode above 1,500 points:
A, 600 cells with `cell_type` in {B, T, NK}; B, 800 cells with {B, T}; C, 2,000 cells with no `cell_type`.

On A the user applies `cell_type in {T, NK}` for every cell (400 cells, kept size "all": A has more cells than the threshold). Switching to B keeps
`in {T}` (400 cells: no question). Switching to C would show all 2,000 (the filter has no column there, the kept size is "all"): 5 times what is
shown and a move into large-plot mode, so a question comes BEFORE anything loads, with the filter's loss in its words and three choices:

- Load 1,000 cells: a subsample at the round size just above the 400 shown (never fewer than shown, at least 1,000), kept as the size, no second toast;
- Stay on B: nothing changes, no history entry, nothing of C was read;
- Load all 2,000 cells: every cell, in large-plot mode.

Also: a switch that stays under the line asks nothing, and a pre-flight that fails (503 read_busy) says "Filter not checked" and switches size-only.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import urllib.parse

import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.test_subset_filter_carry import (COUNT, INTENT, PLOT, _filter_by_hand, _link, _store, _toast)
from annzarro.tests.e2e.dsb_servers import Session, _require, start
from annzarro.tests.ui_helpers import dataset_state, open_dataset, start_open_dataset

ASK = ".notification-ask"


def _holds(condition, message):
    """For `waits.expect_stays`: raise AssertionError(message) unless the condition holds."""
    if not condition:
        raise AssertionError(message)
    return True


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("growth_guard")
    data = tmp / "data"
    data.mkdir()
    _store(data / "a.zarr", 600, ["B", "T", "NK"])
    _store(data / "b.zarr", 800, ["B", "T"])
    _store(data / "c.zarr", 2000, None)
    cfg = tmp / "guard.yaml"
    cfg.write_text("ui:\n  defaults:\n    subset_threshold: 500\n    subset_size: 200\n    large_plot_points: 1500\n")
    base, proc = start(tmp, data, extra=("--config", str(cfg)))
    yield base, [str(data / f"{n}.zarr") for n in "abc"]
    proc.terminate()
    proc.wait(20)


def _on_filtered_b(stores, size=None):
    """A session on dataset B, filtered by hand on A first (kept size "all", or `size` cells)."""
    base, (a, b, c) = stores
    s = Session(base, width=1400, height=900)
    page = s.page
    try:
        page.goto(_link(base, a))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        # A has more cells than the threshold: it opens on the server's default subset of 200
        page.wait_for_function("() => document.getElementById('cell-count').textContent === '200 of 600'", timeout=60_000)
        _filter_by_hand(page, "T, NK", size=size)
    except BaseException:
        s.close()
        raise
    return s, page, (a, b, c)


def _cell_reads(page, store):
    """A counter of the requests for the cells of `store`."""
    reads = []
    needle = urllib.parse.quote(store, safe="/")
    page.on("request", lambda r: reads.append(r.url) if "/data/cells" in r.url and (needle in r.url or urllib.parse.quote(store, safe="") in r.url) else None)
    return reads


def _question(page):
    page.wait_for_selector(ASK, timeout=30_000)
    return {"title": page.inner_text(f"{ASK} .notification-title"), "message": page.inner_text(f"{ASK} .notification-message"),
            "buttons": page.eval_on_selector_all(f"{ASK} button[data-action]", "els => els.map(e => [e.dataset.action, e.textContent.trim(), e.disabled])")}


def _to_b_then_ask_for_c(stores):
    s, page, (a, b, c) = _on_filtered_b(stores)
    open_dataset(page, b)
    page.wait_for_function("() => document.getElementById('cell-count').textContent === '400 of 800'", timeout=60_000)
    waits.expect_stays(lambda: _holds(page.locator(ASK).count() == 0, "asked for B"),
                       "B shows 400 cells, as many as before: nothing to ask", page=page)
    reads = _cell_reads(page, c)
    page.evaluate("() => { window.__navs = history.length; }")
    start_open_dataset(page, c)
    return s, page, (a, b, c), reads


@pytest.mark.parametrize("pick", ["subsample", "stay", "all"])
def test_a_switch_that_grows_the_cells_asks_first_and_each_choice_does_what_it_says(stores, pick):
    s, page, (a, b, c), reads = _to_b_then_ask_for_c(stores)
    try:
        q = _question(page)
        assert q["title"] == "Load 2,000 cells?", q
        assert "would show 2,000 cells; you see 400 now." in q["message"] and "No column 'cell_type' here." in q["message"], q
        assert "Above 1.5k points Cell Plots use large-plot mode" in q["message"], q
        keys = [k for k, _, _ in q["buttons"]]
        assert keys == ["all", "subsample", "stay"], q
        labels = {k: t for k, t, _ in q["buttons"]}
        assert labels["all"] == "Load all 2,000 cells" and labels["subsample"] == "Load 1,000 cells" and labels["stay"].startswith("Stay on "), labels
        assert page.locator(f"{ASK} .btn-primary").get_attribute("data-action") == "subsample", "a large plot: the subsample leads"
        # before the answer nothing of C was read, and the dataset open is still B
        assert dataset_state(page)["path"] == b and page.evaluate(COUNT) == "400 of 800"
        assert reads == [], reads
        page.click(f"{ASK} button[data-action='{pick}']")
        if pick == "subsample":
            page.wait_for_function("() => document.getElementById('cell-count').textContent === '1,000 of 2,000'", timeout=60_000)
            assert page.evaluate(INTENT)["size"] == 1000, "the kept size is the subsample: later datasets open on it"
            waits.expect_stays(lambda: _holds("Filter not kept" not in page.inner_text("#notification-container"), "second toast"),
                               "the question already said what the filter lost", page=page)
        elif pick == "stay":
            waits.expect_stays(lambda: _holds(dataset_state(page)["path"] == b and page.evaluate(COUNT) == "400 of 800" and not reads, "moved"),
                               "Stay: B stays open and C is not read", page=page)
            assert page.evaluate("() => history.length") == page.evaluate("() => window.__navs"), "a cancelled switch adds no history entry"
            assert page.evaluate(INTENT)["size"] == "all", "the intent is untouched"
        else:
            page.wait_for_function("() => document.getElementById('cell-count').textContent === '2,000'", timeout=60_000)
            page.wait_for_function("(id) => { const gd = document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`); return !!gd && gd.__isLarge === true; }",
                                   arg=PLOT, timeout=60_000)
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_pre_flight_that_fails_says_so_and_switches_with_the_size_only(stores):
    s, page, (a, b, c) = _on_filtered_b(stores, size=300)
    try:
        assert page.evaluate(INTENT)["size"] == 300
        def busy(route):
            route.fulfill(status=503, content_type="application/json", headers={"Retry-After": "1"},
                          body='{"error": "The server is busy reading other datasets.", "reason": "read_busy"}')
        page.route(lambda url: "/data/subset" in url and "carry=1" in url, busy)
        open_dataset(page, b)
        said = _toast(page, "Filter not checked")
        assert "Showing the default for this dataset." in said, said
        page.wait_for_function("() => document.getElementById('cell-count').textContent === '300 of 800'", timeout=60_000)
        waits.expect_stays(lambda: _holds(page.locator(ASK).count() == 0, "asked"), "300 cells: nothing to ask", page=page)
        assert page.evaluate(INTENT)["where"][0]["values"] == ["NK", "T"], "the intent keeps its filter for the next switch"
        assert s.errors == [], s.errors
    finally:
        s.close()
