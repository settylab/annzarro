"""Links across servers and apps (design-next/portable-links.md), in a real browser.

Slice A, the address bar: a link whose view cannot be trusted still opens the dataset it names, with a notice, and applies none of the view.

- a payload of a codec this version does not know (`z2.`), or a view of a newer format (`v: 3`), says "needs a newer AnnZarro";
- a payload that inflates past the 8 MB cap is cut off while it streams (a deflate bomb of 12 MB opens in seconds, with a notice).

Slice B, Open link…: a link made on server A and pasted into server B opens the same panels there, whatever the sender's host, port and
data directory (no request leaves B's origin and the address bar keeps B's own address); a store B lacks opens the layout without data and
the browser's banner names it; opening replaces the view and Back restores it; Share link still copies the full URL of its own server and the
copy holds no local path (a store outside the data directory goes by its file name and is found again in Recent); a pasted panel set shows the Load card an uploaded file shows.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import time
import urllib.parse
import zlib

import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.navlog import NavLog
from annzarro.tests.browser.test_subset_filter_carry import PLOT, _link, _store, _toast
from annzarro.tests.e2e.dsb_servers import Session, _require, start
from annzarro.tests.ui_helpers import BROWSER, button_state, open_browser


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("open_link_a")
    data = tmp / "data"
    data.mkdir()
    _store(data / "a.zarr", 300, ["B", "T", "NK"])
    base, proc = start(tmp, data)
    yield base, str(data / "a.zarr")
    proc.terminate()
    proc.wait(20)


def _b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _legacy(view):
    return _b64(json.dumps(view).encode())


def _deflated(raw):
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return "z1." + _b64(c.compress(raw) + c.flush())


def _open(base, store, payload):
    return f"{base}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}"


CELL_COUNT = "() => document.getElementById('cell-count').textContent"
TILES = "() => document.querySelectorAll('.tile[data-tile-id]').length"
PLOT_VIEW = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-P"}], "controlState": {},
                                "panelConfigs": {"cell-plot-P": {"id": "cell-plot-P", "title": "cell-plot-P"}}}}


@pytest.mark.parametrize("name,payload", [
    ("codec", "z2.AAAA"),
    ("format", _legacy({**PLOT_VIEW, "v": 3})),
], ids=["newer-codec", "newer-view-format"])
def test_a_link_this_version_cannot_read_opens_the_dataset_and_says_it_needs_a_newer_annzarro(server, name, payload):
    base, store = server
    s = Session(base, width=1300, height=800)
    page = s.page
    try:
        page.goto(_open(base, store, payload))
        said = _toast(page, "Shared view needs a newer AnnZarro")
        assert "needs a newer AnnZarro" in said and "Opening the dataset only." in said, said
        page.wait_for_function("() => /300/.test(document.getElementById('cell-count').textContent)", timeout=60_000)
        assert page.evaluate(TILES) == 0, "none of the view was applied"
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_view_that_inflates_past_the_cap_is_cut_off_and_the_dataset_still_opens(server):
    base, store = server
    bomb = json.dumps({**PLOT_VIEW, "junk": "x" * 12_000_000}).encode()
    payload = _deflated(bomb)
    assert len(payload) < 40_000, "a 12 MB view deflates to a few kilobytes"
    s = Session(base, width=1300, height=800)
    page = s.page
    try:
        page.goto(_open(base, store, payload))
        said = _toast(page, "Shared view not readable")
        assert "too large" in said, said
        page.wait_for_function("() => /300/.test(document.getElementById('cell-count').textContent)", timeout=60_000)
        assert page.evaluate(TILES) == 0
        assert s.errors == [], s.errors
    finally:
        s.close()


# ── Open link… across two servers ─────────────────────────────────────────

CLIPBOARD = {"permissions": ["clipboard-read", "clipboard-write"]}


@pytest.fixture(scope="module")
def two_servers(tmp_path_factory):
    """A (data directory `lab_a`: a.zarr, only_a.zarr) and B (`site_b`: a.zarr, other.zarr): a.zarr is the same store on both."""
    _require()
    procs = []
    out = {}
    for name, stores in (("A", [("a.zarr", 300), ("only_a.zarr", 350)]), ("B", [("a.zarr", 300), ("other.zarr", 400)])):
        tmp = tmp_path_factory.mktemp(f"open_link_{name}")
        data = tmp / ("lab_a" if name == "A" else "site_b")
        data.mkdir()
        for store, n in stores:
            _store(data / store, n, ["B", "T", "NK"])
        base, proc = start(tmp, data)
        procs.append(proc)
        out[name] = (base, data)
    yield out
    for proc in procs:
        proc.terminate()
        proc.wait(20)


HEADER_BUTTONS = """() => ['btn-save-session', 'btn-load-session', 'btn-close-all', 'btn-share-link', 'btn-open-link']
    .map((id) => Math.round(document.getElementById(id).getBoundingClientRect().x))"""


def _share(page):
    """The text Share link copies; its "Copied!" moves no header button."""
    page.wait_for_function("() => !document.getElementById('btn-share-link').disabled", timeout=30_000)
    before = page.evaluate(HEADER_BUTTONS)
    page.click("#btn-share-link")
    page.wait_for_function("() => document.querySelector('#btn-share-link .btn-share-label').textContent === 'Copied!'", timeout=30_000)
    assert page.evaluate(HEADER_BUTTONS) == before
    return page.evaluate("() => navigator.clipboard.readText()")


def _inflate(link):
    """The view a link carries, as a dict (the z1 codec is raw deflate)."""
    payload = link.split("#view=")[1].split("&")[0]
    assert payload.startswith("z1."), payload[:10]
    raw = base64.urlsafe_b64decode(payload[3:] + "=" * (-len(payload[3:]) % 4))
    return json.loads(zlib.decompress(raw, -15))


def _link_from(servers, store="a.zarr"):
    """Open `store` on A with the plot view, and return (the link Share link copies, A's base URL)."""
    base, data = servers["A"]
    s = Session(base, width=1300, height=800, **CLIPBOARD)
    try:
        s.page.goto(_link(base, str(data / store)))
        s.page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        s.page.wait_for_function("() => /\\d/.test(document.getElementById('cell-count').textContent)", timeout=60_000)
        return _share(s.page), base
    finally:
        s.close()


def _paste_into_open_link(page, text):
    page.click("#btn-open-link")
    page.wait_for_selector("#open-link-field", state="visible", timeout=10_000)
    page.fill("#open-link-field", text)
    page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60_000)


