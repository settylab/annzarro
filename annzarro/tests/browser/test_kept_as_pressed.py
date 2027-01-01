"""What Save, Copy and Share link keep is the view of the press, for the dataset of the press, whatever is on screen when they are done.

Right after a large dataset is opened they wait for its fingerprint, three seconds at the most. The user closes the dialog, pastes a link,
takes a step back with Undo or closes a panel in that time.

Chromium and WebKit. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import re
import urllib.parse
import urllib.request

import pytest

from annzarro.tests.browser.loading_helpers import OPEN_TILES, make_link, start_server
from annzarro.tests.browser.test_back_ends_the_load import _Held, page  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_view_undo import _paste_link
from annzarro.tests.core.panel_sets_store import make_store, sample_set
from annzarro.tests.ui_helpers import wait_for_open

TILES_OF = "async (view) => (await import('/static/js/utils/deeplink.js')).collectTileIds(view.layout.hierarchy || []).sort()"
VIEW_OF = "async (payload) => (await import('/static/js/utils/deeplink.js')).decodeViewPayload(payload)"
CLOSED = "() => document.getElementById('session-modal').offsetParent === null && !document.querySelector('.modal-backdrop')"
OPENED = "(name) => window.annzarro.getDataset().status === 'open' && window.annzarro.getDataset().path.endsWith(name)"
COPIED = "Object.defineProperty(navigator, 'clipboard', { value: { writeText: async (t) => { window.__copied = t; } } });"
PRESSED = ["cell-plot-A", "gene-plot-B"]
BUTTON = "#btn-confirm-session"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: make_store("v2", d, {"QC": sample_set("QC")}, name="atlas"))
    yield root, data
    proc.terminate()
    proc.wait(10)


def _store(root, name):
    """The good set of that name, which the user says yes to replacing."""
    body = {"name": name, "dataset": "good.zarr", "panelConfigs": {}, "overwrite": True}
    request = urllib.request.Request(f"{root}/api/v1/sessions/save", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Origin": root}, method="POST")
    urllib.request.urlopen(request, timeout=30).close()


def _large(page, store):  # noqa: F811
    """`store` answers as a large dataset does: at once, its fingerprint still being worked out. From `held.hold("save", ...)` on, the wait
    of a save (wait=3) is the test's to end."""
    held = _Held(page)

    def pending(route):
        url = urllib.parse.unquote(route.request.url)
        if store not in url or ("save" in held.match and "wait=3" in url):
            route.fallback()
            return
        reply = route.fetch()
        route.fulfill(response=reply, json={**reply.json(), "status": "pending"})
    page.route("**/data/fingerprint*", pending)
    return held


def _arm(held, store):
    held.hold("save", lambda url: "/data/fingerprint" in url and store in url and "wait=3" in url)


def _three_then_two(page, server):  # noqa: F811
    root, data = server
    page.add_init_script(COPIED)
    held = _large(page, "fixture_small")
    page.goto(make_link(root, data / "fixture_small.zarr"))
    wait_for_open(page)
    page.wait_for_function(f"() => ({OPEN_TILES})().length === 3", timeout=30000)
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    page.locator(".tile-container .tile[data-tile-id='cell-table-C'] .tile-close").click()
    page.wait_for_function(f"() => ({OPEN_TILES})().length === 2", timeout=30000)
    page.wait_for_function("() => document.getElementById('view-undo').getAttribute('aria-disabled') !== 'true'", timeout=30000)
    assert sorted(page.evaluate(OPEN_TILES)) == PRESSED
    return held


def _open_the_other(page, server):  # noqa: F811
    root, data = server
    _paste_link(page, make_link(root, data / "other_small.zarr", ["cell-plot-A"]))
    page.click("#open-link-open")
    page.wait_for_function(OPENED, arg="other_small.zarr", timeout=30000)


