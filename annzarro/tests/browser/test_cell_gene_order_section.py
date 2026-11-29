"""The Cell-Gene Plot as a consumer of a grouping's order, step 1 (category-order UX 4.3, 4.4): the Order of the groups section of
Cluster ▾ states what orders the groups here and in the grouping and opens the grouping's list; the strip tag says the same.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_options import TWO, _open_cluster  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, _open, _plot, _sig, _drawn, P, TP, S1, GA, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402

POP = "[data-popover='cluster']"
SIG = _sig(S1, "B cell markers", GENES[0:6])


def _open_plot(page, served, grouping=TWO, **fields):
    cfg = {P: _plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}], **fields), GA: grouping, S1: SIG}
    _open(page, served, cfg, open_ids=(P, GA))
    _drawn(page)


def _lines(page):
    return page.evaluate("() => [...document.querySelectorAll(\"[data-popover='cluster'] .az-pop-order__line\")].map(l => [l.children[0].textContent, l.children[1].textContent, l.children[1].classList.contains('az-pop-order__wins')])")


def _tag(page):
    return page.evaluate("(s) => { const t = [...document.querySelectorAll(s + ' .ps-tag')].map(x => x.textContent.trim()).filter(x => x.startsWith('Order:')); return t[0] || null; }", TP)


def test_the_section_says_which_order_each_setting_gives_and_which_wins(page, served):
    _open_plot(page, served)
    until(page, "(s) => [...document.querySelectorAll(s + ' .ps-tag')].some(t => t.textContent.trim() === 'Order: Grouping 1')", TP)
    _open_cluster(page)
    assert page.text_content(f"{POP} .az-pop-order .az-pop-section__title") == "Order of the groups"
    assert _lines(page) == [["This plot", "follows Grouping 1", False], ["Grouping 1", "default order", True]], _lines(page)
    # Sort groups by size
    page.check(f"{POP} [data-option='sortGroups']")
    until(page, "() => [...document.querySelectorAll(\"[data-popover='cluster'] .az-pop-order__what\")][0].textContent === 'sorted by size'")
    assert _lines(page)[0] == ["This plot", "sorted by size", True]
    assert page.text_content(f"{POP} .az-pop-order__sentence") == "This plot's sort wins here. Other panels show the grouping's order."
    until(page, "(s) => [...document.querySelectorAll(s + ' .ps-tag')].some(t => t.textContent.trim() === 'Order: by size')", TP)
    page.uncheck(f"{POP} [data-option='sortGroups']")
    # Cluster groups: all
    page.check(f"{POP} .cgene-cluster-scope[data-scope='groups'] input[value='all']")
    until(page, "() => [...document.querySelectorAll(\"[data-popover='cluster'] .az-pop-order__what\")][0].textContent === 'clustered'")
    assert page.text_content(f"{POP} .az-pop-order__sentence") == "This plot's clustering wins here. Other panels show the grouping's order."
    until(page, "(s) => [...document.querySelectorAll(s + ' .ps-tag')].some(t => t.textContent.trim() === 'Order: clustered')", TP)
    # within the first factor (a grouping of two factors)
    page.check(f"{POP} .cgene-cluster-scope[data-scope='groups'] input[value='first']")
    until(page, "() => [...document.querySelectorAll(\"[data-popover='cluster'] .az-pop-order__what\")][0].textContent === 'clustered within cell_type'")
    until(page, "(s) => [...document.querySelectorAll(s + ' .ps-tag')].some(t => t.textContent.trim() === 'Order: clustered within cell_type')", TP)


def test_the_groupings_own_line_repeats_the_order_buttons_words(page, served):
    _open_plot(page, served, {**TWO, "order": {"by": "size", "reverse": True}})
    _open_cluster(page)
    assert _lines(page)[1][:2] == ["Grouping 1", "by cells, fewest first"], _lines(page)


def test_edit_names_and_order_opens_the_groupings_list_and_focuses_its_first_group(page, served):
    _open_plot(page, served)
    _open_cluster(page)
    page.click(f"{POP} .az-pop-order__edit")
    until(page, "() => { const e = document.activeElement; const r = e && e.closest && e.closest('.cgg-row'); return !!r && r.dataset.index === '0'; }")
    assert page.locator(POP).count() == 0


def test_a_column_on_the_groups_row_has_no_section_and_no_tag(page, served):
    cfg = {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}]), S1: SIG}
    _open(page, served, cfg)
    _drawn(page)
    _open_cluster(page)
    assert page.locator(f"{POP} .az-pop-order").count() == 0
    assert _tag(page) is None


# ------------------------------------------------------------------ the plot's groups follow the grouping's order (model 3.3)

ONE = {"id": GA, "title": "Cell types", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}


def _group_names(page):
    return page.evaluate("""(s) => { const p = document.querySelector(s + ' .cgene-plot');
        const names = ['B cell', 'T cell', 'NK cell', 'Monocyte', 'Dendritic'];
        for (const a of ['xaxis', 'yaxis']) { const t = p.layout[a] && p.layout[a].ticktext; if (t && t.some(x => names.includes(x))) return Array.from(t).filter(x => names.includes(x)); }
        return null; }""", TP)


def _set_order(page, keys):
    page.evaluate("([id, keys]) => window.PanelManager.getPanel(id).updateConfig({ order: { keys } })", [GA, keys])


def _calls(page):
    return len(page.calls)


@pytest.mark.parametrize("mode", ["dots", "heatmap"])
def test_moving_a_group_in_the_grouping_reorders_the_plots_groups_with_clustering_off_and_asks_nothing(page, served, mode):
    _open_plot(page, served, ONE, mode=mode)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    first = _group_names(page)
    assert first and len(first) == 5, first
    n = _calls(page)
    want = ["Dendritic", "T cell"]
    _set_order(page, [["c:Dendritic"], ["c:T cell"]])
    until(page, "([s, want]) => { const p = document.querySelector(s + ' .cgene-plot'); const names = ['B cell','T cell','NK cell','Monocyte','Dendritic']; "
                "for (const a of ['xaxis','yaxis']) { const t = p.layout[a] && p.layout[a].ticktext; if (t) { const g = Array.from(t).filter(x => names.includes(x)); if (g.length === 5) return g[0] === want[0] && g[1] === want[1]; } } return false; }", [TP, want])
    assert _group_names(page)[:2] == want
    assert _calls(page) == n, "an order edit sends no request"


def test_sort_groups_by_size_breaks_ties_in_the_groupings_order(page, served):
    # two groups with the same size: the grouping's order decides which comes first
    _open_plot(page, served, ONE, sortGroups=True)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    by_size = _group_names(page)
    assert by_size[0] == "B cell" and by_size[1] == "T cell"
    # the sizes differ (B cell 500, T cell 300, NK cell 200, Monocyte 150, Dendritic 45), so the size sort decides and a manual order
    # that puts the small groups first changes nothing; the tie case is held in cell-gene-order.test.mjs
    _set_order(page, [["c:Dendritic"], ["c:Monocyte"]])
    waits.expect_stays(lambda: _group_names(page) == by_size, "the plot's size sort wins over the grouping's order", page=page)
