"""A link opened in the tab while the page still draws reloads it on purpose: that is no tab that ended while it drew, and the link opens.

The restore marker of a draw that ran out of memory stays: the same link is then held back, another one opens. Both ways a link arrives in
the page are covered: the Navigation API and, without it, hashchange.
"""
import os

import pytest

from annzarro.tests.browser import rapid_helpers as R
from annzarro.tests.browser.loading_helpers import make_link, start_server

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

A, B = "cell-plot-A", "cell-plot-B"
FIRST = "fixture_small.zarr"
MARKER = "() => !!localStorage.getItem('annzarro_restoring')"
DRAWN = "(id) => !!document.querySelector(`.tile[data-tile-id=\"${id}\"] .js-plotly-plot`)"
OUT_OF_MEMORY = """async () => { (await import('/static/js/utils/memory-guard-ui.js')).noteOutOfMemory('cell-plot-A'); }"""
NO_NAVIGATION_API = "Object.defineProperty(window, 'navigation', {value: undefined});"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare)
    yield root, data
    proc.terminate()
    proc.wait(10)


WAYS = ["navigation_api", "hashchange"]


@pytest.fixture
def page_on(server, request):
    root, data = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={"width": 1600, "height": 1000})
            context.add_init_script("try { localStorage.setItem('annzarro.linkConfirm', 'off'); } catch (e) {}")
            if request.param == "hashchange":
                context.add_init_script(NO_NAVIGATION_API)
            page = context.new_page()
            page.set_default_timeout(30000)
            yield page, make_link(root, data / FIRST, ids=(A,)), make_link(root, data / FIRST, ids=(B,))
        finally:
            browser.close()


def _open_in_tab(page, url):
    """The address takes `url` while the page stands, as a link clicked in it or a pasted address."""
    page.evaluate("(u) => { window.beforeTheLink = true; setTimeout(() => { location.href = u; }, 0); }", url)


def _new_page(page):
    page.wait_for_function("() => !window.beforeTheLink && window.annzarro && window.annzarro.ready")
    page.evaluate("async () => { await window.annzarro.ready; }")


# without the Navigation API the very address shown, opened again, fires no hashchange: the page is not told of it at all
@pytest.mark.parametrize("page_on,which", [("navigation_api", "another_link"), ("navigation_api", "the_same_link"),
                                           ("hashchange", "another_link")], indirect=["page_on"])
def test_a_link_opened_while_the_page_draws_opens(page_on, which):
    page, first, other = page_on
    holder = R.Holder(page, series_only=True)
    holder.hold()
    page.goto(first)
    page.wait_for_function(MARKER)      # the draw is under way: its marker stands
    holder.settle(1)
    if which == "the_same_link":
        # the address shown, after a change it does not name yet
        page.evaluate("() => { window.beforeTheLink = true; const u = location.href; setTimeout(() => {"
                      " const i = document.querySelector('.tile[data-tile-id=\"cell-plot-A\"] .tile-title'); i.value = 'Renamed';"
                      " i.dispatchEvent(new Event('change', {bubbles: true})); location.href = u; }, 0); }")
    else:
        _open_in_tab(page, other)
    page.wait_for_function("() => !window.beforeTheLink")      # the page that drew is gone: its held replies go to nothing
    holder.passing, held = True, holder.pending
    for route, response, _ in held:
        try:
            route.fulfill(response=response)
        except playwright.Error:
            pass
    _new_page(page)
    page.wait_for_function(DRAWN, arg=A if which == "the_same_link" else B)


@pytest.mark.parametrize("page_on", WAYS, indirect=True)
def test_after_a_draw_ran_out_of_memory_another_link_opens_and_the_same_one_waits(page_on):
    page, first, other = page_on
    page.goto(first)
    page.wait_for_function(DRAWN, arg=A)
    page.wait_for_function("() => !localStorage.getItem('annzarro_restoring') && location.hash.startsWith('#view=z1.')")
    page.evaluate(OUT_OF_MEMORY)
    page.wait_for_function("() => (window.sessionManager.restoreMarker()?.failed || []).length === 1")
    shown = page.evaluate("() => location.href")
    _open_in_tab(page, other)
    _new_page(page)
    page.wait_for_function(DRAWN, arg=B)

    # back to the first view, and out of memory again: the same link is not drawn by itself
    page.wait_for_function("() => !localStorage.getItem('annzarro_restoring') && location.hash.startsWith('#view=z1.')")
    page.evaluate(OUT_OF_MEMORY)
    page.wait_for_function("() => (window.sessionManager.restoreMarker()?.failed || []).length === 1")
    shown = page.evaluate("() => location.href")
    page.evaluate("() => { window.beforeTheLink = true; }")
    page.reload()
    _new_page(page)
    assert page.evaluate("() => window.annzarro.getDataset().status") != "open", shown