def test_a_link_from_another_server_opens_the_same_panels_here_and_nothing_leaves_this_origin(two_servers):
    link, a_base = _link_from(two_servers)
    assert link.startswith(a_base + "/?dataset_path=") and "#view=z1." in link
    b_base, b_data = two_servers["B"]
    s = Session(b_base, width=1300, height=800)
    page = s.page
    try:
        requests = []
        page.on("request", lambda r: requests.append(r.url))
        _paste_into_open_link(page, link)
        said = page.inner_text(CARD)
        assert "a.zarr" in said and "1 open, 0 closed" in said and "from " + a_base.split("//")[1] in said, said
        assert page.inner_text("#open-link-where") == "On this server."
        page.click("#open-link-open")
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        toast = _toast(page, "Link opened")
        # a fresh tab has no earlier entry to go back to, so the notice leaves the Back sentence out
        assert toast.strip() == "Link from " + a_base.split("//")[1] + " opened on this server.", toast
        assert all(u.startswith(b_base) or u.startswith("data:") or u.startswith("blob:") for u in requests), \
            [u for u in requests if not u.startswith(b_base)]
        page.wait_for_function("(b) => location.href.startsWith(b + '/?dataset_path=')", arg=b_base, timeout=30_000)
        assert page.evaluate("() => location.origin") == b_base
        assert s.errors == [], s.errors
    finally:
        s.close()


