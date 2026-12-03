"""Links across servers and apps (design-next/portable-links.md), in a real browser.

Slice A, the address bar: a link whose view cannot be trusted still opens the dataset it names, with a notice, and applies none of the view.

- a payload of a codec this version does not know (`z2.`), or a view of a newer format (`v: 2`), says "needs a newer AnnZarro";
- a payload that inflates past the 8 MB cap is cut off while it streams (a deflate bomb of 12 MB opens in seconds, with a notice).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import urllib.parse
import zlib

import pytest

from annzarro.tests.browser.test_subset_filter_carry import _store, _toast
from annzarro.tests.e2e.dsb_servers import Session, _require, start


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
    ("format", _legacy({**PLOT_VIEW, "v": 2})),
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
