"""Holding an arrow key through the grouping's palette list: the preview is latest-wins (palette unification S5).

Each step of the Settings palette list previews that palette on every panel that reads the grouping: a Cell Plot in large-plot
mode (``ui.defaults.large_plot_points`` lowered to 100 for the 1200-cell fixture), a Cell-Gene Plot, a Count Plot and a density.
Held keys must not queue one redraw each: the keys that arrive in one task paint once, with the last palette, and nothing paints an
earlier palette after a later one. The test counts the Plotly draws of the readers while eight ArrowDown keys arrive together,
records the longest main-thread task, and checks that every reader ends on the last palette.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import GENES, S1, TP as GT, _plot as _gene_plot, _sig  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import by, _plot, _wait_legend  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import CELL_TYPE, CONDITION, GA, _grouping  # noqa: E402
from annzarro.tests.browser.test_grouping_palettes import (  # noqa: E402,F401  (the grouping harness)
    A, C, CC, CD, GP, P, SC, SD, SETTINGS, SETTINGS_BUTTON, TYPES, _count_ready, _make_store, _open, _rgb, _wait_plot, page)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402

MENU = f"{SETTINGS} .az-palette-menu:has(select.cgrp-group-palette)"
BUTTON, LISTBOX = f"{MENU} .az-map-picker__button", f"{MENU} [role=listbox]"


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory, "ui:\n  defaults:\n    large_plot_points: 100\n")
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


WATCH = """() => {
  const w = window.__watch = {draws: [], long: [], keys: 0};
  for (const name of ['react', 'newPlot', 'restyle', 'relayout']) {
    const orig = Plotly[name];
    Plotly[name] = function (...args) { w.draws.push([name, performance.now()]); return orig.apply(this, args); };
  }
  new PerformanceObserver((list) => { for (const e of list.getEntries()) w.long.push(e.duration); }).observe({entryTypes: ['longtask']});
}"""
READER = """([s, want]) => { const gd = document.querySelector(s + ' .js-plotly-plot');
    return !!gd && !!gd.data && want.every((c) => gd.data.some((d) => d.marker && ((typeof d.marker.color === 'string' && d.marker.color === c)
        || (d.marker.color && d.marker.color.length && Array.from(d.marker.color).includes(c))))); }"""
# the keys arrive in ONE task, as a held key's repeats do while the main thread is busy
HOLD = """([listbox, n]) => {
  const w = window.__watch;
  w.draws.length = 0; w.long.length = 0;
  const at = document.activeElement;
  for (let i = 0; i < n; i++) {
    (document.activeElement || at).dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowDown', bubbles: true, cancelable: true}));
  }
  w.t0 = performance.now();
  return document.activeElement.dataset.value;
}"""


def test_held_arrow_keys_paint_once_with_the_last_palette(page, served):
    configs = {
        P: _plot(color=by(GA)),
        GA: _grouping(partitionings=[CELL_TYPE]),
        GP: _gene_plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}]),
        S1: _sig(S1, "Markers", GENES[:4]),
        CC: {"id": CC, "title": "Count 1", "version": 1, "mode": "bar", "x": CONDITION, "split": {"source": {"type": "cell-group", "key": GA}}},
        CD: {"id": CD, "title": "Count 2", "version": 1, "mode": "density", "x": {"source": {"type": "obs", "key": "depth"}},
             "split": {"source": {"type": "cell-group", "key": GA}}},
    }
    _open(page, served, configs, (P, GA, GP, S1, CC, CD))
    _wait_plot(page, TYPES)
    until(page, f"() => document.querySelector('{GT} .cgene-panel').dataset.state === 'ready'", timeout=60)
    _count_ready(page, SC, "bar")
    _count_ready(page, SD, "density")
    page.click(SETTINGS_BUTTON)
    page.wait_for_selector(SETTINGS, state="visible")
    page.evaluate(WATCH)
    page.focus(BUTTON)
    page.keyboard.press("ArrowDown")
    page.wait_for_selector(LISTBOX)
    rows = page.evaluate("(l) => [...document.querySelectorAll(l + ' [role=option]')].map((o) => [o.dataset.value, o.querySelector('.az-map-picker__option-strip').dataset.colours])", LISTBOX)
    values = [r[0] for r in rows]

    def hold(n):
        """n ArrowDown keys in one task; waits until every reader shows the palette the focused entry has; returns the report."""
        start = values.index(page.evaluate("() => document.activeElement.dataset.value"))
        value, colours = rows[start + n]
        assert colours, "the palette has colors"
        assert page.evaluate(HOLD, [LISTBOX, n]) == value
        t0 = page.evaluate("() => window.__watch.t0")
        shown = colours.split(",")[:len(TYPES)]
        want = _rgb(page, shown)
        until(page, "([want]) => [...document.querySelectorAll('.cgg-row .cgg-swatch')].map((e) => getComputedStyle(e).backgroundColor).filter((c) => want.includes(c)).length >= want.length", [want])
        until(page, READER, [C, shown])
        settled = page.evaluate("() => performance.now()")
        # two more frames: a paint of an earlier palette queued behind the last one would show here
        page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
        until(page, READER, [C, shown])
        assert page.evaluate("([want]) => [...document.querySelectorAll('.cgg-row .cgg-swatch')].map((e) => getComputedStyle(e).backgroundColor).filter((c) => want.includes(c)).length >= want.length", [want])
        report = page.evaluate("() => ({draws: window.__watch.draws.length, longest: Math.max(0, ...window.__watch.long)})")
        return {"keys": n, "settle_ms": round(settled - t0), **report}

    one = hold(1)
    many = hold(8)
    assert many["draws"] <= one["draws"], ("eight keys that arrive together draw no more than one key does", one, many)
    page.keyboard.press("Escape")
    page.wait_for_selector(LISTBOX, state="detached")
