"""Several proposals of one agent beside each other: each has its own card, one is previewed at a time, a card compares with the view as it is
now, and Undo takes back one. Applied without asking, a proposal never takes the place of a view the user changed since it came.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1."""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_agents_levels as levels  # noqa: E402
from annzarro.tests.browser.test_agents_levels import _set_level, _size as _size_now, _size_is, owner_server  # noqa: E402,F401
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.browser.test_cell_gene_plot_options import open_point_size  # noqa: E402
from annzarro.tests.browser.table_filter import open_filter  # noqa: E402
from annzarro.tests.browser.test_agents_proposals import (  # noqa: E402,F401  (server and browser are fixtures)
    CONFIGS, IDX, ONE, P1, P2, P3, _card, _doc, _mock, _open, _results, _tiles, _wait, browser, plot, server)

MOVED = "Your view has changed since this proposal came."
BIGGER = {P1: plot(P1, pointSize=9, autoPointSize=False)}
SECOND = {P1: plot(P1, pointSize=3, autoPointSize=False), P2: plot(P2)}


def _two(server, browser):
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock)
    first = mock.propose(_doc(BIGGER), dataset=a, description="Bigger points.")
    second = mock.propose(_doc(SECOND), dataset=a, description="A second plot.")
    return mock, ctx, page, first, second


def _size(page):
    return page.evaluate(CONFIGS)[P1].get("pointSize")


def _listed(page, card):
    return page.inner_text(f"{card} .change-card")


def test_two_proposals_have_a_card_each_the_older_first_and_one_is_previewed_at_a_time(server, browser):  # noqa: F811
    mock, ctx, page, first, second = _two(server, browser)
    one, two = _card(page, first), _card(page, second)
    assert page.eval_on_selector_all(".agents-proposal", "(e) => e.map((c) => c.dataset.proposal)") == [first["id"], second["id"]]
    assert MOVED not in page.inner_text(one) + page.inner_text(two)
    page.click(f"{one} button:has-text('Preview')")
    page.wait_for_selector("#agents-preview-bar")
    _card(page, second, ready=False)      # Preview closed the panel
    _wait(page, lambda: "preview" in _results(mock), "the preview was not reported")
    page.wait_for_function("(s) => [...document.querySelectorAll(s + ' button')].filter((b) => /Preview|Accept/.test(b.textContent)).every((b) => b.disabled)", arg=two)
    assert MOVED not in page.inner_text(two), "a preview is not the user's view"
    page.click("#agents-preview-bar button:has-text('Discard')")
    page.wait_for_selector("#agents-preview-bar", state="detached")
    _card(page, second)
    assert [p["status"] for p in mock.proposals] == ["pending", "pending"] and _size(page) == 3
    ctx.close()


def test_after_one_is_accepted_the_other_card_says_so_and_compares_with_the_view_now_and_undo_takes_back_one(server, browser):  # noqa: F811
    mock, ctx, page, first, second = _two(server, browser)
    one, two = _card(page, first), _card(page, second)
    before, start = _listed(page, two), page.evaluate(IDX)
    page.click(f"{one} button:has-text('Accept')")
    page.wait_for_selector(one, state="detached")
    _card(page, second, ready=False)
    page.wait_for_function("([s, w]) => document.querySelector(s)?.textContent.includes(w)", arg=[two, MOVED], timeout=30000)
    _card(page, second)
    assert _size(page) == 9 and _tiles(page) == [P1]
    assert _listed(page, two) != before, "the point size goes back to 3 too, and the card lists it"
    page.click(f"{two} button:has-text('Accept')")
    page.wait_for_selector(two, state="detached")
    page.wait_for_selector(f".tile[data-tile-id='{P2}']")
    _wait(page, lambda: page.evaluate(IDX) == start + 2, "each is one step")
    page.click("#view-undo")
    page.wait_for_selector(f".tile[data-tile-id='{P2}']", state="detached")
    _wait(page, lambda: _size(page) == 9, "one Undo takes back the second alone")
    page.click("#view-undo")
    _wait(page, lambda: _size(page) == 3, "the next takes back the first")
    ctx.close()


def test_a_change_of_the_users_own_is_said_and_listed_too(server, browser):  # noqa: F811
    _, a, _ = server
    mock = _mock(a)
    ctx, page = _open(browser, server, mock, panels={**ONE, P3: plot(P3)})
    row = mock.propose(_doc({**BIGGER, P3: plot(P3)}), dataset=a)
    adds = mock.propose(_doc({P2: plot(P2)}), dataset=a, mode="add")
    card = _card(page, row)
    before = _listed(page, card)
    page.click(f".tile[data-tile-id='{P3}'] .tile-close")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']", state="detached")
    page.wait_for_function("([s, w]) => document.querySelector(s)?.textContent.includes(w)", arg=[card, MOVED], timeout=30000)
    _card(page, row)
    assert _listed(page, card) != before
    assert MOVED not in page.inner_text(_card(page, adds)), "added panels replace nothing"
    ctx.close()


