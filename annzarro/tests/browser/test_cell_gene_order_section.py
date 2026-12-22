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
from annzarro.tests.browser.group_order import chain_order  # noqa: E402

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
    until(page, "() => [...document.querySelectorAll(\"[data-popover='cluster'] .az-pop-order__what\")][0].textContent === 'sorted by cells'")
    assert _lines(page)[0] == ["This plot", "sorted by cells", True]
    assert page.text_content(f"{POP} .az-pop-order__sentence") == "This plot's sort wins here. Other panels show the grouping's order."
    until(page, "(s) => [...document.querySelectorAll(s + ' .ps-tag')].some(t => t.textContent.trim() === 'Order: by cells')", TP)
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
    # a column has no order to state: no lines, no tag, and the way to make a grouping of it
    assert page.locator(f"{POP} .az-pop-order__line").count() == 0 and page.locator(f"{POP} .cgene-make-grouping").count() == 1
    assert _tag(page) is None


# ------------------------------------------------------------------ the plot's groups follow the grouping's order (model 3.3)

ONE = {"id": GA, "title": "Cell types", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}


def _group_names(page):
    return page.evaluate("""(s) => { const p = document.querySelector(s + ' .cgene-plot');
        const names = ['B cell', 'T cell', 'NK cell', 'Monocyte', 'Dendritic', 'Platelet <i>small</i>'];
        for (const a of ['xaxis', 'yaxis']) { const t = p.layout[a] && p.layout[a].ticktext; if (t && t.some(x => names.includes(x))) return Array.from(t).filter(x => names.includes(x)); }
        return null; }""", TP)


def _set_order(page, keys):
    """A manual order that puts these groups first, in this order: each is right after the one before it."""
    anchors = [{"key": k, "after": keys[i - 1] if i else None} for i, k in enumerate(keys)]
    page.evaluate("([id, anchors]) => window.PanelManager.getPanel(id).updateConfig({ order: { mode: 'manual', anchors } })", [GA, anchors])


def _calls(page):
    return len(page.calls)


@pytest.mark.parametrize("mode", ["dots", "heatmap"])
def test_moving_a_group_in_the_grouping_reorders_the_plots_groups_with_clustering_off_and_asks_nothing(page, served, mode):
    _open_plot(page, served, ONE, mode=mode)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    first = _group_names(page)
    assert first and len(first) == 6, first
    n = _calls(page)
    want = ["Dendritic", "T cell"]
    _set_order(page, [["c:Dendritic"], ["c:T cell"]])
    until(page, "([s, want]) => { const p = document.querySelector(s + ' .cgene-plot'); const names = ['B cell','T cell','NK cell','Monocyte','Dendritic','Platelet <i>small</i>']; "
                "for (const a of ['xaxis','yaxis']) { const t = p.layout[a] && p.layout[a].ticktext; if (t) { const g = Array.from(t).filter(x => names.includes(x)); if (g.length === 6) return g[0] === want[0] && g[1] === want[1]; } } return false; }", [TP, want])
    assert _group_names(page)[:2] == want
    assert _calls(page) == n, "an order edit sends no request"


def test_sort_groups_by_size_breaks_ties_in_the_groupings_order(page, served):
    # two groups with the same size: the grouping's order decides which comes first
    _open_plot(page, served, ONE, sortGroups=True)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    by_size = _group_names(page)
    assert by_size[:2] == ["B cell", "T cell"]
    # the sizes differ (B cell 500, T cell 300, NK cell 200, Monocyte 150, Dendritic 45), so the size sort decides and a manual order
    # that puts the small groups first changes nothing; the tie case is held in cell-gene-order.test.mjs
    _set_order(page, [["c:Dendritic"], ["c:Monocyte"]])
    waits.expect_stays(lambda: _group_names(page) == by_size, "the plot's size sort wins over the grouping's order", page=page)


# ------------------------------------------------------------------ step 2: Use this order in the grouping; Edit names and order… for a column

PUSH = f"{POP} .az-pop-order__push"


def _recipe_order(page):
    return page.evaluate("(id) => (window.PanelManager.getPanel(id).getRecipe().order || null)", GA)


def _grouping_names(page):
    return page.evaluate("() => [...document.querySelectorAll('.tile[data-tile-id=\"%s\"] .cgg-row .cgg-name')].map((e) => e.textContent)" % GA)


def _order_button(page):
    return page.evaluate("() => document.querySelector('.tile[data-tile-id=\"%s\"] .cgg__order').textContent.trim()" % GA)


