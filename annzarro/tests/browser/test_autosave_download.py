"""The cards of the autosaved sessions have the buttons of a saved set, and every card can be downloaded (Load panel set).

An autosaved card ("Last session (autosaved 17:41)", "Earlier session (...)") is a panel set held in the browser, so it has
the buttons of a saved card (panelset-load-ui.js): Load, Load on the current dataset, Add panels closed, and Download, an
icon like the others in the same row; no separate Restore. Download writes the document the autosave holds, in the browser,
as the Save dialog's Download does, and restores, opens and fetches nothing. The card's title is wrapped, not cut, so the
time that tells the autosaves apart is always visible, and the delete icon never covers the dataset name.

Needs Playwright with Chromium (see test_panel_set_loads_closed.py).
"""
import json
import os
import re

import pytest

from annzarro.tests.browser.test_panel_set_loads_closed import (  # noqa: F401  (the fixtures)
    _build, _choose, _choose_file, _page, _wait_dialog_closed, _tile_ids, _save_set, _write_set, _autosave_doc, _no_prompts,
    _wait_tiles, _wait_dataset, _card, _open_dialog, CLOSED_ALL, SHOWN, BTN, DATA, FIVE, browser, server, playwright,
)
from annzarro.tests.browser.test_panelset_download import VIEW, _tiles_open, _settled  # noqa: E402

AUTOSAVE_KEY = "annzarro_autosave"
CARD = "#last-session-grid .session-card.last-session"
SHOTS = os.environ.get("AUTOSAVE_DL_SHOTS")
LONG = "bm_aging_liver_hepatocyte_atlas_batch3_integrated_final_v2"


def _diff(a, b, path=""):
    """Where two JSON values differ, as paths, for a failure that says what."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [d for k in sorted(set(a) | set(b)) for d in _diff(a.get(k, "<absent>"), b.get(k, "<absent>"), f"{path}.{k}")]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in _diff(x, y, f"{path}[{i}]")]
    if all(isinstance(v, (str, type(None))) for v in (a, b)) and {a, b} == {"<absent>", None}:
        return []      # a field that is undefined in the page is not in the file
    return [] if a == b else [f"{path}: {a!r} != {b!r}"]


def _seed_autosave(page, store="fixture_small.zarr", **extra):
    """An autosave another page wrote: two plots and a table of the fixture's panels, on `store`."""
    doc = {**_autosave_doc(store), "page": "earlier-page", "timestamp": "2026-01-01T00:00:00.000Z", **extra}
    page.evaluate(f"localStorage.setItem('{AUTOSAVE_KEY}', {json.dumps(json.dumps(doc))})")


def _open_autosave_dialog(page):
    page.wait_for_selector(".modal-backdrop", state="detached")
    page.click("#btn-load-session")
    card = page.locator(CARD).first
    card.wait_for(timeout=30000)
    card.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
    return card


def _autosaved_in_another_page(browser, server, saved_set=None):
    """Build a view, autosave it, and open a second page on the same browser storage: the autosave is its last session."""
    ctx, page, seen = _page(browser, server)
    ids = _build(page)
    _settled(page)
    if saved_set:
        _save_set(page, saved_set)
    saved = page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    assert saved["status"] == "success", saved
    page.close()
    other = ctx.new_page()
    seen2 = {"errors": [], "dialogs": []}
    other.on("pageerror", lambda e: seen2["errors"].append(str(e)))
    other.goto(server)
    other.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
    _open_autosave_dialog(other)
    return ctx, other, ids, seen2


def _buttons(card):
    """The visible buttons of a card's Load row, as [mode or class, aria-disabled]."""
    return card.evaluate("""(c) => [...c.querySelectorAll('.load-actions button')].filter(b => !b.hidden)
        .map(b => [b.dataset.mode || '', b.className.includes('session-export') ? 'download' : '', b.getAttribute('aria-disabled')])""")


def _centre(box):
    return box["y"] + box["height"] / 2


