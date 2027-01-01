"""A view is applied only when its dataset is open.

A store may answer the look for it and then fail to load (a damaged array, a dropped mount, a server error). A link, a
panel set, Back or Forward to such a store leaves the page as it was: its panels, the address, the place in the history and the
closed panels stay, and "Dataset not opened" is all that is said. The same holds for a view another one overtook while its
dataset loaded.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing
Playwright is an error.
"""
import base64
import json
import os
import urllib.parse
import uuid

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_panel_set_loads_closed import _on, server  # noqa: E402,F401
from annzarro.tests.browser.test_restore_closed_panels import _view  # noqa: E402
from annzarro.tests.browser.test_view_undo import _paste_link  # noqa: E402

A, B = "fixture_small.zarr", "other_small.zarr"
TA, TB = "cell-table-900", "cell-table-950"
CT = {"type": "obs", "key": "cell_type", "column": ""}
SETTLED = """async () => window.annzarro.getDataset().status !== 'opening'
    && (await window.annzarroHeadless.settled([], {timeoutMs: 30000})).ok"""
FAILED = ".notification:has-text('Dataset not opened')"

SEEN = """() => ({
    tiles: [...document.querySelectorAll('.tile-container .tile[data-tile-id]')].map(t => t.dataset.tileId),
    dataset: window.annzarro.getDataset().path?.split('/').pop() ?? null,
    address: (new URLSearchParams(location.search).get('dataset_path') || '').split('/').pop(),
    entries: history.length, at: history.state?.azIdx ?? 0,
    held: Object.keys(window.sessionManager.captureView().layout.panelConfigs).sort(),
    notices: [...document.querySelectorAll('.notification .notification-title')].map(e => e.textContent.trim()),
    inert: [...document.querySelectorAll('#tile-container, .focus-col, #btn-save-session, #btn-share-link')].some(e => e.inert),
})"""


def _link(server, store, table):
    cfg = {table: {"id": table, "title": table, "columns": [CT]}}
    enc = base64.urlsafe_b64encode(json.dumps(_view([table], cfg)).encode()).decode().rstrip("=")
    return _on(server, store).split("#")[0] + "#view=" + enc


class Stores:
    """What each store's structure request does: answer, fail, or wait until released."""

    def __init__(self, page):
        self.page, self.how, self.waiting = page, {}, []
        page.route(lambda url: "/api/v1/data/dataset_structure" in url, self._route)

    def _route(self, route):
        url = urllib.parse.unquote(route.request.url)
        how = next((h for store, h in self.how.items() if store in url), None)
        if how == "fail":
            route.fulfill(status=500, content_type="application/json", body=json.dumps({"error": "unreadable"}))
        elif how == "hold":
            self.waiting.append(route)
        else:
            route.continue_()

    def release(self, fail=False):
        for route in self.waiting:
            if fail:
                route.fulfill(status=500, content_type="application/json", body=json.dumps({"error": "unreadable"}))
            else:
                route.continue_()
        self.waiting.clear()

    def forget(self):
        """As after the replies held in the page have expired."""
        self.page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 1000})
            page.add_init_script("try { localStorage.setItem('annzarro.linkConfirm', 'off'); } catch (e) {}")
            page.stores = Stores(page)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            assert not errors, errors
        finally:
            browser.close()


def _arrived(page, table):
    page.wait_for_selector(f".tile[data-tile-id='{table}'] table", timeout=30000)
    until(page, SETTLED)


def _open_a(page, server):
    page.goto(_link(server, A, TA))
    _arrived(page, TA)
    until(page, "() => location.hash.startsWith('#view=z1.')")


def _open_link(page, url):
    _paste_link(page, url)
    page.click("#open-link-open")


def _seen(page):
    seen = page.evaluate(SEEN)
    seen["notices"] = [n for n in seen["notices"] if n]
    return seen