def _meanwhile(page, server, then):  # noqa: F811
    if then == "another dataset":
        _open_the_other(page, server)
    elif then == "Undo":
        page.click("#view-undo")
        page.wait_for_function(f"() => ({OPEN_TILES})().length === 3", timeout=30000)
    elif then == "a panel closed":
        page.locator(".tile-container .tile[data-tile-id='gene-plot-B'] .tile-close").click()
        page.wait_for_function(f"() => ({OPEN_TILES})().length === 1", timeout=30000)


def _escape(page):  # noqa: F811
    page.keyboard.press("Escape")
    page.wait_for_function(CLOSED, timeout=30000)


THEN = pytest.mark.parametrize("then", ["nothing", "another dataset", "Undo", "a panel closed"])


@THEN
def test_a_set_on_this_server_is_replaced_by_the_view_of_the_press(page, server, then):  # noqa: F811
    name = "kept_" + then.replace(" ", "_") + "_" + page.context.browser.browser_type.name
    _store(server[0], name)
    held = _three_then_two(page, server)
    page.click("#btn-save-session")
    page.locator("#session-name").wait_for(state="visible", timeout=30000)
    page.fill("#session-name", name)
    page.click(BUTTON)
    page.wait_for_function("() => { const b = document.getElementById('btn-confirm-session'); return b.textContent === 'Overwrite' && b.getAttribute('aria-disabled') !== 'true'; }",
                           timeout=30000)
    _arm(held, "fixture_small")
    page.click(BUTTON)
    held.wait("save")
    _escape(page)
    _meanwhile(page, server, then)
    with page.expect_response(lambda r: "/sessions/save" in r.url, timeout=30000) as answer:
        held.release("save")
    assert answer.value.status == 200
    with urllib.request.urlopen(f"{server[0]}/api/v1/sessions/load?name={name}", timeout=30) as reply:
        kept = json.loads(reply.read())
    assert (kept["dataset"], page.evaluate(TILES_OF, kept["view"])) == ("fixture_small.zarr", PRESSED)
    assert (kept["view"]["store"]["path"], bool(kept["view"]["store"]["fp"].get("cells"))) == ("fixture_small.zarr", True)


@THEN
def test_a_file_holds_the_view_of_the_press(page, server, then):  # noqa: F811
    held = _three_then_two(page, server)
    page.click("#btn-save-session")
    page.locator("#session-name").wait_for(state="visible", timeout=30000)
    page.check("#save-dest-file")
    page.fill("#session-name", "to a file")
    _arm(held, "fixture_small")
    page.click(BUTTON)
    held.wait("save")
    _escape(page)
    _meanwhile(page, server, then)
    with page.expect_download(timeout=30000) as answer:
        held.release("save")
    with open(answer.value.path(), encoding="utf-8") as f:
        kept = json.load(f)
    assert (kept["dataset"], page.evaluate(TILES_OF, kept["view"]), kept["view"]["store"]["path"]) == ("fixture_small.zarr", PRESSED, "fixture_small.zarr")


@THEN
def test_a_copied_link_opens_the_view_of_the_press(page, server, then):  # noqa: F811
    held = _three_then_two(page, server)
    _arm(held, "fixture_small")
    page.click("#btn-share-link")
    held.wait("save")
    _meanwhile(page, server, then)
    held.release("save")
    page.wait_for_function("() => window.__copied", timeout=30000)
    link = page.evaluate("() => window.__copied")
    view = page.evaluate(VIEW_OF, re.search("#view=(.*)", link).group(1))
    path = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)["dataset_path"][0]
    assert (path, page.evaluate(TILES_OF, view), view["store"]["path"]) == ("fixture_small.zarr", PRESSED, "fixture_small.zarr")


