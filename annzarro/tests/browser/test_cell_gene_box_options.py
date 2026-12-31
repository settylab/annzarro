"""Box and Violin's Plot options, Values, clicks and CSV (cellgene-box-legend-083 A4), in a real browser.

The Boxes section's fields change the rendered marks through the pop-over; Box color is greyed with its reason under Group, over genes;
the Group legend draws the groups' colors; Gene labels and Group labels follow the axis the boxes are on; the controls a box cannot act
on are greyed with their reason; Values is Min and Max of the value axis; a click on a box focuses its gene; Download CSV holds the
numbers of the hover.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import csv
import io
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    GENES, P, S1, TP, _config, _drawn, _open, _plot, _sig, page, served,
)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

N_GENES = 4
N_GROUPS = 6


def _open_box(page, served, mode="box", genes=N_GENES, **extra):
    configs = {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], **{**extra, "mode": mode}),
               S1: _sig(S1, "Markers", GENES[0:genes])}
    _open(page, served, configs, open_ids=(P, S1))
    _drawn(page)
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && p.data.some((t) => t.name === 'boxes' || t.name === 'violins'); }", TP)


def _option(name, pop="plot-options"):
    return f"[data-popover='{pop}'] [data-option='{name}']"


def _open_options(page):
    if page.locator("[data-popover='plot-options']").count() == 0:
        page.click(f"{TP} .cgene-options-btn")
    page.wait_for_selector("[data-popover='plot-options']")


def _section(page, name):
    """Open a section of the pop-over (the sections after the first are closed)."""
    page.evaluate("(n) => { const d = document.querySelector(`[data-popover='plot-options'] details[data-section='${n}']`); if (d && !d.open) d.querySelector('summary').click(); }", name)


def _trace(page, name):
    return page.evaluate("([s, n]) => { const t = document.querySelector(s + ' .cgene-plot').data.find((d) => d.name === n); return t ? JSON.parse(JSON.stringify({ x: t.x, y: t.y, base: t.base, width: t.width, marker: t.marker, hovertext: t.hovertext })) : null; }", [TP, name])


def _set_range(page, option, value):
    """A range field: set the slider and tell the pop-over (a keyboard or pointer user does the same)."""
    page.evaluate("""([sel, v]) => { const el = document.querySelector(sel); el.value = String(v);
        el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); }""", [_option(option), value])


def _redrawn(page, check, arg=None):
    until(page, "([s, a]) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && (@F@)(p, a); }".replace("@F@", check), [TP, arg], timeout=30)


def test_the_boxes_section_is_there_and_each_field_changes_the_marks(page, served):
    _open_box(page, served)
    _open_options(page)
    heading = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='plot-options'] details > summary\")].map((s) => s.textContent.trim())")
    assert "Boxes" in heading, heading
    labels = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='plot-options'] [data-section='panel:box'] label\")].map((l) => l.textContent.trim())")
    assert any("Whiskers" in l for l in labels) and any("Points" in l for l in labels) and any("Box width" in l for l in labels), labels
    assert not page.locator(_option("boxInner")).is_visible(), "Violin only"
    width = _trace(page, "boxes")["width"]
    _set_range(page, "boxWidth", 0.3)
    _redrawn(page, "(p) => p.data.find((t) => t.name === 'boxes').width === 0.3")
    assert width == 0.7 and _config(page)["box"] == {"width": 0.3}
    _set_range(page, "boxOpacity", 0.9)
    _redrawn(page, "(p) => p.data.find((t) => t.name === 'boxes').marker.opacity === 0.9")
    page.select_option(_option("boxWhiskers"), "range")
    _redrawn(page, "(p) => (p.data.find((t) => t.name === 'boxes').hovertext[0] || '').indexOf('whisker') < 0")
    page.select_option(_option("boxPoints"), "all")
    _redrawn(page, "(p) => p.data.find((t) => t.name === 'points').y.length === %d" % (N_GENES * N_GROUPS))
    page.select_option(_option("boxPoints"), "none")
    _redrawn(page, "(p) => p.data.find((t) => t.name === 'points').y.length === 0")
    page.fill(_option("boxColor"), "#ff0000") if page.locator(_option("boxColor")).get_attribute("type") != "color" else page.evaluate(
        """(sel) => { const el = document.querySelector(sel); el.value = '#ff0000'; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); }""", _option("boxColor"))
    _redrawn(page, "(p) => new Set(p.data.find((t) => t.name === 'boxes').marker.color).has('#ff0000')")


def test_a_violin_has_the_inner_box_field_and_it_acts(page, served):
    _open_box(page, served, "violin")
    _open_options(page)
    assert page.locator(_option("boxInner")).count() == 1
    assert not page.locator(_option("boxPoints")).is_visible(), "a violin has its own Points"
    assert page.input_value(_option("violinPoints")) == "none"
    page.select_option(_option("violinPoints"), "all")
    _redrawn(page, "(p) => (p.data.find((t) => t.name === 'points') || { x: [] }).x.length === %d" % (N_GENES * N_GROUPS))
    page.uncheck(_option("boxInner"))
    _redrawn(page, "(p) => p.data.find((t) => t.name === 'inner box').x.length === 0")


def test_box_color_is_greyed_with_its_reason_under_group_over_genes_and_the_group_legend_draws_the_groups(page, served):
    _open_box(page, served, boxes="group_genes")
    _open_options(page)
    _section(page, "legend")
    assert page.locator(_option("boxColor")).is_disabled()
    assert page.get_attribute(_option("boxColor"), "title") == "Each box has its group's color."
    assert not page.locator(_option("groupLegend")).is_disabled()
    # colors never appear without a legend: the Group legend is on by default in Group, over genes, and Plot options turns it off and on again
    assert page.locator(_option("groupLegend")).is_checked()
    assert not page.locator(_option("legendColumns")).is_disabled()
    _redrawn(page, "(p) => p.data.some((t) => t.name === 'strip legend')")
    page.uncheck(_option("groupLegend"))
    _redrawn(page, "(p) => !p.data.some((t) => t.name === 'strip legend')")
    assert page.locator(_option("legendColumns")).is_disabled(), "the legend's layout waits for the legend"
    page.check(_option("groupLegend"))
    _redrawn(page, "(p) => p.data.some((t) => t.name === 'strip legend')")
    legend = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'strip legend').marker.color", TP)
    boxes = _trace(page, "boxes")["marker"]["color"]
    assert [c for c in legend if c != "rgba(0,0,0,0)"][:N_GROUPS] == boxes[:N_GROUPS], "the legend holds the groups' colors, in the boxes' order"
    assert not page.locator(_option("legendColumns")).is_disabled()


def test_the_controls_a_box_cannot_act_on_are_greyed_with_their_reason(page, served):
    _open_box(page, served)
    _open_options(page)
    for section in ("axes", "legend", "panel:annotations"):
        _section(page, section)
    for option in ("colorBar", "strips", "colorStrips", "totals", "colorTitle"):
        assert page.locator(_option(option)).is_disabled(), option
        assert page.get_attribute(_option(option), "title") == "Not drawn in Box and Violin.", option
    assert not page.locator(_option("geneLabels")).is_disabled()
    assert page.locator(_option("groupLabels")).is_disabled()
    assert page.get_attribute(_option("groupLabels"), "title") == "This axis is not drawn: each box holds the groups."
    page.uncheck(_option("geneLabels"))
    _redrawn(page, "(p) => p.layout.xaxis.showticklabels === false")
    page.fill(_option("valueTitle"), "Level")
    page.press(_option("valueTitle"), "Enter")
    _redrawn(page, "(p) => p.layout.yaxis.title.text === 'Level'")


def test_values_is_min_and_max_of_the_value_axis_only(page, served):
    _open_box(page, served)
    page.click(f"{TP} .cgene-color-btn")
    page.wait_for_selector("[data-popover='color']")
    headings = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='color'] details\")].filter((d) => !d.hidden).map((d) => d.querySelector('summary').textContent.trim())")
    assert headings == ["Value axis"], headings    # 0.8.3: the range is the value axis's, not a color range
    centre = page.locator("[data-popover='color'] [data-option='center']")
    assert not centre.is_visible()
    page.fill("[data-popover='color'] [data-option='max']", "9")
    page.fill("[data-popover='color'] [data-option='min']", "-1")
    page.press("[data-popover='color'] [data-option='min']", "Enter")
    _redrawn(page, "(p) => JSON.stringify(p.layout.yaxis.range) === '[-1,9]'")
    assert _config(page)["limits"] == [-1, 9]


def test_a_click_on_a_box_focuses_its_gene(page, served):
    _open_box(page, served)
    page.evaluate("(g) => import('/static/js/data-manager.js').then(m => m.DataManager.setFocusedGene(g))", GENES[-1])
    bars = _trace(page, "boxes")
    k = 1
    x, mid = bars["x"][k], bars["base"][k] + bars["y"][k] / 2
    point = page.evaluate("""([s, x, y]) => { const p = document.querySelector(s + ' .cgene-plot'); const L = p._fullLayout; const svg = p.querySelector('.main-svg').getBoundingClientRect();
        return [svg.left + L.xaxis._offset + L.xaxis.l2p(x), svg.top + L.yaxis._offset + L.yaxis.l2p(y)]; }""", [TP, x, mid])
    page.mouse.click(*point)
    until(page, "(g) => import('/static/js/data-manager.js').then(m => m.DataManager.getFocusedGene() === g)", GENES[k], timeout=30)


def test_download_csv_holds_the_numbers_of_the_hover(page, served):
    _open_box(page, served)
    hover = _trace(page, "boxes")["hovertext"]
    _open_options(page)
    with page.expect_download() as got:
        page.click("[data-popover='plot-options'] .cgene-export .cgene-csv-btn")
    rows = list(csv.reader(io.StringIO(open(got.value.path(), encoding="utf-8").read())))
    assert rows[0] == ["section", "box", "values", "no value", "min", "lower whisker", "q1", "median", "q3", "upper whisker", "max", "mean", "sd", "outliers"]
    assert len(rows) - 1 == N_GENES, "one line per box"
    assert [r[1] for r in rows[1:]] == GENES[0:N_GENES], "in the order drawn"
    for line, text in zip(rows[1:], hover):
        median = float(next(part.split("Median ")[1].split(" ")[0] for part in text.replace("<br>", " · ").split(" · ") if part.startswith("Median ")))
        assert abs(float(line[7]) - median) < 5e-4 * max(1, abs(median)), (line, text)


# ------------------------------------------------------------------ Values: the value axis's words, and a log scale for a box (0.8.3)

VALUES = "[data-popover='color']"
LOG = f"{VALUES} [data-option='valueLog']"
LOG_WHY = f"{VALUES} .cgene-log-why"


def _open_values(page):
    page.click(f"{TP} .cgene-color-btn")
    page.wait_for_selector(VALUES)


def test_values_in_box_names_the_value_axis_and_not_a_color_range(page, served):
    _open_box(page, served)
    _open_values(page)
    labels = page.evaluate("""(v) => ({ thumbs: [...document.querySelectorAll(v + " input[data-thumb]")].filter((i) => i.offsetParent !== null).map((i) => i.getAttribute('aria-label')),
        reset: document.querySelector(v + " .az-range__reset").getAttribute('aria-label'), foot: document.querySelector(v + " .cgene-color-reset").textContent.trim() })""", VALUES)
    assert labels["thumbs"] == ["Value minimum", "Value maximum", "Reference line"], labels
    assert "value" in labels["reset"].lower() and "color" not in labels["reset"].lower(), labels
    assert labels["foot"] == "Reset"


# the first three genes of the fixture have a mean above 0 in every group; the fourth has a group where it is 0
POSITIVE = 3


def test_a_box_can_be_drawn_on_a_log_axis_and_a_link_carrying_it_restores(page, served):
    _open_box(page, served, genes=POSITIVE)
    _open_values(page)
    assert not page.is_disabled(LOG), page.inner_text(LOG_WHY)
    page.check(LOG)
    _redrawn(page, "(p) => p.layout.yaxis.type === 'log'")
    assert _config(page)["valueScale"] == "log"
    page.uncheck(LOG)
    _redrawn(page, "(p) => p.layout.yaxis.type !== 'log'")
    assert _config(page).get("valueScale") is None
    # a link that carries it opens on a log axis, with the box checked
    _open_box(page, served, genes=POSITIVE, valueScale="log")
    _redrawn(page, "(p) => p.layout.yaxis.type === 'log'")
    _open_values(page)
    assert page.is_checked(LOG)


def test_a_log_scale_needs_values_above_zero_and_says_the_lowest_when_it_is_off(page, served):
    # a gene that is 0 in a group, and a z-score (values below 0): the box is disabled with the reason, the plot stays linear, the stored choice stays
    for extra, lowest in (({}, "0"), ({"scale": "z_groups"}, "-")):
        _open_box(page, served, valueScale="log", **extra)
        _redrawn(page, "(p) => p.layout.yaxis.type !== 'log'")
        _open_values(page)
        assert page.is_disabled(LOG) and not page.is_checked(LOG), extra
        reason = page.inner_text(LOG_WHY)
        assert reason.startswith("Log scale needs values above 0; these go down to " + lowest), reason
        assert _config(page)["valueScale"] == "log", "kept, for when the data allows"


def test_a_violin_has_no_log_scale_and_says_why(page, served):
    _open_box(page, served, mode="violin", genes=POSITIVE, valueScale="log")
    _redrawn(page, "(p) => p.layout.yaxis.type !== 'log'")
    _open_values(page)
    assert page.is_disabled(LOG)
    assert "use Box for a log axis" in page.inner_text(LOG_WHY)


# ------------------------------------------------------------------ Box extras (0.8.3): a reference line, print medians, a mean marker

REF = f"{VALUES} [data-option='valueRef']"
MEDIANS = f"{VALUES} [data-option='printMedians']"


def _stored(page, key):
    return page.evaluate("([id, k]) => window.PanelManager.getPanel(id).getConfig()[k]", [P, key])


def test_a_reference_line_is_set_in_values_drawn_and_stored_only_when_set(page, served):
    _open_box(page, served)
    _open_values(page)
    assert page.is_visible(REF) and _stored(page, "valueRef") is None
    page.fill(REF, "0")
    page.press(REF, "Enter")
    _redrawn(page, "(p) => (p.layout.shapes || []).length === 1 && p.layout.shapes[0].y0 === 0 && p.layout.shapes[0].line.dash === 'dash'")
    assert _stored(page, "valueRef") == 0
    page.fill(REF, "")
    page.press(REF, "Enter")
    _redrawn(page, "(p) => !(p.layout.shapes || []).length")
    assert _stored(page, "valueRef") is None


def test_a_link_with_a_reference_line_draws_it_and_shows_it_in_values(page, served):
    _open_box(page, served, valueRef=1.5)
    _redrawn(page, "(p) => (p.layout.shapes || []).length === 1 && p.layout.shapes[0].y0 === 1.5")
    _open_values(page)
    assert page.input_value(REF) == "1.5"


def test_the_reference_line_is_vertical_with_swap(page, served):
    _open_box(page, served, valueRef=1, swap=True)
    _redrawn(page, "(p) => (p.layout.shapes || []).length === 1 && p.layout.shapes[0].x0 === 1 && p.layout.shapes[0].yref === 'paper'")


def test_print_medians_is_a_check_in_values_a_link_restores_and_an_off_one_stores_nothing(page, served):
    _open_box(page, served)
    _open_values(page)
    assert not page.is_checked(MEDIANS)
    page.check(MEDIANS)
    _redrawn(page, "(p) => p.data.some((t) => t.name === 'median labels')")
    assert _stored(page, "printMedians") is True
    page.uncheck(MEDIANS)
    _redrawn(page, "(p) => !p.data.some((t) => t.name === 'median labels')")
    assert _stored(page, "printMedians") is None
    _open_box(page, served, printMedians=True)
    _redrawn(page, "(p) => p.data.some((t) => t.name === 'median labels' && t.y.length === 4)")
    _open_values(page)
    assert page.is_checked(MEDIANS)


def test_the_extras_are_not_offered_in_dots(page, served):
    configs = {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], mode="dots"), S1: _sig(S1, "Markers", GENES[0:N_GENES])}
    _open(page, served, configs, open_ids=(P, S1))
    _drawn(page)
    _open_values(page)
    assert not page.is_visible(REF) and not page.is_visible(MEDIANS)


def test_the_mean_marker_is_in_the_boxes_section_a_link_restores_it_and_off_stores_nothing(page, served):
    _open_box(page, served)
    _open_options(page)
    _section(page, "panel:box")
    mean = _option("boxMean")
    assert page.is_visible(mean) and not page.is_checked(mean)
    page.check(mean)
    _redrawn(page, "(p) => p.data.some((t) => t.name === 'means' && t.y.length === 4)")
    assert _config(page)["box"] == {"mean": True}
    page.uncheck(mean)
    _redrawn(page, "(p) => !p.data.some((t) => t.name === 'means')")
    assert "box" not in _config(page)
    _open_box(page, served, box={"mean": True})
    _redrawn(page, "(p) => p.data.some((t) => t.name === 'means')")
    _open_box(page, served, mode="violin", box={"mean": True})
    _redrawn(page, "(p) => p.data.some((t) => t.name === 'means')")


def test_a_reset_of_the_value_axis_clears_the_reference_line_and_the_medians(page, served):
    _open_box(page, served, valueRef=2, printMedians=True)
    _open_values(page)
    page.click(f"{VALUES} .cgene-color-reset")
    _redrawn(page, "(p) => !(p.layout.shapes || []).length && !p.data.some((t) => t.name === 'median labels')")
    assert _stored(page, "valueRef") is None and _stored(page, "printMedians") is None
