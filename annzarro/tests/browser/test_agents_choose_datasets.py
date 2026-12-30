"""``Choose datasets…`` in the row of an agent and in the two dialogs that allow one, against the real routes: a server with agents on and
without sign-in. Also what the Agents panel says of Values and of the lock.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import shutil
from urllib.parse import parse_qs, urlsplit

import pytest

from annzarro.server.agent import owner
from annzarro.tests.browser.agent_standin import StandIn, takes_page
from annzarro.tests.browser.agents_parts import show_part
from annzarro.tests.browser.test_agents_levels import World, _wait, browser, owner_server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_agents_lost_stop import _finger
from annzarro.tests.browser.test_agents_proposals import P1, _store
from annzarro.tests.browser.test_what_will_change import plot, view_of
from annzarro.tests.browser.waits import card_stood, dialog_open, expect_stays
from annzarro.tests.ui_helpers import BROWSER, browser_row

GIVE = "#dsb-several-give"
#: the open dataset, the view as the page would save it, and the step of the view's history. Not the address: the page writes it a while after it opened
STATE = """async () => { const { SessionManager } = await import(new URL('static/js/session-manager.js', document.baseURI).href);
    const d = window.annzarro.getDataset(); return [d.status, d.path, JSON.stringify(SessionManager.captureView()), (history.state && history.state.azIdx) || 0]; }"""


@pytest.fixture
def world(owner_server, browser, request, tmp_path):  # noqa: F811
    w = World(owner_server, browser, f"Agent {request.node.name[-20:]}".translate(str.maketrans("_[]", "   ")).strip(), tmp_path)
    for waits in [g for g in w.state()["grants"] if g["status"] == "pending"]:          # of an earlier test
        w.user("POST", f"/api/v1/agent/grants/{waits['id']}/deny", {})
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
    agents(page)
    before = page.evaluate(STATE)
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
    # the keyboard is back in the panel once the server has said how the agent stands now (controller.js chooseFor)
    page.wait_for_function("() => document.getElementById('agents-panel').contains(document.activeElement)", timeout=30000)


def test_cancel_gives_nothing(world):
    page = world.page()
    agents(page)
    before = page.evaluate(STATE)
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


def _answer(route):
    """The server's answer, and whether it is news. Playwright cannot give WebKit a 304: there the same state comes in full,
    and its page may paint it once more."""
    answer, known = route.fetch(), route.request.headers.get("if-none-match")
    if answer.status == 304 and route.request.frame.page.context.browser.browser_type.name == "webkit":
        answer = route.fetch(headers={k: v for k, v in route.request.headers.items() if k != "if-none-match"})
        assert answer.status == 200, answer.status
        return answer, answer.headers.get("etag") != known
    return answer, answer.status == 200


class Meanwhile:
    """One tick in the dialog, and the first press refused because the agent has changed since. The refusal, and each state that has changed, reaches
    the page when the test lets it."""

    def __init__(self, world):
        self.world, self.page, self.held, self.refusal, self.presses, self.hold = world, world.page(), [], None, [], True
        agents(self.page)
        choosing(self.page, ROW_BUTTON)
        tick(self.page, world.b)
        with self.page.expect_request(lambda r: "/agent/state" in r.url and "load=" in r.url) as asked:
            pass
        self.load = parse_qs(urlsplit(asked.value.url).query)["load"][0]
        self.page.route("**/agent/state*", self._state)
        self.page.route("**/scope*", self._press)

    def _state(self, route):
        answer, new = _answer(route)
        if self.hold and new:
            self.held.append((route, answer))
        else:
            route.fulfill(response=answer)

    def _press(self, route):
        self.presses.append(route)
        if len(self.presses) == 1:
            self.refusal = route.fetch()
        else:
            route.fallback()

    def _user(self, what, body):
        self.world.user("POST", f"/api/v1/agent/grants/{self.world.gid}/{what}", body)

    def turned(self):
        """Pause and Resume, by the user elsewhere."""
        self._user("pause", {})
        self._user("resume", {"version": self.world.grant()["version"]})

    def changed(self):
        """A level at which images are drawn without asking: another version, and other words in the dialog."""
        self._user("level", {"level": "add", "page": self.load, "images": True, "version": self.world.grant()["version"]})

    def until(self, there):
        _wait(self.page, there, "what this test waits for came")

    def press(self):
        self.page.click(GIVE)
        self.until(lambda: self.refusal)
        assert self.refusal.status == 409 and self.refusal.json()["error"] == "state_moved"

    def show(self, **other):
        """The page shows the state that is held."""
        route, answer = self.held.pop(0)
        with self.page.expect_response(lambda r: "/agent/state" in r.url and r.status == 200):
            route.fulfill(response=answer, json={**answer.json(), **other})

    def show_newest(self):
        now = self.world.grant()["version"]
        version = None
        while version != now:
            self.until(lambda: self.held)
            version = next(g for g in self.held[0][1].json()["grants"] if g["id"] == self.world.gid)["version"]
            self.show()

    def refuse(self):
        """The refusal reaches the page, and after it whatever state it asks for."""
        self.hold = False
        self.presses[0].fulfill(response=self.refusal)
        while self.held:
            self.show()


@pytest.mark.parametrize("shown", ["an older state", "a newer state"])
def test_the_press_after_a_refusal_counts_whatever_state_was_shown_meanwhile(world, shown):
    """The next press is made on the newest state, and the dialog says what holds there. Nothing is given before it."""
    late = Meanwhile(world)
    page = late.page
    page.locator("#dataset-browser-banner", has_text="Images ask each time.").wait_for()
    late.turned()
    if shown == "an older state":
        late.until(lambda: late.held)
        late.changed()
        late.press()
        late.show()
    else:
        late.press()
        late.changed()
        late.show_newest()
    late.refuse()
    page.wait_for_function("() => document.querySelector('.dsb-several-said').textContent")
    assert "Something changed before this choice arrived" in page.inner_text(".dsb-several-said")
    page.locator("#dataset-browser-banner", has_text="Images are drawn without asking while the tab that allows it is open.").wait_for()
    assert world.grant()["datasets"] == [world.a]
    page.click(GIVE)
    closed(page)
    assert world.grant()["datasets"] == [world.a, world.b] and len(late.presses) == 2


def test_a_refusal_is_said_also_where_the_state_does_not_come(world):
    """The button waits with the question. The next press gives nothing on the old state either; the one after the state has come does."""
    late = Meanwhile(world)
    page = late.page
    late.turned()
    late.until(lambda: late.held)
    late.changed()
    late.press()
    late.show()
    late.presses[0].fulfill(response=late.refusal)
    late.until(lambda: late.held)
    assert page.locator(GIVE).is_disabled() and page.inner_text(".dsb-several-said") == ""
    page.wait_for_function("() => document.querySelector('.dsb-several-said').textContent", timeout=15000)
    assert late.held, "the state has not come"
    with page.expect_response(lambda r: "/scope" in r.url) as second:
        page.click(GIVE)
    assert second.value.status == 409 and world.grant()["datasets"] == [world.a]
    late.hold = False
    while late.held:
        late.show()
    page.locator("#dataset-browser-banner", has_text="Images are drawn without asking while the tab that allows it is open.").wait_for()
    page.wait_for_function("() => document.querySelector('.dsb-several-said').textContent")
    page.click(GIVE)
    closed(page)
    assert world.grant()["datasets"] == [world.a, world.b] and len(late.presses) == 3


@pytest.mark.parametrize("who", ["locked", "another user"])
def test_no_second_press_goes_out_once_the_page_shows_another_users_agents_or_none(world, who):
    late = Meanwhile(world)
    late.turned()
    late.press()
    if who == "locked":
        late.page.evaluate("() => [...document.querySelectorAll('.agents-panel-head button')].find((b) => b.textContent === 'Lock').click()")
    else:
        late.until(lambda: late.held)
        late.show(visitor=True, grants=[])
    closed(late.page)
    late.refuse()
    expect_stays(lambda: not late.page.locator(BROWSER).is_visible(), "the dialog does not come back", page=late.page, seconds=1.5)
    world.headers = {owner.HEADER: owner.issue_token({"state_dir": world.state_dir})}          # Lock ends the one the test had
    assert len(late.presses) == 1 and world.grant()["datasets"] == [world.a]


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


#: a button's place, and how far the question is scrolled
PLACE = "() => { const b = [...document.querySelectorAll('.agents-dialog .modal-footer button')].at(-1).getBoundingClientRect(); return [b.x, b.y, b.width, b.height, document.querySelector('.agents-dialog').scrollTop]; }"


@pytest.mark.parametrize("way", ["here", "pasted"])
@pytest.mark.parametrize("size", [(1440, 900), (390, 844), (320, 640)], ids=str)
def test_the_question_says_first_that_every_picture_asks_and_the_tick_moves_nothing(world, size, way, tmp_path):
    page = world.page()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    if way == "here":
        waiting(world, page, tmp_path)
    else:
        agents(page)
        connect = world.user("POST", "/api/v1/agent/prompt", {})["connect"]
        agent = StandIn(f"`annzarro agent connect {world.root} {connect} --name <a short name for yourself>`", tmp_path, "Pasted agent")
        page.fill("#agents-paste", agent.printed())
        page.press("#agents-paste", "Enter")
        dialog_open(page)
    said = page.inner_text(".agents-dialog")
    asks = page.locator(".agents-dialog", has_text="It asks you before every picture and every change.").locator("p", has_text="It asks you before")
    box = asks.bounding_box()
    assert box["y"] >= 0 and box["y"] + box["height"] <= size[1], "in sight as the question opens"
    assert said.index("It asks you before") < said.index("Datasets it may read") and "Every dataset I can open" not in said
    off, on = "Off: this agent does not see your view.", "On: this page sends your view"
    assert off in said and on not in said
    page.locator("#agents-allow-view").scroll_into_view_if_needed()
    before = page.evaluate(PLACE)
    page.click("#agents-allow-view")
    now = page.inner_text(".agents-dialog")
    assert on in now and off not in now and page.evaluate(PLACE) == before, "the button stays where it was"
    page.click("#agents-allow-view")
    assert off in page.inner_text(".agents-dialog") and page.evaluate(PLACE) == before


def test_the_whole_question_is_answered_with_the_keys_in_a_small_window(world, tmp_path):
    page = world.page()
    page.set_viewport_size({"width": 320, "height": 640})
    agent = waiting(world, page, tmp_path)

    def on_to(what):
        for _ in range(12):
            page.keyboard.press("Tab")
            if page.evaluate(f"() => document.activeElement.matches({json.dumps(what)})"):
                return
        raise AssertionError(f"the keys do not reach {what}")
    on_to("#agents-allow-ds-0")
    on_to("#agents-allow-view")
    page.keyboard.press("Space")
    on_to(".modal-footer .btn-primary")
    assert page.evaluate("() => { const b = document.activeElement.getBoundingClientRect(); return b.top >= 0 && b.bottom <= innerHeight; }"), "the button is in sight"
    page.keyboard.press("Enter")
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_selector(f".agents-row[data-grant='{agent.grant}']", state="attached")
    grant = granted(world, agent.grant)
    assert grant["status"] == "allowed" and grant["see_view"] is True and grant["datasets"] == [world.a]


def granted(world, gid):
    return next(g for g in world.state()["grants"] if g["id"] == gid)


def test_allow_comes_back_with_the_chosen_ones_and_what_was_set_before(world, made, tmp_path):
    same = made(os.path.join("deep", "b.zarr"))
    page = world.page()
    agent = waiting(world, page, tmp_path)
    question = page.inner_text(".agents-came")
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
    assert page.inner_text(".agents-came") == question and "Waiting agent" in page.inner_text(".agents-dialog")
    assert page.is_checked("#agents-allow-view") and not page.is_checked("#agents-allow-ds-0")
    labels = page.locator(".agents-dialog label[for^=agents-allow-ds-]").all_inner_texts()
    assert labels[1:] == [world.b, same], "two of one name show their paths"
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_selector(f".agents-row[data-grant='{agent.grant}']", state="attached")
    grant = granted(world, agent.grant)
    assert (grant["status"], grant["datasets"], grant["see_view"]) == ("allowed", [world.b, same], True)
    assert grant["scopes"] == {path: {"images": "ask", "values": False} for path in (world.b, same)}


#: whether `word` in the text of each element is seen: on the screen, not cut off and under nothing
SEEN = """([selector, words]) => [...document.querySelectorAll(selector)].map((el) => words.filter((word) => {
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let node = walk.nextNode(); node; node = walk.nextNode()) {
        const at = node.data.indexOf(word);
        if (at < 0) continue;
        const range = document.createRange(); range.setStart(node, at); range.setEnd(node, at + word.length);
        el.scrollIntoView({ block: 'center' });
        return [...range.getClientRects()].every((r) => { const hit = document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2);
            return r.left >= 0 && r.right <= innerWidth && !!hit && (el.contains(hit) || hit.contains(el)); });
    }
    return false; }))"""


def test_two_datasets_of_one_name_are_told_apart_on_a_narrow_screen(world, made, tmp_path):
    """What differs in their paths is read in the browser of datasets, in the question at Allow and in the agent's row, however long the rest is."""
    long = "a_folder_with_a_name_that_fills_the_line"
    north, south = (made(os.path.join(long, side, long, "x.zarr")) for side in ("north", "south"))
    page = world.page()
    page.set_viewport_size({"width": 390, "height": 844})
    agent = waiting(world, page, tmp_path)
    page.uncheck("#agents-allow-ds-0")
    page.click(IN_DIALOG)
    page.wait_for_selector(f"{BROWSER}.show #dsb-table tbody tr")          # at the top folder; a narrow window hides the list of places
    page.fill("#dsb-search", "x.zarr")
    for path in (north, south):
        browser_row(page, path).wait_for()
    assert page.evaluate(SEEN, [f"{BROWSER} tr[data-path$='/x.zarr']", ["north", "south"]]) == [["north"], ["south"]]
    for path in (north, south):
        browser_row(page, path).locator(".dsb-name").click()
    page.click(GIVE)
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    assert page.evaluate(SEEN, [".agents-dialog label[for^=agents-allow-ds-]", ["north", "south"]])[1:] == [["north"], ["south"]]
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog", state="detached")
    show_part(page, "Agents")
    row = f".agents-row[data-grant='{agent.grant}'] .agents-scope-name"
    page.wait_for_function("(sel) => document.querySelectorAll(sel).length === 2", arg=row)
    assert page.evaluate(SEEN, [row, ["north", "south"]]) == [["north"], ["south"]]


