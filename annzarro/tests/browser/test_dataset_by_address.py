"""A dataset opened by its address (http): the page of a link draws its plots and lists its table, on a local server and on one that keeps to
its data folders. And it is the dataset at that address, also where the data folder holds one of the same name. A dataset that is not where a
link, a panel set or a history step says is never replaced by one that has its name: that one is offered, and opens on a press.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import functools
import http.server
import json
import os
import shutil
import threading
import urllib.parse
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: F401  (required: fail, do not skip)
else:
    pytest.importorskip("playwright.sync_api")
pytest.importorskip("aiohttp")

from playwright.sync_api import sync_playwright  # noqa: E402

from annzarro.tests.browser import loading_helpers as lh  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_back_past_an_ended_load import INDEX  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_open_link import _share  # noqa: E402
from annzarro.tests.browser.test_view_undo import _paste_link  # noqa: E402


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def addresses(tmp_path_factory):
    """The fixture store at two http addresses: under the name it has in the data folder too, and under one that is only here."""
    there = tmp_path_factory.mktemp("there")
    for name in ("fixture_small.zarr", "only_there.zarr"):
        shutil.copytree(lh.FIXTURE, there / name)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(there)))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("name", ["fixture_small.zarr", "only_there.zarr"])
@pytest.mark.parametrize("how", ["local", "confined"])
def test_a_link_to_an_address_draws_its_plots_and_lists_its_table(tmp_path_factory, addresses, chromium, how, name):
    address = addresses + name
    root, proc, _ = lh.start_server(tmp_path_factory, config=None if how == "local" else "server:\n  follow_symlinks_outside: false\n")
    try:
        page = chromium.new_page()
        refused, prints = [], []
        page.on("response", lambda r: refused.append((r.status, r.url)) if "/api/v1/" in r.url and r.status >= 400 else None)
        page.on("response", lambda r: prints.append(r.status) if "/data/fingerprint" in r.url else None)
        page.goto(lh.make_link(root, address))
        until(page, """() => ['cell-plot-A', 'gene-plot-B'].every(id => (document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`)?.data || [])
            .some(t => (t.x || []).length))""", timeout=60)
        until(page, """() => /of [1-9]/.test(document.querySelector('.tile[data-tile-id="cell-table-C"] .dataTables_info')?.textContent || '')""", timeout=60)
        assert prints and refused == [], (prints, refused)
        assert f"Opened {address}" in page.inner_text("body")
    finally:
        proc.terminate()
        proc.wait(10)


PLOTS = """() => ['cell-plot-A', 'gene-plot-B'].every(id => (document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`)?.data || [])
    .some(t => (t.x || []).length))"""
NOTICE = """(words) => { const n = document.querySelector('.notification-ask'); return !!n && words.every(w => n.innerText.includes(w)); }"""


def serve_at(folder, port=0, status=None, pause=0):
    """A web server on ``folder``; it answers every request with ``status``, if given, after holding it for ``pause`` seconds, or until the server is closed."""
    closing = threading.Event()

    class Answers(_Quiet):
        def do_GET(self):
            closing.wait(pause)
            return self.send_error(status) if status else super().do_GET()

        def do_HEAD(self):
            closing.wait(pause)
            return self.send_error(status) if status else super().do_HEAD()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Answers, directory=str(folder)))
    server.daemon_threads = True
    server.closing = closing
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def close(server):
    server.closing.set()
    server.shutdown()
    server.server_close()


def _more(data):
    """Two datasets of one name, where the server lists them."""
    shutil.copytree(lh.FIXTURE, data / "twin.zarr")
    shutil.copytree(lh.FIXTURE, data / "datasets" / "twin.zarr")


@pytest.fixture(scope="module")
def local(tmp_path_factory):
    """A local server; its data folder holds fixture_small.zarr, other_small.zarr and two datasets named twin.zarr."""
    root, proc, data = lh.start_server(tmp_path_factory, prepare=_more)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture(autouse=True)
def _pages_closed(chromium):
    yield       # the server serves a hundred connections, and every page left open keeps some
    for context in chromium.contexts:
        context.close()


@pytest.fixture(scope="module")
def chromium():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


class Watched:
    """A page, with every dataset whose data it asked the server for (asking who a dataset is, or for the list of them, reads no data)."""

    def __init__(self, browser):
        self.page = browser.new_context(viewport={"width": 1400, "height": 950}).new_page()
        self.read, self.errors = [], []
        self.page.on("request", self._asked)
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))

    def _asked(self, request):
        url = urllib.parse.urlsplit(request.url)
        named = urllib.parse.parse_qs(url.query).get("dataset_path")
        if named and url.path.startswith("/api/") and not url.path.endswith("/data/fingerprint"):
            self.read.append(named[0])

    def not_opened(self, *words):
        """The page says that the dataset was not opened, with ``words``; it draws nothing and has read no dataset."""
        until(self.page, f"() => ({NOTICE})({json.dumps([str(w) for w in words])})", timeout=60)
        waits.expect_stays(lambda: self.read == [] and self.page.locator(".js-plotly-plot").count() == 0,
                           "a dataset opened by itself would be read and drawn now", page=self.page, seconds=1.5)
        assert self.errors == [], self.errors

    def press(self, action):
        self.page.click(f'.notification-ask button[data-action="{action}"]')

    def actions(self):
        return self.page.eval_on_selector_all(".notification-ask .notification-actions button", "els => els.map(e => e.dataset.action)")

    def named(self, dataset):
        """The address bar names ``dataset``."""
        until(self.page, "(d) => new URLSearchParams(location.search).get('dataset_path') === d", str(dataset), timeout=30)

    def drawn(self, dataset):
        until(self.page, PLOTS, timeout=60)
        assert {d.rsplit("/", 1)[-1] for d in self.read} == {str(dataset).rsplit("/", 1)[-1]}, self.read
        self.named(dataset)


def _with_fingerprint(root, link, dataset, address):
    """The link, its view saying that it was saved on ``address`` with the fingerprint of ``dataset``."""
    url = f"{root}/api/v1/data/fingerprint?wait=10&dataset_path={urllib.parse.quote(str(dataset))}"
    fp = json.loads(urllib.request.urlopen(url).read())["fingerprint"]
    assert fp["data"], fp
    head, payload = link.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    view["store"] = {"path": address, "name": address.rsplit("/", 1)[-1], "fp": fp}
    return head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


@pytest.mark.parametrize("fingerprint", [False, True], ids=["name", "fingerprint"])
@pytest.mark.parametrize("why", ["down", "404", "403", "not allowed", "never answers"])
def test_an_address_that_cannot_be_opened_is_not_replaced(tmp_path_factory, local, chromium, tmp_path, why, fingerprint):
    """With the fingerprint two datasets of the data folder have the same cells and genes, one of them under another file name."""
    root, data = local
    proc = None
    config = {"not allowed": "  remote_stores: deny\n", "never answers": "  remote_read_timeout_s: 1\n"}.get(why)
    if config:
        root, proc, data = lh.start_server(tmp_path_factory, config="server:\n" + config)
    server = {"404": lambda: serve_at(tmp_path), "403": lambda: serve_at(tmp_path, status=403), "never answers": lambda: serve_at(tmp_path, pause=8)}.get(why, lambda: None)()
    port = server.server_port if server else lh.free_port()
    address = f"http://127.0.0.1:{port}/fixture_small.zarr"
    link = lh.make_link(root, address)
    if fingerprint:
        link = _with_fingerprint(root, link, data / "fixture_small.zarr", address)
    try:
        w = Watched(chromium)
        w.page.goto(link)
        w.not_opened(f"{address} could not be opened", data / "fixture_small.zarr", *([data / "other_small.zarr", "the numbers can differ"] if fingerprint else []))
        assert w.page.url == link
        # several may be meant: they are named, and no button picks one
        assert w.actions() == ["again", *([] if fingerprint else ["offer"]), "change", "later"]
        if why == "down":
            # the address answers again: Retry opens it, and nothing else
            shutil.copytree(lh.FIXTURE, tmp_path / "fixture_small.zarr")
            server = serve_at(tmp_path, port)
            w.press("again")
            w.drawn(address)
            assert set(w.read) == {address}
        elif not fingerprint:
            w.press("offer")
            w.drawn("fixture_small.zarr")
            assert address not in w.read
    finally:
        if server:
            close(server)
        if proc:
            proc.terminate()
            proc.wait(10)


@pytest.mark.parametrize("who", ["agent", "link"])
def test_retry_keeps_a_filter_for_the_next_dataset_only_where_the_view_itself_would(local, chromium, tmp_path, who):
    """An agent's view never writes the filter that the user's next dataset takes, a link's does; opened by Retry it is the same."""
    root, _ = local
    shutil.copytree(lh.FIXTURE, tmp_path / "only_there.zarr")
    server = serve_at(tmp_path)
    address = f"http://127.0.0.1:{server.server_port}/only_there.zarr"
    subset = {"where": [{"col": "leiden", "op": "in", "values": ["0"]}]}
    kept = "async () => (await import('/static/js/utils/subset-carry.js')).loadKept('local').where || null"
    refuse = lambda route: route.fulfill(status=502, content_type="application/json", body='{"error": "no answer"}')      # noqa: E731
    try:
        w = Watched(chromium)
        link = lh.make_link(root, address)
        if who == "agent":
            w.page.goto(link)
            w.drawn(address)
            w.page.route("**/data/fingerprint*", refuse)
            w.page.evaluate("""async (subset) => {
                const { proposalHost } = await import('/static/js/app/proposal-host.js');
                const view = { ...window.sessionManager.captureView(), subset };
                await proposalHost().open({ version: 3, name: 'a view', dataset: window.sessionManager.captureView().store.path, view });
            }""", subset)
        else:
            head, payload = link.split("#view=")
            view = {**json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))), "subset": subset}
            w.page.route("**/data/fingerprint*", refuse)
            w.page.goto(head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("="))
        until(w.page, f"() => ({NOTICE})({json.dumps([address + ' could not be opened'])})", timeout=60)
        assert w.page.evaluate(kept) is None
        w.page.unroute("**/data/fingerprint*")
        w.press("again")
        until(w.page, "() => /^\\s*[\\d,]+ of 200/.test(document.getElementById('cell-count').textContent)", timeout=60)
        until(w.page, PLOTS, timeout=60)
        assert (w.page.evaluate(kept) is None) == (who == "agent"), w.page.evaluate(kept)
        assert w.errors == [], w.errors
    finally:
        close(server)