def test_an_autosave_card_has_the_buttons_of_a_saved_card_and_download_is_in_the_load_row(server, browser):
    ctx, page, ids, seen = _autosaved_in_another_page(browser, server, saved_set="beside-it")
    try:
        saved = _card(page, "beside-it")
        auto = page.locator(CARD).first
        assert _buttons(auto) == _buttons(saved) and len(_buttons(saved)) == 5, (_buttons(auto), _buttons(saved))
        assert auto.locator(".session-restore, .last-session-restore").count() == 0, "no separate Restore"
        for card in (saved, auto):
            load, pin, folder = card.locator(".session-load").first, card.locator(".session-load-current"), card.locator(".session-add-closed")
            download = card.get_by_role("button", name="Download")
            assert download.locator("i.fa-download").count() == 1 and download.inner_text().strip() == ""
            assert download.get_attribute("data-tip") == "Download: a personal copy as a file."
            assert download.evaluate("e => e.tagName") == "BUTTON"
            # one row: the same band as Load, after the pin and the folder, the size of theirs
            boxes = card.evaluate("""(c) => ['.session-load', '.session-load-current', '.session-add-closed', '.session-export']
                .map((s) => { const r = c.querySelector(s).getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; })""")
            assert max(_centre(b) for b in boxes) - min(_centre(b) for b in boxes) < 4, boxes
            assert boxes[1]["x"] < boxes[2]["x"] < boxes[3]["x"]
            assert abs(boxes[3]["width"] - boxes[2]["width"]) < 1 and abs(boxes[3]["height"] - boxes[2]["height"]) < 1
        assert seen["errors"] == []
    finally:
        ctx.close()


def test_load_opens_an_autosave_on_its_dataset_with_its_layout(server, browser):
    ctx, page, seen = _page(browser, server, "other_small.zarr")
    try:
        old = _choose(page, ".tile-selector", "cell-plot")
        _seed_autosave(page)
        _open_autosave_dialog(page).locator(BTN["full"]).click()
        _wait_dataset(page, "fixture_small.zarr")
        _wait_tiles(page, 2)
        _wait_dialog_closed(page)
        assert sorted(_tile_ids(page)) == ["cell-plot-P1", "cell-table-T1"]
        assert old in page.evaluate(CLOSED_ALL), "the panel it replaced is listed closed"
        _no_prompts(page, seen)
    finally:
        ctx.close()


def test_load_on_the_current_dataset_opens_an_autosave_there(server, browser):
    ctx, page, seen = _page(browser, server, "other_small.zarr")
    try:
        _seed_autosave(page)
        _open_autosave_dialog(page).locator(BTN["current"]).click()
        _wait_tiles(page, 2)
        _wait_dialog_closed(page)
        assert sorted(_tile_ids(page)) == ["cell-plot-P1", "cell-table-T1"]
        assert page.evaluate(SHOWN).endswith("other_small.zarr"), "not switched"
        _no_prompts(page, seen)
    finally:
        ctx.close()


def test_add_panels_closed_adds_an_autosave_s_panels_and_keeps_what_is_open(server, browser):
    ctx, page, seen = _page(browser, server, "other_small.zarr")
    try:
        old = _choose(page, ".tile-selector", "cell-plot")
        _seed_autosave(page)
        _open_autosave_dialog(page).locator(BTN["add"]).click()
        page.wait_for_function("n => PanelManager.getAllPanels().length === n", arg=1 + len(FIVE), timeout=30000)
        _wait_dialog_closed(page)
        assert _tile_ids(page) == [old]
        assert page.evaluate(SHOWN).endswith("other_small.zarr")
        assert {"cell-plot-P1", "cell-table-T1"} <= set(page.evaluate(CLOSED_ALL))
        _no_prompts(page, seen)
    finally:
        ctx.close()


def test_an_autosave_of_a_dataset_not_here_offers_load_on_the_current_dataset_as_a_saved_set_does(server, browser):
    ctx, page, seen = _page(browser, server)
    try:
        _seed_autosave(page, "gone.zarr")
        card = _open_autosave_dialog(page)
        assert card.locator(BTN["full"]).inner_text().startswith("Load on the current dataset")
        card.locator(BTN["full"]).click()
        _wait_tiles(page, 2)
        _no_prompts(page, seen)
    finally:
        ctx.close()


def test_download_writes_the_autosave_without_opening_or_fetching_and_the_file_uploads_to_the_same_view(server, browser, tmp_path):
    ctx, page, ids, seen = _autosaved_in_another_page(browser, server)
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
            held = doc["view"]
            if held.get("store"):
                held["store"].pop("fp", None)
            _settled(page2)
            opened = page2.evaluate(VIEW)
            # the file holds no absolute path of the store, and says that it lay in the data directory; the page that
            # opens it knows its own path
            assert "datasetAbs" not in doc and "abs" not in held["store"] and held["store"].pop("outside") is False, held["store"]
            opened.get("store", {}).pop("abs", None)
            assert _diff(held, opened) == []
            assert seen2["errors"] == [] and seen2["dialogs"] == []
        finally:
            ctx2.close()
    finally:
        ctx.close()


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [1400, 420])
def test_the_title_shows_its_time_whole_and_the_card_fits(server, browser, width, theme):
    ctx, page, ids, seen = _autosaved_in_another_page(browser, server)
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


def _content(page, locator):
    """The box of an element's content: its rectangle less its padding (a title keeps room at its right for an icon)."""
    return locator.evaluate("""(e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
        return { x: r.x + parseFloat(s.paddingLeft), y: r.y, width: r.width - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight), height: r.height }; }""")


