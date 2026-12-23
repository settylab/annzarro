"""A plot that is loading says so until it is drawn, also when a newer load of it replaces the first.

A link's Cell Plot that reads a table loads twice: at once, and again when the table has its rows. The first load ends when the second begins,
and takes away only its own waiting line: with one line for both, the panel stood empty, with no plot and no word, until the drawing.
The coordinates are held until a test lets them go, so no test depends on how fast the machine is.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import re
import time
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests import zarr_compat  # noqa: E402
from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.integration import present_state as ps  # noqa: E402

HOST = "(id) => document.getElementById('plot-container-' + id)"
#: what the panel says while nothing is drawn in it: its waiting line or its notice
WORDS = f"(id) => [...({HOST})(id).querySelectorAll('.az-wait__text, .filter-notice')].map((e) => e.textContent.trim()).filter(Boolean).join(' / ')"
DRAWN = f"(id) => {{ const h = ({HOST})(id), g = h && (h._fullLayout ? h : h.querySelector('.js-plotly-plot')); return !!(g && g._fullLayout && (g.data || []).length); }}"
#: nothing says any more that the plot waits
OVER = "(h) => !h.querySelector('.az-wait') && !h.hasAttribute('aria-busy') && !h.hasAttribute('data-wait') && !document.querySelector('.ps-tag[data-tag=\"wait\"]')"

VIEWS = {**{name: ps.CASES[name][0]["view"] for name in ("cell-table-colour", "cell-mask-removed", "cell-plain")}, "gene-plain": ps.panel_set(ps.gene_plot())["view"],
         "cell-by-batch": ps.panel_set(ps.cell_plot(color=ps.column("obs", "batch")))["view"]}
AXES, COLOURS = re.compile("/api/v1/data/(obsm|varm)/"), re.compile("batch_colors")
AXES_AND_VALUES = re.compile(r"/api/v1/data/(obsm/|obs\?.*columns=batch)")


def prepare(folder):
    """The store of these tests, with colours of its own for `batch`: a plot by it asks for them after its values."""
    path = ps.write_store(folder / "cells.zarr")
    root = zarr_compat.open_group(path, mode="r+")
    uns = root["uns"] if "uns" in root else ps._enc(root.create_group("uns"), "dict", "0.1.0")
    ps._enc(zarr_compat.write_strings(uns, "batch_colors", ["#112233", "#cc4455"]), "string-array", "0.2.0")
    zarr_compat.consolidate(path)


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, config="ui:\n  confirm_links: false\n", prepare=prepare)
    yield root, data / "cells.zarr"
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def opened(root):
    """opened(case, hold) -> (page, let_go): the case's link is open and the answers `hold` names are held, the coordinates of its plot by default."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 1300})
        errors, held, free = [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def let_go():
            free.append(True)
            for route in held:
                try:
                    route.continue_()
                except playwright.Error:      # its load was replaced or stopped: nobody waits for this answer
                    pass

        def go(case, hold=AXES):
            page.route(hold, lambda route: route.continue_() if free else held.append(route))
            view = base64.urlsafe_b64encode(json.dumps(VIEWS[case]).encode()).decode().rstrip("=")
            page.goto(f"{root[0]}/?dataset_path={urllib.parse.quote(str(root[1]), safe='/')}#view={view}")
            page.wait_for_function("() => document.querySelector('.az-wait')")
            until = time.monotonic() + 30
            while not held:
                assert time.monotonic() < until, f"the page did not ask for what this test holds ({hold.pattern}) in 30 s"
                page.evaluate("() => new Promise(requestAnimationFrame)")      # the held request is told to this test meanwhile
            return page, let_go
        try:
            yield go
            assert not errors, errors
        finally:
            browser.close()


def says_it_waits(page, panel):
    expect_stays(lambda: page.evaluate(WORDS, panel), "a panel without a plot is never without a word while its answer is held", page=page, seconds=1)


def drawn_and_over(page, let_go, panel):
    let_go()
    page.wait_for_function(DRAWN, arg=panel)
    page.wait_for_function(f"(id) => ({OVER})(({HOST})(id))", arg=panel)


@pytest.mark.parametrize("case", ["cell-table-colour", "cell-mask-removed"])
def test_a_plot_that_loads_again_for_its_table_says_it_waits_until_it_is_drawn(opened, case):
    page, let_go = opened(case)
    # the table has its rows, and the plot has begun again with them
    page.wait_for_function("(id) => /of [\\d,]+/.test(document.querySelector(`.tile[data-tile-id=\"${id}\"] .dataTables_info`)?.textContent || '')", arg=ps.T)
    page.wait_for_function(f"(id) => !/Table 1/.test(({WORDS})(id))", arg=ps.CELLS)
    says_it_waits(page, ps.CELLS)
    drawn_and_over(page, let_go, ps.CELLS)


def test_the_line_of_the_new_load_is_there_when_the_notice_of_its_table_goes(opened):
    page, let_go = opened("cell-mask-removed", AXES_AND_VALUES)      # no answer arrives, so nothing says the line again
    page.wait_for_function("(id) => /of [\\d,]+/.test(document.querySelector(`.tile[data-tile-id=\"${id}\"] .dataTables_info`)?.textContent || '')", arg=ps.T)
    page.wait_for_function(f"(id) => !/Table 1/.test(({WORDS})(id))", arg=ps.CELLS)
    says_it_waits(page, ps.CELLS)
    drawn_and_over(page, let_go, ps.CELLS)


@pytest.mark.parametrize("case, panel", [("cell-plain", ps.CELLS), ("gene-plain", ps.GENE)])
def test_a_redraw_while_the_first_load_waits_keeps_the_line(opened, case, panel):
    page, let_go = opened(case)
    page.evaluate("(id) => { window.PanelManager.getPanel(id).refreshPlot(); }", panel)
    says_it_waits(page, panel)
    drawn_and_over(page, let_go, panel)


@pytest.mark.parametrize("how", ["cancel", "close"])
def test_no_line_is_left_when_the_newer_load_is_stopped(opened, how):
    page, let_go = opened("cell-plain")
    page.evaluate(f"(id) => {{ window.__host = ({HOST})(id); window.PanelManager.getPanel(id).refreshPlot(); }}", ps.CELLS)
    says_it_waits(page, ps.CELLS)
    if how == "cancel":
        page.click(f"#plot-container-{ps.CELLS} .az-wait button")
    else:
        page.evaluate("(id) => window.PanelManager.closePanel(id)", ps.CELLS)
    page.wait_for_function(f"() => ({OVER})(window.__host)")
    let_go()
    expect_stays(lambda: page.evaluate(f"() => ({OVER})(window.__host)"), "an answer that comes too late must not bring the line back", page=page)


def test_a_replaced_load_that_still_waits_for_the_colours_says_nothing_over_the_new_plot(opened):
    page, let_go = opened("cell-by-batch", COLOURS)
    page.evaluate("([id, color]) => { const p = window.PanelManager.getPanel(id); p.setConfig({ color }); p.refreshPlot(); }", [ps.CELLS, ps.column("obs", "depth")])
    page.wait_for_function(DRAWN, arg=ps.CELLS)
    # the plot's own line and mark: the page's "Opening link" stays until the first load has ended
    says = page.locator(f"#plot-container-{ps.CELLS} .az-wait, .ps-tag[data-tag='wait']")
    playwright.expect(says, "the plot is drawn: nothing may say that it waits").to_have_count(0)
    expect_stays(lambda: says.count() == 0, "a mark that is put late would say that the finished plot waits", page=page, seconds=1)
    let_go()
    expect_stays(lambda: says.count() == 0, "an answer that comes too late must not bring a line back", page=page)
