"""A dataset opened by its address (http): the page of a link draws its plots and lists its table, on a local server and on one that keeps to
its data folders. And it is the dataset at that address, also where the data folder holds one of the same name.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import functools
import http.server
import os
import shutil
import threading

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: F401  (required: fail, do not skip)
else:
    pytest.importorskip("playwright.sync_api")
pytest.importorskip("aiohttp")

from playwright.sync_api import sync_playwright  # noqa: E402

from annzarro.tests.browser import loading_helpers as lh  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402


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
def test_a_link_to_an_address_draws_its_plots_and_lists_its_table(tmp_path_factory, addresses, how, name):
    address = addresses + name
    root, proc, _ = lh.start_server(tmp_path_factory, config=None if how == "local" else "server:\n  follow_symlinks_outside: false\n")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            refused, prints = [], []
            page.on("response", lambda r: refused.append((r.status, r.url)) if "/api/v1/" in r.url and r.status >= 400 else None)
            page.on("response", lambda r: prints.append(r.status) if "/data/fingerprint" in r.url else None)
            page.goto(lh.make_link(root, address))
            until(page, """() => ['cell-plot-A', 'gene-plot-B'].every(id => (document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`)?.data || [])
                .some(t => (t.x || []).length))""", timeout=60)
            until(page, """() => /of [1-9]/.test(document.querySelector('.tile[data-tile-id="cell-table-C"] .dataTables_info')?.textContent || '')""", timeout=60)
            assert prints and refused == [], (prints, refused)
            assert f"Opened {address}" in page.inner_text("body")
            browser.close()
    finally:
        proc.terminate()
        proc.wait(10)
