"""What the user opens waits for the server, and something else happens meanwhile: their own act ends it, a step of the page's own does not. No agents here."""
import re

import pytest

from annzarro.tests.browser.test_agents_proposals import IDX, ONE, P1, P3, SETTLED, _entry_written, _store, _tiles, _wait, browser  # noqa: F401
from annzarro.tests.browser.test_agents_saved_after_a_preview import RESIZE, SIZE
from annzarro.tests.browser.test_agents_stopped_while_opening import KEEP_FILTER, PLAN_WAITS, QUESTION_WAITS
from annzarro.tests.browser.test_agents_stuck_proposal import P4, ZS, _open_mine
from annzarro.tests.browser.test_agents_whose_view_stands import Held
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.browser.test_what_will_change import link
from annzarro.tests.e2e.dsb_servers import start
from annzarro.tests.ui_helpers import dataset_path, start_open_dataset

#: the cells of a link that asks for some of its own
ITS_CELLS = re.compile(r"/api/v1/data/subset\?(?=.*a\.zarr).*%22z%22")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("users_act")
    data = tmp / "data"
    data.mkdir()
    for name in ("a.zarr", "b.zarr"):
        _store(data / name)
    root, proc = start(tmp, data)
    yield root, str(data / "a.zarr"), str(data / "b.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.fixture
def page(server, browser):  # noqa: F811
    root, a, _ = server
    ctx = browser.new_context(viewport={"width": 1500, "height": 1000})
    page = ctx.new_page()
    page.route("**/no-such-path", lambda route: route.abort())      # with no route left the browser lets every request go that `Held` still holds
    page.goto(link(root, a, ONE))
    page.wait_for_selector(f".tile[data-tile-id='{P1}']", timeout=60000)
    _entry_written(page)
    page.evaluate(RESIZE, P1)
    _wait(page, lambda: page.evaluate(IDX) == 1 and page.evaluate(SETTLED), "two views of the user's")
    assert not page.is_visible("#btn-agents"), "the case: no agents"
    yield page
    ctx.close()


def _a_link_that_reads_its_cells(page, store):
    cells = Held(page, ITS_CELLS)
    _open_mine(page, "link", store, P3, subset=ZS)
    _wait(page, lambda: cells.routes and page.evaluate(IDX) == 2, "the link has its entry, and its cells are read")
    return cells


def _it_fails(page, cells):
    page.evaluate("() => { window.popped = false; window.addEventListener('popstate', () => { window.popped = true; }); }")
    cells.let_go(fail=True)
    page.wait_for_function("() => window.popped", timeout=30000)      # the page goes back to the view that is on screen


@pytest.mark.parametrize("then", ["nothing", "Back", "a link that fails"])
def test_a_switch_that_asks_the_server_ends_by_the_users_own_step_alone(server, page, then):  # noqa: F811
    _, a, b = server
    cells = _a_link_that_reads_its_cells(page, a) if then == "a link that fails" else None
    page.evaluate(KEEP_FILTER, ZS["where"])
    page.evaluate(PLAN_WAITS, b)
    start_open_dataset(page, b)
    page.wait_for_function("() => window.askedThere", timeout=30000)
    if then == "Back":
        page.go_back()
        _wait(page, lambda: page.evaluate(SIZE, P1) == 3 and page.evaluate(SETTLED), "the view before")
    elif cells:
        _it_fails(page, cells)
    page.evaluate("() => window.goOnThere()")
    store = a if then == "Back" else b
    _wait(page, lambda: dataset_path(page) == store and page.evaluate(SETTLED), "the dataset of the user's last act", timeout=30)
    expect_stays(lambda: dataset_path(page) == store and P3 not in _tiles(page), "nothing comes over it", page=page, seconds=2.0)


def test_a_link_that_waits_is_not_ended_by_one_before_it_that_fails(server, page):  # noqa: F811
    a = server[1]
    cells = _a_link_that_reads_its_cells(page, a)
    page.evaluate(QUESTION_WAITS, ["/api/v1/datasets", "#open-link-open"])
    _open_mine(page, "link", a, P4)
    page.wait_for_function("() => window.asked", timeout=30000)
    _it_fails(page, cells)
    page.evaluate("() => window.goOn()")
    _wait(page, lambda: _tiles(page) == [P4] and page.evaluate(SETTLED), "the second link opens", timeout=30)
    page.click("#view-undo")
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SIZE, P1) == 4.21 and page.evaluate(SETTLED), "one Undo: the user's view", timeout=30)


