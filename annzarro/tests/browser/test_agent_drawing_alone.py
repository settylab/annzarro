"""A drawing for an agent knows nothing of the user's page: the cell the user has in focus is in no picture, and an image the agent reads holds the picture alone.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import re

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.agent import wire  # noqa: E402
from annzarro.headless.recipe import png_text  # noqa: E402
from annzarro.tests.agent.plotspec.store import store_set  # noqa: E402
from annzarro.tests.browser import test_agents_levels as levels  # noqa: E402
from annzarro.tests.browser.test_agents_levels import P1, World, _agent_name, _http, plot, view_of  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_agents_proposals import N, _store, _wait  # noqa: E402
from annzarro.tests.server.test_focus_rows import _array  # noqa: E402
from annzarro.tests.zarr_compat import open_group  # noqa: E402

PANELS = {P1: plot(P1, highlightFocusedCell=True),
          "gene-plot-G": {"id": "gene-plot-G", "title": "One cell", "x": {"type": "layer", "key": "X", "column": "", "locked": False}, "y": {"type": "var", "key": "mean", "column": ""}}}


def _store_with_neighbors(path):
    _store(path)
    for name, color in (("by-name", {"type": "obs", "key": "_index", "column": ""}), ("plain", {"type": "obs", "key": "A", "column": ""})):
        store_set(path, {"name": name, "view": view_of({"cell-plot-S": plot("cell-plot-S", color=color)})}, name)
    _array(open_group(str(path), "r+").create_group("obsp"), "near", np.random.default_rng(2).random((N, N), dtype=np.float32))


@pytest.fixture(scope="module")
def owner_server(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(levels, "_store", _store_with_neighbors)
        yield from levels._serve(tmp_path_factory, False)


def _drawn(world, page, panels=PANELS, answers=None, **view):
    """``{plot: (what the agent reads, the user's own copy)}`` of a set that names no cell in focus; ``answers`` gets what ``get_render`` said."""
    made = world.tool("render", dataset=world.a, set={"view": view_of(panels, **view)}, purpose="figure")
    _http(world.root, "POST", f"/api/v1/agent/renders/{made['id']}/consent", {}, world.headers)
    seen = {}

    def ended():
        page.evaluate("() => new Promise((r) => setTimeout(r, 1000))")       # an agent may ask 60 times a minute
        seen.update(world.tool("get_render", id=made["id"]))
        return seen["status"] in ("done", "partial", "failed")
    _wait(page, ended, "the drawing ends", 90)
    assert seen["status"] == "done", seen
    if answers is not None:
        answers.append(json.dumps(seen))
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
            assert "focusedCell" not in json.loads(png_text(own))["panel_set"]["view"].get("constants", {}), "the drawing starts from the set, not from the user's page"
    for panel in PANELS:
        assert pictures[0][panel][0] == pictures[1][panel][0], f"{panel}: the same picture whatever the user has in focus"


WORDS = "the cell in focus"
FOLLOWS = {"type": "obsp", "key": "near", "column": "", "locked": False}


def _following(worded):
    """A plot over genes, one with its axis and one with its color on the cell in focus; ``worded``: the axes titled by hand, as a drawing without names has them."""
    gene = {"x": {"type": "layer", "key": "X", "column": "", "locked": False}, "y": {"type": "var", "key": "mean", "column": ""}}
    title = {"gene-plot-G": {"xaxisTitle": f"layer.X \u00b7 {WORDS}"}, "cell-plot-N": {"xaxisTitle": f"obsp.near \u00b7 {WORDS}"}} if worded else {}
    return {"gene-plot-G": {"id": "gene-plot-G", "title": "One cell", **gene, **title.get("gene-plot-G", {})},
            "cell-plot-N": plot("cell-plot-N", x=FOLLOWS, highlightFocusedCell=False, **title.get("cell-plot-N", {}))}


@pytest.mark.parametrize("values", [False, True], ids=["without values", "with values"])
def test_a_plot_of_the_cell_in_focus_names_no_cell_without_values(world, values):
    if values:
        world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.a, "images": "ask", "values": True, "version": world.grant()["version"]})
    page, answers = world.page(), []
    said, worded = _drawn(world, page, _following(False), answers), _drawn(world, page, _following(True))
    for panel in said:
        assert (said[panel][0] == worded[panel][0]) is not values, f"{panel}: the title is the cell's name with Values, the words without"
    colored = {"cell-plot-C": plot("cell-plot-C", color=FOLLOWS, highlightFocusedCell=False)}
    _drawn(world, page, colored, answers)
    if not values:
        assert not [text for text in answers if re.search(r"\bc0\b", text)], answers


def _asked(world, page, name, before_the_page_takes_it=lambda: None):
    """What ``get_render`` says at the end of a drawing of the stored set ``name``, or the answer that refused it."""
    made = world.tool("render", dataset=world.a, set=name, purpose="figure")
    if made["status"] == "invalid":
        return made
    before_the_page_takes_it()
    world.user("POST", f"/api/v1/agent/renders/{made['id']}/consent", {})
    seen = {}

    def ended():
        page.evaluate("() => new Promise((r) => setTimeout(r, 1000))")
        seen.update(world.tool("get_render", id=made["id"]))
        return seen["status"] in ("done", "partial", "failed")
    _wait(page, ended, "the drawing ends", 90)
    return seen


def _values(world, on):
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.a, "images": "ask", "values": on, "version": world.grant()["version"]})


@pytest.mark.parametrize("when", ["at the asking", "before the page takes it"])
def test_a_stored_plot_of_the_cell_names_is_drawn_for_no_agent_without_values(world, when):
    page = world.page()
    if when == "at the asking":
        said = _asked(world, page, "by-name")
        assert said["status"] == "invalid", said
    else:
        _values(world, True)
        said = _asked(world, page, "by-name", lambda: _values(world, False))
        assert said["status"] == "failed" and not said.get("results") and "needs Values" in said["status_why"], said
    plain = _asked(world, page, "plain")
    assert plain["status"] == "done" and plain["results"][0]["images"], "control: a stored set without the names is drawn as before"