def test_the_push_writes_the_clustered_order_and_the_plot_shows_it_with_clustering_off(page, served):
    _open_plot(page, served, ONE, cluster={"groups": "all"})
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    clustered = _group_names(page)
    assert len(clustered) == 6
    _open_cluster(page)
    if page.is_disabled(PUSH):
        pytest.skip("the clustering happens to give the grouping's own order on this fixture")
    page.click(PUSH)
    until(page, "(id) => ((window.PanelManager.getPanel(id).getRecipe().order) || {}).mode === 'manual'", GA)
    assert _grouping_names(page)[:6] == [n.replace(" <i>small</i>", "") for n in clustered]
    assert _order_button(page).startswith("Order: manual")
    assert page.inner_text(f"{POP} .cgene-push-note__text") == "Cell types now uses this order."
    # the same plot with clustering off shows the same sequence
    page.check(f"{POP} .cgene-cluster-scope[data-scope='groups'] input[value='off']")
    until(page, "([s, want]) => { const p = document.querySelector(s + ' .cgene-plot'); const names = ['B cell','T cell','NK cell','Monocyte','Dendritic','Platelet <i>small</i>']; for (const a of ['xaxis','yaxis']) { const t = p.layout[a] && p.layout[a].ticktext; if (t) { const g = Array.from(t).filter(x => names.includes(x)); if (g.length === 6) return g.join() === want; } } return false; }", [TP, ",".join(clustered)])
    # Undo in the section undoes the grouping's step
    page.click(f"{POP} .cgene-push-undo")
    until(page, "(id) => !((window.PanelManager.getPanel(id).getRecipe().order) || {}).mode", GA)
    assert _order_button(page) == "Order ▾"


def test_sort_groups_by_size_pushes_when_it_differs_and_is_disabled_when_it_does_not(page, served):
    _open_plot(page, served, {**ONE, "order": {"by": "name"}}, sortGroups=True)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    _open_cluster(page)
    assert not page.is_disabled(PUSH)
    page.click(PUSH)
    # the plot's order is the default order of the groups: nothing is moved, so the rule goes and no place is stored
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().order", GA)
    assert _grouping_names(page)[:6] == ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
    until(page, "() => document.querySelector(\"[data-popover='cluster'] .az-pop-order__push\").disabled")
    assert page.inner_text(f"{POP} .az-pop-order__push + .az-pop-help") == "This plot already shows the grouping's order."


def _picture(page):
    return page.evaluate("""(s) => { const p = document.querySelector(s + ' .cgene-plot');
        return { x: p.layout.xaxis.ticktext && Array.from(p.layout.xaxis.ticktext), y: p.layout.yaxis.ticktext && Array.from(p.layout.yaxis.ticktext),
                 traces: p.data.filter(t => t.name !== 'size legend').map(t => ({ name: t.name || '', n: (t.x || t.z || []).length, marker: t.marker && JSON.stringify(t.marker.color) })) }; }""", TP)
    # the size legend is left out: the dots fill their cell, and the switch opens the grouping beside the plot, which narrows it, so the
    # sizes change with the tile and not with the axis (a column and a grouping draw the same in the same layout)


def test_edit_names_and_order_on_a_column_makes_a_grouping_and_the_plot_looks_the_same(page, served):
    cfg = {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}]), S1: SIG}
    _open(page, served, cfg)
    _drawn(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    before = _picture(page)
    _open_cluster(page)
    page.click(f"{POP} .cgene-make-grouping")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().cellAxis || {}).type === 'cell-group'", P)
    made = page.evaluate("() => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping').map(p => p.getId())")
    assert len(made) == 1
    _drawn(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    after = _picture(page)
    assert after["x"] == before["x"] and after["y"] == before["y"], (before["y"], after["y"])
    assert after["traces"] == before["traces"], (before["traces"], after["traces"])
    until(page, "() => { const e = document.activeElement; const r = e && e.closest && e.closest('.cgg-row'); return !!r && r.dataset.index === '0'; }")
    # one undo step: the column comes back
    page.evaluate("(id) => window.PanelManager.getPanel(id).undo()", P)
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().cellAxis || {}).type === 'obs'", P)


