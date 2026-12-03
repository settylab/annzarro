"""The growth guard in the subset dialog (keep-growth-guard S5), in a real browser.

One synthetic store of 2,000 cells and a server whose subset threshold is 500 cells, default size 200, large-plot mode above 1,500 points. It opens
on 200 cells. In the dialog, switching the subset off (or ticking "All") would show 2,000: ten times what is shown and a move into large-plot mode,
so the footer's Apply becomes two buttons, `Load all 2,000 cells` and `Load 200 instead`, and the dialog says what the user sees now. A size chosen
as a number (a preset chip, the Cells box) is explicit: plain Apply, applied unasked.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.test_growth_guard_switch import ASK, _holds
from annzarro.tests.browser.test_subset_filter_carry import COUNT, INTENT, PLOT, _link, _store
from annzarro.tests.e2e.dsb_servers import Session, _require, start

ALL = "#subset-load-all"
SAMPLE = "#subset-load-sample"
APPLY = "#subset-apply"


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("growth_guard_dialog")
    data = tmp / "data"
    data.mkdir()
    _store(data / "c.zarr", 2000, None)
    cfg = tmp / "guard.yaml"
    cfg.write_text("ui:\n  defaults:\n    subset_threshold: 500\n    subset_size: 200\n    large_plot_points: 1500\n")
    base, proc = start(tmp, data, extra=("--config", str(cfg)))
    yield base, str(data / "c.zarr")
    proc.terminate()
    proc.wait(20)


def _open_dialog_on_c(stores):
    base, c = stores
    s = Session(base, width=1400, height=900)
    page = s.page
    try:
        page.goto(_link(base, c))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => document.getElementById('cell-count').textContent === '200 of 2,000'", timeout=60_000)
        page.click("#subset-button")
        page.wait_for_selector(APPLY, state="visible", timeout=10_000)
    except BaseException:
        s.close()
        raise
    return s, page


def _switch_off(page):
    page.uncheck("#subset-enabled")
    page.wait_for_selector(f"{ALL}:visible", timeout=15_000)


def _buttons(page):
    return page.eval_on_selector_all(
        f"{APPLY}, {ALL}, {SAMPLE}", "els => els.filter(e => !e.hidden).map(e => [e.id, e.textContent.trim(), e.disabled, e.className])")


def test_switching_the_subset_off_asks_in_the_dialog_with_two_buttons(stores):
    s, page = _open_dialog_on_c(stores)
    try:
        _switch_off(page)
        shown = {i: (t, d, c) for i, t, d, c in _buttons(page)}
        assert sorted(shown) == ["subset-load-all", "subset-load-sample"], shown
        assert shown["subset-load-all"][0] == "Load all 2,000 cells", shown
        assert shown["subset-load-sample"][0] == "Load 200 instead", shown
        assert "btn-primary" in shown["subset-load-sample"][2].split() and "btn-outline-primary" in shown["subset-load-all"][2].split(), \
            "a large plot: the subsample leads"
        said = page.inner_text("#subset-guard")
        assert "You see 200 cells now." in said and "Above 1.5k points Cell Plots use large-plot mode" in said, said
        assert page.locator(ASK).count() == 0, "inline: no second dialog"
        assert s.errors == [], s.errors
    finally:
        s.close()


@pytest.mark.parametrize("pick", ["all", "sample"])
def test_each_button_applies_what_it_says(stores, pick):
    s, page = _open_dialog_on_c(stores)
    try:
        _switch_off(page)
        page.click(ALL if pick == "all" else SAMPLE)
        if pick == "all":
            page.wait_for_function("() => document.getElementById('cell-count').textContent === '2,000'", timeout=60_000)
            page.wait_for_function("(id) => { const gd = document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`); return !!gd && gd.__isLarge === true; }",
                                   arg=PLOT, timeout=60_000)
        else:
            page.wait_for_selector("#subset-modal:not(.show)", state="attached", timeout=15_000)
            waits.expect_stays(lambda: _holds(page.evaluate(COUNT) == "200 of 2,000", "count moved"), "the subsample is the 200 cells", page=page)
            assert page.evaluate(INTENT)["size"] == 200, "the kept size is the subsample"
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_size_chosen_as_a_number_is_applied_unasked(stores):
    s, page = _open_dialog_on_c(stores)
    try:
        _switch_off(page)
        # a chip is a number the user chose: the question goes and plain Apply returns
        chip = page.locator("button.subset-preset:not([disabled])").first
        n = int(chip.get_attribute("data-n"))
        chip.click()
        page.wait_for_selector(f"{APPLY}:visible", timeout=15_000)
        page.wait_for_function("() => !document.getElementById('subset-apply').disabled", timeout=15_000)
        assert [i for i, *_ in _buttons(page)] == ["subset-apply"], _buttons(page)
        assert page.locator("#subset-guard").is_hidden()
        page.click(APPLY)
        page.wait_for_function("(n) => document.getElementById('cell-count').textContent === `${n.toLocaleString('en-US')} of 2,000`", arg=n, timeout=60_000)
        assert page.locator(ASK).count() == 0
        assert s.errors == [], s.errors
    finally:
        s.close()
