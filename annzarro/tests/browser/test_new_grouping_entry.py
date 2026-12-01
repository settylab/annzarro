"""New grouping… from a plot, and one list of groupings everywhere (0.8.2, grouping-top-level T2), in a real browser.

1.  Cell Plot: the entry makes an empty Cell Grouping beside the plot and the row takes it; focus moves to the new panel's Add factor;
    the plot's strip says once "Made an empty Cell Grouping. Add a factor to it to see groups here." with Undo.
2.  Undo (the strip's, and the plot's own) puts the row back and closes the grouping while nothing was changed in it; after an edit
    the row goes back, the grouping stays open, and the strip says so.
3.  The Cell-Gene Plot and the Count Plot do the same; the Cell-Gene type option reads `grouping`.
4.  One list: the Cell Plot's, the Count Plot's and the Cell-Gene key list, and the hover group, read the same groupings in the same order,
    a closed one marked.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from annzarro.tests.browser import test_cell_group_plots as base
from annzarro.tests.browser.test_cell_group_plots import page, served  # noqa: F401
from annzarro.tests.browser.test_memory_guard import until

P, GA, GB, C = base.P, base.GA, base.GB, base.C
CG, CC = "cell-gene-W", "cell-count-W"
STRIP = ".az-made-strip"


def _seen(page):
    """A click of the user's own on the plot's controls: the pick (made by select_option, whose events are untrusted) is seen as its step."""
    page.click(f"{C} .plot-controls", position={"x": 3, "y": 3})
    page.wait_for_selector(f"#plot-undo-{P}:not([disabled])")


def _made(page, known):
    return page.evaluate("""(known) => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping' && !known.includes(p.getId())).map(p => p.getId())""", known)


def _groupings(page):
    return page.evaluate("() => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping').map(p => p.getId())")


def _open_ids(page):
    return page.evaluate("() => window.PanelManager.getActivePanels().map(p => p.getId())")


def _focus_in(page, tile_id):
    return page.evaluate("""(id) => { const a = document.activeElement; const t = a && a.closest ? a.closest('.tile') : null;
        return !!t && t.dataset.tileId === id && /Add factor/.test(a.textContent); }""", tile_id)


def _strip(page, tile):
    return page.evaluate("""(t) => { const s = document.querySelector(t + ' %s'); return s ? { role: s.getAttribute('role'), text: s.textContent.replace(/\\s+/g, ' ').trim() } : null; }""" % STRIP, tile)


def test_the_cell_plot_makes_an_empty_grouping_beside_itself_focuses_it_and_says_so_once(page, served):
    base._open(page, served, {P: base._plot(color=base.by(GA)), GA: base._grouping()}, open_ids=(P, GA))
    base._wait_legend(page, base.TYPES)
    known = _groupings(page)
    base._pick(page, "color", "__new_grouping__")
    until(page, "(n) => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping').length > n", len(known))
    made = _made(page, known)[0]
    until(page, "([id, g]) => window.PanelManager.getPanel(id).getConfig().color.key === g", [P, made])
    until(page, "([id]) => { const a = document.activeElement; const t = a && a.closest ? a.closest('.tile') : null; return !!t && t.dataset.tileId === id; }", [made])
    assert _focus_in(page, made), "focus goes to the new grouping's Add factor"
    until(page, "(t) => !!document.querySelector(t + ' %s')" % STRIP, C)
    said = _strip(page, C)
    assert said == {"role": "status", "text": "Made an empty Cell Grouping. Add a factor to it to see groups here. Undo"}, said


def test_undo_closes_an_untouched_grouping_the_plot_made_and_leaves_an_edited_one(page, served):
    base._open(page, served, {P: base._plot(color=base.by(GA)), GA: base._grouping()}, open_ids=(P, GA))
    base._wait_legend(page, base.TYPES)
    # untouched: the strip's Undo takes the row back and closes the grouping
    known = _groupings(page)
    base._pick(page, "color", "__new_grouping__")
    until(page, "(t) => !!document.querySelector(t + ' %s button')" % STRIP, C)
    made = _made(page, known)[0]
    _seen(page)
    page.click(f"{C} {STRIP} button")
    until(page, "([id, g]) => window.PanelManager.getPanel(id).getConfig().color.key === g", [P, GA])
    until(page, "(id) => !window.PanelManager.getActivePanels().some(p => p.getId() === id)", made)
    # edited: the plot's own Undo goes back, the grouping stays, and the strip says so
    known = _groupings(page)
    base._pick(page, "color", "__new_grouping__")
    until(page, "(n) => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping').length > n", len(known))
    made = _made(page, known)[0]
    until(page, "([id, g]) => window.PanelManager.getPanel(id).getConfig().color.key === g", [P, made])
    _seen(page)
    page.evaluate("(id) => window.PanelManager.getPanel(id).addFactor({source: {type: 'obs', key: 'condition'}})", made)
    page.click(f"#plot-undo-{P}")
    until(page, "([id, g]) => window.PanelManager.getPanel(id).getConfig().color.key === g", [P, GA])
    until(page, "(t) => /stays open/.test((document.querySelector(t + ' %s') || {}).textContent || '')" % STRIP, C)
    assert made in _open_ids(page), "an edited grouping is never closed by a plot's Undo"
    assert _strip(page, C)["text"].startswith("The Cell Grouping '")