def test_rows_have_their_names_while_the_next_state_is_on_its_way(world, made, tmp_path):
    """Two datasets of one name, given by Allow and one after the other: no row reads as the other one, however late the next state comes."""
    north, south, east = (made(os.path.join(side, "lab", "x.zarr")) for side in ("north", "south", "east"))
    page = world.page()
    agent = waiting(world, page, tmp_path)
    page.uncheck("#agents-allow-ds-0")
    choosing(page, IN_DIALOG)
    page.fill("#dsb-search", "x.zarr")
    for path in (north, south):
        browser_row(page, path).locator(".dsb-name").click()
    page.click(GIVE)
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    held = []
    holding = []            # not empty: the state is held back

    def state(route):
        if holding:
            held.append(route)
        else:
            route.continue_()

    def names_after(press, count):
        """The rows' names after a press, once there are `count` of them and the page has asked for the state, which is held back."""
        holding.append(True)
        with page.expect_request(lambda request: "/api/v1/agent/state" in request.url):
            page.click(press)
        page.wait_for_function("([sel, n]) => document.querySelectorAll(sel).length === n", arg=[row, count], timeout=30000)
        names = page.locator(row).all_text_contents()
        assert held, "no state came through"
        holding.clear()
        while held:
            held.pop().continue_()
        return names

    row = f".agents-row[data-grant='{agent.grant}'] .agents-scope-name"
    page.route("**/api/v1/agent/state*", state)
    names = names_after(ALLOW, 2)
    assert "north" in names[0] and "south" in names[1], names
    agents(page)
    choosing(page, f".agents-row[data-grant='{agent.grant}'] button:has-text('Choose datasets')")
    page.fill("#dsb-search", "x.zarr")
    browser_row(page, east).locator(".dsb-name").click()
    names = names_after(GIVE, 3)
    assert [side for side, name in zip(("north", "south", "east"), names) if side in name] == ["north", "south", "east"], names


