"""The Load dialog's fourth place, "From a file or a link" (design-091-panel-set-places.md sections 3 and 9).

Upload file and Paste link are the two buttons of the footer, side by side beside Close and always visible. The place appears
only when a file was chosen or a link pasted, with the card of that file. The card of a file that is not stored
anywhere says so and has Save in the slot where a stored set has Download; it has no delete icon. The search does not touch
this place.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json

import pytest

from annzarro.tests.browser.test_load_places import _open, _page, _start, browser, playwright  # noqa: F401  (the fixtures)
from annzarro.tests.core.panel_sets_store import sample_set


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, store = _start(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


def _file(tmp_path, store, name="Brought along"):
    doc = sample_set(name, dataset=store, datasetAbs=store, datasetName="atlas.zarr")
    path = tmp_path / f"{name}.json"
    path.write_text(json.dumps(doc))
    return str(path)


@pytest.mark.parametrize("width", [1400, 992, 576])
def test_upload_file_and_paste_link_share_one_row_with_close_and_stay_while_the_list_scrolls(server, browser, width):
    root, store = server
    page = _page(browser, width=width)
    try:
        _open(page, root, store, dialog=False)
        page.add_style_tag(content=".modal, .modal * { transition: none !important; animation: none !important; }")
        page.click("#btn-load-session")
        page.wait_for_selector("#session-modal.show")
        page.wait_for_function("() => !document.querySelector('#place-server .no-sessions-message')", timeout=30000)
        buttons = ["#toggle-upload-btn", "#paste-link-btn", "#session-cancel-btn"]
        assert page.locator("#toggle-upload-btn").inner_text().strip() == "Upload file"
        assert page.locator("#paste-link-btn").inner_text().strip() == "Paste link"
        assert page.locator("#session-cancel-btn").inner_text().strip() == "Close"
        box = lambda sel: page.locator(sel).bounding_box()          # noqa: E731
        tops = [round(box(b)["y"]) for b in buttons]
        assert len(set(tops)) == 1, tops                            # one row (the old footer stacked the two)
        up, paste, close = (box(b) for b in buttons)
        assert up["x"] + up["width"] <= paste["x"] + 0.5 and paste["x"] + paste["width"] <= close["x"], (up, paste, close)   # side by side, Close on the right
        before = [box(b) for b in buttons]
        page.evaluate("() => { document.getElementById('load-places').scrollTop = 300; }")
        page.wait_for_function("() => document.getElementById('load-places').scrollTop > 0")
        assert [box(b) for b in buttons] == before                  # always visible: the footer does not scroll
        assert all(page.locator(b).is_visible() for b in buttons)
        view = page.viewport_size
        assert all(box(b)["y"] + box(b)["height"] <= view["height"] for b in buttons)
        assert page.locator("#place-file").is_hidden()              # nothing uploaded: no fourth place
    finally:
        page.ctx.close()


def test_the_fourth_place_appears_with_the_file_and_has_no_buttons_of_its_own(server, browser, tmp_path):
    root, store = server
    page = _page(browser)
    try:
        _open(page, root, store)
        assert page.locator("#place-file").is_hidden()
        page.set_input_files("#session-file-upload", _file(tmp_path, store, "Seen"))
        page.locator("#place-file #upload-card .load-actions").wait_for(timeout=30000)
        assert page.locator("#place-file .place-name").text_content() == "From a file or a link"
        assert page.locator("#place-file #toggle-upload-btn, #place-file #paste-link-btn").count() == 0
        page.locator("#place-server .session-card").first.wait_for(state="visible", timeout=30000)     # the lists stay
    finally:
        page.ctx.close()


def test_the_card_of_a_file_says_it_is_not_stored_and_save_keeps_it_on_the_server(server, browser, tmp_path):
    root, store = server
    page = _page(browser)
    try:
        _open(page, root, store)
        page.set_input_files("#session-file-upload", _file(tmp_path, store))
        card = page.locator("#upload-card")
        card.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
        assert card.locator(".upload-card-note").inner_text() == \
            "Not stored yet. Load opens it; Save on this server keeps it for anyone who can open this site."
        slots = card.evaluate("c => [...c.querySelectorAll('.load-slot')].map(s => [s.dataset.slot, s.children.length && [...s.children].map(b => b.className.split(' ').pop())])")
        assert slots == [["2", ["session-load-current", "session-load-choose", "session-load-copy"]], ["3", ["session-add-closed"]],
                         ["4", ["session-save-upload"]], ["5", 0]], slots
        save = card.locator(".session-save-upload")
        assert save.get_attribute("data-tip") == "Save on this server: keep it here, where anyone who can open this site can load it."
        assert save.locator("i.fa-floppy-disk").count() == 1 and card.locator(".session-delete, .session-export").count() == 0
        # the search does not touch this place
        page.fill("#session-search", "zzzz")
        assert page.locator("#place-file").is_visible() and card.is_visible()
        page.fill("#session-search", "")
        before = page.locator("#place-server .session-card").count()
        save.click()
        page.locator(".notification", has_text='Saved "Brought_along" on this server. Anyone who can open this site can load it.').wait_for(timeout=30000)
        page.wait_for_function("n => document.querySelectorAll('#place-server .session-card').length === n + 1", arg=before, timeout=30000)
        assert card.is_visible(), "the card stays: it can still be loaded"
    finally:
        page.ctx.close()