def _meets(a, b):
    return a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"] and a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_delete_icon_never_covers_the_title_or_the_dataset_name_on_either_kind_of_card(server, browser, theme):
    long_name = f"{LONG}.zarr"
    set_name = "long-set-name-for-a-narrow-card-" + "x" * 30
    _write_set(set_name, ["cell-plot-P1", "cell-table-T1"])
    path = DATA["sets"] / f"{set_name}.json"
    doc = json.loads(path.read_text())
    doc["datasetName"] = long_name
    path.write_text(json.dumps(doc))
    ctx, page, seen = _page(browser, server)
    try:
        page.set_viewport_size({"width": 420, "height": 900})
        page.evaluate("(t) => { document.documentElement.setAttribute('data-theme', t); document.documentElement.setAttribute('data-bs-theme', t); }", theme)
        _seed_autosave(page, datasetName=long_name)
        page.click("#btn-load-session")
        saved = page.locator(f".session-card[data-session-name='{set_name}']")
        saved.wait_for(timeout=30000)
        saved.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
        auto = page.locator(CARD).first
        trash = saved.locator(".session-delete").bounding_box()
        # one place on both kinds: the end of the Load row, an outline icon like the others, after Download
        forget_box = page.locator(CARD).first.locator(".last-session-forget").bounding_box()
        for card, delete in ((saved, ".session-delete"), (page.locator(CARD).first, ".last-session-forget")):
            boxes = card.evaluate("""(c, d) => ['.session-load', '.session-export', d].map((s) => { const r = c.querySelector(s).getBoundingClientRect();
                return { x: r.x, y: r.y, width: r.width, height: r.height }; })""", delete)
            assert max(_centre(b) for b in boxes) - min(_centre(b) for b in boxes) < 4, (delete, boxes)
            assert boxes[2]["x"] > boxes[1]["x"] + boxes[1]["width"] - 1, (delete, "after Download", boxes)
            assert abs(boxes[2]["width"] - boxes[1]["width"]) < 1 and abs(boxes[2]["height"] - boxes[1]["height"]) < 1, (delete, boxes)
            cls = card.locator(delete).get_attribute("class")
            assert "btn-outline-secondary" in cls and "btn-outline-danger" not in cls and "btn-danger" not in cls, cls
        assert abs(trash["width"] - forget_box["width"]) < 1
        for part in (".session-card-title", ".session-card-dataset .session-card-subtitle", ".session-card-dataset"):
            box = _content(page, saved.locator(part).first)
            assert not _meets(trash, box), (part, trash, box)
        # the name is cut inside the card, not run past its edge (nothing sits at the top right any more)
        sub = saved.locator(".session-card-dataset .session-card-subtitle")
        assert sub.evaluate("e => e.getBoundingClientRect().right") <= saved.bounding_box()["x"] + saved.bounding_box()["width"]
        forget = auto.locator(".last-session-forget").bounding_box()
        for part in (".last-session__title", ".last-session__summary"):
            box = _content(page, auto.locator(part))
            assert not _meets(forget, box), (part, forget, box)
        if SHOTS:
            # the dialog's sticky search bar would cover a card's top in an element screenshot: set it aside for the picture
            page.evaluate("() => { const b = document.getElementById('session-search'); const h = b && b.closest('.sticky-top, [class*=search]'); if (h) h.style.visibility = 'hidden'; }")
            saved.screenshot(path=os.path.join(SHOTS, f"saved-card-420-{theme}.png"))
            auto.screenshot(path=os.path.join(SHOTS, f"autosave-card-long-420-{theme}.png"))
        assert seen["errors"] == []
    finally:
        ctx.close()


@pytest.mark.parametrize("stamp", ["missing", "bad", "empty"])
def test_a_set_with_no_readable_date_says_date_unknown_never_invalid_date(server, browser, stamp):
    name = f"dateless-{stamp}"
    _write_set(name, ["cell-plot-P1", "cell-table-T1"])
    path = DATA["sets"] / f"{name}.json"
    doc = json.loads(path.read_text())
    doc.pop("timestamp", None)
    if stamp == "bad":
        doc["timestamp"] = "not a date"
    elif stamp == "empty":
        doc["timestamp"] = ""
    path.write_text(json.dumps(doc))
    ctx, page, seen = _page(browser, server)
    try:
        page.click("#btn-load-session")
        card = page.locator(f".session-card[data-session-name='{name}']")
        card.wait_for(timeout=30000)
        card.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
        assert "Invalid" not in card.inner_text()
        assert card.locator(".session-card-date").inner_text().strip() == "Date unknown"
        assert seen["errors"] == []
    finally:
        ctx.close()
