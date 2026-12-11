"""The smoke test of the whole app: a plain page load, on the web and with the desktop flag, runs every module with no error.

A module that imports a name another no longer exports fails the page with "does not provide an export named ..." before anything is drawn;
only a load of the page shows that, so every other browser test would time out on it. This one says it at once, with the error.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_load_places import _page, browser, plain  # noqa: F401


@pytest.mark.parametrize("desktop", [False, True])
def test_the_page_loads_with_no_module_or_script_error(plain, browser, desktop):
    root, store = plain
    page = _page(browser, desktop=desktop)
    try:
        page.goto(f"{root}/")
        page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
        assert page.errors == [], page.errors
        assert page.evaluate("() => document.documentElement.hasAttribute('data-desktop')") is desktop
        place = page.locator("#place-server .place-name").first.text_content()
        assert place == ("On this computer" if desktop else "On this server")
    finally:
        page.ctx.close()
