"""The score method of the One-row sections over cells, in the Value field (design-one-row-distribution.md, Amendment 1), in a real browser:
Group, over cells with a signature as One row shows the method button at Mean beside the layer and not the statistic; choosing another
method redraws with other values in one undo step, names the method in the card's line, the hover and the CSV, and is stored only when it
is not Mean; the button is absent with every section as Genes and in Gene, over groups; a held method a signature with down genes cannot
give draws the other sections, says why and asks nothing that fails.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import csv
import io
import os
import re

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    GENES, P, S1, TP, _config, _drawn, _open, _plot, _sig, page, served,
)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

S2 = "gene-signature-S2"
BUTTON = f"{TP} .cgene-cell-score"
STAT = f"{TP} .cgene-color.cgene-agg"


def _open_cells(page, served, sections, extra_configs=None, **fields):
    config = _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=sections, **{"mode": "swarm", "boxes": "group_cells", **fields})
    configs = {P: config, S1: _sig(S1, "Markers", GENES[:4]), **(extra_configs or {})}
    _open(page, served, configs, open_ids=(P, S1))
    _drawn(page)
    _wait_boxes(page)


def _wait_boxes(page):
    until(page, "(s) => { const e = document.querySelector(s + ' .cgene-panel'); return !!e && e.dataset.state === 'ready'"
                " && document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === 'swarm points' || t.name === 'boxes'); }", TP, timeout=60)


def _box_calls(page):
    return [c for c in page.calls if c.get("shape") == "boxes"]


def _wait_boxes_of(page, method):
    until(page, "([s, m]) => { const e = document.querySelector(s + ' .cgene-panel'); return !!e && e.dataset.state === 'ready'"
                " && document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === 'boxes'); }", [TP, method], timeout=60)
    assert [f["column"] for f in _box_calls(page)[-1]["features"]] == [method] * len(_box_calls(page)[-1]["features"])


def _hover(page):
    """The method line of the first box's hover (`mean \u00b7 logged`), after the box's titles and counts."""
    lines = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').data.find((d) => d.name === 'boxes').hovertext[0]", TP).split("<br>")
    return [next(line for line in lines if re.fullmatch(r"[a-z%][a-z% -]* \u00b7 \w+", line))]


def _pick(page, method):
    page.click(BUTTON)
    page.click(f"[role=menuitem][data-agg='{method}']")


def _line(page):
    return page.get_attribute(f"{TP} .cgene-section .az-card__head", "title")


def test_the_score_button_sits_beside_the_layer_and_choosing_a_method_redraws_in_one_undo_step(page, served):
    _open_cells(page, served, [{"source": S1, "rows": "set"}], mode="box")
    assert page.locator(BUTTON).is_visible() and not page.locator(STAT).is_visible(), "the method takes the statistic's slot"
    assert page.get_attribute(BUTTON, "data-value") == "mean"
    assert page.get_attribute(BUTTON, "aria-label") and "Value: score of One-row sections" in page.get_attribute(BUTTON, "aria-label")
    assert "cellScore" not in _config(page), "Mean is not written"
    assert "mean of 4 genes" in _line(page)
    mean_hover = _hover(page)
    assert mean_hover[0].startswith("mean · ")
    first = len(_box_calls(page))
    stat_before = _config(page)["color"]["stat"]
    page.click(BUTTON)
    assert "Scores sections shown as One row." in page.get_attribute(BUTTON, "aria-label") + (page.get_attribute(BUTTON, "title") or "")
    shown = page.inner_text("[data-popover='aggregation'] .axis-agg-note, .az-popover-menu .axis-agg-note")
    assert shown.startswith("Scores sections shown as One row."), "the note is visible text in the open menu"
    page.keyboard.press("Escape")
    _pick(page, "zscore_mean")
    until(page, "(p) => window.PanelManager.getPanel(p).getConfig().cellScore === 'zscore_mean'", P)
    until(page, "(s) => { const t = document.querySelector(s + ' .cgene-plot').data.find((d) => d.name === 'boxes'); return !!t && t.hovertext[0].split('<br>').some((l) => /^z-score mean \u00b7 /.test(l)); }", TP, timeout=60)
    until(page, "(s) => (document.querySelector(s + ' .cgene-section .az-card__head').title || '').includes('z-score mean of 4 genes')", TP)
    assert len(_box_calls(page)) == first + 1 and _box_calls(page)[-1]["features"][0]["column"] == "zscore_mean"
    assert _config(page)["color"]["stat"] == stat_before, "the statistic is not touched"
    z_hover = _hover(page)
    assert z_hover[0].startswith("z-score mean · ") and z_hover != mean_hover
    # the CSV names the method too
    page.click(f"{TP} .cgene-options-btn")
    page.wait_for_selector("[data-popover='plot-options']")
    with page.expect_download() as got:
        page.click("[data-popover='plot-options'] .cgene-export .cgene-csv-btn")
    rows = list(csv.reader(io.StringIO(open(got.value.path(), encoding="utf-8").read())))
    assert rows[1][1].endswith(" \u00b7 Markers \u00b7 z-score mean"), rows[1]
    page.keyboard.press("Escape")
    page.click(f"{TP} .cgene-undo")
    until(page, "(p) => window.PanelManager.getPanel(p).getConfig().cellScore === undefined", P)
    assert page.get_attribute(BUTTON, "data-value") == "mean", "one undo step restores Mean"
    assert _hover(page)[0].startswith("mean · ")


def test_the_button_is_absent_with_every_section_as_genes_and_over_groups_and_back_with_a_one_row_section(page, served):
    _open_cells(page, served, [{"source": S1, "rows": "genes"}])
    assert page.locator(BUTTON).count() == 0, "no One-row section: nothing to act on, the button is not in the row"
    page.evaluate("(p) => window.PanelManager.getPanel(p).updateConfig({ sections: [{ source: '%s', rows: 'set' }] })" % S1, P)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-cell-score')", TP)
    page.evaluate("(p) => window.PanelManager.getPanel(p).updateConfig({ boxes: 'gene_groups', cellScore: 'sum' })", P)
    until(page, "(s) => !document.querySelector(s + ' .cgene-cell-score')", TP)
    assert page.locator(STAT).is_visible(), "Gene, over groups keeps its statistic"
    assert _config(page).get("cellScore") == "sum", "the key survives a switch there and back"


def test_a_method_a_signature_with_down_genes_cannot_give_is_disabled_and_a_held_one_draws_a_note_without_a_failed_request(page, served):
    down = {S2: {**_sig(S2, "Signed", GENES[:3]), "down": GENES[3:5]}}
    _open_cells(page, served, [{"source": S1, "rows": "set"}, {"source": S2, "rows": "set"}], extra_configs=down, mode="box")
    page.click(BUTTON)
    for method in ("sum", "fraction_of_genes", "fraction_of_total"):
        item = page.locator(f"[role=menuitem][data-agg='{method}']")
        assert item.is_disabled(), method
        assert "Signed" in item.inner_text(), "the reason names the section when there are several"
    assert not page.locator("[role=menuitem][data-agg='zscore_mean']").is_disabled()
    page.keyboard.press("Escape")
    # a link that holds a method the second section cannot give: the first section draws, the second says why, nothing is refused
    page.evaluate("(p) => window.PanelManager.getPanel(p).updateConfig({ cellScore: 'sum' })", P)
    until(page, "(s) => !!document.querySelectorAll(s + ' .cgene-section')[1].querySelector('.az-card__note')", TP, timeout=60)
    until(page, "(s) => { const e = document.querySelector(s + ' .cgene-panel'); return !!e && e.dataset.state === 'ready' && document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === 'boxes'); }", TP, timeout=60)
    bodies = [c for c in _box_calls(page)]
    assert [f["column"] for f in bodies[-1]["features"]] == ["sum"], "only the section that can be scored is asked"
    note = page.inner_text(f"{TP} .cgene-section >> nth=1")
    assert "Sum cannot be computed with down genes" in note, note
    assert not [c for c in page.asked if c.get("estimate_only") and any(f.get("column") == "sum" and f["recipe"].get("down") for f in c["features"])], "a refused pair is never asked"
