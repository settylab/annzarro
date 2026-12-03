"""The growth question's "Don't ask again in this session" tick (keep-growth-guard S4, the tick box), in a real browser.

Stores: A 600 cells, D and F 1,300 cells each, E 2,000 cells; threshold 500, default size 200, large-plot mode above 1,500 points. On A the user
shows every cell (kept size "all"). A switch to D shows 1,300: 2.2 times as many, still a regular plot: only the ratio asks. Ticking the box on
that question and loading all makes the next such switch (A to F) load unasked. A switch to E crosses into large-plot mode, which still asks, and
a reload forgets the tick: the ratio asks again.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.test_growth_guard_switch import ASK, _holds, _question
from annzarro.tests.browser.test_subset_filter_carry import COUNT, INTENT, PLOT, _link, _store
from annzarro.tests.e2e.dsb_servers import Session, _require, start
from annzarro.tests.ui_helpers import open_dataset, start_open_dataset


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("growth_guard_skip")
    data = tmp / "data"
    data.mkdir()
    for name, n in (("a", 600), ("d", 1300), ("f", 1300), ("e", 2000)):
        _store(data / f"{name}.zarr", n, None)
    cfg = tmp / "guard.yaml"
    cfg.write_text("ui:\n  defaults:\n    subset_threshold: 500\n    subset_size: 200\n    large_plot_points: 1500\n")
    base, proc = start(tmp, data, extra=("--config", str(cfg)))
    yield base, {n: str(data / f"{n}.zarr") for n in "adfe"}
    proc.terminate()
    proc.wait(20)


def _count(page, text):
    page.wait_for_function("(t) => document.getElementById('cell-count').textContent === t", arg=text, timeout=60_000)


def _all_cells_of_a(page, base, a):
    page.goto(_link(base, a))
    page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
    _count(page, "200 of 600")
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible", timeout=10_000)
    page.check("#subset-n-all")
    # 600 cells are three times the 200 shown: the dialog asks, and the user takes them all
    page.wait_for_selector("#subset-load-all:visible", timeout=15_000)
    page.click("#subset-load-all")
    _count(page, "600")
    assert page.evaluate(INTENT)["size"] == "all"


def _asks(page, store, ticked=False):
    start_open_dataset(page, store)
    q = _question(page)
    if ticked:
        page.check("#growth-skip")
    return q


def test_ticking_stops_the_ratio_question_but_not_a_move_into_large_plot_mode_and_a_reload_asks_again(stores):
    base, p = stores
    s = Session(base, width=1400, height=900)
    page = s.page
    try:
        _all_cells_of_a(page, base, p["a"])
        # the ratio alone asks, with the box offered
        q = _asks(page, p["d"], ticked=True)
        assert q["title"] == "Load 1,300 cells?" and "Above 1.5k points" not in q["message"], q
        page.click(f"{ASK} button[data-action='all']")
        _count(page, "1,300")
        # back to A (fewer cells: nothing to ask), then F: the same ratio, now unasked
        open_dataset(page, p["a"])
        _count(page, "600")
        waits.expect_stays(lambda: _holds(page.locator(ASK).count() == 0, "asked going down"), "A shows fewer cells", page=page)
        open_dataset(page, p["f"])
        _count(page, "1,300")
        waits.expect_stays(lambda: _holds(page.locator(ASK).count() == 0, "asked after the tick"), "the tick suppresses the ratio question", page=page)
        # a move into large-plot mode still asks (from 1,300 to 2,000)
        q = _asks(page, p["e"])
        assert q["title"] == "Load 2,000 cells?" and "Above 1.5k points" in q["message"], q
        page.click(f"{ASK} button[data-action='stay']")
        _count(page, "1,300")
        # a reload forgets the tick
        page.reload()
        open_dataset(page, p["a"])
        _count(page, "600")
        q = _asks(page, p["d"])
        assert q["title"] == "Load 1,300 cells?", q
        assert s.errors == [], s.errors
    finally:
        s.close()
