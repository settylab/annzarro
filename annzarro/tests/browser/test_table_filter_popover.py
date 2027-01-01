"""The Filter pop-over of a table, in a real browser: it stays while the user looks elsewhere, survives a rebuild of its
table, opens with F, is reached from the line when the bar is hidden, and takes the width its conditions need.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import numpy as np
import pytest
import zarr

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.browser.table_filter import open_filter, popover
from annzarro.tests.zarr_compat import open_group, write_array, write_strings

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

N = 80
LONG = "kompot_de_log_fold_change_Young_to_Old_mean"                    # a column name of 43 characters
LEVEL = "Haematopoietic stem cell, long-term"
TABLE, OTHER = "cell-table-T", "cell-table-U"
TAB = f'.tile[data-tile-id="{TABLE}"]'
DT = f"jQuery(document.querySelector('{TAB} .dataTables_scrollBody table')).DataTable()"


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _make_store(path):
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = _encode(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": ["kind", LONG]})
    _encode(write_strings(obs, "_index", [f"c{i:02d}" for i in range(N)]), "string-array")
    _encode(write_strings(obs, "kind", [LEVEL if i % 2 else "other" for i in range(N)]), "string-array")
    _encode(write_array(obs, LONG, np.arange(N, dtype=float)), "array")
    var = _encode(open_group(os.path.join(path, "var"), mode="w"), "dataframe")
    var.attrs.update({"_index": "_index", "column-order": []})
    _encode(write_strings(var, "_index", ["g0", "g1"]), "string-array")
    _encode(write_array(root, "X", np.zeros((N, 2), dtype=np.float32)), "array")
    _encode(root.create_group("uns"), "dict", "0.1.0")
    zarr.consolidate_metadata(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: _make_store(str(d / "pop.zarr")))
    yield root, str(data / "pop.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        yield page
        browser.close()
        assert not errors, errors


def _condition(data, condition, value, kind):
    key = f"obs_{data}_main"
    return {"data": data, "origData": key, "condition": condition, "type": kind, "value": value}


NUMBER = _condition(LONG, "between", ["10", "60"], "num")
KIND = _condition("kind", "=", [LEVEL], "string")


def _open(page, server, criteria, shown=True, logic="AND"):
    root, store = server
    columns = [{"type": "obs", "key": k, "column": ""} for k in ("kind", LONG)]
    configs = {TABLE: {"id": TABLE, "title": "cells", "columns": columns, "searchBuilderConfig": {"logic": logic, "criteria": criteria}},
               OTHER: {"id": OTHER, "title": "others", "columns": columns}}
    view = {"v": 1, "subset": None, "layout": {
        "v": 1, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
                               "children": [{"type": "tile", "id": i, "controlsVisible": shown} for i in configs]}],
        "controlState": {i: shown for i in configs}, "panelConfigs": configs}}
    encoded = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={encoded}")
    page.wait_for_function(f"() => !!document.querySelector('{TAB} .dataTables_scrollBody tbody tr') && !document.querySelector('.az-score-held')", timeout=60000)


def _passing(page):
    return page.evaluate(f"() => {DT}.rows({{search: 'applied'}}).count()")


def test_it_stays_open_while_the_user_presses_elsewhere_and_escape_closes_it(page, server):
    _open(page, server, [KIND])
    pop = open_filter(page, TABLE)
    for table in (TABLE, OTHER):                                            # a row by its name: the pop-over lies over its middle
        body = f'.tile[data-tile-id="{table}"] .dataTables_scrollBody tbody'
        page.click(f"{body} tr >> nth=3", position={"x": 30, "y": 16})
        page.wait_for_selector(f"{body} tr.selected >> nth=0")
        assert page.locator(pop).is_visible(), table
    page.focus(f"{pop} .az-filter-search input")
    page.keyboard.press("Escape")
    page.wait_for_selector(pop, state="detached")


def test_a_rebuild_of_the_table_keeps_it_open_with_the_new_builder_and_the_focus(page, server):
    _open(page, server, [KIND])
    pop = open_filter(page, TABLE)
    page.select_option(f"{pop} select.dtsb-value", label="other")
    undo = f"{TAB} .table-undo"
    page.wait_for_function("(s) => { const b = document.querySelector(s); return !!b && !b.disabled; }", arg=undo)
    page.focus(f"{pop} button[id^=btnCase_]")
    # Undo builds the table again; pressed from script, so the focus stays in the pop-over
    page.evaluate("""(s) => { window.__old = document.querySelector('[data-popover="table-filter"] .dtsb-searchBuilder');
        document.querySelector(s).click(); }""", undo)
    page.wait_for_function("""(level) => { const b = document.querySelector('[data-popover="table-filter"] .dtsb-searchBuilder');
        const value = b?.querySelector('select.dtsb-value'); return !!value && b !== window.__old && value.selectedOptions[0].textContent.trim() === level; }""",
                           arg=LEVEL, timeout=30000)
    page.wait_for_function("() => document.activeElement.id.startsWith('btnCase_')")
    assert page.locator(f"{pop} .dtsb-searchBuilder").count() == 1 and _passing(page) == N // 2


def test_f_opens_the_filter_of_the_table_under_the_pointer_and_is_text_while_typing(page, server):
    _open(page, server, [], shown=False)
    page.hover(f"{TAB} .dataTables_scrollBody")
    page.keyboard.press("f")
    pop = popover(TABLE)
    page.wait_for_selector(pop, state="visible")
    assert page.locator(f"{TAB} .az-filter-btn").is_visible(), "the bar was shown for it"
    assert page.evaluate("document.activeElement.closest('.az-filter-search') !== null")
    page.keyboard.type("ff")
    assert page.input_value(f"{pop} .az-filter-search input") == "ff"
    page.keyboard.press("Enter")
    page.wait_for_selector(pop, state="detached")


def test_the_line_stays_with_the_controls_hidden_and_opens_the_bar_and_the_filter(page, server):
    _open(page, server, [KIND], shown=False)
    line = page.locator(f"{TAB} .az-filter-line")
    assert line.is_visible() and not page.locator(f"{TAB} .az-filter-btn").is_visible()
    assert LEVEL in line.inner_text() and f"{N // 2} of {N} cells" in line.inner_text()
    line.locator(".az-filter-line__text").click()
    page.wait_for_selector(popover(TABLE), state="visible")
    assert page.locator(f"{TAB} .az-filter-btn").is_visible()


def test_clear_on_the_line_takes_the_filter_off_with_the_controls_hidden(page, server):
    _open(page, server, [KIND], shown=False)
    page.locator(f"{TAB} .az-filter-line__clear").click()
    page.wait_for_function(f"() => {DT}.rows({{search: 'applied'}}).count() === {N}")
    page.wait_for_selector(f"{TAB} .az-filter-line", state="hidden")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_line_filter_button_with_lines_in_effect_is_legible_under_the_pointer_and_the_focus(page, server, theme):
    _open(page, server, [KIND])
    button = page.locator(f"{TAB} .az-line-select-btn")
    # the state the bar gives it when a drawn line is among the conditions
    button.evaluate("(b, t) => { document.documentElement.dataset.theme = t; b.style.transition = 'none'; b.classList.add('is-on'); }", theme)
    contrast = """(b) => { const lum = (c) => { const [r, g, bl] = c.match(/[\\d.]+/g).slice(0, 3).map(Number).map(v => v / 255)
            .map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * g + 0.0722 * bl; };
        const s = getComputedStyle(b); const [hi, lo] = [lum(s.color), lum(s.backgroundColor)].sort((x, y) => y - x);
        return (hi + 0.05) / (lo + 0.05); }"""
    button.hover()
    assert button.evaluate(contrast) >= 3, "under the pointer"
    page.mouse.move(0, 0)
    page.focus(f"{TAB} .az-filter-btn")
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.classList.contains('az-line-select-btn')")
    assert button.evaluate(contrast) >= 3, "with the keyboard's focus"


@pytest.mark.parametrize("width", [400, 1400])
def test_a_nested_filter_never_scrolls_sideways_and_every_select_says_its_choice(page, server, width):
    page.set_viewport_size({"width": 1400, "height": 1000})
    _open(page, server, [NUMBER, {"logic": "OR", "criteria": [KIND, {"logic": "AND", "criteria": [NUMBER, KIND]}]}])
    page.set_viewport_size({"width": width, "height": 1000})
    pop = open_filter(page, TABLE)
    page.wait_for_selector(f"{pop} select.dtsb-value")
    assert page.evaluate("(s) => { const b = document.querySelector(s + ' .az-popover-body'); return b.scrollWidth - b.clientWidth; }", pop) <= 0
    assert page.evaluate("""(s) => [...document.querySelectorAll(s + ' .dtsb-criteria select')]
        .filter((e) => e.title !== e.selectedOptions[0].textContent.trim()).length""", pop) == 0


def test_it_takes_the_width_its_conditions_need_and_does_not_shrink_while_open(page, server):
    _open(page, server, [])
    pop = open_filter(page, TABLE)
    width = f"() => document.querySelector('{pop}').offsetWidth"
    assert page.evaluate(width) == 440
    page.click(f"{pop} .dtsb-add")
    page.select_option(f"{pop} select.dtsb-data", label=LONG)
    page.select_option(f"{pop} select.dtsb-condition", value="between")
    page.wait_for_selector(f"{pop} input.dtsb-value >> nth=1")
    page.wait_for_function(f"() => parseFloat(document.querySelector('{pop}').style.minWidth) > 440")     # the growth is kept
    wide = page.evaluate(width)
    line = page.evaluate("(s) => document.querySelector(s + ' .dtsb-criteria').offsetHeight", pop)
    assert line <= 48, ("the condition is one line", line, wide)
    page.click(f"{pop} .dtsb-delete")
    page.wait_for_selector(f"{pop} .dtsb-criteria", state="detached")
    assert page.evaluate(width) == wide, "it never narrows while open"
    page.click(f"{TAB} .az-filter-btn")
    open_filter(page, TABLE)
    assert page.evaluate(width) == 440


#: each group of the builder, outer first: its own AND/OR button's text, whether that button is what a press at its
#: centre reaches, and where it stands against the group's own rows
LABELS = """(sel) => [...document.querySelectorAll(sel + ' .dtsb-group')].map((group) => {
    const label = group.querySelector(':scope > .dtsb-logicContainer .dtsb-logic');
    const r = label.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
    const rows = [...group.querySelectorAll(':scope > .dtsb-criteria, :scope > .dtsb-group')].map((e) => e.getBoundingClientRect());
    const hit = document.elementFromPoint(x, y);
    return { text: label.textContent.trim(), reached: label.contains(hit),
             beside: y >= rows[0].top && y <= rows[rows.length - 1].bottom && r.right <= Math.min(...rows.map((b) => b.left)) + 1 }; })"""


def _logics(details):
    return [details["logic"], *[g for c in details["criteria"] if "criteria" in c for g in _logics(c)]]


@pytest.mark.parametrize("width", [1400, 500])
@pytest.mark.parametrize("outer, inner", [("AND", "OR"), ("OR", "AND")])
@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_every_group_has_its_own_and_or_beside_its_rows_and_it_switches_that_group(server, engine, outer, inner, width):
    criteria = [KIND, {"logic": inner, "criteria": [NUMBER, KIND]}]
    with playwright.sync_playwright() as pw:
        browser = getattr(pw, engine).launch()
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        try:
            _open(page, server, criteria, logic=outer)
            page.set_viewport_size({"width": width, "height": 1000})
            line = page.locator(f"{TAB} .az-filter-line__text").get_attribute("title")
            inside = line[line.index("(") + 1:line.index(")")]
            assert f" {inner.lower()} " in inside and f" {outer.lower()} " in line.replace(f"({inside})", ""), line
            pop = open_filter(page, TABLE)
            page.wait_for_selector(f"{pop} .dtsb-group .dtsb-group select.dtsb-value")
            details = f"() => {DT}.searchBuilder.getDetails()"

            def labels(want):
                page.wait_for_function(f"(a) => JSON.stringify(({LABELS})(a[0]).map((l) => l.text)) === a[1]",
                                       arg=[pop, json.dumps(want, separators=(",", ":"))])
                got = page.evaluate(LABELS, pop)
                assert _logics(page.evaluate(details)) == want and all(g["reached"] and g["beside"] for g in got), got

            labels([outer, inner])
            swap = {"AND": "OR", "OR": "AND"}
            page.click(f"{pop} .dtsb-group .dtsb-group > .dtsb-logicContainer .dtsb-logic")
            labels([outer, swap[inner]])
            page.click(f"{pop} .dtsb-logic >> nth=0")
            labels([swap[outer], swap[inner]])
        finally:
            browser.close()


#: a toggle's help bubble (its ::after) against the pop-over and the window, and whether the pop-over's body scrolls
BUBBLE = """(sel) => { const b = document.querySelector(sel), pop = b.closest('.az-popover'), cs = getComputedStyle(b, '::after');
    const r = b.getBoundingClientRect(), m = new DOMMatrix(cs.transform === 'none' ? undefined : cs.transform), out = pop.getBoundingClientRect();
    const left = r.left + parseFloat(cs.left) + m.e, top = r.top + parseFloat(cs.top) + m.f;
    const width = parseFloat(cs.width), height = parseFloat(cs.height);               // border-box: the padding is in
    const body = pop.querySelector('.az-popover-body');
    return { shown: cs.visibility === 'visible' && Number(cs.opacity) === 1, text: cs.content,
             inside: left >= out.left && left + width <= out.right && left + width <= innerWidth && top >= r.bottom && top + height <= out.bottom,
             scrolls: [body.scrollWidth - body.clientWidth, body.scrollHeight - body.clientHeight] }; }"""


@pytest.mark.parametrize("width", [1400, 500])
def test_a_toggles_help_is_whole_in_the_shortest_pop_over_also_for_the_keyboard(page, server, width):
    _open(page, server, [])
    page.set_viewport_size({"width": width, "height": 1000})
    pop = open_filter(page, TABLE)
    for name in ("btnRegex", "btnSmart", "btnCase"):
        sel = f"{pop} [id^={name}_]"
        page.keyboard.press("Tab")                        # from the field, one toggle after the other
        page.wait_for_function(f"(s) => document.activeElement === document.querySelector(s) && ({BUBBLE})(s).shown", arg=sel)
        got = page.evaluate(BUBBLE, sel)
        assert got["inside"] and got["scrolls"] == [0, 0] and len(got["text"]) > 4, (name, got)
