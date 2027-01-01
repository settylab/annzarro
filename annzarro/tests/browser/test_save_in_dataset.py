"""Save panel set > Save to > "In this dataset" (design 4.2 and design-091-panel-set-places.md section 4): saves the view inside
the open dataset, after one question.

"In this dataset" is one of the three destinations; it is shown disabled, with the reason, where saving is off, and the primary
button then reads "Save in dataset". "In this dataset:" lists the dataset's sets as chips that fill the name; the file's lock is
asked before the save, when the dataset is chosen; pressing the primary button writes nothing, it asks once (overwrite, the write,
the default, and where locking cannot be detected the confirmation). Failures stay in the dialog.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json
import os
import urllib.parse
import urllib.request

import pytest

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.browser.test_kept_as_pressed import _arm, _large, _open_the_other
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.core.panel_sets_store import make_store, sample_set
from annzarro.tests.core.test_dataset_panel_sets_h5ad import Holder
from annzarro.tests.ui_helpers import wait_for_open

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

STATE = {}


def _serve(tmp_path_factory, label, allow=True, env=None):
    sets = {"Overview": sample_set("Overview"), "QC": sample_set("QC")}

    def prepare(data):
        make_store("v2", data, sets, default="Overview", name="atlas")
        make_store("h5ad", data, sets, default="Overview", name="cells")

    old = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})
    try:
        root, proc, data = start_server(tmp_path_factory, extra_args=("--allow-dataset-writes",) if allow else (), prepare=prepare)
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return root, proc, data


def _url(root, data, name):
    return f"{root}/?dataset_path={urllib.parse.quote(str(data / name), safe='/')}"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = _serve(tmp_path_factory, "on")
    STATE.update(root=root, data=data)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def off_server(tmp_path_factory):
    root, proc, data = _serve(tmp_path_factory, "off", allow=False)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def unlocked_server(tmp_path_factory):
    root, proc, data = _serve(tmp_path_factory, "unlocked", env={"HDF5_USE_FILE_LOCKING": "FALSE"})
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def page(browser):
    ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
    page = ctx.new_page()
    seen = {"errors": [], "dialogs": []}
    page.on("pageerror", lambda e: seen["errors"].append(str(e)))
    page.on("dialog", lambda d: (seen["dialogs"].append(d.message), d.dismiss()))
    page.seen = seen
    yield page
    ctx.close()


def _sets(root, data, name):
    url = f"{root}/api/v1/dataset/panel-sets?dataset_path={urllib.parse.quote(str(data / name), safe='/')}"
    with urllib.request.urlopen(url, timeout=20) as reply:
        return json.loads(reply.read())


def _open(page, root, data, name="atlas.zarr", panel=True):
    page.goto(_url(root, data, name))
    wait_for_open(page)
    page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
    if panel:
        before = page.locator(".tile-container .tile[data-tile-id]").count()
        page.locator(".tile-selector .panel-type-option[data-type='cell-plot']").first.click()
        page.wait_for_function("n => document.querySelectorAll('.tile-container .tile[data-tile-id]').length > n", arg=before)
        page.wait_for_selector(".tile-container .js-plotly-plot", timeout=30000)


def _dialog(page):
    page.click("#btn-save-session")
    page.wait_for_selector("#session-name", state="visible")


def _button(page):
    """The primary button, which saves where "Save to" says (the dataset, once it is chosen by _ready)."""
    return page.locator("#btn-confirm-session")


def _ready(page, *, enabled=True):
    """The dialog once the dataset's answer is in: the row shown and usable, chosen, the primary button reading "Save in dataset",
    enabled or not as asked."""
    page.wait_for_function("() => { const r = document.getElementById('save-dest-dataset'); return !!r && !r.closest('.save-dest').hidden && !r.disabled; }")
    page.check("#save-dest-dataset")
    page.wait_for_function("e => { const b = document.getElementById('btn-confirm-session'); return b.textContent === 'Save in dataset' && (b.disabled !== e); }", arg=enabled)


def test_the_save_to_group_chips_and_the_footer(server, page):
    root, data = server
    _open(page, root, data)
    _dialog(page)
    # the dialog opens on the server place; the dataset row is there, with its sentence, and chosen by the user
    assert page.inner_text("#btn-confirm-session") == "Save on this server"
    assert page.locator("#dataset-existing-sessions").is_hidden()
    _ready(page)
    footer = page.locator("#session-modal-footer button:visible").all_inner_texts()
    assert footer == ["Save in dataset", "Cancel"]
    assert page.locator("#btn-confirm-session").get_attribute("class").count("btn-primary") == 1
    assert "In this dataset:" in page.locator("#dataset-existing-sessions").inner_text()
    assert page.locator("#existing-sessions").is_hidden()          # one chip row: the chosen place's
    chips = page.locator("#dataset-session-suggestions .session-suggestion").all_inner_texts()
    assert chips == ["Overview", "QC"]
    page.locator("#dataset-session-suggestions .session-suggestion", has_text="QC").click()
    assert page.input_value("#session-name") == "QC"
    assert not page.seen["errors"] and not page.seen["dialogs"]


def test_pressing_it_asks_first_and_writes_nothing(server, page):
    root, data = server
    _open(page, root, data)
    _dialog(page)
    _ready(page)
    page.fill("#session-name", "Fresh")
    _button(page).click()
    ask = page.locator("#dataset-save-ask")
    ask.wait_for()
    assert ask.inner_text().startswith('Save "Fresh" in atlas.zarr? This writes into the dataset (uns/annzarro).')
    assert "Offer this panel set when the dataset opens" in ask.inner_text()
    assert not ask.locator(".dataset-offer-tick").is_checked()
    assert [s["key"] for s in _sets(root, data, "atlas.zarr")["sets"]] == ["Overview", "QC"]
    ask.locator(".dataset-save-cancel").click()
    assert ask.is_hidden()
    assert [s["key"] for s in _sets(root, data, "atlas.zarr")["sets"]] == ["Overview", "QC"]


def test_a_new_set_is_saved_with_a_notice_and_listed_in_the_dataset(server, page):
    root, data = server
    _open(page, root, data)
    _dialog(page)
    _ready(page)
    page.fill("#session-name", "Fresh")
    _button(page).click()
    page.locator("#dataset-save-ask .dataset-save-go").click()
    page.locator(".notification", has_text='Saved "Fresh" in atlas.zarr.').wait_for(timeout=30000)
    page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null")
    listed = _sets(root, data, "atlas.zarr")
    assert "Fresh" in [s["key"] for s in listed["sets"]] and listed["default"] == "Overview"
    stored = [s for s in listed["sets"] if s["key"] == "Fresh"][0]
    assert stored["open"] == 1 and "problem" not in stored


def test_overwriting_the_default_asks_and_unticking_clears_the_default(server, page):
    root, data = server
    _open(page, root, data)
    _dialog(page)
    _ready(page)
    page.locator("#dataset-session-suggestions .session-suggestion", has_text="Overview").click()
    _button(page).click()
    ask = page.locator("#dataset-save-ask")
    ask.wait_for()
    assert 'It replaces the panel set "Overview" stored there.' in ask.inner_text()
    tick = ask.locator(".dataset-offer-tick")
    assert tick.is_checked()
    tick.uncheck()
    page.locator("#dataset-save-ask .dataset-save-go").click()
    page.locator(".notification", has_text='Saved "Overview" in atlas.zarr.').wait_for(timeout=30000)
    assert _sets(root, data, "atlas.zarr")["default"] is None


GO = "#dataset-save-ask .dataset-save-go"
COUNTS = f"() => {{ const b = document.querySelector('{GO}'); return !b || b.getAttribute('aria-disabled') !== 'true'; }}"


@pytest.mark.parametrize("how", ["Enter held in the name box", "Enter held on the button", "a click as the question comes", "a screen reader's press as the question comes"])
@pytest.mark.parametrize("name", ["QC", "never stored"])
def test_what_belongs_to_the_first_press_does_not_answer_the_question(server, page, how, name):
    root, data = server
    before = _sets(root, data, "atlas.zarr")["sets"]
    _open(page, root, data)
    _dialog(page)
    _ready(page)
    page.fill("#session-name", name)
    sent = []
    page.on("request", lambda r: sent.append(r.url) if "/panel-sets/save" in r.url else None)
    if how.startswith("Enter"):
        page.focus("#session-name" if "name box" in how else "#btn-confirm-session")
        page.keyboard.down("Enter")
        page.wait_for_selector(GO)
        page.keyboard.down("Enter")
        page.wait_for_function(COUNTS)      # past the moment from which an answer counts, the key still down
        for _ in range(5):
            page.keyboard.down("Enter")
        page.keyboard.up("Enter")
    else:
        # in the page itself, in the very moment in which the question comes
        page.evaluate("""([go, pointer]) => new MutationObserver((_, seen) => { const b = document.querySelector(go); if (!b) return; seen.disconnect();
            const r = b.getBoundingClientRect(), at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            (pointer ? at : b).click(); window.__pressed = true; }).observe(document.getElementById('dataset-save-ask'), { childList: true })""", [GO, "click" in how])
        page.click("#btn-confirm-session")
        page.wait_for_function("() => window.__pressed")
        page.wait_for_function(COUNTS)
    expect_stays(lambda: sent == [], "the question stands unanswered", page=page)
    assert page.is_visible(GO)
    assert _sets(root, data, "atlas.zarr")["sets"] == before
    page.focus(GO)
    page.keyboard.press("Enter")      # a press of its own answers it
    page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null", timeout=30000)
    assert len(sent) == 1
    if name == "never stored":
        taken_off = urllib.request.Request(f"{root}/api/v1/dataset/panel-sets/delete?dataset_path={urllib.parse.quote(str(data / 'atlas.zarr'), safe='/')}",
                                           data=json.dumps({"key": name}).encode(), headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(taken_off, timeout=20).read()


#: the time stamp of what another person saved: it stays with the stored set
THEIRS = "2031-01-01T00:00:00.000Z"
CHANGED = "This panel set was changed in the dataset meanwhile."


def _another_saves(root, data, store, name, when=THEIRS):
    url = f"{root}/api/v1/dataset/panel-sets/save?dataset_path={urllib.parse.quote(str(data / store), safe='/')}"
    body = {"name": name, "set": {**sample_set(name), "timestamp": when}, "overwrite": True, "default": None}
    urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST"), timeout=20).read()


def _when(root, data, store, name):
    return [s["timestamp"] for s in _sets(root, data, store)["sets"] if s["key"] == name]


def _asks_about(page, name, store):
    """The question about `name` stands in the dialog and can be answered."""
    _open(page, STATE["root"], STATE["data"], store)
    _dialog(page)
    _ready(page)
    page.fill("#session-name", name)
    _button(page).click()
    page.wait_for_selector(GO)
    return page.locator("#dataset-save-ask")


@pytest.mark.parametrize("stood", ["another set", "none"])
@pytest.mark.parametrize("store", ["atlas.zarr", "cells.h5ad"])
def test_a_set_saved_after_the_question_is_asked_about_before_it_is_replaced(server, page, store, stood):
    root, data = server
    name = "Between " + stood
    if stood == "another set":
        _another_saves(root, data, store, name, "2030-01-01T00:00:00.000Z")
    ask = _asks_about(page, name, store)
    assert ("It replaces" in ask.inner_text()) == (stood == "another set")
    _another_saves(root, data, store, name)
    page.click(GO)
    ask.filter(has_text=CHANGED if stood == "another set" else "already in this dataset").wait_for(timeout=30000)
    assert f'It replaces the panel set "{name}" stored there.' in ask.inner_text()
    assert _when(root, data, store, name) == [THEIRS], "the newer set stands until the user has said yes to it"
    page.click(GO)
    page.locator(".notification", has_text=f'Saved "{name}" in {store}.').wait_for(timeout=30000)
    now = _when(root, data, store, name)
    assert len(now) == 1 and now != [THEIRS]


@pytest.mark.parametrize("when", ["as it closes", "closed", "opened again"])
def test_a_refusal_that_comes_to_a_dialog_the_user_has_left_is_told_and_asks_nothing(server, page, when):
    """The dialog is closed while the save is on its way."""
    root, data = server
    name = f"Late {when}"
    _asks_about(page, name, "atlas.zarr")
    _another_saves(root, data, "atlas.zarr", name)          # the name is taken after the question
    held = []
    page.route("**/dataset/panel-sets/save*", lambda route: held.append(route))
    with page.expect_request("**/dataset/panel-sets/save*"):
        page.click(GO)
    answered = page.locator("#dataset-save-ask").text_content()
    page.evaluate("() => bootstrap.Modal.getInstance(document.getElementById('session-modal')).hide()")
    if when != "as it closes":
        page.wait_for_selector("#session-modal", state="hidden")
        page.wait_for_selector(".modal-backdrop", state="detached")
    if when == "opened again":
        _dialog(page)
        _ready(page)
    with page.expect_response(lambda r: "/panel-sets/save" in r.url) as refused:
        held[0].continue_()
    assert refused.value.status == 409
    page.locator(".notification[data-stays='1']", has_text="Panel set not saved").filter(has_text=f'"{name}" was not saved in atlas.zarr: ' + refused.value.json()["error"]).wait_for(timeout=30000)
    # the question that was answered can still be seen as the dialog fades out
    quiet = """(answered) => { const ask = document.getElementById('dataset-save-ask');
        return ask.offsetParent === null || (ask.textContent === answered && [...ask.querySelectorAll('button')].every((b) => b.disabled)); }"""
    expect_stays(lambda: page.evaluate(quiet, answered), "this dialog has asked nothing", page=page, seconds=1)
    assert _when(root, data, "atlas.zarr", name) == [THEIRS]


@pytest.mark.parametrize("then", ["the same dataset", "another dataset"])
def test_what_was_pressed_is_saved_after_the_dialog_was_closed_with_the_view_of_the_press(server, page, then):
    """A set waits for its dataset's fingerprint, some seconds where a large one has just been opened; the user closes the dialog and goes on."""
    root, data = server
    _another_saves(root, data, "atlas.zarr", "Left")
    held = _large(page, "atlas")
    _asks_about(page, "Left", "atlas.zarr")
    _arm(held, "atlas")
    page.click(GO)
    held.wait("save")
    page.evaluate("() => bootstrap.Modal.getInstance(document.getElementById('session-modal')).hide()")
    page.wait_for_selector("#session-modal", state="hidden")
    if then == "another dataset":
        _open_the_other(page, server)
    sent = []
    page.on("request", lambda r: sent.append(r.post_data_json) if "/panel-sets/save" in r.url else None)
    held.release("save")
    page.locator(".notification", has_text='Saved "Left" in atlas.zarr.').wait_for(timeout=30000)
    now = _when(root, data, "atlas.zarr", "Left")
    assert len(now) == 1 and now != [THEIRS]
    assert [(one["set"]["dataset"], one["set"]["view"]["store"]["path"]) for one in sent] == [("atlas.zarr", "atlas.zarr")], "the first dataset's, with the first one's view"
    assert "Left" not in [s["key"] for s in _sets(root, data, "other_small.zarr")["sets"]]


