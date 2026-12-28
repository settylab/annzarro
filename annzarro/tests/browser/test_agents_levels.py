"""Levels above Ask, the owner's lifetime and "Add this dataset" in the page, against the real routes (M3 contract 8.5, 11, 9 and run 6 of
section 12): a server with agents on, without sign-in (an unlocked page) and, for run 6, with it, an agent
that connected with the prompt, proposals it made with ``propose_view``.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import glob
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.agent.schema import panel_schema  # noqa: E402
from annzarro.server.agent import owner  # noqa: E402
from annzarro.tests.browser.agent_standin import connected, takes_page  # noqa: E402
from annzarro.tests.browser.agents_parts import show_part  # noqa: E402
from annzarro.tests.browser.test_agents_a_write_that_waited import _apply_other_cells  # noqa: E402
from annzarro.tests.browser.test_agents_page import _free_port  # noqa: E402
from annzarro.tests.browser.test_agents_preview_meets_a_step import FIRST_WRITE_WAITS  # noqa: E402
from annzarro.tests.browser.test_agents_proposals import CONFIGS, P1, REPO, SETTLED, _entry_written, _store, _wait  # noqa: E402
from annzarro.tests.browser.test_agents_stopped_while_opening import KEEP_FILTER  # noqa: E402
from annzarro.tests.browser.test_agents_stuck_proposal import P4, _open_mine  # noqa: E402
from annzarro.tests.browser.test_agents_whose_view_stands import Held  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_other_cells_while_a_view_opens import HOLD_ROWS  # noqa: E402
from annzarro.tests.browser.test_what_will_change import link, plot, view_of  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.ui_helpers import dataset_path, start_open_dataset  # noqa: E402

LEVEL = ".agents-level"
NOTICE = ".notification-ask"


USER, PASSWORD = "alice", "alice-password-1"


def _serve(tmp_path_factory, login, more=""):
    data = tmp_path_factory.mktemp("levels-data")
    _store(data / "a.zarr")
    _store(data / "b.zarr")
    home = tmp_path_factory.mktemp("levels-home")
    os.chmod(home, 0o700)
    site = tmp_path_factory.mktemp("levels-site") / "site.yaml"
    # with sign-in the default cap offers nothing above asking
    site.write_text("agent:\n  connections: true\n" + ("  max_level: change\nauth:\n  enabled: true\n" if login else "") + more)
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_CONFIG=str(site), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    if login:
        subprocess.run([sys.executable, "-m", "annzarro.cli", "user", "add", "--username", USER, "--password", PASSWORD, "--admin"],
                       env=env, cwd=REPO, check=True, stdout=subprocess.DEVNULL)
    port = _free_port()
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(data),
                             "--no-browser"] + ([] if login else ["--auth-disabled"]), env=env, cwd=REPO, stdout=subprocess.DEVNULL,
                            stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 120
    while True:
        try:
            urllib.request.urlopen(root + ("/login" if login else "/api/v1/config"), timeout=1)
            break
        except OSError:
            if proc.poll() is not None or time.monotonic() > deadline:
                proc.kill()
                pytest.fail("server did not start")
    yield root, str(data / "a.zarr"), str(data / "b.zarr"), {"state_dir": str(home)}, login
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def owner_server(tmp_path_factory):
    yield from _serve(tmp_path_factory, False)


@pytest.fixture(scope="module")
def login_server(tmp_path_factory):
    yield from _serve(tmp_path_factory, True)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _http(root, method, path, body=None, headers=None):
    request = urllib.request.Request(root + path, method=method, headers={"Content-Type": "application/json", **(headers or {})},
                                     data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.loads(reply.read() or b"null")


class World:
    """One agent of its own, and the pages of one user who owns the server."""

    def __init__(self, server, browser, name, folder, see_view=False):
        self.root, self.a, self.b, state, self.login = server
        self.browser, self.contexts = browser, []
        self.state_dir = state["state_dir"]
        if self.login:
            self.headers, self.session = {}, self._signed_in().new_page()
            self.session.goto(self.root + "/")
        else:
            assert owner.prepare_run_dir(state) is None
            self.headers = {owner.HEADER: owner.issue_token(state)}
        left = self.state()             # by the test before: its agents, and a pause of all of them
        if left["paused"]:
            self.user("POST", "/api/v1/agent/pause-all", {"paused": False, "version": left["version"]})
        for grant in left["grants"]:
            if grant["status"] == "allowed":
                self.user("POST", f"/api/v1/agent/grants/{grant['id']}/revoke", {})
        self.page_id = secrets.token_hex(8)          # of the first tab ``page`` opens: the agent belongs to it
        self.agent = connected(self.root, self.user, folder, name, self.page_id, [self.a], **({"see_view": True} if see_view else {}))
        self.gid = self.agent.grant
        with open(os.path.join(self.state_dir, "instance-id")) as handle:
            self.instance = handle.read().strip()
        self.key = f"annzarro-agent-owner:{self.instance}"

    def _signed_in(self):
        ctx = self.browser.new_context(viewport={"width": 1500, "height": 1000})
        self.contexts.append(ctx)
        page = ctx.new_page()
        page.goto(self.root + "/login")
        page.fill("#username", USER)
        page.fill("#password", PASSWORD)
        with page.expect_navigation():
            page.click("button[type=submit]")
        page.close()
        return ctx

    def user(self, method, path, body=None):
        """A call the user's page makes: with the owner's header, or from a signed-in page with its forgery check."""
        if not self.login:
            return _http(self.root, method, path, body, self.headers)
        return self.session.evaluate("""async ([method, path, body]) => {
            const { csrfFetch } = await import('/static/js/utils/csrf.js');
            const init = { method, credentials: 'same-origin', cache: 'no-store', headers: { 'Content-Type': 'application/json' } };
            if (body !== null) init.body = JSON.stringify(body);
            const response = await (method === 'GET' ? fetch(path, init) : csrfFetch(path, init));
            if (!response.ok) throw new Error(`${path}: ${response.status}`);
            return response.json();
        }""", [method, path, body])

    def state(self):
        return self.user("GET", "/api/v1/agent/state")

    def grant(self):
        return next(g for g in self.state()["grants"] if g["id"] == self.gid)

    def tool(self, name, **arguments):
        result = self.agent.tool(name, **arguments)
        assert not result["isError"], result
        return result["structuredContent"]

    def propose(self, size=9, mode="replace", **view_extra):
        document = {"view": view_of({P1: plot(P1, pointSize=size, autoPointSize=False)}, **view_extra)}
        return self.tool("propose_view", dataset=self.a, set=document, mode=mode, description=f"points of size {size}", reason="to look")

    def status(self, proposed):
        return self.tool("get_proposal", proposal=proposed["proposal"])

    def unasked(self, proposed):
        """Applied without a press, as the agent hears it: once the page has said that it is on screen."""
        _wait(self.contexts[-1].pages[0], lambda: self.status(proposed)["applied"] is not None, "the page said what became of it")
        return self.status(proposed)["applied"] == "unasked"

    def page(self, dataset=None, panels=None, **view):
        if self.login:
            ctx = self._signed_in()
        else:
            ctx = self.browser.new_context(viewport={"width": 1500, "height": 1000})
            self.contexts.append(ctx)
            ctx.add_init_script(f"if (!localStorage.getItem({json.dumps(self.key)})) localStorage.setItem({json.dumps(self.key)}, {json.dumps(self.headers[owner.HEADER])});")
        if self.page_id:
            takes_page(ctx, self.instance, self.page_id)
            self.page_id = None
        page = ctx.new_page()
        page.goto(link(self.root, dataset or self.a, panels or {P1: plot(P1, pointSize=3, autoPointSize=False)}, **view))
        page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
        page.wait_for_function("() => /\\d/.test(document.getElementById('cell-count').textContent)", timeout=60000)
        page.wait_for_selector("#btn-agents:not([hidden])", timeout=30000)
        return page

    def close(self):
        for ctx in self.contexts:
            ctx.close()


def _agent_name(request):
    return f"Agent {request.node.name[:25]}".translate(str.maketrans("_[]", "   ")).strip()


@pytest.fixture
def world(owner_server, browser, request, tmp_path):
    w = World(owner_server, browser, _agent_name(request), tmp_path)
    yield w
    w.close()


def _size(page):
    return page.evaluate(f"() => window.PanelManager.getPanel('{P1}').getConfig().pointSize")


def _size_is(page, size, timeout=45000):
    page.wait_for_function(f"(n) => window.PanelManager.getPanel('{P1}').getConfig().pointSize === n", arg=size, timeout=timeout)


def _shown(page, level):
    """The row's menu shows ``level`` for this tab: the state the server sent says this page holds it."""
    page.wait_for_selector(f"{LEVEL}[data-level='{level}']", state="attached", timeout=45000)