def test_a_slow_address_is_waited_for(local, chromium, tmp_path):
    root, data = local
    shutil.copytree(lh.FIXTURE, tmp_path / "fixture_small.zarr")
    server = serve_at(tmp_path, pause=0.5)
    address = f"http://127.0.0.1:{server.server_port}/fixture_small.zarr"
    try:
        w = Watched(chromium)
        w.page.goto(_with_fingerprint(root, lh.make_link(root, address), data / "fixture_small.zarr", address))
        until(w.page, PLOTS, timeout=180)
        assert set(w.read) == {address} and w.page.locator(".notification-ask").count() == 0, w.read
    finally:
        close(server)


def test_the_card_of_a_link_speaks_of_the_dataset_the_link_names(local, chromium, tmp_path):
    root, data = local
    there = serve_at(tmp_path)
    address = f"http://127.0.0.1:{there.server_port}/fixture_small.zarr"
    try:
        w = Watched(chromium)
        w.page.goto(root + "/")
        w.page.wait_for_function("() => window.annzarro && window.annzarro.openLink")
        w.page.evaluate("async (link) => { await window.annzarro.ready; window.annzarro.openLink(link); }", lh.make_link(root, address))
        until(w.page, "() => !document.querySelector('#open-link-open').disabled", timeout=60)
        said = w.page.inner_text(".modal.show")
        for words in (f"{address} could not be opened", "cannot be opened", f"{data / 'fixture_small.zarr'} has the same name"):
            assert words in said, said
        assert " cells" not in said and "available" not in said and "On this server." not in said, said
        shutil.copytree(lh.FIXTURE, tmp_path / "only_there.zarr")
        w.page.fill("#open-link-field", lh.make_link(root, address.replace("fixture_small", "only_there")))
        until(w.page, "() => /The address answers/.test(document.querySelector('#open-link-where').textContent) && !document.querySelector('#open-link-open').disabled", timeout=60)
        said = w.page.inner_text(".modal.show")
        assert "200 of 200 cells" in said and "available here" not in said, said
    finally:
        close(there)


