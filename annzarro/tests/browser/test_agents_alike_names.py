"""An agent's row with two datasets whose names differ in signs alone, or have one length in Japanese: a press at one is for that one, by what the
page sends and by what the server holds. Real server, real page.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

from annzarro.tests.browser.test_agents_levels import World, _open_panel, _serve, browser  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_agents_proposals import _store
from annzarro.tests.browser.waits import card_stood

ROW = ".agents-row"
TICKS, WORDS = f"{ROW} input[id$='-values']", f"{ROW} label[for$='-values']"
LISTS, IMAGES = f"{ROW} .agents-one-dataset select[id$='-images']", f"{ROW} .agents-one-dataset label[for$='-images']"
PAIRS = {"japanese": ("\u65e5\u672c.zarr", "\u6771\u4eac.zarr"), "a blank": ("a b.zarr", "a_b.zarr"), "plain": ("one.zarr", "other.zarr")}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    yield from _serve(tmp_path_factory, False, "  values: true\n")


@pytest.mark.parametrize("press", ["words", "tick", "Space twice", "word of the list", "keys in the list"])
@pytest.mark.parametrize("names", PAIRS.values(), ids=PAIRS)
def test_a_press_at_a_dataset_is_for_that_dataset(server, browser, tmp_path, names, press):  # noqa: F811
    world = World(server, browser, "Agent " + press, tmp_path)
    try:
        first, second = (os.path.join(os.path.dirname(world.a), name) for name in names)
        for path in (first, second):
            if not os.path.exists(path):
                _store(path)
        world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"datasets": [first, second], "add": True, "version": world.grant()["version"]})
        page = world.page()
        _open_panel(page)
        page.wait_for_function("(row) => document.querySelectorAll(`${row} .agents-scope`).length === 3", arg=ROW)
        page.evaluate("(row) => { for (const fold of document.querySelectorAll(`${row} details`)) fold.open = true; }", ROW)
        page.locator(TICKS).nth(2).wait_for()

        def sent(act):
            """The dataset of the page's request; back once the row is drawn anew."""
            drawn = page.locator(TICKS).nth(2).element_handle()
            with page.expect_response(lambda r: "/scope" in r.url and r.request.method == "POST") as answer:
                act()
            page.wait_for_function("(tick) => !tick.isConnected", arg=drawn)
            return answer.value.request.post_data_json["dataset"]

        def held():
            return [world.grant()["scopes"][path]["values"] for path in (first, second)]

        def images():
            return [world.grant()["scopes"][path]["images"] for path in (first, second)]
        if press == "words":
            assert sent(page.locator(WORDS).nth(2).click) == second
        elif press == "tick":
            assert sent(page.locator(TICKS).nth(2).click) == second
        elif "list" in press:           # one step up is the user's own Ask, two are Off: neither has a question
            page.wait_for_function("([lists]) => document.querySelectorAll(lists).length === 3", arg=[LISTS])
            page.locator(IMAGES).nth(2).click() if press == "word of the list" else page.locator(LISTS).nth(2).focus()
            assert sent(lambda: page.keyboard.press("ArrowUp")) == second
            assert sent(lambda: page.keyboard.press("ArrowUp")) == second, "the focus is where it was"
            assert images() == ["ask", "off"]
        else:
            page.locator(TICKS).nth(2).focus()
            card_stood(page)            # a tick that gives, in a fold just opened; none before the second Space, which takes away and counts at once
            assert sent(lambda: page.keyboard.press("Space")) == second and held() == [False, True]
            assert sent(lambda: page.keyboard.press("Space")) == second, "the focus is where it was"
        assert held() == [False, press in ("words", "tick")]
    finally:
        world.close()
