"""The owner's lifetime in the page (M3 contract 11), against the real routes of a server without sign-in.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import time

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.server.agent import owner  # noqa: E402
from annzarro.tests.browser.test_agents_page import _panel, _serve, browser  # noqa: E402,F401


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    folder = tmp_path_factory.mktemp("owner-lifetime")
    for root, _port in _serve(folder, True):
        yield root, str(folder / "home")


def test_the_foot_says_until_when_and_an_unlock_that_ran_its_life_says_so(server, browser):
    root, state_dir = server
    key, _ = owner.make_unlock_key({"state_dir": state_dir})
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(f"{root}/#owner={key}")
    page.wait_for_selector("#btn-agents[data-state='idle']", timeout=30000)
    _panel(page)
    assert page.text_content(".agents-unlocked-until").startswith("This page stays unlocked until ")
    path = os.path.join(state_dir, "run", owner.TOKENS_FILE)
    with open(path) as handle:
        data = json.load(handle)
    for row in data["tokens"]:
        row["created"] = time.time() - owner.ABSOLUTE_S + 12
    with open(path, "w") as handle:
        json.dump(data, handle)
    page.wait_for_selector("#btn-agents[data-state='locked']", timeout=45000)
    page.click("#btn-agents")
    page.wait_for_selector("text=This page was unlocked 7 days ago, so it is locked again.", timeout=15000)
    ctx.close()
