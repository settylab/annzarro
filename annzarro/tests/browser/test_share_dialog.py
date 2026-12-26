"""Share link in a real browser: the dialog of who may make links that need no account, and the page of the guest who opens one."""
import json
import pathlib
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_levels import P1, World, _agent_name, browser, login_server  # noqa: E402,F401
from annzarro.tests.browser.test_what_will_change import link, plot  # noqa: E402

DIALOG = ".share-dialog.show"
DRAWN = "() => /\\d/.test(document.getElementById('cell-count').textContent)"
expect = playwright.expect


@pytest.fixture
def world(login_server, browser, request, tmp_path):  # noqa: F811
    w = World(login_server, browser, _agent_name(request), tmp_path)
    yield w
    w.close()


def _owner(world, size=(1440, 900), prepare=lambda page: None):
    page = world._signed_in().new_page()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    prepare(page)
    page.goto(link(world.root, "a.zarr", {P1: plot(P1)}))
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    page.wait_for_function(DRAWN, timeout=60000)
    page.evaluate("() => { window.copied = []; navigator.clipboard.writeText = async (t) => { window.copied.push(t); }; }")
    return page


def _open(page):
    page.click("#btn-share-link")
    page.wait_for_selector(DIALOG)


def _make(page, name="Jane"):
    page.check("input[value=anyone]")
    page.fill("#share-for", name)
    with page.expect_response(lambda r: "/share/links" in r.url and r.request.method == "POST") as made:
        page.click("text=Make link")
    assert made.value.status == 200
    return made.value.json()["id"], page.input_value(".share-made input")


def test_enter_copies_todays_link_and_escape_closes(world):
    page = _owner(world)
    _open(page)
    expect(page.locator(f"{DIALOG} >> text=Copy link")).to_be_focused()
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.copied.length === 1")
    assert page.evaluate("() => window.copied[0]").startswith(f"{world.root}/?dataset_path=a.zarr#view=")
    expect(page.locator(".share-dialog")).to_have_count(0)
    _open(page)
    expect(page.locator(f"{DIALOG} >> text=Copy link")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator(".share-dialog")).to_have_count(0)


def test_who_may_not_share_without_an_account_has_todays_button(world):
    def less(page):
        def me(route):
            reply = route.fetch()
            route.fulfill(response=reply, json={**reply.json(), "may_share": False})
        page.route("**/api/v1/auth/me", me)
    page = _owner(world, prepare=less)
    page.click("#btn-share-link")
    page.wait_for_function("() => window.copied.length === 1")
    assert page.locator(".share-dialog").count() == 0


@pytest.mark.parametrize("size", [(1440, 900), (390, 800)])
def test_one_press_makes_one_link_below_the_warning(world, size):
    page = _owner(world, size)
    _open(page)
    page.check("input[value=anyone]")
    top = lambda at: page.locator(at).bounding_box()["y"]     # noqa: E731
    assert top(".share-warning") < top("text=Make link") and page.locator(f"{DIALOG} >> text=Copy link").is_hidden()
    assert page.locator(".share-warning").inner_text().startswith("Anybody who gets this link can see and copy the whole dataset")
    who = f"Jane at {size[0]}"
    _make(page, who)
    again = page.locator("text=Make another link")
    expect(again).to_be_disabled()
    expect(page.locator(".share-link-row", has_text=who)).to_have_count(1)
    assert top("text=Make another link") < top("section:has-text('Your links') .share-links")
    page.fill("#share-for", "Sam")
    expect(again).to_be_enabled()
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")


def test_a_row_says_how_the_link_stands_and_what_can_be_done(world):
    now = time.time()
    row = lambda name, state, **more: {"id": name, "owner": "alice", "mine": True, "for": name, "dataset": "a.zarr", "made": now, "ends": now + 9e5, "state": state,    # noqa: E731
                                       "why": None, "first_only": True, "opened": 0, "last": None, **more}
    rows = [row("new", "open"), row("used", "open", last="2026-12-24", opened=1), row("many", "open", last="2026-12-25", opened=3), row("over", "ended"), row("moved", "waits", why="replaced"),
            row("out", "waits", why="leads_out"), row("off", "waits", why="turned_off"), row("right", "waits", why="right_lost"),
            row("password", "ended", why="new_password"), row("gone", "ended", why="account_gone")]
    page = _owner(world, prepare=lambda p: p.route("**/api/v1/share/links", lambda route: route.fulfill(json={"may_share": True, "links": rows})))
    _open(page)
    said = {name: page.locator(".share-link-row", has=page.locator(f"strong:text-is('{name}')")) for name in ("new", "used", "many", "over", "moved", "out", "off", "right", "password", "gone")}
    for name, words in (("new", "Not opened yet"), ("used", "Last used 2026-12-24 in 1 browser"), ("many", "Last used 2026-12-25 in 3 browsers"), ("over", "Ended \u00b7 Never opened"), ("moved", "look before you resume"),
                        ("out", "a link to a file outside of it"), ("off", "were turned off"), ("right", "could not share it for a while"),
                        ("password", "got a new password"), ("gone", "account was removed")):
        expect(said[name]).to_contain_text(words)
    buttons = {name: at.locator("button").all_inner_texts() for name, at in said.items()}
    assert buttons == {"new": ["End now"], "used": ["End now"], "many": ["End now"], **{n: [] for n in ("over", "password", "gone")},
                       **{n: ["Resume", "End now"] for n in ("moved", "out", "off", "right")}}


