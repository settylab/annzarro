"""The hidden frame a drawing for an agent is made in. A drawing where the server lists one dataset, which has a default panel set: the frame that draws takes its set alone, opens nothing by
itself and asks nothing, with sign-in and without. And a frame that comes up too late: it is taken away, and nothing of it is in the next drawing.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.agent import wire  # noqa: E402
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


LIMIT = "const START_MS = 60000;"
FRAMES = "() => document.querySelectorAll('iframe').length"


class _Slow:
    """The browser, whose pages give a frame 15 s to start in place of 60, and in which the first frame's document, or its app, is held back."""

    def __init__(self, real, late):
        self.real, self.late, self.held, self.cut = real, late, [], 0

    def new_context(self, **options):
        context = self.real.new_context(**options)
        context.route("**/js/agents/stage-host.js", self._shorter)
        context.route("**/agent/stage*" if self.late == "document" else "**/js/main.js", self._first)
        return context

    def _shorter(self, route):
        answer = route.fetch()
        assert LIMIT in answer.text()
        self.cut += 1
        route.fulfill(response=answer, body=answer.text().replace(LIMIT, "const START_MS = 15000;"))

    def _first(self, route):
        of_a_frame = self.late == "document" or route.request.frame.parent_frame is not None
        if of_a_frame and not self.held:
            self.held.append(route)
        else:
            route.continue_()


@pytest.mark.parametrize("late", ["document", "app"])
def test_a_frame_that_comes_up_too_late_is_taken_away_and_is_in_no_later_drawing(server, browser, request, tmp_path, late):  # noqa: F811
    slow = _Slow(browser, late)
    world = World(server, slow, _agent_name(request), tmp_path)
    try:
        page = world.page()

        def drawn(panel, column, meanwhile=lambda: None):
            made = world.tool("render", dataset=world.a, set={"view": view_of({panel: plot(panel, color={"type": "obs", "key": column, "column": ""})})}, purpose="figure")
            world.user("POST", f"/api/v1/agent/renders/{made['id']}/consent", {})
            seen, frames = {}, []

            def ended():
                page.evaluate("() => new Promise((r) => setTimeout(r, 1000))")       # an agent may ask 60 times a minute
                frames.append(page.evaluate(FRAMES))
                if frames[-1]:
                    meanwhile()
                seen.update(world.tool("get_render", id=made["id"]))
                return seen["status"] in ("done", "partial", "failed")
            _wait(page, ended, "the drawing ends", 90)
            assert max(frames) <= 1, frames
            _wait(page, lambda: page.evaluate(FRAMES) == 0, "the frame is taken away", 10)
            return seen

        def picture(seen):
            assert seen["status"] == "done" and len(seen["results"]) == 1, seen
            read = world.agent.ask("POST", wire.MCP_PATH, {"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": seen["results"][0]["images"][0]["uri"]}})
            return base64.b64decode(read["result"]["contents"][0]["blob"])

        given_up = drawn("cell-plot-X", "grp")
        assert slow.cut and len(slow.held) == 1, "control: the shorter limit is served, and the first frame was held back"
        assert given_up["status"] == "failed" and "did not start" in str(given_up), given_up

        def comes_late():
            while slow.held and slow.held[-1] is not None:
                route = slow.held[-1]
                slow.held.append(None)
                route.continue_()
        after = drawn("cell-plot-Y", "A", comes_late)
        assert slow.held[-1] is None, "control: the late answer came while the next one was drawn"
        assert [r["panel"] for r in after["results"]] == ["cell-plot-Y"]
        assert picture(after) == picture(drawn("cell-plot-Y", "A")), "the same picture as with no late frame before it"
    finally:
        world.close()