def test_a_path_that_is_gone_is_not_replaced_by_its_name(local, chromium):
    root, data = local
    for gone in ("/no/such/folder/fixture_small.zarr", "mistyped/fixture_small.zarr"):
        w = Watched(chromium)
        link = lh.make_link(root, gone)
        w.page.goto(link)
        w.not_opened(f"{gone} is not", data / "fixture_small.zarr")
        assert w.page.url == link and w.actions() == ["offer", "change", "later"]
        w.press("offer")
        w.drawn("fixture_small.zarr")


def test_several_datasets_of_the_name_are_all_named_and_none_is_opened(local, chromium):
    root, data = local
    w = Watched(chromium)
    w.page.goto(lh.make_link(root, "/no/such/folder/twin.zarr"))
    w.not_opened("/no/such/folder/twin.zarr is not", data / "twin.zarr", data / "datasets" / "twin.zarr")
    assert w.actions() == ["change", "later"]


def test_a_path_that_starts_with_a_folder_called_as_the_data_folder_is_another_place(local, chromium):
    root, data = local
    w = Watched(chromium)
    w.page.goto(lh.make_link(root, f"{data.name}/fixture_small.zarr"))
    w.not_opened(f"{data.name}/fixture_small.zarr is not", data / "fixture_small.zarr")
    w.press("offer")
    w.drawn("fixture_small.zarr")