@pytest.mark.parametrize("close", ["#open-link-cancel", "#open-link-modal .btn-close"], ids=["cancel", "cross"])
def test_open_clicked_while_the_dialog_fades_out_after_cancel_opens_nothing(two_servers, close):
    """The first answer counts: the dialog still shows its Open button while it fades."""
    link, _ = _link_from(two_servers)
    s = Session(two_servers["B"][0], width=1300, height=800)
    page = s.page
    try:
        page.evaluate("""() => { window.__said = []; for (const type of ['shown', 'hidden']) document.addEventListener(type + '.bs.modal', () => window.__said.push(type)); }""")
        _paste_into_open_link(page, link)
        page.wait_for_function("() => window.__said.includes('shown')")
        before, requests = page.url, []
        page.on("request", lambda r: requests.append(r.url))
        page.evaluate("(close) => { document.querySelector(close).click(); document.getElementById('open-link-open').click(); }", close)
        page.wait_for_function("() => window.__said.includes('hidden')")
        assert [u for u in requests if "a.zarr" in u] == []
        assert page.url == before and page.evaluate(TILES) == 0
        # the dialog is as good as new: the same link opens when asked to
        _paste_into_open_link(page, link)
        page.click("#open-link-open")
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_opening_replaces_the_view_and_back_restores_it(two_servers):
    link, _ = _link_from(two_servers, "a.zarr")
    b_base, b_data = two_servers["B"]
    s = Session(b_base, width=1300, height=800)
    page = s.page
    log = NavLog(page)
    started = time.time()
    try:
        page.goto(_link(b_base, str(b_data / "other.zarr")))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => /\\d/.test(document.getElementById('cell-count').textContent) && /other/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        _paste_into_open_link(page, link)
        page.click("#open-link-open")
        page.wait_for_function("() => /a\\.zarr/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        assert "Back returns to the view you had." in _toast(page, "Link opened"), "an earlier entry exists: the notice keeps its Back sentence"
        page.go_back()
        page.wait_for_function("() => /other/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => location.search.includes('dataset_path=other.zarr')", timeout=30_000)
        assert s.errors == [], s.errors
        if time.time() - started > 25:      # a pass that came close: the log says what the wait was for
            log.print('SLOW pass of opening replaces the view')
    except BaseException:
        log.print('opening replaces the view and Back restores it')
        raise
    finally:
        s.close()


_HOLD_PUSH = """
(() => {
  // Hold the page's own history pushes that come once a.zarr shows: the write that follows a settled load, after its delay.
  const push = History.prototype.pushState;
  window.__held = [];
  window.__holdPush = true;
  History.prototype.pushState = function () {
    if (window.__holdPush && /a\\.zarr/.test((document.getElementById('dataset-button') || {}).textContent || '')) { window.__held.push(String(arguments[2]).slice(-60)); return; }
    return push.apply(this, arguments);
  };
})();
"""


def test_back_before_the_link_is_written_to_the_history_still_returns_to_the_view_it_replaced(two_servers):
    """The ordering is made certain, not lucky: the page's pushes are held back until Back is pressed, so a.zarr is
    on screen and no entry of it exists yet. What the user should get is the view they had."""
    link, _ = _link_from(two_servers, "a.zarr")
    b_base, b_data = two_servers["B"]
    s = Session(b_base, width=1300, height=800)
    page = s.page
    log = NavLog(page)
    page.add_init_script(_HOLD_PUSH)
    try:
        page.goto(_link(b_base, str(b_data / "other.zarr")))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => /\\d/.test(document.getElementById('cell-count').textContent) && /other/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        _paste_into_open_link(page, link)
        page.click("#open-link-open")
        page.wait_for_function("() => /a\\.zarr/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        page.evaluate("() => { window.__this_document = true; }")
        page.go_back()
        page.wait_for_function("() => /other/.test(document.getElementById('dataset-button').textContent)", timeout=15_000)
        page.wait_for_function("() => location.search.includes('dataset_path=other.zarr')", timeout=15_000)
        # a step in the page, not a reload that happens to show the last saved dataset (which can as well be a.zarr)
        assert page.evaluate("() => window.__this_document === true"), "Back left the page: it reloaded instead of restoring the view"
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=30_000)
        assert s.errors == [], s.errors
    except BaseException:
        log.print("Back before the link's entry is written")
        raise
    finally:
        s.close()


def _sized_link(base, store, size):
    """A link to `store` whose plot has a point size of `size`: the same dataset as the page has open, another view of it."""
    plot = {"id": PLOT, "title": PLOT, "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None,
            "color": {"type": "none", "key": "", "column": ""}, "pointSize": size, "pointOpacity": 1, "autoPointSize": False}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PLOT, "controlsVisible": True}],
                               "controlState": {PLOT: True}, "panelConfigs": {PLOT: plot}}}
    return f"{base}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={_b64(json.dumps(view).encode())}"


