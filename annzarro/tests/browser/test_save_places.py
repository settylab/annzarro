"""Save Panel Set > "Save to" (design-091-panel-set-places.md section 4).

One radio group chooses where the set goes (this server or computer, this dataset, a file on this computer), each with the
sentence that says who can load it there; the primary button is named after the choice and Enter presses it; one chip row follows
the choice; "In this dataset" is shown disabled with the reason where it cannot be used; the dialog remembers nothing between
openings; the notice after a save names place and audience once.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os
import stat
import urllib.parse

import pytest

from annzarro.tests.browser.test_load_places import (  # noqa: F401  (the fixtures and helpers)
    _login, _open, _page, _start, browser, login, playwright,
)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, store = _start(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def read_only(tmp_path_factory):
    root, proc, store = _start(tmp_path_factory)
    os.chmod(store, stat.S_IRUSR | stat.S_IXUSR)
    yield root, store
    os.chmod(store, stat.S_IRWXU)
    proc.terminate()
    proc.wait(10)


def _build_panel(page):
    """One cell plot, so there is something to save."""
    page.locator(".tile-selector .panel-type-option[data-type='cell-plot']").first.click()
    page.wait_for_selector(".tile-container .js-plotly-plot", timeout=30000)


def _save_dialog(page):
    page.click("#btn-save-session")
    page.wait_for_selector("#session-name", state="visible")


def _rows(page):
    return page.evaluate("""() => [...document.querySelectorAll('#save-destinations .save-dest')].filter(r => !r.hidden).map(r => ({
        key: r.dataset.dest, label: r.querySelector('.save-dest-label').textContent, sentence: r.querySelector('.save-dest-sentence').textContent,
        disabled: r.querySelector('input').disabled, checked: r.querySelector('input').checked}))""")


def _wait_dataset_row(page):
    page.wait_for_function("() => !document.querySelector('#save-destinations [data-dest=\"dataset\"]').hidden", timeout=30000)


def test_the_group_names_each_place_with_who_sees_it_and_the_button_follows_the_choice(server, browser):
    root, store = server
    page = _page(browser)
    try:
        _open(page, root, store, dialog=False)
        _build_panel(page)
        _save_dialog(page)
        _wait_dataset_row(page)
        assert _rows(page) == [
            {"key": "server", "label": "On this server", "sentence": "Anyone who can open this site can load, change or delete it.",
             "disabled": False, "checked": True},
            {"key": "dataset", "label": "In this dataset",
             "sentence": "Everyone who opens atlas.zarr sees it, here and wherever the file goes. This writes into the dataset file.",
             "disabled": False, "checked": False},
            {"key": "file", "label": "A file on this computer",
             "sentence": "A personal copy in your Downloads folder. Nobody else sees it unless you send it.",
             "disabled": False, "checked": False}]
        assert page.inner_text("#btn-confirm-session") == "Save on this server"
        page.check("#save-dest-dataset")
        assert page.inner_text("#btn-confirm-session") == "Save in dataset"
        page.check("#save-dest-file")
        assert page.inner_text("#btn-confirm-session") == "Download file"
        assert page.inner_text("#save-autosave-line") == "Your current view is also kept automatically in this browser (Last session)."
        # the dialog remembers nothing: it opens on the server place again
        page.click("#session-cancel-btn")
        page.wait_for_selector("#session-modal", state="hidden")
        _save_dialog(page)
        assert page.is_checked("#save-dest-server") and page.inner_text("#btn-confirm-session") == "Save on this server"
    finally:
        page.ctx.close()


def test_one_chip_row_follows_the_choice(server, browser):
    root, store = server
    page = _page(browser)
    try:
        _open(page, root, store, dialog=False)
        _build_panel(page)
        _save_dialog(page)
        _wait_dataset_row(page)
        page.wait_for_function("() => document.querySelectorAll('#session-suggestions .session-suggestion').length >= 2")
        assert page.locator("#server-chips-heading").text_content() == "On this server:"
        assert page.locator("#session-suggestions .session-suggestion").all_inner_texts() == ["alpha", "beta"]
        assert page.locator("#dataset-existing-sessions").is_hidden()
        page.check("#save-dest-dataset")
        page.wait_for_function("() => !document.getElementById('dataset-existing-sessions').hidden")
        assert page.locator("#existing-sessions").is_hidden()
        assert "In this dataset:" in page.locator("#dataset-existing-sessions").inner_text()
        page.check("#save-dest-file")
        assert page.locator("#existing-sessions").is_hidden() and page.locator("#dataset-existing-sessions").is_hidden()
        page.check("#save-dest-server")
        page.locator("#session-suggestions .session-suggestion", has_text="beta").click()
        assert page.input_value("#session-name") == "beta"
    finally:
        page.ctx.close()


def test_enter_presses_the_primary_button_and_the_notice_names_place_and_audience(server, browser):
    root, store = server
    page = _page(browser)
    try:
        _open(page, root, store, dialog=False)
        _build_panel(page)
        _save_dialog(page)
        page.fill("#session-name", "enterset")
        page.press("#session-name", "Enter")
        page.locator(".notification", has_text='Saved "enterset" on this server. Anyone who can open this site can load it.').wait_for(timeout=30000)
        page.wait_for_selector("#session-modal", state="hidden")
        assert page.evaluate("n => fetch(`/api/v1/sessions/load?name=${n}`).then(r => r.ok)", "enterset")
    finally:
        page.ctx.close()


def test_a_file_is_downloaded_and_a_dataset_save_says_who_sees_it(server, browser):
    root, store = server
    page = _page(browser)
    try:
        _open(page, root, store, dialog=False)
        _build_panel(page)
        _save_dialog(page)
        page.check("#save-dest-file")
        page.fill("#session-name", "to file")
        with page.expect_download() as info:
            page.press("#session-name", "Enter")
        assert info.value.suggested_filename == "to_file.json"
        page.locator(".notification", has_text='Downloaded "to_file.json". It is a personal copy.').wait_for(timeout=30000)
        page.wait_for_selector("#session-modal", state="hidden")
        _save_dialog(page)
        _wait_dataset_row(page)
        page.check("#save-dest-dataset")
        page.fill("#session-name", "in the file")
        page.press("#session-name", "Enter")
        page.locator("#dataset-save-ask .dataset-save-go").click()
        page.locator(".notification", has_text='Saved "in the file" in atlas.zarr. Everyone who opens the dataset sees it.').wait_for(timeout=30000)
    finally:
        page.ctx.close()


def test_the_desktop_app_says_this_computer_and_only_you(server, browser):
    root, store = server
    page = _page(browser, desktop=True)
    try:
        _open(page, root, store, dialog=False)
        _build_panel(page)
        _save_dialog(page)
        rows = {r["key"]: r for r in _rows(page)}
        assert (rows["server"]["label"], rows["server"]["sentence"]) == ("On this computer", "Kept on this computer. Only you see it.")
        assert page.inner_text("#btn-confirm-session") == "Save on this computer"
        assert page.locator("#server-chips-heading").text_content() == "On this computer:"
        page.fill("#session-name", "deskset")
        page.click("#btn-confirm-session")
        page.locator(".notification", has_text='Saved "deskset" on this computer. Only you see it.').wait_for(timeout=30000)
    finally:
        page.ctx.close()


def test_with_login_the_server_sentence_is_for_all_users_and_the_dataset_row_says_it_is_off(login, browser):
    root, store = login
    page = _login(browser, root, "alice")
    try:
        _open(page, root, store, dialog=False)
        _build_panel(page)
        _save_dialog(page)
        _wait_dataset_row(page)
        rows = {r["key"]: r for r in _rows(page)}
        assert rows["server"]["sentence"] == "All users of this site can load it. Only you or an admin can change it."
        assert rows["dataset"]["disabled"] and rows["dataset"]["sentence"] == "Saving into datasets is turned off on this server."
        assert page.inner_text("#btn-confirm-session") == "Save on this server"
    finally:
        page.ctx.close()


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs a store the account cannot write")
def test_a_store_that_cannot_be_written_shows_its_reason(read_only, browser):
    root, store = read_only
    page = _page(browser)
    try:
        _open(page, root, store, dialog=False)
        _build_panel(page)
        _save_dialog(page)
        _wait_dataset_row(page)
        rows = {r["key"]: r for r in _rows(page)}
        assert rows["dataset"]["disabled"] and rows["dataset"]["sentence"].startswith("This dataset is read-only for AnnZarro"), rows["dataset"]
    finally:
        page.ctx.close()
