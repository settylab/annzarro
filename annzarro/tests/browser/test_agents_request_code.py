"""An agent connects by a request code, as the user meets it (contract 0.10.0, 6.3, 6.5 and 6.7), and the cases of 3.3 with real tabs: which page
an agent belongs to after a reload, Back, a duplicated tab, two windows, a closed tab and a restart.

A real server with its port for agents; the agent's side is ``agent_standin.py``. Needs Playwright; ANNZARRO_BROWSERS=chromium,webkit runs every
case in both (Chromium alone by default).
"""
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.agent_standin import StandIn  # noqa: E402
from annzarro.tests.browser.agents_parts import show_part  # noqa: E402
from annzarro.tests.browser.test_agent_stage import _owner, agents  # noqa: E402,F401  (fixture: a server with agents on)
from annzarro.tests.browser.test_agents_page import DATA_DIR, REPO, _free_port  # noqa: E402
from annzarro.tests.browser.test_agents_proposals import P1  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_agents_real_routes import _http  # noqa: E402
from annzarro.tests.browser.test_what_will_change import plot, view_of  # noqa: E402
from annzarro.tests.browser.waits import _wait, dialog_open, expect_stays  # noqa: E402

expect = playwright.expect
ENGINES = os.environ.get("ANNZARRO_BROWSERS", "chromium").split(",")
DATASET = os.path.join(DATA_DIR, "fixture_small.zarr")
OPEN = f"?dataset_path={urllib.parse.quote(DATASET, safe='/')}"
GIVE, ROWS = "#agents-panel .agents-give", "#agents-panel .agents-row"
WAITING = "Waiting for the agent with this code. It connects when it asks again, within 10 minutes."

#: the clipboard, as the page writes to it
CLIPBOARD = "Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (t) => { window.__copied = t; } } });"


@pytest.fixture(scope="module", params=ENGINES)
def engine(request):
    with playwright.sync_playwright() as p:
        made = getattr(p, request.param).launch()
        yield made
        made.close()


class World:
    """One browser profile of the owner, unlocked, and the agents that connect to it."""

    def __init__(self, engine, agents, folder, script="", **context):
        self.root, self.state = agents
        self.folder, self.headers = folder, _owner(self.state)
        with open(os.path.join(self.state["state_dir"], "instance-id")) as handle:
            self.instance = handle.read().strip()
        _http(self.root, "POST", "/api/v1/agent/revoke-all", {}, self.headers)
        self.context = engine.new_context(**{"viewport": {"width": 1440, "height": 900}, **context})
        key = json.dumps(f"annzarro-agent-owner:{self.instance}")
        self.context.add_init_script(f"if (!localStorage.getItem({key})) localStorage.setItem({key}, {json.dumps(next(iter(self.headers.values())))}); {CLIPBOARD} {script}")

    def page(self, path=OPEN):
        page = self.context.new_page()
        page.goto(f"{self.root}/{path}")
        return self.ready(page)

    def ready(self, page):
        page.wait_for_selector("#btn-agents:not([hidden])", timeout=60000)
        page.wait_for_function("() => document.querySelector('#btn-agents').dataset.state !== 'locked'")
        if "dataset_path=" in page.url:
            page.wait_for_selector("#dataset-button[data-state='open']", timeout=60000)
        return page

    def panel(self, page):
        if page.query_selector("#agents-panel:not([hidden])") is None:
            page.evaluate("() => document.getElementById('btn-agents').click()")      # through the DOM: a notice may stand over the header
        page.wait_for_selector("#agents-panel:not([hidden])")
        return page

    def page_id(self, page):
        return page.evaluate("(k) => sessionStorage.getItem(k)", f"annzarro-agent-page:{self.instance}")

    def prompt(self, page):
        """The prompt, as Copy puts it into the clipboard."""
        show_part(self.panel(page), "Agents")
        page.evaluate("() => { window.__copied = null; }")
        page.click(f"{GIVE} button:text-is('Copy')")
        expect(page.locator(f"{GIVE} [role=status]")).to_contain_text("Copied")
        return page.evaluate("() => window.__copied")

    def paste(self, page, text):
        show_part(page, "Agents")
        page.fill("#agents-paste", text)
        page.press("#agents-paste", "Enter")

    def allow(self, page):
        dialog_open(page)
        page.click(".agents-dialog button:text-is('Allow')")
        page.wait_for_selector(".agents-dialog", state="detached")

    def connected(self, page, name="Claude Code"):
        """An agent that this page's user connected here."""
        agent = StandIn(self.prompt(page), self.folder, name)
        self.paste(page, agent.printed())
        self.allow(page)
        expect(page.locator("#agents-panel")).to_contain_text(WAITING)
        assert agent.collect()["status"] == "allowed"
        expect(page.locator("#agents-panel")).to_contain_text("Does your agent say so?")
        return agent

    def until_closed(self, grant):
        """Until the server counts the agent's page as closed, 30 s after its goodbye. Nothing of an agent or a page asks meanwhile: a tab
        of another document looks, without naming a page."""
        look = self.context.new_page()
        look.goto(f"{self.root}/robots.txt")
        until(look, """async ([id, headers]) => { const told = await (await fetch('/api/v1/agent/state', { headers })).json();
            return told.grants.find((g) => g.id === id).page === 'closed'; }""", [grant, self.headers], timeout=60.0)
        look.close()

    def seen(self, grant, page=None):
        """The agent's row in the server's answer to a page."""
        at = f"?page={page}&load={page}" if page else ""
        return next(g for g in _http(self.root, "GET", f"/api/v1/agent/state{at}", headers=self.headers)["grants"] if g["id"] == grant)


