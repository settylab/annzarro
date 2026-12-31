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
    return page.evaluate("""async n => {
        for (const end = Date.now() + 30000; Date.now() < end; await new Promise(r => setTimeout(r, 100))) {
            const reply = await fetch(`/api/v1/sessions/load?name=${n}`);
            if (reply.ok) return reply.json();
        }
        throw new Error(`no saved set ${n}`);
    }""", name)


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


def _copied(server, page, name):
    """A set in the dataset and the user's own copy of it, made with the dialog open: the cards of both."""
    _api("", "/save", {"name": name, "set": sample_set(name), "default": False})
    _open(page, server)
    card = _ready(_card(_dialog(page), name))
    card.locator(".session-load-copy").click()
    mine = page.locator(f"#session-grid .session-card[data-session-name='{name}']")
    mine.wait_for(timeout=30000)
    return card, mine


def _left(page, name):
    """Whether the set is still in the dataset, and still among the user's own."""
    own = page.evaluate("() => fetch('/api/v1/sessions/list').then(r => r.text())")
    return {"dataset": name in [s["key"] for s in _api("")["sets"]], "own": f'"{name}"' in own}


@pytest.mark.parametrize("pressed", ["dataset", "own"])
def test_after_a_copy_delete_asks_about_the_card_it_is_on_and_deletes_only_that_one(server, page, pressed):
    name = f"Twice-{pressed}"
    card, mine = _copied(server, page, name)
    assert _left(page, name) == {"dataset": True, "own": True}
    target, other = (card, mine) if pressed == "dataset" else (mine, card)
    question = f'Delete "{name}" from the dataset?' if pressed == "dataset" else f'Delete panel set "{name}"?'
    target.locator(".session-delete").click()
    ask = target.locator(".session-card-ask")
    said = [one.inner_text() for one in ask.all()]
    ask.locator("button", has_text="Delete").first.click()
    target.wait_for(state="detached")
    left = _left(page, name)
    assert (len(said), said[0].startswith(question), left) == (1, True, {"dataset": pressed != "dataset", "own": pressed != "own"}), said
    assert other.count() == 1
    if pressed == "own":
        _api("", "/delete", {"key": name})


def test_delete_takes_the_place_of_an_open_overwrite_question(server, page):
    card, _ = _copied(server, page, "Asked")
    card.locator(".session-load-copy:not([disabled])").click()
    ask = card.locator(".session-card-ask")
    ask.get_by_text("already exists").wait_for()
    card.locator(".session-delete").click()
    assert [one.inner_text().split("?")[0] for one in ask.all()] == ['Delete "Asked" from the dataset']
    ask.locator("button", has_text="Cancel").click()
    assert _left(page, "Asked") == {"dataset": True, "own": True}
    _api("", "/delete", {"key": "Asked"})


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


# --- the welcome tile: what a set's filter replaces of the kept one (review M1-fim1-3 L2) --------------------

@pytest.fixture(scope="module")
def filtered_server(tmp_path_factory):
    filtered = sample_set("Filtered")
    filtered["view"] = {**filtered["view"], "subset": {"n": 5, "where": [{"col": "grp", "op": "in", "values": ["a"]}]}}
    proc, root, store = _serve(tmp_path_factory, False, {"Filtered": filtered})
    yield f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}", root
    proc.terminate()
    proc.wait(10)


def test_the_welcome_tiles_set_says_what_its_filter_replaces_of_the_kept_one(filtered_server, page):
    """The "In this dataset" list of the welcome tile hands the kept filter to the pop-over of its sets' panels (selection-tile.js, setDatasetSetApplier)."""
    url, root = filtered_server
    _open(page, url)
    page.evaluate("""async (origin) => {
        const c = await import('/static/js/utils/subset-carry.js');
        c.saveSubsetIntent(window.sessionStorage, origin, 'local', { where: [{ col: 'batch_elsewhere', op: 'in', values: ['x'] }] });
    }""", root)
    card = page.locator(".welcome-dataset-sets .dataset-set-card[data-set-key='Filtered']")
    card.wait_for(timeout=30000)
    card.locator("[data-panel-index]").first.click()
    page.wait_for_selector("[data-popover='set-panels'] .change-card", timeout=20000)
    row = page.locator("[data-popover='set-panels'] .change-card li", has_text="Kept for other datasets")
    row.wait_for(timeout=20000)
    assert "replaced by this view" in row.inner_text(), row.inner_text()
    assert not page.seen["errors"], page.seen["errors"]
