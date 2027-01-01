"""A plot is computed from the present state: an edit is applied by itself, and while the new numbers are on their way nothing is saved.

A Cell Table, a grouping made of it, plots of the grouping. An edit of the table is computed at once; the test holds the server's answer
back, so the plots are still on their way. Meanwhile Export, Copy and the CSV files save nothing and say why; once the answer comes, the
plot is right without any press, and saving works. The same while other cells or another dataset are read. Every check compares the
bars or points with the fixture's own counts: 79 Endothelial, 55 Hepatocyte and 66 Kupffer cells.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_dark_theme import browser, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_headless_work_under_way import BARS, CONFIGS, COUNT, GROUPING, NAMES, PLOT, RIGHT, TABLE, _estimates_only  # noqa: E402
from annzarro.tests.browser.test_memory_guard import DATA_DIR, STORE  # noqa: E402

EDITED = {"in Cell Table | Endothelial": 79, "not in Cell Table | Hepatocyte": 55, "not in Cell Table | Kupffer": 66}
NESTED, OF_NESTED, SHOWS, VENN, IN_TABLE = "cell-grouping-n", "cell-count-n", "cell-table-s", "cell-count-v", "cell-grouping-t"
MORE = {
    NESTED: {"id": NESTED, "title": "Nested", "version": 1, "partitionings": [{"source": {"type": "cell-group", "key": GROUPING}}]},
    SHOWS: {"id": SHOWS, "title": "Shows", "columns": [{"type": "cell-group", "key": GROUPING, "column": ""}]},
    IN_TABLE: {"id": IN_TABLE, "version": 1, "partitionings": [{"source": {"type": "table", "key": TABLE}}]},
    VENN: {"id": VENN, "version": 1, "mode": "venn", "sets": [{"source": {"type": "cell-group", "key": IN_TABLE}, "member": {"group": ["@in"], "groupWas": ["in Cell Table"]}},
                                                             {"source": {"type": "obs", "key": "cell_type"}, "member": {"levels": ["c:Endothelial"]}}]},
    OF_NESTED: {"id": OF_NESTED, "version": 1, "mode": "bar", "x": {"source": {"type": "cell-group", "key": NESTED}}},
}
GD = "document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)"
DRAWN = f"(ids) => ids.every((id) => {{ const gd = {GD}; return !!(gd && gd._fullLayout && gd.data && (gd.data.some((t) => (t.y || []).length) || (gd.layout.shapes || []).length)); }})"
FILTER = """([id, value]) => { const dt = $(`#table-container-${id} .dataTables_scrollBody table`).DataTable();
    dt.searchBuilder.rebuild({ logic: 'AND', criteria: [{ condition: '=', data: 'cell_type', origData: 'obs_cell_type_main', type: 'string', value: [value] }] });
    dt.draw(); }"""
#: Export as SVG and Copy, as the plot's menu does them: what was saved, and the tags of the plot's strip
SAVE = f"""async (id) => {{ const menu = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js'); const gd = {GD};
    const saved = []; const click = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function () {{ if (this.download) saved.push(this.download); else click.call(this); }};
    const write = navigator.clipboard.write; const copied = [];
    navigator.clipboard.write = async (items) => {{ for (const item of items) await item.getType('image/png'); copied.push(items.length); }};      // as a real one: the picture first
    try {{ await menu.exportPlot(gd, 'svg', {{}}); const copy = await menu.copyPlotToClipboard(gd, {{}});
        const tags = [...gd.closest('.tile').querySelectorAll('.ps-tag')].map((t) => t.textContent.trim());
        return {{ saved: saved.length, copied: copied.length, copy, tags }};
    }} finally {{ HTMLAnchorElement.prototype.click = click; navigator.clipboard.write = write; }} }}"""
#: presses a panel's CSV button: the files made, and the messages shown
FILE = """async (selector) => { const files = []; const said = []; const create = URL.createObjectURL;
    const hear = (e) => said.push(`${e.detail.title}: ${e.detail.message}`); document.addEventListener('annzarro:notify', hear);
    URL.createObjectURL = (blob) => { files.push(blob.size); return create.call(URL, blob); };
    try { document.querySelector(selector).click(); await new Promise((r) => setTimeout(r, 1500)); return { files: files.length, said }; }
    finally { URL.createObjectURL = create; document.removeEventListener('annzarro:notify', hear); } }"""


#: asks for other cells or another dataset, then every 5 ms: at the first look that still draws the bars of before, Export as SVG once
OTHER_CELLS = f"""async ([id, edit, other]) => {{ const menu = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js');
    const read = () => {{ try {{ return JSON.stringify(({BARS})(id)); }} catch (e) {{ return 'none'; }} }}; const before = read();
    const saved = []; const click = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function () {{ if (this.download) saved.push(this.download); else click.call(this); }};
    let tried = null;
    try {{
        if (edit === 'subset') document.getElementById('subset-apply').click(); else window.annzarro.openDataset(other);
        for (let t = 0; t < 400 && !tried; t++) {{
            await new Promise((r) => setTimeout(r, 5));     // a press of Export comes a task after the click at the earliest
            if (read() === before && {GD}) {{ const gd = {GD}; await menu.exportPlot(gd, 'svg', {{}});
                tried = {{ saved: saved.length, tags: [...gd.closest('.tile').querySelectorAll('.ps-tag')].map((x) => x.textContent.trim()) }}; }}
        }}
        return tried;
    }} finally {{ HTMLAnchorElement.prototype.click = click; }} }}"""


def COMPUTED(request):
    """A request for the groups themselves, not for their cost."""
    return "/api/v1/data/cell_groups" in request.url and not json.loads(request.post_data or "{}").get("estimate_only")


def _numbers(page, plot):
    return dict(page.evaluate(NAMES, plot)) if plot == PLOT else page.evaluate(BARS, plot)


class Answers:
    """The server's groups: given at once, or held back (``hold``) until ``release()``. The cost is always answered."""

    def __init__(self):
        self.hold, self.held = False, []

    def __call__(self, route):
        if self.hold and not _estimates_only(route):
            self.held.append(route)
        else:
            route.continue_()

    def release(self):
        self.hold = False
        for route in self.held:
            route.continue_()
        self.held.clear()


