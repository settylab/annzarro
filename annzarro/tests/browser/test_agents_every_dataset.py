"""``Every dataset I can open`` in the row of an agent, and ``Take away``, against the real routes: a
server with agents on and without sign-in.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import time

import pytest

from annzarro.tests.browser.agents_parts import unfold_datasets
from annzarro.tests.browser.test_agents_choose_datasets import GIVE, agents, browser_row, choosing, closed, made, tick, world  # noqa: F401
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401  (fixtures)
from annzarro.tests.browser.waits import card_stood

RULE = ".agents-row .agents-every"


def press(page, where, text):
    page.locator(f"{where} button", has_text=text).first.click()


def confirm(page, text):
    page.wait_for_function("() => ![...document.querySelectorAll('.session-card-ask')].some((ask) => ask.textContent.includes('is counting your datasets'))")
    page.locator(".session-card-ask button", has_text=text).click()


def reads(agent, dataset):
    return not agent.tool("describe_dataset", dataset=dataset)["isError"]


def test_the_rule_reaches_a_dataset_that_comes_later(world, made):  # noqa: F811
    page = world.page()
    agents(page)
    assert not reads(world.agent, "b.zarr")
    press(page, RULE, "Every dataset I can open")
    page.locator(".session-card-ask", has_text="AnnZarro found 2 datasets.").wait_for()
    assert world.grant()["every"] is None, "it is said before the answer"
    confirm(page, "Let it")
    page.locator(RULE, has_text="Can read every dataset you can open, until").wait_for()
    assert reads(world.agent, "b.zarr")
    made("later.zarr")
    end = time.monotonic() + 90          # which datasets there are is kept for a minute
    while not reads(world.agent, "later.zarr"):
        assert time.monotonic() < end, "a dataset that came later is not reached"
        with page.expect_response(lambda r: "/agent/state" in r.url, timeout=30000):          # the page asks every few seconds
            pass


FOUND = "AnnZarro found 4321 datasets; the search stopped at its limit, others are not included. Datasets in folders whose names"
PLACES = "() => [...document.querySelectorAll('.session-card-ask button')].map((b) => { const r = b.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })"


def _counting(page):
    """The question, open and at rest, while the server still counts; returns what lets the number come."""
    held = []
    page.route("**/api/v1/agent/every", lambda route: held.append(route))
    press(page, RULE, "Every dataset I can open")
    page.locator(".session-card-ask", has_text="AnnZarro is counting your datasets").wait_for()
    card_stood(page)

    def come():
        held.pop().fulfill(json={"count": 4321, "complete": False, "left_out": True})
        page.locator(".session-card-ask", has_text=FOUND).wait_for()
    return come


@pytest.mark.parametrize("size", [(1440, 900), (320, 640)], ids=str)
def test_the_question_says_how_many_and_its_buttons_stay(world, size):  # noqa: F811
    page = world.page()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    agents(page)
    come = _counting(page)
    before = page.evaluate(PLACES)
    come()
    assert page.evaluate(PLACES) == before and len(before) == 2, "neither button moves"
    page.unroute_all(behavior="ignoreErrors")


def _pressed_as_it_comes(page, come):
    """Press "Let it" as the number comes; returns where that is, and how many ms after the words changed the page had the press."""
    box = page.locator(".session-card-ask button", has_text="Let it").bounding_box()
    at = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(*at)
    page.evaluate("""() => { const ask = document.querySelector('.session-card-ask'); window.__ms = null; let came = null;
        new MutationObserver(() => { came ??= performance.now(); }).observe(ask, { childList: true, characterData: true, subtree: true });
        document.addEventListener('pointerdown', () => { window.__ms = performance.now() - came; }, { capture: true, once: true }); }""")
    come()
    page.mouse.click(*at)
    return at, page.evaluate("() => window.__ms")


def test_a_press_as_the_number_comes_asks_to_look_first(world):  # noqa: F811
    page = world.page()
    agents(page)
    for _ in range(6):
        at, ms = _pressed_as_it_comes(page, _counting(page))
        if ms < 500:
            break
        # the machine was slow, so the press came late and may count: the question is asked once more
        page.wait_for_function("(rule) => document.querySelector('.agents-too-soon') || document.querySelector(rule).textContent.includes('Can read every dataset')", arg=RULE)
        counted = world.grant()["every"] is not None
        (press(page, RULE, "Only the ones I name") if counted else page.locator(".session-card-ask button", has_text="Cancel").click())
        page.locator(".session-card-ask").wait_for(state="detached")
        page.locator(f"{RULE} button", has_text="Every dataset I can open").wait_for()
    assert ms < 500, "the case: a press as the number comes"
    assert page.locator(".agents-too-soon").inner_text(timeout=3000) == "This has just changed. Look at it, then press again."
    assert world.grant()["every"] is None and page.locator(".session-card-ask", has_text=FOUND).count() == 1, "the question stands, and nothing is given"
    card_stood(page)
    page.mouse.click(*at)
    page.locator(RULE, has_text="Can read every dataset you can open, until").wait_for()
    page.unroute_all(behavior="ignoreErrors")


def test_the_row_sets_it_shows_what_was_used_takes_away_and_ends_it(world):  # noqa: F811
    page = world.page()
    agents(page)
    press(page, RULE, "Every dataset I can open")
    assert world.grant()["every"] is None, "it is asked first"
    confirm(page, "Let it")
    page.locator(RULE, has_text="Can read every dataset you can open, until").wait_for()
    assert reads(world.agent, "b.zarr")
    page.locator(f"{RULE} .agents-scope", has_text="Used: b.zarr").wait_for(timeout=30000)
    press(page, RULE, "Take away")
    confirm(page, "Take away")
    page.locator(RULE, has_text="Kept out: 1 dataset").wait_for()
    assert not reads(world.agent, "b.zarr") and reads(world.agent, "a.zarr") and page.locator(RULE, has_text="Used:").count() == 0
    unfold_datasets(page)
    press(page, ".agents-row", "Take away")          # the one given by name
    confirm(page, "Take away")
    page.locator(RULE, has_text="Kept out: 2 datasets").wait_for()
    assert world.grant()["datasets"] == [] and not reads(world.agent, "a.zarr")
    press(page, RULE, "Only the ones I name")
    page.locator(RULE, has_text="Every dataset I can open").wait_for()
    grant = world.grant()["every"]
    assert (grant["until"], grant["out"]) == (None, 2) and not reads(world.agent, "b.zarr"), "what is kept out stays on the list"


def test_one_choice_for_images_counts_for_a_dataset_that_was_never_named(world):  # noqa: F811
    page = world.page()
    agents(page)
    press(page, RULE, "Every dataset I can open")
    confirm(page, "Let it")
    images = page.locator(f"{RULE} select")
    images.wait_for()
    assert images.input_value() == "follow" and "Also datasets that are added later" in page.inner_text(RULE)
    with page.expect_response(lambda r: "/scope" in r.url and r.request.method == "POST") as answered:
        images.select_option("on")
        assert "and of new ones, are then always drawn without asking, also after this tab is closed" in page.inner_text(f"{RULE} .session-card-ask")
        confirm(page, "Allow always")
    assert answered.value.status == 200 and world.grant()["every"]["images"] == "on"
    press(page, RULE, "Renew for 7 days")
    page.wait_for_function("() => document.querySelector('.agents-every select')?.value === 'on'")
    press(page, RULE, "Only the ones I name")
    images.wait_for(state="detached")
    press(page, RULE, "Every dataset I can open")
    confirm(page, "Let it")
    images.wait_for()
    assert images.input_value() == "ask", "it ended with the rule"


def test_a_dataset_is_kept_out_before_the_rule_begins_and_let_back_in(world):  # noqa: F811
    page = world.page()
    agents(page)
    choosing(page, f"{RULE} button:has-text('Keep datasets out')")
    tick(page, world.b)
    assert page.inner_text(GIVE) == "Keep out 1 dataset"
    page.click(GIVE)
    closed(page)
    page.locator(RULE, has_text="Kept out: 1 dataset").wait_for()
    press(page, RULE, "Every dataset I can open")
    confirm(page, "Let it")
    page.locator(RULE, has_text="Can read every dataset you can open, until").wait_for()
    assert world.tool("whoami")["datasets"] == ["a.zarr"] and not reads(world.agent, "b.zarr")
    page.locator(f"{RULE} summary", has_text="Kept out").click()
    page.locator(f"{RULE} .agents-scope", has_text="b.zarr").wait_for()
    press(page, f"{RULE} .agents-every-list", "Let the agent read it")
    page.wait_for_function("() => !document.querySelector('.agents-every').textContent.includes('Kept out')")
    assert reads(world.agent, "b.zarr")


def test_its_rows_have_their_names_while_the_next_state_is_on_its_way(world, made):  # noqa: F811
    """One dataset used under the rule and one of the same name given beside it, then taken away: each answer brings the names."""
    south = made("south/b.zarr")
    page = world.page()
    agents(page)
    press(page, RULE, "Every dataset I can open")
    confirm(page, "Let it")
    page.locator(RULE, has_text="Can read every dataset you can open, until").wait_for()
    assert reads(world.agent, "b.zarr")
    used, given = page.locator(f"{RULE} .agents-scope", has_text="Used:"), page.locator(".agents-row .agents-scope-name")
    used.wait_for(timeout=30000)
    held, holding = [], []
    page.route("**/api/v1/agent/state*", lambda route: held.append(route) if holding else route.continue_())

    def late(press_it, count):
        """What the rows say after ``press_it`` while the state is held back, once ``count`` datasets are given by name."""
        with page.expect_request(lambda r: "/agent/state" in r.url, timeout=30000):      # listens first: one that is held back is heard too
            holding.append(True)
            press_it()
        page.wait_for_function("n => document.querySelectorAll('.agents-row .agents-scope-name').length === n", arg=count, timeout=30000)
        said = given.all_text_contents(), used.all_text_contents()
        holding.clear()
        while held:
            held.pop().continue_()
        return said

    choosing(page, ".agents-row button:has-text('Choose datasets')")
    page.fill("#dsb-search", "b.zarr")
    browser_row(page, south).locator(".dsb-name").click()
    names, of_used = late(lambda: page.click(GIVE), 2)
    assert "south" in names[1] and len(of_used) == 1 and "south" not in of_used[0], (names, of_used)
    unfold_datasets(page)
    page.locator(".agents-row button[aria-label*='south']", has_text="Take away").click()
    names, of_used = late(lambda: confirm(page, "Take away"), 1)
    assert "a.zarr" in names[0] and "b.zarr" in of_used[0] and "south" not in of_used[0], (names, of_used)


def test_the_two_buttons_of_the_rule_do_not_touch(world):  # noqa: F811
    page = world.page()
    agents(page)
    every, out = (page.locator(f"{RULE} button", has_text=text).bounding_box() for text in ("Every dataset I can open", "Keep datasets out"))
    assert out["y"] - (every["y"] + every["height"]) >= 4 or out["x"] >= every["x"] + every["width"] + 4