def test_edit_names_and_order_carries_the_unticked_groups_into_the_new_groupings_factor(page, served):
    # operator report (0.9.7): groups unticked on the plot are unticked in the same factor of the new grouping, which is then the one place
    # that says so; the plot draws the same, and one Undo brings the column back with its own unticks
    axis = {"type": "obs", "key": "cell_type", "unticked": ["c:B cell", "c:Gone"], "ticked": ["c:T cell"], "fixed": True}
    cfg = {P: _plot(cellAxis=axis, sections=[{"source": S1, "rows": "genes"}]), S1: SIG}
    _open(page, served, cfg)
    _drawn(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    before = _picture(page)
    _open_cluster(page)
    page.click(f"{POP} .cgene-make-grouping")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().cellAxis || {}).type === 'cell-group'", P)
    made = page.evaluate("() => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping').map(p => p.getId())")
    assert len(made) == 1
    factor = page.evaluate("(id) => window.PanelManager.getPanel(id).getRecipe().partitionings[0]", made[0])
    assert factor["unticked"] == ["c:B cell", "c:Gone"] and factor["ticked"] == ["c:T cell"] and factor["fixed"] is True and factor["rest"] == "exclude", factor
    now = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().cellAxis", P)
    assert not any(k in now for k in ("unticked", "ticked", "fixed", "levels")), now    # one source of truth
    _drawn(page)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    after = _picture(page)
    assert after["x"] == before["x"] and after["y"] == before["y"] and after["traces"] == before["traces"], (before, after)
    page.evaluate("(id) => window.PanelManager.getPanel(id).undo()", P)
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().cellAxis || {}).type === 'obs'", P)
    back = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().cellAxis", P)
    assert back["unticked"] == ["c:B cell", "c:Gone"], back


# ------------------------------------------------------------------ clustering decides a clustered axis (operator, 2026-11-30)

CLUSTER_NAMES = """(s) => { const p = document.querySelector(s + ' .cgene-plot');
    for (const a of ['xaxis', 'yaxis']) { const t = p.layout[a] && p.layout[a].ticktext;
        if (t && t.some((x) => /B cell|Monocyte|Dendritic/.test(x))) return Array.from(t).map((x) => x.replace(/ <i>small<\\/i>/, '')); }
    return null; }"""
# leaf positions of the groups' dendrogram: every leaf of the tree sits on a place of the group axis
LEAVES = """(s) => { const p = document.querySelector(s + ' .cgene-plot');
    const t = p.data.filter((d) => d.name === 'dendrogram groups'); const at = new Set();
    for (const d of t) for (const v of [...(d.x || []), ...(d.y || [])]) if (Number.isInteger(v)) at.add(v);
    return { traces: t.length, places: [...at].sort((a, b) => a - b) }; }"""


def _names(page):
    return page.evaluate(CLUSTER_NAMES, TP)


@pytest.mark.parametrize("mode", ["dots", "heatmap"])
def test_clustered_groups_follow_the_dendrogram_not_the_groupings_order_and_a_reorder_does_not_move_them(page, served, mode):
    manual = {**ONE, "order": chain_order([["c:Platelet"], ["c:Dendritic"]])}
    _open_plot(page, served, manual, mode=mode, cluster={"groups": "all"})
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data", TP)
    clustered = _names(page)
    assert len(clustered) == 6
    # the dendrogram is drawn over the same columns: its leaves are the group axis' places 0 to 5
    leaves = page.evaluate(LEAVES, TP)
    assert leaves["traces"] >= 1 and leaves["places"] == list(range(6)), leaves
    n = _calls(page)
    # the grouping is reordered every way the panel offers: the columns stay where the clustering put them, and nothing is asked
    for keys in ([["c:Monocyte"], ["c:NK cell"]], [["c:T cell"], ["c:B cell"], ["c:Platelet"]]):
        _set_order(page, keys)
        until(page, "([g, first]) => [...document.querySelectorAll(g + ' .cgg-row .cgg-name')][0].textContent === first", [f".tile[data-tile-id='{GA}']", keys[0][0][2:]])
        waits.expect_stays(lambda: _names(page) == clustered, "the clustered columns do not follow the grouping's order", page=page, seconds=1.0)
    assert _calls(page) == n, "a reorder asks the server for nothing"
    # clustering off: back to the grouping's order
    _open_cluster(page)
    page.check(f"{POP} .cgene-cluster-scope[data-scope='groups'] input[value='off']")
    until(page, "([s, want]) => { const p = document.querySelector(s + ' .cgene-plot'); for (const a of ['xaxis','yaxis']) { const t = p.layout[a] && p.layout[a].ticktext; if (t && t.some((x) => /B cell|Monocyte/.test(x))) return Array.from(t).slice(0, 3).map((x) => x.replace(/ <i>small<\\/i>/, '')).join() === want; } return false; }",
          [TP, "T cell,B cell,Platelet"])


