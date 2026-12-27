"""Share link in a real browser: the dialog of who may make links that need no account, and the page of the guest who opens one."""
import json
import pathlib
import re
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agents_levels import P1, World, _agent_name, browser, login_server  # noqa: E402,F401
from annzarro.tests.browser.test_what_will_change import link, plot  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402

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
            route.fulfill(response=reply, json={**reply.json(), "may_share": False, "has_shared": False})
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
    assert top("text=Make another link") < top("section:has-text('Your links')")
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


def _row(name, owner="alice", mine=True, state="open", **more):
    now = time.time()
    return {"id": name, "owner": owner, "mine": mine, "for": name, "dataset": "a.zarr", "made": now, "ends": now + 9e5, "state": state, "why": None,
            "first_only": True, "opened": 0, "last": None, "usage": {"pages": 0, "bytes": 0, "days": []}, **more}


def _list(rows):
    return lambda page: page.route("**/api/v1/share/links", lambda route: route.fulfill(json={"may_share": True, "links": rows}))


def _fits(page, within):
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("(at) => { const b = document.querySelector(at); return b.scrollWidth <= b.clientWidth; }", within)


USED = {"pages": 14, "bytes": 38 * 1024 * 1024, "days": [["2026-12-23", 13, 37 * 1024 * 1024], ["2026-12-24", 1, 1024 * 1024]]}
ROWS = [_row("one", opened=1, last="2026-12-24", usage=USED), _row("two", "a-long-name-of-somebody-else", False),
        _row("three", "bob", False, "waits", why="right_lost"), _row("four", "bob", False, "ended")]


@pytest.mark.parametrize("size", [(1440, 900), (390, 800)])
def test_the_dialog_has_the_users_own_links_with_their_use_and_leads_to_those_of_others(world, size):
    page = _owner(world, size, prepare=_list(ROWS))
    _open(page)
    expect(page.locator(f"{DIALOG} .share-link-row strong")).to_have_text(["one"])
    row = page.locator(f"{DIALOG} .share-link-row")
    expect(row).to_contain_text("Last used 2026-12-24 in 1 browser \u00b7 Opened 14 times, 38 MB sent")
    expect(row.locator("table")).to_be_hidden()
    row.locator("summary").click()
    expect(row.locator("tbody td")).to_have_text(["2026-12-23", "13", "37 MB", "2026-12-24", "1", "1 MB"])
    _fits(page, f"{DIALOG} .modal-body")
    away = page.get_by_role("link", name="Links of others")
    expect(away).to_have_attribute("href", "/admin#share-links")


@pytest.mark.parametrize("size", [(1440, 900), (390, 800)])
def test_with_many_links_the_choices_and_the_button_are_both_in_sight(world, size):
    page = _owner(world, size, prepare=_list([_row(f"link {i}") for i in range(20)]))
    _open(page)
    expect(page.locator(f"{DIALOG} .share-link-row")).to_have_count(20)
    expect(page.locator(f"{DIALOG} >> text=Copy link")).to_be_focused()
    for at in ("text=Copy link", "text=Signed-in users only"):
        expect(page.locator(f"{DIALOG} >> {at}")).to_be_in_viewport(ratio=1)


def test_what_the_server_refuses_is_said_in_sight_below_many_links_too(world):
    page = _owner(world, prepare=_list([_row(f"link {i}") for i in range(20)]))
    page.route("**/api/v1/share/links/*/end", lambda route: route.fulfill(status=503, json={"error": "Not now."}))
    _open(page)
    page.locator(".share-link-row button").first.click()
    said = page.locator(f"{DIALOG} [role=alert]")
    expect(said).to_have_text("Not now.")
    expect(said).to_be_in_viewport(ratio=1)


def _being_read(page, address, times):
    """The server says ``times`` times that the dataset is being read, then answers; how often it was asked."""
    asked = []

    def answer(route):
        if route.request.method != "POST":
            return route.fallback()
        asked.append(route.request.post_data)
        if len(asked) > times:
            return route.fallback()
        route.fulfill(status=503, json={"error": "The dataset is still being read. Try again in a moment.", "reason": "busy"})
    page.route(address, answer)
    return asked


def test_a_dataset_that_is_being_read_is_asked_for_again_and_one_press_makes_one_link(world):
    page = _owner(world)
    asked = _being_read(page, "**/api/v1/share/links?*", 2)
    _open(page)
    page.check("input[value=anyone]")
    page.fill("#share-for", "Nora")
    page.click("text=Make link")
    waits = page.locator(f"{DIALOG} .share-reading")
    expect(waits).to_have_text("AnnZarro is reading the dataset. This goes on by itself.")
    expect(waits).to_be_in_viewport(ratio=1)
    expect(page.locator(".share-anyone > button")).to_be_disabled()
    expect(page.locator(".share-made input")).to_have_value(re.compile("/share#"), timeout=20000)
    expect(waits).to_be_hidden()
    expect(page.locator(f"{DIALOG} [role=alert]")).to_be_hidden()
    expect(page.locator(".share-link-row", has_text="Nora")).to_have_count(1)
    assert len(asked) == 3 and len(set(asked)) == 1