def test_a_dataset_that_was_opened_under_the_dialog_is_not_saved_as_the_first_ones(server, page):
    root, data = server
    _another_saves(root, data, "atlas.zarr", "Under")
    _asks_about(page, "Under", "atlas.zarr")
    page.evaluate("(path) => { window.annzarro.openDataset(path); }", str(data / "other_small.zarr"))
    page.wait_for_function("() => window.annzarro.getDataset().status === 'open' && window.annzarro.getDataset().path.endsWith('other_small.zarr')", timeout=60000)
    sent = []
    page.on("request", lambda r: sent.append(r.url) if "/panel-sets/save" in r.url else None)
    page.click(GO)
    page.locator("#dataset-save-ask", has_text="Another dataset is open now.").wait_for(timeout=30000)
    assert sent == [] and _when(root, data, "atlas.zarr", "Under") == [THEIRS]


def test_a_server_that_tells_no_version_is_asked_once(server, page):
    """A page that is newer than its server."""
    root, data = server

    def without(route):
        reply = route.fetch()
        body = reply.json()
        for one in body["sets"]:
            one.pop("version", None)
        route.fulfill(response=reply, json=body)
    page.route(lambda url: urllib.parse.urlparse(url).path.endswith("/dataset/panel-sets"), without)
    _another_saves(root, data, "atlas.zarr", "Older server")
    _asks_about(page, "Older server", "atlas.zarr")
    page.click(GO)
    page.locator(".notification", has_text='Saved "Older server" in atlas.zarr.').wait_for(timeout=30000)
    assert _when(root, data, "atlas.zarr", "Older server") != [THEIRS]
    page.unroute_all(behavior="wait")          # the list is read again after the save, and that reply is not left open as the page closes


