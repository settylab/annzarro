"""Save and Copy replace a stored panel set only after their question, whatever the page knows of the stored sets.

The server finds the set that is in the way; the page asks about that one, and its Overwrite holds for it as it stood then.
Needs Playwright with Chromium (see test_escape_plotly.py).
"""
import json
import urllib.error
import urllib.parse
import urllib.request

import pytest

from annzarro.tests.browser.test_escape_plotly import DATA, browser, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.waits import expect_stays

NOTE, BUTTON = "#session-save-note", "#btn-confirm-session"
#: what the page may hear when it asks for the list of stored sets
LISTS = {
    "read": None,
    "answered with an error": lambda r: r.fulfill(status=500, content_type="application/json", body='{"error": "Failed to list sessions"}'),
    "the connection breaks": lambda r: r.abort("connectionreset"),
    "older than the set": lambda r: r.fulfill(status=200, content_type="application/json", body="[]"),
}


def _api(server, path, body=None):  # noqa: F811
    request = urllib.request.Request(f"{server}/api/v1/sessions/{path}", data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Origin": server}, method="GET" if body is None else "POST")
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.loads(reply.read())


def _store(server, name, words, **more):  # noqa: F811
    _api(server, "save", {"name": name, "dataset": DATA["store"], "description": words, "panelConfigs": {}, "overwrite": True, **more})


def _words(server, name):  # noqa: F811
    return _api(server, f"load?name={urllib.parse.quote(name)}").get("description")


def _dialog(page, server, name):  # noqa: F811
    page.goto(f"{server}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}")
    page.click(".panel-type-option[data-type='cell-plot']", timeout=30000)
    page.wait_for_selector(".js-plotly-plot .main-svg", timeout=30000)
    page.click("#btn-save-session")
    page.locator("#session-name").wait_for(state="visible", timeout=30000)
    page.fill("#session-name", name)


def _asked(page, name):
    page.wait_for_function("() => document.getElementById('btn-confirm-session').textContent === 'Overwrite'", timeout=15000)
    assert f'A panel set named "{name}" already exists' in page.inner_text(NOTE)


def _stands(page, server, name, words="the first one"):  # noqa: F811
    """After a press: the question stands and can be answered, or the dialog has closed on a save. The stored set is as it was, also a moment later."""
    page.wait_for_function("""() => {
        const button = document.getElementById('btn-confirm-session');
        return button.offsetParent === null || (button.textContent === 'Overwrite' && button.getAttribute('aria-disabled') !== 'true');
    }""", timeout=15000)
    expect_stays(lambda: _words(server, name) == words, "nobody answered the question, so the stored set is not replaced", page=page, seconds=1.5, interval=0.3)
    _asked(page, name)


@pytest.fixture
def page(browser):  # noqa: F811
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    yield page
    page.close()


@pytest.mark.parametrize("listed", LISTS)
def test_a_save_asks_whatever_became_of_the_list(server, page, listed):  # noqa: F811
    name = "kept_" + listed.replace(" ", "_")
    if LISTS[listed]:
        page.route("**/api/v1/sessions/list*", LISTS[listed])
    _dialog(page, server, name)
    told = "could not be read" in page.inner_text(NOTE)
    _store(server, name, "the first one")
    page.click(BUTTON)
    _stands(page, server, name)
    page.click(BUTTON)
    page.wait_for_selector("#session-modal", state="hidden", timeout=15000)
    assert _words(server, name) is None      # the second press replaces it
    assert told == (listed not in ("read", "older than the set"))


def test_the_question_is_about_the_name_the_server_uses(server, page):  # noqa: F811
    _store(server, "a_b", "the first one")
    _dialog(page, server, "a\\b")
    page.click(BUTTON)
    _stands(page, server, "a_b")


def test_a_set_that_changed_since_the_question_is_asked_about_again(server, page):  # noqa: F811
    _store(server, "shared", "the first one")
    _dialog(page, server, "shared")
    page.click(BUTTON)
    _asked(page, "shared")
    _store(server, "shared", "from another window")
    with page.expect_response("**/api/v1/sessions/save") as answered:
        page.click(BUTTON)
    assert answered.value.status == 409
    _asked(page, "shared")
    assert _words(server, "shared") == "from another window"
    # another name takes the question back
    page.fill("#session-name", "shared too")
    assert page.inner_text(BUTTON) == "Save on this server" and not page.is_visible(NOTE)


def _presses(page, how):
    """More than one press where the user means one."""
    if how == "a double click":
        page.dblclick(BUTTON)
    elif how == "a second click as the question comes":
        page.click(BUTTON)
        page.wait_for_function("() => document.getElementById('btn-confirm-session').textContent === 'Overwrite'")
        box = page.locator(BUTTON).bounding_box()
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    else:
        page.focus("#session-name" if how == "Enter held in the name box" else BUTTON)
        page.keyboard.down("Enter")
        page.wait_for_function("() => document.getElementById('btn-confirm-session').textContent === 'Overwrite'")
        # past the moment from which Overwrite counts, the key still down
        page.wait_for_function("() => document.getElementById('btn-confirm-session').getAttribute('aria-disabled') !== 'true'")
        for _ in range(5):
            page.keyboard.down("Enter")
        page.keyboard.up("Enter")


@pytest.mark.parametrize("how", ["a double click", "a second click as the question comes", "Enter held in the name box", "Enter held on the button"])
def test_what_belongs_to_the_first_press_does_not_answer_the_question(server, page, how):  # noqa: F811
    name = "once_" + how.replace(" ", "_")
    _store(server, name, "the first one")
    _dialog(page, server, name)
    saves = []
    page.on("response", lambda r: saves.append(r.status) if "/sessions/save" in r.url else None)
    _presses(page, how)
    _stands(page, server, name)
    assert set(saves) == {409}
    page.press("#session-name", "Enter")      # a press of its own answers it
    page.wait_for_selector("#session-modal", state="hidden", timeout=15000)
    assert _words(server, name) is None


@pytest.mark.parametrize("then", ["closed", "opened again"])
def test_a_refusal_that_comes_after_the_dialog_was_closed_is_told(server, page, then):  # noqa: F811
    _dialog(page, server, "gone_on")
    held = []
    page.route("**/api/v1/sessions/save*", lambda r: held.append(r))
    with page.expect_request("**/api/v1/sessions/save*"):
        page.click(BUTTON)
    page.keyboard.press("Escape")
    page.wait_for_selector("#session-modal", state="hidden", timeout=15000)
    page.wait_for_selector(".modal-backdrop", state="detached")
    if then == "opened again":
        page.click("#btn-save-session")
        page.locator("#session-name").wait_for(state="visible", timeout=30000)
    held[0].fulfill(status=403, content_type="application/json", body='{"error": "The folder cannot be written."}')
    page.locator(".notification[data-stays='1']", has_text='"gone_on" was not saved: The folder cannot be written.').wait_for(timeout=15000)
    if then == "opened again":
        assert not page.is_visible(NOTE), "the dialog that stands there now says nothing of it"


def test_another_place_takes_the_question_back(server, page):  # noqa: F811
    _store(server, "placed", "the first one")
    _dialog(page, server, "placed")
    page.click(BUTTON)
    _asked(page, "placed")
    page.check("#save-dest-file")
    page.check("#save-dest-server")
    button, noted = page.inner_text(BUTTON), page.is_visible(NOTE)
    page.click(BUTTON)
    _stands(page, server, "placed")
    assert (button, noted) == ("Save on this server", False)


def test_a_set_that_cannot_be_drawn_hides_no_other(server, page):  # noqa: F811
    sets = [{"name": "before", "dataset": "a.zarr", "timestamp": "2026-01-02T03:04:05"}, {"name": "odd", "dataset": 5, "timestamp": 5},
            {"name": "after", "dataset": "b.zarr", "timestamp": "2026-01-02T03:04:05"}]
    page.route("**/api/v1/sessions/list*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(sets)))
    page.goto(f"{server}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}")
    page.click("#btn-load-session", timeout=30000)
    for name in ("before", "odd", "after"):
        page.locator(f"#session-grid .session-card[data-session-name='{name}']").wait_for(timeout=30000)
    odd = page.locator("#session-grid .session-card[data-session-name='odd']")
    assert "cannot be read" in odd.inner_text() and odd.locator(".session-delete").is_visible()