POINT_SIZE = "() => (window.PanelManager.saveLayout().panelConfigs['%s'] || {}).pointSize" % PLOT


def test_back_right_after_opening_another_view_of_the_open_dataset_returns_to_the_view_it_replaced(two_servers):
    """No dataset loads here (it is the one open), so only the panels redraw: Back right after Open must still be one step back."""
    b_base, b_data = two_servers["B"]
    s = Session(b_base, width=1300, height=800)
    page = s.page
    log = NavLog(page)
    try:
        page.goto(_link(b_base, str(b_data / "a.zarr")))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => /\\d/.test(document.getElementById('cell-count').textContent) && /a\\.zarr/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        before = page.evaluate(POINT_SIZE)
        _paste_into_open_link(page, _sized_link(b_base, str(b_data / "a.zarr"), 7))
        page.click("#open-link-open")
        page.evaluate("() => { window.__this_document = true; }")
        # the link's entry exists (the app wrote it), and its panels are still being drawn: Back now
        page.wait_for_function("() => window.__navlog.read().some(e => e.kind === 'pushState')", timeout=30_000)
        page.go_back()
        page.wait_for_function("(size) => { const c = window.PanelManager.saveLayout().panelConfigs['cell-plot-P']; return !!c && c.pointSize === size; }", arg=before, timeout=30_000)
        waits.expect_stays(lambda: page.evaluate(POINT_SIZE) == before, "a step forward again, or a late write of the link's view, is something that must not happen",
                           page=page, seconds=2.5)
        assert page.evaluate("() => window.__this_document === true"), "Back left the page"
        assert s.errors == [], s.errors
    except BaseException:
        log.print("Back right after opening another view of the open dataset")
        raise
    finally:
        s.close()


