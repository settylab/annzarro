"""What an agent asked for before AnnZarro was stopped and started again waits for the user; a stop
pressed in one tab holds in the other tabs of the browser at once.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import subprocess
import sys
import time
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.server.agent import owner  # noqa: E402
from annzarro.tests.browser.test_agents_level_page import _asked_for, _draw, _ended  # noqa: E402
from annzarro.tests.browser.test_agents_levels import P1, REPO, World, _agent_name, _choose, _free_port, _open_panel, _set_level, _shown, _size, _size_is, _store, browser  # noqa: E402,F401
from annzarro.tests.browser.test_agents_proposals import _wait  # noqa: E402
from annzarro.tests.browser.test_agents_visitors import CONFIG, Browser, _serve  # noqa: E402
from annzarro.tests.browser.agents_parts import show_part  # noqa: E402
from annzarro.tests.browser.test_what_will_change import link, plot, view_of  # noqa: E402
from annzarro.tests.browser.waits import dialog_open, expect_stays  # noqa: E402


class Server:
    """An AnnZarro that can be stopped and started again at its address, with what it keeps."""

    def __init__(self, folder):
        self.data, self.home, self.port = folder / "data", folder / "home", _free_port()
        self.data.mkdir()
        self.home.mkdir(mode=0o700)
        for name in ("a.zarr", "b.zarr"):
            _store(self.data / name)
        (folder / "site.yaml").write_text("agent:\n  connections: true\n", encoding="utf-8")
        self.env = dict(os.environ, ANNZARRO_HOME=str(self.home), ANNZARRO_CONFIG=str(folder / "site.yaml"), ANNZARRO_HEADLESS="1",
                        PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
        self.root = f"http://127.0.0.1:{self.port}"

    def start(self):
        self.process = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(self.port), "--data-dir", str(self.data),
                                         "--no-browser", "--auth-disabled"], env=self.env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        end = time.monotonic() + 120
        while True:
            try:
                urllib.request.urlopen(self.root + "/api/v1/config", timeout=1)
                return
            except OSError:
                assert self.process.poll() is None and time.monotonic() < end, "the server did not start"

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(20)

    def facts(self):
        return self.root, str(self.data / "a.zarr"), str(self.data / "b.zarr"), {"state_dir": str(self.home)}, False


@pytest.fixture
def server(tmp_path):
    made = Server(tmp_path)
    made.start()
    yield made
    made.stop()


@pytest.fixture
def world(server, browser, request, tmp_path):  # noqa: F811
    folder = tmp_path / "agent"
    folder.mkdir()
    made = World(server.facts(), browser, _agent_name(request), folder)
    yield made
    made.close()


def _start_again(server, world):
    """The user stops AnnZarro, starts it, and opens the page of before with a key of the new start."""
    server.stop()
    server.start()
    assert owner.prepare_run_dir({"state_dir": world.state_dir}) is None
    world.headers = {owner.HEADER: owner.issue_token({"state_dir": world.state_dir})}


def _always(world):
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.a, "images": "on", "version": world.grant()["version"]})


def test_a_drawing_asked_for_before_a_start_waits_until_the_user_presses_draw(server, world):
    before, page = world.page_id, world.page()
    _always(world)
    page.context.set_offline(True)          # the page sleeps as the agent asks
    asked = _asked_for(world)
    page.close()
    _start_again(server, world)
    world.page_id = before          # the tab of before
    page = world.page()
    _open_panel(page, "For you")
    page.wait_for_selector(_draw(asked), timeout=30000)
    expect_stays(lambda: page.locator(_draw(asked)).count() == 1, "nothing is drawn before the user has pressed", page=page, seconds=6.0)
    assert world.tool("get_render", id=asked)["status"] == "waiting_for_user"
    page.locator(_draw(asked)).click()
    assert _ended(world, page, asked) == "done"


def test_a_drawing_asked_for_after_a_start_is_drawn_where_the_user_chose_always(server, world):
    before, page = world.page_id, world.page()
    _always(world)
    page.close()
    _start_again(server, world)
    world.page_id = before
    page = world.page()
    assert _ended(world, page, _asked_for(world)) == "done"


@pytest.mark.parametrize("answer", ["none comes", "the connection breaks"])
def test_a_pause_pressed_in_one_tab_holds_in_the_tab_that_would_open_a_change(world, answer):
    holder = world.page()
    _set_level(world, holder, "change")
    other = holder.context.new_page()          # a tab of the same browser
    other.goto(holder.url)
    other.wait_for_selector("#btn-agents:not([hidden])", timeout=60000)
    _open_panel(other)
    held = []
    other.route("**/api/v1/agent/grants/*/pause*", lambda route: held.append(route) if answer == "none comes" else (held.append(route), route.abort()))
    other.click("#agents-pane-agents .agents-row button:text-is('Pause')")
    _wait(other, lambda: held, "the stop is asked for", 10)
    size = _size(holder)
    proposed = world.propose(size=9)
    expect_stays(lambda: _size(holder) == size, "no tab opens a change after the user's stop", page=holder, seconds=8.0)
    assert not world.status(proposed)["applied"]
    _open_panel(holder, "For you")
    card = holder.locator(f".agents-card[data-proposal='{proposed['proposal']}']")
    card.wait_for(timeout=20000)
    assert "answer" in card.inner_text(), "and its card says that the stop has no answer yet, without a press here"
    other.unroute("**/api/v1/agent/grants/*/pause*")


SECRET = "() => Object.entries(sessionStorage).find(([key]) => key.startsWith('annzarro-agent-visitor:'))[1]"
VISITORS = CONFIG.replace("connections: true\n", "connections: true\n  visitors: true\n") + "server:\n  url_prefix: /explore\n"


def _of_a_stop(text):
    """Which of the page's words for a stop without an answer ``text`` holds."""
    return [words for words in ("no answer yet", "not answered yet", "had no answer", "did not answer") if words in text.lower()]


