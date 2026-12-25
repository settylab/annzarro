"""Two visitors and the owner of one AnnZarro without sign-in, in browsers of their own (contract 0.10.0, 3.2; ``agent.visitors``): each connects an
agent with the page's prompt, sees only their own, and one of them unlocks the page.

A real server with its port for agents; the agent's side is ``agent_standin.py``."""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.server.agent import owner  # noqa: E402
from annzarro.tests.browser.test_agent_stage import CONFIG  # noqa: E402
from annzarro.tests.browser.agents_parts import show_part  # noqa: E402
from annzarro.tests.browser.test_agents_request_code import CLIPBOARD, DATASET, OPEN, ROWS, World, engine  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_memory_guard import _serve  # noqa: E402
from annzarro.tests.browser.waits import dialog_open  # noqa: E402

expect = playwright.expect


class Browser(World):
    """The browser of somebody who has no proof yet."""

    def __init__(self, engine, root, folder):
        self.root, self.folder = root, folder
        self.context = engine.new_context(viewport={"width": 1440, "height": 900})
        self.context.add_init_script(CLIPBOARD)

    def locked(self):
        page = self.context.new_page()
        page.goto(f"{self.root}/{OPEN}")
        page.wait_for_selector("#btn-agents[data-state='locked']", timeout=60000)
        page.wait_for_selector("#dataset-button[data-state='open']", timeout=60000)
        return page

    def visitor(self):
        page = self.locked()
        page.click("#btn-agents")
        dialog_open(page)
        page.click(".agents-dialog button:text-is('Go on as a visitor')")
        page.wait_for_selector(".agents-dialog", state="detached")
        page.wait_for_selector("#agents-panel:not([hidden])")
        return page


@pytest.fixture
def served(tmp_path_factory):
    root, proc = _serve(tmp_path_factory, CONFIG.replace("connections: true\n", "connections: true\n  visitors: true\n"))
    home = max(tmp_path_factory.getbasetemp().glob("home*"), key=lambda p: p.stat().st_mtime)
    try:
        yield root, {"state_dir": str(home)}
    finally:
        proc.terminate()
        proc.wait(10)


def test_two_visitors_and_the_owner_each_have_agents_of_their_own(engine, served, tmp_path):
    root, state = served
    first, second = Browser(engine, root, tmp_path), Browser(engine, root, tmp_path)
    one = first.visitor()
    expect(one.locator("#agents-panel")).to_contain_text("Your agents here belong to this browser. They end 12 hours after you close AnnZarro.")
    for hidden in ("button:text-is('Lock')", "button:text-is('New key\u2026')", ".agents-older"):
        expect(one.locator(f"#agents-panel {hidden}").locator("visible=true")).to_have_count(0)
    agent = first.connected(one, "Agent one")
    show_part(one, "Agents")
    expect(one.locator(ROWS)).to_contain_text("Agent one")

    two = second.visitor()
    other = second.connected(two, "Agent two")
    show_part(two, "Agents")
    expect(two.locator(ROWS)).to_have_count(1)
    expect(two.locator("#agents-panel")).not_to_contain_text("Agent one")
    two.click("#agents-panel button:text-is('Revoke all')")
    two.locator("#agents-panel .agents-foot button:text-is('Revoke all')").last.click()
    expect(two.locator(ROWS).filter(has_text="Agent two")).to_have_count(0)
    assert agent.tool("describe_dataset", dataset=DATASET).get("isError") is not True, "the first visitor's agent works on"

    one.reload()
    first.panel(first.ready(one))
    show_part(one, "Agents")
    expect(one.locator(ROWS)).to_contain_text("Agent one")
    assert other.grant != agent.grant

    # the same browser unlocks the page: the owner's agents, none of the visitor's
    assert owner.prepare_run_dir(state) is None
    key = owner.make_unlock_key(state)[0]
    one.click("#agents-panel button:text-is('Unlock\u2026')")
    dialog_open(one)
    one.fill("#agents-unlock-key", key)
    one.click(".agents-dialog button:text-is('Unlock')")
    one.wait_for_selector(".agents-dialog", state="detached")
    first.panel(one)
    expect(one.locator("#agents-panel button:text-is('Lock')")).to_be_visible()
    expect(one.locator("#agents-panel")).to_contain_text("Every visitor of this AnnZarro can connect agents (agent.visitors).")
    show_part(one, "Agents")
    expect(one.locator(ROWS).filter(has_text="Agent one")).to_have_count(0)
    kept = one.evaluate("() => Object.keys(localStorage).filter((k) => k.startsWith('annzarro-agent-'))")
    assert {k.split(":")[0] for k in kept} >= {"annzarro-agent-owner", "annzarro-agent-visitor"}, json.dumps(kept)
    for browser in (first, second):
        browser.context.close()