def _open_panel(page, part="Agents"):
    if not page.query_selector("#agents-panel:not([hidden])"):
        # pressed through the DOM: a proposal's notice may stand over the header
        page.evaluate("() => document.getElementById('btn-agents').click()")
    page.wait_for_selector("#agents-panel .agents-row", state="attached", timeout=30000)
    show_part(page, part)


def _choose(page, level):
    page.click(f"{LEVEL} button[data-level='{level}']")


def _set_level(world, page, level):
    _open_panel(page)
    _choose(page, level)
    page.click(".session-card-ask button:has-text('Allow until this tab closes')")
    _shown(page, level)
    assert world.grant()["level"] == level
    page.evaluate("() => document.querySelector('#agents-panel .btn-close').click()")


@pytest.mark.parametrize("level, may", [("add", "add panels"), ("change", "change this view")])
def test_the_button_says_what_an_agent_may_do_without_asking_and_no_more_after_a_pause(world, level, may):
    page = world.page()
    said, sign = f"An agent may draw images and {may} without asking.", page.locator("#btn-agents .agents-acts")
    assert said not in page.get_attribute("#btn-agents", "aria-label") and sign.is_hidden()
    _set_level(world, page, level)
    assert page.is_hidden("#agents-panel") and sign.is_visible(), "a sign of its own, not a color"
    assert page.get_attribute("#btn-agents", "aria-label").endswith(said) and page.get_attribute("#btn-agents", "title").endswith(said)
    page.click("#btn-agents")
    page.click("button:text-is('Pause all agents')")
    page.wait_for_function("(t) => !document.getElementById('btn-agents').title.includes(t)", arg=said, timeout=20000)
    assert sign.is_hidden()
    page.click("button:text-is('Resume all agents')")
    page.wait_for_selector("button:text-is('Pause all agents')")
    assert sign.is_hidden() and world.grant()["level"] == "ask", "a pause ends the level, and the end of the pause does not give it back"


def test_a_wider_choice_asks_first_and_a_cancel_leaves_nothing(world):
    page = world.page()
    _open_panel(page)
    assert page.eval_on_selector_all(f"{LEVEL} button", "bs => bs.map(b => b.dataset.level)") == ["ask", "add", "change"]
    _choose(page, "change")
    question = page.text_content(".session-card-ask")
    assert "It may change your view at once, without asking." in question and "in this tab alone, while you see it" in question
    assert "It may draw images of its one dataset without asking: of anything in them" in question and "cannot be called back" in question
    page.click(".session-card-ask button:has-text('Cancel')")
    assert page.get_attribute(LEVEL, "data-level") == "ask" and world.grant()["level"] == "ask"


def test_a_change_opens_unasked_as_one_step_with_a_notice_and_undo_returns(world):
    page = world.page()
    _set_level(world, page, "change")
    steps = page.evaluate("() => history.state && history.state.azIdx")
    page.focus("#btn-open-link")
    proposed = world.propose(9)
    _size_is(page, 9)
    assert world.unasked(proposed)
    notice = page.wait_for_selector("text=changed this view", timeout=15000)
    assert notice
    assert page.evaluate("() => document.activeElement.id") == "btn-open-link", "the notice takes no focus: the next Enter is not its Undo"
    assert "changed this view" in page.get_attribute("#btn-agents", "aria-label")
    assert page.evaluate("() => history.state.azIdx") == (steps or 0) + 1
    page.click(f"{NOTICE} button:has-text('Undo')")
    _size_is(page, 3)


def test_a_change_waits_until_undo_can_return_to_the_view_the_page_opened_with(world):
    """As on a slow computer: the level is given before the page has written the view it opened with to the history."""
    page = world.page()
    address = page.evaluate(FIRST_WRITE_WAITS)
    _set_level(world, page, "change")
    proposed = world.propose(9)
    page.wait_for_function("(id) => document.querySelector(`.agents-proposal[data-proposal='${id}']`)", arg=proposed["proposal"], timeout=30000)
    expect_stays(lambda: _size(page) == 3, "it is not applied yet", page=page, seconds=3.0)
    assert page.evaluate("() => location.href") == address, "the case: nothing was written"
    page.evaluate("() => window.write()")
    _size_is(page, 9)
    assert world.unasked(proposed)
    page.click(f"{NOTICE} button:has-text('Undo')", timeout=15000)
    _size_is(page, 3)