def test_under_a_path_a_stop_of_one_visitor_holds_their_agents_and_not_those_of_another_in_the_same_browser(browser, tmp_path_factory, tmp_path):  # noqa: F811
    store = tmp_path / "data" / "a.zarr"
    store.parent.mkdir()
    _store(store)
    root, proc = _serve(tmp_path_factory, VISITORS, str(store.parent))
    try:
        both = Browser(browser, root + "/explore", tmp_path)
        tabs, agents = [], []
        for number in range(2):
            page = both.context.new_page()
            page.goto(link(both.root, str(store), {P1: plot(P1, pointSize=3, autoPointSize=False)}))
            page.wait_for_selector("#btn-agents[data-state='locked']", timeout=60000)
            page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
            page.click("#btn-agents")
            dialog_open(page)
            page.click(".agents-dialog button:text-is('Go on as a visitor')")
            page.wait_for_selector(".agents-dialog", state="detached")
            page.wait_for_selector("#agents-panel:not([hidden])")
            agents.append(both.connected(page, f"Agent {number}"))
            tabs.append(page)
        with tabs[0].expect_popup() as opened:
            tabs[0].evaluate("() => { window.open(location.href); }")          # a second tab of the first visitor: it begins with what the tab's storage holds
        second = opened.value
        both.panel(both.ready(second))
        assert len({page.evaluate(SECRET) for page in (tabs[0], second)}) == 1 and tabs[1].evaluate(SECRET) != second.evaluate(SECRET)
        for page in tabs:
            _open_panel(page)
            _choose(page, "change")
            page.click(".session-card-ask button:has-text('Allow until this tab closes')")
            _shown(page, "change")

        def propose(agent, size):
            result = agent.tool("propose_view", dataset=str(store), mode="replace", description=f"points of size {size}", reason="to look",
                                set={"view": view_of({P1: plot(P1, pointSize=size, autoPointSize=False)})})
            assert not result["isError"], result

        held = []
        second.route("**/api/v1/agent/pause-all*", lambda route: held.append(route))          # its answer does not come
        second.click("#agents-panel button:text-is('Pause all agents')")
        _wait(second, lambda: held, "the stop is asked for", 10)
        propose(agents[0], 9)
        propose(agents[1], 8)
        _size_is(tabs[1], 8)          # the other visitor's agent goes on
        _wait(second, lambda: _of_a_stop(second.inner_text("#agents-panel")), "where it was pressed it is said, after a moment", 20)
        assert not _of_a_stop(tabs[1].text_content("#agents-panel")), "and by then no part of the other visitor's panel speaks of it"
        tabs[1].click("#agents-panel button:text-is('Pause all agents')")
        tabs[1].wait_for_selector("#agents-panel button:text-is('Resume all agents')", timeout=20000)          # the other visitor's own stop is answered
        expect_stays(lambda: _size(tabs[0]) == 3, "the first visitor's agent stays stopped, whatever the server answers the other", page=tabs[0], seconds=8.0)
        show_part(tabs[0], "For you")
        assert _of_a_stop(tabs[0].locator(".agents-card[data-proposal]").inner_text(timeout=20000))
        second.unroute("**/api/v1/agent/pause-all*")
        both.context.close()
    finally:
        proc.terminate()
        proc.wait(10)


def test_under_a_path_two_tabs_can_be_two_visitors_and_a_stop_of_one_does_not_name_the_other(browser, tmp_path_factory, tmp_path):  # noqa: F811
    root, proc = _serve(tmp_path_factory, VISITORS)
    try:
        both = Browser(browser, root + "/explore", tmp_path)
        tabs = [both.visitor(), both.visitor()]
        for number, page in enumerate(tabs):
            both.connected(page, f"Agent {number}")
        secrets = [page.evaluate(SECRET) for page in tabs]
        assert secrets[0] != secrets[1]
        for page in tabs:
            page.evaluate("() => { window.__told = []; new BroadcastChannel('annzarro-agent-stops').onmessage = ({ data }) => window.__told.push(data); }")
        names, told = [], ""
        for page in tabs:
            show_part(page, "Agents")
            page.locator("#agents-panel .agents-row button:text-is('Pause')").click()
            page.wait_for_selector("#agents-panel .agents-row button:text-is('Resume')", timeout=20000)
            heard = [tab.evaluate("() => window.__told.splice(0)") for tab in tabs]          # what this page says reaches both
            assert all(heard) and heard[0] == heard[1]
            told += str(heard)
            names.append({message["whose"] for message in heard[0]})
        assert [len(name) for name in names] == [1, 1] and names[0] != names[1], "each stop says whose it is"
        assert not any(secret in told for secret in secrets)
        both.context.close()
    finally:
        proc.terminate()
        proc.wait(10)


def test_remove_on_the_question_of_who_connected_ends_what_is_being_drawn(world):
    page = world.page()
    _always(world)
    held = []
    page.route("**/api/v1/agent/renders/*/panels/*", lambda route: held.append(route))          # the plot is drawn and not yet sent
    asked = _asked_for(world)
    _open_panel(page, "For you")
    _wait(page, lambda: held, "the plot is drawn", 60)
    page.click(f".agents-card button[data-focus-key='remove-{world.gid}']")
    _wait(page, lambda: world.grant()["status"] == "revoked", "the agent is removed", 20)
    for route in held:
        route.continue_()
    page.unroute("**/api/v1/agent/renders/*/panels/*")
    row = world.user("GET", f"/api/v1/agent/renders/{asked}")
    assert not row["images"], "nothing of it is kept"
