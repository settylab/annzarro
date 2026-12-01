"""An autosaved session can be downloaded as a panel set file without being restored (Load Panel Set).

A saved set's card has Restore-like Load buttons and a Download; the autosaved cards ("Last session (autosaved 17:41)",
"Earlier session (...)") had only Restore and a delete. Now each has Download beside Restore: the document the autosave
holds, written in the browser as the Save dialog's Download writes it, with nothing restored, opened or fetched. And the
card's title is wrapped, not cut, so the time that tells the autosaves apart is always visible.

Needs Playwright with Chromium (see test_panel_set_loads_closed.py).
"""
import json
import os
import re

import pytest

from annzarro.tests.browser.test_panel_set_loads_closed import (  # noqa: F401  (the fixtures)
    _build, _choose_file, _page, _wait_dialog_closed, _tile_ids, browser, server, playwright,
)
from annzarro.tests.browser.test_panelset_download import VIEW, _tiles_open  # noqa: E402

CARD = "#session-grid .session-card.last-session"
SHOTS = os.environ.get("AUTOSAVE_DL_SHOTS")


def _autosaved_in_another_page(browser, server):
    """Build a view, autosave it, and open a second page on the same browser storage: the autosave is its last session."""
    ctx, page, seen = _page(browser, server)
    ids = _build(page)
    before = page.evaluate(VIEW)
    saved = page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    assert saved["status"] == "success", saved
    page.close()
    other = ctx.new_page()
    seen2 = {"errors": [], "dialogs": []}
    other.on("pageerror", lambda e: seen2["errors"].append(str(e)))
    other.goto(server)
    other.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
    other.click("#btn-load-session")
    other.locator(CARD).first.wait_for(timeout=30000)
    return ctx, other, ids, before, seen2


def _diff(a, b, path=""):
    """Where two JSON values differ, as paths, for a failure that says what."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [d for k in sorted(set(a) | set(b)) for d in _diff(a.get(k, "<absent>"), b.get(k, "<absent>"), f"{path}.{k}")]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in _diff(x, y, f"{path}[{i}]")]
    if {a, b} == {"<absent>", None} if all(isinstance(v, (str, type(None))) for v in (a, b)) else False:
        return []      # a field that is undefined in the page is not in the file
    return [] if a == b else [f"{path}: {a!r} != {b!r}"]


def test_every_autosave_card_has_a_download_beside_restore(server, browser):
    ctx, page, ids, before, seen = _autosaved_in_another_page(browser, server)
    try:
        card = page.locator(CARD).first
        button = card.get_by_role("button", name="Download")
        assert button.inner_text().strip() == "Download" and button.evaluate("e => e.tagName") == "BUTTON"
        assert button.locator("i.fa-download").count() == 1, "the icon of a saved set's Download"
        assert "btn-outline-secondary" in button.get_attribute("class")
        restore = card.locator(".last-session-restore")
        a, b = button.bounding_box(), restore.bounding_box()
        assert abs((a["y"] + a["height"] / 2) - (b["y"] + b["height"] / 2)) < 4, "beside Restore"
        assert seen["errors"] == []
    finally:
        ctx.close()


def test_download_writes_the_autosave_without_opening_or_fetching_and_the_file_uploads_to_the_same_view(server, browser, tmp_path):
    ctx, page, ids, before, seen = _autosaved_in_another_page(browser, server)
    try:
        requests = []
        page.on("request", lambda r: requests.append(r.url))
        card = page.locator(CARD).first
        with page.expect_download() as info:
            card.get_by_role("button", name="Download").click()
        download = info.value
        assert re.fullmatch(r"Last_session_autosaved_\d\d-\d\d\.json", download.suggested_filename), download.suggested_filename
        path = tmp_path / download.suggested_filename
        download.save_as(path)
        # nothing was restored, opened or fetched: the dialog stays, no tile, no request
        assert _tile_ids(page) == [] and page.locator("#session-modal").is_visible()
        assert requests == [], requests
        doc = json.loads(path.read_text())
        assert doc["name"] == download.suggested_filename[:-5] and "isAutosave" not in doc and "page" not in doc
        assert doc["view"] and sorted(doc["panelConfigs"]) == sorted(ids)
        assert seen["errors"] == []
        # the file loads to the identical view in a fresh page
        ctx2, page2, seen2 = _page(browser, server)
        try:
            card2 = _choose_file(page2, path)
            card2.locator(".session-load").click()
            _tiles_open(page2, ids)
            _wait_dialog_closed(page2)
            after = page2.evaluate(VIEW)
            # the view the file holds (the plot's automatic point size settles after the first draw, so `before` may differ by it)
            held = doc["view"]
            if held.get("store"):
                held["store"].pop("fp", None)
            assert _diff(held, after) == []
            assert seen2["errors"] == [] and seen2["dialogs"] == []
        finally:
            ctx2.close()
    finally:
        ctx.close()


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [1400, 420])
def test_the_title_shows_its_time_whole_and_the_card_fits(server, browser, width, theme):
    ctx, page, ids, before, seen = _autosaved_in_another_page(browser, server)
    try:
        page.set_viewport_size({"width": width, "height": 900})
        page.evaluate("(t) => { document.documentElement.setAttribute('data-theme', t); document.documentElement.setAttribute('data-bs-theme', t); }", theme)
        card = page.locator(CARD).first
        label = card.locator(".last-session__title > span")
        text = label.inner_text()
        assert re.search(r"autosaved \d\d:\d\d\)$", text), text
        whole = label.evaluate("e => ({ clipped: e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1, "
                               "ellipsis: getComputedStyle(e).textOverflow === 'ellipsis' })")
        assert whole == {"clipped": False, "ellipsis": False}, whole
        buttons, outer = card.locator(".last-session__actions").bounding_box(), card.bounding_box()
        assert buttons["x"] >= outer["x"] and buttons["x"] + buttons["width"] <= outer["x"] + outer["width"] + 1
        if SHOTS:
            card.screenshot(path=os.path.join(SHOTS, f"autosave-card-{width}-{theme}.png"))
    finally:
        ctx.close()
