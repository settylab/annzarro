"""The Cell-Gene Plot's size legend starts at a clearly visible dot (operator, 2026-11-30): its first entry is the value whose dot first
reaches the legend's smallest dot (4 px unless Plot Options says otherwise), found on the same size scale the dots draw at; the dots in
the plot keep their sizes. The Count Plot has no size legend.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_options import _open_options, _option  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, _open, _plot, _sig, _drawn, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

SIG = _sig(S1, "B cell markers", GENES[0:6])


def _open_plot(page, served, **fields):
    _open(page, served, {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], **fields), S1: SIG})
    _drawn(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)


def _legend(page):
    return page.evaluate("""(s) => { const t = document.querySelector(s + ' .cgene-plot').data.find(d => d.name === 'size legend');
        return { text: Array.from(t.text), size: Array.from(t.marker.size) }; }""", TP)


def _dots(page):
    return page.evaluate("(s) => Array.from(document.querySelector(s + ' .cgene-plot').data[0].marker.size)", TP)


def test_the_legend_starts_at_a_dot_of_4_px_and_the_plots_dots_are_unchanged(page, served):
    _open_plot(page, served)
    legend = _legend(page)
    # the plot's smallest dot is 3 px: the first reference dot, as the legend draws it, is the first value that is 4 px wide
    assert abs(legend["size"][0] - 4) < 1e-6 and all(d >= 4 - 1e-6 for d in legend["size"]), legend
    assert float(legend["text"][0]) > 0
    dots = _dots(page)
    _open_plot(page, served, legendDotMin=1)
    assert _dots(page) == dots, "the setting changes the legend only"
    assert float(_legend(page)["text"][0]) < float(legend["text"][0]), "with the minimum under the smallest dot the legend starts at the data's smallest value"


def test_raising_the_setting_in_plot_options_moves_the_first_entry_up_and_a_link_without_it_is_the_4_px_default(page, served):
    _open_plot(page, served)
    absent = _legend(page)
    _open_plot(page, served, legendDotMin=4)
    assert _legend(page) == absent, "an old link with no key is the 4 px default"
    _open_options(page)
    box = _option("legendDotMin")
    page.wait_for_selector(box)
    assert page.input_value(box) == "4"
    page.fill(box, "9")
    page.press(box, "Tab")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().legendDotMin === 9", P)
    until(page, "([s, first]) => { const t = document.querySelector(s + ' .cgene-plot').data.find(d => d.name === 'size legend'); return Number(t.text[0]) > first; }", [TP, float(absent["text"][0])])
    assert abs(_legend(page)["size"][0] - 9) < 1e-6


def test_the_count_plot_has_no_size_legend(page, served):
    from annzarro.tests.browser import test_cell_count_panel as cc
    cc._open(page, served, {cc.CC: cc._count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION)})
    cc._drawn(page, "bar")
    assert page.evaluate("(s) => document.querySelector(s + ' .ccnt-plot').data.some(d => d.name === 'size legend')", cc.S) is False


def test_in_3d_the_size_legend_rows_of_plot_options_are_greyed_with_the_reason_as_their_title(page, served):
    _open_plot(page, served, view="3d")
    _open_options(page)
    for name in ("sizeLegend", "sizeTitle", "legendDotMin"):
        box = _option(name)
        page.wait_for_selector(box, state="attached")
        assert page.is_disabled(box), name
        assert page.get_attribute(box, "title") == "Not drawn in 3D.", name
    # the same rows are live in 2D
    _open_plot(page, served)
    _open_options(page)
    for name in ("sizeLegend", "sizeTitle", "legendDotMin"):
        assert not page.is_disabled(_option(name)), name