@pytest.fixture
def opened(browser, server):  # noqa: F811
    """``opened(*plots, tables=...)``: the table, its grouping and the plots, opened from a link as a person opens them."""
    contexts = []

    def open_link(*plots, tables=()):
        ids = [TABLE, GROUPING, *([NESTED] if OF_NESTED in plots else []), *([IN_TABLE] if VENN in plots else []), *tables, *plots]
        pane = [{"percentage": 100 / len(ids)} for _ in ids]
        tree = [{"type": "split", "direction": "horizontal", "panes": pane, "children": [{"type": "tile", "id": i} for i in ids]}]
        view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": tree, "controlState": {i: False for i in plots},
                                                  "panelConfigs": {i: {**CONFIGS, **MORE}[i] for i in ids}}}
        link = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
        context = browser.new_context(viewport={"width": 2000, "height": 1000})
        contexts.append(context)
        page = context.new_page()
        answers = Answers()
        page.route("**/api/v1/data/cell_groups*", answers)
        page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={link}")
        try:
            page.wait_for_function(DRAWN, arg=list(plots), timeout=60000)
        except playwright.TimeoutError:
            pytest.fail("not drawn: " + json.dumps({i: page.inner_text(f'.tile[data-tile-id="{i}"]')[:600] for i in plots}))
        if PLOT in plots:          # its points are drawn before the groups that colour them have come
            page.wait_for_function(f"([id, n]) => ({NAMES})(id).length === n", arg=[PLOT, len(RIGHT)], timeout=30000)
        page.evaluate("async () => { window.__notFinal = (await import('/static/js/utils/load-scope.js')).notFinal; }")
        page.wait_for_function("() => window.__notFinal() === ''", timeout=30000)
        return page, answers

    yield open_link
    for context in contexts:
        for page in context.pages:
            page.unroute_all(behavior="ignoreErrors")          # an answer still being made is for nobody
        context.close()


def _edited(page, plot):
    read = NAMES if plot == PLOT else BARS
    page.wait_for_function(f"([id, n]) => {{ const got = ({read})(id); return (Array.isArray(got) ? got : Object.entries(got)).some(([k, v]) => k.includes('Endothelial') && !k.includes('not in') && v === n); }}",
                           arg=[plot, EDITED["in Cell Table | Endothelial"]], timeout=30000)


@pytest.mark.parametrize("plot", [COUNT, PLOT, OF_NESTED, VENN])
def test_while_a_plot_computes_nothing_is_saved_and_then_it_is_right_by_itself(opened, plot):
    page, answers = opened(plot)
    answers.hold = True
    with page.expect_request(COMPUTED, timeout=20000):         # the edit is computed by itself, and its answer is held back
        page.evaluate(FILTER, [TABLE, "Endothelial"])
    assert page.evaluate("() => window.__notFinal()"), "the page says nothing is under way"
    refused = page.evaluate(SAVE, plot)
    assert (refused["saved"], refused["copied"], refused["copy"]) == (0, 0, False), refused
    assert any(t.startswith("Not ") for t in refused["tags"]), refused
    assert page.locator(f'.tile[data-tile-id="{plot}"] button:text-matches("^Update")').count() == 0, "there is nothing to press"

    answers.release()
    if plot != VENN:
        _edited(page, plot)
    page.wait_for_function("() => window.__notFinal() === ''", timeout=30000)
    if plot in (COUNT, PLOT):
        assert _numbers(page, plot) == EDITED
    made = page.evaluate(SAVE, plot)
    assert made["saved"] == 1 and made["copied"] == 1, made


