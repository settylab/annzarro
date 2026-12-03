"""Box and Violin beyond the matrix limit (cellgene-box-legend-083 A7b), in a real browser against the server's boxes over groups.

The small test store (1,200 cells, 6 cell types, 40 genes) on a server with ``matrix_values`` lowered so that a plot of 6 genes by 6 groups
is over it: Dots refuses it as too large, Box and Violin draw it from the server, with the numbers the matrix gives in tier 1 (the tier never
changes them); a Scale change is one request there and none in tier 1; ``box_values`` lowered shows its notice and its ways out, each of
which leads to a drawn plot; the link round-trips.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_box_cells import _serve_limits  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    GENES, P, S1, TP, _config, _drawn, _open, _plot, _sig, page, served,
)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

GENE_SET = GENES[:6]
BOXES = "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && !!p.data && p.data.some((t) => t.name === 'boxes' || t.name === 'violins'); }"


def _serve_with(tmp_path_factory, limits):
    proc, root, store = _serve_limits(tmp_path_factory, "limits:\n" + "".join(f"  {k}: {v}\n" for k, v in limits.items()))
    return proc, root, store


@pytest.fixture
def served_small_matrix(tmp_path_factory):
    proc, root, store = _serve_with(tmp_path_factory, {"matrix_values": 20})
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def served_small_box_values(tmp_path_factory):
    proc, root, store = _serve_with(tmp_path_factory, {"matrix_values": 20, "box_values": 20})
    yield root, store
    proc.terminate()
    proc.wait(10)


def _config_of(mode="box", boxes="gene_groups", **extra):
    return _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], mode=mode, boxes=boxes, **extra)


def _open_plot(page, served, **kw):
    _open(page, served, {P: _config_of(**kw), S1: _sig(S1, "Markers", GENE_SET)}, open_ids=(P, S1))


def _hovers(page):
    return page.evaluate("(s) => { const t = document.querySelector(s + ' .cgene-plot').data.find((d) => d.name === 'boxes'); return t.hovertext; }", TP)


def _same(hovers):
    """The hovers with a mean of a z-score (zero up to rounding) read as 0: the two tiers sum in another order."""
    import re
    return [re.sub(r"Mean -?\d\.\d+e-1\d", "Mean 0", h) for h in hovers]


def _state(page):
    return page.evaluate("(s) => document.querySelector(s + ' .cgene-panel').dataset.state", TP)


def test_dots_refuses_what_a_box_draws_from_the_server_with_the_same_numbers(page, served, served_small_matrix, request):
    _open_plot(page, served)
    _drawn(page)
    until(page, BOXES, TP, timeout=60)
    in_browser = _hovers(page)
    assert [c.get("shape") for c in page.calls] == ["grouping"], "the matrix: one request, with the moments"
    # the same plot over the matrix limit: the server's boxes
    before = len(page.calls)
    _open_plot(page, served_small_matrix)
    until(page, BOXES, TP, timeout=60)
    assert _hovers(page) == in_browser, "the tier never changes the numbers"
    # the groups first (the matrix is over the limit with the groups not known), then the boxes: no moment of any gene is asked for
    shapes = [(c.get("shape"), c.get("over")) for c in page.calls[before:]]
    assert shapes == [("grouping", None), ("boxes", "groups")], shapes
    assert not [c for c in page.calls[before:] if c.get("shape") == "grouping" and c.get("features")], "the grouping asked for no feature"
    # Dots refuses the same plot
    page.evaluate("(a) => window.PanelManager.getPanel(a[0]).updateConfig({ mode: 'dots' })", [P])
    until(page, "(s) => document.querySelector(s + ' .cgene-panel').dataset.state === 'toolarge'", TP, timeout=30)


def _scale(page, value):
    page.evaluate("(a) => window.PanelManager.getPanel(a[0]).updateConfig({ scale: a[1] })", [P, value])


def test_a_scale_change_is_one_request_in_the_servers_tier_and_none_in_the_browsers(page, served, served_small_matrix):
    _open_plot(page, served)
    until(page, BOXES, TP, timeout=60)
    n = len(page.calls)
    _scale(page, "z_groups")
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && (p.layout.yaxis.title.text || '').indexOf('z-score') >= 0; }", TP, timeout=30)
    assert len(page.calls) == n, "tier 1 draws a Scale from the matrix it holds"
    _open_plot(page, served_small_matrix)
    until(page, BOXES, TP, timeout=60)
    n = len(page.calls)
    _scale(page, "z_groups")
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); return !!p && (p.layout.yaxis.title.text || '').indexOf('z-score') >= 0; }", TP, timeout=60)
    asked = page.calls[n:]
    assert [(c.get("shape"), c.get("scaling")) for c in asked] == [("boxes", "z_groups")], asked
    assert page.get_attribute(f"{TP} .cgene-field--color", "title") == "Above the matrix limit the server computes the boxes, so a change here reads again."


def test_in_the_servers_tier_cluster_and_all_values_say_why(page, served_small_matrix):
    _open_plot(page, served_small_matrix)
    until(page, BOXES, TP, timeout=60)
    page.click(f"{TP} .cgene-cluster-btn")
    page.wait_for_selector("[data-popover='cluster']")
    radios = page.locator("[data-popover='cluster'] input[type=radio]")
    assert radios.count() > 0 and all(radios.nth(i).is_disabled() for i in range(radios.count()))
    assert radios.first.get_attribute("title") == "Clustering needs the values per group."
    page.keyboard.press("Escape")
    page.click(f"{TP} .cgene-options-btn")
    page.wait_for_selector("[data-popover='plot-options']")
    page.evaluate("() => { const d = document.querySelector(\"[data-popover='plot-options'] details[data-section='panel:box']\"); if (d && !d.open) d.querySelector('summary').click(); }")
    option = page.locator("[data-popover='plot-options'] [data-option='boxPoints'] option[value='all']")
    assert option.is_disabled()
    assert option.get_attribute("title") == "The values are not loaded; outliers are drawn."


def test_a_box_per_group_is_drawn_by_the_server_and_the_link_reopens_it(page, served, served_small_matrix):
    _open_plot(page, served, boxes="group_genes")
    until(page, BOXES, TP, timeout=60)
    in_browser = _hovers(page)
    _open_plot(page, served_small_matrix, boxes="group_genes")
    until(page, BOXES, TP, timeout=60)
    assert _hovers(page) == in_browser
    assert _config(page)["boxes"] == "group_genes"
    assert [(c.get("shape"), c.get("boxes")) for c in page.calls if c.get("shape") == "boxes"] == [("boxes", "group_genes")]


def test_over_box_values_the_notice_names_the_count_and_each_way_out_draws(page, served_small_box_values):
    _open_plot(page, served_small_box_values, boxes="group_genes")
    until(page, "(s) => document.querySelector(s + ' .cgene-panel').dataset.state === 'toolarge'", TP, timeout=60)
    until(page, "(s) => { const e = document.querySelector(s + ' .score-notice'); return !!e && e.textContent.includes(\"Each group's box would hold 36 values in all; the limit is 20.\"); }", TP, timeout=30)
    labels = page.evaluate("(s) => [...document.querySelectorAll(s + ' .score-notice .ps-action')].map((b) => b.textContent.trim())", TP)
    assert any(l.startswith("Show ") and "as one row" in l for l in labels), labels
    page.click(f"{TP} .score-notice [data-ps-action='cgene-way-one-row']")
    until(page, BOXES, TP, timeout=60)
    assert _state(page) == "ready"


@pytest.fixture
def served_few_genes(tmp_path_factory):
    proc, root, store = _serve_with(tmp_path_factory, {"matrix_values": 20, "genes_per_section": 3})
    yield root, store
    proc.terminate()
    proc.wait(10)


def test_genes_per_section_bounds_a_box_per_gene_and_not_a_box_per_group(page, served_few_genes):
    _open_plot(page, served_few_genes, boxes="group_genes")
    until(page, BOXES, TP, timeout=60)
    assert _state(page) == "ready", "a box per group holds as many genes as its section has"
    _open_plot(page, served_few_genes, boxes="gene_groups")
    until(page, "(s) => (document.querySelector(s + ' .cgene-sections') || { textContent: '' }).textContent.includes('a section shows up to 3')", TP, timeout=60)


GA = "cell-grouping-A"
OFF_NK = {"name": "NK cell", "key": ["c:NK cell"], "off": True}


def _open_off(page, served, **kw):
    grouping = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}], "groupOverrides": [OFF_NK]}
    config = _plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}], mode="box", **kw)
    _open(page, served, {P: config, S1: _sig(S1, "Markers", GENE_SET), GA: grouping}, open_ids=(P, S1, GA))


@pytest.mark.parametrize("boxes,scale", [("gene_groups", "z_groups"), ("group_genes", "none")])
def test_a_group_that_is_off_is_in_no_box_in_either_tier(page, served, served_small_matrix, boxes, scale):
    _open_off(page, served, boxes=boxes, scale=scale)
    until(page, BOXES, TP, timeout=60)
    in_browser = _hovers(page)
    before = len(page.calls)
    _open_off(page, served_small_matrix, boxes=boxes, scale=scale)
    until(page, BOXES, TP, timeout=60)
    assert _same(_hovers(page)) == _same(in_browser), "the server leaves the group out as the matrix does"
    sent = [c for c in page.calls[before:] if c.get("shape") == "boxes"]
    assert len(sent) == 1 and sent[0]["groups_off"] == [["c:NK cell"]], sent
    if boxes == "group_genes":
        assert len(in_browser) == 5, "five groups are on"


def test_turning_a_group_off_in_the_servers_tier_asks_again_without_it(page, served_small_matrix):
    grouping = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}
    config = _plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}], mode="box", boxes="group_genes")
    _open(page, served_small_matrix, {P: config, S1: _sig(S1, "Markers", GENE_SET), GA: grouping}, open_ids=(P, S1, GA))
    until(page, BOXES, TP, timeout=60)
    assert len(_hovers(page)) == 6
    page.evaluate("(id) => window.PanelManager.getPanel(id).updateConfig({ visible: { mode: 'except', keys: [['c:NK cell']] } })", GA)
    until(page, "(s) => { const p = document.querySelector(s + ' .cgene-plot'); const t = p && p.data && p.data.find((d) => d.name === 'boxes'); return !!t && t.hovertext.length === 5; }", TP, timeout=60)
    asked = [c for c in page.calls if c.get("shape") == "boxes"]
    assert [c.get("groups_off") for c in asked] == [None, [["c:NK cell"]]], asked