@pytest.fixture
def world(engine, agents, tmp_path):
    made = World(engine, agents, tmp_path)
    yield made
    made.context.close()


# ---------------------------------------------------------------------------------------------------------------- the prompt and the paste

def test_an_agent_connects_with_the_prompt_and_the_code_it_prints(world):
    page = world.page()
    agent = StandIn(world.prompt(page), world.folder)
    assert agent.address == world.root
    world.paste(page, agent.printed())
    dialog = page.locator(".agents-dialog")
    expect(dialog).to_contain_text(agent.code)
    expect(dialog).to_contain_text("Allow only a code that your own agent printed. Whoever holds the key behind this code becomes the agent.")
    expect(dialog).to_contain_text("The agent will belong to this page.")
    world.allow(page)
    card = page.locator("#agents-panel .agents-card", has_text=WAITING)
    expect(card).to_be_focused()
    expect(page.locator("#agents-paste")).to_have_value("")
    assert agent.collect()["status"] == "allowed"
    came = page.locator("#agents-panel .agents-card", has_text="Does your agent say so?")
    expect(came).to_contain_text("Claude Code")
    expect(came).to_contain_text("connected from AnnZarro\u2019s own computer, encrypted.")
    expect(card).to_have_count(0)
    expect(came).to_be_focused()
    expect(page.locator(ROWS)).to_contain_text("encrypted")
    expect(page.locator(f"{ROWS} .agents-page-line")).to_have_count(0)
    assert page.get_attribute("#btn-agents", "aria-label") == "Agents: 1 message is waiting"
    came.locator("button:text-is('Yes')").click()
    expect(came).to_have_count(0)
    assert agent.tool("describe_dataset", dataset=DATASET).get("isError") is not True
    page.reload()
    world.panel(world.ready(page))
    show_part(page, "Agents")
    expect(page.locator(ROWS)).to_contain_text("Claude Code")
    expect(came).to_have_count(0)


