"""The Load Panel Set dialog by place (design-091-panel-set-places.md sections 3 and 9).

Three sections in order, each with its heading, audience line, count and empty line: In this dataset, On this server (or
computer), In this browser only. The words follow the mode: the desktop app, a server without login, a server with login (the
user's own sets read "Yours"), a site with session-only storage ("In this tab only"). One search filters every section and each
header shows "n of m". Every card has the same five slots in one row, so the icons line up from card to card; a set in the dataset
has Copy in the pin's slot and a Download that writes the document back.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import json
import os
import socket
import threading
import urllib.parse

import pytest

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.core.panel_sets_store import make_store, sample_set
from annzarro.tests.ui_helpers import wait_for_open

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

# runs before the page's own scripts, as the desktop app's preload does
DESKTOP = """(() => {
  const set = () => document.documentElement.setAttribute('data-desktop', '');
  if (document.documentElement) set();
  else new MutationObserver((_, o) => { if (document.documentElement) { o.disconnect(); set(); } }).observe(document, {childList: true});
})()"""
PASSWORD = "pw-for-browser-tests"


def _server_set(home, store, name, owner=None):
    """A saved set of the server, written where the server keeps them."""
    folder = home / "panel-sets"
    folder.mkdir(exist_ok=True)
    doc = sample_set(name, dataset=store, datasetAbs=store, datasetName="atlas.zarr", owner=owner or "local")
    (folder / f"{name}.json").write_text(json.dumps(doc))


def _start(tmp_path_factory, *, sets=True, config=None, server_sets=("alpha", "beta")):
    def prepare(data):
        make_store("v2", data, {"Overview": sample_set("Overview"), "Second": sample_set("Second")} if sets else {},
                   default="Overview" if sets else None, name="atlas")
    root, proc, data = start_server(tmp_path_factory, extra_args=("--allow-dataset-writes",), config=config, prepare=prepare)
    home = data.parent / data.name.replace("data", "home")
    store = str(data / "atlas.zarr")
    for name in server_sets:
        _server_set(home, store, name)
    return root, proc, store


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    root, proc, store = _start(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def empty(tmp_path_factory):
    root, proc, store = _start(tmp_path_factory, sets=False, server_sets=())
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def tab_only(tmp_path_factory):
    root, proc, store = _start(tmp_path_factory, config="site:\n  storage:\n    persistent_convenience: false\n")
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def login(tmp_path_factory):
    from werkzeug.serving import make_server
    from annzarro.server.auth import AuthManager
    from annzarro.server.core import create_app
    base = tmp_path_factory.mktemp("login")
    data = base / "data"
    data.mkdir()
    make_store("v2", data, {"Overview": sample_set("Overview")}, default="Overview", name="atlas")
    manager = AuthManager(user_file=str(base / "users.json"))
    for name in ("alice", "bob"):
        manager.add_user(name, PASSWORD, is_admin=False)
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data), "log_file": str(base / "t.log"),
                      "state_dir": str(base / "state"), "auth_enabled": True, "user_file": str(base / "users.json"),
                      "secret_key": "browser-test"})
    store = str(data / "atlas.zarr")
    folder = base / "state" / "panel-sets"
    folder.mkdir(parents=True, exist_ok=True)
    for name, owner in (("alices-set", "alice"), ("bobs-set", "bob")):
        doc = sample_set(name, dataset=store, datasetAbs=store, datasetName="atlas.zarr", owner=owner)
        (folder / f"{name}.json").write_text(json.dumps(doc))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = make_server("127.0.0.1", port, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}", store
    server.shutdown()
    thread.join(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _page(browser, desktop=False, width=1400):
    ctx = browser.new_context(viewport={"width": width, "height": 1000}, accept_downloads=True)
    if desktop:
        ctx.add_init_script(DESKTOP)
    page = ctx.new_page()
    page.ctx = ctx
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    return page


def _open(page, root, store=None, dialog=True):
    page.goto(f"{root}/" + (f"?dataset_path={urllib.parse.quote(store, safe='/')}" if store else ""))
    if store:
        wait_for_open(page)
    page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
    if dialog:
        _show_dialog(page)


def _show_dialog(page):
    page.click("#btn-load-session")
    page.wait_for_selector("#session-modal.show")
    page.wait_for_function("() => !document.querySelector('#place-server .no-sessions-message') && !document.querySelector('#place-server .spinner-border')", timeout=30000)


def _header(page, place):
    section = page.locator(f"#place-{place}")
    # text_content: the heading is set in capitals by CSS, which inner_text would return
    return {"name": section.locator(".place-name").text_content(), "count": section.locator(".place-count").text_content(),
            "audience": section.locator(".place-audience").text_content()}


def _login(browser, base, user):
    page = _page(browser)
    page.goto(f"{base}/login")
    page.fill("input[name=username]", user)
    page.fill("input[name=password]", PASSWORD)
    page.click("button[type=submit], input[type=submit]")
    page.wait_for_url(lambda url: not url.endswith("/login"))
    return page


def test_the_places_in_order_with_their_words_on_a_server_without_login(plain, browser):
    root, store = plain
    page = _page(browser)
    try:
        _open(page, root, store)
        assert page.evaluate("() => [...document.querySelectorAll('#load-places > section')].map(s => s.dataset.place)") == ["dataset", "server", "browser", "file"]
        assert _header(page, "dataset") == {"name": "In this dataset", "count": "(2)", "audience": "Everyone who opens this dataset"}
        assert "atlas.zarr" in page.locator("#place-dataset .place-title").text_content()
        assert _header(page, "server") == {"name": "On this server", "count": "(2)", "audience": "Anyone who can open this site"}
        assert _header(page, "browser") == {"name": "In this browser only", "count": "(0)",
                                            "audience": "Not shared; kept by this browser on this computer"}
        assert page.locator("#place-server .session-card").count() == 2
        assert page.locator("#place-browser .place-empty").inner_text() == "No earlier session is kept in this browser."
        assert page.locator("#place-server .place-empty").is_hidden() and page.locator("#place-dataset .place-empty").is_hidden()
        assert not page.errors
    finally:
        page.ctx.close()


def test_the_desktop_app_calls_the_server_place_this_computer(plain, browser):
    root, store = plain
    page = _page(browser, desktop=True)
    try:
        _open(page, root, store)
        assert _header(page, "server") == {"name": "On this computer", "count": "(2)", "audience": "Only you"}
        assert page.locator("#place-server .place-title i").get_attribute("class") == "fas fa-desktop"
        copy = page.locator("#place-dataset .dataset-set-card").first.locator(".session-load-copy")
        assert "Copy to this computer" in copy.get_attribute("data-tip")
    finally:
        page.ctx.close()


def test_a_site_with_session_only_storage_says_this_tab(tab_only, browser):
    root, store = tab_only
    page = _page(browser)
    try:
        _open(page, root, store)
        assert _header(page, "browser")["name"] == "In this tab only"
        assert _header(page, "browser")["audience"] == "Not shared; gone when this tab closes"
    finally:
        page.ctx.close()


def test_with_login_the_server_place_is_for_all_users_and_the_users_own_sets_read_yours(login, browser):
    root, store = login
    page = _login(browser, root, "alice")
    try:
        _open(page, root, store)
        assert _header(page, "server") == {"name": "On this server", "count": "(2)", "audience": "All users of this site"}
        owners = {c.get_attribute("data-session-name"): c.locator(".session-card-owner").inner_text().strip()
                  for c in page.locator("#place-server .session-card").all()}
        assert owners == {"alices-set": "Yours", "bobs-set": "bob"}, owners
    finally:
        page.ctx.close()


def test_the_empty_lines_of_each_place(empty, browser):
    root, store = empty
    page = _page(browser)
    try:
        _open(page, root, store)
        assert page.locator("#place-dataset .place-empty").inner_text() == \
            "No panel sets are stored in this dataset. Save Panel Set can store one here."
        assert page.locator("#place-server .place-empty").inner_text() == "No panel sets are saved here yet. Save Panel Set stores one here."
        assert page.locator("#place-browser .place-empty").inner_text() == "No earlier session is kept in this browser."
        assert [_header(page, p)["count"] for p in ("dataset", "server", "browser")] == ["(0)", "(0)", "(0)"]
    finally:
        page.ctx.close()
    page = _page(browser)
    try:
        _open(page, root)                                       # no dataset open
        assert page.locator("#place-dataset .place-empty").inner_text() == "Open a dataset to see the panel sets stored in it."
        assert page.locator("#place-dataset .place-count").text_content() == ""
    finally:
        page.ctx.close()


def test_one_search_filters_every_place_and_each_header_counts_the_matches(plain, browser):
    root, store = plain
    page = _page(browser)
    try:
        _open(page, root, store)
        page.fill("#session-search", "over")
        assert _header(page, "dataset")["count"] == "(1 of 2)"
        assert _header(page, "server")["count"] == "(0 of 2)"
        assert page.locator("#place-server .place-empty").inner_text() == "No match here."
        assert page.locator("#load-search-none").is_hidden()
        assert page.locator("#place-dataset .session-card:visible").count() == 1
        page.fill("#session-search", "zzz")
        assert page.locator("#load-search-none").inner_text() == 'No panel set matches "zzz".'
        assert page.locator("#load-search-none").is_visible()
        page.click("#session-search-clear")
        assert _header(page, "dataset")["count"] == "(2)" and _header(page, "server")["count"] == "(2)"
        assert page.locator("#load-search-none").is_hidden() and page.locator("#place-server .place-empty").is_hidden()
    finally:
        page.ctx.close()


def _boxes(card):
    return card.evaluate("""c => [...c.querySelectorAll('.load-actions .session-load, .load-actions .load-icon-btn')]
        .filter(b => b.getBoundingClientRect().width > 0)
        .map(b => { const r = b.getBoundingClientRect(); const cell = b.closest('.load-slot');
            return {cls: b.className, top: r.top, bottom: r.bottom, left: r.left, slot: cell ? cell.dataset.slot : '1'}; })""")


@pytest.mark.parametrize("width", [1400, 992, 576])
def test_every_card_is_one_row_and_the_slots_line_up_from_card_to_card(plain, browser, width):
    root, store = plain
    page = _page(browser, width=width)
    try:
        _open(page, root, store)
        page.locator("#place-server .load-actions[data-status='ready']").first.wait_for(timeout=30000)
        page.locator("#place-dataset .load-actions[data-status='ready']").first.wait_for(timeout=30000)
        ds = page.locator("#place-dataset .dataset-set-card").first
        sv = page.locator("#place-server .session-card").first
        for card in (ds, sv):
            boxes = _boxes(card)
            assert len({round(b["top"]) for b in boxes}) == 1 and len({round(b["bottom"]) for b in boxes}) == 1, (width, boxes)
        d, s = {b["slot"]: b for b in _boxes(ds)}, {b["slot"]: b for b in _boxes(sv)}
        assert sorted(d) == ["1", "2", "3", "4", "5"] and sorted(s) == ["1", "2", "3", "4", "5"]
        # the cards of one column line their slots up when the cards are as wide
        assert "session-load-copy" in d["2"]["cls"] and "session-load-current" in s["2"]["cls"]
        assert "session-add-closed" in d["3"]["cls"] and "session-add-closed" in s["3"]["cls"]
        assert "session-export" in d["4"]["cls"] and "session-export" in s["4"]["cls"]
        assert "session-delete" in d["5"]["cls"] and "session-delete" in s["5"]["cls"]
        assert all(abs((d[k]["left"] - ds.bounding_box()["x"]) - (s[k]["left"] - sv.bounding_box()["x"])) < 1.5 for k in "2345"), (d, s)
    finally:
        page.ctx.close()


def test_download_on_a_set_in_the_dataset_writes_the_document_back_and_copy_lands_on_the_server(plain, browser):
    root, store = plain
    page = _page(browser)
    try:
        _open(page, root, store)
        card = page.locator("#place-dataset .dataset-set-card[data-set-key='Second']")
        card.locator(".load-actions[data-status='ready']").wait_for(timeout=30000)
        assert "Download: a personal copy as a file." == card.locator(".session-export").get_attribute("data-tip")
        with page.expect_download() as info:
            card.locator(".session-export").click()
        path = info.value.path()
        doc = json.loads(open(path).read())
        assert info.value.suggested_filename == "Second.json"
        assert doc["name"] == "Second" and "view" in doc and doc["view"]["layout"]["hierarchy"][0]["id"] == "cell-plot-1"
        assert "/home/someone" not in json.dumps(doc), "the paths of the author's machine stay out"
        card.locator(".session-load-copy").click()
        page.locator(".notification", has_text="Second").first.wait_for(timeout=30000)
        page.wait_for_function("() => document.querySelectorAll('#place-server .session-card').length === 3", timeout=30000)
        assert _header(page, "server")["count"] == "(3)"
    finally:
        page.ctx.close()