def test_nothing_else_is_pressed_or_changed_while_the_dialog_waits(world):
    page = _owner(world, prepare=_list([_row("one")]))
    asked = _being_read(page, "**/api/v1/share/links?*", 2)
    _open(page)
    page.check("input[value=anyone]")
    page.fill("#share-for", "Olga")
    page.click("text=Make link")
    expect(page.locator(f"{DIALOG} .share-reading")).to_be_visible()
    # by hand, as a quick user would: neither counts
    page.evaluate("""() => { const at = (s) => document.querySelector('.share-dialog ' + s); at('#share-first').click(); at('#share-for').focus(); }""")
    page.keyboard.type("x")
    page.evaluate("() => { for (const b of document.querySelectorAll('.share-anyone > button, .share-link-row button')) b.click(); }")
    for at in ("#share-for", "#share-days", "#share-first", "input[value=signed-in]", ".share-link-row button"):
        expect(page.locator(f"{DIALOG} {at}")).to_be_disabled()
    made = page.locator(".share-made input")
    expect(made).to_have_value(re.compile(r"/share#.+\.1$"), timeout=20000)
    expect(made).to_be_focused()
    assert len(asked) == 3 and len(set(asked)) == 1 and json.loads(asked[0])["first_only"] is True
    assert page.is_checked("#share-first") and page.input_value("#share-for") == "Olga"
    expect(page.locator(f"{DIALOG} .share-link-row button")).to_be_enabled()


def test_a_closed_dialog_asks_for_no_link_any_more(world):
    page = _owner(world)
    asked = _being_read(page, "**/api/v1/share/links?*", 1)
    _open(page)
    page.check("input[value=anyone]")
    page.click("text=Make link")
    expect(page.locator(f"{DIALOG} .share-reading")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".share-dialog")).to_have_count(0)
    expect_stays(lambda: len(asked) == 1, "a request that is not sent is no event to wait for", page=page, seconds=3)


def test_resume_too_asks_again_while_the_dataset_is_being_read(world):
    page = _owner(world, prepare=_list([_row("three", state="waits", why="replaced")]))
    asked = _being_read(page, "**/api/v1/share/links/*/go-on", 1)
    _open(page)
    page.get_by_role("button", name="Resume", exact=True).click()
    expect(page.locator(f"{DIALOG} .share-reading")).to_be_visible()
    page.evaluate("() => document.querySelector('.share-link-row button').click()")         # a second press while it waits
    expect(page.locator(f"{DIALOG} .share-link-row button").first).to_be_disabled()
    page.wait_for_function("() => document.querySelector('.share-reading').hidden", timeout=20000)
    expect_stays(lambda: len(asked) == 2, "a request that is not sent is no event to wait for", page=page, seconds=1.5)
    expect(page.locator(f"{DIALOG} [role=alert]")).to_have_text("There is no such waiting link.")       # the list is made up: the real server's answer to it


@pytest.mark.parametrize("size", [(1440, 900), (390, 800)])
def test_admin_has_everybodys_links_on_hold_open_and_ended_apart(world, size):
    page = world._signed_in().new_page()
    page.set_viewport_size({"width": size[0], "height": size[1]})
    _list(ROWS)(page)
    page.goto(f"{world.root}/admin#share-links")
    expect(page.locator(".share-part")).to_have_text(["On hold (1)", "Open (2)", "Ended (1)"])
    expect(page.locator(".share-link-row strong")).to_have_text(["three", "one", "two", "four"])
    expect(page.locator(".share-link-row", has_text="three")).to_contain_text("Made by bob")
    expect(page.locator(".share-link-row button")).to_have_text(["Resume", "End link of bob", "End now", "End link of a-long-name-of-somebody-else"])
    expect(page.locator(".share-link-row", has_text="four")).to_be_hidden()
    page.click("summary:has-text('Ended (1)')")
    expect(page.locator(".share-link-row", has_text="four")).to_be_visible()
    _fits(page, "#admin-main")
    first = page.locator(".share-part").first.bounding_box()["y"]
    assert page.locator("text=End all links").bounding_box()["y"] < first, "above the list"
    page.click("text=End all links")
    expect(page.locator(".share-end-all p")).to_contain_text("End all 3 links, of a-long-name-of-somebody-else (1), alice (1), bob (1)?")
    expect(page.locator(".share-end-all >> text=Cancel")).to_be_focused()
    _fits(page, "#admin-main")
    page.keyboard.press("Enter")
    expect(page.locator(".share-end-all button")).to_have_text(["End all links\u2026"])


