"""The Count Plot as a consumer of a grouping's order (0.8.2, category-order UX 4.2, 4.3, 4.5; model 2.5.3, 3.2).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.group_order import chain_order  # noqa: E402

served = cc.served
page = cc.page
CC, GA, S = cc.CC, cc.GA, cc.S
GROUPING = {"type": "cell-group", "key": GA}
TYPES = ["B cell", "Dendritic", "Monocyte", "NK cell", "Platelet", "T cell"]


def _grouping(**extra):
    return {"id": GA, "title": "Cell types", "version": 1, "partitionings": [cc.CELL_TYPE], **extra}


def _open(page, served, count, grouping=None, open_ids=(CC, GA)):
    cc._open(page, served, {CC: count, GA: grouping or _grouping()}, open_ids=open_ids)


def _ticks(page):
    return cc._plot(page)["layout"]["xaxis"].get("ticktext")


POP = "[data-popover='levels']"


def _undo_steps(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState ? 0 : 0", CC)


def _open_levels(page, field="x"):
    page.click(f"{S} [data-row='{field}'] .ccnt-choose")
    page.wait_for_selector(f"{POP} .ccnt-level")


def _level_ids(page):
    return page.evaluate("() => [...document.querySelectorAll(\"[data-popover='levels'] .ccnt-level\")].map(l => l.dataset.id)")


def _level_ns(page):
    return page.evaluate("() => [...document.querySelectorAll(\"[data-popover='levels'] .ccnt-level\")].map(l => l.querySelector('.ccnt-level__n').textContent)")


def _ticks_of(page):
    return page.evaluate("() => [...document.querySelectorAll(\"[data-popover='levels'] .ccnt-level input[type=checkbox]\")].map(b => b.checked)")


# T cell is first in the data already: only the absent group and B cell are moved
ORDER_KEYS = {"mode": "manual", "anchors": [{"key": ["c:Absent"], "after": ["c:T cell"]}, {"key": ["c:B cell"], "after": ["c:Absent"]}]}


def test_a_group_with_no_cell_is_a_zero_bar_in_the_groupings_order_with_a_plain_tick(page, served):
    _open(page, served, cc._count(mode="bar", x={"source": GROUPING}), _grouping(order=ORDER_KEYS))
    cc._drawn(page, "bar")
    assert _ticks(page) == ["T cell", "Absent", "B cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
    bars = cc._bars(page)
    assert bars[("Absent", None)] == 0 and bars[("T cell", None)] == 300
    hover = page.evaluate("""(s) => { const t = document.querySelector(s + ' .ccnt-plot').data.find(t => t.type === 'bar');
        return { custom: t.customdata ? Array.from(t.customdata).map(String) : null, text: t.hovertext || t.text || null, template: t.hovertemplate || null }; }""", S)
    assert hover["text"][1] == "Absent<br>Cells: 0<br>Fraction: 0", hover["text"][1]


def test_the_bars_follow_the_groupings_order_not_the_kept_lists_order(page, served):
    # finding 2: a kept list stored in another order does not change the grouping's order
    count = cc._count(mode="bar", x={"source": GROUPING, "levels": ["g:" + json.dumps(["c:Platelet"]), "g:" + json.dumps(["c:T cell"])]})
    _open(page, served, count, _grouping(order=chain_order([["c:T cell"], ["c:Platelet"]])))
    cc._drawn(page, "bar")
    assert _ticks(page)[:2] == ["T cell", "Platelet"], _ticks(page)
    assert cc._bars(page)[("Platelet", None)] == 5 and cc._bars(page)[("T cell", None)] == 300


def _stored(page, path):
    return page.evaluate("([id, path]) => path.split('.').reduce((o, k) => (o ? o[k] : undefined), window.PanelManager.getPanel(id).getConfig())", [CC, path])


def _steps(page):
    return page.evaluate("() => document.querySelector('%s .ccnt-undo').getAttribute('aria-label')" % S)


def test_choose_levels_of_a_grouping_lists_every_group_in_its_order_with_zero_for_the_empty_ones_ticked(page, served):
    _open(page, served, cc._count(mode="bar", x={"source": GROUPING}), _grouping(order=ORDER_KEYS))
    cc._drawn(page, "bar")
    _open_levels(page)
    ids = _level_ids(page)
    assert [i.split(":", 1)[0] for i in ids] == ["g"] * 7
    assert _level_ns(page) == ["300", "0", "500", "200", "150", "45", "5"]
    assert all(_ticks_of(page))
    assert page.evaluate("() => [...document.querySelectorAll(\"[data-popover='levels'] .ccnt-level--empty\")].length") == 1


def test_untick_empty_groups_removes_them_in_one_step_and_adds_no_other_bar(page, served):
    _open(page, served, cc._count(mode="bar", x={"source": GROUPING}), _grouping(order=ORDER_KEYS))
    cc._drawn(page, "bar")
    _open_levels(page)
    before = _steps(page)
    page.click(f"{POP} .ccnt-untick-empty")
    cc._drawn(page, "bar", "Array.isArray(c.x.unticked)")
    assert "Absent" not in _ticks(page) and not any("other" in t.lower() for t in _ticks(page)), _ticks(page)
    assert _steps(page) != before and "untick empty groups" in _steps(page)
    assert page.locator(f"{POP} .ccnt-untick-empty").count() == 0, "offered only while a ticked group has 0 cells"
    page.click(f"{S} .ccnt-undo")
    cc._drawn(page, "bar", "c.x.unticked === undefined")
    assert "Absent" in _ticks(page)


def test_untick_then_tick_a_group_leaves_its_bar_where_it_was(page, served):
    _open(page, served, cc._count(mode="bar", x={"source": GROUPING}), _grouping(order=ORDER_KEYS))
    cc._drawn(page, "bar")
    want = _ticks(page)
    _open_levels(page)
    page.click(f"{POP} .ccnt-level:nth-child(3) input[type=checkbox]")
    cc._drawn(page, "bar", "Array.isArray(c.x.unticked)")
    assert "B cell" not in _ticks(page)
    page.click(f"{POP} .ccnt-level:nth-child(3) input[type=checkbox]")
    cc._drawn(page, "bar", "c.x.unticked === undefined")
    assert _ticks(page) == want


def test_a_re_ticked_level_of_a_plain_column_returns_to_its_place_in_the_columns_order(page, served):
    # finding 1: no hidden manual order outside a grouping
    _open(page, served, cc._count(mode="bar", x=cc.CELL_TYPE), open_ids=(CC,))
    cc._drawn(page, "bar")
    want = _ticks(page)
    _open_levels(page)
    second = page.evaluate("() => document.querySelectorAll(\"[data-popover='levels'] .ccnt-level\")[1].dataset.id")
    page.click(f"{POP} .ccnt-level[data-id='{second}'] input[type=checkbox]")
    cc._drawn(page, "bar", "Array.isArray(c.x.unticked)")
    assert "T cell" not in _ticks(page)
    page.click(f"{POP} .ccnt-level[data-id='{second}'] input[type=checkbox]")
    cc._drawn(page, "bar", "c.x.unticked === undefined")
    assert _ticks(page) == want
    assert _stored(page, "x.ticked") == [second], "the tick is remembered; the level is back in its place in the column's order, whatever the order of what is stored"


def test_a_long_list_draws_200_rows_and_a_search_finds_the_rest(page, served):
    keys = [[f"c:Extra {i:03d}"] for i in range(250)]
    _open(page, served, cc._count(mode="bar", x={"source": GROUPING}), _grouping(order=chain_order(keys)))
    cc._drawn(page, "bar")
    _open_levels(page)
    assert len(_level_ids(page)) == 200
    assert page.inner_text(f"{POP} .ccnt-levels__more") == "Showing 200 of 256. Search to find a level."
    page.fill(f"{POP} .ccnt-levels__search", "Extra 249")
    page.wait_for_function("() => document.querySelectorAll(\"[data-popover='levels'] .ccnt-level\").length === 1")
    assert page.locator(f"{POP} .ccnt-levels__more").count() == 0
    page.fill(f"{POP} .ccnt-levels__search", "")
    page.wait_for_function("() => document.querySelectorAll(\"[data-popover='levels'] .ccnt-level\").length === 200")


def _tag(page):
    return page.evaluate("(s) => { const t = document.querySelector(s + ' [data-tag=\\'ccnt-order\\'], ' + s + ' .ps-tag[data-kind=\\'ccnt-order\\']'); return t ? t.textContent.trim() : null; }", S)


def test_the_strip_tag_and_the_sort_button_say_which_order_the_bars_are_in(page, served):
    _open(page, served, cc._count(mode="bar", x={"source": GROUPING}), _grouping(order=ORDER_KEYS))
    cc._drawn(page, "bar")
    until(page, "(s) => !!document.querySelector(s + ' .ccnt-plot')", S)
    tags = lambda: page.evaluate("(s) => [...document.querySelectorAll(s + ' .ps-tag')].map(t => t.textContent.trim())", S)
    until(page, "(s) => [...document.querySelectorAll(s + ' .ps-tag')].some(t => t.textContent.trim() === 'Order: Cell types')", S)
    assert page.get_attribute(f"{S} .ccnt-sort", "title") == "Sort the bars by height in this plot. Now they follow the order of Cell types."
    page.click(f"{S} .ccnt-sort")
    cc._drawn(page, "bar", "c.sort === 'height'")
    until(page, "(s) => [...document.querySelectorAll(s + ' .ps-tag')].some(t => t.textContent.trim() === 'Order: by height')", S)
    assert page.get_attribute(f"{S} .ccnt-sort", "title") == "Bars are sorted by height in this plot. The order of Cell types breaks ties."
    page.click(f"{S} .ccnt-reverse")
    cc._drawn(page, "bar", "c.reverse === true")
    until(page, "(s) => [...document.querySelectorAll(s + ' .ps-tag')].some(t => t.textContent.trim() === 'Order: by height, reversed')", S)
    page.click(f"{S} .ccnt-sort")
    cc._drawn(page, "bar", "c.sort === undefined")
    until(page, "(s) => [...document.querySelectorAll(s + ' .ps-tag')].some(t => t.textContent.trim() === 'Order: Cell types, reversed')", S)
    # a column input has no tag
    _open(page, served, cc._count(mode="bar", x=cc.CELL_TYPE), open_ids=(CC,))
    cc._drawn(page, "bar")
    assert not any(t.startswith("Order:") for t in tags())


def test_the_names_and_order_section_states_both_orders_and_edit_opens_the_groupings_list(page, served):
    _open(page, served, cc._count(mode="bar", x={"source": GROUPING}), _grouping(order=ORDER_KEYS))
    cc._drawn(page, "bar")
    _open_levels(page)
    lines = lambda: page.evaluate("() => [...document.querySelectorAll(\"[data-popover='levels'] .az-pop-order__line\")].map(l => [l.children[0].textContent, l.children[1].textContent, l.children[1].classList.contains('az-pop-order__wins')])")
    assert lines() == [["This plot", "follows Cell types", False], ["Cell types", "manual order · 2 moved", True]], lines()
    assert page.text_content(f"{POP} .az-pop-order .az-pop-section__title") == "Names and order"
    page.keyboard.press("Escape")
    page.click(f"{S} .ccnt-sort")
    cc._drawn(page, "bar", "c.sort === 'height'")
    _open_levels(page)
    assert lines() == [["This plot", "sorted by height", True], ["Cell types", "manual order · 2 moved", False]], lines()
    assert page.text_content(f"{POP} .az-pop-order__sentence") == "This plot's sort wins here. Other panels show the grouping's order."
    page.click(f"{POP} .az-pop-order__edit")
    until(page, "() => { const e = document.activeElement; const r = e && e.closest && e.closest('.cgg-row'); return !!r && r.dataset.index === '0'; }")
    assert page.locator(POP).count() == 0


def test_a_cell_table_input_says_how_to_rename_its_levels(page, served):
    table = {"id": cc.TA, "title": "Table 1", "columns": [{"type": "obs", "key": "cell_type", "column": ""}]}
    cc._open(page, served, {CC: cc._count(mode="bar", x={"source": {"type": "table", "key": cc.TA}}), cc.TA: table}, open_ids=(CC, cc.TA))
    cc._drawn(page, "bar")
    _open_levels(page)
    assert page.inner_text(f"{POP} .ccnt-order-table") == "To rename or reorder these, add the table as a factor of a Cell Grouping."
    assert page.locator(f"{POP} .az-pop-order__edit").count() == 0


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_muted_name_of_an_empty_group_and_the_order_section_meet_4_5_to_1_in_both_themes(page, served, theme):
    _open(page, served, cc._count(mode="bar", x={"source": GROUPING}), _grouping(order=ORDER_KEYS))
    cc._drawn(page, "bar")
    page.evaluate("(t) => document.documentElement.setAttribute('data-theme', t)", theme)
    _open_levels(page)
    got = page.evaluate("""() => {
        const rgb = (c) => c.match(/[\\d.]+/g).slice(0, 3).map(Number);
        const lum = (c) => { const [r, g, b] = rgb(c).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
        const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
        const pop = document.querySelector("[data-popover='levels']");
        const bg = getComputedStyle(pop).backgroundColor;
        const of = (sel) => ratio(getComputedStyle(pop.querySelector(sel)).color, bg);
        return { empty: of('.ccnt-level--empty .ccnt-level__label'), who: of('.az-pop-order__who'), what: of('.az-pop-order__what') }; }""")
    assert all(v >= 4.5 for v in got.values()), got