#: what a change asks the server before it is on screen; the list of datasets only where the page dropped its copy
CHANGE_WAITS = {"its store": re.compile(r"/fingerprint\?"), "the list of datasets": re.compile(r"/api/v1/datasets(\?|$)")}
#: as a hand does it: the setting, and the event of the control
RESIZE_TO = """([id, size]) => { window.PanelManager.getPanel(id).updateConfig({ pointSize: size, autoPointSize: false }); document.dispatchEvent(new Event('change', { bubbles: true })); }"""
ENTRY = "() => [(history.state || {}).azIdx || 0, history.length, location.href]"


class HeldOnceAccepted(Held):
    """Held from the page's accept on. Some seconds after it opened, the page asks for its store by itself; a page that waits for that is loading, and a level then accepts nothing."""

    def __init__(self, page, pattern):
        self.page, self.pattern, self.routes, accepted = page, pattern, [], []
        page.on("request", lambda r: accepted.append(r) if r.url.endswith("/accept") else None)
        page.route(pattern, lambda route: self.routes.append(route) if accepted else route.continue_())


def _change_that_waits(world, waits, **view):
    """A change nobody pressed for, which the server has said yes to; the page waits for its answer to one question more."""
    page = world.page(**view)
    _set_level(world, page, "change")
    _open_panel(page)
    _entry_written(page)
    told, before = [], page.evaluate(ENTRY)
    page.on("request", lambda r: told.append(r.post_data_json["phase"]) if r.url.endswith("/result") else None)
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache('/api/v1/datasets')")
    answer = (HeldOnceAccepted if waits == "its store" else Held)(page, CHANGE_WAITS[waits])
    with page.expect_response(re.compile(r"/proposals/[0-9a-f]+/accept"), timeout=45000):
        proposed = world.propose(9)
    _wait(page, lambda: answer.routes, "the change waits")
    assert _size(page) == 3, "the case: it is not on screen yet"
    return page, answer, proposed, told, before


def _stop(page, stop):
    where, after = {"Pause all agents": (".agents-foot", "Resume all agents"), "Lock": (".agents-panel-head", None)}.get(stop, (".agents-row", "Resume"))
    page.click(f"{where} button:has-text('{stop}')")
    if stop == "Revoke":
        page.click(".agents-row .session-card-ask button:has-text('Revoke')")
        page.wait_for_selector(".agents-row", state="detached", timeout=30000)
    elif stop == "Lock":
        page.wait_for_selector("#agents-panel", state="hidden", timeout=30000)
    else:
        page.wait_for_selector(f"{where} button:has-text('{after}')", timeout=30000)


@pytest.mark.parametrize("stop", ["Pause", "Pause all agents", "Revoke", "Lock"])
@pytest.mark.parametrize("waits", list(CHANGE_WAITS))
def test_a_change_that_still_opens_never_comes_once_its_agent_is_stopped(world, waits, stop):
    page, answer, proposed, told, before = _change_that_waits(world, waits)
    _stop(page, stop)
    answer.let_go()
    expect_stays(lambda: _size(page) == 3, "nothing of it comes on screen", page=page, seconds=3.0)
    assert page.evaluate(ENTRY) == before, "the entry is the user's, and none is behind or ahead of it"
    assert not page.query_selector("text=changed this view") and "accepted" not in told
    if stop != "Lock":
        page.wait_for_selector("text=closed before it opened", timeout=15000)
        return
    world.headers = {owner.HEADER: owner.issue_token({"state_dir": world.state_dir})}      # unlocked again, as with a new key
    page.evaluate("([key, token]) => localStorage.setItem(key, token)", [world.key, world.headers[owner.HEADER]])
    page.reload()
    page.wait_for_selector("#btn-agents:not([hidden])", timeout=60000)
    _open_panel(page, "For you")
    card = page.locator(f".agents-proposal[data-proposal='{proposed['proposal']}']")
    card.wait_for(timeout=30000)
    expect_stays(lambda: card.count() == 1 and _size(page) == 3, "it waits once, as a card, and is not applied", page=page, seconds=3.0)


@pytest.mark.parametrize("waits, fails", [("its store", False), ("the list of datasets", False), ("the list of datasets", True)], ids=["its store", "the list of datasets", "a list that fails"])
def test_a_change_that_waited_comes_where_nobody_stops_its_agent(world, waits, fails):
    """The list only says how the dataset is spelled: without it the change opens on the path it named."""
    page, answer, proposed, told, before = _change_that_waits(world, waits)
    answer.let_go(fail=fails)
    _size_is(page, 9)
    assert world.unasked(proposed) and "accepted" in told
    assert page.evaluate(ENTRY)[0] == before[0] + 1


@pytest.mark.parametrize("written", [False, True], ids=["just made", "with its entry"])
@pytest.mark.parametrize("acts", ["no stop", "then a pause", "after a pause"])
def test_what_the_user_changes_while_a_change_waits_stays_and_the_change_becomes_a_card(world, acts, written):
    """Nobody pressed for the agent's change: it gives way, whether its agent is stopped or not."""
    page, answer, proposed, told, before = _change_that_waits(world, "the list of datasets")
    if acts == "after a pause":
        _stop(page, "Pause")
    page.evaluate(RESIZE_TO, [P1, 5])
    if acts == "then a pause":
        _stop(page, "Pause")
    if written:
        _wait(page, lambda: page.evaluate(ENTRY)[0] == before[0] + 1, "their change has its entry")
    answer.let_go()
    expect_stays(lambda: _size(page) == 5, "the user's change is on screen", page=page, seconds=3.0)
    _wait(page, lambda: page.evaluate(SETTLED) and page.evaluate(ENTRY)[0] == before[0] + 1, "their change is the one entry more")
    assert page.evaluate(ENTRY)[1] == before[1] + 1, "and none is ahead of it"
    assert "accepted" not in told and not page.query_selector("text=changed this view")
    _open_panel(page, "For you")
    card = page.locator(f".agents-proposal[data-proposal='{proposed['proposal']}']")
    assert card.count() == 1, "the agent's change waits as a card"
    # that the view was changed since is reason enough: only a pause is said beside it
    assert card.locator(".agents-proposal-moved").count() == 1 and card.locator(".agents-why-waits").all_inner_texts() == ([] if acts == "no stop" else ["This agent is paused."])
    page.reload()
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    _size_is(page, 5)
    page.go_back()
    _size_is(page, 3)


def test_a_change_that_waits_gives_way_to_a_press_that_changes_nothing_and_says_that_it_waits(world):
    """What a press will do may not be in the view yet."""
    page, answer, proposed, told, before = _change_that_waits(world, "the list of datasets")
    page.keyboard.press("Shift")
    answer.let_go()
    expect_stays(lambda: _size(page) == 3, "the change is not on screen", page=page, seconds=3.0)
    assert page.evaluate(ENTRY) == before and "accepted" not in told
    _open_panel(page, "For you")
    card = page.locator(f".agents-proposal[data-proposal='{proposed['proposal']}']")
    _wait(page, lambda: card.locator(".agents-why-waits").all_inner_texts() == ["It waits for you."], "the card says why", timeout=15)
    assert card.locator(".agents-proposal-moved").count() == 0