def _stayed(page, before):
    """The page as it was, and the one notice."""
    page.wait_for_selector(FAILED, timeout=30000)
    until(page, SETTLED)
    after = _seen(page)
    assert after["notices"] == ["Dataset not opened"], after
    # the entry of the view that did not open is left ahead, as Forward
    assert {**after, "notices": [], "entries": 0} == {**before, "notices": [], "entries": 0}
    # the table is still the old dataset's, drawn
    assert page.locator(f".tile[data-tile-id='{TA}'] table tbody tr").count() > 1


def test_a_link_opened_in_the_page(page, server):
    _open_a(page, server)
    before = _seen(page)
    page.stores.how[B] = "fail"
    _open_link(page, _link(server, B, TB))
    _stayed(page, before)


def test_a_panel_set_of_another_dataset(page, server):
    name = f"set-b-{uuid.uuid4().hex[:8]}"
    page.goto(_link(server, B, TB))
    _arrived(page, TB)
    assert page.evaluate("(n) => window.sessionManager.saveSession(n)", name)["status"] == "success"
    page.goto(server.split("?")[0])
    _open_a(page, server)
    page.reload()
    _arrived(page, TA)
    before = _seen(page)
    page.stores.how[B] = "fail"
    result = page.evaluate("(n) => window.sessionManager.loadSession(n)", name)
    assert result["status"] != "success", result
    _stayed(page, before)


def test_a_link_at_the_start_says_so_and_keeps_the_address(page, server):
    page.stores.how[B] = "fail"
    url = _link(server, B, TB)
    page.goto(url)
    page.wait_for_selector(FAILED, timeout=30000)
    until(page, "() => !!window.annzarroHeadless")
    until(page, SETTLED)
    seen = _seen(page)
    assert seen["tiles"] == [] and seen["held"] == [] and seen["dataset"] is None, seen
    assert seen["notices"] == ["Dataset not opened"], seen
    assert seen["address"] == B and "#view=" in page.evaluate("() => location.href"), "a reload tries again"
    assert seen["entries"] == 2 and seen["at"] == 0, "nothing moved"
    assert page.text_content("#cell-count").strip() == "No dataset loaded"
    page.stores.how.clear()
    page.reload()
    _arrived(page, TB)


def test_back_and_forward_to_a_dataset_that_fails_go_back_where_they_were(page, server):
    _open_a(page, server)
    _open_link(page, _link(server, B, TB))
    _arrived(page, TB)
    page.wait_for_selector(".notification:has-text('Link opened')")
    page.locator(".notification").evaluate_all("els => els.forEach(e => e.remove())")
    until(page, "() => !document.querySelector('[data-axis-controls=\"loading\"]')")
    on_b = _seen(page)
    page.stores.forget()
    page.stores.how[A] = "fail"
    page.click("#view-undo")
    page.wait_for_selector(FAILED, timeout=30000)
    until(page, "(at) => (history.state?.azIdx ?? 0) === at", on_b["at"])
    until(page, SETTLED)
    after = _seen(page)
    assert after["notices"] == ["Dataset not opened"], after
    assert {**after, "notices": []} == {**on_b, "notices": []}, "as on B"

    # Back works once A can be read again, and Forward is still there
    page.stores.how.clear()
    page.locator(".notification").evaluate_all("els => els.forEach(e => e.remove())")
    page.click("#view-undo")
    _arrived(page, TA)
    until(page, "() => document.getElementById('view-redo').getAttribute('aria-disabled') === 'false'")
    on_a = _seen(page)

    page.stores.forget()
    page.stores.how[B] = "fail"
    page.click("#view-redo")
    page.wait_for_selector(FAILED, timeout=30000)
    until(page, "(at) => (history.state?.azIdx ?? 0) === at", on_a["at"])
    until(page, SETTLED)
    after = _seen(page)
    assert {**after, "notices": []} == {**on_a, "notices": []}, "as on A"
    page.stores.how.clear()
    page.locator(".notification").evaluate_all("els => els.forEach(e => e.remove())")
    page.click("#view-redo")
    _arrived(page, TB)


