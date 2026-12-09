"""The Load dialog's fourth place, "From a file or a link" (design-091-panel-set-places.md sections 3 and 9).

Upload file and Paste link are the two buttons of this place, not of the footer, which keeps only Close. The drop area and the
card of the chosen file open in place, under the buttons, and the lists above stay. The card of a file that is not stored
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


def test_the_footer_keeps_only_close_and_the_two_buttons_are_the_fourth_place(server, browser):
    root, store = server
    page = _page(browser)
    try:
        _open(page, root, store)
        footer = page.locator("#session-modal-footer button:visible").all_inner_texts()
        assert [t.strip() for t in footer] == ["Close"], footer
        assert page.evaluate("() => [...document.querySelectorAll('#load-places > section')].map(s => s.dataset.place)") == \
            ["dataset", "server", "browser", "file"]
        place = page.locator("#place-file")
        assert place.locator(".place-name").text_content() == "From a file or a link"
        assert place.locator(".place-audience").text_content() == "Opens here; nothing is stored until you save it"
        assert place.locator("#toggle-upload-btn").inner_text().strip() == "Upload file"
        assert place.locator("#paste-link-btn").inner_text().strip() == "Paste link"
    finally:
        page.ctx.close()


def test_upload_file_opens_the_drop_area_in_place_and_the_lists_stay(server, browser):
    root, store = server
    page = _page(browser)
    try:
        _open(page, root, store)
        assert page.locator("#file-upload-section").is_hidden()
        page.click("#toggle-upload-btn")
        page.locator("#place-file #file-upload-section .file-drop-area").wait_for()
        assert page.locator("#place-server .session-card").first.is_visible()
        assert page.locator("#place-dataset .session-card").first.is_visible()
        assert page.get_attribute("#toggle-upload-btn", "aria-expanded") == "true"
        page.click("#toggle-upload-btn")
        assert page.locator("#file-upload-section").is_hidden() and page.get_attribute("#toggle-upload-btn", "aria-expanded") == "false"
    finally:
        page.ctx.close()


def test_the_card_of_a_file_says_it_is_not_stored_and_save_keeps_it_on_the_server(server, browser, tmp_path):
    root, store = server
    page = _page(browser)
    try:
        _open(page, root, store)
        page.click("#toggle-upload-btn")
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