@pytest.mark.parametrize("cells", ["stand", "are asked for", "are still read"])
def test_a_change_that_waits_gives_way_to_other_cells_the_user_chooses(world, cells):
    part = "() => document.getElementById('subset-part-input').value"
    page, answer, proposed, told, before = _change_that_waits(world, "the list of datasets", subset={"n": 40, "seed": 0, "part": 0})
    held, holding = [], [cells == "are still read"]
    page.route("**/api/v1/data/subset*", lambda route: held.append(route) if holding[0] else route.fallback())
    page.press("#subset-part-next", "Enter")
    if cells == "stand":
        _wait(page, lambda: page.evaluate(part) == "2" and page.evaluate(ENTRY)[0] == before[0] + 1, "their cells")
    elif cells == "are still read":
        _wait(page, lambda: held, "their cells are read")
    answer.let_go()
    if cells == "are still read":
        page.wait_for_selector("text=was not opened", timeout=30000)
        holding[0] = False
        for route in held:
            route.fallback()
    _wait(page, lambda: page.evaluate(part) == "2" and page.evaluate(SETTLED), "their cells stand", timeout=30)
    expect_stays(lambda: _size(page) == 3 and page.evaluate(part) == "2", "the change is not on screen", page=page, seconds=3.0)
    assert page.evaluate(ENTRY)[:2] == [before[0] + 1, before[1] + 1] and "accepted" not in told
    _open_panel(page, "For you")
    card = page.locator(f".agents-proposal[data-proposal='{proposed['proposal']}']")
    assert card.count() == 1 and card.locator(".agents-proposal-moved").count() == 1, "it waits as a card, and says that the view was changed since"
    page.go_back()
    _wait(page, lambda: page.evaluate(part) == "1" and _size(page) == 3 and page.evaluate(SETTLED), "one Back: the cells from before", timeout=30)


@pytest.mark.parametrize("below", [False, True], ids=["alone", "a card below"])
def test_a_change_by_its_level_keeps_its_place_only_for_what_stands_below(world, below):
    page = world.page()
    _set_level(world, page, "change")
    page.evaluate("() => { if (document.querySelector('#agents-panel').hidden) document.getElementById('btn-agents').click(); }")
    page.click("#agents-tab-you")
    page.evaluate("() => { window.__busy = setInterval(() => window.dispatchEvent(new PointerEvent('pointermove', { clientX: 300, clientY: 300 })), 200); }")          # with a place, as a browser's own has
    proposed = world.propose(9)
    page.wait_for_selector(f"[data-proposal='{proposed['proposal']}']", timeout=20000)
    asks = below and world.propose(7, subset=None)["proposal"]      # one that names the cells shown always asks
    if below:
        page.wait_for_selector(f"[data-proposal='{asks}']", timeout=20000)
        at = "(id) => document.querySelector(`[data-proposal='${id}']`).getBoundingClientRect().top"      # in one step: the panel may be drawn anew at any time
        top = page.evaluate(at, asks)
    page.evaluate("() => clearInterval(window.__busy)")
    _size_is(page, 9)
    assert world.unasked(proposed)
    page.wait_for_selector(f"[data-proposal='{proposed['proposal']}']", state="detached", timeout=20000)
    over = page.locator(".agents-over")
    if not below:
        expect_stays(lambda: over.count() == 0, "no empty card where nothing can slide", page=page, seconds=2.5)
        return
    assert "It was applied by itself, as you allowed." in over.inner_text()
    assert abs(page.evaluate(at, asks) - top) < 1


def test_a_change_its_level_did_not_apply_after_all_ends_like_any_other_request(world):
    page = world.page()
    _set_level(world, page, "change")
    page.evaluate("() => { if (document.querySelector('#agents-panel').hidden) document.getElementById('btn-agents').click(); }")
    page.click("#agents-tab-you")
    tried = []
    page.route("**/api/v1/agent/proposals/*/accept", lambda route: (tried.append(1), route.fulfill(status=503, json={"error": "busy"})))
    proposed = world.propose(9)
    _wait(page, lambda: tried, "the page tried to apply it")
    card = page.locator(f"[data-proposal='{proposed['proposal']}']")
    expect_stays(lambda: card.count() == 1, "it waits for the user now", page=page, seconds=1.0)
    world.tool("withdraw_proposal", proposal=proposed["proposal"])
    over = page.locator(".agents-over")
    over.wait_for(timeout=20000)
    assert "This no longer waits for you" in over.inner_text() and "applied" not in over.inner_text()


def test_the_level_counts_for_an_open_dataset_the_agent_has_under_every_dataset(world):
    grant = world.grant()
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/every", {"every": True, "version": grant["version"]})
    page = world.page(dataset=world.b)
    _set_level(world, page, "change")
    document = {"view": view_of({P1: plot(P1, pointSize=9, autoPointSize=False)})}
    proposed = world.tool("propose_view", dataset="b.zarr", set=document, mode="replace", description="points of size 9", reason="to look")
    _size_is(page, 9)
    assert world.unasked(proposed) and world.grant()["datasets"] == [world.a]
    page.click(f"{NOTICE} button:has-text('Undo')")
    _size_is(page, 3)


def _heard_of(page, proposed):
    """The page knows of the proposal: only from then on does it say anything that nothing changes."""
    page.wait_for_selector(f"[data-proposal='{proposed['proposal']}']", state="attached", timeout=30000)


def _keeps_size(page, size, reason):
    def check():
        now = _size(page)
        assert now == size, f"size {now}, not {size}: {reason}"
    expect_stays(check, reason, page=page, seconds=6.0)


def test_a_hidden_tab_a_busy_page_and_a_filter_keep_the_card(world):
    page = world.page()
    _set_level(world, page, "change")
    page.evaluate("() => Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' })")
    hidden = world.propose(9)
    _heard_of(page, hidden)
    _keeps_size(page, 3, "nothing changes in a hidden tab")
    assert world.status(hidden)["status"] == "pending"
    page.evaluate("() => { delete document.visibilityState; }")
    # the hand is there at once, not only 200 ms later: a change heard of before it may come
    page.evaluate("() => { const move = () => window.dispatchEvent(new PointerEvent('pointermove', { clientX: 300, clientY: 300 })); move(); window.__busy = setInterval(move, 200); }")
    busy = world.propose(8)
    _heard_of(page, busy)
    _keeps_size(page, 3, "nothing changes under the user's hand")
    page.evaluate("() => clearInterval(window.__busy)")
    _size_is(page, 8)
    assert world.unasked(busy)
    asks = world.propose(7, subset=None)
    _keeps_size(page, 8, "a proposal that names the cells shown always asks")
    assert world.status(asks)["status"] == "pending"


