"""A second link put in the address bar while the page still opens the first is opened, not written over.

Only the fragment differs, so the browser loads nothing itself: the page has to watch the address from its start.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing
Playwright is an error.
"""
import base64
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_panel_set_loads_closed import _on  # noqa: E402
from annzarro.tests.browser.test_restore_closed_panels import CT, X, Y, _view  # noqa: E402
from annzarro.tests.browser.test_view_of_a_dataset_that_fails import A, TA, _link, page, server  # noqa: E402,F401

SECOND = "cell-table-960"


def test_a_second_link_during_the_start(page, server):
    page.stores.how[A] = "hold"      # the start is held where it reads the first link's dataset
    with page.expect_request(lambda r: "dataset_structure" in r.url):
        page.goto(_link(server, A, TA), wait_until="commit")
    page.goto(_link(server, A, SECOND), wait_until="commit")
    page.stores.how.clear()
    for route in page.stores.waiting:
        try:
            route.continue_()
        except playwright.Error:
            pass      # the reload ended it
    page.wait_for_selector(f".tile[data-tile-id='{SECOND}'] table", timeout=30000)
    until(page, "() => location.hash.startsWith('#view=')")
    assert page.locator(f".tile[data-tile-id='{TA}']").count() == 0


def _plot_link(server):
    cfg = {"cell-plot-A": {"id": "cell-plot-A", "x": X, "y": Y, "z": None, "color": CT}}
    enc = base64.urlsafe_b64encode(json.dumps(_view(["cell-plot-A"], cfg)).encode()).decode().rstrip("=")
    return _on(server, A).split("#")[0] + "#view=" + enc


TITLE = ".tile[data-tile-id='cell-plot-A'] .tile-title"
# a change, and in the same turn (before the address follows it) the address shown is opened again
AGAIN = """([title, how]) => setTimeout(() => {      // after this call has returned: the reload would cut it off
    window.__before = true;
    const url = location.href, input = document.querySelector(title);
    input.value = 'Renamed'; input.dispatchEvent(new Event('change', {bubbles: true}));
    if (how === 'click') { const a = Object.assign(document.createElement('a'), {href: url}); document.body.appendChild(a); a.click(); }
    else location.href = url;
}, 0)"""


@pytest.mark.parametrize("how", ["click", "href"])
@pytest.mark.parametrize("when", ["after_the_start", "while_the_page_opens"])
def test_the_link_shown_opened_again_after_a_change(page, server, when, how):
    held, hold = [], [when == "while_the_page_opens"]
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route) if hold[0] else route.continue_())
    page.goto(_plot_link(server), wait_until="commit")
    page.wait_for_selector(TITLE)
    title = page.input_value(TITLE)
    if when == "after_the_start":
        until(page, "() => location.hash.startsWith('#view=z1.')")
        until(page, "() => (window.sessionManager.restoreMarker()?.hold || 0) === 0")
    else:
        until(page, "() => !!window.sessionManager")
        assert held and "#view=z1." not in page.url, "the case: the start still reads, and has not written the address"
    hold[0] = False
    page.evaluate(AGAIN, [TITLE, how])
    for route in held:
        try:
            route.continue_()
        except playwright.Error:
            pass      # the reload ended it
    page.wait_for_function("() => !window.__before")      # across the reload
    page.wait_for_selector(TITLE)
    until(page, "([s, t]) => document.querySelector(s)?.value === t", [TITLE, title])
    until(page, "() => location.hash.startsWith('#view=z1.')")
    assert page.input_value(TITLE) == title
