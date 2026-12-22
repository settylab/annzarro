"""Formula columns of a table (plan step 6): the Formula source of the Columns list, Edit formula…, and what computes them."""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: F401  (required: fail, do not skip)
else:
    pytest.importorskip("playwright.sync_api")

from playwright.sync_api import expect  # noqa: E402

from annzarro.tests.browser.table_columns import SURFACE, add_column, apply_columns, open_columns, remove_column, wait_table_ready  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_table_add_column import BOX, SAVED, TID, UNDO, _head_count, _open, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_table_column_edits import _head, _heads, _obs, _open_view  # noqa: E402

FX = f"{SURFACE} .az-fx"
COLUMN = """([box, name]) => { const t = jQuery(box + ' .dataTables_scrollBody table').DataTable();
    const i = [...document.querySelectorAll(box + ' .dataTables_scrollHead th')].findIndex(th => th.firstChild.textContent === name);
    return i < 0 ? null : t.column(i, {order: 'index'}).nodes().toArray().slice(0, 3).map(td => td.textContent); }"""


def _values(page, name, want):
    until(page, f"([box, name, want]) => JSON.stringify(({COLUMN})([box, name])) === JSON.stringify(want)", [BOX, name, want])


def _formula(page):
    open_columns(page, TID, "formula")


def _write(page, text, name=""):
    page.fill(f"{FX} .az-fx-name", name)
    page.fill(f"{FX} .az-fx-text", text)


def test_two_formulas_go_in_without_leaving_the_keyboard(page, served):
    _open(page, served)
    _formula(page)
    page.focus(f"{FX} .az-fx-text")
    page.keyboard.type("n01 - n00")
    expect(page.locator(f"{FX} .az-fx-said")).to_have_text("200 of 200 cells get a value, from 1 to 1.")
    page.keyboard.press("Enter")
    expect(page.locator(f"{FX} .az-fx-text")).to_have_value("")
    expect(page.locator(f"{FX} .az-fx-text")).to_be_focused()
    page.keyboard.type("[X_pca:0] / 2 + [n01 - n00]")
    page.keyboard.press("Enter")
    apply_columns(page, TID)
    _heads(page, ["n00", "n01", "n01 - n00", "[X_pca:0] / 2 + [n01 - n00]"])
    _values(page, "n01 - n00", ["1", "1", "1"])
    _values(page, "[X_pca:0] / 2 + [n01 - n00]", ["1", "1.5", "6"])          # the cells c0, c1, c10


def test_the_live_line_says_what_is_wrong_and_nothing_is_added(page, served):
    _open(page, served)
    _formula(page)
    said = page.locator(f"{FX} .az-fx-said")
    for text, sentence in (("embeding:0", "The sign : at place 9 is not part of a formula."),
                           ("[embeding:0]", "There is no column named embeding:0."), ("(n00 + 1", "A closing bracket ) is missing.")):
        _write(page, text)
        expect(said).to_have_text(sentence)
    _write(page, "n00", name="n01")
    expect(said).to_have_text("There is a column named n01 already.")
    page.press(f"{FX} .az-fx-text", "Enter")
    expect(said).to_have_text("There is a column named n01 already.")
    assert page.evaluate(SAVED, TID) == ["n00", "n01"]


def test_a_formula_over_a_gene_and_an_annotation_keeps_its_values_when_the_operands_leave(page, served):
    _open_view(page, served, [_obs("n00"), {"type": "layer", "key": "X", "column": "GENE001"}])
    _formula(page)
    _write(page, "[X: GENE001] * 1000 + n00", name="mix")
    page.press(f"{FX} .az-fx-text", "Enter")
    apply_columns(page, TID)
    _values(page, "mix", ["1", "12", "111"])
    remove_column(page, TID, "n00")
    _heads(page, ["X: GENE001", "mix"])
    _values(page, "mix", ["1", "12", "111"])


