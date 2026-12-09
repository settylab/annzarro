"""A panel set name with a markup character is refused in the save dialog, with a message, and nothing is saved.

The server cleans a name to letters, digits, "_", "-" and spaces, so `a<b` would be stored as `ab` without a word.
The dialog says no before it asks the server (utils/panel-set-name.js), for Save on the server and for Download file.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import urllib.parse

import pytest

from annzarro.tests.browser.test_escape_plotly import DATA, browser, server  # noqa: F401  (fixtures)


@pytest.mark.parametrize("destination", ["server", "file"])
@pytest.mark.parametrize("name", ["a<b", "x=1", '"><svg onload=window.__pwned=1>'])
def test_a_name_with_a_markup_character_is_refused(server, browser, destination, name):  # noqa: F811
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    try:
        saves = []
        page.on("request", lambda r: saves.append(r.url) if "/sessions/save" in r.url and r.method == "POST" else None)
        page.goto(f"{server}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}")
        page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
        page.click("#btn-save-session")
        page.locator("#session-name").wait_for(state="visible", timeout=30000)
        page.fill("#session-name", name)
        page.check(f"#save-dest-{destination}")         # Save to: the primary button saves there
        page.click("#btn-confirm-session")
        message = page.locator("#session-name").evaluate("e => e.validationMessage")
        assert "cannot contain" in message and "save again" in message, message
        assert saves == []
        assert page.evaluate("window.__pwned") is None
        # an ordinary name is not refused: the message is gone as the name changes
        page.fill("#session-name", "fine name")
        assert page.locator("#session-name").evaluate("e => e.validationMessage") == ""
    finally:
        page.close()
