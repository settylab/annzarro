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
    CLOSED, _link, _wait_plot, page, server)

OFF = "gene-set-F"          # its type is switched off by the policy below
NEWER = "widget-thing-9"    # no such type here
KEPT = {
    OFF: {"id": OFF, "title": "Switched off", "tableFilter": "cell-table-A", "params": {"category": "KEGG"}},
    NEWER: {"id": NEWER, "title": "From a newer version", "futureField": {"nested": [1, 2, {"three": None}]}},
}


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