@pytest.fixture(params=["owner", "login"])
def either(request, browser, tmp_path):
    """Run 6 of section 12 holds with sign-in off (an unlocked page) and on."""
    w = World(request.getfixturevalue(f"{request.param}_server"), browser, _agent_name(request), tmp_path)
    yield w
    w.close()


def test_run_6_a_change_applies_unasked_is_undone_and_recorded_and_a_subset_asks(either):
    page = either.page()
    _set_level(either, page, "change")
    proposed = either.propose(9)
    _size_is(page, 9)
    assert either.unasked(proposed)
    page.click(f"{NOTICE} button:has-text('Undo')")
    _size_is(page, 3)
    [path] = glob.glob(os.path.join(either.state_dir, "**", "audit.jsonl"), recursive=True)
    with open(path) as handle:
        records = handle.read()
    assert '"unasked"' in records and "agent.level" in records
    asks = either.propose(7, subset=None)
    expect_stays(lambda: _size(page) == 3, "a proposal that names the cells shown always asks", page=page, seconds=6.0)
    assert either.status(asks)["status"] == "pending"


def test_three_undos_set_the_agent_to_ask(world):
    page = world.page()
    _set_level(world, page, "change")
    for size in (9, 8, 7):
        proposed = world.propose(size)
        _size_is(page, size)
        assert world.unasked(proposed)
        page.click("#view-undo")
        _size_is(page, 3)
    page.wait_for_selector("text=asks again: you undid its last 3 changes", timeout=15000)
    _open_panel(page)
    _shown(page, "ask")
    assert world.grant()["level"] == "ask"


CHANGED = f"{NOTICE}:has-text('changed this view')"
SINCE = "The view was changed since. Undo at the top goes back step by step."


def _applied(world, page, size):
    proposed = world.propose(size)
    _size_is(page, size)
    page.wait_for_selector(f"{CHANGED} button:has-text('Undo')", timeout=15000)
    assert world.unasked(proposed)


def _type_size(page, size):
    """The size the plot has then: a typed one snaps to the steps the plot draws."""
    before = _size(page)
    page.fill(f"#point-size-input-{P1}", str(size))
    page.press(f"#point-size-input-{P1}", "Tab")
    until(page, f"(before) => window.PanelManager.getPanel('{P1}').getConfig().pointSize !== before", before)
    return _size(page)


def test_undo_in_the_notice_never_takes_back_what_the_user_did_after_the_change(world):
    page = world.page()
    _set_level(world, page, "change")
    _applied(world, page, 9)
    own = _type_size(page, 12)
    page.wait_for_selector(f"{CHANGED}:has-text('{SINCE}')", timeout=15000)
    assert page.locator(f"{CHANGED} button:text-is('Undo')").count() == 0 and _size(page) == own != 9
    page.click("#view-undo")
    _size_is(page, 9)
    page.click(f"{CHANGED} button:text-is('Undo')")
    _size_is(page, 3)
    page.wait_for_selector(CHANGED, state="detached", timeout=15000)


def test_undo_in_the_notice_takes_back_one_change_at_a_press(world):
    """Two presses at once are one, and the next change has its own; each lands on the entry before."""
    page = world.page()
    _set_level(world, page, "change")
    own = _type_size(page, 12)
    for size in (9, 8):
        _applied(world, page, size)
    last = page.evaluate("() => history.state.azIdx")
    press = "(css) => { const undo = [...document.querySelectorAll(css)].find((n) => n.textContent.includes('changed this view')).querySelector('[data-action=\"undo\"]'); undo.click(); undo.click(); }"
    for at, size in ((last - 1, 9), (last - 2, own)):
        page.wait_for_selector(f"{CHANGED} button:text-is('Undo')", timeout=15000)
        page.evaluate(press, NOTICE)
        _size_is(page, size)
        expect_stays(lambda: _size(page) == size and page.evaluate("() => history.state.azIdx") == at, "one step, and no more", page=page, seconds=2.0)
    page.wait_for_selector(CHANGED, state="detached", timeout=15000)


def test_the_undo_button_and_the_undo_of_the_notice_at_once_are_one_step(world):
    page = world.page()
    _set_level(world, page, "change")
    own = _type_size(page, 12)
    _applied(world, page, 9)
    last = page.evaluate("() => history.state.azIdx")
    page.evaluate("""(css) => { document.getElementById('view-undo').click();
        [...document.querySelectorAll(css)].find((n) => n.textContent.includes('changed this view')).querySelector('[data-action="undo"]').click(); }""", NOTICE)
    _size_is(page, own)
    expect_stays(lambda: _size(page) == own and page.evaluate("() => history.state.azIdx") == last - 1, "the user's own change is not taken back with it", page=page, seconds=2.0)


GROUPS = [{"source": {"type": "obs", "key": "A"}}]
#: Every panel type, as an agent sets one up with little: what a panel writes by itself when it is built again comes on top.
EACH_TYPE = {
    "cell-plot": plot("cell-plot-X"), "gene-plot": {}, "gene-set": {}, "gene-signature": {}, "cell-gene": {}, "cell-count": {},
    "cell-table": {"columns": [{"type": "obs", "key": "A", "column": ""}]}, "gene-table": {}, "cell-grouping": {"version": 1, "partitionings": GROUPS},
}


def test_every_panel_type_is_in_the_walk():
    assert set(EACH_TYPE) == set(panel_schema()["panelTypes"])


