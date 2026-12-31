"""Box and Violin "Gene, over cells" (cellgene-box-legend-083 A6), in a real browser against the server's `boxes` shape.

On the small test store (1,200 cells, 40 genes): the median and quartiles of a gene read from the hover equal numpy's over the cells; the
plot asks for the boxes with no grouping and no moments; Groups and the statistic are disabled with their titles and come back on another
entry; changing Scale sends no request; a one-row section is the score's mean; the link reopens it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import re

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import loading_helpers as lh  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    DATA, GENES, P, S1, TP, _config, _drawn, _open, _plot, _sig, page, served,
)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:e-?\d+)?")


def _open_cells(page, served, mode="box", **extra):
    config = _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], mode=mode, boxes="gene_cells", **extra)
    _open(page, served, {P: config, S1: _sig(S1, "Markers", GENES[:3])}, open_ids=(P, S1))
    _drawn(page)
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && p.data.some((t) => t.name === 'boxes' || t.name === 'violins'); }", TP, timeout=60)


def _hover(page, k):
    """The hover text of the k-th box, as lines."""
    text = page.evaluate("([s, k]) => { const t = document.querySelector(s + ' .cgene-plot').data.find((d) => d.name === 'boxes'); return t.hovertext[k]; }", [TP, k])
    return text.split("<br>")


def _line(lines, word):
    return next(line for line in lines if word in line)


def _number(line, word):
    return float(NUMBER.search(line.split(word + " ", 1)[1]).group(0))


def _column(gene):
    return DATA.logged[:, GENES.index(gene)].astype(np.float64)


def test_the_quartiles_of_a_gene_over_every_cell_are_numpys(page, served):
    _open_cells(page, served)
    for k, gene in enumerate(GENES[:3]):
        lines = _hover(page, k)
        values = _column(gene)
        q1, median, q3 = np.quantile(values, [0.25, 0.5, 0.75])
        quartiles = _line(lines, "Median")
        for word, want in (("Q1", q1), ("Median", median), ("Q3", q3)):
            assert abs(_number(quartiles, word) - want) <= 2e-3 * max(1.0, abs(want)), (gene, word, quartiles, want)
        assert abs(_number(_line(lines, "Mean"), "Mean") - values.mean()) <= 2e-3 * max(1.0, abs(values.mean()))
        assert lines[1] == f"{len(values):,} cells", lines
    # a gene with zeros says what share of cells are zero
    zero = _hover(page, 0)
    share = 100 * float(np.mean(_column(GENES[0]) == 0))
    if share > 0:
        assert any(line.startswith("0 in ") for line in zero), zero


def test_it_asks_for_boxes_and_nothing_else_and_scale_asks_nothing(page, served):
    _open_cells(page, served)
    asked = [c for c in page.calls if c.get("shape") == "boxes"]
    assert len(asked) == 1 and not any(c.get("shape") != "boxes" for c in page.calls), page.calls
    body = asked[0]
    assert body["over"] == "cells" and [f["name"] for f in body["features"]] == GENES[:3]
    assert all(set(f) == {"id", "kind", "name", "layer"} for f in body["features"]), "no threshold, no transform: Scale is applied here"
    n = len(page.calls)
    for scale in ("var", "z_groups", "none"):
        page.evaluate("(a) => window.PanelManager.getPanel(a[0]).updateConfig({ scale: a[1] })", [P, scale])
        until(page, "([s, w]) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.layout && (p.layout.yaxis.title.text || '').indexOf(w) >= 0; }",
              [TP, {"var": "0 to 1", "z_groups": "z-score", "none": "Value"}[scale]], timeout=30)
    assert len(page.calls) == n, "Scale draws from the boxes held"


def test_scale_draws_the_scaled_numbers(page, served):
    _open_cells(page, served, scale="var")
    lines = _hover(page, 1)
    values = _column(GENES[1])
    scaled = (values - values.min()) / (values.max() - values.min())
    median = np.median(scaled)
    assert abs(_number(_line(lines, "Median"), "Median") - median) <= 2e-3, lines


def test_groups_and_the_statistic_are_disabled_with_their_titles_and_come_back(page, served):
    _open_cells(page, served)
    # Gene, over cells with no split (a 0.9.0 link): the Groups select reads "All cells (no groups)" and its key is not used
    assert page.locator(f"{TP} .cgene-axis-key").first.is_disabled()
    assert page.eval_on_selector(f"{TP} .cgene-axis-type", "(e) => e.options[e.selectedIndex].textContent") == "All cells (no groups)"
    assert page.locator(f"{TP} .cgene-field--groups").get_attribute("title") == "Not used: each box holds single cells."
    # single cells have no statistic: the control is not drawn at all, and the reason is in the tooltip of One box per
    stat = page.locator(f"{TP} .cgene-color.cgene-agg")
    assert not stat.is_visible()
    assert "no statistic of a group" in page.locator(f"{TP} .cgene-field--boxes").get_attribute("title")
    page.select_option(f"{TP} .cgene-boxes", "gene_groups")
    until(page, "(s) => !document.querySelector(s + ' .cgene-color.cgene-agg').hidden", TP, timeout=30)
    assert stat.is_visible()
    assert not page.locator(f"{TP} .cgene-axis-key").first.is_disabled()


def test_a_one_row_section_is_the_mean_score_and_the_link_reopens_it(page, served):
    config = _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "set"}], mode="violin", boxes="gene_cells")
    _open(page, served, {P: config, S1: _sig(S1, "Markers", GENES[:4])}, open_ids=(P, S1))
    _drawn(page)
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && p.data.some((t) => t.name === 'violins'); }", TP, timeout=60)
    body = [c for c in page.calls if c.get("shape") == "boxes"][0]
    assert [(f["kind"], f.get("column")) for f in body["features"]] == [("score", "mean")]
    assert _config(page)["boxes"] == "gene_cells"


def test_a_one_row_section_says_what_each_cell_holds_and_its_box_names_the_method(page, served):
    config = _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "set"}], mode="box", boxes="gene_cells")
    _open(page, served, {P: config, S1: _sig(S1, "Markers", GENES[:4])}, open_ids=(P, S1))
    _drawn(page)
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && p.data.some((t) => t.name === 'boxes'); }", TP, timeout=60)
    line = page.get_attribute(f"{TP} .cgene-section .az-card__head", "title")
    assert re.fullmatch(r"Each cell: mean of 4 genes \u00b7 \w+\.", line), line
    hover = _hover(page, 0)
    assert hover[0] == "Markers" and re.fullmatch(r"mean \u00b7 \w+", hover[1]), hover
    # over groups the same section reads by the Value statistic, called Value
    page.evaluate("(a) => window.PanelManager.getPanel(a).updateConfig({ boxes: 'gene_groups' })", P)
    until(page, "(s) => (document.querySelector(s + ' .cgene-section .az-card__head').title || '').startsWith('Value: ')", TP, timeout=30)


def test_cluster_says_why_they_do_not_apply(page, served):
    _open_cells(page, served)
    page.click(f"{TP} .cgene-cluster-btn")
    page.wait_for_selector("[data-popover='cluster']")
    radios = page.locator("[data-popover='cluster'] input[type=radio]")
    assert radios.count() > 0
    for i in range(radios.count()):
        assert radios.nth(i).is_disabled()
        assert radios.nth(i).get_attribute("title") == "Clustering needs the values per group."


def _points_field(page, field):
    page.click(f"{TP} .cgene-options-btn")
    page.wait_for_selector("[data-popover='plot-options']")
    page.evaluate("() => { const d = document.querySelector(\"[data-popover='plot-options'] details[data-section='panel:box']\"); if (d && !d.open) d.querySelector('summary').click(); }")
    return page.locator(f"[data-popover='plot-options'] [data-option='{field}']")


def _dots(page):
    return page.evaluate("(s) => { const t = document.querySelector(s + ' .cgene-plot').data.find((d) => d.name === 'points'); return t ? t.y.length : 0; }", TP)


@pytest.mark.parametrize("mode, field, before", [("violin", "violinPoints", "none"), ("box", "boxPoints", "outliers")])
def test_all_values_of_single_cells_are_drawn_and_greyed_above_the_number(page, served, mode, field, before):
    _open_cells(page, served, mode)                                 # three genes of 1,200 cells
    asked = len(page.calls)
    select = _points_field(page, field)
    assert select.input_value() == before
    assert select.locator("option[value='all']").is_enabled()
    select.select_option("all")
    until(page, "(s) => { const t = document.querySelector(s + ' .cgene-plot').data.find((d) => d.name === 'points'); return !!t && t.y.length === 3600; }", TP)
    assert len(page.calls) == asked, "the cells were there already"
    page.keyboard.press("Escape")


def test_a_stored_all_values_above_the_number_stays_chosen_and_the_plot_says_why_it_draws_none(page, served):
    config = _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], mode="violin", boxes="gene_cells", box={"violinPoints": "all"})
    _open(page, served, {P: config, S1: _sig(S1, "Markers", GENES[:5])}, open_ids=(P, S1))
    _drawn(page)
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && p.data.some((t) => t.name === 'violins'); }", TP, timeout=60)
    assert _dots(page) == 0
    why = "All values draws up to 5,000 points in a plot; this one has 6,000. A swarm draws more."
    until(page, "([s, why]) => [...document.querySelectorAll(s + ' [title]')].some((e) => e.title.includes(why))", [TP, why])
    select = _points_field(page, "violinPoints")
    assert select.input_value() == "all"
    option = select.locator("option[value='all']")
    assert option.is_disabled() and option.get_attribute("title") == why


def test_a_violin_stored_with_the_all_values_of_a_box_draws_no_dots(page, served):
    _open_cells(page, served, "violin", box={"points": "all"})
    assert _dots(page) == 0


def _serve_limits(tmp_path_factory, config):
    from annzarro.tests.browser import test_focus_outside_subset as focus
    from annzarro.tests.browser.test_cell_gene_panel import _make_store
    from annzarro.tests.browser.test_names_dataset_scope import _serve
    original = focus._make_store
    focus._make_store = _make_store
    try:
        return _serve(tmp_path_factory, config=config)
    finally:
        focus._make_store = original


@pytest.fixture
def served_refuse(tmp_path_factory):
    """A server that refuses every computation by its estimate (``refuse_s`` just above 0) and lets Try anyway through."""
    proc, root, store = _serve_limits(tmp_path_factory, "limits:\n  ask_first_s: 0\n  refuse_s: 0.000001\n  try_max_s: 600\n")
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def served_ask(tmp_path_factory):
    """The store on a server that asks before every computation (``ask_first_s`` 0)."""
    from annzarro.tests.browser import test_focus_outside_subset as focus
    from annzarro.tests.browser.test_cell_gene_panel import _make_store
    from annzarro.tests.browser.test_names_dataset_scope import _serve
    original = focus._make_store
    focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory, config="limits:\n  ask_first_s: 0\n")
    finally:
        focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def test_a_plot_over_the_ask_first_limit_asks_first_and_draws_once_answered(page, served_ask):
    config = _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], mode="box", boxes="gene_cells")
    _open(page, served_ask, {P: config, S1: _sig(S1, "Markers", GENES[:3])}, open_ids=(P, S1))
    until(page, lh.ASKS, TP, timeout=60)
    assert not page.calls, "nothing is computed before the question is answered"
    assert any(a.get("estimate_only") and a.get("shape") == "boxes" for a in page.asked), page.asked
    lh.press(page, TP, "score-compute")
    _drawn(page)
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && p.data.some((t) => t.name === 'boxes'); }", TP, timeout=60)
    assert [c.get("shape") for c in page.calls] == ["boxes"]


def test_a_plot_over_the_refuse_limit_is_refused_and_try_anyway_draws_it(page, served_refuse):
    config = _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], mode="box", boxes="gene_cells")
    _open(page, served_refuse, {P: config, S1: _sig(S1, "Markers", GENES[:3])}, open_ids=(P, S1))
    until(page, "(s) => { const e = document.querySelector(s + ' .score-notice'); return !!e && e.dataset.state === 'refused'; }", TP, timeout=60)
    labels = page.evaluate("(s) => [...document.querySelectorAll(s + ' .score-notice .ps-action')].map((b) => b.textContent.trim())", TP)
    assert labels == ["Try anyway"], labels
    assert not page.calls, "a refused request computes nothing"
    page.click(f"{TP} .score-notice [data-ps-action='score-compute']")
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && p.data.some((t) => t.name === 'boxes'); }", TP, timeout=60)
    assert [(c.get("shape"), c.get("force")) for c in page.calls] == [("boxes", True)]


def test_a_gene_nobody_expresses_is_a_flat_box_not_an_empty_one(page, served):
    zero = GENES[3]
    assert not _column(zero).any(), "the fixture's gene with no expression"
    config = _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], mode="box", boxes="gene_cells")
    _open(page, served, {P: config, S1: _sig(S1, "Markers", [zero, GENES[0]])}, open_ids=(P, S1))
    _drawn(page)
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && p.data.some((t) => t.name === 'boxes'); }", TP, timeout=60)
    k = next(i for i in range(2) if _hover(page, i)[0].startswith(zero))
    lines = _hover(page, k)
    assert lines[1] == "1,200 cells", lines
    assert "No value" not in " ".join(lines), lines
    assert _number(_line(lines, "Median"), "Median") == 0 and "0 in 100% of cells" in lines, lines
    # under a Scale the flat box stays a flat box (the matrix's rule: a constant gene is 0)
    page.evaluate("(a) => window.PanelManager.getPanel(a[0]).updateConfig({ scale: 'z_groups' })", [P])
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && (p.layout.yaxis.title.text || '').indexOf('z-score') >= 0; }", TP, timeout=30)
    assert _number(_line(_hover(page, k), "Median"), "Median") == 0