def test_ticking_another_set_says_what_it_replaces_as_the_default(server, page):
    root, data = server
    make_default = urllib.request.Request(
        f"{root}/api/v1/dataset/panel-sets/default?dataset_path={urllib.parse.quote(str(data / 'atlas.zarr'), safe='/')}",
        data=json.dumps({"key": "Overview"}).encode(), headers={"Content-Type": "application/json"}, method="POST")
    urllib.request.urlopen(make_default, timeout=20).read()
    _open(page, root, data)
    _dialog(page)
    _ready(page)
    page.locator("#dataset-session-suggestions .session-suggestion", has_text="QC").click()
    _button(page).click()
    ask = page.locator("#dataset-save-ask")
    ask.wait_for()
    assert not ask.locator(".dataset-offer-tick").is_checked()
    ask.locator(".dataset-offer-tick").check()
    assert 'It replaces "Overview" as the default.' in ask.inner_text()
    ask.locator(".dataset-save-go").click()
    page.locator(".notification", has_text="It is offered when the dataset opens.").wait_for(timeout=30000)
    assert _sets(root, data, "atlas.zarr")["default"] == "QC"


def test_where_saving_is_off_the_row_is_there_disabled_with_the_reason_and_save_still_works(off_server, page):
    root, data = off_server
    _open(page, root, data)
    _dialog(page)
    row = page.locator("#save-destinations [data-dest='dataset']")
    page.wait_for_function("() => document.getElementById('save-dest-dataset').disabled")
    assert row.is_visible()
    assert row.locator(".save-dest-sentence").inner_text() == "Saving into datasets is turned off on this server."
    assert page.locator("#save-dest-dataset").is_disabled()
    assert page.locator("#dataset-existing-sessions").is_hidden()
    assert page.inner_text("#btn-confirm-session") == "Save on this server"
    page.fill("#session-name", "mine")
    page.click("#btn-confirm-session")
    page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null")


