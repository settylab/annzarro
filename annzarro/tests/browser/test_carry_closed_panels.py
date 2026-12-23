"""A closed panel this server cannot build is written back as it came.

A view lists closed panels as configuration only (``layout.panelConfigs`` with no tile). One whose type the
administrator switched off, or whose type this version does not know (a set from a newer one), has no panel to hold
that configuration: it must still be in the next saved panel set, link and history entry.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing
Playwright is an error.
"""
import base64
import json
import os
import urllib.parse
import uuid
import zlib

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_restore_closed_panels import (  # noqa: E402,F401  (fixtures and helpers)
    B, CLOSED, SHOWN, _link, _plot_cfg as _link_plot, _url, _view, _wait_plot, page, server)
from annzarro.tests.browser.test_panel_set_loads_closed import _on, server as two_stores  # noqa: E402,F401
from annzarro.tests.browser.test_view_undo import _paste_link  # noqa: E402

OFF = "gene-set-F"          # its type is switched off by the policy below
NEWER = "widget-thing-9"    # no such type here
KEPT = {
    OFF: {"id": OFF, "title": "Switched off", "tableFilter": "cell-table-A", "params": {"category": "KEGG"}},
    NEWER: {"id": NEWER, "title": "From a newer version", "futureField": {"nested": [1, 2, {"three": None}]}},
}


CT = {"type": "obs", "key": "cell_type", "column": ""}
# whether the address's view holds panel `id` (#view=z1. is raw deflate in base64url); for `until`, which awaits it
ADDRESS_HAS = """async (id) => {
    const text = atob(location.hash.slice('#view=z1.'.length).replaceAll('-', '+').replaceAll('_', '/'));
    const stream = new Blob([Uint8Array.from(text, c => c.charCodeAt(0))]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
    const view = await new Response(stream).json();
    return id in view.layout.panelConfigs;
}"""


@pytest.fixture
def held(page):
    """The page with Gene Set Analysis switched off, on a view with the two closed panels."""
    reply = {"version": "v1", "values": {"panel.gene-set.enabled": False}}
    page.route("**/api/v1/policy/effective*", lambda route: route.fulfill(
        status=200, body=json.dumps(reply), headers={"Content-Type": "application/json", "X-AnnZarro-Policy": "v1"}))
    return page


def _open(held, server):
    held.goto(_link(server, closed={**CLOSED, **KEPT}))
    _wait_plot(held)


def _closed_configs(view):
    return {pid: view["layout"]["panelConfigs"].get(pid) for pid in KEPT}


def _live(held):
    return _closed_configs(held.evaluate("() => window.sessionManager.captureView()"))


def _from_link(url):
    payload = urllib.parse.unquote(url.split("#view=", 1)[1])
    assert payload.startswith("z1."), payload[:20]
    raw = base64.urlsafe_b64decode(payload[3:] + "=" * (-len(payload[3:]) % 4))
    return json.loads(zlib.decompress(raw, -15))


def _save_and_read(held, server, name):
    saved = held.evaluate("(n) => window.sessionManager.saveSession(n)", name)
    assert saved["status"] == "success", saved
    base = server.split("?")[0].rstrip("/")
    return held.evaluate("(u) => fetch(u).then(r => r.json())", f"{base}/api/v1/sessions/load?name={name}")


def test_a_saved_panel_set_keeps_them_and_so_does_the_next_one(held, server):
    _open(held, server)
    first = f"carry-{uuid.uuid4().hex[:8]}"
    assert _closed_configs(_save_and_read(held, server, first)["view"]) == KEPT
    # loaded in a new page and saved again
    held.goto(server)
    held.wait_for_function("() => window.sessionManager && window.PanelManager")
    loaded = held.evaluate("(n) => window.sessionManager.loadSession(n)", first)
    assert loaded["status"] == "success", loaded
    assert _closed_configs(_save_and_read(held, server, first + "-again")["view"]) == KEPT


def test_the_address_undo_and_a_copied_link_keep_them(held, server):
    held.context.grant_permissions(["clipboard-read", "clipboard-write"])
    _open(held, server)
    held.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    before = held.url
    assert _closed_configs(_from_link(before)) == KEPT, "the address"
    held.fill('.tile[data-tile-id="cell-plot-B"] .tile-title', "Renamed")
    held.press('.tile[data-tile-id="cell-plot-B"] .tile-title', "Enter")
    held.wait_for_function("(u) => location.href !== u", arg=before, timeout=30000)
    assert _closed_configs(_from_link(held.url)) == KEPT, "the address after a change"
    held.click("#btn-share-link")
    held.wait_for_function("() => navigator.clipboard.readText().then(t => t.includes('#view='))")
    assert _closed_configs(_from_link(held.evaluate("() => navigator.clipboard.readText()"))) == KEPT, "the copied link"
    held.wait_for_function("() => document.getElementById('view-undo').getAttribute('aria-disabled') === 'false'")
    held.click("#view-undo")
    held.wait_for_function("() => document.querySelector('.tile[data-tile-id=\"cell-plot-B\"] .tile-title').value !== 'Renamed'")
    assert _live(held) == KEPT, "after Undo"


