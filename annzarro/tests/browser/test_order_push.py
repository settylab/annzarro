"""Use this order in the grouping (step 2, category-order UX 4.3, 6.3; model 3.4): a plot's drawn order of a grouping's groups becomes the
grouping's manual list, written once and never followed, as one undo step of the grouping.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served = cc.served
page = cc.page
CC, GA, S = cc.CC, cc.GA, cc.S
CC2 = "cell-count-B"
S2 = f'.tile[data-tile-id="{CC2}"]'
G = f'.tile[data-tile-id="{GA}"]'
GROUPING = {"type": "cell-group", "key": GA}
POP = "[data-popover='levels']"
BY_CELLS = ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]


def _grouping(**extra):
    return {"id": GA, "title": "Cell types", "version": 1, "partitionings": [cc.CELL_TYPE], **extra}


def _open(page, served, counts, **extra):
    configs = {GA: _grouping(**extra), **counts}
    cc._open(page, served, configs, open_ids=(GA, *counts))
    page.wait_for_selector(f"{G} .cgg-row", timeout=30000)


def _ticks(page, selector=S):
    return page.evaluate("(s) => Array.from(document.querySelector(s + ' .ccnt-plot').layout.xaxis.ticktext || [])", selector)


def _button(page):
    return page.evaluate("(s) => document.querySelector(s + ' .cgg__order').textContent.trim()", G)


def _open_levels(page, selector=S):
    page.click(f"{selector} [data-input='x'] .ccnt-choose")
    page.wait_for_selector(f"{POP} .az-pop-order__push")


def _anchors(page):
    return page.evaluate("(id) => { const o = window.PanelManager.getPanel(id).getRecipe().order; return o && o.mode === 'manual' ? o.anchors : null; }", GA)


def _grouping_names(page):
    return page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row .cgg-name')].map((e) => e.textContent)", G)


def _plot(**extra):
    return cc._count(mode="bar", x={"source": GROUPING}, **extra)


def test_the_button_is_disabled_while_the_plot_shows_the_groupings_order_and_says_so(page, served):
    _open(page, served, {CC: _plot()}, order={"by": "size"})
    cc._drawn(page, "bar")
    _open_levels(page)
    assert page.is_disabled(f"{POP} .az-pop-order__push")
    assert page.text_content(f"{POP} .az-pop-order__push") == "Use this order in the grouping"
    assert page.inner_text(f"{POP} .az-pop-order__push + .az-pop-help") == "This plot already shows the grouping's order."


def test_the_push_writes_the_shown_order_as_a_list_and_the_plot_keeps_it_when_its_own_sort_goes(page, served):
    _open(page, served, {CC: _plot(reverse=True), CC2: cc._count(pid=CC2, title="Count 2", mode="bar", x={"source": GROUPING})}, order={"by": "size"})
    cc._drawn(page, "bar")
    assert _ticks(page) == BY_CELLS[::-1]
    shown = _ticks(page)
    assert _ticks(page, S2) == BY_CELLS, "the second plot shows the grouping's order"
    assert _button(page) == "Order: by cells ▾"
    _open_levels(page)
    assert not page.is_disabled(f"{POP} .az-pop-order__push")
    assert page.inner_text(f"{POP} .az-pop-order__push + .az-pop-help") == \
        'Saves the order shown now as the manual order of Cell types. It replaces "by cells" and does not follow later changes of this plot.'
    page.click(f"{POP} .az-pop-order__push")
    until(page, "(id) => { const o = window.PanelManager.getPanel(id).getRecipe().order; return !!o && o.mode === 'manual'; }", GA)
    anchors = _anchors(page)
    assert anchors and all(set(a) <= {"key", "after", "last"} for a in anchors) and "by" not in page.evaluate("(id) => window.PanelManager.getPanel(id).getRecipe().order", GA)
    assert _grouping_names(page)[:len(shown)] == shown, "the grouping lists the plot's order"
    assert _button(page) == f"Order: manual · {len(anchors)} moved ▾", "only the groups out of their natural place are stored"
    assert page.inner_text(f"{G} .cgrp-message__text").startswith(f"Order of 'Count 1' used: {len(anchors)} groups moved.")
    assert page.inner_text(f"{S} .ccnt-switch-note__text") == "Cell types now uses this order."
    # the plot's own sort goes: it shows the same sequence, since the grouping now has it
    page.click(f"{S} .ccnt-reverse")
    cc._drawn(page, "bar", "c.reverse === undefined")
    assert _ticks(page) == shown
    # another plot on the grouping follows it
    until(page, "([s, want]) => Array.from(document.querySelector(s + ' .ccnt-plot').layout.xaxis.ticktext || []).slice(0, 4).join() === want", [S2, ",".join(shown[:4])])


def test_undo_in_the_grouping_restores_the_rule_and_the_plots_message_undoes_the_same_step(page, served):
    _open(page, served, {CC: _plot(reverse=True)}, order={"by": "size"})
    cc._drawn(page, "bar")
    _open_levels(page)
    page.click(f"{POP} .az-pop-order__push")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().order || {}).mode === 'manual'", GA)
    page.click(f"{S} .ccnt-switch-note__undo")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().order || {}).by === 'size'", GA)
    assert _button(page) == "Order: by cells ▾"
    # and the grouping's own Undo does the same from the other side
    page.click(f"{S} .ccnt-reverse")
    page.click(f"{S} .ccnt-reverse")
    cc._drawn(page, "bar", "c.reverse === true")
    _open_levels(page)
    page.click(f"{POP} .az-pop-order__push")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().order || {}).mode === 'manual'", GA)
    page.click(f"{G} .cgrp-message__undo")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().order || {}).by === 'size'", GA)


def test_sort_by_height_pushes_the_plots_own_statistic(page, served):
    # a heatmap-free case: Color by splits the bars, and the order by height differs from the grouping's order by name
    _open(page, served, {CC: _plot(sort="height")}, order={"by": "name"})
    cc._drawn(page, "bar")
    assert _ticks(page) == BY_CELLS, "by height"
    assert _button(page) == "Order: by name ▾"
    _open_levels(page)
    page.click(f"{POP} .az-pop-order__push")
    # the plot's order is the default order of the groups: nothing is moved, so the rule goes and no place is stored
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().order", GA)
    assert _grouping_names(page)[:len(BY_CELLS)] == BY_CELLS
    assert _button(page) == "Order ▾"
    assert page.inner_text(f"{G} .cgrp-message__text").startswith("Order of 'Count 1' used: it is the default order of the groups.")