def test_the_order_section_says_the_order_comes_from_clustering_while_it_is_on(page, served):
    _open_plot(page, served, {**ONE, "order": chain_order([["c:Platelet"]])}, cluster={"groups": "all"})
    until(page, "(s) => [...document.querySelectorAll(s + ' .ps-tag')].some((t) => t.textContent.trim() === 'Order: clustered')", TP)
    _open_cluster(page)
    assert _lines(page)[0] == ["This plot", "clustered", True]
    assert page.text_content(f"{POP} .az-pop-order__sentence") == "This plot's clustering wins here. Other panels show the grouping's order."


# the dendrogram's trees against the colours the dots show: a tree of two leaves joins them at the correlation distance of their two columns
TREES = """(s) => { const p = document.querySelector(s + ' .cgene-plot');
    const dots = p.data[0]; const cols = {};
    dots.x.forEach((gene, i) => { (cols[dots.y[i]] = cols[dots.y[i]] || {})[gene] = dots.marker.color[i]; });
    const corr = (a, b) => { const k = Object.keys(a).filter((g) => Number.isFinite(a[g]) && Number.isFinite(b[g]));
        const n = k.length; if (n < 3) return null; const ma = k.reduce((m, g) => m + a[g], 0) / n, mb = k.reduce((m, g) => m + b[g], 0) / n;
        let sab = 0, saa = 0, sbb = 0; for (const g of k) { sab += (a[g] - ma) * (b[g] - mb); saa += (a[g] - ma) ** 2; sbb += (b[g] - mb) ** 2; }
        return saa > 0 && sbb > 0 ? sab / Math.sqrt(saa * sbb) : null; };
    const names = p.layout.yaxis.ticktext.map((t) => t.replace(/ <i>small<\\/i>/, ''));
    const d = p.data.find((t) => t.name === 'dendrogram groups'); const out = []; let from = 0;
    for (let i = 0; i <= d.x.length; i++) { if (i === d.x.length || d.x[i] === null) {
        if (i - from === 4) { const [a, b, c, e] = [from, from + 1, from + 2, from + 3];
            if (d.x[a] === 0 && d.x[e] === 0) { const r = corr(cols[d.y[a]] || {}, cols[d.y[e]] || {});
                out.push({ pair: [names[d.y[a]], names[d.y[e]]], height: d.x[b], expected: r === null ? null : 1 - r }); } }
        from = i + 1; } }
    return out; }"""


@pytest.mark.parametrize("mode", ["dots"])
def test_every_tree_joins_the_columns_it_stands_over_at_their_own_distance_with_a_manual_order_in_the_way(page, served, mode):
    # a two-factor grouping clustered within its first factor, with a manual order that is neither the data's, nor reversed, nor sorted:
    # the blocks of the first factor follow the order, and each block's tree is over its own two columns
    two = {**TWO, "order": chain_order([["c:T cell", "c:treated"], ["c:Platelet", "c:ctrl"], ["c:NK cell", "c:ctrl"], ["c:Dendritic", "c:treated"]])}
    _open_plot(page, served, two, mode=mode, cluster={"groups": "first", "distance": "correlation"})
    until(page, "(s) => !!document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'dendrogram groups')", TP)
    trees = page.evaluate(TREES, TP)
    assert len(trees) == 6, trees
    checked = 0
    for t in trees:
        assert t["pair"][0].split(" | ")[0] == t["pair"][1].split(" | ")[0], f"a tree joins the two columns of one block: {t}"
        if t["expected"] is not None:
            checked += 1
            assert abs(t["height"] - t["expected"]) < 1e-6, f"the tree's height is not the distance of the columns it stands over: {t}"
    assert checked >= 3, trees
    # the blocks follow the grouping's order (T cell, Platelet, NK cell, then the rest): the tree is over the right columns after a reorder too
    names = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').layout.yaxis.ticktext.map((t) => t.replace(/ <i>small<\\/i>/, ''))", TP)
    assert [n.split(" | ")[0] for n in names[::2]][:3] == ["T cell", "Platelet", "NK cell"], names
    _set_order(page, [["c:Monocyte", "c:ctrl"], ["c:B cell", "c:treated"]])
    until(page, "([g, first]) => [...document.querySelectorAll(g + ' .cgg-row .cgg-name')][0].textContent.startsWith(first)", [f".tile[data-tile-id='{GA}']", "Monocyte"])
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').layout.yaxis.ticktext[0].startsWith('Monocyte')", TP)
    after = page.evaluate(TREES, TP)
    assert len(after) == 6
    for t in after:
        assert t["pair"][0].split(" | ")[0] == t["pair"][1].split(" | ")[0], t
        if t["expected"] is not None:
            assert abs(t["height"] - t["expected"]) < 1e-6, t