@pytest.mark.parametrize("way", ["Cancel", "Escape", "the close button"])
def test_leaving_the_browser_comes_back_to_the_question_unchanged(world, tmp_path, way):
    page = world.page()
    agent = waiting(world, page, tmp_path)
    page.check("#agents-allow-view")
    question = page.inner_text(".agents-dialog")
    choosing(page, IN_DIALOG)
    tick(page, world.b)
    if way == "Escape":
        page.keyboard.press("Escape")
    else:
        page.click("#dsb-several-cancel" if way == "Cancel" else f"{BROWSER} .btn-close")
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    assert page.inner_text(".agents-dialog") == question and page.is_checked("#agents-allow-ds-0") and page.is_checked("#agents-allow-view")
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


GONE = "This request no longer waits: it ended, or you answered it in another page. Nothing was allowed here."


@pytest.mark.parametrize("answer", ["deny", "allow"])
def test_a_request_answered_elsewhere_is_not_asked_about_again(world, tmp_path, answer):
    """Also not where another one of the same name waits: that one has its own card and its own question."""
    page = world.page()
    agent = waiting(world, page, tmp_path)
    choosing(page, IN_DIALOG)
    tick(page, world.b)
    body = {"version": granted(world, agent.grant)["version"], **({"datasets": [world.a]} if answer == "allow" else {})}
    world.user("POST", f"/api/v1/agent/grants/{agent.grant}/{answer}", body)
    newer = StandIn.here(world.state_dir, tmp_path, "Waiting agent")
    page.click(GIVE)
    closed(page)
    page.locator("#agents-panel .dialog-note", has_text=GONE).wait_for()      # at the end of its section, or, where that is out of sight, at the panel's lower end
    assert page.locator(".agents-dialog").count() == 0
    assert granted(world, newer.grant)["status"] == "pending" and granted(world, newer.grant)["datasets"] == []
    if answer == "allow":
        assert granted(world, agent.grant)["datasets"] == [world.a], "the other page's answer stands"


