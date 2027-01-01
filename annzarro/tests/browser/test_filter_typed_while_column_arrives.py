"""A condition typed into a table's filter while the filter's column is on its way counts, and its keys stay in the filter.

A column without values shows its condition as a text field; with the values the table is built again and the field is a list. The build
waits while a field of the filter is being edited: it comes when the focus leaves the fields, or after a pause, and then the focus is in
the new field. The Filter pop-over stays open over it. Real keys, in Chromium and in WebKit; the column's answer is held by the test.

Needs Playwright with Chromium and WebKit; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_table_columns_async as ta  # noqa: E402
from annzarro.tests.browser.table_filter import open_filter, popover  # noqa: E402

server = ta.server
BOX, HELD, TABLE = ta.BOX, ta.HELD, ta.TABLE
HEPATOCYTES = 55          # of the 200 cells of the store
FIELD = f"{popover(TABLE)} .dtsb-criteria .dtsb-value"
SEARCH = f"{popover(TABLE)} .az-filter-search input"
SAVED = "(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria.map((c) => c.value[0])"
#: the values are in the column's cells' reader: the page has the answer, whether or not the table is built again
ARRIVED = f"() => document.querySelector('{BOX} .dataTables_scrollHead th[data-score-state=ready]')"
BUILT = f"() => !document.querySelector('{HELD}') && !!document.querySelector('[data-popover=table-filter] .dtsb-criteria select.dtsb-value')"
ROWS = f"() => $('{BOX} .dataTables_scrollBody table').DataTable().rows({{search: 'applied'}}).data().length"
#: the sentence under the held table: what it says, and whether a press at its start would reach it (nothing lies over it)
NOTE = f"""() => {{ const e = document.querySelector('{BOX} .az-score-held-note'); const r = e.getBoundingClientRect();
    return [e.innerText, e.contains(document.elementFromPoint(r.x + 12, r.y + r.height / 2))]; }}"""


@pytest.fixture(params=["chromium", "webkit"])
def app(request, server):
    class Engine:
        def __init__(self, pw):
            self.chromium = getattr(pw, request.param)

    with playwright.sync_playwright() as pw:
        p = ta.Page(Engine(pw), *server)
        try:
            yield p
            assert not p.errors, p.errors
        finally:
            p.close()


def _waiting(app):
    """The table waits for the column its filter names."""
    app.rules = {"cell_type": "hold"}
    app.open([ta.KIND], [ta.CRIT["text-equals"]])
    app.wait_held("cell_type")


def _arrive(app):
    app.release("cell_type")
    app.until(ARRIVED)


def _typing(app, field, text):
    """The pop-over is open; `text` is typed into `field`, and then the values arrive."""
    _waiting(app)
    open_filter(app.page, TABLE)
    app.page.click(field)
    app.page.keyboard.press("ControlOrMeta+a")
    app.page.keyboard.type(text)
    _arrive(app)


def _in(app, field):
    return app.eval("(f) => document.activeElement === document.querySelector(f)", field)


def _open(app):
    """The table's panel and its Filter pop-over are both there."""
    return app.page.locator(f'.tile[data-tile-id="{TABLE}"]').count() == 1 and app.page.locator(popover(TABLE)).count() == 1


def test_the_rest_of_a_word_typed_as_the_column_arrives_counts_when_the_fields_are_left(app):
    _typing(app, FIELD, "Hepa")
    app.page.keyboard.type("tow")
    assert _in(app, FIELD), "the field being typed in keeps the focus"
    assert _open(app) and app.page.input_value(FIELD) == "Hepatow", "every key went into the field"
    text, seen = app.eval(NOTE)
    assert "stop editing the filter" in text and seen, ("the panel says what the rows wait for", text, seen)
    app.page.keyboard.press("Backspace")
    app.page.keyboard.type("cyte")
    app.page.click(f"{popover(TABLE)} .az-popover-title")             # leaves the fields, the pop-over stays
    app.until(BUILT)
    assert app.eval(SAVED, TABLE) == ["Hepatocyte"]
    assert app.page.input_value(FIELD) == "Hepatocyte"
    assert app.eval(ROWS) == HEPATOCYTES and _open(app)


def test_after_a_pause_in_the_field_the_rows_come_and_the_keys_stay_in_the_filter(app):
    _typing(app, FIELD, "Hepatocyte")
    app.until(BUILT)
    assert app.eval(SAVED, TABLE) == ["Hepatocyte"] and app.eval(ROWS) == HEPATOCYTES
    assert _open(app) and _in(app, FIELD), "the focus is in the new field"
    app.page.keyboard.press("w")
    app.eval("() => new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)))")
    assert _open(app), "the key did not reach the page's shortcuts"


def test_the_search_box_keeps_its_text_the_focus_and_the_caret(app):
    _typing(app, SEARCH, "Kup")
    app.page.keyboard.type("w")
    assert _in(app, SEARCH), "the box being typed in keeps the focus"
    assert _open(app) and app.page.input_value(SEARCH) == "Kupw"
    app.page.keyboard.press("Backspace")
    app.page.keyboard.press("ArrowLeft")
    app.until(BUILT)
    assert _open(app) and _in(app, SEARCH) and app.page.input_value(SEARCH) == "Kup"
    app.page.keyboard.type("ff")
    assert app.page.input_value(SEARCH) == "Kuffp", "the caret is where it was"


@pytest.mark.parametrize("opened", [True, False], ids=["pop-over-open", "pop-over-closed"])
def test_with_nothing_typed_the_table_is_built_at_once(app, opened):
    _waiting(app)
    if opened:
        open_filter(app.page, TABLE)                                   # the focus is in the search field
    started = app.eval("() => performance.now()")
    app.release("cell_type")
    app.until("() => !document.querySelector('.az-score-held')")
    assert app.eval("() => performance.now()") - started < 4000, "it did not wait for a pause"
    assert app.eval(ROWS) < 200
    if opened:
        app.until(BUILT)
        assert _open(app)


def test_a_value_taken_away_as_the_column_arrives_is_none(app):
    """Not "Empty", which nobody chose: the condition waits for a value, and every cell is there."""
    _waiting(app)
    open_filter(app.page, TABLE)
    app.page.click(FIELD)
    app.page.keyboard.press("ControlOrMeta+a")
    app.page.keyboard.press("Delete")
    _arrive(app)
    app.until(f"() => !document.querySelector('{HELD}')")
    assert app.eval("(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria.map((c) => [c.condition, c.value])", TABLE) == [["=", []]]
    assert app.eval(ROWS) == 200