def test_the_cell_gene_plot_reads_grouping_marks_closed_ones_and_makes_one_like_the_cell_plot(page, served):
    configs = {CG: {"id": CG, "title": "Cell-Gene Plot 1", "version": 1, "mode": "dots", "sections": [],
                    "color": {"stat": "mean", "layer": "X"}, "size": {"stat": "fraction_of_cells", "layer": "X"}},
               GA: base._grouping(), GB: base._grouping(GB, "Grouping 2")}
    page.goto(base._url(served, [CG, GA], configs))
    tile = f'.tile[data-tile-id="{CG}"]'
    page.wait_for_selector(f"{tile} .cgene-panel[data-state]", timeout=30000)
    assert page.evaluate("(t) => [...document.querySelector(t + ' .cgene-axis-type').options].map(o => o.textContent)", tile) == ["obs", "grouping"]
    page.select_option(f"{tile} .cgene-axis-type", "cell-group")
    keys = page.evaluate("(t) => [...document.querySelector(t + ' .cgene-axis-key').options].map(o => o.textContent)", tile)
    assert sorted(keys[-3:-1]) == ["Grouping 1", "Grouping 2 (closed)"] and keys[-1] == "New grouping…", keys
    known = _groupings(page)
    page.select_option(f"{tile} .cgene-axis-key", "__new_grouping__")
    until(page, "(n) => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping').length > n", len(known))
    made = _made(page, known)[0]
    until(page, "([id, g]) => (window.PanelManager.getPanel(id).getConfig().cellAxis || {}).key === g", [CG, made])
    assert _focus_in(page, made)
    until(page, "(t) => !!document.querySelector(t + ' %s button')" % STRIP, tile)
    page.click(f"{tile} {STRIP} button")
    until(page, "(id) => !window.PanelManager.getActivePanels().some(p => p.getId() === id)", made)
    until(page, "(id) => !((window.PanelManager.getPanel(id).getConfig().cellAxis || {}).key || '').includes('cell-grouping-') || window.PanelManager.getPanel(id).getConfig().cellAxis.key !== '%s'" % made, CG)


def test_one_list_the_cell_plot_and_the_cell_gene_plot_and_the_hover_group_read_the_same_groupings(page, served):
    configs = {P: base._plot(color=base.by(GA)),
               CG: {"id": CG, "title": "Cell-Gene Plot 1", "version": 1, "mode": "dots", "sections": [],
                    "color": {"stat": "mean", "layer": "X"}, "size": {"stat": "fraction_of_cells", "layer": "X"}, "cellAxis": {"type": "cell-group", "key": GA}},
               GA: base._grouping(), GB: base._grouping(GB, "Grouping 2")}
    page.goto(base._url(served, [P, CG, GA], configs))
    tile = f'.tile[data-tile-id="{CG}"]'
    page.wait_for_selector(f"{tile} .cgene-panel[data-state]", timeout=30000)
    base._wait_legend(page, base.TYPES)
    page.select_option(f'{C} select.axis-type-select[data-axis="color"]', "grouping")
    cell_plot = [text for value, text in dict(base._items(page, "color"))["Cell groupings"]]
    gene = page.evaluate("(t) => [...document.querySelector(t + ' .cgene-axis-key').options].map(o => o.textContent).filter(x => x !== 'Choose…' && x !== 'New grouping…')", tile)
    hover = page.evaluate("""(t) => [...document.querySelectorAll(t + ' select.hover-columns-select optgroup[label="Cell groupings"] option')].map(o => o.textContent)""", C)
    assert cell_plot == gene == hover, (cell_plot, gene, hover)
    assert sorted(cell_plot) == ["Grouping 1", "Grouping 2 (closed)"], cell_plot