def test_editing_a_drawn_lines_column_makes_it_a_formula_with_the_same_cells(page, served):
    line = {"type": "derived", "key": "n01 - 2 * n00", "column": "line", "expr": {"y": _obs("n01"), "x": _obs("n00"), "m": 2}}
    crit = {"data": line["key"], "origData": "derived_n01_-_2_*_n00_line", "condition": "<", "type": "num", "value": ["-4"]}
    _open_view(page, served, [_obs("n00"), line], searchBuilderConfig={"logic": "AND", "criteria": [crit]})
    rows = "(box) => jQuery(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count()"
    before = page.evaluate(rows, BOX)
    first = page.evaluate(COLUMN, [BOX, line["key"]])
    _head(page, line["key"]).locator(".az-col-more").click()
    page.click("[data-popover='column-menu'] [data-op='edit']")
    text = page.locator(f"{FX} .az-fx-text")
    expect(text).to_have_value("n01 - 2 * n00")
    text.press("Enter")                                                          # unchanged: the line stays a line
    assert "expr" in page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().columns[1]", TID)
    apply_columns(page, TID)
    _head(page, line["key"]).locator(".az-col-more").click()
    page.click("[data-popover='column-menu'] [data-op='edit']")
    text.fill("n01 - 2 * n00 + 0")
    text.press("Enter")
    apply_columns(page, TID)
    _values(page, "n01 - 2 * n00 + 0", first)
    stored = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().columns[1]", TID)
    assert "expr" not in stored and stored["formula"]["f"] == "$0 - 2 * $1 + 0", stored
    until(page, f"([box, n]) => ({rows})(box) === n", [BOX, before])
    page.click(UNDO)
    _heads(page, ["n00", line["key"]])


def test_a_formula_over_a_formula_fails_when_that_one_is_removed_and_undo_brings_it_back(page, served):
    _open(page, served)
    _formula(page)
    for text in ("n00 * 2", "[n00 * 2] + 1"):
        _write(page, text)
        page.press(f"{FX} .az-fx-text", "Enter")
        _head_count(page, 4 if text == "n00 * 2" else 5)
    _values(page, "[n00 * 2] + 1", ["1", "3", "21"])
    open_columns(page, TID)
    page.locator(f"{SURFACE} .az-col-cards .az-card").nth(2).locator(".az-card__more").click()
    page.click("[data-popover='card-menu'] [data-op='remove']")
    apply_columns(page, TID)
    until(page, "(box) => [...document.querySelectorAll(box + ' th[data-score-state]')].some(th => th.dataset.scoreState === 'failed')", BOX)
    page.click(UNDO)
    _values(page, "[n00 * 2] + 1", ["1", "3", "21"])


def test_a_formula_that_reads_itself_is_shown_failed(page, served):
    a = {"type": "derived", "key": "a", "column": "", "formula": {"f": "$0 + 1", "of": [{"col": "derived_b_main"}], "text": "b + 1"}}
    b = {"type": "derived", "key": "b", "column": "", "formula": {"f": "$0 + 1", "of": [{"col": "derived_a_main"}], "text": "a + 1"}}
    _open_view(page, served, [a, b], ready=False)
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    states = "(box) => [...document.querySelectorAll(box + ' .dataTables_scrollHead th[data-score-state]')].map(th => th.dataset.scoreState).join()"
    until(page, f"(box) => ({states})(box) === 'failed,failed'", BOX)
    assert not [e for e in errors if "call stack" in e], "two formulas that read each other say their failure once"
    shown = page.evaluate("(box) => [...document.querySelectorAll(box + ' .dataTables_scrollBody tbody tr:first-child td')].slice(1).map(c => c.textContent)", BOX)
    assert shown == ["\u2013", "\u2013"], "a formula that failed says nothing of its values"
    assert page.get_attribute(f"#export-csv-{TID}", "title") == "'b + 1' has failed: remove the column to export", "no Retry: reading again cannot help"


def test_the_editor_keeps_what_is_written_while_a_column_arrives(page, served):
    held = []
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route) if "columns=n30" in route.request.url else route.continue_())
    _open(page, served)
    add_column(page, TID, "tick", "n30", apply=False)
    until(page, "(box) => [...document.querySelectorAll(box + ' th[data-score-state]')].some(th => th.dataset.scoreState === 'reading')", BOX)
    open_columns(page, TID, "formula")
    page.focus(f"{FX} .az-fx-text")
    page.keyboard.type("n30 + ")
    for route in held:
        route.continue_()
    wait_table_ready(page, TID)
    page.keyboard.type("1")
    expect(page.locator(f"{FX} .az-fx-text")).to_have_value("n30 + 1")
    expect(page.locator(f"{FX} .az-fx-text")).to_be_focused()


def test_a_stopped_formula_says_so_below_the_rows_as_any_stopped_column_does(page, served):
    held = []
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route) if "columns=n01" in route.request.url else route.continue_())
    formula = {"type": "derived", "key": "n01 * 2", "column": "", "formula": {"f": "$0 * 2", "of": [_obs("n01")], "text": "n01 * 2"}}
    _open_view(page, served, [_obs("n00"), formula], ready=False)
    page.click(f'{BOX} .ps-tag[data-tag="wait"]')
    page.click(f'{BOX} .ps-pop[data-pop="wait"] [data-ps-action="cancel"]')
    tile = f'.tile[data-tile-id="{TID}"]'                                    # the status line is the tile's
    tag = page.locator(f'{tile} .ps-tag[data-tag="score"]')
    expect(tag).to_have_text("Column stopped")
    export = page.locator(f"{tile} [id^=export-csv-]")
    expect(export).to_have_attribute("title", "'n01 * 2' has stopped: retry it, or remove the column to export")
    tag.click()
    expect(page.locator(f'{tile} .ps-pop[data-pop="score"]')).to_contain_text("'n01 * 2' was stopped.")
    page.unroute("**/api/v1/data/obs?*")
    page.click(f'{tile} .ps-pop[data-pop="score"] [data-ps-action="score-retry"]')
    expect(export).to_be_enabled()
    expect(tag).to_have_count(0)