@pytest.mark.parametrize("kind", sorted(EACH_TYPE))
def test_undo_in_the_notice_works_after_a_step_away_and_back_with_every_panel_type(world, kind):
    """A panel closed and brought back by Undo is built again: it writes no key that makes the view another one."""
    page, tile = world.page(), f"{kind}-X"
    _set_level(world, page, "change")
    panels = {P1: plot(P1, pointSize=9, autoPointSize=False), tile: {**EACH_TYPE[kind], "id": tile, "title": "X"}}
    world.tool("propose_view", dataset=world.a, set={"view": view_of(panels)}, mode="replace", description="one more", reason="to look")
    _size_is(page, 9)
    page.wait_for_selector(f"{CHANGED} button:text-is('Undo')", timeout=15000)
    seen = "async () => (await import('/static/js/app/proposal-host.js')).proposalHost().seen()"
    until(page, f"async () => (await ({seen})()).still")
    noted = page.evaluate(seen)["view"]
    page.click(f".tile[data-tile-id='{tile}'] .tile-close")
    page.wait_for_selector(f"{CHANGED}:has-text('{SINCE}')", timeout=15000)
    page.click("#view-undo")
    page.wait_for_selector(f".tile[data-tile-id='{tile}']", timeout=15000)
    until(page, f"async () => (await ({seen})()).still")
    page.wait_for_selector(f"{CHANGED} button:text-is('Undo')", timeout=15000)
    configs = [json.loads(view.split("\n", 1)[1])["layout"]["panelConfigs"][tile] for view in (noted, page.evaluate(seen)["view"])]
    assert configs[0] == configs[1], "the panel as it was"
    page.click(f"{CHANGED} button:text-is('Undo')")
    _size_is(page, 3)
    page.wait_for_selector(CHANGED, state="detached", timeout=15000)


def test_a_view_sent_back_keeps_the_score_method_and_the_hidden_groups_and_a_lost_one_is_named(owner_server, browser, request, tmp_path):
    """What get_view tells is what an agent sends back: a key it does not tell would be lost with any change."""
    world, boxes = World(owner_server, browser, _agent_name(request), tmp_path, see_view=True), "cell-gene-B"
    kept = "([plot, boxes]) => [window.PanelManager.getPanel(plot), window.PanelManager.getPanel(boxes)].map((p) => p && p.getConfig()).map((c) => c && (c.color.hiddenLevels || c.cellScore || null))"
    try:
        color = {"type": "obs", "key": "A", "column": "", "hiddenLevels": ["x"]}
        page = world.page(panels={P1: plot(P1, pointSize=3, autoPointSize=False, color=color),
                                  boxes: {"id": boxes, "title": "Boxes", "mode": "box", "boxes": "gene_cells", "sections": [{"gene": "g0"}], "cellScore": "sum"}})
        page.wait_for_selector(f".tile[data-tile-id='{boxes}']", timeout=60000)
        assert page.evaluate(kept, [P1, boxes]) == [["x"], "sum"]
        _set_level(world, page, "change")
        _wait(page, lambda: world.tool("get_view").get("view"), "the agent has the view")
        view = world.tool("get_view")["view"]
        configs = view["layout"]["panelConfigs"]
        assert (configs[P1]["color"].get("hiddenLevels"), configs[boxes].get("cellScore")) == (["x"], "sum")
        configs[P1]["pointSize"] = 9
        world.tool("propose_view", dataset=world.a, set={"view": view}, mode="replace", description="larger points", reason="to look")
        _size_is(page, 9)
        page.wait_for_selector(f"{CHANGED} button:text-is('Undo')", timeout=15000)
        assert page.evaluate(kept, [P1, boxes]) == [["x"], "sum"]
        assert "Score of a section" not in page.inner_text(CHANGED)
        view = world.tool("get_view")["view"]
        view["layout"]["panelConfigs"][P1]["pointSize"] = 6
        del view["layout"]["panelConfigs"][boxes]["cellScore"]
        world.tool("propose_view", dataset=world.a, set={"view": view}, mode="replace", description="smaller points", reason="to look")
        _size_is(page, 6)
        page.wait_for_selector(f"{CHANGED}:has-text('Score of a section: “sum” → default')", timeout=15000)
    finally:
        world.close()


def test_undo_in_the_notice_pressed_right_after_an_edit_leaves_the_edit(world):
    page = world.page()
    _set_level(world, page, "change")
    _applied(world, page, 9)
    page.evaluate("""([field, notice]) => {
        const input = document.getElementById(field);
        input.value = '12';
        input.dispatchEvent(new Event('change', { bubbles: true }));
        [...document.querySelectorAll(notice)].find((n) => n.textContent.includes('changed this view')).querySelector('[data-action="undo"]').click();
    }""", [f"point-size-input-{P1}", NOTICE])
    page.wait_for_selector(f"{CHANGED}:has-text('{SINCE}')", timeout=15000)
    expect_stays(lambda: abs(_size(page) - 12) < 0.5, "the edit is no part of the agent's change", page=page, seconds=2.0)


def test_undo_in_the_notice_leaves_an_edit_that_no_event_told_of(world):
    """A field that acts late, a color that comes: the view changes as soon as the notice stands, with no press or key at that moment."""
    page = world.page()
    _set_level(world, page, "change")
    page.evaluate("""([field, notice]) => {
        const seen = new MutationObserver(() => {
            const undo = [...document.querySelectorAll(notice)].find((n) => n.textContent.includes('changed this view'))?.querySelector('[data-action="undo"]');
            if (!undo) return;
            seen.disconnect();
            const input = document.getElementById(field);
            input.value = '12';
            jQuery(input).triggerHandler('change');
            undo.click();
        });
        seen.observe(document.body, { childList: true, subtree: true });
    }""", [f"point-size-input-{P1}", NOTICE])
    world.propose(9)
    page.wait_for_selector(f"{CHANGED}:has-text('{SINCE}')", timeout=45000)
    expect_stays(lambda: abs(_size(page) - 12) < 0.5, "the edit is no part of the agent's change", page=page, seconds=2.0)


def test_undo_in_the_notice_leaves_an_edit_made_before_the_server_has_heard_of_the_change(world):
    """The page tells the server that the change stands, and the server is slow to answer. An edit that no event told of (a field that acts late) comes meanwhile: it
    goes into the entry of the agent's change, and only the page's own look at that change tells the two apart."""
    page = world.page()
    _set_level(world, page, "change")
    held = Held(page, "**/api/v1/agent/proposals/*/result")
    page.evaluate("""([field, id]) => { const real = window.fetch; window.edited = null;
        window.fetch = (what, how) => {
            const input = document.getElementById(field);
            if (window.edited === null && input && /proposals\\/[^/]+\\/result$/.test(String(what.url || what))) {
                const before = window.PanelManager.getPanel(id).getConfig().pointSize;
                input.value = '12';
                jQuery(input).triggerHandler('change');
                window.edited = [before, window.PanelManager.getPanel(id).getConfig().pointSize];
            }
            return real(what, how);
        }; }""", [f"point-size-input-{P1}", P1])
    world.propose(9)
    _wait(page, lambda: held.routes and page.evaluate("() => window.edited"), "the page tells the server, and the size has changed")
    before, after = page.evaluate("() => window.edited")
    assert before == 9 and abs(after - 12) < 0.5, "the edit came after the change and reached the plot"
    _entry_written(page)
    held.let_go()
    page.click(f"{CHANGED} button:text-is('Undo')", timeout=15000)
    page.wait_for_selector(f"{CHANGED}:has-text('{SINCE}')", timeout=15000)
    expect_stays(lambda: abs(_size(page) - 12) < 0.5, "the edit is no part of the agent's change", page=page, seconds=2.0)