@pytest.mark.parametrize("forward", ["at once", "once the view before stands"])
def test_back_and_forward_while_a_link_loads_whose_dataset_then_fails(page, server, forward):
    """The user opens a link, presses Back and Forward while its dataset is read, and then the dataset cannot be read: the address names the view on
    screen. Forward before that view stood leaves the link's entry, which holds the view on screen then."""
    _open_a(page, server)
    _open_link(page, _link(server, B, TB))
    _arrived(page, TB)
    page.wait_for_selector(".notification:has-text('Link opened')")
    page.locator(".notification").evaluate_all("els => els.forEach(e => e.remove())")
    until(page, "() => !document.querySelector('[data-axis-controls=\"loading\"]')")
    on_b = _seen(page)
    page.stores.forget()
    page.stores.how[A] = "hold"
    with page.expect_request(lambda r: A in r.url and "structure" in r.url):
        _open_link(page, _link(server, A, "cell-table-960"))
    at = "(at) => (history.state?.azIdx ?? 0) === at"
    until(page, at, on_b["at"] + 1)
    page.evaluate("() => history.back()")
    until(page, at, on_b["at"])
    if forward != "at once":
        until(page, SETTLED)
        page.stores.forget()
    page.evaluate("() => history.forward()")
    until(page, at, on_b["at"] + 1)
    page.stores.how[A] = "fail"
    page.stores.release(fail=True)
    page.wait_for_selector(FAILED, timeout=30000)
    until(page, SETTLED)
    until(page, "(name) => location.search.includes(name)", on_b["address"])       # AT THE QUESTION: the address names what the page shows
    if forward != "at once":
        until(page, at, on_b["at"])
    after, free = _seen(page), {"notices": [], "entries": 0, "at": 0}
    print("AFTER", after, "BEFORE THE LINK", on_b)
    assert {**after, **free} == {**on_b, **free}, "the view before the link stands"
    page.stores.how.pop(A)
    page.evaluate("() => history.back()")
    until(page, "([at, name]) => (history.state?.azIdx ?? 0) === at && location.search.includes(name)", [after["at"] - 1, on_b["address"] if forward == "at once" else A])


def test_a_second_link_during_the_load_is_the_only_one_applied(page, server):
    _open_a(page, server)
    page.stores.how[B] = "hold"
    with page.expect_request(lambda r: B in r.url and "structure" in r.url):
        _open_link(page, _link(server, B, TB))
    until(page, "() => document.getElementById('tile-container').inert")
    assert _seen(page)["tiles"] == [TA], "the old view stands while the other dataset is read"
    saved = page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    assert saved["status"] == "skipped", ("the old panels would be kept under the new dataset", saved)
    assert not page.evaluate("async () => (await window.annzarroHeadless.settled([], {timeoutMs: 500})).ok")
    _open_link(page, _link(server, A, "cell-table-960"))
    _arrived(page, "cell-table-960")
    page.stores.release()
    until(page, SETTLED)
    seen = _seen(page)
    assert seen["tiles"] == ["cell-table-960"] and TB not in seen["held"], seen
    assert seen["dataset"] == A and not seen["inert"], seen


def test_another_dataset_chosen_during_the_load(page, server):
    _open_a(page, server)
    before = _seen(page)
    page.stores.how[B] = "hold"
    with page.expect_request(lambda r: B in r.url and "structure" in r.url):
        _open_link(page, _link(server, B, TB))
    path = urllib.parse.parse_qs(urllib.parse.urlsplit(server).query)["dataset_path"][0]
    page.evaluate("(p) => window.annzarro.openDataset(p)", path)
    page.stores.release()
    until(page, SETTLED)
    seen = _seen(page)
    assert seen["tiles"] == [TA] and seen["held"] == before["held"], seen
    assert seen["dataset"] == A and not seen["inert"], seen


