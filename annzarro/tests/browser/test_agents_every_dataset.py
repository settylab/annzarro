"""``Every dataset I can open here, now and later`` where an agent is allowed and in its row, and ``Take away``, against the real routes: a
server with agents on and without sign-in.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import time

from annzarro.tests.browser.agent_standin import StandIn
from annzarro.tests.browser.agents_parts import show_part, unfold_datasets
from annzarro.tests.browser.test_agents_choose_datasets import (ALLOW, GIVE, IN_DIALOG, agents, browser_row, choosing, closed, granted, made, tick,  # noqa: F401
                                                                waiting, world)
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401  (fixtures)
from annzarro.tests.browser.waits import dialog_open

EVERY = "#agents-allow-every"
RULE = ".agents-row .agents-every"


def gone(page):
    page.wait_for_selector(".agents-dialog", state="detached")


def press(page, where, text):
    page.locator(f"{where} button", has_text=text).first.click()


def confirm(page, text):
    page.locator(".session-card-ask button", has_text=text).click()


def reads(agent, dataset):
    return not agent.tool("describe_dataset", dataset=dataset)["isError"]


def test_the_tick_at_allow_reaches_a_dataset_that_comes_later(world, made, tmp_path):  # noqa: F811
    page = world.page()
    agent = waiting(world, page, tmp_path)
    assert not page.is_checked(EVERY)
    page.uncheck("#agents-allow-ds-0")
    page.click(ALLOW)
    assert "Select at least one dataset." in page.inner_text(".agents-dialog"), "nothing at all is not an answer"
    page.check(EVERY)
    page.locator(".agents-dialog", has_text="AnnZarro found 2 datasets.").wait_for()
    assert "What it reads leaves this AnnZarro" in page.inner_text(".agents-dialog")
    page.click(ALLOW)
    gone(page)
    page.wait_for_selector(f".agents-row[data-grant='{agent.grant}']", state="attached")
    grant = granted(world, agent.grant)
    assert (grant["status"], grant["datasets"]) == ("allowed", []) and grant["every"]["until"]
    assert agent.collect()["status"] == "allowed"
    assert reads(agent, "b.zarr") and granted(world, world.gid)["every"] is None
    made("later.zarr")
    end = time.monotonic() + 90          # which datasets there are is kept for a minute
    while not reads(agent, "later.zarr"):
        assert time.monotonic() < end, "a dataset that came later is not reached"
        with page.expect_response(lambda r: "/agent/state" in r.url, timeout=30000):          # the page asks every few seconds
            pass


def test_the_tick_is_kept_while_the_user_chooses_and_is_off_at_the_next_agent(world, tmp_path):  # noqa: F811
    page = world.page()
    waiting(world, page, tmp_path)
    page.check(EVERY)
    choosing(page, IN_DIALOG)
    tick(page, world.b)
    page.click(GIVE)
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    assert page.is_checked(EVERY) and page.is_checked("#agents-allow-ds-1")
    page.click(ALLOW)
    gone(page)
    other = StandIn.here(world.state_dir, tmp_path / "other", "Next agent")
    show_part(page, "For you")
    page.locator(f".agents-card[data-grant='{other.grant}'] button", has_text="Review").click()
    dialog_open(page)
    assert not page.is_checked(EVERY)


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


def test_a_pasted_code_takes_the_tick_too(world, tmp_path):  # noqa: F811
    page = world.page()
    agents(page)
    connect = world.user("POST", "/api/v1/agent/prompt", {})["connect"]
    agent = StandIn(f"`annzarro agent connect {world.root} {connect} --name <a short name for yourself>`", tmp_path, "Pasted agent")
    page.fill("#agents-paste", agent.printed())
    page.click("#agents-panel button:has-text('Continue')")
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    page.uncheck("#agents-allow-ds-0")
    page.check(EVERY)
    page.click(ALLOW)
    gone(page)
    page.wait_for_function("() => document.querySelector('#agents-pane-you').textContent.includes('Waiting for the agent with this code')")
    assert agent.collect()["status"] == "allowed" and granted(world, agent.grant)["every"]["until"] and reads(agent, "b.zarr")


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
