"""A table that waits for the rows of other cells says "Updating…" until it has them, also when it is told of them twice.

The second load replaces the first, which ends a moment later and takes away only its own mark: with one mark for both, the old rows stood
there with nothing saying that they are old. The column is held until the test lets it go.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.integration import present_state as ps  # noqa: E402

BADGE = f".tile[data-tile-id='{ps.T}'] .ps-tag[data-tag='wait']"
INFO = f".tile[data-tile-id='{ps.T}'] .dataTables_info"


def test_a_table_told_twice_of_other_cells_says_updating_until_it_has_them(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, config="ui:\n  confirm_links: false\n", prepare=lambda folder: ps.write_store(folder / "cells.zarr"))
    view = {**ps.panel_set(ps.TABLE)["view"], "subset": {"mode": "random", "n": 500, "seed": 0, "part": 0}}
    link = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    hold, held = [], []
    try:
        with playwright.sync_playwright() as p:
            page = p.chromium.launch().new_page(viewport={"width": 1500, "height": 1000})
            page.route("**/api/v1/data/obs?*", lambda route: held.append(route) if hold else route.continue_())
            page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(data / 'cells.zarr'), safe='/')}#view={link}")
            playwright.expect(page.locator(INFO)).to_contain_text("filtered", timeout=60000)
            hold.append(True)
            page.click("#subset-part-next")
            page.wait_for_selector(BADGE)
            page.evaluate("() => { window.PanelManager.notifyPanels('subsetChanged', {}); }")
            # the badge comes 250 ms after a wait begins, so it may be put anew once
            page.wait_for_selector(BADGE, state="attached", timeout=5000)
            expect_stays(lambda: page.evaluate("(s) => !!document.querySelector(s) || performance.now() - (window.__gone ??= performance.now()) < 600", BADGE),
                         "the old rows are never without the mark while the answer is held", page=page, seconds=1.5)
            hold.clear()
            for route in held:
                try:
                    route.continue_()
                except playwright.Error:      # its load was replaced: nobody waits for this answer
                    pass
            page.wait_for_selector(BADGE, state="detached")
            expect_stays(lambda: page.locator(BADGE).count() == 0, "no mark may come back once the rows are there", page=page)
    finally:
        proc.terminate()
        proc.wait(10)
