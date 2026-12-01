"""A refused Cell Grouping's notice belongs to the plot's current color source (0.8.2).

A grouping whose factor is not in the dataset refuses; the Cell Plot says so. Once the plot is colored by anything else,
the notice must be gone and only the new source's own notices may show.
"""
import pytest

from annzarro.tests.browser import test_cell_group_plots as g
from annzarro.tests.browser.test_cell_group_plots import (  # noqa: F401
    GA, GB, P, C, TYPES, CONDITION, by, page, served, _open, _menus, _pick, _grouping, _plot, _wait_legend, _notice,
    _wait_notice, _placeholder, _colour_cfg, until)

MISSING = {"source": {"type": "obs", "key": "midres_celltype"}}


def _missing_grouping(**kw):
    return _grouping(partitionings=[MISSING], **kw)


def _refused_shown(page):
    return page.evaluate("""(t) => [...document.querySelectorAll(t + ' .filter-notice, ' + t + ' .coverage-placeholder')]
        .some(e => /was not computed/.test(e.textContent))""", C)


def _open_refused(page, served, **extra):
    configs = {P: _plot(color=by(GA)), GA: _missing_grouping(), **extra}
    _open(page, served, configs, open_ids=(P, GA), wait=False)
    until(page, "(t) => [...document.querySelectorAll(t + ' .filter-notice, ' + t + ' .coverage-placeholder')].some(e => /was not computed/.test(e.textContent))", C)
    _menus(page)
    text = page.evaluate("(t) => document.querySelector(t + ' .coverage-placeholder').textContent.replace(/\\s+/g, ' ')", C)
    assert "'Grouping 1' was not computed" in text and "midres_celltype" in text, text


def _settled_without_notice(page):
    until(page, "(t) => !document.querySelector(t + ' .score-notice') && !document.querySelector(t + ' .coverage-placeholder')"
                " && !!document.querySelector(t + ' .js-plotly-plot')", C)
    assert not _refused_shown(page)


def test_obs_column_clears_the_refused_notice(page, served):
    _open_refused(page, served)
    page.select_option(f'{C} select.axis-type-select[data-axis="color"]', "obs")
    until(page, "(t) => [...document.querySelectorAll(`${t} select.axis-key-select[data-axis=\"color\"] option`)].some(o => o.value === 'cell_type')", C)
    page.select_option(f'{C} select.axis-key-select[data-axis="color"]', "cell_type")
    _wait_legend(page, TYPES)
    _settled_without_notice(page)
    assert _colour_cfg(page)["key"] == "cell_type"


def test_none_clears_the_refused_notice(page, served):
    _open_refused(page, served)
    page.select_option(f'{C} select.axis-type-select[data-axis="color"]', "none")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.type === 'none'", P)
    _settled_without_notice(page)


def test_a_gene_clears_the_refused_notice(page, served):
    _open_refused(page, served)
    page.select_option(f'{C} select.axis-type-select[data-axis="color"]', "layer")
    until(page, "(t) => { const s = document.querySelector(t + ' select.axis-column-select[data-axis=\"color\"]'); return !!s && [...s.querySelectorAll('optgroup')].some(g => g.label === 'Genes'); }", C)
    gene = [v for v, _ in dict(g._items(page, "color")).get("Genes", [])][0]
    page.select_option(f'{C} select.axis-column-select[data-axis="color"]', gene)
    until(page, "([id, x]) => window.PanelManager.getPanel(id).getConfig().color.column === x", [P, gene])
    _settled_without_notice(page)


def test_another_grouping_replaces_the_refused_notice_with_its_own_colors(page, served):
    _open_refused(page, served, **{GB: _grouping(GB, "Grouping 2")})
    _pick(page, "color", GB)
    _wait_legend(page, TYPES)
    _settled_without_notice(page)
    assert _colour_cfg(page)["key"] == GB


def test_choose_another_then_a_column_clears_the_refused_notice(page, served):
    _open_refused(page, served)
    page.click(f"{C} [data-ps-action='score-choose']")
    page.select_option(f'{C} select.axis-type-select[data-axis="color"]', "obs")
    until(page, "(t) => [...document.querySelectorAll(`${t} select.axis-key-select[data-axis=\"color\"] option`)].some(o => o.value === 'condition')", C)
    page.select_option(f'{C} select.axis-key-select[data-axis="color"]', "condition")
    _wait_legend(page, g.gstore.CONDITIONS)
    _settled_without_notice(page)