def test_change_dataset_answers_the_notice_of_an_address(local, chromium):
    root, data = local
    w = Watched(chromium)
    w.page.goto(lh.make_link(root, f"http://127.0.0.1:{lh.free_port()}/fixture_small.zarr"))
    w.not_opened("could not be opened", data / "fixture_small.zarr")
    w.press("change")
    w.page.wait_for_selector(".modal.show", timeout=30000)
    until(w.page, "() => !document.querySelector('.notification-ask')", timeout=10)     # its Retry would bring the view back over the choice


def test_a_recent_dataset_and_the_saved_absolute_path_are_offered_not_opened(local, chromium, tmp_path):
    """Neither is what the link names: a dataset of the user's Recent list with the name, and the path the view had where it was saved."""
    root, data = local
    recent, saved = tmp_path / "outside" / "gone.zarr", tmp_path / "saved" / "other_name.zarr"
    for store in (recent, saved):
        shutil.copytree(lh.FIXTURE, store)
    w = Watched(chromium)
    w.page.goto(root + "/")
    w.page.evaluate("async (p) => { await window.annzarro.ready; await window.annzarro.openDataset(p); }", str(recent))
    w.named(recent)
    head, payload = lh.make_link(root, "studdy/gone.zarr").split("#view=")
    view = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    view["store"] = {"path": "studdy/gone.zarr", "abs": str(saved), "name": "gone.zarr"}
    w.page.goto("about:blank")
    w.read.clear()
    link = head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    w.page.goto(link)
    w.not_opened("studdy/gone.zarr is not", recent, saved)
    assert w.page.url == link and w.actions() == ["change", "later"]


def test_every_spelling_of_the_dataset_itself_opens_without_a_question(local, chromium):
    root, data = local
    for same in ("datasets/twin.zarr", "./datasets/twin.zarr", "datasets//twin.zarr", data / "datasets" / "twin.zarr", f"{data}/datasets/twin.zarr/"):
        w = Watched(chromium)
        w.page.goto(lh.make_link(root, same))
        until(w.page, PLOTS, timeout=60)
        assert w.page.locator(".notification").count() == 0, (same, w.page.inner_text("body")[:300])
        assert {d.rstrip("/").replace("//", "/").rsplit("/", 2)[-2] for d in w.read} == {"datasets"}, (same, w.read)


