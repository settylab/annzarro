"""A dataset that does not open, after another one whose load was ended: the notice names the dataset that is open, and that one is on screen.

Chromium and WebKit. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json

import pytest

from annzarro.tests.browser.loading_helpers import OPEN_TILES
from annzarro.tests.browser.test_back_ends_the_load import COUNT, MINE, STATUS, _Held, _start, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_back_past_an_ended_load import server  # noqa: F401  (a fixture)

OPEN = "(path) => { window.__opened = window.annzarro.openDataset(path); }"
NOTICE = "() => [...document.querySelectorAll('#notification-container .notification')].map(e => e.textContent).find(t => t.includes('Dataset not opened')) || ''"
DRAWN = "() => document.querySelectorAll('.js-plotly-plot .main-svg').length > 0 && !document.querySelector('.tile-container .is-loading')"


@pytest.mark.parametrize("at", ["/data/dataset_structure", "/data/cells"], ids=["structure", "cells"])
def test_the_notice_names_the_dataset_that_is_open(page, server, at):  # noqa: F811
    root, data = server
    count = _start(page, server)
    held = _Held(page)
    held.hold("other", lambda url: at in url and "other_small" in url)
    page.evaluate(OPEN, str(data / "other_small.zarr"))
    held.wait("other")
    page.route(lambda url: "/data/dataset_structure" in url and "goes_small" in url, lambda route: route.fulfill(
        status=500, content_type="application/json", body=json.dumps({"error": "could not be read"})))
    page.evaluate(OPEN, str(data / "goes_small.zarr"))
    page.wait_for_function(f"() => ({NOTICE})() !== ''", timeout=30000)
    said = page.evaluate(NOTICE)
    assert "fixture_small.zarr is still open" in said, said
    assert "other_small" not in said
    page.wait_for_function(f"() => ({STATUS})() === 'open'", timeout=30000)
    assert page.evaluate("() => window.annzarro.getDataset().path").endswith("fixture_small.zarr")
    assert page.evaluate(COUNT).split()[0] == count.split()[0]
    assert sorted(page.evaluate(OPEN_TILES)) == MINE
    page.wait_for_function(DRAWN, timeout=30000)