def test_remove_ends_an_agent_that_is_not_the_users(world):
    page = world.page()
    agent = world.connected(page)
    page.click("#agents-panel .agents-card button:text-is('Remove')")
    expect(page.locator("#agents-panel .agents-card")).to_have_count(0)
    assert world.seen(agent.grant)["status"] == "revoked"


def test_a_text_that_is_no_request_code_is_answered_beside_the_field(world):
    page = world.page()
    agent = StandIn(world.prompt(page), world.folder)
    wrong = page.locator("#agents-paste-wrong")
    swapped = agent.code[:-1] + ("A" if agent.code[-1] != "A" else "B")
    for text, told in ((agent.server_key, "That is not a request code."), ("hello", "That is not a request code."), ("", "That is not a request code."),
                       (swapped, "This code was copied wrongly: one of its characters is not right.")):
        world.paste(page, text)
        expect(wrong).to_contain_text(told)
        expect(page.locator("#agents-paste")).to_have_value(text)
    page.fill("#agents-paste", "x")
    expect(wrong).to_be_empty()
    assert page.locator(".agents-dialog").count() == 0


def _pasted(page, text):
    """The user's own paste: the text is cut out of the field and put back with the keys."""
    page.fill("#agents-paste", text)
    page.focus("#agents-paste")
    for key in ("a", "x", "v"):
        page.keyboard.press(f"ControlOrMeta+{key}")
    expect(page.locator("#agents-paste")).to_have_value(text)


@pytest.mark.parametrize("then", ["no key", "Enter at once"])
def test_a_pasted_code_opens_the_question_and_allows_nothing(world, then):
    page = world.page()
    agent = StandIn(world.prompt(page), world.folder)
    posted = []
    page.on("request", lambda r: posted.append(r.url) if r.method == "POST" and r.url.endswith("/requests") else None)
    _pasted(page, agent.printed())
    if then == "Enter at once":
        page.keyboard.press("Enter")
    page.wait_for_selector(".agents-dialog.show", timeout=5000)
    dialog_open(page)
    expect(page.locator(".agents-dialog")).to_contain_text(agent.code)
    assert page.evaluate("() => document.activeElement.textContent") != "Allow"
    page.keyboard.press("Enter")
    page.keyboard.press("Space")
    expect_stays(lambda: page.locator(".agents-dialog.show").count() == 1 and not posted, "neither key may answer the question", page=page, seconds=1)
    page.keyboard.press("Escape")
    page.wait_for_selector(".agents-dialog", state="detached")
    expect_stays(lambda: page.locator(".agents-dialog").count() == 0, "a question the user closed stays closed", page=page, seconds=1)
    expect(page.locator("#agents-paste")).to_have_value(agent.printed())
    page.click(f"{GIVE} button:text-is('Continue\u2026')")
    world.allow(page)
    assert agent.collect()["status"] == "allowed"
    _wait(page, lambda: posted, "the answer that was sent is not seen", timeout=5)
    expect_stays(lambda: len(posted) == 1, "one press sends one answer", page=page, seconds=0.5)


def test_only_a_paste_of_one_whole_code_opens_the_question(world):
    page = world.page()
    prompt = world.prompt(page)
    agent = StandIn(prompt, world.folder)
    other = StandIn(prompt, world.folder, "Another")
    swapped = agent.code[:-1] + ("A" if agent.code[-1] != "A" else "B")
    closed = (lambda: page.locator(".agents-dialog").count() == 0)
    for text in (f"{agent.code} {other.code}", swapped, prompt):
        _pasted(page, text)
        expect_stays(closed, "a text without one right code opens nothing", page=page, seconds=0.5)
    page.fill("#agents-paste", "")
    page.keyboard.insert_text(agent.code)
    expect(page.locator("#agents-paste")).to_have_value(agent.code)
    expect_stays(closed, "a code that was not pasted waits for the button", page=page, seconds=0.5)


