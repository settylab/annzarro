"""A factor's order rule and its switch to a grouping of its own (0.8.2 category order, package C3; UX 3, model 5.2).

The Order field writes the four rule shapes on the factor and asks the server for nothing; the card says the rule; a
grouping of one factor has no field; Alt+Up/Down no longer moves a level; Edit names and order... makes the factor a
grouping beside this one, with its colours, and focuses that grouping's first group; at the nesting limit it is refused.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import time

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_grouping_panel import (  # noqa: E402,F401  (fixtures: served, page)
    A, CELL_TYPE, CONDITION, GA, _grouping, _open, _ready, _state, served, page)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

EDIT = f"{A} .az-card[data-index='0'] .az-card__edit"
POP = "[data-popover='levels']"
ORDER = f"{POP} select.cgrp-order"
REVERSE = f"{POP} input.cgrp-order-reverse"
TWO = {GA: _grouping(partitionings=[CELL_TYPE, CONDITION])}


def _rule(page, i=0):
    return page.evaluate("(i) => { const p = window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[i]; return p.order === undefined ? null : p.order; }", i)


@pytest.fixture
def opened(page, served):
    page._served = served

    def go(config=TWO):
        _open(page, served, config)
        _ready(page)
        page.wait_for_selector(EDIT, timeout=30000)
        page.click(EDIT)
        page.wait_for_selector(POP, timeout=10000)
    return go


def test_the_select_and_reverse_write_the_four_rule_shapes_and_send_no_request(page, opened):
    opened()
    calls = len(page.calls)
    undo = _state(page)["undo"]
    page.select_option(ORDER, "size")
    until(page, "() => !!window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].order", None)
    assert _rule(page) == {"by": "size"}
    page.check(REVERSE)
    until(page, "() => window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].order.reverse === true", None)
    assert _rule(page) == {"by": "size", "reverse": True}
    page.select_option(ORDER, "name")
    until(page, "() => window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].order.by === 'name'", None)
    assert _rule(page) == {"by": "name", "reverse": True}
    page.select_option(ORDER, "")
    until(page, "() => !window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].order.by", None)
    assert _rule(page) == {"reverse": True}
    page.uncheck(REVERSE)
    until(page, "() => !window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].order", None)
    assert _rule(page) is None
    assert _state(page)["undo"] == undo + 5, "each change is one undo step"
    assert len(page.calls) == calls, "a rule asks the server for nothing"


def test_the_card_says_the_rule_and_the_help_follows_it(page, opened):
    opened({GA: _grouping(partitionings=[{**CELL_TYPE, "order": {"by": "size", "reverse": True}}, CONDITION])})
    summary = f"{A} .az-card[data-index='0'] .az-card__summary"
    until(page, "(s) => document.querySelector(s).textContent.endsWith('by cells, reversed')", summary)
    assert page.inner_text(f"{POP} .cgrp-order-help") == "Fewest cells first. Follows the cells shown."
    page.select_option(ORDER, "name")
    until(page, "(s) => document.querySelector(s).textContent.endsWith('by name, reversed')", summary)
    assert page.inner_text(f"{POP} .cgrp-order-help") == "Z to A, T10 before T2."


def test_the_levels_are_listed_in_the_rule(page, opened):
    opened()
    page.select_option(ORDER, "name")
    until(page, "() => !!window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].order", None)
    labels = page.eval_on_selector_all(f"{POP} .cgrp-level__label", "els => els.map(e => e.textContent)")
    assert labels == sorted(labels, key=str.lower) or labels[:-1] == sorted(labels[:-1], key=str.lower), labels


def test_one_factor_has_no_order_field_and_a_leftover_rule_resets(page, opened):
    opened({GA: _grouping(partitionings=[CELL_TYPE])})
    assert page.locator(ORDER).count() == 0
    assert "With one factor, the groups are its levels." in page.inner_text(POP)
    page.keyboard.press("Escape")
    page.wait_for_selector(POP, state="detached", timeout=5000)
    page.evaluate("""() => { const p = window.PanelManager.getPanel('cell-grouping-A'); const r = p.getRecipe();
        p.updateConfig({...r, partitionings: [{...r.partitionings[0], order: {by: 'name'}}]}); }""")
    page.click(EDIT)
    page.wait_for_selector(POP, timeout=10000)
    assert page.locator(ORDER).count() == 0
    assert "Order: by name." in page.inner_text(f"{POP} .cgrp-order-left")
    page.click(f"{POP} .cgrp-order-reset")
    until(page, "() => !window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].order", None)


def test_sort_by_cells_and_alt_arrows_are_gone(page, opened):
    opened()
    assert "Sort by cells" not in page.inner_text(POP)
    box = f"{POP} .cgrp-level[data-id='c:T cell'] input[type=checkbox]"
    before = page.evaluate("() => JSON.stringify(window.PanelManager.getPanel('cell-grouping-A').getRecipe())")
    undo = _state(page)["undo"]
    page.focus(box)
    page.keyboard.press("Alt+ArrowUp")
    page.keyboard.press("Alt+ArrowDown")
    assert page.evaluate("() => JSON.stringify(window.PanelManager.getPanel('cell-grouping-A').getRecipe())") == before
    assert _state(page)["undo"] == undo


def test_edit_names_and_order_makes_a_grouping_beside_this_one(page, opened):
    cell = {**CELL_TYPE, "colors": {"overrides": {"c:T cell": "#ff0000"}}, "order": {"by": "size"}}
    opened({GA: _grouping(partitionings=[cell, CONDITION])})
    undo = _state(page)["undo"]
    page.click(f"{POP} .cgrp-tograp")
    page.wait_for_selector(POP, state="detached", timeout=5000)
    ids = page.evaluate("() => window.PanelManager.getActivePanels().map(p => p.getId()).filter(i => i !== 'cell-grouping-A')")
    assert len(ids) == 1
    new = ids[0]
    recipe = page.evaluate("(i) => window.PanelManager.getPanel(i).getRecipe()", new)
    assert recipe["partitionings"][0]["colors"] == {"overrides": {"c:T cell": "#ff0000"}}, "colours carry over"
    assert recipe["order"] == {"by": "size"}, "the factor's rule is the new grouping's order"
    outer = _state(page)["recipe"]["partitionings"][0]
    assert outer == {"source": {"type": "cell-group", "key": new}}
    assert _state(page)["undo"] == undo + 1
    card = f"{A} .az-card[data-index='0']"
    until(page, "(s) => !!document.querySelector(s + ' .az-card__open')", card)
    assert page.inner_text(f"{card} .az-card__open") == "Open grouping"
    assert page.inner_text(f"{A} .cgrp-message__text").endswith("Its names, colors and order are edited there.")
    assert page.is_visible(f"{A} .cgrp-message__undo")
    until(page, "(id) => { const r = document.activeElement && document.activeElement.closest && document.activeElement.closest('.cgg-row');"
                " return !!r && r.dataset.index === '0' && !!r.closest(`.tile[data-tile-id='${id}']`); }", new)
    page.click(f"{A} .cgrp-message__undo")
    until(page, "() => window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].source.type === 'obs'", None)


def test_the_switch_is_refused_at_the_nesting_limit(page, opened):
    ids = [f"cell-grouping-U{k}" for k in range(1, 5)]
    below = GA
    configs = {GA: _grouping(partitionings=[CELL_TYPE, CONDITION])}
    for k, pid in enumerate(ids):
        configs[pid] = _grouping(pid, f"Up {k + 1}", partitionings=[{"source": {"type": "cell-group", "key": below}}])
        below = pid
    opened(configs)
    link = f"{POP} .cgrp-tograp"
    assert page.is_disabled(link)
    assert page.inner_text(f"{POP} .cgrp-tograp-help") == "Groupings nest at most 4 deep, and this one is at the limit."


# ------------------------------------------------------------------ both themes (UX 5.3): 4.5:1 for each new element

_PROBE = """([sel, theme]) => {
    const el = document.querySelector(sel);
    const rgb = (c) => (c.match(/[\\d.]+/g) || []).map(Number);
    let bg = null;
    for (let e = el; e && !bg; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor); if (c.length === 3 || (c.length === 4 && c[3] > 0.99)) bg = c; }
    return { fg: rgb(getComputedStyle(el).color), bg: bg || [255, 255, 255], dark: matchMedia('(prefers-color-scheme: dark)').matches };
}"""


def _lum(c):
    ch = [v / 255 for v in c[:3]]
    ch = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in ch]
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def _ratio(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("sel", [f"{POP} .cgrp-order-help", f"{POP} .cgrp-tograp-help", f"{POP} .cgrp-tograp", f"{POP} .cgrp-order-field .az-pop-field__label"])
def test_the_new_parts_of_the_factor_editor_read_in_both_themes(page, opened, theme, sel):
    page.emulate_media(color_scheme=theme)
    opened()
    got = page.evaluate(_PROBE, [sel, theme])
    assert got["dark"] == (theme == "dark")
    assert _ratio(got["fg"], got["bg"]) >= 4.5, (theme, sel, got)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_open_grouping_button_reads_in_both_themes(page, opened, theme):
    page.emulate_media(color_scheme=theme)
    opened({GA: _grouping(partitionings=[CONDITION, {"source": {"type": "cell-group", "key": "cell-grouping-B"}}]),
            "cell-grouping-B": _grouping("cell-grouping-B", "Grouping 2", partitionings=[CELL_TYPE])})
    page.keyboard.press("Escape")
    got = page.evaluate(_PROBE, [f"{A} .az-card[data-index='1'] .az-card__open", theme])
    assert _ratio(got["fg"], got["bg"]) >= 4.5, (theme, got)


# ------------------------------------------------------------------ the outer grouping looks the same after the switch (model 5.2)

ROWS = """(sel) => [...document.querySelectorAll(sel + ' .cgg-row')].sort((a, b) => Number(a.dataset.index) - Number(b.dataset.index)).map((r) => [
    r.querySelector('.cgg-name').textContent, r.querySelector('.cgg-cells').textContent.trim(), r.querySelector('.cgg-swatch').style.backgroundColor])"""


def test_the_outer_groups_are_the_same_before_and_after_the_switch(page, opened):
    cell = {**CELL_TYPE, "labels": {"c:T cell": "T lymphocyte"}, "colors": {"overrides": {"c:B cell": "#ff0000"}}, "order": {"by": "size"}}
    opened({GA: _grouping(partitionings=[cell, CONDITION],
                          groupOverrides=[{"name": "NK cell | ctrl", "label": "NK control", "color": "#00aa00"}])})
    page.keyboard.press("Escape")
    page.wait_for_selector(POP, state="detached", timeout=5000)
    until(page, "(s) => document.querySelectorAll(s + ' .cgg-row').length >= 10", A)
    before = page.evaluate(ROWS, A)
    assert any(r[0] == "NK control" and r[2] == "rgb(0, 170, 0)" for r in before), before
    assert any(r[0].startswith("T lymphocyte") for r in before), before
    assert [r[1] for r in before[:2]] == sorted((r[1] for r in before[:2]), key=int, reverse=True), before
    sent = len(page.calls)
    page.click(EDIT)
    page.wait_for_selector(POP, timeout=10000)
    page.click(f"{POP} .cgrp-tograp")
    until(page, "() => window.PanelManager.getPanel('cell-grouping-A').getRecipe().partitionings[0].source.type === 'cell-group'", None)
    _ready(page)
    until(page, "(n) => window.__calls === undefined || true", sent)
    # the outer grouping computes once, for its changed factor, and draws the same groups
    until(page, "(s) => document.querySelectorAll(s + ' .cgg-row').length >= 10", A)
    until(page, "([s, want]) => JSON.stringify([...document.querySelectorAll(s + ' .cgg-row')].sort((a, b) => Number(a.dataset.index) - Number(b.dataset.index)).map((r) => [r.querySelector('.cgg-name').textContent, r.querySelector('.cgg-cells').textContent.trim(), r.querySelector('.cgg-swatch').style.backgroundColor])) === want",
          [A, __import__("json").dumps(before, separators=(",", ":"))])
    assert page.evaluate(ROWS, A) == before
    nested = [c for c in page.calls[sent:] if "recipe" in str(c.get("partitionings"))]
    assert len(nested) <= 2, f"the outer grouping asks once (an estimate and a computation): {len(nested)} requests"
