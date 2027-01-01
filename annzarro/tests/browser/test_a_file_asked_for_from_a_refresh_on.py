"""Export and Copy pressed again and again from the press of Refresh on, for a dataset that another program has written anew, by a plot that stands out of sight
or in view. A file shows the plot whole: as it was, until the new cells are there, and after that as the file is now; or there is none, and the plot says why.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import re

import pytest

from annzarro.tests.browser.test_a_grouping_by_a_table_asks_by_its_rows_of_now import NO_GRAPHICS
from annzarro.tests.browser.test_after_a_refresh_the_user_goes_on import COLOR, PLOT, SHOWN, TILE, _in_file, _opened
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_score_plots import _choose_score
from annzarro.tests.browser.test_groups_and_scores_while_a_dataset_opens import GENE, _drawn, _is, _means_of_the_plot
from annzarro.tests.browser.test_groups_and_scores_while_a_dataset_opens import _opened as _opened_with_a_gene_set
from annzarro.tests.browser.test_refresh_reads_the_file_again import _cells_turned, scored  # noqa: F401  (scored: a fixture)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_until_settled

#: window.__press(): Export as SVG, then Copy, by the functions of the menu. What each gave, what was drawn as it was pressed, and whether the new cells were there by then
PRESS = f"""async ([tile, id]) => {{ const menu = await import('/static/js/panels/plot-utilities/plot-aesthetics-menu.js'); const shown = {SHOWN};
    const host = () => document.querySelector(tile + ' .js-plotly-plot') || document.getElementById(`plot-container-${{id}}`), drawn = () => JSON.stringify(shown(tile).sort());
    const files = [], copies = [], create = URL.createObjectURL, click = HTMLAnchorElement.prototype.click; let there = false; window.__asked = [];
    URL.createObjectURL = (blob) => {{ files.push(blob); return create.call(URL, blob); }};
    HTMLAnchorElement.prototype.click = function () {{ if (!this.download) click.call(this); }};
    navigator.clipboard.write = async (items) => {{ for (const item of items) await item.getType('image/png'); copies.push(items.length); }};      // as a real one: the picture first
    document.addEventListener('datasetChanged', () => {{ there = true; }}, {{ capture: true }});
    window.__press = async () => {{ const one = {{ there, drawn: drawn() }}; files.length = copies.length = 0;
        await menu.exportPlot(host(), 'svg', {{}}); const svg = files.find((blob) => /svg/.test(blob.type)); one.file = svg ? await svg.text() : null;
        one.said = [...document.querySelectorAll(tile + ' .ps-tag, ' + tile + ' .coverage-placeholder__headline')].map((e) => e.textContent.trim()).join(' / ');
        Object.assign(one, {{ thereAtCopy: there, drawnAtCopy: drawn() }}); await menu.copyPlotToClipboard(host(), {{}}); one.copied = copies.length; one.drawnAfter = drawn(); return one; }};
    window.__pressOn = async () => {{ window.__on = true; while (window.__on) {{ window.__asked.push(await window.__press()); await new Promise((r) => setTimeout(r, 40)); }} window.__on = null; }}; }}"""


def _picture(file):
    """What a figure's file draws, without its recipe and without the names that each drawing gives to its parts."""
    ids = {}
    return re.sub(r"(?<=[\"#])[\w-]*(?:clip|legend|cb|topdefs)[\w-]*", lambda one: ids.setdefault(one[0], f"id{len(ids)}"), re.sub(r"<metadata.*?</metadata>", "", file, flags=re.S))


def _genes(store):
    return {name: row[3] for name, row in _in_file(store, COLOR).items()}


@pytest.mark.parametrize("values", ["as they come", "late"])
@pytest.mark.parametrize("stands", ["out of sight", "in view"])
@pytest.mark.parametrize("color", ["a gene", "a score"])
def test_no_file_from_a_refresh_on_shows_two_ages_of_the_dataset(page, scored, color, stands, values):  # noqa: F811
    """At rest, the dataset written anew, Refresh by its button. Out of sight by a shift of its tile (forced: a user scrolls); the presses go by the menu's functions."""
    store = scored[1]
    in_file = _genes if color == "a gene" else _means_of_the_plot
    if color == "a gene":
        _opened(page, scored)
    else:
        _opened_with_a_gene_set(page, scored, GENE)
        _choose_score(page, "color")
    old = in_file(store)
    _wait(page, lambda: _is(_drawn(page), old), "the case: the plot shows the file")
    wait_until_settled(page)
    page.evaluate(PRESS, [TILE, PLOT])
    before = page.evaluate("() => window.__press()")
    graphics = page.evaluate("() => !!document.createElement('canvas').getContext('webgl')")
    assert (bool(before["file"]) and before["copied"] == 1) if graphics else (not before["file"] and NO_GRAPHICS in page.text_content(f"{TILE} .plot-status")), before["said"]
    if stands == "out of sight":
        page.evaluate("(tile) => { const e = document.querySelector(tile); e.style.transition = 'none'; e.style.transform = 'translateY(5000px)'; }", TILE)
    _cells_turned(store)
    due = in_file(store)
    held, hold = [], ["the values"] if values == "late" else []
    page.route(re.compile(r"/data/(layer|gene_score)"), lambda route: held.append(route) if hold else route.continue_())
    page.evaluate("() => { window.__pressOn(); }")
    _wait(page, lambda: page.evaluate("() => window.__asked.length > 0"), "the presses have begun")
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate("() => window.__asked.filter((one) => one.there).length >= 8"), "eight presses with the new cells there", timeout=60)
    hold.clear()
    for route in held:
        route.continue_()
    page.evaluate("(tile) => { document.querySelector(tile).style.transform = ''; }", TILE)
    _wait(page, lambda: _is(_drawn(page), due), "once seen, the plot shows the file as it is now", timeout=60)
    page.evaluate("() => { window.__on = false; }")
    page.wait_for_function("() => window.__on === null", timeout=30000)
    wait_until_settled(page)
    now, asked = page.evaluate("() => window.__press()"), page.evaluate("() => window.__asked")
    print("PRESSES", len(asked), "| new cells there at", sum(one["there"] for one in asked), "| files", sum(bool(one["file"]) for one in asked), "| copies", sum(one["copied"] for one in asked), "| said", sorted({one["said"] for one in asked}))
    if not graphics:
        assert not now["file"] and not any(one["file"] or one["copied"] for one in asked)
        return
    assert now["file"] and now["copied"] == 1, now["said"]
    was, is_ = _picture(before["file"]), _picture(now["file"])
    assert was != is_ and before["drawn"] != now["drawn"], "the case: the two pictures differ"
    for one in asked:
        allowed = [is_] if one["there"] else [was, is_]
        assert not one["file"] or _picture(one["file"]) in allowed, f"a file of neither, or of before with the new cells there: {one['there']} {one['said']} was: {one['file'] and _picture(one['file']) == was}"
        allowed = [now["drawn"]] if one["thereAtCopy"] else [before["drawn"], now["drawn"]]
        assert not one["copied"] or one["drawnAtCopy"] in allowed or one["drawnAfter"] == now["drawn"], f"a copy of neither, or of before with the new cells there: {one['thereAtCopy']} {one['said']}"
