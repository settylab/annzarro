"""Panel sets stored in the open dataset, in the Load panel set dialog and on the welcome screen (design 4.1 and 4.3).

The dialog has an "In this dataset" section above the saved sets: cards with the usual Load buttons (Load stays on this
dataset), "Add panels closed", "Copy to this server" and, where saving is enabled, delete; the default set first with its badge.
Every name that comes out of a dataset is text. The server runs with ``--allow-dataset-writes`` and a copy of the small store.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json
import os
import urllib.parse
import urllib.request

import pytest

from annzarro.tests.core.panel_sets_store import make_store, sample_set
from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import wait_for_open

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

HOSTILE = "<img src=x onerror=window.__hostile=1>"
STATE = {}


def _serve(tmp_path_factory, allow, sets):
    """The server of loading_helpers with a store `atlas.zarr` that carries `sets` in its dataset."""
    def prepare(data):
        make_store("v2", data, sets, default="Overview" if "Overview" in sets else None, name="atlas")
    root, proc, data = start_server(tmp_path_factory, extra_args=("--allow-dataset-writes",) if allow else (), prepare=prepare)
    store = str(data / "atlas.zarr")
    return proc, root, store


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    sets = {"Overview": sample_set("Overview"), "Second": sample_set("Second"), "Bad": "this is not json",
            "Hostile": sample_set(HOSTILE)}
    proc, root, store = _serve(tmp_path_factory, True, sets)
    STATE.update(root=root, store=store)
    yield f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}"
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def read_only_server(tmp_path_factory):
    proc, root, store = _serve(tmp_path_factory, False, {"Overview": sample_set("Overview")})
    yield f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}"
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


def _open(page, url):
    page.goto(url)
    wait_for_open(page)
    page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)


def _dialog(page):
    page.click("#btn-load-session")
    page.locator("#dataset-sets-section:not([hidden]) .dataset-set-card").first.wait_for(timeout=30000)
    return page.locator("#dataset-sets-section")


def _card(section, name):
    card = section.locator(f".dataset-set-card[data-set-key='{name}']")
    card.wait_for()
    return card


def _ready(card):
    card.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
    return card


def _api(path, route="", body=None, method=None):
    url = f"{STATE['root']}/api/v1/dataset/panel-sets{route}?dataset_path={urllib.parse.quote(STATE['store'], safe='/')}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.loads(reply.read())


def _mine(page, name):
    """A saved set of the user, as the server holds it (waited for: the save returns before the page notices)."""
    page.wait_for_function("n => fetch(`/api/v1/sessions/load?name=${n}`).then(r => r.ok)", arg=name, timeout=30000)
    return page.evaluate("n => fetch(`/api/v1/sessions/load?name=${n}`).then(r => r.json())", name)


def _built(page):
    """Two panels built in the page; returns their ids."""
    ids = []
    for kind in ("cell-plot", "cell-table"):
        before = page.evaluate("() => [...document.querySelectorAll('.tile-container .tile[data-tile-id]')].map(t => t.dataset.tileId)")
        page.locator(f".tile-selector .panel-type-option[data-type='{kind}']").first.click()
        page.wait_for_function("n => document.querySelectorAll('.tile-container .tile[data-tile-id]').length > n", arg=len(before))
        new = [t for t in page.evaluate("() => [...document.querySelectorAll('.tile-container .tile[data-tile-id]')].map(t => t.dataset.tileId)")
               if t not in before][0]
        page.wait_for_selector(f".tile[data-tile-id='{new}'] {'.js-plotly-plot' if kind.endswith('plot') else 'table'}", timeout=30000)
        ids.append(new)
    return ids


def test_the_section_lists_the_sets_default_first_with_the_card_buttons(server, page):
    _open(page, server)
    section = _dialog(page)
    heading = page.locator("#place-dataset .place-title")        # the dialog's place heading (the welcome list draws its own)
    assert heading.text_content().strip().startswith("In this dataset")     # text_content: CSS sets the heading in capitals
    assert "atlas.zarr" in heading.text_content()
    titles = section.locator(".dataset-set-card .session-card-title").all_inner_texts()
    assert titles[0].startswith("Overview") and "Default" in titles[0]
    assert sum("Default" in t for t in titles) == 1
    card = _ready(_card(section, "Second"))
    assert card.locator(".session-load").inner_text() == "Load" and card.locator(".session-load").get_attribute("data-mode") == "current"
    assert card.locator(".session-load-add").is_visible() and card.locator(".session-load-copy").is_visible()
    assert card.locator(".session-load-choose").is_hidden() and card.locator(".session-load-current").is_hidden()
    assert card.locator(".session-delete").is_visible()
    assert "Copy to this server" in card.locator(".session-load-copy").get_attribute("data-tip")
    assert card.locator(".session-card-date").inner_text().startswith("1 open, 1 closed")
    assert "stored in atlas.zarr" in card.locator(".session-card-date").inner_text()
    page.hover("#dataset-sets-section .dataset-set-default-badge")
    assert not page.seen["errors"] and not page.seen["dialogs"]


def test_a_set_that_cannot_be_used_is_listed_with_the_reason_and_names_are_text(server, page):
    _open(page, server)
    section = _dialog(page)
    bad = _card(section, "Bad")
    assert bad.locator(".dataset-set-problem").inner_text() == "Not a panel set."
    assert bad.locator(".session-load").count() == 0
    hostile = section.locator(".dataset-set-card .session-card-title", has_text="onerror")
    assert hostile.inner_text().strip() == HOSTILE
    assert page.evaluate("() => window.__hostile") is None
    assert section.locator("img").count() == 0


def test_the_search_filters_both_sections(server, page):
    _open(page, server)
    section = _dialog(page)
    page.fill("#session-search", "second")
    page.wait_for_function("() => [...document.querySelectorAll('#dataset-sets-section .dataset-set-card')].filter(c => c.style.display !== 'none').length === 1")
    assert section.locator(".dataset-set-card:visible .session-card-title").inner_text().startswith("Second")


def test_load_opens_the_sets_panels_on_this_dataset_and_ignores_what_it_names(server, page):
    _open(page, server)
    ids = _built(page)
    page.click("#btn-save-session")
    page.fill("#session-name", "mine")
    page.click("#btn-confirm-session")
    page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null")
    page.wait_for_selector(".modal-backdrop", state="detached")
    stored = _mine(page, "mine")
    stored["dataset"] = "/somewhere/else/other.zarr"          # what a stranger's set may say: it must not matter
    stored["view"]["store"] = {"path": "/somewhere/else/other.zarr", "name": "other.zarr"}
    _api("", "/save", {"name": "FromDataset", "set": stored, "overwrite": True, "default": False})
    page.evaluate("ids => ids.forEach(id => PanelManager.closePanel(id))", ids)
    _open(page, server)
    section = _dialog(page)
    card = _ready(_card(section, "FromDataset"))
    card.locator(".session-load").click()
    page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null", timeout=60000)
    page.wait_for_function("n => document.querySelectorAll('.tile-container .tile[data-tile-id]').length >= n", arg=len(ids), timeout=60000)
    assert page.evaluate("() => window.annzarro.getDataset().path").endswith("atlas.zarr")
    assert not page.seen["errors"] and not page.seen["dialogs"]
    _api("", "/delete", {"key": "FromDataset"})


#: presses the answer of the card's question with these words by script the moment it is there, and again after so many ms
AT_ONCE = """([words, ms]) => { const yes = () => [...document.querySelectorAll('.session-card-ask')].filter((a) => a.textContent.includes(words)).map((a) => a.querySelector('.btn-danger'))[0];
    const press = () => { const b = yes(); if (b) b.click(); window.__pressed = (window.__pressed || 0) + 1; };
    new MutationObserver((_, seen) => { if (yes()) { seen.disconnect(); press(); setTimeout(press, ms); } }).observe(document.body, { childList: true, subtree: true }); }"""


@pytest.mark.parametrize("what", ["delete the dataset's", "copy over the user's", "delete the user's"])
def test_a_card_is_answered_by_a_press_begun_after_its_question(server, page, what):
    """What belongs to the click that asked, a double click say, is no answer."""
    _api("", "/save", {"name": "Answered", "set": sample_set("Answered"), "overwrite": True, "default": False})
    _open(page, server)
    section = _dialog(page)
    card = _ready(_card(section, "Answered"))
    mine = page.locator("#session-grid .session-card[data-session-name='Answered']")
    if not mine.count():
        card.locator(".session-load-copy").click()
        mine.wait_for(timeout=30000)
    kept = _mine(page, "Answered")
    button = {"delete the dataset's": card.locator(".session-delete"), "copy over the user's": card.locator(".session-load-copy"), "delete the user's": mine.locator(".session-delete")}[what]
    page.evaluate(AT_ONCE, ["", 300])
    button.click()
    page.wait_for_function("() => window.__pressed === 2")
    ask = page.locator(".session-card-ask")
    expect_stays(lambda: ask.is_visible(), "the question stands unanswered", page=page)
    assert "Answered" in [s["key"] for s in _api("")["sets"]] and _mine(page, "Answered") == kept
    ask.locator(".btn-danger").click()
    ask.wait_for(state="detached", timeout=30000)


def test_a_double_click_on_delete_does_not_answer_the_question_that_follows(server, page):
    """The server asks once more, "Delete anyway", at the same place."""
    _api("", "/save", {"name": "Twice", "set": sample_set("Twice"), "overwrite": False, "default": False})
    _open(page, server)
    card = _ready(_card(_dialog(page), "Twice"))
    asked = []

    def once_more(route):
        body = route.request.post_data_json
        asked.append(body.get("confirm_unlocked", False))
        if asked[-1]:
            return route.continue_()
        words = "Another program may be writing it."
        return route.fulfill(status=409, content_type="application/json",
                             body=json.dumps({"error": words, "reason": "confirm_needed", "confirm": {"message": words}}))
    page.route("**/dataset/panel-sets/delete*", once_more)
    card.locator(".session-delete").click()
    ask = card.locator(".session-card-ask")
    ask.wait_for()
    page.evaluate(AT_ONCE, ["Another program", 300])
    ask.locator(".btn-danger").click()
    page.wait_for_function("() => window.__pressed === 2")
    expect_stays(lambda: ask.is_visible(), "the second question stands unanswered", page=page)
    assert asked == [False] and "Twice" in [s["key"] for s in _api("")["sets"]]
    ask.locator(".btn-danger", has_text="Delete anyway").click()
    card.wait_for(state="detached", timeout=30000)
    assert asked == [False, True]


@pytest.mark.parametrize("meanwhile", ["another set", "gone"])
def test_a_yes_to_delete_is_for_the_set_that_was_asked_about(server, page, meanwhile):
    stored = lambda: [s["timestamp"] for s in _api("")["sets"] if s["key"] == "Asked"]      # noqa: E731
    save = lambda when: _api("", "/save", {"name": "Asked", "set": {**sample_set("Asked"), "timestamp": when}, "overwrite": True, "default": False})      # noqa: E731
    save("2030-01-01T00:00:00.000Z")
    _open(page, server)
    card = _ready(_card(_dialog(page), "Asked"))
    card.locator(".session-delete").click()
    yes = card.locator(".session-card-ask .btn-danger")
    yes.wait_for()
    if meanwhile == "gone":
        _api("", "/delete", {"key": "Asked"})
        yes.click()
        card.locator(".dialog-note", has_text="This dataset has no panel set with that name.").wait_for(timeout=30000)
        return
    save("2031-01-01T00:00:00.000Z")
    yes.click()
    card.locator(".session-card-ask", has_text="This panel set was changed in the dataset meanwhile.").wait_for(timeout=30000)
    assert stored() == ["2031-01-01T00:00:00.000Z"], "the newer set stands until the user has said yes to it"
    yes.click()
    card.wait_for(state="detached", timeout=30000)
    assert stored() == []


def test_a_double_click_on_delete_does_not_answer_for_the_set_that_came_meanwhile(server, page):
    stands = lambda: [s["timestamp"] for s in _api("")["sets"] if s["key"] == "Newer"]      # noqa: E731
    save = lambda when: _api("", "/save", {"name": "Newer", "set": {**sample_set("Newer"), "timestamp": when}, "overwrite": True, "default": False})      # noqa: E731
    save("2030-01-01T00:00:00.000Z")
    _open(page, server)
    card = _ready(_card(_dialog(page), "Newer"))
    card.locator(".session-delete").click()
    ask = card.locator(".session-card-ask")
    ask.wait_for()
    save("2031-01-01T00:00:00.000Z")
    page.evaluate(AT_ONCE, ["changed in the dataset meanwhile", 300])
    ask.locator(".btn-danger").click()
    page.wait_for_function("() => window.__pressed === 2")
    expect_stays(lambda: ask.is_visible(), "the second question stands unanswered", page=page)
    assert stands() == ["2031-01-01T00:00:00.000Z"]
    ask.locator(".btn-danger").click()
    card.wait_for(state="detached", timeout=30000)
    assert stands() == []


def test_copy_to_my_panel_sets_and_a_second_copy_asks_before_it_replaces(server, page):
    _open(page, server)
    section = _dialog(page)
    card = _ready(_card(section, "Second"))
    card.locator(".session-load-copy").click()
    page.locator(".notification", has_text='Copied "Second" to your panel sets.').wait_for(timeout=30000)
    stored = _mine(page, "Second")
    assert stored["dataset"].endswith("atlas.zarr") and "somewhere" not in json.dumps(stored)
    page.locator("#session-grid .session-card[data-session-name='Second']").wait_for(timeout=30000)   # listed with the saved sets now
    card.locator(".session-load-copy").click()
    ask = card.locator(".session-card-ask")
    ask.wait_for()
    assert "already exists" in ask.inner_text()
    ask.locator("button", has_text="Cancel").click()
    assert card.locator(".session-card-ask").count() == 0
    card.locator(".session-load-copy").click()
    # the card of the first copy is still in the list until the overwrite's refresh clears and redraws it: mark it, wait for one that is not
    page.evaluate("() => document.querySelectorAll('#session-grid .session-card').forEach(c => { c.dataset.beforeOverwrite = '1'; })")
    card.locator(".session-card-ask button", has_text="Overwrite").click()
    page.locator("#session-grid .session-card[data-session-name='Second']:not([data-before-overwrite])").wait_for(timeout=30000)
    assert page.locator("#session-grid .session-card[data-session-name='Second']").count() == 1


def test_delete_asks_in_the_card_and_changes_the_dataset(server, page):
    _api("", "/save", {"name": "Temp", "set": sample_set("Temp"), "default": False})
    _open(page, server)
    section = _dialog(page)
    card = _ready(_card(section, "Temp"))
    card.locator(".session-delete").click()
    ask = card.locator(".session-card-ask")
    assert ask.inner_text().startswith('Delete "Temp" from the dataset? This changes the dataset file.')
    ask.locator("button", has_text="Cancel").click()
    assert "Temp" in [s["key"] for s in _api("")["sets"]]
    card.locator(".session-delete").click()
    card.locator(".session-card-ask button", has_text="Delete").click()
    card.wait_for(state="detached")
    assert "Temp" not in [s["key"] for s in _api("")["sets"]]


def test_where_saving_is_off_there_is_no_delete_but_the_sets_still_load(read_only_server, page):
    _open(page, read_only_server)
    section = _dialog(page)
    card = _ready(_card(section, "Overview"))
    assert card.locator(".session-delete").count() == 0
    assert card.locator(".session-load").is_visible()


def test_the_welcome_screen_lists_the_sets_of_the_open_dataset_first(server, page):
    _open(page, server)
    page.wait_for_selector(".welcome-dataset-sets:not([hidden]) .dataset-set-card", timeout=30000)
    host = page.locator(".welcome-dataset-sets")
    assert host.locator(".dataset-sets-heading").inner_text().startswith("In this dataset")
    first = host.locator(".dataset-set-card").first
    assert "Overview" in first.inner_text() and "Default" in first.inner_text()
    assert host.locator(".session-delete").count() == 0
    _ready(first)
    assert first.locator(".session-load-copy").is_visible()


def test_a_dataset_whose_offer_was_declined_shows_the_checkbox_that_undoes_it(server, page):
    _open(page, server)
    path = page.evaluate("() => window.annzarro.getDataset().path")
    page.evaluate("p => localStorage.setItem('annzarro.defaultSetOffer', JSON.stringify({[p]: 'off'}))", path)
    section = _dialog(page)
    box = section.locator(".dataset-sets-offer input[type=checkbox]")
    assert box.is_visible() and not box.is_checked()
    assert "Offer the default panel set when this dataset opens" in section.locator(".dataset-sets-offer").inner_text()
    section.locator(".dataset-sets-offer .form-check-label").click()
    assert section.locator(".dataset-sets-offer").count() == 0
    assert page.evaluate("() => JSON.parse(localStorage.getItem('annzarro.defaultSetOffer') || '{}')") == {}
