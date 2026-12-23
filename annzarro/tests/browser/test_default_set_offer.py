"""The dataset's default panel set, offered when the dataset opens (design 4.4).

Asked BEFORE the dataset loads, through the "Open link?" dialog in its third mode: "Open this dataset's default panel set?", Open
(focused) and Not now, with the tick "Don't offer this again for this dataset". Open is one history step; Not now opens the dataset
exactly as it would open without the feature; the tick only stops the question; nothing opens by itself.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json
import os
import shutil
import urllib.parse

import pytest

from annzarro.tests.browser.loading_helpers import note_panels, start_server, view_shown
from annzarro.tests.core.panel_sets_store import make_store
from annzarro.tests.ui_helpers import choose_in_browser, wait_for_open

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

HOSTILE = "<img src=x onerror=window.__hostile=1>"
STATE = {}
SAVE = """async ([path, name, makeDefault]) => {
    const built = await window.sessionManager.buildPanelSet(name);
    const reply = await fetch('/api/v1/dataset/panel-sets/save?dataset_path=' + encodeURIComponent(path),
        {method: 'POST', headers: {'Content-Type': 'application/json'},
         body: JSON.stringify({name, set: built.sessionData, overwrite: true, default: makeDefault})});
    return reply.status;
}"""
TILES = "() => [...document.querySelectorAll('.tile-container .tile[data-tile-id]')].map(t => t.dataset.tileId)"


def _prepare(data):
    for name in ("atlas", "second"):
        make_store("v2", data, {}, name=name)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture(scope="module")
def server(tmp_path_factory, browser):
    root, proc, data = start_server(tmp_path_factory, extra_args=("--allow-dataset-writes",), prepare=_prepare)
    STATE.update(root=root, data=data)
    page = browser.new_page(viewport={"width": 1400, "height": 1000})
    try:
        for name, title in (("atlas", "Overview"), ("second", HOSTILE)):
            page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(data / (name + '.zarr')), safe='/')}")
            wait_for_open(page)
            page.locator(".tile-selector .panel-type-option[data-type='cell-plot']").first.click()
            page.wait_for_selector(".tile-container .js-plotly-plot", timeout=30000)
            status = page.evaluate(SAVE, [str(data / (name + ".zarr")), title, True])
            assert status == 200
    finally:
        page.close()
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(browser, server):
    ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
    page = ctx.new_page()
    seen = {"errors": [], "dialogs": []}
    page.on("pageerror", lambda e: seen["errors"].append(str(e)))
    page.on("dialog", lambda d: (seen["dialogs"].append(d.message), d.dismiss()))
    page.seen = seen
    yield page
    ctx.close()


def _store(server, name):
    return str(server[1] / f"{name}.zarr")


def _welcome(page, server):
    page.goto(server[0] + "/")
    page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
    page.wait_for_function("() => !!(window.annzarro && window.annzarro.openDataset)")


def _ask(page, path):
    """Start an open as the desktop app does (source external) and return when the question is up, not the answer."""
    page.evaluate("p => { window.__opened = window.annzarro.openDataset(p); }", path)
    dialog = page.locator("#open-link-modal.show")
    dialog.wait_for(timeout=30000)
    return dialog


def _decline(page, path):
    """Open `path` the desktop way and answer Not now."""
    _ask(page, path).locator("#open-link-cancel").click()
    wait_for_open(page, os.path.basename(path))


def _opened(page):
    return page.evaluate("() => window.__opened")


def test_the_question_is_asked_before_the_dataset_loads_and_open_applies_the_set(server, page):
    _welcome(page, server)
    dialog = _ask(page, _store(server, "atlas"))
    assert dialog.locator("#open-link-title").inner_text() == "Open this dataset's default panel set?"
    assert page.evaluate("() => window.annzarro.getDataset().status") == "none", "nothing was loaded before the answer"
    card = dialog.locator("#open-link-card")
    card.locator(".session-card-title").wait_for()
    assert card.locator(".session-card-title").inner_text() == "Overview"
    assert "stored in atlas.zarr" in card.inner_text() and "1 open, 0 closed" in card.inner_text()
    assert dialog.locator("#open-link-open").inner_text() == "Open" and dialog.locator("#open-link-cancel").inner_text() == "Not now"
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'open-link-open'")
    tick = dialog.locator("#open-link-tick-row")
    assert tick.is_visible() and tick.inner_text().strip() == "Don't offer this again for this dataset"
    dialog.locator("#open-link-open").click()
    page.wait_for_selector(".tile-container .js-plotly-plot", timeout=60000)
    assert _opened(page)["ok"] is True
    assert len(page.evaluate(TILES)) == 1
    page.locator(".notification", has_text="Default panel set opened").wait_for(timeout=30000)
    # the first view of a tab replaces its entry: there is nothing earlier to go back to, so the notice does not promise Back
    assert "Back" not in page.locator(".notification", has_text="Default panel set opened").inner_text()
    assert not page.seen["errors"] and not page.seen["dialogs"]


def test_back_returns_to_the_view_before_and_forward_does_not_ask(server, page):
    _welcome(page, server)
    dialog = _ask(page, _store(server, "second"))
    dialog.locator("#open-link-tick").check()                      # this one is not asked about again
    dialog.locator("#open-link-cancel").click()
    wait_for_open(page, "second.zarr")
    page.locator(".tile-selector .panel-type-option[data-type='cell-plot']").first.click()
    page.wait_for_selector(".tile-container .js-plotly-plot", timeout=30000)
    before = page.evaluate(TILES)
    dialog = _ask(page, _store(server, "atlas"))                     # panels are open: an open of the desktop kind asks
    dialog.locator("#open-link-open").click()
    wait_for_open(page, "atlas.zarr")
    page.wait_for_selector(".tile-container .js-plotly-plot", timeout=60000)
    # an earlier entry exists here, so the notice keeps its Back sentence
    notice = page.locator(".notification", has_text="Default panel set opened")
    notice.wait_for(timeout=30000)
    assert "Back returns to the view you had." in notice.inner_text()
    note_panels(page)
    page.go_back()
    wait_for_open(page, "second.zarr")
    view_shown(page)
    page.wait_for_selector(".tile-container .js-plotly-plot", timeout=60000)
    assert page.evaluate(TILES) == before, "Back returns to the view that was on screen, its panel included"
    note_panels(page)
    page.go_forward()
    wait_for_open(page, "atlas.zarr")
    view_shown(page)
    page.wait_for_selector(".tile-container .js-plotly-plot", timeout=60000)
    assert page.locator("#open-link-modal.show").count() == 0, "history navigation never asks"
    page.reload()
    wait_for_open(page, "atlas.zarr")
    page.wait_for_selector(".tile-container .js-plotly-plot", timeout=60000)
    assert page.locator("#open-link-modal.show").count() == 0, "a reload carries on and does not ask"


def test_not_now_opens_the_dataset_as_it_would_without_the_feature(server, page):
    _welcome(page, server)
    dialog = _ask(page, _store(server, "atlas"))
    dialog.locator("#open-link-cancel").click()
    wait_for_open(page)
    assert _opened(page)["ok"] is True
    assert page.evaluate(TILES) == []
    page.wait_for_selector(".welcome-dataset-sets:not([hidden]) .dataset-set-card", timeout=30000)
    assert "Overview" in page.locator(".welcome-dataset-sets").inner_text()


def test_the_cross_is_not_now(server, page):
    _welcome(page, server)
    dialog = _ask(page, _store(server, "atlas"))
    dialog.locator(".btn-close").click()
    wait_for_open(page)
    assert page.evaluate(TILES) == [] and _opened(page)["ok"] is True


def test_the_tick_stops_the_question_for_that_dataset_only_and_the_checkbox_undoes_it(server, page):
    _welcome(page, server)
    dialog = _ask(page, _store(server, "atlas"))
    dialog.locator("#open-link-tick").check()
    dialog.locator("#open-link-cancel").click()
    wait_for_open(page)
    stored = page.evaluate("() => JSON.parse(localStorage.getItem('annzarro.defaultSetOffer'))")
    assert list(stored.values()) == ["off"] and stored and next(iter(stored)).endswith("atlas.zarr")
    _decline(page, _store(server, "second"))                                          # another dataset is asked about
    page.evaluate("p => { window.__opened = window.annzarro.openDataset(p); }", _store(server, "atlas"))     # this one is not
    wait_for_open(page, "atlas.zarr")
    assert page.locator("#open-link-modal.show").count() == 0
    page.click("#btn-load-session")
    box = page.locator("#dataset-sets-section .dataset-sets-offer input[type=checkbox]")
    box.wait_for()
    page.locator("#dataset-sets-section .dataset-sets-offer .form-check-label").click()
    assert page.evaluate("() => JSON.parse(localStorage.getItem('annzarro.defaultSetOffer') || '{}')") == {} or \
        not any(k.endswith("atlas.zarr") for k in page.evaluate("() => JSON.parse(localStorage.getItem('annzarro.defaultSetOffer') || '{}')"))


def test_an_open_the_user_chose_with_panels_open_moves_the_panels_and_asks_nothing(server, page):
    _welcome(page, server)
    _decline(page, _store(server, "second"))
    page.locator(".tile-selector .panel-type-option[data-type='cell-plot']").first.click()
    page.wait_for_selector(".tile-container .js-plotly-plot", timeout=30000)
    choose_in_browser(page, "atlas.zarr", query="atlas")
    wait_for_open(page, "atlas.zarr")
    assert page.locator("#open-link-modal.show").count() == 0
    assert len(page.evaluate(TILES)) >= 1, "the panels moved to the new dataset, as they do without the feature"


def test_the_desktop_style_open_with_panels_open_asks_and_not_now_moves_the_panels_as_today(server, page):
    _welcome(page, server)
    _decline(page, _store(server, "second"))
    page.locator(".tile-selector .panel-type-option[data-type='cell-plot']").first.click()
    page.wait_for_selector(".tile-container .js-plotly-plot", timeout=30000)
    dialog = _ask(page, _store(server, "atlas"))
    assert page.evaluate("() => window.annzarro.getDataset().path").endswith("second.zarr"), "asked before the switch"
    dialog.locator("#open-link-cancel").click()
    wait_for_open(page, "atlas.zarr")
    assert len(page.evaluate(TILES)) >= 1


def test_a_hostile_name_is_text(server, page):
    _welcome(page, server)
    dialog = _ask(page, _store(server, "second"))
    title = dialog.locator("#open-link-card .session-card-title")
    title.wait_for()
    assert title.inner_text() == HOSTILE
    assert page.evaluate("() => window.__hostile") is None and dialog.locator("#open-link-card img").count() == 0
    dialog.locator("#open-link-cancel").click()
    wait_for_open(page)


def test_the_site_can_switch_the_offer_off(tmp_path_factory, browser):
    root, proc, data = start_server(tmp_path_factory, extra_args=("--allow-dataset-writes",), prepare=_prepare,
                                    config="ui:\n  defaults:\n    offer_default_panel_set: false\n")
    page = browser.new_page(viewport={"width": 1400, "height": 1000})
    try:
        page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(data / 'atlas.zarr'), safe='/')}")
        wait_for_open(page)
        page.locator(".tile-selector .panel-type-option[data-type='cell-plot']").first.click()
        page.wait_for_selector(".tile-container .js-plotly-plot", timeout=30000)
        assert page.evaluate(SAVE, [str(data / "atlas.zarr"), "Overview", True]) == 200
        page.goto(root + "/")
        page.wait_for_function("() => !!(window.annzarro && window.annzarro.openDataset)")
        page.evaluate("p => window.annzarro.openDataset(p)", str(data / "atlas.zarr"))
        wait_for_open(page)
        assert page.locator("#open-link-modal.show").count() == 0
        assert page.evaluate("() => window.annzarro.getDataset().status") == "open"
    finally:
        page.close()
        proc.terminate()
        proc.wait(10)


@pytest.mark.parametrize("phase, reached", [
    ("the dialog", "() => { const d = document.getElementById('open-link-modal'); return !d.classList.contains('show') && d.style.display !== 'none'; }"),
    ("its backdrop", "() => document.getElementById('open-link-modal').style.display === 'none' && !!document.querySelector('.modal-backdrop')"),
], ids=["dialog", "backdrop"])
def test_a_question_asked_while_the_last_one_fades_out_is_asked_and_answered_on_its_own(server, page, phase, reached):
    """The end of the first showing is no answer to the second question, and the second is not lost."""
    _welcome(page, server)
    page.add_style_tag(content=".modal.fade, .modal.fade .modal-dialog, .modal-backdrop.fade { transition-duration: 2s !important; }")
    page.evaluate("""() => {
        window.__seen = [];
        for (const type of ['show', 'hidden']) document.addEventListener(type + '.bs.modal', (e) => { if (e.target.id === 'open-link-modal') window.__seen.push(type); }, true);
    }""")
    _ask(page, _store(server, "atlas")).locator("#open-link-open").click()
    page.locator(".notification", has_text="Default panel set opened").wait_for(timeout=60000)
    page.evaluate("() => document.querySelectorAll('.notification').forEach(n => n.remove())")
    page.wait_for_function(reached, timeout=20000)
    with page.expect_response(lambda r: "/dataset/panel-sets" in r.url and "second.zarr" in r.url):
        page.evaluate("p => { window.__opened = window.annzarro.openDataset(p); }", _store(server, "second"))
    assert page.evaluate("() => window.__seen") in (["show"], ["show", "show"]), f"{phase} was still fading when the second question came"
    page.wait_for_function("() => window.__seen.length === 3", timeout=20000)
    assert page.evaluate("() => window.__seen") == ["show", "hidden", "show"]
    assert page.evaluate("() => window.annzarro.getDataset().path").endswith("atlas.zarr"), "nothing opens before the answer"
    page.locator("#open-link-modal.show #open-link-open").click()
    wait_for_open(page, "second.zarr")
    page.locator(".notification", has_text="Default panel set opened").wait_for(timeout=20000)
    assert not page.seen["errors"]


def test_in_the_desktop_app_the_notice_names_the_key_and_follows_the_windows_history(server, page):
    """The shell answers whether Back has somewhere to go (its window also holds the loading page): the notice follows that answer."""
    page.add_init_script("""
        window.__canBack = false;
        window.api = {platform: 'darwin', navState: async () => ({canBack: window.__canBack, canForward: false})};
        const mark = () => document.documentElement && document.documentElement.setAttribute('data-desktop', '');
        mark();
        document.addEventListener('readystatechange', mark);
    """)
    _welcome(page, server)
    _ask(page, _store(server, "atlas")).locator("#open-link-open").click()
    notice = page.locator(".notification", has_text="Default panel set opened")
    notice.wait_for(timeout=60000)
    assert "Back" not in notice.inner_text(), "the shell says there is no earlier app page: no promise of Back"
    page.evaluate("() => { window.__canBack = true; document.querySelectorAll('.notification').forEach(n => n.remove()); }")
    _ask(page, _store(server, "second")).locator("#open-link-open").click()
    wait_for_open(page, "second.zarr")
    notice = page.locator(".notification", has_text="Default panel set opened")
    notice.wait_for(timeout=60000)
    assert "Back (Cmd+[) returns to the view you had." in notice.inner_text()
    assert not page.seen["errors"]
