"""``Every dataset I can open`` in the row of an agent, and ``Take away``, against the real routes: a
server with agents on and without sign-in.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import time

from annzarro.tests.browser.agents_parts import unfold_datasets
from annzarro.tests.browser.test_agents_choose_datasets import GIVE, agents, browser_row, choosing, closed, made, tick, world  # noqa: F401
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401  (fixtures)

RULE = ".agents-row .agents-every"


def press(page, where, text):
    page.locator(f"{where} button", has_text=text).first.click()


def confirm(page, text):
    page.locator(".session-card-ask button", has_text=text).click()


def reads(agent, dataset):
    return not agent.tool("describe_dataset", dataset=dataset)["isError"]


def test_the_rule_reaches_a_dataset_that_comes_later(world, made):  # noqa: F811
    page = world.page()
    agents(page)
    assert not reads(world.agent, "b.zarr")
    press(page, RULE, "Every dataset I can open")
    confirm(page, "Let it")
    page.locator(RULE, has_text="Can read every dataset you can open, until").wait_for()
    assert reads(world.agent, "b.zarr")
    made("later.zarr")
    end = time.monotonic() + 90          # which datasets there are is kept for a minute
    while not reads(world.agent, "later.zarr"):
        assert time.monotonic() < end, "a dataset that came later is not reached"
        with page.expect_response(lambda r: "/agent/state" in r.url, timeout=30000):          # the page asks every few seconds
            pass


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