def test_a_pasted_panel_sets_text_shows_the_load_card_of_an_uploaded_file(two_servers):
    b_base, b_data = two_servers["B"]
    plot = {"id": "cell-plot-1", "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}}
    panel_set = {"name": "pasted", "dataset": "a.zarr", "datasetName": "a.zarr", "timestamp": 1,
                 "panelConfigs": {"cell-plot-1": {"id": "cell-plot-1", "type": "cell-plot", "title": "P", "config": plot}}}
    s = Session(b_base, width=1300, height=800)
    page = s.page
    try:
        _paste_into_open_link(page, json.dumps(panel_set))
        assert page.inner_text("#open-link-preview") == "A panel set."
        assert page.inner_text("#open-link-open") == "Show panel set"
        page.click("#open-link-open")
        page.wait_for_selector("#upload-card .session-load", state="visible", timeout=30_000)
        card = page.inner_text("#upload-card")
        assert "Pasted panel set.json" in card and "a.zarr" in card, card
        assert page.locator("#upload-card .session-load").inner_text() == "Load"
        assert page.locator("#upload-card button.session-add-closed").count() == 1
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_store_this_server_lacks_opens_the_layout_without_data_and_the_browser_names_it(two_servers):
    link, _ = _link_from(two_servers, "only_a.zarr")
    b_base, b_data = two_servers["B"]
    s = Session(b_base, width=1300, height=800)
    page = s.page
    try:
        _paste_into_open_link(page, link)
        assert page.inner_text("#open-link-where").startswith("Not on this server: you will choose a dataset.")
        page.click("#open-link-open")
        page.wait_for_selector(".panel-no-data", timeout=60_000)
        assert button_state(page) == "nodata"
        open_browser(page)
        banner = page.inner_text("#dataset-browser-banner")
        assert "This view was saved on only_a.zarr" in banner, banner
        page.locator(f"{BROWSER} tr.dsb-row[data-path$='other.zarr']").locator(".dsb-name").click()
        # other.zarr has other cells than the saved store: the usual question, and "Open anyway" draws the panels
        page.click(".notification-ask button[data-action='open']", timeout=30_000)
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => !document.querySelector('.panel-no-data')", timeout=60_000)
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_share_link_copies_its_own_servers_full_url_without_a_local_path(two_servers):
    link, a_base = _link_from(two_servers)
    _, a_data = two_servers["A"]
    assert link.startswith(a_base + "/?dataset_path=a.zarr#view=z1.")
    view = _inflate(link)
    assert "abs" not in view["store"], view["store"]
    assert str(a_data) not in json.dumps(view) and str(a_data) not in link
    assert view["store"]["path"] == "a.zarr" and view["store"]["name"] == "a.zarr"


def test_a_store_outside_the_data_directory_is_named_by_its_file_name_and_offered_from_recent(tmp_path_factory):
    _require()
    tmp = tmp_path_factory.mktemp("open_link_outside")
    data = tmp / "data"
    data.mkdir()
    _store(data / "x.zarr", 280, ["B", "T"])
    outside = tmp / "elsewhere" / "private_dir" / "out.zarr"
    outside.parent.mkdir(parents=True)
    _store(outside, 320, ["B", "T"])
    base, proc = start(tmp, data)
    s = Session(base, width=1300, height=800, **CLIPBOARD)
    page = s.page
    try:
        page.goto(_link(base, str(data / "x.zarr")))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => /x\\.zarr/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        # the user opens the outside store by hand (File > Open File or Folder): it goes into Recent
        page.evaluate("(p) => window.annzarro.openDataset(p)", str(outside))
        page.wait_for_function("() => /out/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        link = _share(page)
        view = _inflate(link)
        assert "dataset_path=out.zarr" in link and view["store"]["path"] == "out.zarr" and "abs" not in view["store"], (link[:120], view["store"])
        assert str(tmp) not in link and str(tmp) not in json.dumps(view), "no local directory leaves in a copied link"
        # the address bar keeps the whole path: a refresh depends on it
        assert "private_dir" in urllib.parse.unquote(page.evaluate("() => location.search"))
        # on the same computer, its own link finds the store again by file name and fingerprint, in Recent, and offers it
        page.evaluate("(p) => window.annzarro.openDataset(p)", str(data / "x.zarr"))
        page.wait_for_function("() => /x\\.zarr/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        _paste_into_open_link(page, link)
        where = page.inner_text("#open-link-where")
        assert where.startswith("Not on this server") and f"{outside} has the same cells and genes" in where, where
        page.click("#open-link-open")
        page.locator(".notification-ask", has_text=str(outside)).locator("button[data-action='offer']").click(timeout=60_000)
        page.wait_for_function("() => window.annzarro.getDataset().status === 'open' && /out/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        assert page.evaluate("() => window.annzarro.getDataset().path").endswith("out.zarr")
        assert s.errors == [], s.errors
    finally:
        s.close()
        proc.terminate()
        proc.wait(20)


# ── Paste outside a field ─────────────────────────────────────────────────

PASTE = """(text) => { const d = new DataTransfer(); d.setData('text/plain', text);
    (document.activeElement && document.activeElement !== document.body ? document.activeElement : document.body)
        .dispatchEvent(new ClipboardEvent('paste', {clipboardData: d, bubbles: true, cancelable: true})); }"""
ASK_NOTICE = ".notification-ask"


def _holds(condition, message):
    """For `waits.expect_stays`: raise AssertionError(message) unless the condition holds."""
    if not condition:
        raise AssertionError(message)
    return True


def test_a_link_pasted_outside_a_field_is_offered_never_opened_by_itself(two_servers):
    link, a_base = _link_from(two_servers)
    b_base, b_data = two_servers["B"]
    s = Session(b_base, width=1300, height=800)
    page = s.page
    try:
        page.goto(_link(b_base, str(b_data / "other.zarr")))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        page.wait_for_function("() => /other/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        page.evaluate("() => { document.activeElement && document.activeElement.blur(); }")
        # plain text is not a link: nothing is offered
        page.evaluate(PASTE, "GENE001")
        waits.expect_stays(lambda: _holds(page.locator(ASK_NOTICE).count() == 0, "asked for plain text"),
                           "plain text is left to paste-to-focus", page=page)
        # inside a text field the paste is the field's
        page.click("#focused-gene")
        page.evaluate(PASTE, link)
        waits.expect_stays(lambda: _holds(page.locator(ASK_NOTICE).count() == 0, "asked inside a field"),
                           "a field keeps its paste", page=page)
        page.evaluate("() => { document.activeElement && document.activeElement.blur(); }")
        # outside any field: a notice, and nothing opens until Open
        page.evaluate(PASTE, link)
        page.wait_for_selector(ASK_NOTICE, timeout=30_000)
        text = page.inner_text(ASK_NOTICE)
        assert "Link on the clipboard" in text and "a.zarr" in text and "from " + a_base.split("//")[1] in text, text
        waits.expect_stays(lambda: _holds("other" in page.inner_text("#dataset-button"), "opened by itself"),
                           "the link is not opened by the paste", page=page)
        page.click(f"{ASK_NOTICE} button[data-action='dismiss']")
        waits.expect_stays(lambda: _holds("other" in page.inner_text("#dataset-button"), "opened on Dismiss"),
                           "Dismiss opens nothing", page=page)
        page.evaluate(PASTE, link)
        page.wait_for_selector(ASK_NOTICE, timeout=30_000)
        page.click(f"{ASK_NOTICE} button[data-action='open']")
        page.wait_for_function("() => /a\\.zarr/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_the_open_and_cancel_buttons_share_a_line(two_servers):
    s = Session(two_servers["B"][0], width=1000, height=700)
    page = s.page
    try:
        page.click("#btn-open-link")
        page.wait_for_selector("#open-link-open", state="visible", timeout=10_000)
        page.evaluate("() => { document.getElementById('open-link-settings').hidden = false; }")
        top = "(id) => document.getElementById(id).offsetTop"
        assert page.evaluate(top, "open-link-open") == page.evaluate(top, "open-link-cancel")
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_copied_moves_no_header_button_where_they_are_icons_only(two_servers):
    base, data = two_servers["A"]
    s = Session(base, width=1000, height=700, **CLIPBOARD)
    try:
        s.page.goto(_link(base, str(data / "a.zarr")))
        s.page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        _share(s.page)          # asserts the buttons stayed put
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_the_desktop_menu_item_shows_the_open_link_dialog_through_the_page(two_servers):
    b_base, _ = two_servers["B"]
    s = Session(b_base, width=1300, height=800)
    page = s.page
    try:
        # File > Open Link... runs this in the app's window (annzarro/desktop/electron/dataset-open.js openLinkDialog)
        assert page.evaluate("() => { if (!(window.annzarro && window.annzarro.openLink)) return false; window.annzarro.openLink(); return true; }")
        page.wait_for_selector("#open-link-modal.show #open-link-field", timeout=10_000)
        assert page.inner_text("#open-link-modal .modal-title") == "Open link"
        assert s.errors == [], s.errors
    finally:
        s.close()


# ── The card of a link ────────────────────────────────────────────────────

CARD = "#open-link-card"


def _three_panel_link(base, store):
    """A link whose view has two panels side by side and a third that was closed (settings and no tile)."""
    umap = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}}
    view = {"v": 1, "annzarro": "0.8.2", "layout": {"v": 1, "controlState": {}, "hierarchy": [
        {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
         "children": [{"type": "tile", "id": "cell-plot-P"}, {"type": "tile", "id": "cell-table-T"}]}],
        "panelConfigs": {"cell-plot-P": {"id": "cell-plot-P", "title": "Plot of the cells", **umap},
                         "cell-table-T": {"id": "cell-table-T", "title": "Table of the cells"},
                         "cell-count-C": {"id": "cell-count-C", "title": "Counts of the cells"}}}}
    return f"{base}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={_legacy(view)}"


def test_the_panel_set_card_of_the_link_is_always_drawn_and_the_footer_open_is_the_one_action(two_servers):
    a_base, a_data = two_servers["A"]
    b_base, b_data = two_servers["B"]
    link = _three_panel_link(a_base, "a.zarr")
    s = Session(b_base, width=1300, height=900)
    page = s.page
    try:
        _paste_into_open_link(page, link)
        # the card is drawn at once, with no toggle; it says what the one line used to
        assert page.is_visible(CARD) and page.locator("#open-link-details").count() == 0, "no Show details or Hide details"
        page.wait_for_selector(f"{CARD} .session-card-title", timeout=30_000)
        assert page.inner_text("#open-link-preview") == "", "the card holds what the line said"
        card = page.inner_text(CARD)
        assert card.count("a.zarr") == 1, f"the name once when the path is only the name: {card}"
        assert "a.zarr" in card and "2 open, 1 closed" in card and "saved with AnnZarro 0.8.2" in card and "from " + a_base.split("//")[1] in card, card
        # the same badge a panel set's card shows: the dataset is here
        badge = page.locator(f"{CARD} .session-dataset-badge")
        assert badge.is_visible() and badge.get_attribute("data-state") == "ok", badge.inner_text()
        # the panel strip of the loader: one icon per panel, and a click lists them
        assert page.locator(f"{CARD} .session-card-preview i[data-panel-index]").count() == 3
        page.locator(f"{CARD} .session-card-preview i[data-panel-index='0']").click()
        page.wait_for_selector(".pe-saved-list", timeout=10_000)
        listed = page.inner_text(".pe-saved-list")
        assert "Plot of the cells" in listed and "Table of the cells" in listed and "Counts of the cells" in listed, listed
        page.keyboard.press("Escape")
        assert page.locator(f"{CARD} button.session-load").count() == 0, "the card has no Open of its own"
        assert page.locator("#open-link-modal button:has-text('Open')").count() == 1, "the footer's Open is the one action"
        # Open (the footer's): both panels, the closed one listed closed, B's own address
        page.click("#open-link-open")
        page.wait_for_selector(".tile[data-tile-id='cell-plot-P']", timeout=60_000)
        page.wait_for_selector(".tile[data-tile-id='cell-table-T']", timeout=60_000)
        assert page.locator(".tile[data-tile-id='cell-count-C']").count() == 0, "the closed panel is not a tile"
        _toast(page, "Link opened")
        page.wait_for_function("(b) => location.href.startsWith(b + '/?dataset_path=')", arg=b_base, timeout=30_000)
        assert s.errors == [], s.errors
    finally:
        s.close()


def test_a_link_to_a_missing_store_shows_not_found_on_its_card(two_servers):
    a_base, _ = two_servers["A"]
    b_base, _ = two_servers["B"]
    s = Session(b_base, width=1300, height=900)
    page = s.page
    try:
        _paste_into_open_link(page, _three_panel_link(a_base, "only_a.zarr").replace("only_a", "nowhere_at_all"))
        page.wait_for_selector(f"{CARD} .session-dataset-badge", state="visible", timeout=30_000)
        badge = page.locator(f"{CARD} .session-dataset-badge")
        assert badge.get_attribute("data-state") != "ok", badge.inner_text()
        assert "nowhere_at_all.zarr" in page.inner_text(CARD)
        assert s.errors == [], s.errors
    finally:
        s.close()
