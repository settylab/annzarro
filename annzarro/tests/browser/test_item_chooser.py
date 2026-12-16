"""The item chooser (ui/item-chooser.js, UX 7 of design-sets-order-ux.md) in a real browser, once for each kind of consumer:
a Cell Plot axis, a Count Plot input and a set's condition. Each one picks a gene that is not focused by searching for it,
checks that typing narrows the list, that the gene stays when the focus moves (locked), and that "Focused gene" follows again
(a set's condition follows the focused gene like an axis, 0.9.4). A gene picked by name has no usable lock: the lock belongs to
"Focused gene" only.

The wait is for the answer to the typed query (GENE010 to GENE019), never for the list the focus itself asks for: focusing the
field lists the sets only, and the server is not asked before the first keystroke.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import test_cell_group_plots as base  # noqa: E402
from annzarro.tests.browser import test_count_set_conditions as cond  # noqa: E402
from annzarro.tests.browser import test_gene_plot_group_stat as gp  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

served = cc.served
page = cc.page
CC, S, DRAFT = cc.CC, cc.S, cond.DRAFT
FOCUS, FAR, NEAR = gstore.gene(3), gstore.gene(17), gstore.gene(5)


def _focus(page, gene):
    cc._focus_gene(page, gene)


def _search(page, root, gene_query):
    """Type into the chooser's field and wait for the answer to that query (not for the list the focus asks for)."""
    box = f"{root} input[data-field='item-search']"
    page.fill(box, gene_query)
    return box


def _names(page, root):
    return page.eval_on_selector_all(f"{root} .name-picker-option", "els => els.map(e => e.firstChild.textContent)")


def _entries(page, select):
    """The chooser select's entries as (kind, text), in order."""
    return page.eval_on_selector_all(f"{select} option", "els => els.map(e => [e.dataset.kind || '', e.textContent])")


def _chosen(page, select):
    return page.evaluate("(s) => { const o = document.querySelector(s).selectedOptions[0]; return [o.dataset.kind || '', o.textContent]; }", select)


def _pick_by_search(page, root, gene):
    box = _search(page, root, gene)
    until(page, "([r, g]) => [...document.querySelectorAll(r + ' .name-picker-option')].some(o => o.firstChild.textContent === g)", [root, gene])
    page.click(f"{root} .name-picker-option:has-text('{gene}')")
    return box


def test_a_cell_plot_axis_finds_a_gene_by_search_keeps_it_and_follows_the_focus_again(page, served):
    color = f'{base.C} select.axis-column-select[data-axis="color"]'
    root = f'{base.C} .axis-selector:has(select.axis-column-select[data-axis="color"])'
    base._open(page, served, {base.P: base._plot(color={"type": "layer", "key": "X", "column": ""})})
    _focus(page, FOCUS)
    until(page, "(s) => { const e = document.querySelector(s); return !!e && e.options.length > 0 && e.options[0].textContent.includes('%s'); }" % FOCUS, color)
    assert _entries(page, color)[0] == ["focus", f"Focused gene {FOCUS}"]
    assert page.locator(f"{root} input[data-field='item-search']").count() == 1

    # typing narrows: GENE010 to GENE019 (the answer to "GENE01", not the whole list)
    _search(page, root, "GENE01")
    until(page, "(r) => document.querySelectorAll(r + ' .name-picker-option').length === 10", root)
    assert _names(page, root) == [gstore.gene(i) for i in range(10, 20)]

    _pick_by_search(page, root, FAR)
    until(page, "(id) => { const c = window.PanelManager.getPanel(id).getConfig().color; return c.column === '%s' && c.locked === true; }" % FAR, base.P)
    until(page, "(s) => document.querySelector(s).selectedOptions[0].dataset.kind === 'kept'", color)
    assert _chosen(page, color) == ["kept", f"Locked gene {FAR}"]
    assert _entries(page, color)[0] == ["focus", f"Focused gene {FOCUS}"], "the focus stays listed, first"
    assert page.locator(f'{base.C} button.axis-lock-btn[data-axis="color"].active').count() == 1, "the lock button shows the keep"

    # the focus moves elsewhere: the locked gene stays, the focused entry follows the focus
    _focus(page, NEAR)
    until(page, "(s) => document.querySelector(s).options[0].textContent.includes('%s')" % NEAR, color)
    waits.expect_stays(lambda: page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color.column", base.P) == FAR,
                       "a locked gene keeps its place when the focus moves: there is no event to wait for", page=page)

    # "Focused gene" is the way back to following
    page.select_option(color, index=0)
    until(page, "(id) => { const c = window.PanelManager.getPanel(id).getConfig().color; return c.column === '%s' && !c.locked; }" % NEAR, base.P)
    _focus(page, FOCUS)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.column === '%s'" % FOCUS, base.P)
    # this row's last pick is listed, so it is one choice away
    assert ["recent", FAR] in _entries(page, color)