def test_a_request_denied_while_the_question_stands_gets_a_sentence_at_allow(world, tmp_path):
    page = world.page()
    agent = waiting(world, page, tmp_path)
    world.user("POST", f"/api/v1/agent/grants/{agent.grant}/deny", {})
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_function("() => /Something changed before|no longer possible/.test(document.getElementById('agents-panel').textContent)")
    assert all(g["status"] != "allowed" for g in world.state()["grants"] if g["id"] == agent.grant)


@pytest.mark.parametrize("answer", ["Draw", "Decline"])
def test_an_agent_allowed_by_all_it_is_known_by_is_not_asked_about_again(world, tmp_path, answer):
    """It has one line with Remove, also after a reload, until the user has answered a request of it."""
    page = world.page()
    agent = waiting(world, page, tmp_path)
    page.click(ALLOW)
    closed(page)
    line = page.locator(f".agents-card[data-grant='{agent.grant}']", has_text="may use this page, as you allowed it.")
    line.wait_for()
    assert agent.collect()["status"] == "allowed" and not agent.tool("describe_dataset", dataset=world.a)["isError"]
    page.reload()
    page.wait_for_selector("#btn-agents:not([hidden])", timeout=60000)
    page.evaluate("() => { if (document.getElementById('agents-panel')?.hidden !== false) document.getElementById('btn-agents').click(); }")
    show_part(page, "For you")
    line.wait_for()
    assert line.locator("button").all_inner_texts() == ["Remove"], "nothing to answer"
    asked = agent.tool("render", dataset=world.a, set={"view": view_of({P1: plot(P1)})}, reason="to look")
    assert not asked["isError"], asked
    press = page.locator(".agents-card button", has_text=answer).first
    press.wait_for()
    card_stood(page)
    press.click()
    line.wait_for(state="detached")
    assert granted(world, agent.grant)["connected"] is None


