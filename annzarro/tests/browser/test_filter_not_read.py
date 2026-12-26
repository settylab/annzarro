"""A link or panel set whose filter this AnnZarro cannot read opens, and the page says once that the filter is not applied, or that a part of it was not read.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json

import pytest

from annzarro.tests.browser.subset_menu_helpers import PLOT, link, make_stores, wait_count
from annzarro.tests.e2e.dsb_servers import Session, start

DONOR = {"col": "donor", "op": "in", "values": ["donor_1"]}
SAID = ".notification:has-text('could not be read')"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("filter_not_read")
    data = tmp / "data"
    data.mkdir()
    make_stores(data)
    base, proc = start(tmp, data)
    yield base, str(data / "a.zarr")
    proc.terminate()
    proc.wait(20)


def _view(url, subset):
    enc = url.split("#view=")[1]
    return {**json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4))), "subset": subset}


def _with(url, subset):
    head, view = url.split("#view=")[0], _view(url, subset)
    return head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


@pytest.mark.parametrize("subset,count,said", [
    ({"where": [{**DONOR, "op": "matches"}]}, "600", "The filter of this link could not be read, so all cells are shown."),
    ({"conditions": [DONOR]}, "600", "The filter of this link could not be read, so all cells are shown."),
    ({"where": [DONOR], "within": 3}, "100 of 600", "A part of the filter of this link could not be read, so other cells may be shown than it says."),
    ({"where": [DONOR]}, "100 of 600", None)], ids=["an operator", "a key for where", "one key more", "well formed"])
def test_a_link_says_what_of_its_filter_was_not_read(server, subset, count, said):
    s = Session(server[0], width=1400, height=900)
    page = s.page
    try:
        page.goto(_with(link(*server), subset))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}'] .js-plotly-plot", timeout=60_000)
        wait_count(page, count)
        if said:
            page.locator(SAID).wait_for(timeout=30_000)
            assert said in page.locator(SAID).inner_text() and page.locator(SAID).count() == 1
        page.evaluate("async (id) => { await window.annzarroHeadless.settled([id], { timeoutMs: 30000 }); }", PLOT)
        assert page.locator(SAID).count() == (1 if said else 0)
        page.reload()      # the address holds what the page shows now, and nothing of what it could not read
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}'] .js-plotly-plot", timeout=60_000)
        wait_count(page, count)
    finally:
        s.close()


def test_one_notice_says_both_that_the_filter_was_not_read_and_that_the_fields_differ(server):
    """The notice is about the filter first: its title stays when the dataset has changed too."""
    s = Session(server[0], width=1400, height=900)
    page = s.page
    try:
        page.goto(link(*server))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}'] .js-plotly-plot", timeout=60_000)
        page.wait_for_function("() => { const v = window.sessionManager.captureView(); return !!(v.store && v.store.fp && v.store.fp.meta); }", timeout=30_000)
        view = page.evaluate("() => window.sessionManager.captureView()")
        view["store"]["fp"]["meta"] = "0" * len(view["store"]["fp"]["meta"])
        view["subset"] = {"where": [{**DONOR, "op": "matches"}]}
        url = link(*server).split("#view=")[0] + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
        page.goto("about:blank")
        page.goto(url)
        said = page.locator(SAID)
        said.wait_for(timeout=60_000)
        assert said.count() == 1 and "Filter not read" in said.inner_text() and "fields differ" in said.inner_text()
    finally:
        s.close()


@pytest.mark.parametrize("op,count", [("matches", "600"), ("in", "100 of 600")], ids=["an operator", "well formed"])
def test_a_panel_set_says_that_its_filter_was_not_read(server, op, count):
    base, store = server
    s = Session(base, width=1400, height=900)
    page = s.page
    try:
        document = {"dataset": store, "view": _view(link(base, store), {"where": [{**DONOR, "op": op}]})}
        page.click("#btn-load-session")
        page.wait_for_selector("#session-modal", state="visible")
        page.click("#toggle-upload-btn")
        page.set_input_files("#session-file-upload", files=[{"name": f"filter_{op}.json", "mimeType": "application/json", "buffer": json.dumps(document).encode()}])
        page.locator("#upload-card .session-load").click(timeout=30_000)
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}'] .js-plotly-plot", timeout=60_000)
        wait_count(page, count)
        if op == "matches":
            page.locator(SAID).wait_for(timeout=30_000)
            assert "The filter of this view could not be read, so all cells are shown." in page.locator(SAID).inner_text()
        page.evaluate("async (id) => { await window.annzarroHeadless.settled([id], { timeoutMs: 30000 }); }", PLOT)
        assert page.locator(SAID).count() == (1 if op == "matches" else 0)
    finally:
        s.close()
