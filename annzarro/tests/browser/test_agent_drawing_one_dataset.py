"""A drawing for an agent where the server lists one dataset, which has a default panel set: the frame that draws takes its set alone, opens nothing by
itself and asks nothing, with sign-in and without.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.agent.plotspec.store import store_set  # noqa: E402
from annzarro.tests.browser import test_agents_levels as levels  # noqa: E402
from annzarro.tests.browser.test_agents_levels import P1, World, _agent_name, plot, view_of  # noqa: E402
from annzarro.tests.browser.test_agents_proposals import _store, _wait  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)


def _one_with_a_default_set(path):
    if path.name == "b.zarr":
        return
    _store(path)
    store_set(path, {"name": "The usual view", "view": view_of({"cell-plot-S": plot("cell-plot-S")})})


@pytest.fixture(scope="module", params=[False, True], ids=["without sign-in", "with sign-in"])
def server(request, tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(levels, "_store", _one_with_a_default_set)
        yield from levels._serve(tmp_path_factory, request.param)


def test_the_only_dataset_with_a_default_set_is_drawn_for_an_agent(server, browser, request, tmp_path):  # noqa: F811
    world = World(server, browser, _agent_name(request), tmp_path)
    try:
        page = world.page()
        for again in range(2):      # the next drawing of the agent waits for the end of the first
            made = world.tool("render", dataset=world.a, set={"view": view_of({P1: plot(P1, color={"type": "obs", "key": "A", "column": ""})})}, purpose="figure")
            world.user("POST", f"/api/v1/agent/renders/{made['id']}/consent", {})
            seen, asked = {}, []

            def ended():
                page.evaluate("() => new Promise((r) => setTimeout(r, 1000))")       # an agent may ask 60 times a minute
                seen.update(world.tool("get_render", id=made["id"]))
                asked.extend(page.evaluate("""() => [...document.querySelectorAll('iframe[data-az-stage]')].flatMap((f) => {
                    const d = f.contentDocument; return d ? [...d.querySelectorAll('[role=dialog], [role=alertdialog]')].map((n) => n.textContent.trim().slice(0, 120)) : []; })"""))
                assert not asked, f"the frame asks where nobody sees it: {asked[0]}"
                return seen["status"] in ("done", "partial", "failed")
            _wait(page, ended, "the drawing ends", 90)
            assert seen["status"] == "done", (again, seen)
    finally:
        world.close()