def test_a_code_of_another_prompt_waits_and_deny_ends_it(world):
    page = world.page()
    agent = StandIn(world.prompt(page), world.folder)
    agent.invitation = "A" * 16                  # a code made without this user's prompt: no agent ever comes with it
    world.paste(page, agent.code)
    world.allow(page)
    expect(page.locator("#agents-panel")).to_contain_text(WAITING)
    assert agent.collect()["status"] != "allowed"
    expect(page.locator("#agents-panel button:text-is('Pause all agents')")).to_be_enabled()
    page.click("#agents-panel .agents-card button:text-is('Deny')")
    expect(page.locator("#agents-panel .agents-card")).to_have_count(0)


def test_a_denied_code_can_be_pasted_again_after_the_page_said_what_happened(world):
    page = world.page()
    agent = StandIn(world.prompt(page), world.folder)
    for _ in range(2):
        world.paste(page, agent.code)
        world.allow(page)
        if page.locator("#agents-paste-wrong").inner_text():
            world.paste(page, agent.code)
            world.allow(page)
        expect(page.locator("#agents-panel")).to_contain_text(WAITING)
        page.click("#agents-panel .agents-card button:text-is('Deny')")
        expect(page.locator("#agents-panel .agents-card")).to_have_count(0)


def test_a_new_agent_replaces_the_one_the_user_names(world):
    page = world.page()
    old = world.connected(page, "First")
    show_part(page, "For you")
    page.click("#agents-panel .agents-card button:text-is('Yes')")
    new = StandIn(world.prompt(page), world.folder, "Second")
    world.paste(page, new.code)
    page.select_option("#agents-paste-replaces", old.grant)
    world.allow(page)
    expect(page.locator("#agents-panel")).to_contain_text(WAITING)
    assert world.seen(old.grant)["status"] == "allowed", "until the new one comes"
    assert new.collect()["status"] == "allowed"
    show_part(page, "Agents")
    expect(page.locator(ROWS)).to_have_count(1)
    expect(page.locator(ROWS)).to_contain_text("Second")


def test_copy_asks_for_the_prompt_anew(world):
    page = world.page()
    world.prompt(page)
    with page.expect_request(lambda r: r.url.endswith("/api/v1/agent/prompt") and r.method == "POST"):
        page.click(f"{GIVE} button:text-is('Copy')")


# ---------------------------------------------------------------------------------------------------------------- which page (3.3, T15 d)

def test_the_agent_stays_with_the_page_over_reload_back_and_a_second_dataset(world):
    page = world.page()
    agent, mine = world.connected(page), world.page_id(page)
    assert re.fullmatch("[0-9a-f]{16}", mine)
    page.reload()
    world.ready(page)
    assert world.page_id(page) == mine
    page.goto("about:blank")
    page.go_back()
    world.ready(page)
    assert world.page_id(page) == mine
    page.goto(f"{world.root}/")                   # another dataset, or none, in the same tab
    world.panel(world.ready(page))
    assert world.page_id(page) == mine
    show_part(page, "Agents")
    expect(page.locator(ROWS)).to_have_count(1)
    expect(page.locator(f"{ROWS} .agents-page-line")).to_have_count(0)
    assert world.seen(agent.grant, mine)["page"] == "here"


def test_a_second_window_is_another_page_and_move_here_brings_the_agent(world):
    first = world.page()
    agent = world.connected(first)
    second = world.panel(world.page())
    assert world.page_id(second) != world.page_id(first)
    line = second.locator(f"{ROWS} .agents-page-line")
    expect(line).to_contain_text("is in another page of yours.")
    assert second.locator("#agents-panel .agents-card").count() == 0, "who came is told where the code was pasted"
    show_part(second, "Agents")
    line.locator("button:text-is('Move here')").click()
    question = second.locator(".session-card-ask")
    expect(question).to_contain_text("to this page?")
    with second.expect_response(lambda r: "/agent/state" in r.url and r.status == 200):
        agent.tool("describe_dataset", dataset=DATASET)
    expect(question).to_be_visible()                      # an agent at work does not take the question away
    second.click(".session-card-ask button:text-is('Move')")
    expect(line).to_have_count(0)
    assert world.seen(agent.grant, world.page_id(second))["page"] == "here"
    show_part(first, "Agents")
    expect(first.locator(f"{ROWS} .agents-page-line")).to_contain_text("is in another page of yours.", timeout=30000)