def test_a_count_plot_input_finds_a_gene_by_search_keeps_it_and_follows_the_focus_again(page, served):
    x = {"source": {"type": "layer", "key": "X", "column": FOCUS}}
    cc._open(page, served, {CC: cc._count(mode="histogram", x=x)})
    _focus(page, FOCUS)
    cc._drawn(page, "histogram")
    row = f"{S} [data-row='x']"
    select = f"{row} select.axis-column-select"
    until(page, "(s) => !!document.querySelector(s) && document.querySelector(s).options.length > 0", select)
    assert _entries(page, select)[0] == ["focus", f"Focused gene {FOCUS}"]

    _search(page, row, "GENE01")
    until(page, "(r) => document.querySelectorAll(r + ' .name-picker-option').length === 10", row)
    assert _names(page, row) == [gstore.gene(i) for i in range(10, 20)]

    steps = page.evaluate(f"() => window.PanelManager.getPanel('{CC}')._debugState().undo")
    _pick_by_search(page, row, FAR)
    until(page, f"() => {{ const x = window.PanelManager.getPanel('{CC}').getConfig().x; return x.source.column === '{FAR}' && x.locked === true; }}")
    assert page.evaluate(f"() => window.PanelManager.getPanel('{CC}')._debugState().undo") == steps + 1, "one pick is one undo step"
    cc._drawn(page, "histogram", f"c.x.source.column === '{FAR}'")
    until(page, "(s) => document.querySelector(s).selectedOptions[0].dataset.kind === 'kept'", select)
    assert _chosen(page, select) == ["kept", f"Locked gene {FAR}"]

    _focus(page, NEAR)
    waits.expect_stays(lambda: cc._config(page)["x"]["source"]["column"] == FAR,
                       "a locked gene keeps its place when the focus moves: there is no event to wait for", page=page)

    page.select_option(select, index=0)
    until(page, f"() => {{ const x = window.PanelManager.getPanel('{CC}').getConfig().x; return x.source.column === '{NEAR}' && !x.locked; }}")
    _focus(page, FOCUS)
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().x.source.column === '{FOCUS}'")

    # an old link (no `locked`, a gene stored) reads as before: it follows the focus
    assert "locked" not in cc._config(page)["x"]


