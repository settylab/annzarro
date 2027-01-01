"""A user opens a link to a dataset on network storage that is slow: slow to say what its files are, or over one narrow line.

Every plot comes, no word says that the dataset has changed, and choosing another color does not wait for that question over again.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import functools
import http.server
import threading
import time
import urllib.parse

import pytest

from annzarro.tests.browser.loading_helpers import FIXTURE, make_link, start_server
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)

PLOTS = ("cell-plot-A", "cell-plot-B", "cell-plot-C")
DRAWN = """(ids) => ids.every((id) => { const plot = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`);
    return plot && plot.data && plot.data.filter((t) => (t.x || []).length).reduce((n, t) => n + t.x.length, 0) >= 200; })"""
WATCH = """() => { window.__said = []; const look = () => { const found = (document.body.innerText.match(/[^\\n]*(has changed|written anew|does not answer)[^\\n]*/) || [])[0];
    if (found && !window.__said.includes(found)) window.__said.push(found); }; document.addEventListener('DOMContentLoaded', () => new MutationObserver(look).observe(document.body, { childList: true, subtree: true, characterData: true })); }"""


class _Slow(http.server.SimpleHTTPRequestHandler):
    says, answers, line, speed = 0.0, 0.0, threading.Lock(), None
    takes = threading.Event().wait      # the store's own slowness, in its own thread: the row waits for nothing by the clock

    def do_HEAD(self):
        self.takes(self.says)
        super().do_HEAD()

    def do_GET(self):
        self.takes(self.answers)
        super().do_GET()

    def copyfile(self, source, outputfile):
        while piece := source.read(2048):
            if self.speed:
                with self.line:
                    self.takes(len(piece) / self.speed)
            outputfile.write(piece)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, _ = start_server(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(20)


@pytest.mark.parametrize("slow", [{"says": 7.0}, {"says": 0.2, "answers": 0.2, "speed": 60_000}], ids=["to say what its files are", "over one narrow line"])
def test_every_plot_comes_and_nothing_untrue_is_said(page, server, slow):  # noqa: F811
    handler = type("Slow", (_Slow,), slow)
    store = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=FIXTURE))
    store.daemon_threads = True
    threading.Thread(target=store.serve_forever, daemon=True).start()
    try:
        link = make_link(server, "@", PLOTS).replace(urllib.parse.quote("@", safe="/"), urllib.parse.quote(f"http://127.0.0.1:{store.server_port}/", safe="/"), 1)
        page.add_init_script(f"({WATCH})()")
        began = time.monotonic()
        page.goto(link)
        page.wait_for_function(DRAWN, arg=list(PLOTS), timeout=120000)
        print("DRAWN after", round(time.monotonic() - began, 1), "said", page.evaluate("() => window.__said"))
        assert page.evaluate("() => window.__said") == []
    finally:
        store.shutdown()
        store.server_close()
