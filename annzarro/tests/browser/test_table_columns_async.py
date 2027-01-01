"""A table is drawn before its columns are there, and a column fills in when it is (plan step 3 of the table rework).

Every column of a Cell Table is read by itself (panels/table-utilities/table-columns.js). The reads here are held by the test (the
request is kept until the test lets it go), so each state is looked at while it lasts, and no wait is a fixed one.

1. The table is drawn with its rows at once; a column not read yet says "…" in its cells and nothing in its header, and the header does not
   change when the column arrives.
2. The guard: a condition on a column that arrives late. The rows are held until it is there (they are never the rows of a filter built
   over an empty column), then equal the rows of a table loaded whole, and the filter, read before, while held and after, is the saved one.
3. Search text holds the rows only while a shown column is being read; a column that failed or is not in the dataset holds nothing.
4. While held, the search box takes text and Clear All can be pressed.
5. Export CSV is off until every column is there; a failed read says failed and Retry reads again; a column of the dataset that is not
   there says so; Stop ends one column's read and leaves the others reading.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import loading_helpers as lh  # noqa: E402
from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.browser.table_columns import SURFACE, open_columns  # noqa: E402
from annzarro.tests.browser.table_filter import open_filter  # noqa: E402

N_CELLS = 200
TABLE = "cell-table-C"
BOX = f"#table-container-{TABLE}"
HELD = f"{BOX}.az-score-held"
OBS = "**/api/v1/data/obs?*"
COUNTS = {"type": "obs", "key": "total_counts", "column": ""}
KIND = {"type": "obs", "key": "cell_type", "column": ""}
LEIDEN = {"type": "obs", "key": "leiden", "column": ""}
CRIT = {
    "number": {"data": "total_counts", "origData": "obs_total_counts_main", "condition": ">", "type": "num", "value": ["5578"]},
    "text-equals": {"data": "cell_type", "origData": "obs_cell_type_main", "condition": "=", "type": "string", "value": ["Kupffer"]},
    "contains": {"data": "cell_type", "origData": "obs_cell_type_main", "condition": "contains", "type": "string", "value": ["pff"]},
    "starts": {"data": "cell_type", "origData": "obs_cell_type_main", "condition": "starts", "type": "string", "value": ["Kup"]},
}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, str(data / "fixture_small.zarr")
    proc.terminate()
    proc.wait(10)


def link(root, store, columns, criteria=None, search=""):
    config = {"id": TABLE, "title": "cells", "columns": columns}
    if criteria:
        config["searchBuilderConfig"] = {"logic": "AND", "criteria": criteria}
    if search:
        config["searchText"] = search
    tile = {"type": "tile", "id": TABLE, "controlsVisible": False}
    hierarchy = [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100}], "children": [tile]}]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy, "controlState": {TABLE: False}, "panelConfigs": {TABLE: config}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={store}#view={enc}"


class Page:
    """A page on the app with the reads of chosen columns held by the test."""

    def __init__(self, pw, root, store):
        self.browser = pw.chromium.launch()
        self.page = self.browser.new_page(viewport={"width": 1400, "height": 1000})
        self.root, self.store = root, store
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.log = []
        self.page.on("console", lambda m: self.log.append(m.text) if m.type == "error" else None)
        self.page.on("request", lambda r: self.log.append("REQ " + r.url[-120:]) if "/data/obs" in r.url else None)
        self.rules = {}         # column -> "hold" | "fail" | "pass"
        self.held = []          # (column, route)
        self.failed_once = set()
        self.page.route(OBS, self._route)

    def _route(self, route):
        url = route.request.url
        column = next((c for c in self.rules if f"columns={c}" in url or f"%22{c}%22" in url or f"{c}" in url.split("columns=")[-1][:80]), None)
        how = self.rules.get(column)
        if how == "hold":
            self.held.append((column, route))
        elif how == "fail-once" and column not in self.failed_once:
            self.failed_once.add(column)
            route.fulfill(status=500, body="{}")
        elif how == "fail":
            route.fulfill(status=500, body="{}")
        else:
            route.continue_()

    def release(self, column=None):
        for c, route in list(self.held):
            if column is None or c == column:
                self.held.remove((c, route))
                route.continue_()

    def open(self, columns, criteria=None, search=""):
        self.page.goto(link(self.root, self.store, columns, criteria, search))
        try:
            self.page.wait_for_function(f"() => !!document.querySelector('{BOX} .dataTables_scrollBody table')", timeout=30_000)
        except playwright.Error:
            print("\n".join(self.log))
            raise

    def wait_held(self, column):
        for _ in range(4000):
            if any(c == column for c, _ in self.held):
                return
            self.page.evaluate("() => new Promise((resolve) => requestAnimationFrame(resolve))")      # a frame passes, the route handler runs
        raise AssertionError(f"the read of {column} never reached the route")

    def eval(self, js, arg=None):
        return self.page.evaluate(js, arg)

    def until(self, js, arg=None, timeout=30_000):
        self.page.wait_for_function(js, arg=arg, timeout=timeout)

    def close(self):
        self.browser.close()


@pytest.fixture
def app(server):
    root, store = server
    with playwright.sync_playwright() as pw:
        p = Page(pw, root, store)
        try:
            yield p
            assert not p.errors, p.errors
        finally:
            p.close()


ROWS = "(id) => jQuery(document.querySelector(`#table-container-${id} table[id^=DataTables_Table]`)).DataTable().rows({search: 'applied'}).count()"
ANSWERS = """(id) => { const dt = jQuery(document.querySelector(`#table-container-${id} table[id^=DataTables_Table]`)).DataTable();
    return dt.rows({search: 'applied'}).indexes().toArray().join(','); }"""
CELLS = """([id, col]) => [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollBody tbody tr`)].map(tr => tr.children[col] && tr.children[col].textContent.trim())"""
HEADS = """(id) => [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th`)].map(th => ({ text: th.textContent.trim(), w: Math.round(th.getBoundingClientRect().width), state: th.dataset.scoreState || '' }))"""
FILTER = "(id) => JSON.stringify(window.PanelManager.getPanel(id).getConfig().searchBuilderConfig)"
READY = "(id) => window.PanelManager.getPanel(id).isReady()"


def test_the_table_is_drawn_before_a_column_answers_and_its_header_does_not_change(app):
    app.rules["total_counts"] = "hold"
    app.open([KIND, COUNTS])
    app.wait_held("total_counts")
    assert app.eval(ROWS, TABLE) == N_CELLS, "the rows are there while the column is not"
    cells = app.eval(CELLS, [TABLE, 2])
    assert cells and all("…" in c for c in cells), "a column being read says … in its cells"
    heads = app.eval(HEADS, TABLE)
    assert heads[2]["text"] == "total_counts", "no word in the header while it is read"
    app.release()
    app.until("(id) => [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th[data-score-state]`)].every(th => th.dataset.scoreState === 'ready')", TABLE)
    after = app.eval(HEADS, TABLE)
    assert after[2]["text"] == "total_counts", "and none when it arrives"
    assert [h["w"] for h in after[:2]] == [h["w"] for h in heads[:2]] or abs(after[0]["w"] - heads[0]["w"]) < 40
    assert all("…" not in c for c in app.eval(CELLS, [TABLE, 2]))


@pytest.mark.parametrize("kind", ["number", "text-equals", "contains", "starts"])
def test_the_rows_wait_for_a_late_column_the_filter_names_then_equal_a_table_loaded_whole(server, kind):
    root, store = server
    criterion = CRIT[kind]
    column = "total_counts" if kind == "number" else "cell_type"
    saved = json.dumps({"logic": "AND", "criteria": [criterion]})
    with playwright.sync_playwright() as pw:
        whole = Page(pw, root, store)
        late = Page(pw, root, store)
        try:
            whole.open([KIND, COUNTS], [criterion])
            whole.until("(id) => window.PanelManager.getPanel(id).isReady()", TABLE)
            expected = whole.eval(ANSWERS, TABLE)
            assert 0 < len(expected.split(",")) < N_CELLS or expected == "", "the filter keeps some of the rows"
            late.rules[column] = "hold"
            late.open([KIND, COUNTS], [criterion])
            late.wait_held(column)
            assert late.eval(READY, TABLE) is False, "the table says it is not ready while the filter's column is read"
            assert late.page.locator(HELD).count() == 1, "the rows are held"
            assert json.loads(late.eval(FILTER, TABLE))["criteria"][0]["type"] == criterion["type"], "the filter is the saved one while held"
            assert json.loads(late.eval(FILTER, TABLE))["criteria"][0]["value"] == criterion["value"]
            late.release()
            late.until("(id) => window.PanelManager.getPanel(id).isReady()", TABLE)
            late.until("(box) => !document.querySelector(box)", HELD)
            assert late.eval(ANSWERS, TABLE) == expected, "the rows are those of a table loaded whole"
            assert json.loads(late.eval(FILTER, TABLE)) == json.loads(saved) or json.loads(late.eval(FILTER, TABLE))["criteria"][0]["value"] == criterion["value"]
            assert not late.errors and not whole.errors
        finally:
            whole.close()
            late.close()


def test_search_text_holds_the_rows_only_while_a_shown_column_is_read(app):
    app.rules["total_counts"] = "hold"
    app.open([KIND, COUNTS], search="Kup")
    app.wait_held("total_counts")
    assert app.eval(READY, TABLE) is False
    assert app.page.locator(HELD).count() == 1
    app.release()
    app.until(READY, TABLE)
    assert app.page.locator(HELD).count() == 0


def test_a_failed_or_absent_column_does_not_hold_the_rows_for_a_search(app):
    app.rules["total_counts"] = "fail"
    app.open([KIND, COUNTS], search="Kup")
    # a column of the dataset the server does not have: the answer has no key for it (the plot says "not in this dataset" for the same body)
    app.eval("""async (id) => { const { DataManager } = await import('/static/js/data-manager.js'); const real = DataManager.loadObs;
        DataManager.loadObs = (o) => (o.columns && o.columns[0] === 'nope' ? Promise.resolve({ data: {} }) : real(o));
        const panel = window.PanelManager.getPanel(id); panel.updateConfig({ columns: [...panel.getConfig().columns, { type: 'obs', key: 'nope', column: '' }] });
        await panel.refreshTable(); }""", TABLE)
    app.until(READY, TABLE)
    assert app.page.locator(HELD).count() == 0
    heads = {h["text"] for h in app.eval(HEADS, TABLE)}
    assert any(h.startswith("total_counts") and "failed" in h for h in heads), heads
    assert any(h.startswith("nope") and "not in this dataset" in h for h in heads), heads


def test_while_held_the_search_box_takes_text_and_clear_all_can_be_pressed(app):
    app.rules["total_counts"] = "hold"
    app.open([KIND, COUNTS], [CRIT["number"]])
    app.wait_held("total_counts")
    assert app.page.locator(HELD).count() == 1
    pop = open_filter(app.page, TABLE)
    box = app.page.locator(f"{pop} .az-filter-search input")
    box.fill("Kup")
    assert box.input_value() == "Kup"
    assert app.page.locator(f"{pop} .dtsb-clearAll").is_enabled()
    app.page.locator(f"{pop} .dtsb-clearAll").click()
    assert not json.loads(app.eval(FILTER, TABLE)).get("criteria"), "Clear All emptied the filter"
    assert app.page.locator(HELD).count() == 1, "the search text spans the column still being read: the rows stay held"
    app.release()
    app.until(READY, TABLE)
    assert app.page.locator(HELD).count() == 0


def test_export_is_off_until_every_column_is_there_and_a_failed_read_can_be_retried(app):
    app.rules["total_counts"] = "fail-once"
    app.open([KIND, COUNTS])
    app.until("(id) => [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th[data-score-state]`)].some(th => th.dataset.scoreState === 'failed')", TABLE)
    app.until("(id) => [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th[data-score-state]`)].every(th => ['failed', 'ready'].includes(th.dataset.scoreState))", TABLE)      # Export names a column that is still read first
    assert app.page.locator(f"#export-csv-{TABLE}").is_disabled()
    assert app.page.get_attribute(f"#export-csv-{TABLE}", "title") == "'total_counts' has failed: retry it, or remove the column to export"
    assert "failed" in " ".join(h["text"] for h in app.eval(HEADS, TABLE))
    cells = app.eval(CELLS, [TABLE, 2])
    assert cells and set(cells) == {"\u2013"}, "a column that was not read says nothing of its values"
    assert app.page.locator(f"{BOX} .dataTables_scrollBody tbody td .az-score-wait").first.get_attribute("title")
    lh.table_action(app.page, BOX, "score-retry")
    app.until("(id) => [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th[data-score-state]`)].every(th => th.dataset.scoreState === 'ready')", TABLE)
    assert app.page.locator(f"#export-csv-{TABLE}").is_enabled()


def test_a_column_that_takes_no_part_in_the_order_is_painted_without_sorting_the_rows_again(app):
    app.rules["total_counts"] = "hold"
    app.open([KIND, COUNTS])
    app.wait_held("total_counts")
    app.eval("""(box) => { window.__draws = 0; const t = jQuery(document.querySelector(box + ' .dataTables_scrollBody table'));
        t.on('draw.dt', () => window.__draws++); t.DataTable().row(1).select(); }""", BOX)
    info = app.page.inner_text(f"{BOX} .dataTables_info")
    assert "1 row selected" in info, info
    app.release()
    app.until("(id) => [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th[data-score-state]`)].every(th => th.dataset.scoreState === 'ready')", TABLE)
    cells = app.eval(CELLS, [TABLE, 2])
    assert cells and all(float(c) >= 0 for c in cells), cells
    assert app.eval("() => window.__draws") == 0, "the rows were sorted and filtered again for a column that has no say in them"
    assert app.page.locator(f"#export-csv-{TABLE}").is_enabled()
    assert app.page.inner_text(f"{BOX} .dataTables_info") == info                       # the count and the selection stand
    assert app.page.locator(f"{BOX} .dataTables_scrollBody tbody tr").nth(1).get_attribute("class").count("selected") == 1
    app.page.locator(f"{BOX} .dataTables_scrollHead th").nth(2).click(position={"x": 8, "y": 8})
    app.until("""([id]) => { const v = [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollBody tbody tr`)].map(tr => Number(tr.children[2].textContent));
        return v.every((x, i) => !i || v[i - 1] <= x); }""", [TABLE])


def test_stop_ends_one_column_and_leaves_the_others_reading(app):
    app.rules["total_counts"] = "hold"
    app.rules["leiden"] = "hold"
    app.open([KIND, COUNTS, LEIDEN])
    app.wait_held("total_counts")
    app.wait_held("leiden")
    stopped = app.eval("""async (id) => { const { TableColumns } = await import('/static/js/panels/table-utilities/table-columns.js');
        return TableColumns.stop(id, { type: 'obs', key: 'total_counts', column: '' }); }""", TABLE)
    assert stopped is True
    app.until("(id) => [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th`)].some(th => th.dataset.scoreState === 'stopped')", TABLE)
    states = {h["text"].split(" ")[0]: h["state"] for h in app.eval(HEADS, TABLE)}
    assert states["total_counts"] == "stopped" and states["leiden"] == "reading"
    app.release()


