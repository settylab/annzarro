"""The badge of the loading display (v0.9.9, the operator's decision of 2020-12-20): what is drawn already is never covered.

The store and the fake score route are test_gene_score_plots.py's. A plot coloured by a score that is being computed keeps its
drawing, readable and usable, and its bottom bar says "Updating…" (with the count) or, for a question nobody has answered,
"Out of date". The badge moves and resizes nothing, and goes the moment the new drawing is there.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser import axis_sets  # noqa: E402
from annzarro.tests.browser import test_gene_score_plots as gs  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

C = gs.C


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    proc, root, store = gs._served(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = gs._new_page(browser)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


#: the badge of a tile: its text, its look and its pop-over
BADGE = """(tile) => {
    const tag = document.querySelector(tile + ' .ps-tag[data-tag="wait"]');
    if (!tag) return null;
    const pop = document.querySelector(tile + ' .ps-pop[data-pop="wait"]');
    return { text: tag.textContent.trim(), severity: [...tag.classList].find(c => c.startsWith('ps-tag--')),
             pop: pop && { open: !pop.hidden, text: pop.querySelector('.ps-pop-text').textContent,
                           actions: [...pop.querySelectorAll('[data-ps-action]')].map(b => b.dataset.psAction + '|' + b.textContent.trim()),
                           tick: !!pop.querySelector('[data-ps-tick]') } };
}"""

#: where the plot and its bar are, and whether the drawing takes the pointer
LAYOUT = """(tile) => {
    const box = (e) => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round); };
    const host = document.querySelector(tile + ' [id^="plot-container-"]');
    const gd = host.classList.contains('js-plotly-plot') ? host : host.querySelector('.js-plotly-plot');
    const strip = host.parentNode.querySelector('.plot-status, .plot-status-reserve');
    const style = getComputedStyle(gd);
    const at = host.getBoundingClientRect();
    const hit = document.elementFromPoint(at.x + at.width / 2, at.y + at.height / 2);
    return { host: box(host), plot: box(gd), strip: strip && box(strip), opacity: style.opacity, filter: style.filter,
             pointer: style.pointerEvents, wait: host.getAttribute('data-wait'), line: !!host.querySelector('.az-wait'),
             reachable: !!hit && gd.contains(hit) };
}"""


def _drawn_and_computing(page, served):
    gs._slow(page, "auto", 30)
    obs_colour = gs._cell("cell-plot-C", color={"type": "obs", "key": "score"})
    gs._open(page, served, plots=(("cell-plot-C", obs_colour),))
    until(page, "(t) => { const g = document.querySelector(t + ' .js-plotly-plot'); return !!(g && g.data && g.data.length); }", C)
    before = page.evaluate(LAYOUT, C)
    axis_sets.pick_set(page, C, "color", gs.SIG)
    until(page, "() => window.__ctls.length === 1")
    gs._frame(page, 0, type="progress", done=61, total=200, entries_done=3_000_000_000, entries_total=10_000_000_000, running_s=60,
              queue={"ahead": 0, "sharing": 0})
    until(page, "(t) => !!document.querySelector(t + ' .ps-tag[data-tag=\"wait\"]')", C)
    return before


def test_a_drawn_plot_that_updates_keeps_its_drawing_and_says_it_in_its_bottom_bar(page, served):
    before = _drawn_and_computing(page, served)
    badge = page.evaluate(BADGE, C)
    assert badge["text"] == "Updating… 61 of 200 genes", badge
    assert badge["severity"] == "ps-tag--notice"
    assert gs._drawn(page), "the old drawing is in the page"
    during = page.evaluate(LAYOUT, C)
    assert (during["opacity"], during["filter"], during["pointer"]) == ("1", "none", "auto"), "not faded, not blurred, not out of reach"
    assert during["wait"] is None and not during["line"], "no line over it, nothing laid over it"
    assert during["reachable"], "the point under the middle of the plot is the plot's own"
    assert (during["host"], during["plot"], during["strip"]) == (before["host"], before["plot"], before["strip"]), "nothing moved or resized"
    gs._finish(page, 0)
    gs._wait_coloured(page)
    until(page, "(t) => !document.querySelector(t + ' .ps-tag[data-tag=\"wait\"]')", C)
    after = page.evaluate(LAYOUT, C)
    assert (after["host"], after["plot"], after["strip"]) == (before["host"], before["plot"], before["strip"])


def test_the_badge_pop_over_holds_the_sentence_and_cancel_stops_the_work(page, served):
    _drawn_and_computing(page, served)
    page.click(f"{C} .ps-tag[data-tag='wait']")
    badge = page.evaluate(BADGE, C)
    assert badge["pop"]["open"]
    assert "Computing" in badge["pop"]["text"] and "61 of 200 genes" in badge["pop"]["text"], badge
    assert badge["pop"]["actions"] == ["cancel|Cancel"], badge
    page.click(f"{C} .ps-pop[data-pop='wait'] [data-ps-action='cancel']")
    page.wait_for_selector(f"{C} .score-notice[data-state='cancelled']")
    assert page.evaluate(BADGE, C) is None, "a cancelled computation keeps its card, and the badge is gone with the work"
    until(page, "(t) => !!document.querySelector(t + ' .ps-tag[data-tag=\"score\"]')", C)
    assert gs._tag(page) == "Score canceled"


def test_a_question_on_a_drawn_plot_is_an_out_of_date_badge_with_compute_and_the_tick(page, served):
    gs._slow(page, "confirm", 130)
    gs._open(page, served, wait=False)
    until(page, "(t) => !!document.querySelector(t + ' .ps-tag[data-tag=\"wait\"]')", C)
    badge = page.evaluate(BADGE, C)
    assert badge["text"] == "Out of date" and badge["severity"] == "ps-tag--warning", badge
    assert "'T cell score' will take about 2 minutes." in badge["pop"]["text"]
    assert [a for a in badge["pop"]["actions"] if a.startswith("score-compute")] == ["score-compute|Compute"]
    assert badge["pop"]["tick"], "Don't ask again for this panel is in the pop-over"
    assert not page.locator(f"{C} .az-wait").count(), "no line over the plot"
    assert gs._drawn(page)
    assert gs._tag(page) is None, "the badge is the panel's tag: the painter's own is left out"
    box = gs._box(page)
    page.click(f"{C} .ps-tag[data-tag='wait']")
    page.click(f"{C} .ps-pop[data-pop='wait'] [data-ps-action='score-compute']")
    until(page, "() => window.__ctls.length === 1")
    assert gs._calls(page, "compute")[0]["confirm"] is True
    gs._frame(page, 0, type="progress", done=1, total=2)
    until(page, "(t) => ((document.querySelector(t + ' .ps-tag[data-tag=\"wait\"]') || {textContent: ''}).textContent).includes('1 of 2 genes')", C)
    assert gs._box(page) == box, "the badge moves and resizes nothing"


#: why a panel's picture or file may not be saved now: '' when it may (utils/load-scope.js notFinal, the one check of Export, Copy and CSV)
NOT_FINAL = """async (tile) => { const { notFinal } = await import('/static/js/utils/load-scope.js');
    return notFinal(document.querySelector(tile + ' [id^="plot-container-"]')); }"""


def test_export_copy_and_csv_stay_refused_while_the_badge_says_updating_and_are_open_again_when_it_is_gone(page, served):
    _drawn_and_computing(page, served)
    why = page.evaluate(NOT_FINAL, C)
    assert why, "nothing may be saved from a panel that updates"
    gs._finish(page, 0)
    gs._wait_coloured(page)
    until(page, "(t) => !document.querySelector(t + ' .ps-tag[data-tag=\"wait\"]')", C)
    assert page.evaluate(NOT_FINAL, C) == "", "saving is open again once the new drawing is there"


def test_a_cancelled_question_is_not_a_plot_that_looks_up_to_date(page, served):
    """The question stands (nothing happens until it is answered): the plot has no colour, and the strip keeps saying so; a cancelled
    computation keeps its card and its tag, never the plain strip of a plot that is up to date."""
    gs._slow(page, "confirm", 130)
    gs._open(page, served, wait=False)
    until(page, "(t) => !!document.querySelector(t + ' .ps-tag[data-tag=\"wait\"]')", C)
    assert page.evaluate(BADGE, C)["text"] == "Out of date"
    gs._action(page, "score-compute")
    until(page, "() => window.__ctls.length === 1")
    gs._frame(page, 0, type="progress", done=1, total=2)
    until(page, "(t) => ((document.querySelector(t + ' .ps-tag[data-tag=\"wait\"]') || {textContent: ''}).textContent).includes('Updating')", C)
    gs._action(page, "cancel")
    page.wait_for_selector(f"{C} .score-notice[data-state='cancelled']")
    until(page, "(t) => !!document.querySelector(t + ' .ps-tag[data-tag=\"score\"]')", C)
    assert gs._tag(page) == "Score canceled"
    until(page, "(t) => !document.querySelector(t + ' .ps-tag[data-tag=\"wait\"]')", C)       # the plot's own redraw says "Drawing" for a moment
    assert gs._drawn(page) and page.locator(f"{C} .colorbar").count() == 0, "the plot is still the plot without colour, and says so"


#: the table's body, its wrapper and its info line: where they are, and what a point on the pager's Next button reaches
TABLE_LAYOUT = """(box) => {
    const r = (e) => { const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height].map(Math.round); };
    const next = document.querySelector(box + ' .paginate_button.next') || document.querySelector(box + ' .dataTables_paginate');
    const at = next.getBoundingClientRect();
    const hit = document.elementFromPoint(at.x + at.width / 2, at.y + at.height / 2);
    const info = document.querySelector(box + ' .dataTables_info');
    const strip = info.nextElementSibling && info.nextElementSibling.classList.contains('plot-status') ? info.nextElementSibling : null;
    return { body: r(document.querySelector(box + ' .dataTables_scrollBody')), wrapper: r(document.querySelector(box + ' .dataTables_wrapper')),
             info: r(info), pagerReachable: !!hit && !!hit.closest('.dataTables_paginate'),
             badge: strip ? strip.textContent.trim() : null, floats: strip ? getComputedStyle(strip).position : null };
}"""


def test_a_table_that_updates_says_it_at_the_end_of_its_info_line_and_nothing_moves(page, served):
    from annzarro.tests.browser import test_gene_score_tables as T
    T._ready_table(page, served, sig_open=True)
    before = page.evaluate(TABLE_LAYOUT, T.BOX)
    values = T._column(page, 2)
    assert before["badge"] is None
    gs._slow(page, "auto", 1)
    page.evaluate("() => window.PanelManager.getPanel('gene-signature-S').addGenes(['GENE0100'])")
    until(page, "() => window.__ctls.length === 2")
    until(page, "(box) => !!document.querySelector(box + ' .ps-tag[data-tag=\"wait\"]')", T.BOX)
    during = page.evaluate(TABLE_LAYOUT, T.BOX)
    assert during["badge"].startswith("Updating") and during["floats"] == "sticky", during
    assert (during["body"], during["wrapper"], during["info"]) == (before["body"], before["wrapper"], before["info"]), "nothing moved or resized"
    assert during["pagerReachable"], "the badge covers none of the pager"
    assert T._column(page, 2) == values, "the rows are the ones that were drawn, readable"
    gs._finish(page, 1, [float(v) * 2 for v in gs.RAMP])
    T._wait_no_notice(page)
    after = page.evaluate(TABLE_LAYOUT, T.BOX)
    assert (after["body"], after["wrapper"], after["info"]) == (before["body"], before["wrapper"], before["info"])


#: the badge is inside what is seen of the tile, and nothing in or around the table is scrolled (the tile at a width the test sets)
TABLE_SEEN = """([box, w]) => {
    const tile = document.querySelector('.tile:has(' + box + ')');
    tile.style.flex = 'none'; tile.style.width = w + 'px';
    const tag = document.querySelector(box + ' .ps-tag[data-tag=wait]');
    const pop = document.querySelector(box + ' .ps-pop[data-pop=wait]');
    const t = tile.getBoundingClientRect(), g = tag.getBoundingClientRect(), p = pop && !pop.hidden ? pop.getBoundingClientRect() : null;
    const scrolled = []; for (let e = tag; e; e = e.parentElement) if (e.scrollLeft) scrolled.push(e.className.toString().slice(0, 40) + ' ' + e.scrollLeft);
    const inside = (r) => !r || (r.left >= t.left - 0.5 && r.right <= t.right + 0.5 && r.left >= 0 && r.right <= window.innerWidth);
    return { tagInside: inside(g), popInside: inside(p), popOpen: !!p, scrolled };
}"""


@pytest.mark.parametrize("width", [340, 480, 560, 900])
def test_a_tables_badge_is_in_sight_and_its_pop_over_scrolls_nothing(page, served, width):
    from annzarro.tests.browser import test_gene_score_tables as T
    T._ready_table(page, served, sig_open=True)
    gs._slow(page, "auto", 1)
    page.evaluate("() => window.PanelManager.getPanel('gene-signature-S').addGenes(['GENE0100'])")
    until(page, "() => window.__ctls.length === 2")
    until(page, "(box) => !!document.querySelector(box + ' .ps-tag[data-tag=\"wait\"]')", T.BOX)
    seen = page.evaluate(TABLE_SEEN, [T.BOX, width])
    assert seen["tagInside"] and not seen["scrolled"], f"the badge is out of sight, or the table is scrolled: {seen}"
    page.click(f"{T.BOX} .ps-tag[data-tag='wait']")
    seen = page.evaluate(TABLE_SEEN, [T.BOX, width])
    assert seen["popOpen"] and seen["popInside"], f"the pop-over is not inside the window: {seen}"
    assert seen["tagInside"] and not seen["scrolled"], f"opening the pop-over scrolled something: {seen}"