@pytest.mark.parametrize("size", [(1440, 900), (390, 800)])
def test_the_links_of_others_stand_apart_and_say_whose_they_are(world, size):
    now = time.time()
    rows = [{"id": name, "owner": owner, "mine": mine, "for": name, "dataset": "a.zarr", "made": now, "ends": now + 9e5, "state": state, "why": why,
             "first_only": True, "opened": 0, "last": None}
            for name, owner, mine, state, why in (("one", "root", True, "open", None), ("two", "a-long-name-of-somebody-else", False, "open", None),
                                                  ("three", "bob", False, "waits", "right_lost"))]
    page = _owner(world, size, prepare=lambda p: p.route("**/api/v1/share/links", lambda route: route.fulfill(json={"may_share": True, "links": rows})))
    _open(page)
    mine, others = page.locator(f"{DIALOG} section", has_text="Your links"), page.locator(f"{DIALOG} section", has_text="Links of others")
    expect(mine.locator("strong")).to_have_text(["one"])
    expect(mine.locator("button")).to_have_text(["End now"])
    expect(others.locator("strong")).to_have_text(["two", "three"])
    expect(others.locator(".share-link-about").nth(1)).to_contain_text("Made by bob")
    expect(others.locator("button")).to_have_text(["End link of a-long-name-of-somebody-else", "Resume", "End link of bob"])
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("(at) => { const b = document.querySelector(at); return b.scrollWidth <= b.clientWidth; }", f"{DIALOG} .modal-body")


def test_a_link_that_waits_is_resumed_in_the_list_of_the_real_server(world):
    page = _owner(world)
    _open(page)
    lid, _ = _make(page, "Vera")
    kept = pathlib.Path(world.state_dir) / "share-links.json"
    data = json.loads(kept.read_text())
    data["links"][lid].update(state="waits", why="right_lost")
    kept.write_text(json.dumps(data))
    page.reload()
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    _open(page)
    row = page.locator(".share-link-row", has_text="Vera")
    expect(row).to_contain_text("could not share it for a while")
    row.get_by_role("button", name="Resume", exact=True).click()
    expect(row).to_contain_text("Until")
    expect(row.locator("button")).to_have_text(["End now"])


def test_a_guest_sees_the_view_that_came_with_the_link_and_nothing_else_until_it_ends(world):
    owner = _owner(world)
    _open(owner)
    lid, address = _make(owner, "Rosa")
    context = world.browser.new_context(viewport={"width": 1440, "height": 900})
    world.contexts.append(context)
    page, refused, errors = context.new_page(), [], []
    page.on("response", lambda r: refused.append(f"{r.status} {r.url} on {r.frame.url}") if r.status >= 400 else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(address)
    page.get_by_text("It then opens only in this browser.").wait_for()
    page.click("#share-open")
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    page.wait_for_function(DRAWN, timeout=60000)
    assert "\n".join(errors + refused) == ""                                          # nothing is asked that a guest is not given
    name = page.locator("#dataset-button")
    expect(name).to_be_disabled()
    expect(name).to_have_text("a.zarr", use_inner_text=True)
    for away in ("#btn-save-session", "#btn-load-session", "#btn-share-link", "#btn-open-link", "#btn-agents", "#refresh-dataset"):
        assert page.locator(f"{away}:visible").count() == 0, away
    for key in ("Control+s", "Control+o", "l"):
        page.keyboard.press(key)
    assert page.locator(".modal.show").count() == 0
    kept = page.evaluate("() => Object.keys(localStorage)")
    assert not [key for key in kept if "a.zarr" in (page.evaluate("(k) => localStorage.getItem(k)", key) or "")], kept

    owner.locator(".share-link-row", has_text="Rosa").locator("text=End now").click()
    expect(owner.locator(".share-link-row", has_text="Rosa")).to_contain_text("Ended")
    page.evaluate("() => fetch('/api/v1/data/obs?dataset_path=a.zarr')")         # as any panel asks
    expect(page.locator("#share-over")).to_have_text("This link has ended. What is on this page stays until you close it.")
    page.reload()
    page.get_by_text("This link has ended.").wait_for()
    assert page.locator("#share-open, input[type=password]").count() == 0
    page.get_by_role("link", name="Sign in").click()                              # who has an account here is not kept out by it
    page.wait_for_selector("input[type=password]")


def test_a_link_without_sign_in_pasted_into_the_page_goes_to_a_browser(world):
    page, address = _owner(world), "https://lab.example.org/share#abc-DEF_1.1"
    page.click("#btn-open-link")
    page.fill("#open-link-field", address)
    away = page.get_by_role("link", name="Open in browser")
    expect(away).to_have_attribute("href", address)
    expect(away).to_have_attribute("target", "_blank")
    expect(page.locator("#open-link-open")).to_be_disabled()
