"""In a low window the dataset browser keeps room for its list and scrolls as a whole: a dataset can be seen and chosen there, by hand.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from types import SimpleNamespace

import pytest

from annzarro.tests.browser.test_agents_choose_datasets import GIVE, IN_DIALOG, browser, closed, owner_server, waiting, world  # noqa: F401
from annzarro.tests.browser.test_agents_lost_stop import _finger
from annzarro.tests.browser.waits import dialog_open, expect_stays
from annzarro.tests.ui_helpers import BROWSER, browser_row

BODY = f"{BROWSER} .modal-body"
#: the datasets whose name lies free, whole, in the list
FREE = """(b) => [...document.querySelectorAll(`${b} #dsb-table tbody tr[data-kind]`)].filter((row) => { const n = row.querySelector('.dsb-name'), r = n.getBoundingClientRect();
    return r.height && [r.top + 2, r.bottom - 2].every((y) => n.contains(document.elementFromPoint(r.left + 4, y))); }).map((row) => row.dataset.path.split('/').pop())"""


def _opened(world, way, hand, size, folder):  # noqa: F811
    """The dataset browser as `way` opens it: from the question of an agent that waits, or as the page's own."""
    made = world.browser
    if hand == "finger":
        if made.browser_type.name != "chromium":
            pytest.skip("this finger is Chromium's own tool")
        world.browser = SimpleNamespace(new_context=lambda **how: made.new_context(**{**how, "has_touch": True, "is_mobile": True}))
    page = world.page()
    world.browser = made
    if way == "agents":
        waiting(world, page, folder)
    page.set_viewport_size({"width": size[0], "height": size[1]})
    if way == "agents":
        page.click(IN_DIALOG)
    else:
        page.evaluate("() => document.getElementById('dataset-button').click()")
    page.wait_for_selector(f"{BROWSER}.show #dsb-table tbody tr[data-kind]", state="attached")
    page.wait_for_function("() => !document.getAnimations().length")
    return page


def _sixty_more(page):
    page.evaluate("""(b) => { const rows = document.querySelector(`${b} #dsb-table tbody`), one = rows.querySelector('tr[data-kind]');
        for (let n = 0; n < 60; n += 1) { const next = one.cloneNode(true); next.dataset.path = `/more/${n}.zarr`; rows.append(next); } }""", BROWSER)


def _foot_free(page):
    """Whether the buttons below the list are in sight, whole."""
    return page.locator(f"{BROWSER} .modal-footer").evaluate("(el) => { const r = el.getBoundingClientRect(); return [r.top + 4, r.bottom - 4].every((y) => el.contains(document.elementFromPoint(r.left + r.width / 2, y))); }")


def _frames(page, count):
    page.evaluate("async (n) => { for (; n; n -= 1) await new Promise(requestAnimationFrame); }", count)


def _down(page, hand, below=False, by=2000):
    """To the end of what scrolls, as the hand does it: a wheel from the upper edge, or from the lower one (`below`), a finger always from there."""
    box = page.locator(BODY).bounding_box()
    x, y = page.locator(f"{BROWSER} .dsb-table-wrap").bounding_box()["x"] + 8, box["y"] + (box["height"] - 12 if below else 12)          # over the list, not over the places beside it
    if hand == "mouse":
        page.mouse.move(x, y)
        page.mouse.wheel(0, by)
        return
    y, end = box["y"] + box["height"] - 12, box["y"] + 12          # the finger draws up: from the lower edge
    for _ in range(3 if by > y - end else 1):
        _finger(page, "touchStart", x, y)
        for at in range(int(y), int(max(end, y - by - 15)), -15):          # 15: what it moves before anything scrolls
            _finger(page, "touchMove", x, at)
        _frames(page, 12)          # it rests before it leaves, or the list rolls on and the next tap only stops it
        _finger(page, "touchEnd")