def _clear_closed(held):
    held.wait_for_selector(".clear-closed-panels-btn", state="attached")
    # the button asks for a second press
    held.evaluate("() => { const b = document.querySelector('.clear-closed-panels-btn'); b.click(); b.click(); }")


def test_clear_closed_panels_takes_them_out_of_everything_sent_afterwards(held, server):
    held.context.grant_permissions(["clipboard-read", "clipboard-write"])
    _open(held, server)
    held.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    _clear_closed(held)
    # the notice's Undo (it stays ten seconds) brings them back with the others
    held.locator(".notification-action", has_text="Undo").click()
    until(held, "() => 'widget-thing-9' in window.sessionManager.captureView().layout.panelConfigs")
    until(held, "() => !!window.PanelManager.getPanel('gene-plot-D')")
    assert _live(held) == KEPT
    held.wait_for_selector(".clear-closed-panels-btn:not([disabled])", state="attached")
    # the address is written a moment after a change: wait for Undo's write, or the first clear's address is read below
    until(held, ADDRESS_HAS, NEWER)
    _clear_closed(held)
    none = dict.fromkeys(KEPT)
    until(held, "async (id) => !(await (%s)(id))" % ADDRESS_HAS, NEWER)
    assert _closed_configs(_from_link(held.evaluate("() => location.href"))) == none, "the address"   # page.url lags a replaceState
    assert _closed_configs(_save_and_read(held, server, f"cleared-{uuid.uuid4().hex[:8]}")["view"]) == none, "a saved set"
    # the clear's notice lies over the toolbar, and a pointer on it keeps it there
    held.locator(".notification-action").evaluate_all("els => els.forEach(e => e.closest('.notification').remove())")
    held.click("#btn-share-link")
    held.wait_for_function("() => navigator.clipboard.readText().then(t => t.includes('#view='))")
    assert _closed_configs(_from_link(held.evaluate("() => navigator.clipboard.readText()"))) == none, "a copied link"


def test_add_to_current_panels_keeps_them_and_brings_the_sets_own(held, server):
    _open(held, server)
    name = f"carry-add-{uuid.uuid4().hex[:8]}"
    _save_and_read(held, server, name)
    added = held.evaluate("(n) => window.sessionManager.loadSession(n, {mode: 'add'})", name)
    assert added["status"] == "success", added
    configs = held.evaluate("() => window.sessionManager.captureView().layout.panelConfigs")
    assert {k: configs.get(k) for k in KEPT} == KEPT, "what was there stays"
    newer = [c for i, c in configs.items() if i.startswith("widget-thing-")]
    assert len(newer) == 2 and all(c["futureField"] == KEPT[NEWER]["futureField"] for c in newer), newer


# ------------------------------------------------------------------ they are the view's own

OTHER = "gadget-thing-1"      # view B's own panel of a type not known here
KEPT_B = {OTHER: {"id": OTHER, "title": "Of view B", "n": 2}}


def _on_store(two_stores, store, panels, table):
    """The link to a view on `store`: one open cell table and `panels` closed."""
    cfg = {table: {"id": table, "title": table, "columns": [CT]}, **panels}
    enc = base64.urlsafe_b64encode(json.dumps(_view([table], cfg)).encode()).decode().rstrip("=")
    return _on(two_stores, store).split("#")[0] + "#view=" + enc


def _unlisted(page):
    """The ids of the panels of unknown types the view holds now."""
    ids = page.evaluate("() => Object.keys(window.sessionManager.captureView().layout.panelConfigs)")
    return sorted(i for i in ids if i in (NEWER, OTHER))


def _arrive(page, table):
    page.wait_for_selector(f".tile[data-tile-id='{table}'] table", timeout=30000)
    until(page, "async () => (await window.annzarroHeadless.settled([], {timeoutMs: 30000})).ok")


@pytest.fixture
def view_a(page, two_stores):
    """View A open on the first of two datasets, beside a saved panel set of view B."""
    page.add_init_script("try { localStorage.setItem('annzarro.linkConfirm', 'off'); } catch (e) {}")
    name = f"view-b-{uuid.uuid4().hex[:8]}"
    page.goto(_on_store(two_stores, "fixture_small.zarr", KEPT_B, "cell-table-950"))
    _arrive(page, "cell-table-950")
    assert page.evaluate("(n) => window.sessionManager.saveSession(n)", name)["status"] == "success"
    page.goto(two_stores.split("?")[0])
    page.goto(_on_store(two_stores, "fixture_small.zarr", {NEWER: KEPT[NEWER]}, "cell-table-900"))
    _arrive(page, "cell-table-900")      # a reload while the view is drawn holds it back, as after a tab that died
    page.reload()
    _arrive(page, "cell-table-900")
    assert _unlisted(page) == [NEWER]
    page.azSetB, page.azServer = name, two_stores
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    return page


