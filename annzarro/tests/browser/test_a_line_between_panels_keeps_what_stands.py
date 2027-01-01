"""The line between two panels: the share that is kept is the one the panels stand at.

A panel goes no lower than its content. Pulled further, the line stops, and what the address, a link and an Undo hold is what the
page shows; where nothing moved, nothing is kept and there is no step.
"""
import copy
import time

import pytest

from annzarro.tests.browser.test_plot_options import A, B, DRAWN, _cfgs, page, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_url_history import LENGTH
from annzarro.tests.browser.test_url_history_layout import _split, _tile, _view_link
from annzarro.tests.browser.waits import _wait, expect_stays

C = "cell-plot-beside"
LINE = ".tile-container .split-container > .split-handle"
#: The two panes beside the line: px, and the shares they keep.
PANES = """(line) => { const h = document.querySelector(line), row = h.classList.contains('vertical');
    const two = [h.previousElementSibling, h.nextElementSibling];
    return { px: two.map((p) => (row ? p.offsetWidth : p.offsetHeight)), kept: two.map((p) => parseFloat(p.dataset.flexPercentage)) }; }"""


def _stack(height):
    """A plot over a plot, and a third beside them: a stack with nothing beside it is rows."""
    pair = {"type": "split", "direction": "vertical", "panes": [{"percentage": 50}, {"percentage": 50}], "children": [_tile(A), _tile(B)]}
    return {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}], "children": [pair, _tile(C)], "height": height}


def _open(page, server, row):  # noqa: F811
    cfgs = _cfgs()
    if any("children" in child for child in row["children"]):
        cfgs[C] = copy.deepcopy(cfgs[A])
    page.goto("about:blank")
    page.goto(_view_link(server, [row], cfgs))
    _drawn(page, cfgs)


def _drawn(page, cfgs):  # noqa: F811
    for pid in cfgs:
        page.wait_for_function(DRAWN, arg=pid, timeout=60000)
    _at_rest(page)


def _at_rest(page):  # noqa: F811
    """Address, entries and height unchanged for longer than the address waits (0.6 s) and than two changes are one step (1.2 s)."""
    last = [None, 0.0]

    def rests():
        now = page.evaluate("() => [history.length, location.href, document.querySelector('.tile-container').scrollHeight]")
        if now != last[0]:
            last[:] = [now, time.monotonic()]
        return time.monotonic() - last[1] > 1.8
    _wait(page, rests, "the address and the panels come to rest")


def _pull(page, line, by, steps=1):  # noqa: F811
    """Pull the line like a hand, from the middle of the window; what stood before and what stands after, with `steps` new entries."""
    _at_rest(page)
    grip = page.locator(line).first
    grip.evaluate("(h) => h.scrollIntoView({ block: 'center' })")
    x, y = grip.evaluate("""(h) => { const r = h.getBoundingClientRect(), v = document.querySelector('.tile-container').getBoundingClientRect();
        return [(r.left + r.right) / 2, (Math.max(r.top, v.top) + Math.min(r.bottom, v.bottom)) / 2]; }""")
    before, entries, address = page.evaluate(PANES, line), page.evaluate(LENGTH), page.url
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(*((x + by, y) if "vertical" in line else (x, y + by)), steps=4)       # few: a pull of more than 3 s is a second step
    nothing_new = "nothing moved: no step for Undo, and the address as it was"
    if not steps:       # a hand that rests in the middle of the pull: the address is written after 0.6 s
        expect_stays(lambda: page.evaluate(LENGTH) == entries and page.url == address, nothing_new, page=page, seconds=1.2)
    page.mouse.up()
    if steps:
        _wait(page, lambda: page.evaluate(LENGTH) == entries + steps and page.url != address, "one step for Undo, and the address has it")
        _at_rest(page)
        assert page.evaluate(LENGTH) == entries + steps, "one step, not more"
    else:
        expect_stays(lambda: page.evaluate(LENGTH) == entries and page.url == address, nothing_new, page=page, seconds=2.2)
    return before, page.evaluate(PANES, line)


def _is_kept_as_it_stands(panes):
    (a, b), (first, second) = panes["px"], panes["kept"]
    assert abs(100 * a / (a + b) - 100 * first / (first + second)) < 0.3, f"the share kept is the one that stands: {panes}"


def _opens_as_it_stands(page, line, cfgs):  # noqa: F811
    """The address, in a browser that knows nothing of this page."""
    stands = page.evaluate(PANES, line)["px"]
    fresh = page.context.browser.new_context(viewport=page.viewport_size)
    try:
        other = fresh.new_page()
        other.goto(page.url)
        _drawn(other, cfgs)
        opened = other.evaluate(PANES, line)["px"]
    finally:
        fresh.close()
    assert all(abs(x - y) <= 3 for x, y in zip(stands, opened)), f"the link opens as the page stood: {stands} {opened}"


STACK = f"{LINE}.horizontal"
SIDE = f"{LINE}.vertical"


@pytest.mark.parametrize("by", [60, -60])
def test_a_line_without_room_keeps_nothing(page, server, by):  # noqa: F811
    _open(page, server, _stack(360))
    before, after = _pull(page, STACK, by, steps=0)
    assert after["px"] == before["px"], f"the case: neither panel can go lower: {before} {after}"
    assert after["kept"] == before["kept"], f"nothing moved, so the shares are those from before: {before} {after}"
    _opens_as_it_stands(page, STACK, (A, B, C))


@pytest.mark.parametrize("by", [300, -300])
def test_a_line_that_stops_keeps_where_it_stopped(page, server, by):  # noqa: F811
    _open(page, server, _stack(360))
    floors = page.evaluate(PANES, STACK)["px"]
    _open(page, server, _stack(2 * max(floors) + 200))         # both have about 100 px to give
    before, after = _pull(page, STACK, by)
    moved = abs(after["px"][0] - before["px"][0])
    assert 20 < moved < abs(by) - 20, f"the case: the line stops before the hand: {floors} {before} {after}"
    _is_kept_as_it_stands(after)
    _opens_as_it_stands(page, STACK, (A, B, C))


def test_a_line_with_room_follows_the_hand(page, server):  # noqa: F811
    _open(page, server, _stack(360))
    _open(page, server, _stack(2 * max(page.evaluate(PANES, STACK)["px"]) + 400))
    for by in (60, -100):
        before, after = _pull(page, STACK, by)
        assert abs(after["px"][0] - before["px"][0] - by) <= 2, f"to the pixel: {by} {before} {after}"
        _is_kept_as_it_stands(after)
    _opens_as_it_stands(page, STACK, (A, B, C))


@pytest.mark.parametrize("by", [90, 690])
def test_side_by_side_the_share_is_the_one_that_stands(page, server, by):  # noqa: F811
    _open(page, server, _split([A, B]))
    before, after = _pull(page, SIDE, by)
    assert after["px"][0] > before["px"][0] + 50, f"it moved: {before} {after}"
    _is_kept_as_it_stands(after)
    _opens_as_it_stands(page, SIDE, (A, B))