def test_a_panel_set_and_a_headless_run_take_no_dataset_by_its_name(local, chromium):
    """The Load dialog's way; a headless run goes the same way, and answering yes to every question changes nothing."""
    root, data = local
    w = Watched(chromium)
    w.page.goto(root + "/")
    w.page.wait_for_function("() => window.annzarroHeadless && window.annzarro && window.annzarro.ready", timeout=30000)
    payload = lh.make_link(root, "x").split("#view=")[1]
    view = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    gone = "/no/such/folder/fixture_small.zarr"
    document = {"version": 3, "name": "a set", "dataset": gone, "view": view}
    result = w.page.evaluate("(doc) => window.annzarroHeadless.open(doc, {answerYes: true, timeoutMs: 20000})", document)
    assert result["status"] == "no-data" and gone in result["message"], result
    w.not_opened(f"{gone} is not", data / "fixture_small.zarr")
    # nothing was open: the offer opens the whole set, each panel once
    w.press("offer")
    w.drawn("fixture_small.zarr")
    until(w.page, "() => /of [1-9]/.test(document.querySelector('.tile[data-tile-id=\"cell-table-C\"] .dataTables_info')?.textContent || '')", timeout=60)
    assert sorted(w.page.eval_on_selector_all(".tile[data-tile-id]", "els => els.map(e => e.dataset.tileId)")) == ["cell-plot-A", "cell-table-C", "gene-plot-B"]


def test_a_step_back_to_a_dataset_that_is_gone_takes_no_other(tmp_path_factory, chromium):
    root, proc, data = lh.start_server(tmp_path_factory, prepare=_more)
    try:
        w = Watched(chromium)
        w.page.goto(lh.make_link(root, "datasets/twin.zarr"))
        w.drawn("datasets/twin.zarr")
        first = w.page.evaluate(INDEX)
        _paste_link(w.page, lh.make_link(root, "other_small.zarr"))
        w.page.click("#open-link-open")
        w.named("other_small.zarr")
        until(w.page, f"() => ({INDEX})() > {first} && window.annzarro.getDataset().status === 'open'", timeout=60)
        until(w.page, PLOTS, timeout=60)
        shutil.rmtree(data / "datasets" / "twin.zarr")
        w.read.clear()
        w.page.go_back()
        until(w.page, f"() => ({NOTICE})({json.dumps(['datasets/twin.zarr is not', str(data / 'twin.zarr')])})", timeout=60)
        waits.expect_stays(lambda: str(data / "twin.zarr") not in w.read and "twin.zarr" not in w.read,
                           "a dataset opened by itself would be read now", page=w.page, seconds=1.5)
        w.named("datasets/twin.zarr")
    finally:
        proc.terminate()
        proc.wait(10)


@pytest.mark.parametrize("fits", [True, False], ids=["same names", "other cells"])
def test_a_copied_link_of_a_dataset_outside_the_data_folder_asks_before_it_opens_one_of_the_name(local, chromium, tmp_path, fits):
    """The copy names the dataset by its file name alone, which the data folder has too, with the same cells and genes or with others."""
    root, data = local
    outside = tmp_path / "fixture_small.zarr"
    shutil.copytree(lh.FIXTURE, outside)
    w = Watched(chromium)
    w.page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=root)
    w.page.goto(lh.make_link(root, outside))
    w.drawn(outside)
    link = _share(w.page)
    assert "dataset_path=fixture_small.zarr" in link and str(tmp_path) not in urllib.parse.unquote(link)
    if not fits:
        link = w.page.evaluate("""async (link) => {
            const { decodeViewPayload, encodeViewPayload } = await import('/static/js/utils/deeplink.js');
            const [head, payload] = link.split('#view=');
            const view = await decodeViewPayload(payload);
            view.store.fp = { ...view.store.fp, data: 'other', cells: 'other' };
            return head + '#view=' + await encodeViewPayload(view);
        }""", link)
    reader = Watched(chromium)         # another reader: nothing in their Recent list
    reader.page.goto(link)
    here = data / "fixture_small.zarr"
    reader.not_opened("holds only its name, fixture_small.zarr", f"{here} has the same {'cells and genes; the numbers can differ' if fits else 'name, but other cells or genes'}")
    assert reader.page.url == link and reader.actions() == ["offer", "change", "later"]
    reader.press("offer")
    if not fits:        # known to have other cells: the page asks once more, as for any such dataset
        until(reader.page, "() => /This store differs/.test(document.querySelector('.notification-ask')?.innerText || '')", timeout=60)
        assert reader.page.locator(".js-plotly-plot").count() == 0
        reader.press("open")
    reader.drawn("fixture_small.zarr")

    card = Watched(chromium)
    card.page.goto(root + "/")
    card.page.evaluate("async (link) => { await window.annzarro.ready; window.annzarro.openLink(link); }", link)
    until(card.page, "() => !document.querySelector('#open-link-open').disabled", timeout=60)
    said = card.page.inner_text(".modal.show")
    assert "holds only its name" in said and str(here) in said and "available here" not in said and "On this server." not in said, said


