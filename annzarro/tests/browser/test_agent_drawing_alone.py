"""A drawing for an agent knows nothing of the user's page: the cell the user has in focus is in no picture, and an image the agent reads holds the picture alone.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.agent import wire  # noqa: E402
from annzarro.headless.recipe import png_text  # noqa: E402
from annzarro.tests.browser.test_agents_levels import P1, World, _agent_name, _http, owner_server, plot, view_of  # noqa: E402,F401  (owner_server: fixture)
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_agents_proposals import _wait  # noqa: E402

PANELS = {P1: plot(P1, highlightFocusedCell=True),
          "gene-plot-G": {"id": "gene-plot-G", "title": "One cell", "x": {"type": "layer", "key": "X", "column": "", "locked": False}, "y": {"type": "var", "key": "mean", "column": ""}}}


def _drawn(world, page):
    """``{plot: (what the agent reads, the user's own copy)}`` of a set that names no cell in focus."""
    made = world.tool("render", dataset=world.a, set={"view": view_of(PANELS)}, purpose="figure")
    _http(world.root, "POST", f"/api/v1/agent/renders/{made['id']}/consent", {}, world.headers)
    seen = {}
    _wait(page, lambda: seen.update(world.tool("get_render", id=made["id"])) or seen["status"] in ("done", "partial", "failed"), "the drawing ends", 90)
    assert seen["status"] == "done", seen
    out = {}
    for result in seen["results"]:
        address = result["images"][0]["uri"]
        read = world.agent.ask("POST", wire.MCP_PATH, {"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": address}})
        held = page.evaluate("""async ([url, headers]) => { const r = await fetch(url, { headers }); const b = new Uint8Array(await r.arrayBuffer());
            return btoa(Array.from(b, (c) => String.fromCharCode(c)).join('')); }""", [f"/api/v1/agent/renders/{made['id']}/panels/{result['panel']}/png", world.headers])
        out[result["panel"]] = base64.b64decode(read["result"]["contents"][0]["blob"]), base64.b64decode(held)
    return out


@pytest.fixture
def world(owner_server, browser, request, tmp_path):  # noqa: F811
    made = World(owner_server, browser, _agent_name(request), tmp_path)
    yield made
    made.close()


def test_the_cell_the_user_has_in_focus_is_in_no_picture_an_agent_gets(world):
    page = world.page()
    pictures = []
    for cell in ("c5", "c60"):
        held = page.evaluate("""async (name) => { const { DataManager } = await import('/static/js/data-manager.js');
            const { SessionManager } = await import('/static/js/session-manager.js');
            DataManager.setFocusedCell(name); return [DataManager.getFocusedCell(), SessionManager.captureView().constants.focusedCell]; }""", cell)
        assert held == [cell, cell], "control: the user's own view has it in focus"
        pictures.append(_drawn(world, page))
        for panel, (read, own) in pictures[-1].items():
            assert png_text(read) is None and png_text(own), panel
            assert json.loads(png_text(own))["panel_set"]["view"]["constants"].get("focusedCell") != cell, "the drawing starts from the set, not from the user's page"
    for panel in PANELS:
        assert pictures[0][panel][0] == pictures[1][panel][0], f"{panel}: the same picture whatever the user has in focus"