def test_undo_in_the_notice_takes_the_change_back_whatever_its_plot_filled_in_before_the_server_had_heard_of_it(world):
    """A color and an axis that the plot has not shown before, and a server slow to hear of the change: nobody changed anything meanwhile."""
    page = world.page()
    _set_level(world, page, "change")
    before = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color", P1)
    held = Held(page, "**/api/v1/agent/proposals/*/result")
    changed = plot(P1, pointSize=9, autoPointSize=True, x={"type": "obs", "key": "grp", "column": ""}, color={"type": "obs", "key": "C", "column": ""})
    world.tool("propose_view", dataset=world.a, set={"view": view_of({P1: changed})}, mode="replace", description="colored by C", reason="to look")
    _wait(page, lambda: held.routes, "the change stands, and the page has said so")
    settings = "(id) => JSON.stringify(window.PanelManager.getPanel(id).getConfig())"
    stood = json.loads(page.evaluate(settings, P1))
    expect_stays(lambda: page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color.key", P1) == "C", "the plot fills in what it fills in by itself", page=page, seconds=2.0)
    later = json.loads(page.evaluate(settings, P1))
    print("filled in while the server had not heard:", {k: (stood.get(k), later.get(k)) for k in {*stood, *later} if stood.get(k) != later.get(k)}, "| color and x then:", later["color"], later["x"])
    held.let_go()
    page.click(f"{CHANGED} button:text-is('Undo')", timeout=15000)
    _wait(page, lambda: page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color.key", P1) == before["key"] and _size(page) == 3, "one press takes the change back")
    assert not page.locator(f"{NOTICE}:has-text('{SINCE}')").count()


def test_other_cells_chosen_while_a_change_opens_come_back_with_it(world):
    """The change names a cell, and its plot waits for that cell's row: Undo twice, Redo twice, and the change and their cells are on screen."""
    page = world.page()
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.a, "images": "ask", "values": True, "version": world.grant()["version"]})
    _set_level(world, page, "change")
    _entry_written(page)
    first, at = page.evaluate(ENTRY)[0], lambda: page.evaluate(ENTRY)[0]
    every = page.inner_text("#cell-count")
    page.evaluate(HOLD_ROWS)
    world.propose(9, constants={"focusedCell": "c7"})
    _wait(page, lambda: at() == first + 1 and page.evaluate("() => window.rowsHeld() > 0"), "its entry is made, its plot waits")
    _apply_other_cells(page)
    _wait(page, lambda: at() == first + 2, "their cells have an entry")
    for position in (first + 1, first):
        page.click("#view-undo")
        _wait(page, lambda: at() == position, "Undo")
    page.evaluate("() => window.letRows()")
    size = lambda: page.evaluate("(id) => window.PanelManager.getPanel(id)?.getConfig().pointSize ?? null", P1)  # noqa: E731  (no plot between two views)
    _wait(page, lambda: size() == 3 and page.evaluate(SETTLED), "the user's view is back")
    for position in (first + 1, first + 2):
        page.click("#view-redo")
        _wait(page, lambda: at() == position and size() == 9 and page.evaluate(SETTLED), "Redo")
    _wait(page, lambda: page.inner_text("#cell-count") != every, "the change with their cells")


def test_an_agent_has_one_notice_clear_of_the_agents_button_and_it_goes_with_its_changes(world):
    page = world.page()
    page.set_viewport_size({"width": 1440, "height": 900})
    _set_level(world, page, "change")
    for size in (9, 8):
        _applied(world, page, size)
    assert page.locator(CHANGED).count() == 1 and "Point size: 9 → 8" not in page.inner_text(CHANGED) and " → 8" in page.inner_text(CHANGED) and "Earlier changes" not in page.inner_text(CHANGED), "two steps on one setting are one change, told against what the user had"
    page.click("#btn-agents", timeout=5000)
    page.wait_for_selector("#agents-panel", state="visible")
    page.click("#agents-panel .btn-close")
    for size, left in ((9, 1), (3, 0)):
        page.click("#view-undo")
        _size_is(page, size)
        page.wait_for_function("([css, n]) => [...document.querySelectorAll(css)].filter((e) => e.textContent.includes('changed this view')).length === n", arg=[NOTICE, left], timeout=15000)


def test_a_dialog_that_opens_does_not_answer_the_notice_of_a_change(world):
    page = world.page()
    _set_level(world, page, "change")
    _applied(world, page, 9)
    page.evaluate("() => document.getElementById('btn-open-link').click()")
    page.wait_for_selector(".modal.show")
    page.wait_for_selector(CHANGED, state="detached", timeout=15000)
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal.show", state="detached")
    page.click(f"{CHANGED} button:text-is('Undo')", timeout=15000)
    _size_is(page, 3)


def test_the_add_level_brings_panels_closed_and_undo_removes_just_those(world):
    page = world.page()
    _set_level(world, page, "add")
    ids = lambda: sorted(page.evaluate("() => window.PanelManager.getAllPanels().map(p => p.getId())"))       # noqa: E731
    before = ids()
    replaces = world.propose(9)
    expect_stays(lambda: _size(page) == 3, "add does not replace", page=page, seconds=5.0)
    assert world.status(replaces)["status"] == "pending"
    world.propose(8, mode="add")
    page.wait_for_function("(n) => window.PanelManager.getAllPanels().length === n", arg=len(before) + 1, timeout=45000)
    assert _size(page) == 3
    page.wait_for_selector("text=added 1 panel, closed", timeout=15000)
    page.click(f"{NOTICE}:has-text('added 1 panel') button:has-text('Undo')")
    page.wait_for_function("(n) => window.PanelManager.getAllPanels().length === n", arg=len(before), timeout=15000)
    assert ids() == before, "exactly the panel that arrived is gone"


def test_undo_of_an_add_takes_a_panel_that_cannot_be_built_out_of_the_view_and_the_saved_session(world):
    """A panel whose type is switched off is kept as configuration only and listed nowhere: Undo is what takes it out."""
    page = world.page()
    _set_level(world, page, "add")
    in_view = lambda: sorted(page.evaluate(CONFIGS))       # noqa: E731
    saved = "() => JSON.stringify(Object.values({ ...localStorage, ...sessionStorage }))"
    before = in_view()
    page.evaluate("() => { window.PanelManager.registerClosedPanel = () => null; }")      # as for a type that is switched off
    world.propose(8, mode="add")
    page.wait_for_selector("text=added 1 panel, closed", timeout=45000)
    (brought,) = set(in_view()) - set(before)
    page.wait_for_function(f"(id) => ({saved})().includes(id)", arg=brought, timeout=30000)
    page.click(f"{NOTICE}:has-text('added 1 panel') button:has-text('Undo')")
    until(page, "async (id) => { const { SessionManager } = await import('/static/js/session-manager.js'); return !JSON.stringify(SessionManager.captureView()).includes(id); }", brought)
    assert in_view() == before
    page.wait_for_function(f"(id) => !({saved})().includes(id)", arg=brought, timeout=30000)      # by the page's own next save