def _open_link(page, url, then):
    _paste_link(page, url)
    page.click("#open-link-open")
    _arrive(page, then)


def test_a_loaded_set_or_link_brings_its_own_and_back_returns_the_earlier_ones(view_a, two_stores):
    page = view_a
    assert page.evaluate("(n) => window.sessionManager.loadSession(n)", page.azSetB)["status"] == "success"
    _arrive(page, "cell-table-950")
    assert _unlisted(page) == [OTHER], "A's are not in B"
    base = two_stores.split("?")[0].rstrip("/")
    name = f"after-b-{uuid.uuid4().hex[:8]}"
    saved = _save_and_read(page, two_stores, name)["view"]["layout"]["panelConfigs"]
    assert OTHER in saved and NEWER not in saved, f"B's saved set ({base})"
    page.click("#btn-share-link")
    page.wait_for_function("() => navigator.clipboard.readText().then(t => t.includes('#view='))")
    link = _from_link(page.evaluate("() => navigator.clipboard.readText()"))["layout"]["panelConfigs"]
    assert OTHER in link and NEWER not in link, "B's link"
    page.click("#view-undo")
    _arrive(page, "cell-table-900")
    until(page, "(i) => i in window.sessionManager.captureView().layout.panelConfigs", NEWER)
    assert _unlisted(page) == [NEWER], "Back"
    page.click("#view-redo")
    _arrive(page, "cell-table-950")
    assert _unlisted(page) == [OTHER], "Forward"
    # a link opened in the page is a view arriving too
    _open_link(page, _on_store(two_stores, "fixture_small.zarr", {NEWER: KEPT[NEWER]}, "cell-table-960"), "cell-table-960")
    assert _unlisted(page) == [NEWER]


def test_the_same_dataset_again_keeps_them_and_another_dataset_empties_them(view_a, two_stores):
    page = view_a
    path = page.evaluate("() => new URLSearchParams(location.search).get('dataset_path')")
    page.evaluate("(p) => window.annzarro.openDataset(p)", path)
    assert _unlisted(page) == [NEWER], "the same dataset opened again"
    page.reload()
    _arrive(page, "cell-table-900")
    assert _unlisted(page) == [NEWER], "a reload"
    page.evaluate("(p) => window.annzarro.openDataset(p)", path.replace("fixture_small", "other_small"))
    _arrive(page, "cell-table-900")
    assert _unlisted(page) == []


def test_a_link_overtaken_while_its_dataset_loads_has_replaced_nothing(view_a):
    page = view_a
    path = page.evaluate("() => new URLSearchParams(location.search).get('dataset_path')")
    held = []
    page.route(lambda url: "other_small" in url and "/api/v1/data/" in url and "structure" in url,
               lambda route: held.append(route))
    with page.expect_request(lambda r: "other_small" in r.url and "structure" in r.url):
        _paste_link(page, _on_store(page.azServer, "other_small.zarr", KEPT_B, "cell-table-950"))
        page.click("#open-link-open")
    page.evaluate("(p) => window.annzarro.openDataset(p)", path)       # the open dataset again: the link is given up
    for route in held:
        route.continue_()
    until(page, "async () => (await window.annzarroHeadless.settled([], {timeoutMs: 30000})).ok")
    configs = page.evaluate("() => Object.keys(window.sessionManager.captureView().layout.panelConfigs)")
    assert "cell-table-950" not in configs, "the link built nothing"
    assert _unlisted(page) == [NEWER]


def test_a_plot_filtered_by_a_table_switched_off_keeps_its_filter_and_says_why(page, server):
    """It was drawn whole, its filter rewritten to None without a word, and saved like that."""
    page.route("**/api/v1/policy/effective*", lambda route: route.fulfill(
        status=200, body=json.dumps({"version": "v1", "values": {"panel.cell-table.enabled": False}}),
        headers={"Content-Type": "application/json", "X-AnnZarro-Policy": "v1"}))
    page.goto(_link(server))
    until(page, f"() => (({SHOWN})()?.unresolved || '').includes('switched off')")
    shown = page.evaluate(SHOWN)
    assert (shown["filter"], shown["xs"], shown["notice"]) == ("cell-table-A", 0, True), shown
    saved = _save_and_read(page, server, f"off-{uuid.uuid4().hex[:8]}")["view"]["layout"]["panelConfigs"]
    assert saved["cell-plot-B"]["tableFilter"] == "cell-table-A"
    assert saved["cell-table-A"]["searchText"] == CLOSED["cell-table-A"]["searchText"]
    page.select_option(f"{B} select.table-filter-select", "none")
    until(page, f"() => ({SHOWN})().xs > 0")
    assert page.evaluate("() => window.sessionManager.captureView().layout.panelConfigs['cell-plot-B'].tableFilter") == "none"


