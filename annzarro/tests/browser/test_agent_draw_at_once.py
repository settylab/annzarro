"""When a drawing begins, in a real page whose user never stops moving the mouse: at once after Draw, and with Always after half a minute. And the
worker that says meanwhile that the page still draws: a file of AnnZarro's, there as long as the page has a request.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import re
import time

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_levels import P1, browser, owner_server, plot, view_of, world  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_agents_proposals import _wait  # noqa: E402

MOVING = "() => { window._moves = setInterval(() => window.dispatchEvent(new PointerEvent('pointermove', { clientX: 300, clientY: 300 })), 100); }"
ROW = ".agents-drawing"


def _begun(world, page, made, seconds):      # noqa: F811
    """How long after the asking the drawing was no longer waiting, and every line the status showed meanwhile."""
    start, lines, seen = time.monotonic(), set(), {}

    def over():
        page.evaluate("() => new Promise((r) => setTimeout(r, 1000))")          # an agent may ask 60 times a minute
        lines.update(page.locator(ROW).all_inner_texts())
        seen.update(world.tool("get_render", id=made["id"]))
        if seen["status"] == "waiting_idle":
            assert "quiet moment" in seen["status_why"], seen
        return seen["status"] in ("drawing", "done", "partial", "failed")
    _wait(page, over, "the drawing begins", seconds)
    begun = time.monotonic() - start
    _wait(page, lambda: over() and seen["status"] != "drawing", "the drawing ends", 60)
    assert seen["status"] == "done", seen
    return begun, lines


def test_a_mouse_that_never_rests_holds_no_drawing_after_draw_and_with_always_only_half_a_minute(world):      # noqa: F811
    page = world.page()
    page.click("#btn-agents")
    page.evaluate(MOVING)
    asked = {"dataset": world.a, "set": {"view": view_of({P1: plot(P1)})}, "purpose": "check"}
    made = world.tool("render", **asked)
    assert made["status"] == "waiting_for_user" and "press Draw" in made["status_why"]
    page.locator(f".agents-card[data-render='{made['id']}'] button:text-is('Draw')").click(timeout=30000)
    pressed, lines = _begun(world, page, made, 25)
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.a, "images": "on", "values": False, "version": world.grant()["version"]})
    held, more = _begun(world, page, world.tool("render", **asked), 60)
    assert pressed < 20 < held < 50, (pressed, held)
    said = " ".join(lines | more)
    assert "Drawing 1 plot for" in said and "Cancel" in said and "pause" not in said and "Draw now" not in said, said


def test_the_worker_is_a_file_of_annzarro_and_ends_with_the_drawing_and_at_lock(world):      # noqa: F811
    page = world.page()
    page.click("#btn-agents")
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.a, "images": "on", "values": False, "version": world.grant()["version"]})
    asked = {"dataset": world.a, "set": {"view": view_of({P1: plot(P1)})}, "purpose": "figure"}

    def waits_with_a_worker():
        page.evaluate(MOVING)
        world.tool("render", **asked)
        _wait(page, lambda: len(page.workers) == 1, "the page has the drawing and a worker", 40)
        assert re.fullmatch(re.escape(world.root) + r"/static/v-[^/]+/js/agents/beat-worker\.js", page.workers[0].url), page.workers[0].url

    waits_with_a_worker()
    page.evaluate("() => clearInterval(window._moves)")
    _wait(page, lambda: not page.workers, "the drawing ends, and the worker with it", 60)
    waits_with_a_worker()
    page.locator("#agents-panel button:text-is('Lock')").click()
    _wait(page, lambda: not page.workers, "the worker ends at Lock", 15)