#: when the question came, and when a press began, by the page's own clock
PRESSES = """() => { window.__asked = null; window.__press = null; addEventListener('pointerdown', () => { window.__press = performance.now(); }, true);
    new MutationObserver(() => { window.__asked = document.querySelector('.agents-dialog') ? window.__asked ?? performance.now() : null; }).observe(document.body, { childList: true }); }"""


#: the question is there, whether it faded in or not
THERE = """() => { const el = document.querySelector('.agents-dialog.show'), modal = el && window.bootstrap.Modal.getInstance(el);
    return !!modal && modal._isShown && !modal._isTransitioning; }"""


@pytest.mark.parametrize("motion, held, press", [("reduce", 0, "mouse"), ("no-preference", 0, "mouse"), ("reduce", 700, "mouse"), ("reduce", 0, "finger")],
                         ids=["nothing fades", "after the fade", "held until it takes an answer", "finger"])
def test_the_hand_that_opened_the_question_does_not_answer_it(world, tmp_path, motion, held, press):
    """In a window of this width "Allow" comes to lie under "Review", at the height where enough other cards stand above it: a second press there gives nothing."""
    page = world.page()
    page.set_viewport_size({"width": 1100, "height": 800})
    page.emulate_media(reduced_motion=motion)
    page.evaluate(PRESSES)

    def down():
        if press == "finger":
            _finger(page, "touchStart", x, y)
        else:
            page.mouse.move(x, y)
            page.mouse.down()

    def up():
        if press == "finger":
            _finger(page, "touchEnd")
        else:
            page.mouse.up()
    middle = "(b) => { const r = b.getBoundingClientRect(); return [r.left, r.right, (r.top + r.bottom) / 2]; }"
    for turn in range(5):
        (tmp_path / str(turn)).mkdir()
        agent = StandIn.here(world.state_dir, tmp_path / str(turn), "Waiting agent")
        page.evaluate("() => { if (document.getElementById('agents-panel')?.hidden !== false) document.getElementById('btn-agents').click(); }")
        show_part(page, "For you")
        review = page.locator(f".agents-card[data-grant='{agent.grant}'] button", has_text="Review")
        review.wait_for()
        card_stood(page)
        review.click()
        dialog_open(page)
        left, right, y = page.locator(ALLOW).evaluate(middle)
        page.keyboard.press("Escape")
        page.wait_for_selector(".agents-dialog", state="detached")
        at = review.evaluate(middle)
        x = (max(left, at[0]) + min(right, at[1])) / 2
        assert min(right, at[1]) - max(left, at[0]) > 8, f"one lies under the other: {at} {left} {right}"
        page.add_style_tag(content=f".agents-card[data-grant='{agent.grant}'] {{ position: relative; top: {y - at[2]}px; }}")      # also of a card that is drawn anew
        card_stood(page)
        down()
        up()
        page.wait_for_function(THERE)
        down()
        if held:
            page.wait_for_function("(ms) => performance.now() - window.__press > ms", arg=held)
        up()
        asked, pressed = page.evaluate("() => [window.__asked, window.__press]")
        if asked is None or pressed - asked < 550:
            break
        world.user("POST", f"/api/v1/agent/grants/{agent.grant}/revoke", {})          # the machine was slow, and the press came late
        page.keyboard.press("Escape")
        page.wait_for_selector(".agents-dialog", state="detached")
    else:
        pytest.fail("no second press came in time in five turns")
    expect_stays(lambda: granted(world, agent.grant)["status"] == "pending", "the press that came too soon gives nothing", page=page, seconds=1)
    dialog_open(page)
    page.mouse.click(x, y)
    _wait(page, lambda: granted(world, agent.grant)["status"] == "allowed", "the next press counts")


