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

    def open_link(*plots, estimates="fast", watch=False, tables=()):
        ids = [TABLE, GROUPING, *([NESTED] if OF_NESTED in plots else []), *([IN_TABLE] if VENN in plots else []), *tables, *plots]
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
        try:
            page.wait_for_function(DRAWN, arg=list(plots), timeout=60000)
        except playwright.TimeoutError:
            pytest.fail("not drawn: " + json.dumps({i: page.inner_text(f'.tile[data-tile-id="{i}"]')[:600] for i in plots}))
        page.wait_for_function(SILENT, arg=list(plots), timeout=30000)
        if PLOT in plots:          # its points are drawn before the groups that colour them have come
            page.wait_for_function(f"([id, n]) => ({NAMES})(id).length === n", arg=[PLOT, len(RIGHT)], timeout=30000)
        return page, answers

    yield open_link
    for context in contexts:
        for page in context.pages:
            page.unroute_all(behavior="ignoreErrors")          # an answer still being made is for nobody
        context.close()


#: writes down every notice of earlier numbers the page shows: the step of the test, the panel, the sentence, and whether the plot
#: showed the numbers that are right for the step (window.__right) at that moment
WATCH = """(() => { window.__said = []; window.__step = 'opening'; window.__right = null;
    const sorted = (all) => JSON.stringify([...all].sort((a, b) => (a[0] < b[0] ? -1 : 1)));
    const look = () => { for (const el of document.querySelectorAll('.score-notice, .ps-tag, .present-line')) {
    const text = `${el.textContent.trim()} ${el.title || ''}`; if (!/Showing the previous numbers|Previous numbers/.test(text)) continue;
    const id = el.closest('.tile').dataset.tileId; const step = window.__step;
    if (window.__said.some((s) => s.step === step && s.id === id && s.text === text)) continue;
    const read = id.startsWith('cell-plot') ? NAMES : (one) => Object.entries(BARS(one));
    window.__said.push({ step, id, text, right: !!window.__right && sorted(read(id)) === sorted(Object.entries(window.__right)) }); } };
    new MutationObserver(look).observe(document, { childList: true, subtree: true, characterData: true }); })();""".replace("NAMES", f"({NAMES})").replace("BARS", f"({BARS})")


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


def test_a_venn_that_reads_a_grouping_only_for_one_set_says_it_too(opened):
    """It reads the grouping beside its own counts, so no notice of its own speaks of the grouping's change."""
    page, _ = opened(VENN, estimates="long")
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function(f"(id) => ({SAYS_SO})(id) && ({SAYS})(id).update", arg=VENN, timeout=20000)
    refused = page.evaluate(SAVE, VENN)
    assert (refused["saved"], refused["copied"]) == (0, 0), refused
    page.click(f'.tile[data-tile-id="{VENN}"] .score-notice [data-ps-action="score-update"]')
    page.wait_for_function(SILENT, arg=[VENN], timeout=30000)
    page.evaluate("async () => { window.__present = await import('/static/js/utils/present-state.js'); }")      # a wait cannot await: an async check passes at once
    page.wait_for_function("(id) => window.__present.saveRefusal(id) === ''", arg=VENN, timeout=30000)
    made = page.evaluate(SAVE, VENN)
    assert (made["saved"], made["copied"]) == (1, 1), made


def test_a_check_of_the_cost_that_never_ends_is_said_and_update_does_not_need_it(opened):
    page, answers = opened(COUNT)
    answers.mode = "never"
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function(SAYS_SO, arg=COUNT, timeout=10000)
    assert page.evaluate(BARS, COUNT) == RIGHT, "the earlier numbers"
    refused = page.evaluate(SAVE, COUNT)
    assert (refused["saved"], refused["copied"]) == (0, 0), refused


def test_in_ordinary_use_a_notice_is_only_ever_said_of_earlier_numbers_and_goes_with_them(opened):
    """An edit that is applied by itself within a second shows none. On a slow machine one takes longer: then it is said, and it is true."""
    page, _ = opened(COUNT, PLOT, watch=True)
    assert _numbers(page, COUNT) == RIGHT
    assert [s for s in page.evaluate("() => window.__said") if s["step"] != "opening"] == []
    for step, (value, right) in enumerate((("Endothelial", EDITED), ("Kupffer", RIGHT), ("Endothelial", EDITED)), 1):
        page.evaluate("([step, right]) => { window.__step = step; window.__right = right; }", [f"edit {step}", right])
        page.evaluate(FILTER, [TABLE, value])
        page.wait_for_function(f"""([id, right]) => {{ const got = ({BARS})(id); const k = Object.keys(right);
            return k.length === Object.keys(got).length && k.every((x) => got[x] === right[x]); }}""", arg=[COUNT, right], timeout=30000)
        page.wait_for_function(SILENT, arg=[COUNT, PLOT], timeout=1500)
        page.wait_for_function(f"([id, right]) => {{ const got = Object.fromEntries(({NAMES})(id)); return Object.keys(right).every((x) => got[x] === right[x]); }}",
                               arg=[PLOT, right], timeout=30000)
    said = page.evaluate("() => window.__said")
    assert [s for s in said if s["right"]] == [], "said of a plot that was right"
    assert [s for s in said if "not applied" in s["text"]] == [], "an edit that is applied by itself asks for no press"