def test_an_analysis_keeps_its_source_table_of_a_type_not_available_here(page, server):
    """It took another table by itself, showed that table's genes as its own, and saved it so."""
    gs, other = "gene-set-G", "gene-table-H"
    cfgs = {gs: {"id": gs, "tableFilter": NEWER}, other: {"id": other, "title": "Another table"}, NEWER: KEPT[NEWER]}
    page.goto(_url(server.split("?")[0].rstrip("/"), _view([gs, other], cfgs)))
    chosen = f".tile[data-tile-id=\"{gs}\"] select[id^=gs-source-]"
    said = f"() => (document.querySelector('.tile[data-tile-id=\"{gs}\"]')?.innerText || '').includes('switched off or not available')"
    until(page, said)
    until(page, "() => (window.sessionManager.restoreMarker()?.hold || 0) === 0")
    saved = "() => window.sessionManager.captureView().layout.panelConfigs['gene-set-G'].tableFilter"
    assert page.evaluate(saved) == NEWER
    assert page.eval_on_selector(chosen, "s => [s.value, s.selectedOptions[0].textContent]") == [NEWER, KEPT[NEWER]["title"]]
    page.select_option(chosen, other)
    assert page.evaluate(saved) == other
    assert not page.evaluate(said)


def test_an_analysis_keeps_a_source_the_view_came_without(page, server):
    """A view naming a table it does not hold: analyzing the first table there is would answer for other genes."""
    gs, other, gone = "gene-set-G", "gene-table-H", "gene-table-999"
    cfgs = {gs: {"id": gs, "tableFilter": gone}, other: {"id": other, "title": "Another table"}}
    page.goto(_url(server.split("?")[0].rstrip("/"), _view([gs, other], cfgs)))
    tile = f".tile[data-tile-id=\"{gs}\"]"
    said = f"() => (document.querySelector('{tile}')?.innerText || '').includes('is not in this view')"
    until(page, said)
    until(page, "async () => (await window.annzarroHeadless.settled([], {timeoutMs: 30000})).ok")
    saved = "() => window.sessionManager.captureView().layout.panelConfigs['gene-set-G'].tableFilter"
    assert page.evaluate(saved) == gone and page.evaluate(said)
    chosen = f"{tile} select[id^=gs-source-]"
    assert page.eval_on_selector(chosen, "s => s.value") == gone
    page.select_option(chosen, other)
    assert page.evaluate(saved) == other and not page.evaluate(said)
    # one that was there and is removed: the next one is followed, and said
    page.select_option(chosen, other)
    page.evaluate("() => { window.PanelManager.createPanelNextTo('gene-table', 'gene-set-G'); }")
    until(page, f"() => document.querySelectorAll('{chosen.replace(chr(39), '')} option').length === 2")
    page.evaluate("(id) => window.PanelManager.deletePanel(id) && null", other)      # as Close and delete does
    until(page, f"() => (document.querySelector('{tile}')?.innerText || '').includes('following the next one')")
    assert page.evaluate(saved) not in (other, gone)


def test_back_to_a_view_without_its_filtering_table_draws_no_cell_again(page, server):
    """The same view by a link opened in the page and by a step of the history."""
    page.goto(_link(server))
    _wait_plot(page)
    alone = _view(["cell-plot-B"], {"cell-plot-B": {**_link_plot(), "tableFilter": "cell-table-77"}})
    _paste_link(page, _url(server.split("?")[0].rstrip("/"), alone))
    page.click("#open-link-open")
    until(page, f"() => (({SHOWN})()?.unresolved || '').includes('not in this view')")
    assert (page.evaluate(SHOWN)["filter"], page.evaluate(SHOWN)["xs"]) == ("cell-table-77", 0)
    page.click("#view-undo")
    # its table is in that view (closed, so the plot may still wait for it to be built)
    until(page, f"() => {{ const s = ({SHOWN})(); return s?.filter === 'cell-table-A' && !(s.unresolved || '').includes('not in this view'); }}")
    page.click("#view-redo")
    until(page, f"() => (({SHOWN})()?.unresolved || '').includes('not in this view')")
    assert (page.evaluate(SHOWN)["filter"], page.evaluate(SHOWN)["xs"]) == ("cell-table-77", 0)
