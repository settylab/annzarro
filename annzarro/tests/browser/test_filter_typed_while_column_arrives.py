"""A condition typed into a table's filter while the filter's column is on its way counts, and its keys stay in the filter.

A column without values shows its condition as a text field; with the values the table is built again and the field is a list. The build
waits while a field of the filter is being edited: it comes when the focus leaves it, or after a pause, and then the focus is in the new
field. Real keys, in Chromium and in WebKit; the column's answer is held by the test.

Needs Playwright with Chromium and WebKit; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_table_columns_async as ta  # noqa: E402

server = ta.server
BOX, HELD, TABLE = ta.BOX, ta.HELD, ta.TABLE
HEPATOCYTES = 55          # of the 200 cells of the store
FIELD = f"{BOX} .dtsb-criteria .dtsb-value"
SEARCH = f"{BOX} .dataTables_filter input"
SAVED = "(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria.map((c) => c.value[0])"
#: the values are in the column's cells' reader: the page has the answer, whether or not the table is built again
ARRIVED = f"() => document.querySelector('{BOX} .dataTables_scrollHead th[data-score-state=ready]')"
BUILT = f"() => !document.querySelector('{HELD}') && !!document.querySelector('{BOX} .dtsb-criteria select.dtsb-value')"
ROWS = f"() => $('{BOX} .dataTables_scrollBody table').DataTable().rows({{search: 'applied'}}).data().length"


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


def _typing(app, field, text):
    """The table waits for the column its filter names; `text` is typed into `field`, and then the values arrive."""
    app.rules = {"cell_type": "hold"}
    app.open([ta.KIND], [ta.CRIT["text-equals"]])
    app.wait_held("cell_type")
    app.page.click(field)
    app.page.keyboard.press("ControlOrMeta+a")
    app.page.keyboard.type(text)
    app.release("cell_type")
    app.until(ARRIVED)


def _in(app, field):
    return app.eval("(f) => document.activeElement === document.querySelector(f)", field)


def _open(app):
    return app.page.locator(f'.tile[data-tile-id="{TABLE}"]').count() == 1


def test_the_rest_of_a_word_typed_as_the_column_arrives_counts_when_the_field_is_left(app):
    _typing(app, FIELD, "Hepa")
    app.page.keyboard.type("tow")
    assert _in(app, FIELD), "the field being typed in keeps the focus"
    assert _open(app) and app.page.input_value(FIELD) == "Hepatow", "every key went into the field"
    assert "stop editing the filter" in app.page.inner_text(f"{BOX} .az-score-held-note"), "the panel says what the rows wait for"
    app.page.keyboard.press("Backspace")
    app.page.keyboard.type("cyte")
    app.page.keyboard.press("Tab")
    app.until(BUILT)
    assert app.eval(SAVED, TABLE) == ["Hepatocyte"]
    assert app.page.input_value(FIELD) == "Hepatocyte"
    assert app.eval(ROWS) == HEPATOCYTES


def test_after_a_pause_in_the_field_the_rows_come_and_the_keys_stay_in_the_filter(app):
    _typing(app, FIELD, "Hepatocyte")
    app.until(BUILT)
    assert app.eval(SAVED, TABLE) == ["Hepatocyte"] and app.eval(ROWS) == HEPATOCYTES
    assert _in(app, FIELD), "the focus is in the new field"
    app.page.keyboard.press("w")
    app.eval("() => new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)))")
    assert _open(app), "the key did not reach the page's shortcuts"


def test_the_search_box_keeps_its_text_and_the_focus_too(app):
    _typing(app, SEARCH, "Kup")
    app.page.keyboard.type("w")
    assert _in(app, SEARCH), "the box being typed in keeps the focus"
    assert _open(app) and app.page.input_value(SEARCH) == "Kupw"
    app.page.keyboard.press("Backspace")
    app.until(BUILT)
    assert app.page.input_value(SEARCH) == "Kup"
    app.page.keyboard.type("ff")
    assert app.page.input_value(SEARCH) == "Kupff", "the caret is where it was"