def _is_upload(request):
    return request.method == "PUT" and request.url.split("?")[0].endswith("/agent/view")


def _uploads(page):
    """The views this page sends from now on."""
    sent = []
    page.on("request", lambda request: sent.append(request.url) if _is_upload(request) else None)
    return sent


def _see_view(page, agent):
    show_part(page, "Agents")
    with page.expect_response(lambda r: _is_upload(r.request) and r.ok, timeout=30000):
        page.check(f"#agents-view-{agent.grant}")


def _view(agent):
    """The view the agent is given, without its age."""
    told = agent.tool("get_view")["structuredContent"]
    assert told["view"], told
    return {k: v for k, v in told.items() if k != "age_s"}


def _duplicate(page):
    """A tab the browser opens from this one: it starts with a copy of the tab's storage, as a duplicated tab does."""
    with page.expect_popup() as opened:
        page.evaluate("() => { window.open(location.href, '_blank'); }")
    return opened.value


def test_a_duplicated_tab_is_a_new_page_also_after_its_reload(world):
    first = world.page()
    agent, mine = world.connected(first), world.page_id(first)
    second = world.ready(_duplicate(first))
    other = world.page_id(second)
    assert other != mine and world.page_id(first) == mine
    second.reload()
    world.ready(second)
    assert world.page_id(second) == other
    first.reload()
    world.ready(first)
    assert world.page_id(first) == mine
    assert world.seen(agent.grant, mine)["page"] == "here"


#: a tab that can be put to sleep for the question of other tabs: it hears nothing of them
SILENCED = """(() => { const Real = window.BroadcastChannel; window.BroadcastChannel = class extends Real {
    set onmessage(f) { super.onmessage = (event) => { if (!window.__silent) f(event); }; } }; })();"""


@pytest.mark.parametrize("script", [SILENCED, "delete window.BroadcastChannel;"], ids=["the first is silent", "no channel"])
def test_a_copy_of_a_tab_is_a_page_of_its_own_whoever_answers(engine, agents, tmp_path, script):
    """T15 (f)."""
    world = World(engine, agents, tmp_path, script=script)
    try:
        first = world.page()
        agent, mine = world.connected(first), world.page_id(first)
        _see_view(first, agent)
        view = _view(agent)
        first.evaluate("() => { window.__silent = true; }")
        second = _duplicate(first)
        sent = _uploads(second)
        world.panel(world.ready(second))
        other = world.page_id(second)
        assert other != mine and world.page_id(first) == mine
        assert (world.seen(agent.grant, mine)["page"], world.seen(agent.grant, other)["page"]) == ("here", "open")
        show_part(second, "Agents")
        expect(second.locator(f"{ROWS} .agents-page-line")).to_contain_text("is in another page of yours.")
        expect_stays(lambda: not sent and _view(agent) == view, "get_view still gives the first tab's view", page=second, seconds=3.0)
        second.close()
        expect_stays(lambda: world.seen(agent.grant, "f" * 16)["page"] == "open", "a closed copy does not close its original", page=first, seconds=2.0)
    finally:
        world.context.close()