def test_a_sorted_column_shows_its_arrow_and_the_table_stands_in_from_the_panels_edges(app):
    app.open([KIND, COUNTS])
    app.until(READY, TABLE)
    app.page.locator(f"{BOX} .dataTables_scrollHead th").nth(2).click()
    app.page.wait_for_selector(f"{BOX} .dataTables_scrollHead th.sorting_asc")
    arrow = """(box) => { const s = getComputedStyle(document.querySelector(`${box} .dataTables_scrollHead th.sorting_asc`), '::after');
        return [s.content, Number(s.opacity)]; }"""
    content, opacity = app.eval(arrow, BOX)
    assert content.startswith('"\u25b2"') and opacity > 0.5, (content, opacity)      # one arrow, after the name
    button = app.page.locator(".az-line-select-btn")
    if not button.is_visible():
        app.page.click(f'.tile[data-tile-id="{TABLE}"] .tile-toggle-controls')
    insets = app.eval("""(box) => { const c = document.querySelector(box).getBoundingClientRect();
        return [`${box} .dataTables_info`, `${box} .dataTables_scroll`, '.az-line-select-btn'].map((s) => document.querySelector(s).getBoundingClientRect().x - c.x); }""", BOX)
    assert all(x >= 8 for x in insets), insets


def test_the_menu_of_a_column_that_is_read_stays_while_another_arrives_and_its_stop_can_be_pressed(app):
    app.rules["total_counts"] = "hold"
    app.rules["leiden"] = "hold"
    app.open([KIND, COUNTS, LEIDEN])
    app.wait_held("total_counts")
    app.wait_held("leiden")
    app.page.click(f".tile[data-tile-id='{TABLE}'] .tile-toggle-controls")
    open_columns(app.page, TABLE)
    card = f"{SURFACE} .az-card[data-index='1']"
    app.page.click(f"{card} .az-card__more")
    menu = "[data-popover='card-menu']"
    app.page.wait_for_selector(f"{menu} [data-op='stop']")
    app.page.evaluate("(s) => { document.querySelector(s).dataset.before = 'yes'; }", card)
    app.release("leiden")
    app.until("(id) => ![...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th`)].some(th => /^leiden/.test(th.textContent.trim()) && th.dataset.scoreState === 'reading')", TABLE)
    app.eval("() => new Promise((resolve) => setTimeout(resolve, 100))")          # the list gathers what it hears for 30 ms
    assert app.page.locator(menu).count() == 1, "another column closed the menu"
    app.page.click(f"{menu} [data-op='stop']")
    app.until("(s) => !document.querySelector(s).dataset.before && /stopped/.test(document.querySelector(s).textContent)", card)
    app.release()