def test_a_second_tab_shows_stop_and_applies_nothing_and_closing_the_holder_ends_the_level(world):
    holder = world.page()
    other = world.page()
    _set_level(world, holder, "change")
    _open_panel(other)
    other.wait_for_selector(".agents-level-elsewhere:has-text('Set in another tab: your view is changed there, not here')", timeout=20000)
    other.click(".agents-level-elsewhere button:has-text('Stop')")
    other.wait_for_selector(".agents-level-elsewhere", state="detached", timeout=20000)
    assert world.grant()["level"] == "ask"
    proposed = world.propose(9)
    expect_stays(lambda: _size(holder) == 3 and _size(other) == 3, "neither tab applies it", page=holder, seconds=6.0)
    assert world.status(proposed)["status"] == "pending"
    _set_level(world, holder, "change")
    other.wait_for_selector(".agents-level-elsewhere", timeout=20000)
    holder.goto("about:blank")
    # within 20 s: pagehide gave it back, long before the 150 s lease would have ended
    other.wait_for_selector(".agents-level-elsewhere", state="detached", timeout=20000)
    assert world.grant()["level"] == "ask"


def test_the_foot_says_until_when_and_an_unlock_that_ran_its_life_says_so(world):
    page = world.page()
    _open_panel(page)
    assert page.text_content(".agents-unlocked-until").startswith("This page stays unlocked until ")
    path = os.path.join(world.state_dir, "run", owner.TOKENS_FILE)
    digest = owner._digest(world.headers[owner.HEADER])
    with open(path) as handle:
        data = json.load(handle)
    for row in data["tokens"]:
        if row["hash"] == digest:
            row["created"] = time.time() - 7 * 86400 + 12
    with open(path, "w") as handle:
        json.dump(data, handle)
    page.wait_for_selector("#btn-agents[data-state='locked']", timeout=45000)
    page.click("#btn-agents")
    page.wait_for_selector("text=This page’s unlock has reached its end, so it is locked again.", timeout=15000)


def test_the_question_to_add_this_dataset_stays_when_the_server_first_hears_which_one_is_open(world, owner_server, browser, tmp_path):
    """The page has its dataset open before an answer about the agents was made for it. An agent that is gone had the dataset."""
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/scope", {"dataset": world.b, "add": True, "version": world.grant()["version"]})
    (tmp_path / "next").mkdir()
    world = World(owner_server, browser, "The next agent", tmp_path / "next")          # which revokes the one before
    page = world.page(dataset=world.b)
    state, early, late = "**/api/v1/agent/state*", [], []
    page.evaluate("""async () => { const { DatasetState } = await import('/static/js/utils/dataset-state.js'); const now = DatasetState.get;
        window.__opened = () => { DatasetState.get = now; }; DatasetState.get = () => ({ ...now(), status: 'opening' }); }""")
    page.route(state, lambda route: (late if "open=" in route.request.url else early).append(route))
    _open_panel(page)
    _wait(page, lambda: early, "the page asks while its dataset is still opening")
    page.evaluate("() => window.__opened()")
    early[0].continue_()
    page.click("button:has-text('Add this dataset')")
    question = page.locator(".session-card-ask")
    question.wait_for()
    _wait(page, lambda: late, "it asks again, now with the dataset it opened")
    with page.expect_response(lambda r: "/agent/state" in r.url):
        page.unroute(state)          # which lets go what is held
    expect_stays(question.is_visible, "nothing the question is about has changed", page=page, seconds=1.0)
    question.locator("button:has-text('Add it')").click()
    page.wait_for_selector("button:has-text('Add this dataset')", state="detached", timeout=15000)
    assert world.b in world.grant()["datasets"]
    world.close()


def test_add_this_dataset_asks_and_then_the_agent_may_work_with_it(world):
    page = world.page(dataset=world.b)
    _open_panel(page)
    page.click("button:has-text('Add this dataset')")
    assert "work with" in page.text_content(".session-card-ask") and world.grant()["datasets"] == [world.a]
    assert "It will see the structure of this dataset, with the names of its groups, which can be sample or patient ids." in page.text_content(".session-card-ask")
    page.click(".session-card-ask button:has-text('Add it')")
    page.wait_for_selector("button:has-text('Add this dataset')", state="detached", timeout=15000)
    assert world.grant()["scopes"][world.b] == {"images": "ask", "values": False}
    assert world.tool("describe_dataset", dataset=world.b)


@pytest.mark.parametrize("level", ["change", "add"])
@pytest.mark.parametrize("how", ["switch", "link", "panel set"])
def test_nothing_is_applied_unasked_while_what_the_user_opens_waits(world, how, level):
    """It would come over the view they are about to leave, and end their switch. It waits as a card, and what they chose opens."""
    page = world.page()
    _set_level(world, page, level)
    _entry_written(page)
    panels = "() => window.PanelManager.getAllPanels().length"
    had = page.evaluate(panels)
    if how == "switch":
        page.evaluate(KEEP_FILTER, [{"col": "grp", "op": "<", "value": 50}])
        waits = Held(page, re.compile(r"(structure|subset).*b\.zarr"))
        start_open_dataset(page, world.b)
    else:
        page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache('/api/v1/datasets')")
        waits = Held(page, re.compile(r"/api/v1/datasets(\?|$)"))
        _open_mine(page, how, world.a)
    _wait(page, lambda: waits.routes, "what the user chose waits")
    world.propose(9, **({"mode": "add"} if level == "add" else {}))
    page.wait_for_selector(".agents-proposal", state="attached", timeout=30000)
    expect_stays(lambda: _size(page) == 3 and page.evaluate(panels) == had, "nobody pressed for it, and what the user chose is on its way", page=page, seconds=5.0)
    waits.let_go()
    if how == "switch":
        _wait(page, lambda: dataset_path(page) == world.b and page.evaluate(SETTLED), "the dataset the user chose opens", timeout=30)
    else:
        _wait(page, lambda: page.query_selector(f".tile[data-tile-id='{P4}']") and page.evaluate(SETTLED), "what the user chose opens", timeout=30)