def test_a_copy_made_while_the_first_tab_reloads_is_a_new_page_when_that_tab_answers(world):
    """T15 (f), the gap: the old page has said goodbye and the new one's script has not run, so the copy finds id and mark."""
    first = world.page()
    agent, mine = world.connected(first), world.page_id(first)
    held, gone = [], []

    def hold(route):                             # each tab's own first question, before it looks at its id; WebKit loads a script once for two tabs
        if route.request.frame.page in gone:
            route.continue_()
        else:
            held.append(route)

    def asks(request):
        return request.url.split("?")[0].endswith("/agent/hello")
    world.context.route("**/agent/hello*", hold)
    with first.expect_request(asks):
        first.reload(wait_until="commit")
    with world.context.expect_event("request", asks):
        with first.expect_popup() as opened:
            first.evaluate("() => { window.open(location.href, '_blank'); }")
    second = opened.value
    both = f"() => [sessionStorage.getItem('annzarro-agent-page:{world.instance}'), sessionStorage.getItem('annzarro-agent-page:{world.instance}:left')]"
    assert second.evaluate(both) == [mine, "left"], "the copy looks like a reload"
    assert [r.request.frame.page for r in held] == [first, second], "neither has looked at its id"
    for tab, route in zip((first, second), list(held)):      # the first one is there again before the copy asks
        gone.append(tab)
        route.continue_()
        world.ready(tab)
    assert world.page_id(first) == mine and world.page_id(second) != mine
    assert world.seen(agent.grant, mine)["page"] == "here"


def test_a_tab_whose_storage_comes_back_is_the_same_page_and_one_without_the_mark_is_new(world):
    """T15 (f). Imitated: a reopened tab, by the storage its browser keeps of it; a crash, by a page that is never told that it is left."""
    first = world.page()
    agent, mine = world.connected(first), world.page_id(first)
    first.goto(f"{world.root}/robots.txt")
    kept = first.evaluate("() => JSON.stringify({ ...sessionStorage })")
    first.close()
    again = world.context.new_page()
    again.goto(f"{world.root}/robots.txt")
    again.evaluate("(kept) => { for (const [k, v] of Object.entries(JSON.parse(kept))) sessionStorage.setItem(k, v); }", kept)
    again.goto(f"{world.root}/{OPEN}")
    world.ready(again)
    assert world.page_id(again) == mine and world.seen(agent.grant, mine)["page"] == "here"
    again.add_init_script("window.addEventListener('pagehide', (event) => event.stopImmediatePropagation(), true);")
    again.reload()
    world.ready(again)
    assert world.page_id(again) == mine
    again.reload()
    world.ready(again)
    assert world.page_id(again) != mine


def test_a_page_sends_no_view_for_an_agent_of_another_page(world):
    """T15 (g)."""
    first = world.page()
    agent = world.connected(first)
    tick = f"#agents-view-{agent.grant}"
    _see_view(first, agent)
    second = world.context.new_page()
    sent = _uploads(second)
    second.goto(f"{world.root}/{OPEN}")
    world.panel(world.ready(second))
    line = second.locator(f"{ROWS} .agents-page-line")
    expect(line).to_contain_text("is in another page of yours.")
    expect(second.locator(tick)).to_have_count(0)
    expect_stays(lambda: not sent, "the view of this page is not the agent's to see", page=second, seconds=5.0)
    show_part(second, "Agents")
    line.locator("button:text-is('Move here')").click()
    with second.expect_request(_is_upload, timeout=30000):
        second.click(".session-card-ask button:text-is('Move')")
    expect(second.locator(tick)).to_be_checked()
    expect(first.locator(tick)).to_have_count(0, timeout=30000)


def test_a_lock_in_another_tab_closes_the_open_question(world):
    first, second = world.page(), world.page()
    agent = StandIn(world.prompt(first), world.folder)
    world.paste(first, agent.code)
    dialog_open(first)
    world.panel(second).click("#agents-panel button:text-is('Lock')")
    expect(first.locator(".agents-dialog")).to_have_count(0)
    expect(first.locator("#agents-panel")).to_be_hidden()
    assert agent.collect()["status"] == "invitation_ended", "nothing was allowed, and a lock ends the prompt's invitation"