def test_of_a_link_that_loads_and_a_switch_that_asks_the_last_press_wins(server, page):  # noqa: F811
    """The view of the link comes while the switch waits: it was pressed first."""
    _, a, b = server
    page.evaluate(KEEP_FILTER, ZS["where"])
    page.evaluate(PLAN_WAITS, b)
    page.evaluate(QUESTION_WAITS, ["/api/v1/datasets", "#open-link-open"])
    _open_mine(page, "link", a, P4)
    page.wait_for_function("() => window.asked", timeout=30000)
    start_open_dataset(page, b)
    page.wait_for_function("() => window.askedThere", timeout=30000)
    page.evaluate("() => window.goOn()")
    page.wait_for_selector("text=Link not opened", timeout=15000)
    page.evaluate("() => window.goOnThere()")
    _wait(page, lambda: dataset_path(page) == b and page.evaluate(SETTLED), "the switch, pressed last", timeout=30)
    expect_stays(lambda: dataset_path(page) == b and P4 not in _tiles(page), "the link opens nothing over it", page=page, seconds=2.0)


def test_a_second_back_while_the_first_reads_its_cells_shows_the_view_it_goes_to(server, page):  # noqa: F811
    a = server[1]
    cells = _a_link_that_reads_its_cells(page, a)
    cells.let_go()
    _wait(page, lambda: _tiles(page) == [P3] and page.evaluate(SETTLED), "the link opens", timeout=30)
    _open_mine(page, "link", a, P4)
    _wait(page, lambda: _tiles(page) == [P4] and page.evaluate(IDX) == 3 and page.evaluate(SETTLED), "and another", timeout=30)
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")
    cells = Held(page, re.compile(r"/api/v1/data/(?!fingerprint|structure)"))
    page.go_back()
    _wait(page, lambda: cells.routes, "Back: the cells of that view are read")
    page.go_back()
    _wait(page, lambda: page.evaluate(IDX) == 1, "the second Back has landed")
    cells.let_go()
    _wait(page, lambda: _tiles(page) == [P1] and page.evaluate(SIZE, P1) == 4.21 and page.evaluate(SETTLED), "the view of that entry", timeout=30)
    expect_stays(lambda: _tiles(page) == [P1] and page.evaluate(SIZE, P1) == 4.21 and page.evaluate(IDX) == 1, "and no other comes over it", page=page, seconds=2.0)


def test_the_retry_of_a_panel_set_is_a_press_of_its_own(server, page):  # noqa: F811
    """The switch was chosen after the set and before its Retry: the Retry is the last press."""
    _, a, b = server
    cells = Held(page, ITS_CELLS)
    _open_mine(page, "panel set", a, P3, subset=ZS)
    _wait(page, lambda: cells.routes and page.evaluate(IDX) == 2, "the set has its entry, and its cells are read")
    _it_fails(page, cells)
    retry = page.wait_for_selector("#notification-container button:has-text('Retry')", timeout=30000)
    page.unroute(ITS_CELLS)
    page.evaluate(KEEP_FILTER, ZS["where"])
    page.evaluate(PLAN_WAITS, b)
    start_open_dataset(page, b)
    page.wait_for_function("() => window.askedThere", timeout=30000)
    retry.click()
    _wait(page, lambda: _tiles(page) == [P3] and page.evaluate(SETTLED), "the set opens", timeout=30)
    page.evaluate("() => window.goOnThere()")
    expect_stays(lambda: dataset_path(page) == a and _tiles(page) == [P3], "the switch, pressed before, opens nothing over it", page=page, seconds=2.0)


#: the first question for the list of datasets waits; what is pressed after it has its own answer
SET_WAITS = """async () => { const { DataManager } = await import('/static/js/data-manager.js'); const real = DataManager.loadDatasets, gate = new Promise((open) => { window.goOn = open; });
    DataManager.loadDatasets = async (...args) => { if (!window.asked) { window.asked = true; await gate; } return real.apply(DataManager, args); }; }"""


@pytest.mark.parametrize("then", ["nothing", "Back", "a link", "a switch"])
def test_a_panel_set_that_waits_gives_way_to_what_the_user_does_since(server, page, then):  # noqa: F811
    _, a, b = server
    page.evaluate(SET_WAITS)
    _open_mine(page, "panel set", a, P3)
    page.wait_for_function("() => window.asked", timeout=30000)
    if then == "Back":
        page.go_back()
        _wait(page, lambda: page.evaluate(SIZE, P1) == 3 and page.evaluate(SETTLED), "the view before")
    elif then == "a link":
        _open_mine(page, "link", a, P4)
        _wait(page, lambda: _tiles(page) == [P4] and page.evaluate(SETTLED), "the link opens", timeout=30)
    elif then == "a switch":
        start_open_dataset(page, b)
        _wait(page, lambda: dataset_path(page) == b and page.evaluate(SETTLED), "the dataset opens", timeout=30)
    store, tiles, at = dataset_path(page), _tiles(page), page.evaluate(IDX)
    page.evaluate("() => window.goOn()")
    if then == "nothing":
        _wait(page, lambda: _tiles(page) == [P3] and page.evaluate(SETTLED), "the set opens", timeout=30)
        return
    page.wait_for_selector("text=Panel set not opened", timeout=30000)
    expect_stays(lambda: (dataset_path(page), _tiles(page), page.evaluate(IDX)) == (store, tiles, at), "what they did last stands", page=page, seconds=2.0)
