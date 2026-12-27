"""What a waiting card says of why it waits (static/js/agents/why-waits.js), in a real page against a real server: the sentence follows what the user
chooses, and its link leads to the agent's one choice and changes nothing.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_levels import P1, _open_panel, _set_level, browser, owner_server, plot, view_of, world  # noqa: E402,F401  (fixtures)

LINE = ".agents-why-waits"


def _says(page, card, words):
    page.locator(f"{card} {LINE}", has_text=words).wait_for(timeout=30000)
    return page.locator(f"{card} {LINE} button")


def _leads_to_the_choice(page, world, link):      # noqa: F811
    link.click()
    page.wait_for_function("(key) => document.activeElement.dataset.focusKey === key", arg=f"level-{world.grant()['level']}-{world.gid}", timeout=10000)
    assert page.locator(".session-card-ask").count() == 0


def test_a_proposal_says_why_it_waits_as_the_users_choice_changes(world):      # noqa: F811
    page = world.page()
    first = f"[data-proposal='{world.propose(9)['proposal']}']"
    _open_panel(page, "For you")
    link = _says(page, first, "This agent asks before each change.")
    assert link.inner_text() == "Choose what it may do"
    _leads_to_the_choice(page, world, link)
    assert world.grant()["level"] == "ask", "the link changes nothing"
    _set_level(world, page, "add")
    cells = f"[data-proposal='{world.propose(7, subset=None)['proposal']}']"
    _open_panel(page, "For you")
    assert _says(page, cells, "It changes which cells are shown. That always waits for you.").count() == 0
    link = _says(page, first, "This agent may add panels without asking, but not change your view.")
    _leads_to_the_choice(page, world, link)
    page.evaluate("() => document.querySelector('#agents-panel .btn-close').click()")
    _set_level(world, page, "change")
    _open_panel(page, "For you")
    assert _says(page, first, "It came before you allowed this, so it waits for you.").count() == 0
    assert _says(page, cells, "It changes which cells are shown.").count() == 0


def test_a_drawing_says_whether_the_agent_asks_or_the_user_chose_to_be_asked(world):      # noqa: F811
    page = world.page()
    made = world.tool("render", dataset=world.a, set={"view": view_of({P1: plot(P1)})}, purpose="figure")
    card = f".agents-card[data-render='{made['id']}']"
    _open_panel(page, "For you")
    _leads_to_the_choice(page, world, _says(page, card, "This agent asks before it draws images of this dataset."))
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.a, "images": "ask", "version": world.grant()["version"]})
    _open_panel(page, "For you")
    assert _says(page, card, "You chose to be asked for each image of this dataset.").count() == 0
