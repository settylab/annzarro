"""The page's prompt and the real helper, each as its user has it: the text Copy puts into the clipboard is run as a command of its own process, the
line it prints is pasted into the page, and the same command then says that it is connected (contract 0.10.0, 6.3 and 6.5).

Needs Playwright; ANNZARRO_BROWSERS=chromium,webkit runs it in both (Chromium alone by default).
"""
import json
import os
import shlex
import subprocess
import sys

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.agent import fingerprint  # noqa: E402
from annzarro.tests.agent.bridge.prompt_world import INITIALIZE, INITIALIZED, WHOAMI, free_port  # noqa: E402
from annzarro.tests.browser.agent_standin import COMMAND  # noqa: E402
from annzarro.tests.browser.agents_parts import show_part  # noqa: E402
from annzarro.tests.browser.test_agent_stage import agents  # noqa: E402,F401  (fixture: a server with agents on)
from annzarro.tests.browser.test_agents_page import REPO  # noqa: E402
from annzarro.tests.browser.test_agents_request_code import DATASET, GIVE, ROWS, WAITING, engine, expect, world  # noqa: E402,F401  (fixtures)


class Helper:
    """The agent's computer: a home folder of its own, and the commands the agent runs."""

    def __init__(self, folder, **env):
        self.home = folder / "agent-home"
        self.home.mkdir(mode=0o700)
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("ANNZARRO_") and not k.lower().endswith("_proxy")},
                    "HOME": str(self.home), "PYTHONPATH": REPO, **env}

    def start(self, words):
        assert words[0] == "annzarro"
        return subprocess.Popen([sys.executable, "-m", "annzarro.cli", *words[1:]], env=self.env, cwd=self.home, text=True, encoding="utf-8",
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def run(self, words, stdin=""):
        process = self.start(words)
        try:
            out, errors = process.communicate(stdin, timeout=100)
        finally:
            process.kill()
        assert process.returncode == 0, out + errors
        return out


def _words(prompt, name):
    """The command of a prompt, with the agent's name put in."""
    return shlex.split(COMMAND.search(prompt).group(1).replace("<a short name for yourself>", shlex.quote(name)))


@pytest.mark.parametrize("way,said", [("entrance", "encrypted"), ("page", "not encrypted (http)")])
def test_the_copied_prompt_connects_the_real_helper(world, way, said):
    """``page``: the port for agents cannot be reached, as through a forward of the page's port alone."""
    page, helper, name = world.page(), Helper(world.folder), f"Agent {way}"
    words = _words(world.prompt(page), name)
    if way == "page":
        told = fingerprint.read_connect_string(words[4])
        words[4] = fingerprint.connect_string(told.fingerprint, told.invitation, free_port())
    printed = helper.run(words)
    assert printed.splitlines()[-1].startswith("Next: ")
    world.paste(page, printed)                       # the whole output, as a user may copy it
    world.allow(page)
    expect(page.locator("#agents-panel")).to_contain_text(WAITING)
    assert f"Connected as '{name}'" in helper.run(words)
    expect(page.locator("#agents-panel .agents-card", has_text="Does your agent say so?")).to_contain_text(said)
    show_part(page, "Agents")
    expect(page.locator(ROWS)).to_contain_text(said)
    answers = helper.run(["annzarro", "mcp", "--connect", words[3], "--name", name], "".join(json.dumps(m) + "\n" for m in (INITIALIZE, INITIALIZED, WHOAMI)))
    answer = json.loads(answers.splitlines()[-1])
    assert answer["result"]["isError"] is False and answer["result"]["structuredContent"]["datasets"] == [os.path.basename(DATASET)], answer


def test_the_prompt_for_the_users_own_account_needs_no_code(world):
    page = world.panel(world.page())
    show_part(page, "Agents")
    page.click(f"{GIVE} label[for='agents-place-mine']")
    expect(page.locator("#agents-paste")).to_be_hidden()
    page.click(f"{GIVE} button:text-is('Copy')")
    expect(page.locator(f"{GIVE} [role=status]")).to_contain_text("Copied")
    words = _words(page.evaluate("() => window.__copied"), "Own agent")
    # the helper finds the server by its state folder, which is the test's and not the default one
    process = Helper(world.folder).start([*words, "--state-dir", world.state["state_dir"]])
    try:
        show_part(page, "For you")
        page.click("#agents-panel button:has-text('Review…')", timeout=60000)
        dialog = page.locator(".agents-dialog")
        expect(dialog).to_contain_text("Own agent")
        world.allow(page)
        out, errors = process.communicate(timeout=100)
    finally:
        process.kill()
    assert process.returncode == 0, out + errors
    show_part(page, "Agents")
    expect(page.locator(ROWS)).to_contain_text("Own agent")