def test_a_set_condition_keeps_a_named_gene_and_follows_when_focused_gene_is_chosen(page, served):
    cond._condition(page, served, [cond.LEVELS])
    _focus(page, FOCUS)
    page.select_option(f"{DRAFT} .axis-type-select", "layer")
    select = f"{DRAFT} .axis-column-select"
    until(page, "(s) => document.querySelector(s).options.length > 1", select)
    assert _entries(page, select)[0] == ["focus", f"Focused gene {FOCUS}"]

    _search(page, DRAFT, "GENE01")
    until(page, "(r) => document.querySelectorAll(r + ' .name-picker-option').length === 10", DRAFT)
    assert _names(page, DRAFT) == [gstore.gene(i) for i in range(10, 20)]
    _pick_by_search(page, DRAFT, FAR)
    until(page, "(s) => document.querySelector(s).value === '%s'" % FAR, select)
    assert _chosen(page, select) == ["kept", f"Locked gene {FAR}"]

    # the focus moves: a named gene does not follow
    _focus(page, NEAR)
    waits.expect_stays(lambda: page.input_value(select) == FAR, "a named gene never follows the focus: there is no event to wait for", page=page)

    # "Focused gene" makes the condition follow: it stores the focused gene with `follows`, without a lock
    page.select_option(select, index=0)
    page.select_option(f"{DRAFT} select[data-field='op']", ">")
    page.fill(f"{DRAFT} input[data-field='value']", "0")
    page.press(f"{DRAFT} input[data-field='value']", "Enter")
    until(page, f"() => (window.PanelManager.getPanel('{CC}').getConfig().sets || []).length === 2")
    source = cc._config(page)["sets"][1]["source"]
    assert source["type"] == "layer" and source["column"] == NEAR, source
    assert "locked" not in cc._config(page)["sets"][1] and cc._config(page)["sets"][1].get("follows") is True


def test_a_narrow_gene_plot_row_has_a_search_button_that_opens_the_field_and_keeps_the_row_on_one_line(page, served):
    """A grouping's row of a Gene Plot at about 350 px has no room for the field: a magnifier over the end of the item select opens it."""
    gp._open(page, served, {gp.G: gp._plot(x=gp._stat(), y={"type": "layer", "key": "logged", "column": "CELL0003"}), gp.GA: gp._grouping()})
    page.wait_for_selector(gp.axis_sets.button(gp.C, "x"), timeout=30000)
    row = f'{gp.C} .axis-selector:has(select.axis-column-select[data-axis="y"])'
    until(page, "(r) => !!document.querySelector(r + ' .item-chooser--compact')", row)
    heights = page.evaluate("""(c) => ['x', 'y'].map((a) => { const r = document.querySelector(c + ` select.axis-type-select[data-axis="${a}"]`).closest('.axis-selector');
        return [Math.round(r.getBoundingClientRect().height), Math.round(r.querySelector('.axis-type-select').getBoundingClientRect().height)]; })""", gp.C)
    assert all(h <= one + 6 for h, one in heights), heights
    assert page.is_visible(f"{row} .item-chooser__open") and not page.is_visible(f"{row} input[data-field='item-search']")
    page.click(f"{row} .item-chooser__open")
    page.wait_for_selector(f"{row} input[data-field='item-search']", state="visible")
    _search(page, row, "CELL001")
    until(page, "(r) => document.querySelectorAll(r + ' .name-picker-option').length === 10", row)
    page.click(f"{row} .name-picker-option:has-text('CELL0012')")
    until(page, "(id) => { const c = window.PanelManager.getPanel(id).getConfig().y; return c.column === 'CELL0012' && c.locked === true; }", gp.G)
    assert not page.is_visible(f"{row} input[data-field='item-search']"), "the field closes after a pick"


# ------------------------------------------------------------------ the lock belongs to "Focused gene" only

NAMED = "A named gene does not follow the focus."


def _unusable(page, button):
    until(page, "(s) => { const b = document.querySelector(s); return !!b && b.disabled && b.title.startsWith('%s'); }" % NAMED, button)


def _usable(page, button):
    until(page, "(s) => { const b = document.querySelector(s); return !!b && !b.disabled; }", button)