@pytest.mark.parametrize("late", ["still read", "failed", "fails later"])
def test_the_rows_come_when_the_condition_of_the_column_that_is_not_there_is_taken_off(app, late):
    """The filter reads two columns, one is there: with the other's condition gone nothing is waited for."""
    app.rules = {"total_counts": "hold"}
    app.open([COUNTS, KIND], [CRIT["text-equals"], CRIT["number"]])
    app.wait_held("total_counts")
    app.until(f"() => !!document.querySelector('{HELD}') && !!document.querySelector('{BOX} .dataTables_scrollHead th[data-score-state=ready]')")
    if late == "failed":
        for _, route in app.held:
            route.fulfill(status=500, body="{}")
        app.until(f"() => !!document.querySelector('{BOX} th[data-score-state=\"failed\"]')")
    pop = open_filter(app.page, TABLE)
    app.page.locator(f"{pop} .dtsb-delete").nth(1).click()
    app.until(f"() => !document.querySelector('{HELD}') && !document.querySelector('{BOX} .az-score-held-note')", timeout=15_000)

    def right():
        rows = app.eval(f"() => [...document.querySelectorAll('{BOX} .dataTables_scrollBody tbody tr')].map((tr) => tr.textContent)")
        assert rows and all("Kupffer" in row for row in rows), rows
        assert "filtered from 200" in app.page.locator(f"{BOX} .dataTables_info").text_content()
        assert app.page.locator(HELD).count() == 0
    right()
    state = "(s) => document.querySelector(`#table-container-%s .dataTables_scrollHead th[data-score-state='${s}']`)" % TABLE
    if late == "fails later":
        app.page.keyboard.press("Escape")
        for _, route in app.held:
            route.fulfill(status=500, body="{}")
        app.until(state, "failed")
        right()
    if late != "still read":                                  # and Retry reads it, the rows are the filter's as before
        app.rules = {}
        lh.table_action(app.page, BOX, "score-retry")
        app.until(state.replace("document.querySelector(", "!document.querySelector("), "failed")
        app.until(f"() => !document.querySelector('{BOX} .dataTables_scrollHead th[aria-busy=\"true\"]')")
        right()