@pytest.mark.parametrize("where", ["the same tab", "another tab"])
def test_a_page_whose_old_key_is_refused_after_a_new_one_was_stored_goes_on_with_that(world, where):
    """The first tab's question carries the old key and is answered only once the new one is stored: nobody has to unlock a second time."""
    first, waiting, states = world.page(), [], []
    name = f"annzarro-agent-owner:{world.instance}"
    old = next(iter(world.headers.values()))
    first.on("response", lambda r: states.append(r.status) if "/api/v1/agent/state" in r.url else None)
    first.route("**/api/v1/agent/state*", lambda route: route.continue_() if waiting else waiting.append(route))
    with first.expect_request("**/api/v1/agent/state*") as asked:
        first.evaluate("() => document.getElementById('btn-agents').click()")        # the panel asks at once
    assert asked.value.headers["x-annzarro-owner"] == old           # not from ``waiting``: the route's handler may run a moment later
    _http(world.root, "DELETE", "/api/v1/agent/owner", None, world.headers)          # as after a restart: the server knows the old key no more
    world.headers = _owner(world.state)              # after it: a lock ends every key there is
    key = next(iter(world.headers.values()))
    second = first if where == "the same tab" else world.context.new_page()
    if second is not first:
        second.goto(f"{world.root}/", wait_until="commit")
    second.evaluate("([name, key]) => localStorage.setItem(name, key)", [name, key])
    states.clear()
    with first.expect_response(lambda r: "/api/v1/agent/state" in r.url and r.status == 200):
        waiting[0].continue_()
    assert states[0] == 403, "the old key was refused"
    for page in dict.fromkeys([first, second]):
        world.ready(page)
        assert page.evaluate("(name) => localStorage.getItem(name)", name) == key
    expect(first.locator("#agents-panel")).to_be_visible()


def test_a_code_allowed_again_after_its_agent_came_does_not_wait(world):
    first, second = world.page(), world.page()
    agent = StandIn(world.prompt(first), world.folder)
    for page in (first, second):
        world.panel(page)
        world.paste(page, agent.code)
        dialog_open(page)
    world.allow(first)
    expect(first.locator("#agents-panel")).to_contain_text(WAITING)
    assert agent.collect()["status"] == "allowed"
    expect(second.locator(ROWS)).to_have_count(1, timeout=30000)      # the second tab has heard of it, its question is still open
    world.allow(second)
    card = second.locator("#agents-panel .agents-card", has_text="The agent with this code came already")
    expect(card).to_have_count(1)
    expect(second.locator("#agents-panel")).not_to_contain_text(WAITING)
    card.locator("button:text-is('Dismiss')").click()
    expect(card).to_have_count(0)
    assert world.seen(agent.grant)["status"] == "allowed"


def _start(home, port):
    """A server on ``home`` that answers at ``port``."""
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1", ANNZARRO_CONFIG=str(home / "config.yaml"), PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--auth-disabled", "--host", "127.0.0.1", "--port", str(port), "--data-dir", DATA_DIR, "--no-browser"],
                            env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for i in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/config", timeout=1).close()
            return proc
        except OSError:
            try:
                proc.wait(timeout=min(0.5, 0.1 * (i + 1)))      # not answering yet; ending here means it died
                pytest.fail("server exited at start")
            except subprocess.TimeoutExpired:
                pass
    proc.kill()
    pytest.fail("server did not start")


