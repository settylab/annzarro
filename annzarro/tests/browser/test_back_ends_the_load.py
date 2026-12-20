"""Back and Undo end the dataset load of the view they leave, with the cells that view asked for: neither may come in place under the view gone
back to. The views here name no cells (a small dataset opens on every cell), so whatever such a load leaves behind would be kept.

The answers of the server are held until the moment a test is about. Chromium and WebKit.
Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import time
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.loading_helpers import OPEN_TILES, make_link, start_server
from annzarro.tests.browser.test_view_undo import _paste_link
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import wait_for_open

MINE = ["cell-plot-A", "cell-table-C", "gene-plot-B"]
FORTY = {"n": 40, "seed": 0}
COUNT = "() => document.getElementById('cell-count').textContent"
STATUS = "() => window.annzarro.getDataset().status"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture(params=["chromium", "webkit"])
def page(request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        page = browser.new_context(viewport={"width": 1400, "height": 900}).new_page()
        yield page
        page.unroute_all(behavior="ignoreErrors")
        browser.close()


class _Held:
    """The requests `match` says yes to wait until `release`."""

    def __init__(self, page):
        self.page, self.match, self.routes = page, {}, {}
        page.route("**/api/v1/**", self._on)

    def hold(self, name, match):
        self.match[name], self.routes[name] = match, []

    def _on(self, route):
        url = urllib.parse.unquote(route.request.url)
        for name, match in self.match.items():
            if match(url):
                self.routes[name].append(route)
                return
        route.continue_()

    def wait(self, name):
        end = time.monotonic() + 30
        while not self.routes[name]:
            assert time.monotonic() < end, f"the case: no request for {name} was held"
            self.page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")      # lets the page and the route handler run

    def release(self, name):
        del self.match[name]
        for route in self.routes[name]:
            try:
                route.continue_()
            except playwright.Error:
                pass      # the page ended it


def _link(root, store, subset):
    head, payload = make_link(root, store, ["cell-plot-A"]).split("#view=")
    view = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return head + "#view=" + base64.urlsafe_b64encode(json.dumps({**view, "subset": subset}).encode()).decode().rstrip("=")


def _start(page, server):
    """Three panels on every cell, and a step to go back from; returns the header's count."""
    root, data = server
    page.goto(make_link(root, data / "fixture_small.zarr"))
    wait_for_open(page)
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    count = page.evaluate(COUNT)
    assert "of" not in count, count
    return count


def _leave(page, way):
    page.evaluate("() => history.back()") if way == "Back" else page.click("#view-undo")


def _mine_stays(page, count):
    page.wait_for_function(f"() => ({STATUS})() === 'open' && ({OPEN_TILES})().length === 3", timeout=30000)
    expect_stays(lambda: (page.evaluate(COUNT), sorted(page.evaluate(OPEN_TILES))) == (count, MINE),
                 f"the view gone back to stands on its own cells, {count}, and a late answer changes nothing", page=page, seconds=2.0)


@pytest.mark.parametrize("way", ["Back", "Undo"])
def test_cells_that_arrive_while_back_looks_for_the_store_are_not_taken(page, server, way):
    """The view left waits for its cells; they come while the step still asks the server for its own dataset."""
    count = _start(page, server)
    held = _Held(page)
    held.hold("cells", lambda url: "/data/cells" in url)
    _paste_link(page, _link(server[0], server[1] / "fixture_small.zarr", FORTY))
    page.click("#open-link-open")
    held.wait("cells")
    held.hold("store", lambda url: "/fingerprint" in url)
    _leave(page, way)
    held.wait("store")
    held.release("cells")
    expect_stays(lambda: "40" not in page.evaluate(COUNT), "the cells of the view left come in place", page=page, seconds=2.0)
    held.release("store")
    _mine_stays(page, count)


@pytest.mark.parametrize("way", ["Back", "Undo"])
def test_the_cells_a_link_to_another_dataset_asked_for_are_not_asked_of_the_dataset_gone_back_to(page, server, way):
    """The other dataset is still being looked at, so its cells have not been asked for yet."""
    count = _start(page, server)
    held = _Held(page)
    _paste_link(page, _link(server[0], server[1] / "other_small.zarr", FORTY))
    held.hold("structure", lambda url: "/data/dataset_structure" in url and "other_small" in url)
    page.click("#open-link-open")
    held.wait("structure")
    _leave(page, way)
    _mine_stays(page, count)
    held.release("structure")
    _mine_stays(page, count)


def test_forward_opens_the_view_left_while_it_loaded(page, server):
    """The load that was ended is not taken for one that is done: Forward reads the dataset again, with the link's cells."""
    count = _start(page, server)
    held = _Held(page)
    held.hold("cells", lambda url: "/data/cells" in url)
    _paste_link(page, _link(server[0], server[1] / "fixture_small.zarr", FORTY))
    page.click("#open-link-open")
    held.wait("cells")
    page.evaluate("() => history.back()")
    held.release("cells")
    _mine_stays(page, count)
    page.evaluate("() => history.forward()")
    page.wait_for_function(f"() => ({STATUS})() === 'open' && ({OPEN_TILES})().length === 1 && ({COUNT})().startsWith('40 ')", timeout=30000)