def test_a_style_alone_cannot_be_saved_in_a_dataset(server, page):
    root, data = server
    _open(page, root, data, panel=False)
    _dialog(page)
    page.wait_for_function("() => document.getElementById('save-dest-dataset').disabled")
    assert page.locator("#save-destinations [data-dest='dataset'] .save-dest-sentence").inner_text() == "No panels are open, so there is nothing to store in the dataset."
    assert "text-warning-emphasis" not in page.get_attribute("#save-destinations [data-dest='dataset'] .save-dest-sentence", "class")
    page.fill("#session-name", "Style")
    assert page.inner_text("#btn-confirm-session") == "Save on this server"       # Save keeps the style, on the server
    assert "Style" not in [s["key"] for s in _sets(root, data, "atlas.zarr")["sets"]]


@pytest.mark.skipif(os.name == "nt", reason="HDF5 takes no lock on Windows")
def test_a_file_another_program_has_open_disables_the_button_until_it_is_closed(server, page):
    root, data = server
    _open(page, root, data, "cells.h5ad")
    with Holder(str(data / "cells.h5ad")):
        _dialog(page)
        page.wait_for_function("() => !document.getElementById('save-dest-dataset').disabled && !document.getElementById('save-dest-dataset').closest('.save-dest').hidden")
        assert page.locator("#session-lock-line").is_hidden()              # the lock is asked when the dataset is chosen
        page.check("#save-dest-dataset")
        page.wait_for_function("() => !document.getElementById('session-lock-line').hidden", timeout=30000)
        assert page.locator("#session-lock-line").inner_text().startswith("This file is open in another program or another AnnZarro; close it there to save here.")
        assert _button(page).is_disabled()
        assert "open in another program" in _button(page).get_attribute("title")
        page.check("#save-dest-server")
        assert _button(page).is_enabled() and page.inner_text("#btn-confirm-session") == "Save on this server"     # the server's own store is never affected
        assert page.locator("#session-lock-line").is_hidden()
        page.check("#save-dest-dataset")
        page.wait_for_function("() => !document.getElementById('session-lock-line').hidden", timeout=30000)
    page.locator(".dataset-lock-again").click()
    page.wait_for_function("() => document.getElementById('session-lock-line').hidden && !document.getElementById('btn-confirm-session').disabled")
    page.fill("#session-name", "OnHdf5")
    _button(page).click()
    page.locator("#dataset-save-ask .dataset-save-go").click()
    page.locator(".notification", has_text='Saved "OnHdf5" in cells.h5ad.').wait_for(timeout=30000)
    assert "OnHdf5" in [s["key"] for s in _sets(root, data, "cells.h5ad")["sets"]]


@pytest.mark.skipif(os.name == "nt", reason="needs flock")
def test_where_locking_cannot_be_detected_the_step_warns_and_the_button_is_save_anyway(unlocked_server, page):
    root, data = unlocked_server
    _open(page, root, data, "cells.h5ad")
    _dialog(page)
    _ready(page)
    page.fill("#session-name", "Unlocked")
    _button(page).click()
    ask = page.locator("#dataset-save-ask")
    ask.wait_for()
    assert "cannot detect whether another program is using this file" in ask.locator(".dataset-confirm-lock").inner_text()
    assert ask.locator(".dataset-save-go").inner_text() == "Save anyway"
    assert page.evaluate("() => document.activeElement.className").count("dataset-save-cancel") == 1       # Cancel has the focus
    assert "Unlocked" not in [s["key"] for s in _sets(root, data, "cells.h5ad")["sets"]]
    ask.locator(".dataset-save-go").click()
    page.locator(".notification", has_text='Saved "Unlocked" in cells.h5ad.').wait_for(timeout=30000)
    assert "Unlocked" in [s["key"] for s in _sets(root, data, "cells.h5ad")["sets"]]
