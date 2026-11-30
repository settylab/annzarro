"""A Count Plot follows its grouping's order as the grouping is edited, with no reload (0.8.2; operator: "changing the group order does
not seem to impact the order in legend or drawing in the cell count bar plot").

The grouping is the Count Plot's X, its Color by, or both; its order is changed every way the panel offers (a move from the keyboard, a
drag by the grip, Order ▾ by name and by cells, Reverse) and the bars, the stack and the legend are read after each, against the group
list's own order.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served = cc.served
page = cc.page
CC, GA, S = cc.CC, cc.GA, cc.S
G = f'.tile[data-tile-id="{GA}"]'
GROUPING = {"type": "cell-group", "key": GA}
MENU = "[data-popover='order']"
LEVELS = ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]


def _grouping(**extra):
    return {"id": GA, "title": "Cell types", "version": 1, "partitionings": [cc.CELL_TYPE], **extra}


def _list(page):
    return page.evaluate("(g) => [...document.querySelectorAll(g + ' .cgg-row .cgg-name')].map((e) => e.textContent)", G)


# A plot is purged and drawn again when its table changes (a grouping's order moved): between the two its `data` and `layout` are
# undefined. A wait that reads them must treat that as "not yet", or it raises in a busy run. Both read through these.
BARS_OF = """(p) => (p && p.data ? p.data.filter((t) => t.meta !== 'az-legend' && t.type === 'bar').map((t) => t.name).filter((n) => n !== undefined) : null)"""
TICKS_OF = """(p) => (p && p.layout && p.layout.xaxis && p.layout.xaxis.ticktext ? Array.from(p.layout.xaxis.ticktext) : null)"""


def _bars_now(page, selector):
    """The bar traces' names of the plot under `selector`, or None while it has no figure (before its first draw, or between a purge and the next)."""
    return page.evaluate("(s) => (" + BARS_OF + ")(document.querySelector(s + ' .ccnt-plot'))", selector)


def _plot(page):
    """The ticks of X, and the names of the traces (the stack and the legend) of the plot."""
    return page.evaluate("""(s) => { const p = document.querySelector(s + ' .ccnt-plot');
        return { ticks: (""" + TICKS_OF + """)(p), traces: (""" + BARS_OF + """)(p) || [] }; }""", S)


def _open(page, served, field, input_extra=None, **count):
    extra = input_extra or {}
    grouping_input = {"source": GROUPING, **extra}
    if field == "x":
        config = dict(x=grouping_input, split=cc.CONDITION)
    elif field == "split":
        config = dict(x=cc.CONDITION, split=grouping_input)
    else:
        config = dict(x=grouping_input, split={"source": GROUPING})
    cc._open(page, served, {CC: cc._count(mode="bar", **config, **count), GA: _grouping()}, open_ids=(CC, GA))
    cc._drawn(page, "bar")
    page.wait_for_selector(f"{G} .cgg-row", timeout=30000)


def _follows(page, field):
    """The plot shows the group list's order, as the user sees it, in the ticks (X) and in the stack and legend (Color by)."""
    want = _list(page)
    if field in ("x", "both"):
        until(page, "([s, want]) => { const t = (" + TICKS_OF + ")(document.querySelector(s + ' .ccnt-plot')); return !!t && t.join() === want.join(); }", [S, want])
    if field in ("split", "both"):
        # a vertical stack is drawn upside down (the first group on top): its traces are in reverse of the group list
        until(page, "([s, want]) => { const names = (" + BARS_OF + ")(document.querySelector(s + ' .ccnt-plot')); return !!names && names.slice().reverse().join() === want.join(); }", [S, want])
    return want


def _focus_row(page, name):
    page.evaluate("""([g, name]) => { const row = [...document.querySelectorAll(g + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === name); row.focus(); }""", [G, name])
    until(page, "([g, name]) => { const e = document.activeElement; return !!e && e.classList.contains('cgg-row') && e.querySelector('.cgg-name').textContent === name; }", [G, name])


def _choose(page, key):
    page.click(f"{G} .cgg__order")
    page.wait_for_selector(MENU)
    page.click(f"{MENU} [data-order='{key}']")
    page.wait_for_selector(MENU, state="detached")


FIELDS = ["split", "x", "both"]


@pytest.mark.parametrize("field", FIELDS)
def test_the_plot_follows_a_move_from_the_keyboard(page, served, field):
    _open(page, served, field)
    assert _follows(page, field) == LEVELS
    _focus_row(page, "B cell")
    page.keyboard.press("Alt+ArrowDown")
    page.keyboard.press("Alt+ArrowDown")
    until(page, "(g) => [...document.querySelectorAll(g + ' .cgg-name')][2].textContent === 'B cell'", G)
    assert _follows(page, field)[:3] == ["T cell", "NK cell", "B cell"]
    page.keyboard.press("Alt+End")
    assert _follows(page, field)[-1] == "B cell"