def test_a_restart_of_the_server_keeps_the_page_and_its_agent(engine, tmp_path):
    home, port = tmp_path / "home", _free_port()
    home.mkdir(mode=0o700)
    (home / "config.yaml").write_text("agent:\n  connections: true\n")
    proc, world = _start(home, port), None
    try:
        world = World(engine, (f"http://127.0.0.1:{port}", {"state_dir": str(home)}), tmp_path)
        page = world.page()
        agent, mine = world.connected(page), world.page_id(page)
        proc.terminate()
        proc.wait(20)
        proc = _start(home, port)
        world.headers = _owner(world.state)                  # the unlock ended with the server: the user unlocks the page again
        assert world.seen(agent.grant, "f" * 16)["page"] == "closed", "no page is open until it is heard of"
        page.evaluate("([key, token]) => { localStorage.setItem(key, token); }", [f"annzarro-agent-owner:{world.instance}", next(iter(world.headers.values()))])
        page.reload()
        world.panel(world.ready(page))
        assert world.page_id(page) == mine
        show_part(page, "Agents")
        expect(page.locator(ROWS)).to_have_count(1)
        expect(page.locator(f"{ROWS} .agents-page-line")).to_have_count(0)
        assert world.seen(agent.grant, mine)["page"] == "here"
    finally:
        if world:
            world.context.close()
        proc.terminate()
        proc.wait(20)


def test_a_closed_tab_leaves_its_agent_without_a_page_until_use_here(world):
    first = world.page()
    agent = world.connected(first)
    first.close()
    second = world.panel(world.page())
    line = second.locator(f"{ROWS} .agents-page-line")
    expect(line).to_contain_text("its page is closed.", timeout=60000)      # the goodbye: silence alone takes 90 s
    show_part(second, "Agents")
    line.locator("button:text-is('Use here')").click()
    expect(line).to_have_count(0)
    assert world.seen(agent.grant, world.page_id(second))["page"] == "here"


def test_for_you_says_that_an_agent_belongs_to_another_page_and_brings_it_with_what_waits(world):
    first = world.page()
    agent = world.connected(first)
    second = world.panel(world.page())
    line, waiting = second.locator("#agents-pane-you .agents-elsewhere"), second.locator("#agents-pane-you")
    expect(line).to_contain_text("belongs to another page of yours. What it proposes waits there.")
    expect(waiting).not_to_contain_text("Nothing is waiting.")
    agent.tool("render", dataset=DATASET, set={"view": view_of({P1: plot(P1)})}, reason="to look")
    drawn = first.locator("#agents-pane-you .agents-card button:text-is('Draw')")
    expect(drawn).to_have_count(1, timeout=30000)
    assert "waiting" not in second.get_attribute("#btn-agents", "aria-label"), "the button counts what waits in its own page"
    line.locator("button:text-is('Move here')").click()
    second.click("#agents-pane-you .session-card-ask button:text-is('Cancel')")
    assert world.seen(agent.grant, world.page_id(second))["page"] == "open", "no press but Move brings it"      # not asked as the first page: that would keep it open
    first.close()
    expect(line).to_contain_text("belongs to a page that was closed. What it proposes waits there.", timeout=60000)
    line.locator("button:text-is('Use here')").click()
    expect(line).to_have_count(0)
    expect(waiting.locator(".agents-card button:text-is('Draw')")).to_have_count(1)
    assert world.seen(agent.grant, world.page_id(second))["page"] == "here"


def test_a_request_ends_when_its_page_is_closed_and_the_next_page_says_so_once(world):
    first = world.page()
    other = world.connected(first, "Other")
    agent = StandIn(world.prompt(first), world.folder)
    world.paste(first, agent.code)
    world.allow(first)
    expect(first.locator("#agents-panel")).to_contain_text(WAITING)
    first.close()
    world.until_closed(other.grant)
    assert agent.collect()["status"] not in ("waiting", "allowed")
    second = world.panel(world.page())
    card = second.locator("#agents-panel .agents-card", has_text="The page this code was pasted into was closed, and the request ended. Paste the code once more.")
    expect(card).to_have_count(1)
    card.locator("button:text-is('Dismiss')").click()
    expect(card).to_have_count(0)
    second.reload()
    world.panel(world.ready(second))
    show_part(second, "Agents")
    expect(second.locator(GIVE)).to_be_visible()
    expect(card).to_have_count(0)