def test_values_that_have_come_but_are_not_drawn_yet_are_not_saved_as_the_old_picture(opened):
    page, _ = opened(PLOT)
    page.evaluate(f"""async (id) => {{ const {{ beginWork }} = await import('/static/js/utils/settle-bus.js');
        window.__end = beginWork('a plot to draw again', {GD}); }}""", PLOT)
    refused = page.evaluate(SAVE, PLOT)
    assert (refused["saved"], refused["copied"]) == (0, 0), refused
    page.evaluate("() => window.__end()")
    made = page.evaluate(SAVE, PLOT)
    assert (made["saved"], made["copied"]) == (1, 1), made


#: presses a panel's CSV button: the files made, and the messages shown
FILE = """async (selector) => { const files = []; const said = []; const create = URL.createObjectURL;
    const hear = (e) => said.push(`${e.detail.title}: ${e.detail.message}`); document.addEventListener('annzarro:notify', hear);
    URL.createObjectURL = (blob) => { files.push(blob.size); return create.call(URL, blob); };
    try { document.querySelector(selector).click(); await new Promise((r) => setTimeout(r, 1500)); return { files: files.length, said }; }
    finally { URL.createObjectURL = create; document.removeEventListener('annzarro:notify', hear); } }"""

#: the button that applies the change in the panel of `selector`, as the person reads it
UPDATE_BUTTON = """(selector) => { const tile = document.querySelector(selector).closest('.tile');
    const one = [...tile.querySelectorAll('button')].find((b) => /^Update/.test(b.textContent.trim()) && b.offsetParent); return one ? one.textContent.trim() : ''; }"""


@pytest.mark.parametrize("button", [f'.tile[data-tile-id="{GROUPING}"] .cgg__export', f'.tile[data-tile-id="{GROUPING}"] .cgg__export-cells', f"#export-csv-{SHOWS}"],
                         ids=["groups", "cells-of-groups", "table"])
def test_the_file_of_a_grouping_or_a_table_behind_a_held_edit_is_not_made(opened, button):
    page, _ = opened(COUNT, estimates="long", tables=[SHOWS])
    page.wait_for_selector(button, state="attached", timeout=30000)
    page.wait_for_function("(id) => $(`#table-container-${id} .dataTables_scrollBody tbody`).text().includes('in Cell Table')", arg=SHOWS, timeout=30000)
    assert page.evaluate(FILE, button)["files"] == 1, "the present state is saved"
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function(SAYS_SO, arg=COUNT, timeout=20000)
    page.wait_for_function(f"(selector) => !!({UPDATE_BUTTON})(selector)", arg=button, timeout=20000)
    refused = page.evaluate(FILE, button)
    assert refused["files"] == 0, refused
    named = page.evaluate(UPDATE_BUTTON, button)
    assert named.startswith("Update") and any(s.startswith("Not downloaded: ") and f"Press {named} on this panel" in s for s in refused["said"]), (named, refused)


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
    why = page.evaluate("async (id) => (await import('/static/js/utils/present-state.js')).saveRefusal(id)", NESTED)
    assert "was not computed. Press Retry on this panel" in why, why
    page.unroute("**/api/v1/data/cell_groups*", fail)
    page.click(f"{status} .cgrp-action")
    page.wait_for_selector(f'{status}[data-state="ready"]', timeout=30000)
    page.wait_for_function(SILENT, arg=[OF_NESTED], timeout=30000)
    assert any("Endothelial" in k and n == 79 for k, n in _numbers(page, OF_NESTED).items())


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


#: where the notice lies over the plot: the share of the plot's height that it covers, and where it ends
COVERS = f"""(id) => {{ const gd = {GD}; const plot = gd.getBoundingClientRect(); const card = gd.querySelector(':scope > .score-notice .filter-notice__card').getBoundingClientRect();
    return {{ share: card.height / plot.height, ends: (card.bottom - plot.top) / plot.height, inside: card.left >= plot.left - 1 && card.right <= plot.right + 1,
        size: [plot.width, plot.height] }}; }}"""


@pytest.mark.parametrize("small", ["low", "narrow"])
def test_in_a_small_panel_the_notice_leaves_the_bars_to_be_seen(opened, small):
    page, _ = opened(COUNT, estimates="long")
    if small == "narrow":
        page.set_viewport_size({"width": 760, "height": 900})
    else:
        page.add_style_tag(content=f'.tile[data-tile-id="{COUNT}"] .ccnt-plot-area {{ flex: none; height: 240px; }}')
    page.wait_for_function(f"(id) => {{ const at = {GD}.getBoundingClientRect(); return Math.min(at.width, at.height) <= 320; }}", arg=COUNT, timeout=10000)
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_function(f"(id) => ({SAYS})(id).update", arg=COUNT, timeout=20000)
    at = page.evaluate(COVERS, COUNT)
    assert at["inside"] and at["ends"] < 0.4, f"the notice covers the middle of the plot: {at}"
    page.click(f'.tile[data-tile-id="{COUNT}"] .score-notice [data-ps-action="score-update"]')
    page.wait_for_function(SILENT, arg=[COUNT], timeout=30000)


def test_the_line_under_a_status_keeps_its_distance_from_the_edge(opened):
    page, _ = opened(OF_NESTED, estimates="long")
    page.evaluate(FILTER, [TABLE, "Endothelial"])
    page.wait_for_selector(f'.tile[data-tile-id="{NESTED}"] .present-line', timeout=20000)
    gap = page.evaluate("""(id) => { const line = document.querySelector(`.tile[data-tile-id="${id}"] .present-line`); const range = document.createRange();
        range.selectNodeContents(line.firstChild); return range.getBoundingClientRect().left - line.parentElement.getBoundingClientRect().left; }""", NESTED)
    assert gap >= 8, f"{gap} px from the panel's edge"