@pytest.mark.parametrize("field", FIELDS)
def test_the_plot_follows_a_drag_by_the_grip(page, served, field):
    _open(page, served, field)
    page.drag_and_drop(f"{G} .cgg-row:has(.cgg-name:text-is('Dendritic')) .cgg-grip", f"{G} .cgg-row:has(.cgg-name:text-is('T cell'))",
                       target_position={"x": 40, "y": 3})
    until(page, "(g) => [...document.querySelectorAll(g + ' .cgg-name')][1].textContent === 'Dendritic'", G)
    assert _follows(page, field)[1] == "Dendritic"


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("key", ["name", "size", "reverse"])
def test_the_plot_follows_the_order_menu(page, served, field, key):
    _open(page, served, field)
    _choose(page, key)
    want = _follows(page, field)
    if key == "name":
        assert want == sorted(LEVELS, key=str.lower)
    elif key == "reverse":
        assert want == LEVELS[::-1]
    else:
        assert want == ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"], "by cells, most first"
    # and back to the data's order (Reverse turns round again; the other rules go with Default)
    _choose(page, "reverse" if key == "reverse" else "default")
    assert _follows(page, field) == LEVELS


@pytest.mark.parametrize("field", ["split", "x"])
def test_a_kept_list_on_the_input_does_not_override_the_groupings_order(page, served, field):
    kept = {"levels": ['g:["c:Platelet"]', 'g:["c:T cell"]', 'g:["c:B cell"]', 'g:["c:NK cell"]', 'g:["c:Monocyte"]', 'g:["c:Dendritic"]']}
    _open(page, served, field, input_extra=kept)
    assert _follows(page, field) == LEVELS, "the grouping's order, not the kept list's"
    _focus_row(page, "Dendritic")
    page.keyboard.press("Alt+Home")
    assert _follows(page, field)[0] == "Dendritic"


def test_use_this_order_in_the_grouping_reorders_a_second_plot_that_colours_by_it(page, served):
    # X sorted by height and reversed, pushed to the grouping: a plot beside it that colours by the grouping follows the pushed order
    second = "cell-count-B"
    s2 = f'.tile[data-tile-id="{second}"]'
    cc._open(page, served, {CC: cc._count(mode="bar", x={"source": GROUPING}, reverse=True),
                            second: cc._count(pid=second, title="Count 2", mode="bar", x=cc.CONDITION, split={"source": GROUPING}),
                            GA: _grouping(order={"by": "size"})}, open_ids=(CC, second, GA))
    cc._drawn(page, "bar")
    page.wait_for_selector(f"{G} .cgg-row", timeout=30000)
    page.click(f"{S} [data-input='x'] .ccnt-choose")
    page.wait_for_selector("[data-popover='levels'] .az-pop-order__push")
    page.click("[data-popover='levels'] .az-pop-order__push")
    # the grouping now holds the order the first plot showed (stored as the fewest anchors, mode manual); the second plot, which colours by it,
    # shows that order, and the grouping's Order button says so
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().order || {}).mode === 'manual'", GA)
    until(page, "([s, want]) => { const names = (" + BARS_OF + ")(document.querySelector(s + ' .ccnt-plot')); return !!names && names.slice().reverse().join() === want.join(); }",
          [s2, LEVELS[::-1]])
    assert _list(page) == LEVELS[::-1], "the group list shows it too"
    assert page.inner_text(f"{G} .cgg__order").strip().startswith("Order: manual")


def test_a_wait_on_a_plot_between_its_purge_and_its_next_draw_reads_no_figure_instead_of_raising(page, served):
    """The page error w54 saw in a busy run, "Cannot read properties of undefined (reading 'filter')": the second plot was purged to be
    drawn again while the wait read its `data`. Forced here by purging the plot, the state the redraw passes through."""
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CELL_TYPE)}, open_ids=(CC,))
    cc._drawn(page, "bar")
    assert _bars_now(page, S) is not None, "drawn: there is a figure"
    page.evaluate("(s) => window.Plotly.purge(document.querySelector(s + ' .ccnt-plot'))", S)
    with pytest.raises(Exception, match="reading 'filter'"):       # what the wait used to do on a purged plot
        page.evaluate("(s) => document.querySelector(s + ' .ccnt-plot').data.filter((t) => t.type === 'bar')", S)
    assert _bars_now(page, S) is None, "purged: no figure yet, which is not an error"
    assert page.evaluate("(s) => (" + TICKS_OF + ")(document.querySelector(s + ' .ccnt-plot'))", S) is None