def test_a_copied_link_offers_the_dataset_outside_that_is_in_the_readers_recent_list_too(local, chromium, tmp_path):
    root, data = local
    outside = tmp_path / "fixture_small.zarr"
    shutil.copytree(lh.FIXTURE, outside)
    w = Watched(chromium)
    w.page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=root)
    w.page.goto(root + "/")
    w.page.evaluate("async (p) => { await window.annzarro.ready; await window.annzarro.openDataset(p); }", str(outside))
    w.named(outside)
    link = _share(w.page)
    w.page.goto("about:blank")
    w.read.clear()
    w.page.goto(link)
    w.not_opened("holds only its name, fixture_small.zarr", data / "fixture_small.zarr", outside)
    assert w.actions() == ["change", "later"]


def _marked(link, **store):
    """``link`` with ``store`` in its view."""
    head, payload = link.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    view["store"] = store
    return head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


def test_a_link_of_a_data_folder_takes_no_dataset_of_the_folder_the_server_was_started_in(local, chromium):
    root, data = local
    name = os.path.relpath(lh.FIXTURE, lh.REPO).replace(os.sep, "/")      # the server runs in REPO
    link = _marked(lh.make_link(root, name), path=name, name="fixture_small.zarr", outside=False)
    w = Watched(chromium)
    w.page.goto(link)
    w.not_opened(f"The link was made for {name} in a data folder")
    assert w.page.url == link and "offer" in w.actions()
    old = Watched(chromium)
    old.page.goto(lh.make_link(root, name))      # a link that does not say it opens as it did
    until(old.page, PLOTS, timeout=60)


def test_the_link_of_a_dataset_of_the_start_folder_says_nothing_of_a_data_folder_and_opens(local, chromium):
    root, data = local
    name = os.path.relpath(lh.FIXTURE, lh.REPO).replace(os.sep, "/")
    w = Watched(chromium)
    w.page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=root)
    w.page.goto(lh.make_link(root, name))
    until(w.page, PLOTS, timeout=60)
    link = _share(w.page)
    again = Watched(chromium)
    again.page.goto(link)
    until(again.page, f"() => ({PLOTS})() || !!document.querySelector('.notification-ask')", timeout=60)
    assert again.page.locator(".notification-ask").count() == 0, again.page.inner_text(".notification-ask")
    assert set(again.read) == {name}, again.read


def test_a_new_link_of_the_data_folder_opens_and_the_card_tells_other_cells(local, chromium):
    root, data = local
    w = Watched(chromium)
    w.page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=root)
    w.page.goto(lh.make_link(root, "fixture_small.zarr"))
    w.drawn("fixture_small.zarr")
    link = _share(w.page)
    reader = Watched(chromium)
    reader.page.goto(link)
    reader.drawn("fixture_small.zarr")
    assert reader.page.locator(".notification-ask").count() == 0
    fp = json.loads(urllib.request.urlopen(f"{root}/api/v1/data/fingerprint?wait=10&dataset_path=fixture_small.zarr").read())["fingerprint"]
    other = _marked(lh.make_link(root, "fixture_small.zarr"), path="fixture_small.zarr", name="fixture_small.zarr", fp={**fp, "data": "other", "cells": "other"})
    reader.page.evaluate("(link) => { window.annzarro.openLink(link); }", other)
    until(reader.page, "() => !document.querySelector('#open-link-open').disabled", timeout=60)
    said = reader.page.inner_text(".modal.show")
    assert "available here" not in said and "with other cells or genes than the link was made for" in said, said