def test_allow_counts_for_the_question_that_was_shown(world, tmp_path):
    """The card shows the request as it is now, and is answered by itself."""
    page = world.page()
    agent = waiting(world, page, tmp_path)
    assert StandIn.here(world.state_dir, tmp_path, "Another agent", key=agent.key).grant == agent.grant
    card = page.locator(f".agents-card[data-grant='{agent.grant}']")
    page.wait_for_function("(id) => document.querySelector(`.agents-card[data-grant='${id}']`).textContent.includes('Another agent')", arg=agent.grant, timeout=30000)
    assert "Waiting agent" in page.inner_text(".agents-dialog")
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_function("() => document.getElementById('agents-panel').textContent.includes('Something changed before this choice arrived')")
    assert granted(world, agent.grant)["status"] == "pending"
    card_stood(page)
    card.locator("button", has_text="Review").click()
    dialog_open(page)
    assert "Another agent" in page.inner_text(".agents-dialog")
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_selector(f".agents-row[data-grant='{agent.grant}']", state="attached")
    assert granted(world, agent.grant)["status"] == "allowed"


OTHERWISE = "This agent now asks under another name, way or address. Look at it before you allow it."


@pytest.mark.parametrize("name", ["Another agent", "Waiting agent"])
def test_a_question_that_opens_again_says_what_is_new_in_it(world, tmp_path, name):
    """Nothing is said where it is as it was."""
    page = world.page()
    agent = waiting(world, page, tmp_path)
    choosing(page, IN_DIALOG)
    StandIn.here(world.state_dir, tmp_path, name, key=agent.key)
    tick(page, world.b)
    page.click(GIVE)
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    assert name in page.inner_text(".agents-dialog")
    assert (OTHERWISE in page.inner_text(".agents-dialog")) == (name != "Waiting agent")