def test_a_view_without_its_dataset_still_opens_and_takes_the_dataset_chosen(page, server):
    """The deliberate ways: a link to a store that is not here opens without data, and the dataset then chosen takes the view."""
    _open_a(page, server)
    _open_link(page, _link(server, "gone_small.zarr", TB))
    page.wait_for_selector(".notification:has-text('Dataset not found')", timeout=30000)
    until(page, "(i) => !!document.querySelector(`.tile[data-tile-id='${i}']`)", TB)
    path = urllib.parse.parse_qs(urllib.parse.urlsplit(server).query)["dataset_path"][0]
    page.evaluate("(p) => window.annzarro.openDataset(p)", path.replace("fixture_small", "other_small"))
    _arrived(page, TB)
    assert _seen(page)["dataset"] == B


def _cells_link(server, subset, table):
    head, enc = _link(server, A, table).split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    return head + "#view=" + base64.urlsafe_b64encode(json.dumps({**view, "subset": subset}).encode()).decode().rstrip("=")


COUNT = "() => document.getElementById('cell-count').textContent.trim()"
FORTY, FIFTY = {"n": 40, "seed": 0}, {"n": 50, "seed": 1}


def _cell_requests(page):
    """The specs of the subset requests, and of the cell reads, the page sends from now on."""
    sent = []

    def note(request):
        url = urllib.parse.urlsplit(request.url)
        if url.path.endswith(("/data/subset", "/data/cells")):
            sent.append((url.path.rsplit("/", 1)[1], urllib.parse.parse_qs(url.query).get("subset", [None])[0]))

    page.on("request", note)
    return sent