def test_after_an_undo_another_change_with_the_same_place_in_the_history_is_still_a_change(server, browser):  # noqa: F811
    _, a, _ = server
    mock = _mock(a)
    p4 = "cell-plot-zz4"
    ctx, page = _open(browser, server, mock, panels={**ONE, P3: plot(P3), p4: plot(p4)})
    start = page.evaluate(IDX)
    page.click(f".tile[data-tile-id='{P3}'] .tile-close")
    _wait(page, lambda: page.evaluate(IDX) == start + 1, "the close is a step")
    row = mock.propose(_doc({**BIGGER, p4: plot(p4)}), dataset=a)
    card = _card(page, row)
    assert MOVED not in page.inner_text(card)
    page.click("#view-undo")
    page.wait_for_selector(f".tile[data-tile-id='{P3}']")
    page.wait_for_function("([s, w]) => document.querySelector(s)?.textContent.includes(w)", arg=[card, MOVED], timeout=30000)
    page.click(f".tile[data-tile-id='{p4}'] .tile-close")
    page.wait_for_selector(f".tile[data-tile-id='{p4}']", state="detached")
    _wait(page, lambda: page.evaluate(IDX) == start + 1, "the same number, another view")
    expect_stays(lambda: MOVED in page.inner_text(card), "the view is not the one the proposal came to", page=page, seconds=6.0)
    ctx.close()


@pytest.fixture
def unasked(owner_server, browser, request, tmp_path, monkeypatch):  # noqa: F811
    """``open(panels, before)`` -> (world, page) where the agent may change the view without asking; ``before(page)`` runs before the page loads."""
    link, worlds = levels.link, []

    def start(panels, before=None):
        monkeypatch.setattr(levels, "link", lambda root, store, own, **more: link(root, store, {**own, **panels}, **more))
        world = levels.World(owner_server, browser, levels._agent_name(request), tmp_path)
        worlds.append(world)
        if before:
            new_context = browser.new_context
            monkeypatch.setattr(browser, "new_context", lambda **given: before(new_context(**given)))
        page = world.page()
        _set_level(world, page, "change")
        page.answers = []
        page.on("response", lambda answer: page.answers.append(answer) if "/agent/state" in answer.url and answer.status == 200 else None)
        return world, page
    yield start
    for world in worlds:
        world.close()


def _arrived(page, row):
    """The page has been told of the proposal."""
    answers, page.answers[:] = list(page.answers), []
    return any(row["proposal"] in answer.text() for answer in answers)


@pytest.mark.parametrize("control", ["the size of the points", "the search of a table"])
def test_what_the_user_goes_on_typing_while_a_proposal_arrives_is_not_replaced(unasked, control):
    table = "cell-table-t"
    size = control == "the size of the points"
    world, page = unasked({} if size else {table: {"id": table, "title": "Cells", "columns": [{"type": "obs", "key": "A", "column": ""}]}})
    if size:
        open_point_size(page, P1)
    box = page.locator(f"#point-size-input-{P1}" if size else f"{open_filter(page, table)} .az-filter-search input")
    box.focus()
    keys = ("ArrowUp", "ArrowDown") if size else ("c", "Backspace")
    page.keyboard.press(keys[0])
    row, came = world.propose(9), False
    for i in range(1, 160):          # as a hand does: a key every 0.3 s, until the proposal is here and some more
        expect_stays(lambda: True, "the pace of the keys", page=page, seconds=0.3)
        page.keyboard.press(keys[i % 2])
        came = came or _arrived(page, row)
        if came and i % 2 == 0:
            break
    else:
        raise AssertionError("the proposal never came")
    page.keyboard.press(keys[0])
    typed = page.evaluate("(e) => document.activeElement.value")
    expect_stays(lambda: page.evaluate("() => document.activeElement.value") == typed and _size_now(page) != 9, "what was typed stays", page=page, seconds=8.0)
    assert world.status(row)["status"] == "pending"


def test_a_plot_that_is_still_loading_when_a_proposal_comes_is_no_change_of_the_view(unasked):
    held, holds = [], [True]

    def hold(ctx):
        ctx.route("**/api/v1/data/**", lambda route: held.append(route) if holds and "grp" in route.request.url + (route.request.post_data or "") else route.continue_())
        return ctx
    slow = plot(P2, color={"type": "obs", "key": "grp", "column": ""})
    slow.pop("pointSize", None)
    world, page = unasked({P2: {**slow, "autoPointSize": True}}, hold)
    _wait(page, lambda: held, "the plot's color was asked for")
    expect_stays(lambda: _size_now(page) == 3, "the user is long done", page=page, seconds=4.0)
    row = world.propose(9)
    _wait(page, lambda: _arrived(page, row), "the page heard of the proposal", timeout=60.0)
    expect_stays(lambda: _size_now(page) == 3, "nothing changes while a plot loads", page=page, seconds=3.0)
    holds.clear()
    for route in held:
        route.continue_()
    _size_is(page, 9)
    assert world.unasked(row)