def test_a_filter_on_a_formula_holds_the_rows_until_it_is_computed(page, served):
    held = []
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route) if "columns=n01" in route.request.url else route.continue_())
    formula = {"type": "derived", "key": "n01 * 2", "column": "", "formula": {"f": "$0 * 2", "of": [_obs("n01")], "text": "n01 * 2"}}
    crit = {"data": "n01 * 2", "origData": "derived_n01_*_2_main", "condition": "<", "type": "num", "value": ["7"]}
    _open_view(page, served, [_obs("n00"), formula], ready=False, searchBuilderConfig={"logic": "AND", "criteria": [crit]})
    page.wait_for_selector(f"{BOX}.az-score-held", state="attached")
    for route in held:
        route.continue_()
    wait_table_ready(page, TID)
    until(page, "(box) => jQuery(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count() === 3", BOX)


def test_a_lines_column_keeps_its_values_when_its_operand_columns_are_removed(page, served):
    line = {"type": "derived", "key": "n01 - 2 * n00", "column": "line", "expr": {"y": _obs("n01"), "x": _obs("n00"), "m": 2}}
    crit = {"data": line["key"], "origData": "derived_n01_-_2_*_n00_line", "condition": "<", "type": "num", "value": ["0"]}
    _open_view(page, served, [_obs("n00"), _obs("n01"), line], searchBuilderConfig={"logic": "AND", "criteria": [crit]})
    before = page.evaluate(COLUMN, [BOX, line["key"]])
    for _ in range(2):
        open_columns(page, TID)
        page.locator(f"{SURFACE} .az-col-cards .az-card").nth(0).locator(".az-card__more").click()
        page.click("[data-popover='card-menu'] [data-op='remove']")
        apply_columns(page, TID)
    _heads(page, [line["key"]])
    _values(page, line["key"], before)


def test_a_formulas_title_follows_a_renamed_operand_and_a_name_of_its_own_stays(page, served):
    _open(page, served)
    _formula(page)
    for text, name, count in (("n00 * 2", "", 4), ("[n00 * 2] + 1", "", 5), ("n00 + n01", "sum", 6)):
        _write(page, text, name=name)
        page.press(f"{FX} .az-fx-text", "Enter")
        _head_count(page, count)
    apply_columns(page, TID)
    _head(page, "n00").locator(".az-col-more").click()
    page.click("[data-popover='column-menu'] [data-op='rename']")
    field = page.locator(f"{SURFACE} .az-card__rename-input")
    field.fill("first")
    field.press("Enter")
    apply_columns(page, TID)
    _heads(page, ["first", "n01", "first * 2", "[first * 2] + 1", "sum"])
    _values(page, "[first * 2] + 1", ["1", "3", "21"])
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().columns[4].formula.text", TID) == "first + n01"
    page.click(UNDO)
    _heads(page, ["n00", "n01", "n00 * 2", "[n00 * 2] + 1", "sum"])


def test_a_formula_over_a_column_that_came_back_short_fails_and_names_it(page, served):
    def short(route):
        route.fulfill(json={"data": {"n30": list(range(150))}})          # the reply holds fewer values than the table has rows

    page.route("**/api/v1/data/obs?*", lambda route: short(route) if "columns=n30" in route.request.url else route.continue_())
    _open(page, served)
    _formula(page)
    _write(page, "n30 + 1")
    expect(page.locator(f"{FX} .az-fx-said")).to_contain_text("n30 is incomplete: only 150 of 200 values came back")
    page.press(f"{FX} .az-fx-text", "Enter")
    assert page.evaluate(SAVED, TID) == ["n00", "n01"], "nothing is added"
    _open_view(page, served, [{"type": "derived", "key": "n30 + 1", "column": "", "formula": {"f": "$0 + 1", "of": [_obs("n30")], "text": "n30 + 1"}}],
               ready=False)
    until(page, "(box) => [...document.querySelectorAll(box + ' th[data-score-state]')].some(th => th.dataset.scoreState === 'failed')", BOX)
    assert "n30 is incomplete" in _head(page, "n30 + 1").locator(".az-score-state").get_attribute("title")
