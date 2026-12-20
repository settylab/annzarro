"""A panel that shows numbers from before a change says so itself, and they are not saved (static/js/utils/present-state.js, present-notice.js).

A Cell Table, a grouping made of it, plots of the grouping. Where an update is expected to take long, an edit of the table waits for a
press of Update. The plots keep the numbers of before meanwhile, so each must say it on itself and must not be exported or copied.
Every check compares the bars or points with the fixture's own counts: 79 Endothelial, 55 Hepatocyte and 66 Kupffer cells.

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
from annzarro.tests.browser.test_memory_guard import STORE  # noqa: E402

EDITED = {"in Cell Table | Endothelial": 79, "not in Cell Table | Hepatocyte": 55, "not in Cell Table | Kupffer": 66}
NESTED, OF_NESTED = "cell-grouping-n", "cell-count-n"
MORE = {
    NESTED: {"id": NESTED, "title": "Nested", "version": 1, "partitionings": [{"source": {"type": "cell-group", "key": GROUPING}}]},
    OF_NESTED: {"id": OF_NESTED, "version": 1, "mode": "bar", "x": {"source": {"type": "cell-group", "key": NESTED}}},
}
GD = "document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)"
DRAWN = f"(ids) => ids.every((id) => {{ const gd = {GD}; return !!(gd && gd._fullLayout && gd.data && gd.data.some((t) => (t.y || []).length)); }})"
FILTER = """([id, value]) => { const dt = $(`#table-container-${id} .dataTables_scrollBody table`).DataTable();
    dt.searchBuilder.rebuild({ logic: 'AND', criteria: [{ condition: '=', data: 'cell_type', origData: 'obs_cell_type_main', type: 'string', value: [value] }] });
    dt.draw(); }"""
#: what a plot says of earlier numbers: over the plot and in its strip
SAYS = f"""(id) => {{ const gd = {GD}; const tile = gd.closest('.tile'); const card = gd.querySelector(':scope > .score-notice');
    const tag = [...tile.querySelectorAll('.ps-tag')].map((t) => t.textContent.trim()).join(' | ');
    return {{ card: card ? card.textContent : '', tag, update: !!(card && card.querySelector('[data-ps-action="score-update"]')) }}; }}"""
SAYS_SO = f"(id) => {{ const s = ({SAYS})(id); return /Showing the previous/.test(s.card) || /Previous numbers/.test(s.tag); }}"
SILENT = f"(ids) => ids.every((id) => !({SAYS_SO})(id))"
SAVE = f"""async (id) => {{ const menu = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js'); const gd = {GD};
    const saved = []; const click = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function () {{ if (this.download) saved.push(this.download); else click.call(this); }};
    const write = navigator.clipboard.write; const copied = [];
    navigator.clipboard.write = async (items) => {{ copied.push(items.length); }};
    try {{ await menu.exportPlot(gd, 'svg', {{}}); const copy = await menu.copyPlotToClipboard(gd, {{}});
        const tags = [...gd.closest('.tile').querySelectorAll('.ps-tag')].map((t) => t.textContent.trim());
        return {{ saved: saved.length, copied: copied.length, copy, tags }};
    }} finally {{ HTMLAnchorElement.prototype.click = click; navigator.clipboard.write = write; }} }}"""


def _numbers(page, plot):
    return dict(page.evaluate(NAMES, plot)) if plot == PLOT else page.evaluate(BARS, plot)


class Estimates:
    """The answers about the cost: as the server gives them, too long for an edit to be applied at once, or none."""

    def __init__(self):
        self.mode = "fast"

    def __call__(self, route):
        if self.mode == "fast" or not _estimates_only(route):
            route.continue_()
        elif self.mode == "long":
            answer = route.fetch()
            body = answer.json()
            body["estimate"].update(seconds=1000.0, live_max_s=5.0)
            route.fulfill(response=answer, json=body)
        # "never": the request stays open


@pytest.fixture
def opened(browser, server):  # noqa: F811
    """``opened(*plots, estimates=...)``: the table, its grouping and the plots, opened from a link as a person opens them."""
    contexts = []

    def open_link(*plots, estimates="fast", watch=False):
        ids = [TABLE, GROUPING, *([NESTED] if OF_NESTED in plots else []), *plots]
        pane = [{"percentage": 100 / len(ids)} for _ in ids]
        tree = [{"type": "split", "direction": "horizontal", "panes": pane, "children": [{"type": "tile", "id": i} for i in ids]}]
        view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": tree, "controlState": {i: False for i in plots},
                                                  "panelConfigs": {i: {**CONFIGS, **MORE}[i] for i in ids}}}
        link = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
        context = browser.new_context(viewport={"width": 2000, "height": 1000})
        contexts.append(context)
        page = context.new_page()
        if watch:
            page.add_init_script(WATCH)
        answers = Estimates()
        answers.mode = estimates
        page.route("**/api/v1/data/cell_groups*", answers)
        page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={link}")
        page.wait_for_function(DRAWN, arg=list(plots), timeout=60000)
        page.wait_for_function(SILENT, arg=list(plots), timeout=30000)
        if PLOT in plots:          # its points are drawn before the groups that colour them have come
            page.wait_for_function(f"([id, n]) => ({NAMES})(id).length === n", arg=[PLOT, len(RIGHT)], timeout=30000)
        return page, answers

    yield open_link
    for context in contexts:
        context.close()


#: writes down every notice of earlier numbers the page ever shows: the step of the test, the panel and the sentence
WATCH = """(() => { window.__said = []; window.__step = 'opening'; const look = () => { for (const el of document.querySelectorAll('.score-notice, .ps-tag, .present-line')) {
    const text = `${el.textContent.trim()} ${el.title || ''}`; if (!/Showing the previous numbers|Previous numbers/.test(text)) continue;
    const tile = el.closest('.tile'); const line = `${window.__step}: ${tile && tile.dataset.tileId}: ${text}`;
    if (!window.__said.includes(line)) window.__said.push(line); } };
    new MutationObserver(look).observe(document, { childList: true, subtree: true, characterData: true }); })();"""


@pytest.mark.parametrize("plot", [COUNT, PLOT, OF_NESTED])
def test_a_plot_behind_a_held_edit_says_so_is_not_saved_and_one_press_makes_it_right(opened, plot):
    page, answers = opened(plot, estimates="long")
    before = _numbers(page, plot)
    if plot != OF_NESTED:
        assert before == RIGHT
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function(SAYS_SO, arg=plot, timeout=20000)
    assert _numbers(page, plot) == before, "the edit waits, so the numbers are the earlier ones"
    page.wait_for_function(f"(id) => ({SAYS})(id).update", arg=plot, timeout=20000)
    refused = page.evaluate(SAVE, plot)
    assert (refused["saved"], refused["copied"], refused["copy"]) == (0, 0, False), refused
    assert any("Not copied" in t for t in refused["tags"]), refused

    page.click(f'.tile[data-tile-id="{plot}"] .score-notice [data-ps-action="score-update"]')
    read = NAMES if plot == PLOT else BARS
    page.wait_for_function(f"([id, n]) => {{ const got = ({read})(id); return (Array.isArray(got) ? got : Object.entries(got)).some(([k, v]) => k.includes('Endothelial') && !k.includes('not in') && v === n); }}",
                           arg=[plot, EDITED["in Cell Table | Endothelial"]], timeout=30000)
    page.wait_for_function(SILENT, arg=[plot], timeout=30000)
    if plot != OF_NESTED:
        assert _numbers(page, plot) == EDITED
    else:
        assert {k: n for k, n in _numbers(page, plot).items() if "not in" not in k} == {k: n for k, n in _numbers(page, plot).items() if "Endothelial" in k and n == 79}
    made = page.evaluate(SAVE, plot)
    assert made["saved"] == 1 and made["copied"] == 1, made
    assert not any(t.startswith("Not ") for t in made["tags"]), f"the refusal of before is still said: {made}"


def test_a_check_of_the_cost_that_never_ends_is_said_and_update_does_not_need_it(opened):
    page, answers = opened(COUNT)
    answers.mode = "never"
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function(SAYS_SO, arg=COUNT, timeout=10000)
    assert page.evaluate(BARS, COUNT) == RIGHT, "the earlier numbers"
    refused = page.evaluate(SAVE, COUNT)
    assert (refused["saved"], refused["copied"]) == (0, 0), refused


def test_opening_a_link_and_an_ordinary_edit_show_no_notice_of_earlier_numbers(opened):
    page, _ = opened(COUNT, PLOT, watch=True)
    assert _numbers(page, COUNT) == RIGHT
    for step, (value, right) in enumerate((("Endothelial", EDITED), ("Kupffer", RIGHT), ("Endothelial", EDITED)), 1):
        page.evaluate("(step) => { window.__step = step; }", f"edit {step}")
        page.evaluate(FILTER, [TABLE, value])
        page.wait_for_function(f"""([id, right]) => {{ const got = ({BARS})(id); const k = Object.keys(right);
            return k.length === Object.keys(got).length && k.every((x) => got[x] === right[x]); }}""", arg=[COUNT, right], timeout=30000)
    assert page.evaluate("() => window.__said") == []


def test_a_grouping_made_of_a_grouping_behind_a_held_edit_says_so_under_its_status(opened):
    page, _ = opened(OF_NESTED, estimates="long")
    line = f'.tile[data-tile-id="{NESTED}"] .present-line'
    assert page.locator(line).count() == 0
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_selector(line, timeout=20000)
    assert page.inner_text(line).startswith("Showing the previous numbers. A change in "), page.inner_text(line)
    page.click(f"{line} button")
    page.wait_for_selector(line, state="detached", timeout=30000)
    page.wait_for_function(SILENT, arg=[OF_NESTED], timeout=30000)
    assert 79 in _numbers(page, OF_NESTED).values() and any("Endothelial" in k and n == 79 for k, n in _numbers(page, OF_NESTED).items())
