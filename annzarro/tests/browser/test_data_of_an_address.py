"""Data requests that name a web address, in real browsers: AnnZarro's own page gets the data, a page of another site does not.

Needs Playwright with Chromium and WebKit; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI). Firefox runs where it is installed.
"""
import collections
import functools
import http.server
import os
import socket
import threading
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: F401  (required: fail, do not skip)
else:
    pytest.importorskip("playwright.sync_api")
pytest.importorskip("aiohttp")

from playwright.sync_api import sync_playwright  # noqa: E402

from annzarro.tests.browser import loading_helpers as lh  # noqa: E402

#: the requests that are made, each as HTML with the address in it
WAYS = {
    "image": '<img src="{}">', "script": '<script src="{}"></script>', "style": '<link rel="stylesheet" href="{}">', "frame": '<iframe src="{}"></iframe>',
    "fetch": '<script>fetch("{}", {{mode: "no-cors"}})</script>', "cors": '<script>fetch("{}").catch(() => 0)</script>',
}
NAME = os.path.basename(lh.FIXTURE)


class _Store(http.server.SimpleHTTPRequestHandler):
    """The fixture store at /<any word>/; ``asked`` counts the requests of each word."""
    asked = collections.Counter()

    def translate_path(self, path):
        word, _, rest = path.lstrip("/").partition("/")
        if self.command:
            _Store.asked[word] += 1
        return super().translate_path("/" + rest)

    def log_message(self, *args):
        pass


class _Elsewhere(http.server.BaseHTTPRequestHandler):
    """A site of its own: it answers with the HTML named in its address."""

    def do_GET(self):
        body = ("<!DOCTYPE html><title>elsewhere</title><body>" + urllib.parse.unquote(self.path.partition("?")[2])).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _serve(handler):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _tunnel(port):
    """Another port of this computer that leads to ``port``, as ``ssh -L`` makes one. Returns the listening socket."""
    listening = socket.create_server(("127.0.0.1", 0))

    def carry(a, b):
        try:
            while data := a.recv(65536):
                b.sendall(data)
        except OSError:
            pass
        finally:
            for s in (a, b):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def accept():
        while True:
            try:
                near, _ = listening.accept()
            except OSError:
                return
            far = socket.create_connection(("127.0.0.1", port))
            for pair in ((near, far), (far, near)):
                threading.Thread(target=carry, args=pair, daemon=True).start()
    threading.Thread(target=accept, daemon=True).start()
    return listening


@pytest.fixture(scope="module")
def places(tmp_path_factory):
    """(AnnZarro's address, the store's, the other site's port)."""
    store, elsewhere = _serve(functools.partial(_Store, directory=os.path.dirname(lh.FIXTURE))), _serve(_Elsewhere)
    root, proc, _ = lh.start_server(tmp_path_factory)
    yield root, f"http://127.0.0.1:{store.server_port}", elsewhere.server_port
    proc.terminate()
    proc.wait(10)
    for server in (store, elsewhere):
        server.shutdown()
        server.server_close()


@pytest.fixture(params=["chromium", "webkit", "firefox"])
def page(request):
    with sync_playwright() as p:
        if request.param == "firefox" and not os.path.exists(p.firefox.executable_path):
            pytest.skip("Playwright's Firefox is not installed")
        browser = getattr(p, request.param).launch()
        try:
            yield browser.new_page()
        finally:
            browser.close()


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"], ids=["another-site", "another-port"])
def test_a_page_elsewhere_reaches_no_store_through_the_server(places, page, request, host):
    root, store, port = places
    asked = {}
    for way, html in WAYS.items():
        word = f"{way}-{abs(hash(request.node.name))}"
        url = f"{root}/api/v1/data/info?dataset_path={store}/{word}/{NAME}"
        with page.expect_request(lambda r: r.url.startswith(f"{root}/api/v1/")) as made:       # the page's own address names the data too
            page.goto(f"http://{host}:{port}/?" + urllib.parse.quote(html.format(url)))
        made.value.response()       # answered, or given up by the browser
        asked[way] = _Store.asked[word]
    assert not any(asked.values()), " ".join(f"{way}:{n}" for way, n in asked.items())


@pytest.mark.parametrize("through", ["direct", "tunnel"])
def test_the_page_opened_by_a_link_elsewhere_gets_the_data(places, page, request, through):
    """A click on another site's link, then a reload: AnnZarro's page asks for the data itself."""
    root, store, port = places
    listening = None
    if through == "tunnel":
        listening = _tunnel(int(root.rsplit(":", 1)[1]))
        root = f"http://localhost:{listening.getsockname()[1]}"
    try:
        word = f"own-{abs(hash(request.node.name))}"
        answers = []
        page.on("response", lambda r: answers.append(r.status) if "/data/" in r.url and word in urllib.parse.unquote(r.url) else None)
        link = f"{root}/?dataset_path={store}/{word}/{NAME}"
        page.goto(f"http://{'127.0.0.1' if through == 'tunnel' else 'localhost'}:{port}/?" + urllib.parse.quote(f'<a href="{link}">open</a>'))
        for step in (lambda: page.click("a"), page.reload):
            answers.clear()
            with page.expect_response(lambda r: "/data/" in r.url and word in urllib.parse.unquote(r.url)):
                step()
            assert page.url.startswith(root)
            assert answers and 403 not in answers
        assert _Store.asked[word]
    finally:
        if listening:
            listening.close()