def test_a_plot_the_user_has_just_recolored_may_go_on_loading(unasked):
    world, page = unasked({P2: plot(P2)})
    held, holds = [], [True]
    page.route("**/api/v1/data/**", lambda route: held.append(route) if holds and "grp" in route.request.url + (route.request.post_data or "") else route.continue_())
    for select, value in ((f"#color-type-select-{P2}", "obs"), (f".tile[data-tile-id='{P2}'] .axis-key-select[data-axis='color']", "grp")):
        page.wait_for_function("([s, v]) => [...document.querySelector(s).options].some((o) => o.value === v)", arg=[select, value])
        page.evaluate("([s, v]) => { const e = document.querySelector(s); e.value = v; e.dispatchEvent(new Event('change', { bubbles: true })); }", [select, value])
    _wait(page, lambda: held, "the plot's color was asked for")
    row = world.propose(9)
    _wait(page, lambda: _arrived(page, row), "the page heard of the proposal", timeout=60.0)
    expect_stays(lambda: _size_now(page) == 3, "nothing changes while a plot loads", page=page, seconds=3.0)
    holds.clear()
    for route in held:
        route.continue_()
    _size_is(page, 9)
    assert world.unasked(row)


def _paste(page, link):
    page.click("#btn-open-link")
    page.fill("#open-link-field", link)
    page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60000)


@pytest.mark.parametrize("plots", [False, True], ids=["its dataset", "its dataset, then its plots"])
def test_a_view_of_the_users_that_takes_long_to_open_is_not_replaced_by_a_proposal_that_came_meanwhile(unasked, plots):
    world, page = unasked({})
    held, holds, drawn = [], [], []
    page.route("**/api/v1/data/**", lambda route: drawn.append(route) if plots and "grp" in route.request.url + (route.request.post_data or "") else route.continue_())
    page.route("**/data/fingerprint*", lambda route: held.append(route) if holds else route.continue_())
    _paste(page, levels.link(world.root, world.a, {P1: plot(P1, pointSize=20, autoPointSize=False), P2: plot(P2, color={"type": "obs", "key": "grp", "column": ""})}))
    holds.append(True)
    page.click("#open-link-open")
    _wait(page, lambda: held, "the link's dataset is looked for")
    expect_stays(lambda: _size_now(page) == 3, "the link has not opened", page=page, seconds=6.0)
    row = world.propose(9)
    _wait(page, lambda: _arrived(page, row), "the page heard of the proposal", timeout=60.0)
    expect_stays(lambda: _size_now(page) == 3, "nothing opens before the user's own view", page=page, seconds=4.0)
    holds.clear()
    for route in held:
        route.continue_()
    _size_is(page, 20)
    if plots:
        _wait(page, lambda: drawn, "a plot of the user's view asks for its data")
        expect_stays(lambda: _size_now(page) == 20, "the plots are not there yet", page=page, seconds=4.0)
        plots = False
        for route in drawn:
            route.continue_()
    expect_stays(lambda: _size_now(page) == 20 and set(_tiles(page)) == {P1, P2}, "the user's view stays", page=page, seconds=8.0)
    assert world.status(row)["status"] == "pending"


def test_what_the_user_does_while_the_server_answers_is_kept_and_the_agent_hears_pending(unasked):
    world, page = unasked({})
    held = []
    page.route("**/proposals/*/accept", lambda route: held.append((route, route.fetch())))
    row = world.propose(9)
    _wait(page, lambda: held, "the server has said yes", timeout=60.0)
    assert held[0][1].status == 200 and world.status(row)["status"] == "pending"
    open_point_size(page, P1)
    page.locator(f"#point-size-input-{P1}").focus()
    page.keyboard.press("ArrowUp")
    page.wait_for_function(f"() => window.PanelManager.getPanel('{P1}').getConfig().pointSize > 3")
    typed = _size_now(page)
    held[0][0].fulfill(response=held[0][1])
    page.unroute("**/proposals/*/accept")
    expect_stays(lambda: _size_now(page) == typed != 9, "what was typed stays", page=page, seconds=6.0)
    told = world.status(row)
    assert (told["status"], told["applied"]) == ("pending", None)
    card = _card(page, row | {"id": row["proposal"]})
    assert MOVED in page.inner_text(card)
    page.click(f"{card} button:has-text('Accept')")
    _size_is(page, 9)
    _wait(page, lambda: world.status(row)["status"] == "accepted", "a press takes it at once")
    assert world.status(row)["applied"] == "by_user"