@pytest.mark.parametrize("then", ["nothing", "another dataset"])
def test_a_copy_of_a_set_in_a_dataset_is_kept_for_that_dataset(page, server, then):  # noqa: F811
    """Over a set of that name, which the user says yes to replacing."""
    root, data = server
    _store(root, "QC")
    held = _large(page, "atlas")
    page.goto(make_link(root, data / "atlas.zarr", ["cell-plot-A"]))
    wait_for_open(page)
    page.click("#btn-load-session")
    card = page.locator("#session-modal .dataset-set-card[data-set-key='QC']")
    card.wait_for(state="visible", timeout=30000)
    card.locator(".session-load-copy").click()
    yes = card.locator(".session-card-ask button:not([aria-disabled='true'])", has_text="Overwrite")
    yes.wait_for(state="visible", timeout=30000)
    _arm(held, "atlas")
    yes.click()
    held.wait("save")
    _escape(page)
    _meanwhile(page, server, then)
    with page.expect_response(lambda r: "/sessions/save" in r.url, timeout=30000) as answer:
        held.release("save")
    assert answer.value.status == 200
    with urllib.request.urlopen(f"{root}/api/v1/sessions/load?name=QC", timeout=30) as reply:
        kept = json.loads(reply.read())
    assert (kept["dataset"], kept["view"]["store"]["path"]) == ("atlas.zarr", "atlas.zarr")


@pytest.fixture(scope="module")
def writing_server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, extra_args=("--allow-dataset-writes",))
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.mark.parametrize("then", ["nothing", "Back"])
def test_a_set_in_a_dataset_is_the_view_of_the_press(page, writing_server, then):  # noqa: F811
    """The dialog stays open, and the browser's Back opens the dataset before under it."""
    root, data = writing_server
    name = f"{then} {page.context.browser.browser_type.name}"
    held = _large(page, "fixture_small")
    page.goto(make_link(root, data / "other_small.zarr", ["cell-plot-A"]))
    wait_for_open(page)
    _paste_link(page, make_link(root, data / "fixture_small.zarr", PRESSED))
    page.click("#open-link-open")
    page.wait_for_function(OPENED, arg="fixture_small.zarr", timeout=30000)
    page.wait_for_function(f"() => ({OPEN_TILES})().length === 2", timeout=30000)
    page.click("#btn-save-session")
    page.wait_for_function("() => !document.getElementById('save-dest-dataset').disabled", timeout=30000)
    page.check("#save-dest-dataset")
    page.fill("#session-name", name)
    page.wait_for_function("() => !document.getElementById('btn-confirm-session').disabled", timeout=30000)
    page.click(BUTTON)
    page.wait_for_selector("#dataset-save-ask .dataset-save-go:not([aria-disabled='true'])", timeout=30000)
    _arm(held, "fixture_small")
    page.click("#dataset-save-ask .dataset-save-go")
    held.wait("save")
    if then == "Back":
        page.evaluate("() => history.back()")
        page.wait_for_function(OPENED, arg="other_small.zarr", timeout=30000)
        page.wait_for_function(f"() => ({OPEN_TILES})().length === 1", timeout=30000)
    with page.expect_response(lambda r: "/panel-sets/save" in r.url, timeout=30000) as answer:
        held.release("save")
    assert answer.value.status == 200
    query = urllib.parse.urlencode({"dataset_path": str(data / "fixture_small.zarr"), "key": name})
    with urllib.request.urlopen(f"{root}/api/v1/dataset/panel-sets/load?{query}", timeout=30) as reply:
        kept = json.loads(reply.read())
    sent = answer.value.request.post_data_json["set"]          # what is stored names no path
    assert (page.evaluate(TILES_OF, kept.get("set", kept)["view"]), sent["dataset"], sent["view"]["store"]["path"]) == (PRESSED, "fixture_small.zarr", "fixture_small.zarr")


def test_the_autosave_waits_for_nothing(page, server):  # noqa: F811
    """It takes the view and writes it in one go: the view of its moment, with the fingerprint still being worked out."""
    held = _three_then_two(page, server)
    _arm(held, "fixture_small")
    assert page.evaluate("async () => (await window.sessionManager.saveToLocalStorage()).status") == "success"
    kept = json.loads(page.evaluate("() => localStorage.getItem('annzarro_autosave:' + sessionStorage.getItem('annzarro_window'))"))
    assert (kept["dataset"], page.evaluate(TILES_OF, kept["view"]), held.routes["save"]) == ("fixture_small.zarr", PRESSED, [])