def test_the_use_of_a_link_on_hold_has_its_own_line_and_no_date_or_size_is_broken(world):
    page = _owner(world, (390, 800), prepare=_list([ROWS[0], _row("held", state="waits", why="replaced", opened=1, last="2026-12-20", usage=USED)]))
    _open(page)
    expect(page.locator(".share-link-row", has_text="held").get_by_text("Last used 2026-12-20 in 1 browser \u00b7 Opened 14 times, 38 MB sent", exact=True)).to_be_visible()
    broken = page.evaluate("""() => {
        const out = [], walk = document.createTreeWalker(document.querySelector('.share-dialog .share-links').closest('section'), NodeFilter.SHOW_TEXT);
        while (walk.nextNode()) for (const hit of walk.currentNode.data.matchAll(/\\d{4}-\\d\\d-\\d\\d|\\d+ MB/g)) {
            const range = document.createRange();
            range.setStart(walk.currentNode, hit.index);
            range.setEnd(walk.currentNode, hit.index + hit[0].length);
            const tops = [...range.getClientRects()].map((r) => Math.round(r.top));
            if (new Set(tops).size !== 1 && tops.length) out.push(hit[0]);
        }
        return out;
    }""")
    assert broken == []


def test_a_long_name_without_a_space_stays_beside_the_button(world):
    page = _owner(world, (390, 800), prepare=_list([_row("n" * 80)]))
    _open(page)
    row = page.locator(".share-link-row")
    assert row.locator("strong").evaluate("(el) => { const r = document.createRange(); r.selectNodeContents(el); return r.getBoundingClientRect().right; }") \
        <= row.locator(".share-link-about").evaluate("(el) => el.getBoundingClientRect().right") + 1


def test_admin_leads_to_the_setting_of_who_may_make_links(world):
    page = world._signed_in().new_page()
    _list([])(page)
    page.goto(f"{world.root}/admin#share-links")
    expect(page.locator("#admin-main")).to_contain_text("Settings says who may make them.")
    page.locator("#admin-main").get_by_role("link", name="Settings", exact=True).click()
    expect(page.locator("#admin-nav .active")).to_have_text("Settings")


def test_end_all_links_ends_them_on_the_real_server(world):
    owner = _owner(world)
    _open(owner)
    _make(owner, "Wanda")
    page = world._signed_in().new_page()
    page.goto(f"{world.root}/admin#share-links")
    expect(page.locator(".share-link-row", has_text="Wanda")).to_contain_text("Until")
    page.click("text=End all links")
    with page.expect_response(lambda r: r.url.endswith("/share/end-all")) as ended:
        page.click(".share-end-all .btn-danger")
    assert ended.value.status == 200 and ended.value.json()["ended"] >= 1
    expect(page.locator(".share-part:visible")).to_have_text([re.compile(r"^Ended \(\d+\)$")])
    expect(page.locator(".share-end-all button")).to_have_count(0)


def test_who_may_make_no_links_any_more_still_ends_their_own(world):
    def less(page):
        def me(route):
            reply = route.fetch()
            route.fulfill(response=reply, json={**reply.json(), "may_share": False, "has_shared": True})
        page.route("**/api/v1/auth/me", me)
        _list([_row("one")])(page)
    page = _owner(world, prepare=less)
    _open(page)
    assert page.locator("input[value=anyone]").count() == 0
    expect(page.locator(f"{DIALOG} >> text=Copy link")).to_be_visible()
    expect(page.locator(".share-link-row button")).to_have_text(["End now"])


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


def test_a_link_made_from_a_page_that_a_copied_link_opened_brings_that_view(world):
    first = _owner(world)
    _open(first)
    first.click(f"{DIALOG} >> text=Copy link")
    first.wait_for_function("() => window.copied.length === 1")
    second = first.context.new_page()
    second.goto(first.evaluate("() => window.copied[0]"))
    second.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    second.wait_for_function(DRAWN, timeout=60000)
    _open(second)
    _, address = _make(second, "Milo")
    context = world.browser.new_context(viewport={"width": 1440, "height": 900})
    world.contexts.append(context)
    page, refused = context.new_page(), []
    page.on("response", lambda r: refused.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.goto(address)
    page.click("#share-open")
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    page.wait_for_function(DRAWN, timeout=60000)
    expect(page.locator("#dataset-button")).to_have_text("a.zarr", use_inner_text=True)
    assert page.locator(".tile[data-tile-id]").count() == second.locator(".tile[data-tile-id]").count() and refused == []


def test_a_link_without_sign_in_pasted_into_the_page_goes_to_a_browser(world):
    page, address = _owner(world), "https://lab.example.org/share#abc-DEF_1.1"
    page.click("#btn-open-link")
    page.fill("#open-link-field", address)
    away = page.get_by_role("link", name="Open in browser")
    expect(away).to_have_attribute("href", address)
    expect(away).to_have_attribute("target", "_blank")
    expect(page.locator("#open-link-open")).to_be_disabled()
