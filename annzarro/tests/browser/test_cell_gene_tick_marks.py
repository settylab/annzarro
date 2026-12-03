"""Tick marks in the Cell-Gene Plot's Plot Options (operator, 2026-12-02: "Toggling Tick marks in the cell-gene plot does not
seem to do anything").

The plot's 2D axes (Dots, Heatmap, Box, Violin) draw their tick marks on their own, and the option only ever added
`ticks: 'outside'` when ticked, so unticking it changed nothing. The option is now on by default in 2D (what the plots have
always drawn) and off draws no tick marks, in every 2D mode; the 3D scene (no ticks by default) keeps its own.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, _open, _plot, _sig, _drawn, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

TICKS = """(s) => { const L = document.querySelector(s + ' .cgene-plot')._fullLayout;
  return ['xaxis', 'yaxis'].map(k => L[k].ticks || ''); }"""


def _plot_of(mode, **extra):
    return {P: _plot(mode=mode, cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], **extra),
            S1: _sig(S1, "Markers", GENES[0:3])}


@pytest.mark.parametrize("mode", ["dots", "heatmap", "box", "violin"])
def test_the_tick_marks_switch_turns_the_2d_ticks_off_and_on(page, served, mode):
    _open(page, served, _plot_of(mode), open_ids=(P, S1))
    _drawn(page)
    assert page.evaluate(TICKS, TP) == ["outside", "outside"], "tick marks are on by default, as the plot always drew them"
    page.click(f"{TP} .cgene-options-btn")
    box = "[data-popover='plot-options'] [data-option='tickMarks']"
    page.wait_for_selector("[data-popover='plot-options'] details[data-section='axes']")
    if not page.locator(box).is_visible():
        page.click("[data-popover='plot-options'] details[data-section='axes'] > summary")
    page.wait_for_selector(box)
    assert page.is_checked(box)
    page.uncheck(box)
    until(page, "(a) => { const L = document.querySelector(a[0] + ' .cgene-plot')._fullLayout; return !L.xaxis.ticks && !L.yaxis.ticks; }", [TP], timeout=30)
    page.check(box)
    until(page, "(a) => { const L = document.querySelector(a[0] + ' .cgene-plot')._fullLayout; return L.xaxis.ticks === 'outside' && L.yaxis.ticks === 'outside'; }", [TP], timeout=30)


def test_a_link_with_tick_marks_off_opens_without_them(page, served):
    _open(page, served, _plot_of("dots", look={"tickMarks": False}), open_ids=(P, S1))
    _drawn(page)
    assert page.evaluate(TICKS, TP) == ["", ""]