@pytest.mark.parametrize("subset", [None, FORTY], ids=["from_all_cells", "from_a_subset"])
def test_a_view_with_other_cells_that_fail_to_load(page, server, subset):
    _open_a(page, server)
    if subset:
        _open_link(page, _cells_link(server, subset, "cell-table-920"))
        _arrived(page, "cell-table-920")
    page.locator(".notification").evaluate_all("els => els.forEach(e => e.remove())")
    until(page, "() => location.hash.startsWith('#view=z1.')")
    before, count, shown = _seen(page), page.evaluate(COUNT), page.evaluate("() => window.annzarro.getDataset().subset")
    page.route("**/api/v1/data/cells?*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "unreadable"}'))
    page.stores.forget()
    _open_link(page, _cells_link(server, FIFTY, TB))
    page.wait_for_selector(FAILED, timeout=30000)
    until(page, SETTLED)
    after = _seen(page)
    assert {**after, "notices": [], "entries": 0} == {**before, "notices": [], "entries": 0}
    assert page.evaluate(COUNT) == count and page.evaluate("() => window.annzarro.getDataset().subset") == shown
    assert page.evaluate("() => [...document.querySelectorAll('#btn-save-session, #btn-share-link')].some(b => b.inert)") is False

    page.unroute("**/api/v1/data/cells?*")
    page.stores.forget()
    sent = _cell_requests(page)
    # what a Refresh and a switch ask for is what they would have asked for without the view
    with page.expect_response(lambda r: "/data/subset?" in r.url):
        page.evaluate("() => document.getElementById('refresh-dataset').click()")
    until(page, "() => !['-', ''].includes(document.getElementById('cell-count').textContent.trim())")
    until(page, SETTLED)
    assert sent == [("subset", json.dumps(subset, separators=(",", ":")) if subset else "auto"),
                    ("cells", json.dumps(subset, separators=(",", ":")) if subset else None)]
    assert page.evaluate(COUNT) == count and page.evaluate("() => window.annzarro.getDataset().subset") == shown
    sent.clear()
    path = urllib.parse.parse_qs(urllib.parse.urlsplit(server).query)["dataset_path"][0]
    with page.expect_response(lambda r: "/data/subset?" in r.url):
        page.evaluate("(p) => window.annzarro.openDataset(p)", path.replace("fixture_small", "other_small"))
    until(page, "() => !['-', ''].includes(document.getElementById('cell-count').textContent.trim())")
    until(page, SETTLED)
    assert sent == [("subset", "auto"), ("cells", None)]


def test_back_to_other_cells_that_fail_to_load(page, server):
    _open_a(page, server)
    _open_link(page, _cells_link(server, FORTY, "cell-table-920"))
    _arrived(page, "cell-table-920")
    page.locator(".notification").evaluate_all("els => els.forEach(e => e.remove())")
    until(page, "() => !document.querySelector('[data-axis-controls=loading]')")
    before, count = _seen(page), page.evaluate(COUNT)
    page.stores.forget()
    page.route("**/api/v1/data/cells?*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "unreadable"}'))
    page.click("#view-undo")
    page.wait_for_selector(FAILED, timeout=30000)
    until(page, "(at) => (history.state?.azIdx ?? 0) === at", before["at"])
    until(page, SETTLED)
    after = _seen(page)
    assert {**after, "notices": []} == {**before, "notices": []} and page.evaluate(COUNT) == count


def test_a_second_opening_that_fails_leaves_the_page_usable(page, server):
    _open_a(page, server)
    before = _seen(page)
    page.stores.how[B] = "hold"
    with page.expect_request(lambda r: B in r.url and "structure" in r.url):
        _open_link(page, _link(server, B, TB))
    page.route("**/api/v1/data/cells?*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "unreadable"}'))
    page.stores.forget()
    _open_link(page, _cells_link(server, FIFTY, TB))
    page.wait_for_selector(FAILED, timeout=30000)
    page.stores.release(fail=True)
    until(page, SETTLED)
    seen = _seen(page)
    assert not seen["inert"] and seen["tiles"] == [TA] and seen["dataset"] == A and seen["held"] == before["held"], seen
    assert page.evaluate("async () => (await window.sessionManager.saveToLocalStorage()).status") == "success"


def test_back_during_the_load_is_the_only_step(page, server):
    _open_a(page, server)
    _open_link(page, _link(server, A, "cell-table-960"))
    _arrived(page, "cell-table-960")
    page.locator(".notification").evaluate_all("els => els.forEach(e => e.remove())")
    at = _seen(page)["at"]
    page.stores.how[B] = "hold"
    with page.expect_request(lambda r: B in r.url and "structure" in r.url):
        _open_link(page, _link(server, B, TB))
    page.evaluate("() => history.back()")
    until(page, "(at) => history.state.azIdx === at", at)
    page.stores.release(fail=True)
    until(page, SETTLED)
    page.wait_for_load_state("networkidle")
    seen = _seen(page)
    assert seen["at"] == at and seen["tiles"] == ["cell-table-960"] and seen["dataset"] == A and not seen["inert"], seen


def test_a_link_from_the_welcome_screen_that_fails_moves_nothing(page, server):
    page.goto(server.split("?")[0])
    until(page, "() => !!window.annzarroHeadless")
    before = _seen(page)
    page.stores.how[B] = "fail"
    _open_link(page, _link(server, B, TB))
    page.wait_for_selector(FAILED, timeout=30000)
    until(page, SETTLED)
    after = _seen(page)
    assert {**after, "notices": []} == {**before, "notices": []}, after


def test_a_reload_during_the_load_opens_the_link(page, server):
    _open_a(page, server)
    page.stores.how[B] = "hold"
    with page.expect_request(lambda r: B in r.url and "structure" in r.url):
        _open_link(page, _link(server, B, TB))
    assert B in page.url, "the address is the new view's from the click"
    page.stores.how.clear()
    page.stores.waiting.clear()
    page.reload()
    _arrived(page, TB)
    assert _seen(page)["dataset"] == B


def test_a_view_without_data_that_overtakes_a_load_takes_input(page, server):
    _open_a(page, server)
    page.stores.how[B] = "hold"
    with page.expect_request(lambda r: B in r.url and "structure" in r.url):
        _open_link(page, _link(server, B, TB))
    _open_link(page, _link(server, "gone_small.zarr", TB))
    page.wait_for_selector(".notification:has-text('Dataset not found')", timeout=30000)
    until(page, "(i) => !!document.querySelector(`.tile[data-tile-id='${i}']`)", TB)
    assert not _seen(page)["inert"], "the view on screen is not the one being read"


def test_the_dataset_open_before_a_view_without_its_own_can_be_chosen_again(page, server):
    _open_a(page, server)
    _open_link(page, _link(server, "gone_small.zarr", TB))
    page.wait_for_selector(".notification:has-text('Dataset not found')", timeout=30000)
    until(page, "(i) => !!document.querySelector(`.tile[data-tile-id='${i}']`)", TB)
    page.evaluate("(p) => window.annzarro.openDataset(p)", urllib.parse.parse_qs(urllib.parse.urlsplit(server).query)["dataset_path"][0])
    _arrived(page, TB)
    state = page.evaluate("() => window.annzarro.getDataset()")
    assert (state["status"], state["label"]) == ("open", A), state
    assert page.text_content("#cell-count").strip() == "200"


HIDDEN = """() => { Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' }); Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
    document.dispatchEvent(new Event('visibilitychange')); }"""
TURNED = """(id) => { const shown = () => !!window.sessionManager.captureView().layout.controlState[id], was = shown();
    window.PanelManager.showControls(id, !was); document.dispatchEvent(new Event('change', { bubbles: true })); return shown() !== was; }"""
#: the page tells its address by itself until it is gone, for not every engine answers a question then; it is hidden once on the way, as when the user looks elsewhere
TELLS_AND_GOES = """() => { const from = performance.now(), here = () => (new URLSearchParams(location.search).get('dataset_path') || '').split('/').pop();
    setInterval(() => console.log('HERE ' + JSON.stringify([Math.round(performance.now() - from), here()])), 100);
    setTimeout(HIDES, 1500); setTimeout(() => location.reload(), 0); }""".replace("HIDES", HIDDEN)
HERE = "() => (new URLSearchParams(location.search).get('dataset_path') || '').split('/').pop()"


@pytest.mark.parametrize("how", ["a link", "a link, and the controls shown or hidden meanwhile", "Back"])
def test_the_address_stays_while_the_page_is_loaded_again(page, server, how):
    """The user opens a view of another dataset and reloads the page while it loads: some browsers end the page's reads at once, long before the new page is there.
    This comes about by itself with every reload that the server takes a moment to answer."""
    _open_a(page, server)
    if how == "Back":
        _open_link(page, _link(server, B, TB))
        _arrived(page, TB)
        page.stores.forget()
    store, table = (A, TA) if how == "Back" else (B, TB)
    page.stores.how[store] = "hold"
    with page.expect_request(lambda r: store in r.url and "structure" in r.url):
        if how != "Back":
            _open_link(page, _link(server, B, TB))
        else:
            page.evaluate("() => { setTimeout(() => history.back(), 0); }")
    assert page.evaluate(HERE) == store, "the case: the address is the new view's"
    if "controls" in how:      # on the view that still stands: a write of the address waits from now on
        assert page.evaluate(TURNED, TA), "the case: the view on screen has changed"
    held = []
    page.route(lambda url: "dataset_path=" in url and "/api/" not in url, lambda route: held.append(route) if route.request.is_navigation_request() else route.fallback())
    said = []

    def told(message):
        """The address went away, or stood past the autosave's next turn."""
        if not message.text.startswith("HERE "):
            return False
        said.append(json.loads(message.text[5:]))
        return said[-1][1] != store or said[-1][0] > 14000
    with page.expect_console_message(told, timeout=60000):      # nothing is asked of the page meanwhile
        page.evaluate(TELLS_AND_GOES)
    assert said[-1][1] == store, f"AT THE QUESTION: the page that goes leaves its address as it is: {said[-1]} (ms after the reload, address)"
    assert held and len(said) > 50, f"the case: the page was asked for again, and the old one went on for all that time: {len(held)}, {len(said)}"
    page.stores.how.clear()
    page.stores.waiting.clear()
    held.pop().continue_()
    _arrived(page, table)
    assert page.evaluate(HERE) == store