def test_a_cell_plot_axis_locks_only_the_focused_gene_and_a_named_gene_has_no_usable_lock(page, served):
    color = f'{base.C} select.axis-column-select[data-axis="color"]'
    root = f'{base.C} .axis-selector:has(select.axis-column-select[data-axis="color"])'
    button = f'{base.C} button.axis-lock-btn[data-axis="color"]'
    base._open(page, served, {base.P: base._plot(color={"type": "layer", "key": "X", "column": ""})})
    _focus(page, FOCUS)
    until(page, "(s) => { const e = document.querySelector(s); return !!e && e.options.length > 0 && e.options[0].textContent.includes('%s'); }" % FOCUS, color)
    _usable(page, button)
    _pick_by_search(page, root, FAR)
    until(page, "(id) => { const c = window.PanelManager.getPanel(id).getConfig().color; return c.column === '%s' && c.locked === true; }" % FAR, base.P)
    _unusable(page, button)

    # Focused gene again follows, and now it can be locked and unlocked
    page.select_option(color, index=0)
    until(page, "(id) => { const c = window.PanelManager.getPanel(id).getConfig().color; return c.column === '%s' && !c.locked; }" % FOCUS, base.P)
    _usable(page, button)
    page.click(button)
    until(page, "(id) => { const c = window.PanelManager.getPanel(id).getConfig().color; return c.column === '%s' && c.locked === true; }" % FOCUS, base.P)
    _usable(page, button)
    # the focus moves on: what is locked is now just that gene, so the lock is off until Focused gene is chosen
    _focus(page, NEAR)
    _unusable(page, button)
    page.select_option(color, index=0)
    until(page, "(id) => { const c = window.PanelManager.getPanel(id).getConfig().color; return c.column === '%s' && !c.locked; }" % NEAR, base.P)
    _usable(page, button)


def test_a_count_plot_input_locks_only_the_focused_gene_and_a_named_gene_has_no_usable_lock(page, served):
    x = {"source": {"type": "layer", "key": "X", "column": FOCUS}}
    cc._open(page, served, {CC: cc._count(mode="histogram", x=x)})
    _focus(page, FOCUS)
    cc._drawn(page, "histogram")
    row = f"{S} [data-row='x']"
    select = f"{row} select.axis-column-select"
    button = f"{row} button.axis-lock-btn"
    until(page, "(s) => !!document.querySelector(s) && document.querySelector(s).options.length > 0", select)
    _usable(page, button)
    _pick_by_search(page, row, FAR)
    until(page, f"() => {{ const x = window.PanelManager.getPanel('{CC}').getConfig().x; return x.source.column === '{FAR}' && x.locked === true; }}")
    _unusable(page, button)

    page.select_option(select, index=0)
    until(page, f"() => {{ const x = window.PanelManager.getPanel('{CC}').getConfig().x; return x.source.column === '{FOCUS}' && !x.locked; }}")
    _usable(page, button)
    page.click(button)
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().x.locked === true")
    _usable(page, button)
    _focus(page, NEAR)
    _unusable(page, button)
    page.select_option(select, index=0)
    until(page, f"() => {{ const x = window.PanelManager.getPanel('{CC}').getConfig().x; return x.source.column === '{NEAR}' && !x.locked; }}")
    _usable(page, button)


def test_a_set_condition_locks_only_the_focused_gene_and_a_named_gene_has_no_usable_lock(page, served):
    cond._condition(page, served, [cond.LEVELS])
    _focus(page, FOCUS)
    page.select_option(f"{DRAFT} .axis-type-select", "layer")
    select = f"{DRAFT} .axis-column-select"
    button = f"{DRAFT} button.axis-lock-btn"
    until(page, "(s) => document.querySelector(s).options.length > 1", select)
    _usable(page, button)
    _pick_by_search(page, DRAFT, FAR)
    until(page, "(s) => document.querySelector(s).value === '%s'" % FAR, select)
    _unusable(page, button)
    # a click on a disabled button changes nothing
    page.click(button, force=True)
    waits.expect_stays(lambda: page.input_value(select) == FAR and page.is_disabled(button), "a disabled lock does nothing: there is no event to wait for", page=page)

    page.select_option(select, index=0)
    until(page, "(s) => document.querySelector(s).value === '%s'" % FOCUS, select)
    _usable(page, button)
    page.click(button)
    until(page, "(s) => !!document.querySelector(s) && document.querySelector(s).classList.contains('active')", button)
    _focus(page, NEAR)
    _unusable(page, button)