def test_while_the_user_chooses_the_request_still_counts_and_no_second_question_opens(world, tmp_path):
    page = world.page()
    first = waiting(world, page, tmp_path)
    count = "() => Number(/\\d+/.exec(document.getElementById('agents-tab-you').textContent)[0])"
    waits = page.evaluate(count)          # the fixture's agent, which has just come, counts too
    choosing(page, IN_DIALOG)
    assert page.evaluate(count) == waits and page.locator(f".agents-card[data-grant='{first.grant}']").count() == 1
    second = StandIn.here(world.state_dir, tmp_path, "Second agent")
    page.wait_for_function(f"(n) => ({count})() === n", arg=waits + 1, timeout=30000)
    card_stood(page)      # else the press would be refused for that, and this would show nothing
    page.evaluate("(id) => [...document.querySelectorAll(`.agents-card[data-grant='${id}'] button`)].find((b) => b.textContent.startsWith('Review')).click()", second.grant)
    expect_stays(lambda: page.locator(".agents-dialog").count() == 0 and page.is_visible(BROWSER), "a second question never comes", page=page)
    page.click("#dsb-several-cancel")
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    assert "Waiting agent" in page.inner_text(".agents-dialog") and "Second agent" not in page.inner_text(".agents-dialog")


def test_a_lock_while_the_user_chooses_ends_the_question_too(world, tmp_path):
    page = world.page()
    agent = waiting(world, page, tmp_path)
    choosing(page, IN_DIALOG)
    page.evaluate("() => [...document.querySelectorAll('.agents-panel-head button')].find((b) => b.textContent === 'Lock').click()")
    closed(page)
    page.wait_for_selector("#btn-agents[data-state='locked']")
    expect_stays(lambda: page.locator(".agents-dialog").count() == 0, "a question that must not come back", page=page, seconds=1.0)
    world.headers = {owner.HEADER: owner.issue_token({"state_dir": world.state_dir})}
    assert granted(world, agent.grant)["status"] == "pending"