def test_values_that_have_come_but_are_not_drawn_yet_are_not_saved_as_the_old_picture(opened):
    page, _ = opened(PLOT)
    page.evaluate(f"""async (id) => {{ const {{ beginWork }} = await import('/static/js/utils/settle-bus.js');
        window.__end = beginWork('a plot to draw again', {GD}); }}""", PLOT)
    refused = page.evaluate(SAVE, PLOT)
    assert (refused["saved"], refused["copied"]) == (0, 0), refused
    page.evaluate("() => window.__end()")
    made = page.evaluate(SAVE, PLOT)
    assert (made["saved"], made["copied"]) == (1, 1), made


@pytest.mark.parametrize("button", [f'.tile[data-tile-id="{GROUPING}"] .cgg__export', f'.tile[data-tile-id="{GROUPING}"] .cgg__export-cells', f"#export-csv-{SHOWS}"],
                         ids=["groups", "cells-of-groups", "table"])
def test_the_file_of_a_grouping_or_a_table_is_not_made_while_it_computes(opened, button):
    page, answers = opened(COUNT, tables=[SHOWS])
    page.wait_for_selector(button, state="attached", timeout=30000)
    page.wait_for_function("(id) => $(`#table-container-${id} .dataTables_scrollBody tbody`).text().includes('in Cell Table')", arg=SHOWS, timeout=30000)
    assert page.evaluate(FILE, button)["files"] == 1, "the present state is saved"
    answers.hold = True
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function("() => window.__notFinal() !== ''", timeout=20000)
    refused = page.evaluate(FILE, button)
    assert refused["files"] == 0 and any(s.startswith("Not downloaded: ") for s in refused["said"]), refused
    answers.release()
    page.wait_for_function("() => window.__notFinal() === ''", timeout=30000)
    assert page.evaluate(FILE, button)["files"] == 1, "the new state is saved"


def test_a_grouping_made_of_a_grouping_that_failed_says_which_one_and_what_helps(opened):
    page, _ = opened(OF_NESTED)
    status = f'.tile[data-tile-id="{NESTED}"] .cgrp-status'
    broken = {"status": 500, "content_type": "application/json", "body": json.dumps({"error": {"code": "broken", "message": "broken for the test"}})}

    def fail(route):
        route.continue_() if _estimates_only(route) else route.fulfill(**broken)

    page.route("**/api/v1/data/cell_groups*", fail)
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_selector(f'{status}[data-state="failed"]', timeout=20000)
    said = page.inner_text(f"{status} .cgrp-status__text")
    title = page.evaluate("(id) => PanelManager.getPanel(id).getTitle()", GROUPING)
    assert said.startswith(f"'{title}' could not be computed"), said
    assert page.locator(f"{status} .cgrp-action").all_inner_texts() == ["Retry"]
    page.unroute("**/api/v1/data/cell_groups*", fail)
    page.click(f"{status} .cgrp-action")
    page.wait_for_selector(f'{status}[data-state="ready"]', timeout=30000)
    _edited(page, OF_NESTED)


@pytest.mark.parametrize("edit", ["subset", "switch"])
def test_while_other_cells_or_another_dataset_come_the_plot_of_before_is_not_saved(opened, edit):
    page, _ = opened(COUNT)
    if edit == "subset":
        page.click("#subset-button")
        page.wait_for_selector("#subset-apply", state="visible", timeout=10_000)
        if not page.is_checked("#subset-enabled"):
            page.check("#subset-enabled")
        if page.is_checked("#subset-n-all"):
            page.uncheck("#subset-n-all")
        page.fill("#subset-n", "100")
        page.wait_for_function("() => !document.getElementById('subset-apply').disabled", timeout=15000)
    tried = page.evaluate(OTHER_CELLS, [COUNT, edit, os.path.join(DATA_DIR, "fixture_small_v3.zarr")])
    assert tried is not None, "the bars of before were never seen after the change was asked for"
    assert tried["saved"] == 0 and any(t.startswith("Not ") for t in tried["tags"]), tried
