"""A save of the user's whose answer does not come is told (static/js/save-on-server.js, save-in-dataset.js, utils/late-answer.js): the button
says "Saving…" from the press on and takes no second one, after a while the page says that there is no answer and what is known,
and what comes of it later is told, in the dialog or, once that is closed, by a notice.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

import pytest

from annzarro.tests.browser.test_save_in_dataset import _dialog, _open, browser, page, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.core.panel_sets_store import sample_set

SAVE, LIST, INTO, COPIES = "**/sessions/save", "**/sessions/list*", "**/dataset/panel-sets/save*", "**/sessions/import"
BUTTON, NOTE, ASK, NOTICE = "#btn-confirm-session", "#session-save-note", "#dataset-save-ask", "#notification-container .notification"
UNKNOWN = "AnnZarro has not answered, so it is not known whether {}."
GONE = "() => getComputedStyle(document.getElementById('session-modal')).display === 'none'"
NOT_YET = "AnnZarro has not answered, so nothing is saved yet."


@pytest.fixture
def opened(server, page):  # noqa: F811
    _open(page, *server)
    yield page
    page.unroute_all(behavior="ignoreErrors")
    assert page.seen["errors"] == []


def _held(page, where):  # noqa: F811
    """The requests to `where` wait here until the test lets them go."""
    held = []
    page.route(where, lambda route: held.append(route))
    return held


def _says(page, where, words):  # noqa: F811
    page.wait_for_function("([css, words]) => [...document.querySelectorAll(css)].some((e) => e.offsetParent && e.textContent.includes(words))", arg=[where, words], timeout=15000)


def _named(page, name):  # noqa: F811
    _dialog(page)
    page.fill("#session-name", name)


def _closed(page):  # noqa: F811
    page.click("#session-cancel-btn")
    page.wait_for_function(GONE)


def _refuse(route):
    route.fulfill(status=507, content_type="application/json", body=json.dumps({"error": "There is no space left."}))


def test_the_button_says_saving_takes_no_second_press_and_then_that_it_is_not_known(opened):
    held = _held(opened, SAVE)
    _named(opened, "waits")
    opened.click(BUTTON)
    _says(opened, BUTTON, "Saving…")
    opened.focus("#session-name")
    opened.keyboard.press("Enter")
    opened.locator(BUTTON).dispatch_event("click")
    _says(opened, NOTE, UNKNOWN.format("this panel set is saved"))
    _wait(opened, lambda: held, "the save is sent")
    expect_stays(lambda: len(held) == 1, "one press, one save", page=opened, seconds=0.5)
    assert opened.inner_text(BUTTON) == "Saving…"
    held[0].continue_()
    opened.wait_for_function(GONE)
    _says(opened, NOTICE, "Panel set saved")


def test_a_refusal_after_the_wait_stands_in_the_sentences_place_and_save_can_be_pressed_again(opened):
    held = _held(opened, SAVE)
    _named(opened, "refused late")
    opened.click(BUTTON)
    _says(opened, NOTE, UNKNOWN.format("this panel set is saved"))
    _wait(opened, lambda: held, "the save is sent")
    _refuse(held[0])
    _says(opened, NOTE, "There is no space left.")
    assert "not known" not in opened.inner_text(NOTE) and opened.inner_text(BUTTON) == "Save on this server"
    opened.click(BUTTON)
    opened.wait_for_function("() => document.getElementById('btn-confirm-session').textContent === 'Saving…'")


def test_the_dialog_opens_without_the_list_and_says_that_nothing_is_saved_yet(opened):
    listed, sent = _held(opened, LIST), _held(opened, SAVE)
    _named(opened, "no list")
    opened.click(BUTTON)
    _says(opened, NOTE, NOT_YET)
    assert sent == []
    for route in listed:
        route.continue_()
    _says(opened, NOTE, UNKNOWN.format("this panel set is saved"))
    _wait(opened, lambda: sent, "the save is sent")          # they come together, and the test hears of the request a moment later
    expect_stays(lambda: len(sent) == 1, "one press, one save", page=opened, seconds=0.5)


HOLD_THE_SET = """() => { const manager = window.sessionManager, make = manager.buildPanelSet;
    manager.buildPanelSet = async (name) => { await new Promise((go) => { window.__make = go; }); return make(name); }; }"""
CLOSED = '"{}": the dialog was closed before it was sent.'
LOOK = " The list of saved panel sets shows it."


@pytest.mark.parametrize("waits", ["for the list", "for the store"])
def test_closed_before_anything_was_sent_nothing_is_saved_and_that_is_told(opened, waits):
    listed, sent = [], _held(opened, SAVE)
    if waits == "for the list":
        listed = _held(opened, LIST)
    else:
        opened.evaluate(HOLD_THE_SET)
    name = "never_" + waits.split()[-1]      # its own: were one saved after all, the other would find its name taken
    _named(opened, name)
    opened.click(BUTTON)
    _says(opened, BUTTON, "Saving…")
    if waits == "for the store":
        opened.wait_for_function("() => !!window.__make")
    _closed(opened)
    _says(opened, NOTICE, CLOSED.format(name))
    for route in listed:
        route.continue_()
    opened.evaluate("() => { if (window.__make) window.__make(); }")
    expect_stays(lambda: sent == [], "a closed dialog sends nothing any more", page=opened, seconds=1)


def test_closed_at_once_one_notice_stands_alone_while_the_list_is_still_awaited(opened):
    listed = _held(opened, LIST)
    _named(opened, "never")
    opened.click(BUTTON)
    _wait(opened, lambda: listed, "the list is asked for")
    _closed(opened)
    _says(opened, NOTICE, CLOSED.format("never"))
    expect_stays(lambda: "not known" not in opened.locator("#notification-container").text_content(), "nothing was sent: past 2 s no word says that it may be saved", page=opened, seconds=3)


def test_at_another_place_nothing_is_said_of_a_save_that_was_not_sent(opened):
    listed = _held(opened, LIST)
    _named(opened, "free")
    opened.click(BUTTON)
    _wait(opened, lambda: listed, "the list is asked for")
    opened.check("#save-dest-file")
    expect_stays(lambda: "nothing is saved yet" not in opened.locator("#session-modal").text_content() and opened.locator(NOTICE).count() == 0,
                 "the word of one place never stands at another", page=opened, seconds=3)


@pytest.mark.parametrize("where", [SAVE, INTO], ids=["server", "dataset"])
@pytest.mark.parametrize("closed", [False, True], ids=["open", "closed"])
def test_a_connection_that_ends_without_a_word_leaves_it_not_known(opened, where, closed):
    held = _held(opened, where)
    if where == SAVE:
        _named(opened, "cut")
        opened.click(BUTTON)
    else:
        _asked_in_dataset(opened, "cut")
    _wait(opened, lambda: held, "the save is sent")
    if closed:
        _closed(opened)
    held[0].abort()
    note = NOTE if where == SAVE else ASK
    _says(opened, NOTICE if closed else note, UNKNOWN.format('"cut" is saved' if closed else "this panel set is saved") + LOOK)
    assert "not saved" not in opened.locator("#notification-container").text_content()


@pytest.mark.parametrize("name", ["free", "taken"])
def test_another_place_chosen_meanwhile_keeps_its_button_and_its_dialog(opened, name):
    if name == "taken":
        _named(opened, name)
        opened.click(BUTTON)
        opened.wait_for_function(GONE)
    listed = _held(opened, LIST)
    _named(opened, name)
    opened.click(BUTTON)
    _says(opened, BUTTON, "Saving…")
    opened.check("#save-dest-file")
    word = opened.inner_text(BUTTON)
    for route in listed:
        route.continue_()
    _says(opened, NOTICE, 'A panel set named "taken" already exists.' if name == "taken" else 'Saved "free"')
    assert opened.inner_text(BUTTON) == word != "Overwrite"
    assert opened.locator("#session-modal").evaluate("e => e.classList.contains('show')"), "the question of the other place stands"


@pytest.mark.parametrize("late", ["closed after the sentence", "closed before it"])
@pytest.mark.parametrize("ends", ["saved", "refused"])
def test_closed_after_it_was_sent_a_notice_says_so_until_the_answer(opened, late, ends):
    held = _held(opened, SAVE)
    name = f"{late} {ends}".replace(" ", "-")
    _named(opened, name)
    opened.click(BUTTON)
    if late == "closed after the sentence":
        _says(opened, NOTE, "not known")
    else:
        _says(opened, BUTTON, "Saving…")
        _wait(opened, lambda: held, "the save is sent")
        assert "not known" not in opened.inner_text(NOTE)
    _closed(opened)
    _says(opened, NOTICE, UNKNOWN.format(f'"{name}" is saved'))
    _wait(opened, lambda: held, "the save is sent")
    held[0].continue_() if ends == "saved" else _refuse(held[0])
    _says(opened, NOTICE, "Panel set saved" if ends == "saved" else "There is no space left.")
    opened.wait_for_function("() => !document.getElementById('notification-container').textContent.includes('not known')")
    _dialog(opened)
    assert opened.inner_text(BUTTON) == "Save on this server" and opened.locator(NOTE).is_hidden()


def _asked_in_dataset(page, name):  # noqa: F811
    _named(page, name)
    page.wait_for_selector("#save-dest-dataset:not([disabled])")
    page.check("#save-dest-dataset")
    page.wait_for_function("() => document.getElementById('btn-confirm-session').textContent === 'Save in dataset'")
    page.click(BUTTON)
    page.click(f"{ASK} .dataset-save-go")


def test_into_the_dataset_the_same_and_the_question_does_not_come_twice(opened):
    held = _held(opened, INTO)
    _asked_in_dataset(opened, "Waits here")
    _says(opened, ASK, "Saving…")
    opened.click(BUTTON)
    _says(opened, ASK, UNKNOWN.format("this panel set is saved"))
    _wait(opened, lambda: held, "the save is sent")
    assert opened.locator(f"{ASK} .dataset-save-go").count() == 0
    expect_stays(lambda: len(held) == 1, "one press, one save", page=opened, seconds=0.5)
    held[0].continue_()
    _says(opened, NOTICE, "Panel set saved")


@pytest.mark.parametrize("ends", ["saved", "refused", "refused as it closes"])
def test_into_the_dataset_closed_meanwhile_its_end_is_told(opened, ends):
    held = _held(opened, INTO)
    _asked_in_dataset(opened, f"Closed {ends}")
    _says(opened, ASK, "not known")
    _closed(opened) if ends != "refused as it closes" else opened.click("#session-cancel-btn")
    _wait(opened, lambda: held, "the save is sent")
    held[0].continue_() if ends == "saved" else _refuse(held[0])
    _says(opened, NOTICE, "Panel set saved" if ends == "saved" else "Panel set not saved")


def test_into_the_dataset_closed_while_the_set_is_made_nothing_is_saved_and_that_is_told(opened):
    sent = _held(opened, INTO)
    opened.evaluate(HOLD_THE_SET)
    _asked_in_dataset(opened, "Closed while made")
    opened.wait_for_function("() => !!window.__make")
    _closed(opened)
    _says(opened, NOTICE, CLOSED.format("Closed while made"))
    opened.evaluate("() => window.__make()")
    expect_stays(lambda: sent == [], "a closed dialog sends nothing any more", page=opened, seconds=1)


def test_into_the_dataset_closed_at_once_a_notice_says_that_it_is_not_known_until_the_answer(opened):
    held = _held(opened, INTO)
    _asked_in_dataset(opened, "Closed at once")
    _wait(opened, lambda: held, "the save is sent")
    _closed(opened)
    _says(opened, NOTICE, UNKNOWN.format('"Closed at once" is saved'))
    held[0].continue_()
    _says(opened, NOTICE, "Panel set saved")
    opened.wait_for_function("() => !document.getElementById('notification-container').textContent.includes('not known')")


def test_a_copy_of_a_datasets_set_says_so_on_its_card(opened):
    held = _held(opened, SAVE)
    opened.click("#btn-load-session")
    card = opened.locator("#dataset-sets-section .dataset-set-card[data-set-key='QC']")
    card.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
    card.locator(".session-load-copy").click()
    _says(opened, "#dataset-sets-section .dialog-note", UNKNOWN.format('"QC" is copied'))
    _wait(opened, lambda: held, "the save is sent")
    held[0].continue_()
    _says(opened, NOTICE, "Panel set copied")
    opened.wait_for_function("() => !document.querySelector('.dialog-note')")


def test_a_files_card_says_so_too(opened, server, tmp_path):  # noqa: F811
    held = _held(opened, COPIES)
    file = tmp_path / "Brought along.json"
    store = str(server[1] / "atlas.zarr")
    file.write_text(json.dumps(sample_set("Brought along", dataset=store, datasetAbs=store, datasetName="atlas.zarr")))
    opened.click("#btn-load-session")
    opened.set_input_files("#session-file-upload", str(file))
    card = opened.locator("#upload-card")
    card.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
    card.locator(".session-save-upload").click()
    _says(opened, "#upload-card", UNKNOWN.format("this file is saved"))
    _wait(opened, lambda: held, "the save is sent")
    held[0].continue_()
    _says(opened, NOTICE, "Panel set saved")
