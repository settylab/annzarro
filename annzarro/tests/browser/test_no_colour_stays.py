"""A plot whose colour the user set to None keeps it on every way back to it; only a plot nobody gave a colour gets the dataset's default.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import urllib.parse

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests import zarr_compat  # noqa: E402
from annzarro.tests.browser import rapid_helpers as R  # noqa: E402
from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

FIRST = "fixture_small.zarr"
DEFAULT = {"cell-plot": "obs/leiden", "gene-plot": "var/highly_variable"}
NONE = "none/"
COLOUR = "([id, want]) => { const p = window.PanelManager.getPanel(id); const c = p && p.getConfig().color; return !!c && `${c.type}/${c.key}` === want; }"
#: the colour the address holds for the plot
WRITTEN = """async (id) => { const D = await import('/static/js/utils/deeplink.js'); const p = D.parseDeepLinkLocation(window.location);
  const v = p && p.payload ? await D.decodeViewPayload(p.payload) : null; const c = v && (v.layout.panelConfigs[id] || {}).color; return c ? c.type : null; }"""


def _prepare(data):
    R.prepare(data)
    path = data / FIRST
    zarr_compat.drop_consolidated(path)
    var = zarr_compat.open_group(path, mode="r+")["var"]
    zarr_compat.write_array(var, "highly_variable", np.arange(R.G) % 2 == 0).attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    var.attrs["column-order"] = [c for c in var.attrs["column-order"] if c != "highly_variable"] + ["highly_variable"]
    zarr_compat.consolidate(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=_prepare)
    yield root, data
    proc.terminate()
    proc.wait(10)


def _drawn(page, pid, colour):
    R.wait(page, f"{pid} to be drawn", R.DRAWN, arg=pid, timeout=60000)
    R.idle(page)
    R.wait(page, f"{pid} to have the colour {colour}", COLOUR, arg=[pid, colour], timeout=15000)


def _address(page, pid, kind):
    until(page, f"async ([id, want]) => (await ({WRITTEN})(id)) === want", arg=[pid, kind], timeout=30.0)      # awaits, as wait_for_function does not


@pytest.mark.parametrize("kind, route", [("cell-plot", r) for r in ("reload", "back and forward", "link", "panel set", "undo")] + [("gene-plot", "reload")])
def test_a_colour_set_to_none_stays_none(server, kind, route):
    root, data = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = context.new_page()
            R.Holder(page)
            page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(data / FIRST), safe='/')}")
            page.locator(f".tile-selector .panel-type-option[data-type='{kind}']").first.click()
            page.wait_for_selector(".tile .js-plotly-plot", timeout=60000)
            pid = page.locator(".tile:has(.js-plotly-plot)").first.get_attribute("data-tile-id")
            _drawn(page, pid, DEFAULT[kind])      # a new plot: the dataset's default
            _address(page, pid, DEFAULT[kind].split("/")[0])
            R.choose(page, pid, "color", R.COLORS["none"])
            _drawn(page, pid, NONE)
            _address(page, pid, "none")
            if route == "reload":
                page.reload()
            elif route == "back and forward":
                page.go_back()
                _drawn(page, pid, DEFAULT[kind])
                page.go_forward()
            elif route == "link":
                link = page.url
                page = context.new_page()
                R.Holder(page)
                page.goto(link)
            elif route == "panel set":
                page.click("#btn-save-session")
                page.fill("#session-name", "no-colour")
                page.click("#btn-confirm-session")
                page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null")
                page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
                R.Holder(page)
                page.goto(root)
                page.wait_for_function("() => window.sessionManager && window.PanelManager")
                assert page.evaluate("(n) => window.sessionManager.loadSession(n)", "no-colour")["status"] == "success"
            elif route == "undo":
                R.choose(page, pid, "x", R.AXES["counts"])
                _drawn(page, pid, NONE)
                R.check_address(page, FIRST, {pid: ("counts", "umap1", "none")})
                page.click("#view-undo")
                page.wait_for_function("(id) => { const p = window.PanelManager.getPanel(id); return p && p.getConfig().x.key === 'X_umap'; }", arg=pid, timeout=30000)
            _drawn(page, pid, NONE)
            _address(page, pid, "none")
        finally:
            browser.close()
