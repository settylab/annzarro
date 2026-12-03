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
    for name in ("sizeLegend", "sizeTitle", "legendDotMin", "sizeCount", "sizeSpacing", "sizeOrientation"):
        box = _option(name)
        page.wait_for_selector(box, state="attached")
        assert page.is_disabled(box), name
        assert page.get_attribute(box, "title") == "Not drawn in 3D.", name
    # the same rows are live in 2D
    _open_plot(page, served)
    _open_options(page)
    for name in ("sizeLegend", "sizeTitle", "legendDotMin", "sizeCount", "sizeSpacing", "sizeOrientation"):
        assert not page.is_disabled(_option(name)), name


# --- the size legend's dots: count, spacing, orientation (design cellgene-box-legend-083 B, slice L2) ------------------

def _config_legend(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().legend || {}", P)


def _legend_points(page):
    """The size legend's dots and labels as drawn: centres and label boxes in screen px (getBoundingClientRect)."""
    return page.evaluate("""(s) => {
        const plot = document.querySelector(s + ' .cgene-plot');
        const t = plot.data.find(d => d.name === 'size legend');
        const sub = plot.querySelector('.subplot.' + t.xaxis + t.yaxis);
        const traces = Array.from(sub.querySelectorAll('.scatterlayer .trace'));
        const dots = traces.find(g => g.querySelectorAll('.points .point').length === t.text.length);
        const labels = traces.find(g => g.querySelectorAll('.textpoint').length === t.text.length);
        const box = (e) => { const r = e.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, cx: (r.left + r.right) / 2, cy: (r.top + r.bottom) / 2 }; };
        return { dots: Array.from(dots.querySelectorAll('.points .point')).map(box), labels: Array.from(labels.querySelectorAll('.textpoint text')).map(box) };
    }""", TP)


def test_typing_3_into_size_legend_dots_draws_three_and_one_undo_brings_back_the_automatic_legend(page, served):
    _open_plot(page, served)
    before = _legend(page)
    dots = _dots(page)
    _open_options(page)
    box = _option("sizeCount")
    page.wait_for_selector(box)
    assert page.input_value(box) == ""
    assert page.get_attribute(box, "placeholder") == str(len(before["text"])), "empty: the number drawn now"
    page.fill(box, "3")
    page.press(box, "Tab")
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').data.find(d => d.name === 'size legend').text.length === 3", TP)
    assert _config_legend(page).get("sizeCount") == 3
    three = _legend(page)
    # the range's end is kept; the start is the first value whose dot, as now drawn (1:N to fit three), is 4 px wide
    assert three["text"][-1] == before["text"][-1]
    assert abs(three["size"][0] - 4) < 1e-6 and float(three["text"][0]) < float(three["text"][1]), three
    assert _dots(page) == dots, "the plot's own dots do not move"
    page.click(f"{TP} .cgene-undo")
    until(page, "([s, n]) => document.querySelector(s + ' .cgene-plot').data.find(d => d.name === 'size legend').text.length === n", [TP, len(before["text"])])
    after = _legend(page)
    # the automatic legend again: its entries, and its dots as large as the plot's own (which may have moved by a px when the
    # pop-over's height changed the panel's layout)
    assert after["text"] == before["text"]
    assert all(abs(a - b) <= 0.02 * b for a, b in zip(after["size"], before["size"])), (after, before)
    assert "sizeCount" not in _config_legend(page)


def test_round_values_leave_labels_that_are_multiples_of_one_step(page, served):
    _open_plot(page, served)
    dots = _dots(page)
    _open_options(page)
    page.wait_for_selector(_option("sizeSpacing"))
    page.select_option(_option("sizeSpacing"), "round")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().legend || {}).sizeSpacing === 'round'", P)
    # redrawn: the labels are now round (every one a multiple of the first step)
    until(page, """(s) => { const v = document.querySelector(s + ' .cgene-plot').data.find(d => d.name === 'size legend').text.map(Number);
        const step = v[1] - v[0]; return v.length >= 2 && step > 0 && v.every((x) => Math.abs(x / step - Math.round(x / step)) < 1e-6); }""", TP)
    values = [float(v) for v in _legend(page)["text"]]
    step = values[1] - values[0]
    assert step > 0
    assert all(abs((v - values[0]) / step - i) < 1e-6 for i, v in enumerate(values)), values
    assert all(abs(v / step - round(v / step)) < 1e-6 for v in values), values
    assert _dots(page) == dots


def test_horizontal_puts_the_dots_on_one_line_with_labels_below_that_do_not_overlap(page, served):
    _open_plot(page, served)
    dots = _dots(page)
    _open_options(page)
    page.wait_for_selector(_option("sizeOrientation"))
    page.select_option(_option("sizeOrientation"), "horizontal")
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').data.some(d => d.name === 'size legend labels')", TP)
    drawn = _legend_points(page)
    centres = drawn["dots"]
    assert len(centres) >= 2
    assert max(c["cy"] for c in centres) - min(c["cy"] for c in centres) < 1, centres
    assert all(b["cx"] > a["cx"] for a, b in zip(centres, centres[1:])), centres
    labels = drawn["labels"]
    assert all(lab["top"] >= c["cy"] for lab, c in zip(labels, centres)), "each label below its dot"
    assert max(lab["cy"] for lab in labels) - min(lab["cy"] for lab in labels) < 1, "the labels on one line"
    assert all(abs(lab["cx"] - c["cx"]) < 1 for lab, c in zip(labels, centres)), "each label centred under its dot"
    assert all(b["left"] >= a["right"] for a, b in zip(labels, labels[1:])), labels
    assert _dots(page) == dots


def test_a_link_with_the_three_keys_opens_with_the_same_legend(page, served):
    _open_plot(page, served)
    _open_options(page)
    box = _option("sizeCount")
    page.wait_for_selector(box)
    page.fill(box, "4")
    page.press(box, "Tab")
    page.select_option(_option("sizeSpacing"), "area")
    page.select_option(_option("sizeOrientation"), "horizontal")
    until(page, "(id) => { const l = window.PanelManager.getPanel(id).getConfig().legend || {}; return l.sizeCount === 4 && l.sizeSpacing === 'area' && l.sizeOrientation === 'horizontal'; }", P)
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').data.some(d => d.name === 'size legend labels')", TP)
    set_here = _legend(page)
    _open_plot(page, served, legend={"sizeCount": 4, "sizeSpacing": "area", "sizeOrientation": "horizontal"})
    assert _legend(page) == set_here


def test_a_set_count_that_one_column_cannot_hold_wraps_into_columns_and_Columns_applies(page, served):
    """Operator, 2026-12-02: "when vertical, never more than 3 dots are displayed. Multi column is not used": a set count is drawn
    in full, in columns when the slot is short, and Legend layout's Columns is enabled for the size legend and lays it out."""
    _open_plot(page, served)
    _open_options(page)
    box = _option("sizeCount")
    page.wait_for_selector(box)
    page.fill(box, "10")
    page.press(box, "Tab")
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').data.find(d => d.name === 'size legend').text.length === 10", TP)
    drawn = page.evaluate("(s) => { const t = document.querySelector(s + ' .cgene-plot').data.find(d => d.name === 'size legend'); return { x: [...t.x], y: [...t.y] }; }", TP)
    assert len(set(drawn["x"])) > 1, "10 dots do not fit one column of the slot: they wrap into columns"
    # Columns of Legend layout is on for the size legend (there is no strip legend in this plot) and sets the columns of a count that fits
    cols = _option("legendColumns")
    page.wait_for_selector(cols, state="attached")
    assert page.is_enabled(cols), "Columns acts on the size legend"
