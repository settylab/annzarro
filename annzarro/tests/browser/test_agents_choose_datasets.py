"""``Choose datasets…`` in the row of an agent and in the two dialogs that allow one, against the real routes: a server with agents on and
without sign-in. Also what the Agents panel says of Values and of the lock.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import shutil

import pytest

from annzarro.tests.browser.agent_standin import StandIn
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_levels import World, browser, owner_server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_agents_proposals import _store
from annzarro.tests.browser.waits import dialog_open
from annzarro.tests.ui_helpers import BROWSER, browser_row

GIVE = "#dsb-several-give"
STATE = "() => { const d = window.annzarro.getDataset(); return [d.status, d.path, location.href]; }"


@pytest.fixture
def world(owner_server, browser, request, tmp_path):  # noqa: F811
    w = World(owner_server, browser, f"Agent {request.node.name[-20:]}".translate(str.maketrans("_[]", "   ")).strip(), tmp_path)
    yield w
    w.close()


@pytest.fixture
def made(world):
    """``made(name)``: a dataset beside the two of the server, gone after the test."""
    paths = []

    def make(name):
        path = os.path.join(os.path.dirname(world.a), name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        paths.append(path)
        _store(path)
        return path
    yield make
    for path in paths:
        shutil.rmtree(path, ignore_errors=True)


def agents(page):
    if not page.query_selector("#agents-panel:not([hidden])"):
        page.evaluate("() => document.getElementById('btn-agents').click()")      # through the DOM: a notice may stand over the header
    page.wait_for_selector("#agents-panel .agents-row", state="attached", timeout=30000)
    show_part(page, "Agents")


def choosing(page, press):
    page.click(press)
    page.wait_for_selector(f"{BROWSER}.show #dsb-table tbody tr")
    page.click("#dsb-places [data-place=root]")
    browser_row(page, "/a.zarr").first.wait_for()


def tick(page, path):
    page.click("#dsb-places [data-place=root]")
    browser_row(page, path).locator(".dsb-name").click()


def closed(page):
    page.locator(BROWSER).wait_for(state="hidden")


ROW_BUTTON = ".agents-row button:has-text('Choose datasets')"
IN_DIALOG = ".agents-dialog button:has-text('Choose datasets')"
ALLOW = ".agents-dialog .btn-primary:text-is('Allow')"


def test_an_agent_gets_the_ticked_datasets_and_the_view_stays(world, made):
    extra = made("c.zarr")
    page = world.page()
    before = page.evaluate(STATE)
    agents(page)
    choosing(page, ROW_BUTTON)
    assert world.agent.name in page.inner_text("#dataset-browser-title")
    assert browser_row(page, "/a.zarr").locator(".dsb-name").get_attribute("aria-checked") == "true"
    tick(page, world.b)
    tick(page, extra)
    assert page.inner_text(GIVE) == "Add 2 datasets" and world.grant()["datasets"] == [world.a]
    page.click(GIVE)
    closed(page)
    grant = world.grant()
    assert grant["datasets"] == [world.a, world.b, extra]
    assert all(grant["scopes"][p] == {"images": "ask", "values": False} for p in (world.b, extra)), "each starts as one alone does"
    page.wait_for_function("() => document.querySelectorAll('.agents-row .agents-scope').length === 3")
    assert world.tool("describe_dataset", dataset=extra) and page.evaluate(STATE) == before
    assert page.evaluate("() => document.getElementById('agents-panel').contains(document.activeElement)"), "the keyboard is back in the panel"


def test_cancel_gives_nothing(world):
    page = world.page()
    before = page.evaluate(STATE)
    agents(page)
    choosing(page, ROW_BUTTON)
    tick(page, world.b)
    page.click("#dsb-several-cancel")
    closed(page)
    assert world.grant()["datasets"] == [world.a] and page.evaluate(STATE) == before


def test_a_dataset_that_is_gone_since_the_tick_is_named_and_one_more_press_goes_on_without_it(world, made):
    gone = made("gone.zarr")
    page = world.page()
    agents(page)
    choosing(page, ROW_BUTTON)
    tick(page, world.b)
    tick(page, gone)
    shutil.rmtree(gone)
    page.click(GIVE)
    page.wait_for_function("() => document.querySelector('.dsb-several-said').textContent")
    assert page.inner_text(".dsb-several-said") == "Nothing was allowed: gone.zarr cannot be opened. Its tick is cleared, so you can go on without it."
    assert world.grant()["datasets"] == [world.a] and page.inner_text(GIVE) == "Add 1 dataset"
    page.click(GIVE)
    closed(page)
    assert world.grant()["datasets"] == [world.a, world.b]


def test_what_changed_meanwhile_is_said_and_the_next_press_counts(world):
    page = world.page()
    agents(page)
    choosing(page, ROW_BUTTON)
    tick(page, world.b)
    for way in ("pause", "resume"):
        world.user("POST", f"/api/v1/agent/grants/{world.gid}/{way}", {"version": world.grant()["version"]})
    page.click(GIVE)
    page.wait_for_function("() => document.querySelector('.dsb-several-said').textContent")
    assert "Something changed before this choice arrived" in page.inner_text(".dsb-several-said")
    assert world.grant()["datasets"] == [world.a]
    page.click(GIVE)
    closed(page)
    assert world.grant()["datasets"] == [world.a, world.b]


def test_a_lock_ends_the_choice(world):
    page = world.page()
    agents(page)
    choosing(page, ROW_BUTTON)
    tick(page, world.b)
    page.evaluate("() => [...document.querySelectorAll('.agents-panel-head button')].find((b) => b.textContent === 'Lock').click()")
    closed(page)
    page.wait_for_selector("#btn-agents[data-state='locked']")


def waiting(world, page, folder):
    """An agent of this computer that waits, and its Allow dialog."""
    agent = StandIn.here(world.state_dir, folder, "Waiting agent")
    page.evaluate("() => document.getElementById('btn-agents').click()")
    show_part(page, "For you")
    page.locator(f".agents-card[data-grant='{agent.grant}'] button", has_text="Review").click()
    dialog_open(page)
    return agent


def granted(world, gid):
    return next(g for g in world.state()["grants"] if g["id"] == gid)


def test_allow_comes_back_with_the_chosen_ones_and_what_was_set_before(world, made, tmp_path):
    same = made(os.path.join("deep", "b.zarr"))
    page = world.page()
    agent = waiting(world, page, tmp_path)
    page.check("#agents-allow-view")
    page.uncheck("#agents-allow-ds-0")
    choosing(page, IN_DIALOG)
    assert page.locator(".agents-dialog").count() == 0, "one dialog at a time"
    tick(page, world.b)
    browser_row(page, "/deep").locator(".dsb-name").click()
    browser_row(page, same).locator(".dsb-name").click()
    page.click(GIVE)
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    assert granted(world, agent.grant)["status"] == "pending", "nothing is allowed by the ticks alone"
    assert page.is_checked("#agents-allow-view") and not page.is_checked("#agents-allow-ds-0")
    labels = page.locator(".agents-dialog label[for^=agents-allow-ds-]").all_inner_texts()
    assert labels[1:] == [world.b, same], "two of one name show their paths"
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_selector(f".agents-row[data-grant='{agent.grant}']", state="attached")
    grant = granted(world, agent.grant)
    assert (grant["status"], grant["datasets"], grant["see_view"]) == ("allowed", [world.b, same], True)


def test_cancel_in_the_browser_comes_back_to_the_question(world, tmp_path):
    page = world.page()
    agent = waiting(world, page, tmp_path)
    choosing(page, IN_DIALOG)
    page.click("#dsb-several-cancel")
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    assert page.locator("[id^=agents-allow-ds-]").count() == 1 and page.is_checked("#agents-allow-ds-0")
    page.click(".agents-dialog button:text-is('Cancel')")
    page.wait_for_selector(".agents-dialog", state="detached")
    assert granted(world, agent.grant)["status"] == "pending"


def test_allow_asks_again_without_a_dataset_that_is_gone(world, made, tmp_path):
    gone = made("gone.zarr")
    page = world.page()
    agent = waiting(world, page, tmp_path)
    choosing(page, IN_DIALOG)
    tick(page, gone)
    page.click(GIVE)
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    shutil.rmtree(gone)
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog.show:has-text('gone.zarr cannot be opened')")
    dialog_open(page)
    assert granted(world, agent.grant)["status"] == "pending" and not page.is_checked("#agents-allow-ds-1")
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_selector(f".agents-row[data-grant='{agent.grant}']", state="attached")
    assert granted(world, agent.grant)["datasets"] == [world.a]


def test_a_pasted_code_takes_chosen_datasets_too(world, tmp_path):
    page = world.page()
    agents(page)
    connect = world.user("POST", "/api/v1/agent/prompt", {})["connect"]
    agent = StandIn(f"`annzarro agent connect {world.root} {connect} --name <a short name for yourself>`", tmp_path, "Pasted agent")
    page.fill("#agents-paste", agent.printed())
    page.click("#agents-panel button:has-text('Continue')")
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    page.select_option("#agents-paste-replaces", world.gid)
    choosing(page, IN_DIALOG)
    tick(page, world.b)
    page.click(GIVE)
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    assert page.input_value("#agents-paste-replaces") == world.gid and agent.code in page.inner_text(".agents-dialog")
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_function("() => document.querySelector('#agents-pane-you').textContent.includes('Waiting for the agent with this code')")
    assert agent.collect()["status"] == "allowed" and granted(world, agent.grant)["datasets"] == [world.a, world.b]


def test_the_panel_says_why_there_is_a_lock_and_offers_values_here(world):
    page = world.page()
    agents(page)
    said = page.inner_text(".agents-why-locks")
    assert "Pages are locked only because this AnnZarro has no sign-in." in said and "agent.owner_max_age_h" in said
    assert page.locator(".agents-row [id$=-values]").count() == 1 and page.locator(".agents-values-off").count() == 0
