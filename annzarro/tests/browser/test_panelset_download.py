"""Downloading panel sets from the dialogs.

The Save Panel Set dialog has a Download button beside Save: the current view
as a panel set file, built in the browser, with nothing written on the server.
Uploading that file restores the same view. In the Load Panel Set dialog each
saved set has a Download icon that returns the stored document.

Needs Playwright with Chromium (see test_panel_set_loads_closed.py).
"""
import json

import pytest

from annzarro.tests.browser.test_panel_set_loads_closed import (  # noqa: F401  (the fixtures)
    BTN, _build, _choose_file, _page, _open_dialog, _card, _wait_dialog_closed, DATA, browser, server, playwright,
)

# The store's fingerprint is read in the background and fills in as it settles; the rest is the view
VIEW = """() => { const v = window.sessionManager.captureView();
    if (v.store) delete v.store.fp; return v; }"""


def _tiles_open(page, ids):
    page.wait_for_function(
        "ids => ids.every(i => document.querySelector(`.tile-container .tile[data-tile-id='${i}']`))",
        arg=ids, timeout=30000)
    for i in ids:
        drawn = ".js-plotly-plot" if "plot" in i else "table"
        page.wait_for_selector(f".tile[data-tile-id='{i}'] {drawn}", timeout=30000)


def test_download_in_the_save_dialog_writes_a_file_that_uploads_to_the_same_view(server, browser, tmp_path):
    ctx, page, seen = _page(browser, server)
    try:
        ids = _build(page)
        before = page.evaluate(VIEW)
        saves = []
        page.on("request", lambda r: saves.append(r.url) if "/sessions/save" in r.url and r.method == "POST" else None)

        page.click("#btn-save-session")
        page.locator("#btn-download-session").wait_for(state="visible", timeout=30000)
        # a name is required, as for Save
        page.click("#btn-download-session")
        assert page.locator("#session-name").evaluate("e => e.validationMessage") == "Enter a panel set name"
        page.fill("#session-name", "Off Server")
        with page.expect_download() as info:
            page.click("#btn-download-session")
        download = info.value
        assert download.suggested_filename == "Off_Server.json"
        path = tmp_path / download.suggested_filename
        download.save_as(path)
        _wait_dialog_closed(page)
        doc = json.loads(path.read_text())
        assert doc["name"] == "Off_Server" and doc["view"] and sorted(doc["panelConfigs"]) == sorted(ids)
        assert saves == []
        assert not (DATA["sets"] / "Off_Server.json").exists()

        # the file loads to the identical view in a fresh page
        ctx2, page2, seen2 = _page(browser, server)
        try:
            card = _choose_file(page2, path)
            card.locator(BTN["full"]).click()
            _tiles_open(page2, ids)
            _wait_dialog_closed(page2)
            assert page2.evaluate(VIEW) == before
            assert seen2["errors"] == []
        finally:
            ctx2.close()
        assert seen["errors"] == [] and seen["dialogs"] == []
    finally:
        ctx.close()


def test_each_saved_set_has_a_download_that_returns_the_stored_document(server, browser, tmp_path):
    ctx, page, seen = _page(browser, server)
    try:
        _build(page)
        page.click("#btn-save-session")
        page.fill("#session-name", "kept-set")
        page.click("#btn-confirm-session")
        _wait_dialog_closed(page)
        _open_dialog(page)
        card = _card(page, "kept-set")
        button = card.get_by_role("button", name="Download")
        assert button.inner_text().strip() == "Download"
        assert button.get_attribute("title") == "Download this panel set as a file"
        assert button.evaluate("e => e.tagName") == "BUTTON"      # reachable by keyboard
        with page.expect_download() as info:
            button.click()
        download = info.value
        assert download.suggested_filename == "kept-set.json"
        path = tmp_path / "kept-set.json"
        download.save_as(path)
        assert json.loads(path.read_text()) == json.loads((DATA["sets"] / "kept-set.json").read_text())
        assert seen["errors"] == [] and seen["dialogs"] == []
    finally:
        ctx.close()


@pytest.mark.parametrize("width", [1400, 420])
def test_the_download_button_is_visible_text_and_fits_the_card(server, browser, width):
    ctx = browser.new_context(viewport={"width": width, "height": 900})
    page = ctx.new_page()
    try:
        page.goto(server)
        page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
        _build(page)
        page.click("#btn-save-session")
        page.fill("#session-name", f"fit-{width}")
        page.click("#btn-confirm-session")
        _wait_dialog_closed(page)
        _open_dialog(page)
        card = _card(page, f"fit-{width}")
        button = card.get_by_role("button", name="Download")
        assert button.is_visible() and button.inner_text().strip() == "Download"
        box, outer = button.bounding_box(), card.bounding_box()
        assert box["x"] >= outer["x"] and box["x"] + box["width"] <= outer["x"] + outer["width"]
        assert box["y"] + box["height"] <= outer["y"] + outer["height"]
    finally:
        ctx.close()