# ------------------------------------------------------------------ the control shows what is drawn (0.9.6)

def _bars_of(page, gene):
    """Whether every bar is the mean of `gene` in its level."""
    got = cc._bars(page)
    want = cc._means(gene)
    return bool(got) and all(abs(y - want[ct]) <= 1e-5 * max(1.0, abs(y)) for (ct, _), y in got.items())


def _height_row(page, served, gene):
    """A bar plot of cells per cell type whose height is the mean of the focused gene, the focus set to `gene`."""
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CELL_TYPE)})
    cc._drawn(page, "bar")
    cc._focus_gene(page, gene)
    cc.pick_method(page.locator(f"{S} .ccnt-value"), "stat")
    cc._drawn(page, "bar", f"c.measure && c.measure.source.column === '{gene}'")
    return f"{S} [data-row='measure']"


def test_the_bar_height_row_shows_the_searched_gene_it_draws_with_a_named_lock(page, served):
    """A gene found with the row's search field is what the bars draw, so it is what the select shows, and the lock is off."""
    row = _height_row(page, served, FOCUS)
    select, button = f"{row} select.axis-column-select", f"{row} button.axis-lock-btn"
    _pick_by_search(page, row, FAR)
    cc._drawn(page, "bar", f"c.measure.source.column === '{FAR}'")
    assert cc._config(page)["measure"].get("locked") is True
    until(page, "(s) => document.querySelector(s).selectedOptions[0].dataset.kind === 'kept'", select)
    assert _chosen(page, select) == ["kept", f"Locked gene {FAR}"]
    _unusable(page, button)
    assert _bars_of(page, FAR)

    # the focus moves: the named gene stays, in the bars and in the select
    _focus(page, NEAR)
    waits.expect_stays(lambda: cc._config(page)["measure"]["source"]["column"] == FAR and _chosen(page, select)[1] == f"Locked gene {FAR}",
                       "a named gene keeps its place when the focus moves: there is no event to wait for", page=page)

    # Focused gene again follows the focus and can be locked
    page.select_option(select, index=0)
    cc._drawn(page, "bar", f"c.measure.source.column === '{NEAR}' && !c.measure.locked")
    assert _chosen(page, select) == ["focus", f"Focused gene {NEAR}"]
    _usable(page, button)
    assert _bars_of(page, NEAR)
    _focus(page, FOCUS)
    cc._drawn(page, "bar", f"c.measure.source.column === '{FOCUS}'")
    assert _chosen(page, select) == ["focus", f"Focused gene {FOCUS}"]


def test_a_bar_height_kept_by_name_reads_back_from_a_link_as_that_gene(page, served):
    """After a reload from the link, the select shows the stored choice: the named gene, or the focused gene."""
    measure = {"stat": "mean", "source": {"type": "layer", "key": "X", "column": FAR}, "locked": True}
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CELL_TYPE, value={"kind": "measure"}, measure=measure)})
    _focus(page, FOCUS)
    cc._drawn(page, "bar", f"c.measure.source.column === '{FAR}'")
    row = f"{S} [data-row='measure']"
    select = f"{row} select.axis-column-select"
    until(page, "(s) => !!document.querySelector(s) && document.querySelector(s).options.length > 0 && !document.querySelector(s).disabled", select)
    assert _chosen(page, select) == ["kept", f"Locked gene {FAR}"]
    _unusable(page, f"{row} button.axis-lock-btn")
    assert _bars_of(page, FAR)


