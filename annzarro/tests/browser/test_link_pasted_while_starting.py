"""A second link put in the address bar while the page still opens the first is opened, not written over.

Only the fragment differs, so the browser loads nothing itself: the page has to watch the address from its start.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing
Playwright is an error.
"""
import os

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    import pytest
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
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
