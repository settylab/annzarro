"""Downloading panel sets from the dialogs.

The Save panel set dialog has a Download button beside Save: the current view
as a panel set file, built in the browser, with nothing written on the server.
Uploading that file restores the same view. In the Load panel set dialog each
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


# The view is only worth comparing once it has stopped moving: a plot's automatic point size follows the points per plot
# area, so it changes with every layout change (the table's rows arriving, a split settling). Settled = the plots' point
# sizes, the tiles' boxes and the plots' drawn sizes are the same for STABLE_FRAMES animation frames in a row.
STABLE_FRAMES = 12
SETTLED = """(n) => new Promise((resolve) => {
    const read = () => JSON.stringify([
        [...document.querySelectorAll('.tile[data-tile-id]')].map((t) => { const r = t.getBoundingClientRect();
            return [t.dataset.tileId, Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; }),
        window.PanelManager.getActivePanels().map((p) => { const c = p.getConfig(); return [p.getId(), c && c.pointSize, c && c.pointOpacity]; }),
        [...document.querySelectorAll('.tile .js-plotly-plot')].map((g) => g._fullLayout ? [g._fullLayout.width, g._fullLayout.height] : null)]);
    let last = read(); let same = 0;
    const step = () => { const now = read(); same = now === last ? same + 1 : 0; last = now; same >= n ? resolve(true) : requestAnimationFrame(step); };
    requestAnimationFrame(step);
})"""


def _settled(page):
    """Wait, with no fixed delay, until the view has stopped changing (see SETTLED)."""
    page.evaluate(SETTLED, STABLE_FRAMES)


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
        _settled(page)
        before = page.evaluate(VIEW)
        saves = []
        page.on("request", lambda r: saves.append(r.url) if "/sessions/save" in r.url and r.method == "POST" else None)

        page.click("#btn-save-session")
        page.locator("#save-dest-file").wait_for(state="visible", timeout=30000)
        page.check("#save-dest-file")           # Save to > A file on this computer: the primary button is Download file
        assert page.inner_text("#btn-confirm-session") == "Download file"
        # a name is required, as for Save
        page.click("#btn-confirm-session")
        assert page.locator("#session-name").evaluate("e => e.validationMessage") == "Enter a panel set name"
        page.fill("#session-name", "Off Server")
        with page.expect_download() as info:
            page.click("#btn-confirm-session")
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
            _settled(page2)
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
        assert button.get_attribute("data-tip") == "Download: a personal copy as a file."     # an icon: its tooltip and name say it
        assert button.evaluate("e => e.tagName") == "BUTTON"      # reachable by keyboard
        with page.expect_download() as info:
            button.click()
        download = info.value
        assert download.suggested_filename == "kept-set.json"
        path = tmp_path / "kept-set.json"
        download.save_as(path)
        stored, got = json.loads((DATA["sets"] / "kept-set.json").read_text()), json.loads(path.read_text())
        # what a file that is handed on leaves out, by name; `del` asks that each was in the stored set
        del stored["datasetAbs"], stored["view"]["store"]["abs"], stored["view"]["store"]["fp"]["fields"]
        assert got["view"]["store"].pop("outside") is False and "outside" not in stored["view"]["store"]
        assert got == stored
        assert seen["errors"] == [] and seen["dialogs"] == []
    finally:
        ctx.close()


@pytest.mark.parametrize("width", [1400, 420])
def test_the_download_icon_is_visible_and_fits_the_card(server, browser, width):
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
        assert button.is_visible() and button.locator("i.fa-download").count() == 1
        box, outer = button.bounding_box(), card.bounding_box()
        assert box["x"] >= outer["x"] and box["x"] + box["width"] <= outer["x"] + outer["width"]
        assert box["y"] + box["height"] <= outer["y"] + outer["height"]
    finally:
        ctx.close()