def test_the_rows_recent_picks_stay_in_memory_and_no_config_link_or_storage_carries_them(page, served):
    """Recents let a row switch back quickly, but live in memory only: the config (what a panel set and a saved session carry),
    the link and the browser's storage hold the row's `column` and `locked`, never a gene it only passed through."""
    x = {"source": {"type": "layer", "key": "X", "column": FOCUS}}
    cc._open(page, served, {CC: cc._count(mode="histogram", x=x)})
    _focus(page, FOCUS)
    cc._drawn(page, "histogram")
    row = f"{S} [data-row='x']"
    select = f"{row} select.axis-column-select"
    until(page, "(s) => !!document.querySelector(s) && document.querySelector(s).options.length > 0", select)
    _pick_by_search(page, row, FAR)
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().x.source.column === '{FAR}'")
    _pick_by_search(page, row, NEAR)
    until(page, f"() => window.PanelManager.getPanel('{CC}').getConfig().x.source.column === '{NEAR}'")
    until(page, "(s) => [...document.querySelector(s).options].some(o => o.dataset.kind === 'recent' && o.value === '%s')" % FAR, select)
    # captureView() is what a link, a saved panel set and a saved session are made of
    held = page.evaluate("""() => JSON.stringify([window.sessionManager.captureView(), window.PanelManager.getPanel('%s').getConfig(),
        decodeURIComponent(location.href), Object.entries(localStorage), Object.entries(sessionStorage)])""" % CC)
    assert FAR not in held, "a gene the row only passed through is carried nowhere"
    assert cc._config(page)["x"] == {"source": {"type": "layer", "key": "X", "column": NEAR}, "locked": True}
    assert cc._captured(page)[CC]["x"] == cc._config(page)["x"], "the captured view carries the row's column and lock, nothing else"


def test_a_top_level_factor_row_keeps_a_searched_gene_as_a_named_gene(page, served):
    """The factor row had the bar-height row's fault: its apply callback dropped the lock, so the pick was stored unlocked."""
    obs = lambda k: {"source": {"type": "obs", "key": k}}  # noqa: E731
    cc._open(page, served, {CC: cc._count(mode="hist2d", x=obs("depth"), y=obs("score"), value={"kind": "top_level", "factor": obs("sample")})})
    _focus(page, FOCUS)
    row = f"{S} [data-row='factor']"
    select, button = f"{row} select.axis-column-select", f"{row} button.axis-lock-btn"
    page.select_option(f"{row} select.axis-type-select", "layer")
    until(page, "(s) => !!document.querySelector(s) && document.querySelector(s).options.length > 1 && !document.querySelector(s).disabled", select)
    _pick_by_search(page, row, FAR)
    until(page, f"() => {{ const f = window.PanelManager.getPanel('{CC}').getConfig().value.factor; return f.source.column === '{FAR}' && f.locked === true; }}")
    until(page, "(s) => document.querySelector(s).selectedOptions[0].dataset.kind === 'kept'", select)
    assert _chosen(page, select) == ["kept", f"Locked gene {FAR}"]
    _unusable(page, button)


def test_a_set_condition_stores_a_searched_gene_as_a_locked_one_and_shows_it(page, served):
    """The condition's apply path takes the lock from the setting the chooser wrote: a named gene is stored `locked`, never `follows`."""
    cond._condition(page, served, [cond.LEVELS])
    _focus(page, FOCUS)
    page.select_option(f"{DRAFT} .axis-type-select", "layer")
    select = f"{DRAFT} .axis-column-select"
    until(page, "(s) => document.querySelector(s).options.length > 1", select)
    _pick_by_search(page, DRAFT, FAR)
    until(page, "(s) => document.querySelector(s).value === '%s'" % FAR, select)
    assert _chosen(page, select) == ["kept", f"Locked gene {FAR}"]
    _unusable(page, f"{DRAFT} button.axis-lock-btn")
    page.select_option(f"{DRAFT} select[data-field='op']", ">")
    page.fill(f"{DRAFT} input[data-field='value']", "0")
    page.press(f"{DRAFT} input[data-field='value']", "Enter")
    until(page, f"() => (window.PanelManager.getPanel('{CC}').getConfig().sets || []).length === 2")
    stored = cc._config(page)["sets"][1]
    assert stored["source"]["column"] == FAR and stored.get("locked") is True and "follows" not in stored, stored