@pytest.mark.parametrize("hand", ["mouse", "finger"])
@pytest.mark.parametrize("size", [(320, 568), (568, 320), (844, 390), (390, 664)], ids=str)
@pytest.mark.parametrize("way", ["agents", "the page's own"])
def test_two_datasets_can_be_seen_in_a_low_window_and_one_chosen(world, tmp_path, way, size, hand):  # noqa: F811
    page = _opened(world, way, hand, size, tmp_path)
    assert page.evaluate("() => matchMedia('(pointer: coarse)').matches") is (hand == "finger"), "the case"
    for _ in range(30):          # who sees two of them scrolls no further
        if len(page.evaluate(FREE, BROWSER)) >= 2:
            break
        _down(page, hand, by=20)
        _frames(page, 2)
    page.wait_for_function(f"(b) => ({FREE})(b).includes('b.zarr') && ({FREE})(b).length >= 2", arg=BROWSER, timeout=5000)
    name = browser_row(page, "/b.zarr").locator(".dsb-name")
    box = name.bounding_box()
    at = box["x"] + 8, box["y"] + box["height"] / 2
    if hand == "mouse":
        page.mouse.click(*at)
    else:
        page.touchscreen.tap(*at)
    if way == "agents":
        page.wait_for_function("(give) => document.querySelector(give).textContent.includes('Add 1 dataset')", arg=GIVE)
        page.click(GIVE)
        closed(page)
        dialog_open(page)
        assert page.locator(".agents-dialog label", has_text="b.zarr").count() == 1
    else:
        page.wait_for_function("() => window.annzarro.getDataset().path.endsWith('/b.zarr')", timeout=30000)


@pytest.mark.parametrize("hand", ["mouse", "finger"])
@pytest.mark.parametrize("way", ["agents", "the page's own"])
def test_what_a_search_found_can_be_come_to_and_the_search_is_in_sight_again(world, tmp_path, way, hand):  # noqa: F811
    page = _opened(world, way, hand, (667, 375), tmp_path)
    page.fill("#dsb-search", "b.zarr")
    page.wait_for_function("(b) => document.querySelectorAll(`${b} #dsb-table tbody tr[data-kind]`).length === 1", arg=BROWSER, timeout=15000)
    _down(page, hand)
    page.wait_for_function(f"(b) => ({FREE})(b).includes('b.zarr')", arg=BROWSER, timeout=5000)
    page.click(f"{BROWSER} .btn-close")
    closed(page)
    if way == "agents":
        dialog_open(page)
        page.click(IN_DIALOG)
    else:
        page.evaluate("() => document.getElementById('dataset-button').click()")
    page.wait_for_selector(f"{BROWSER}.show #dsb-table tbody tr[data-kind]", state="attached")
    page.wait_for_function("(b) => { const f = document.getElementById('dsb-search'), r = f.getBoundingClientRect(); return f.contains(document.elementFromPoint(r.left + 20, (r.top + r.bottom) / 2)); }", arg=BROWSER, timeout=5000)


@pytest.mark.parametrize("hand", ["mouse", "finger"])
@pytest.mark.parametrize("size", [(390, 664), (568, 320), (1280, 600), (1280, 500)], ids=str)
@pytest.mark.parametrize("way", ["agents", "the page's own"])
def test_the_last_of_a_long_list_is_come_to_in_a_low_window(world, tmp_path, way, size, hand):  # noqa: F811
    """The buttons below it stay in sight."""
    page = _opened(world, way, hand, size, tmp_path)
    _sixty_more(page)
    assert _foot_free(page), "in sight as the window opens"
    _down(page, hand)
    for _ in range(20):
        _down(page, hand, below=True)
        if "59.zarr" in page.evaluate(FREE, BROWSER):
            break
    page.wait_for_function(f"(b) => ({FREE})(b).includes('59.zarr')", arg=BROWSER, timeout=5000)
    assert _foot_free(page)


@pytest.mark.parametrize("size", [(390, 844), (1280, 620), (1280, 800), (1440, 900)], ids=str)
@pytest.mark.parametrize("way", ["agents", "the page's own"])
def test_where_there_is_room_only_a_long_list_scrolls(world, tmp_path, way, size):  # noqa: F811
    """The search above it and the buttons below it stay where they are."""
    page = _opened(world, way, "mouse", size, tmp_path)
    _sixty_more(page)
    room = "(el) => el.scrollHeight - el.clientHeight"
    assert page.locator(f"{BROWSER} .dsb-table-wrap").evaluate(room) > 500, "the case: a long list"
    expect_stays(lambda: page.locator(BODY).evaluate(room) <= 0, "all but the list stands still", page=page, seconds=0.5)
    box = page.locator(f"{BROWSER} .dsb-table-wrap").bounding_box()
    page.mouse.move(box["x"] + 20, box["y"] + box["height"] / 2)
    for _ in range(20):          # Firefox goes about a page for one turn, however far it is told
        page.mouse.wheel(0, 9000)
        _frames(page, 2)
        if "59.zarr" in page.evaluate(FREE, BROWSER):
            break
    page.wait_for_function(f"(b) => ({FREE})(b).includes('59.zarr')", arg=BROWSER, timeout=5000)
    assert page.locator(BODY).evaluate("(el) => el.scrollTop") == 0
    assert _foot_free(page)
