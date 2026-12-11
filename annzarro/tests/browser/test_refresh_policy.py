"""``dataset.refresh``: the header's Refresh dataset button is hidden, never greyed, when auth/me says ``can_refresh: false``.

auth/me is route-mocked (the server side is tests/server/test_refresh_policy.py); the page runs against a real server.
A forced ``el.click()`` (what the desktop menu and Ctrl+R do on a hidden button) sends no POST data/refresh. A reply without
the field, ``true``, and auth/me failing all show the button.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json
import os

import pytest

from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.browser.test_refresh_reads_disk import PID, _link, served  # noqa: F401  (fixture)

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

ME = {"auth_enabled": False, "username": None, "is_admin": False, "exposed": False, "may_open_any_path": False}


def _open(browser, root, store, me=None, status=200):
    page = browser.new_page(viewport={"width": 1400, "height": 1000})
    posts = []
    page.on("request", lambda r: posts.append(r.url) if r.method == "POST" and "/api/v1/data/refresh" in r.url else None)
    if me is not None:
        page.route("**/api/v1/auth/me", lambda r: r.fulfill(status=status, content_type="application/json", body=json.dumps(me)))
    with page.expect_response(lambda r: r.url.endswith("/api/v1/auth/me")):
        page.goto(_link(root, store))
    page.wait_for_selector(f'.tile[data-tile-id="{PID}"] .js-plotly-plot', timeout=30000)
    return page, posts


def test_can_refresh_false_hides_the_button_and_a_forced_click_sends_nothing(served):  # noqa: F811
    root, store = served
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, posts = _open(browser, root, store, {**ME, "can_refresh": False})
            page.wait_for_function("() => document.getElementById('refresh-dataset').hidden")
            assert not page.locator("#refresh-dataset").is_visible()
            page.evaluate("document.getElementById('refresh-dataset').click()")
            expect_stays(lambda: posts == [], "a click on a hidden button sends no request: nothing to wait for", page=page, seconds=1.5)
        finally:
            browser.close()


@pytest.mark.parametrize("me", [ME, {**ME, "can_refresh": True}])
def test_a_reply_without_the_field_or_true_shows_the_button(served, me):  # noqa: F811
    root, store = served
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, _ = _open(browser, root, store, me)
            page.wait_for_selector("#refresh-dataset", state="visible", timeout=15000)
        finally:
            browser.close()


def test_auth_me_failing_shows_the_button(served):  # noqa: F811
    root, store = served
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, _ = _open(browser, root, store, {"error": "boom"}, status=500)
            page.wait_for_selector("#refresh-dataset", state="visible", timeout=15000)
        finally:
            browser.close()