def test_a_code_is_not_used_up_by_a_refused_try_and_an_agent_that_left_is_not_replaced(world, made, tmp_path):
    gone = made("gone.zarr")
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
    tick(page, gone)
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/revoke", {})
    page.click(GIVE)
    closed(page)
    page.wait_for_selector(".agents-dialog.show:has-text('The agent this one was to replace is not connected any more.')")
    dialog_open(page)
    shutil.rmtree(gone)
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog.show:has-text('gone.zarr cannot be opened')")
    dialog_open(page)
    assert agent.collect()["status"] != "allowed", "nothing is allowed yet"
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_function("() => document.querySelector('#agents-pane-you').textContent.includes('Waiting for the agent with this code')")
    assert agent.collect()["status"] == "allowed" and granted(world, agent.grant)["datasets"] == [world.a]


def test_the_question_waits_for_a_look_that_is_already_out_when_the_browser_closes(world, tmp_path):
    """The answer that is on its way then is older than what the user has to be told."""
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
    holding, held = [True], []

    def state(route):
        if holding:
            holding.clear()
            held.append((route, _answer(route)[0]))       # answered now, and on its way until the test lets it go
        else:
            route.continue_()
    page.route("**/api/v1/agent/state*", state)
    with page.expect_request(lambda request: "/api/v1/agent/state" in request.url, timeout=30000):
        pass
    while not held:
        page.evaluate("1")            # the handler runs while Playwright waits
    world.user("POST", f"/api/v1/agent/grants/{world.gid}/revoke", {})
    page.click(GIVE)
    closed(page)
    expect_stays(lambda: not page.query_selector(".agents-dialog"), "the question must not come back before the answer that is held here", page=page)
    route, answer = held.pop()
    route.fulfill(response=answer)
    page.wait_for_selector(".agents-dialog.show:has-text('The agent this one was to replace is not connected any more.')")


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


def test_an_agent_is_connected_without_an_open_dataset(world, tmp_path):
    """The panel says how, stops nobody, and still nothing is open afterwards."""
    ctx = world.browser.new_context(viewport={"width": 1500, "height": 1000})
    world.contexts.append(ctx)
    ctx.add_init_script(f"localStorage.setItem({json.dumps(world.key)}, {json.dumps(world.headers[owner.HEADER])});")
    takes_page(ctx, world.instance, world.page_id)
    page = ctx.new_page()
    page.goto(world.root + "/")
    page.wait_for_selector("#btn-agents:not([hidden])", timeout=60000)
    agents(page)
    status = "() => window.annzarro.getDataset().status"
    before = page.evaluate(status)
    assert before != "open"
    assert "or press Choose datasets… when you allow the agent" in page.inner_text(".agents-give")
    connect = world.user("POST", "/api/v1/agent/prompt", {})["connect"]
    agent = StandIn(f"`annzarro agent connect {world.root} {connect} --name <a short name for yourself>`", tmp_path, "Pasted agent")
    page.fill("#agents-paste", agent.printed())
    page.click("#agents-panel button:has-text('Continue')")
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    assert page.is_disabled(ALLOW), "no dataset is named yet"
    choosing(page, IN_DIALOG)
    tick(page, world.b)
    page.click(GIVE)
    closed(page)
    page.wait_for_selector(".agents-dialog.show")
    dialog_open(page)
    page.click(ALLOW)
    page.wait_for_selector(".agents-dialog", state="detached")
    page.wait_for_function("() => document.querySelector('#agents-pane-you').textContent.includes('Waiting for the agent with this code')")
    assert agent.collect()["status"] == "allowed" and granted(world, agent.grant)["datasets"] == [world.b]
    assert not agent.tool("describe_dataset", dataset=world.b)["isError"] and page.evaluate(status) == before


def test_the_panel_says_why_there_is_a_lock_and_offers_values_here(world):
    page = world.page()
    agents(page)
    warning = page.locator("#agents-owner-warning")
    assert "Pages are locked" not in warning.inner_text(), "folded: what waits needs the room"
    warning.locator("summary").click()
    assert "Pages are locked only because this AnnZarro has no sign-in." in warning.inner_text() and "agent.owner_max_age_h" in warning.inner_text()
    assert not page.is_visible(".agents-why-locks"), "said once"
    assert page.locator(".agents-row [id$=-values]").count() == 1 and page.locator(".agents-values-off").count() == 0
