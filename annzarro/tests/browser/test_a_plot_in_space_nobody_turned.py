"""A 3D plot opens with a camera of the page's own. The plot library reports it at a redraw and at the first release of a button anywhere:
that is no change of the user's, so it makes no entry in the history and leaves Redo alone. A plot that the user turns has its entry.
This moment comes about by itself at every first click beside a 3D plot."""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser.test_memory_guard import STORE
from annzarro.tests.browser.test_plot_options import A, B, DRAWN, _cfgs, _change as _set, _close_menu, _menu, page, server  # noqa: F401
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

OPENING = {"eye": {"x": 1.55, "y": 1.55, "z": 1.55}, "center": {"x": 0, "y": 0, "z": 0}, "up": {"x": 0, "y": 0, "z": 1}}
SCENE = """(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), fl = gd && gd._fullLayout;
    return !!(fl && fl.scene && fl.scene._scene); }"""
SEEN = """(id) => { const c = window.PanelManager.getPanel(id).getConfig(), e = navigation.entries();
    return { at: navigation.currentEntry.index, of: e.length, font: c.fontSize ?? null, camera: c.viewport3D || null,
        redo: document.getElementById('view-redo').getAttribute('aria-disabled') !== 'true' }; }"""
FONT = """async ([id, size]) => { const p = window.PanelManager.getPanel(id); p.updateConfig({ fontSize: size }); await p.refreshPlot(); }"""
EMPTY = """() => { for (let y = 4; y < 70; y += 6) for (let x = 200; x < innerWidth - 200; x += 12) { const e = document.elementFromPoint(x, y);
    if (e && !e.closest('button, a, input, select, label, .tile, canvas, [role=button], [tabindex], [data-popover]')) return [x, y]; } return null; }"""
#: the page counts what follows within 3 s of a step as part of it, and writes a change within some 1 s
QUIET = 4.5


def _seen(page):  # noqa: F811
    return page.evaluate(SEEN, A)


def _open(page, server, camera=None):  # noqa: F811
    """Plot A in space beside a flat one, drawn, with an entry of its own that is at rest."""
    configs = _cfgs()
    configs[A] |= {"z": {"type": "obs", "key": "total_counts", "column": ""}} | ({"viewport3D": camera} if camera else {})
    layout = {"v": 1, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
                                     "children": [{"type": "tile", "id": i, "controlsVisible": True} for i in (A, B)]}],
              "controlState": {i: True for i in (A, B)}, "panelConfigs": configs}
    view = base64.urlsafe_b64encode(json.dumps({"v": 1, "subset": None, "layout": layout}).encode()).decode().rstrip("=")
    page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={view}")
    page.wait_for_function(SCENE, arg=A, timeout=60000)
    page.wait_for_function(DRAWN, arg=B, timeout=60000)
    wait_until_settled(page)
    page.wait_for_function("() => (history.state || {}).azPage && location.hash.startsWith('#view=z1.')", timeout=30000)
    first = _seen(page)
    expect_stays(lambda: _seen(page)["of"] == first["of"], "the view that opened has come to rest: no event tells", page=page, seconds=QUIET, interval=0.5)
    return _seen(page)


def _click_beside(page):  # noqa: F811
    at = page.evaluate(EMPTY)
    assert at, "an empty place on the page"
    page.mouse.click(*at)


def _change(page, first):  # noqa: F811
    """A change of the user's, made without the mouse: one entry."""
    page.evaluate(FONT, [A, 21])
    _wait(page, lambda: _seen(page)["of"] == first["of"] + 1, "the change has its entry", timeout=20)
    wait_until_settled(page)
    expect_stays(lambda: _seen(page)["of"] == first["of"] + 1, "the redraw makes no second entry: no event tells", page=page, seconds=QUIET, interval=0.5)


def test_a_click_beside_it_makes_no_entry(page, server):  # noqa: F811
    first = _open(page, server)
    assert first["camera"] is None
    _click_beside(page)
    expect_stays(lambda: (_seen(page)["at"], _seen(page)["of"], _seen(page)["camera"]) == (first["at"], first["of"], None),
                 "a click on nothing changes nothing: no event tells", page=page, seconds=QUIET, interval=0.5)


def test_a_redraw_stores_no_camera(page, server):  # noqa: F811
    first = _open(page, server)
    _change(page, first)
    assert _seen(page)["camera"] is None, "nobody turned the plot"


@pytest.mark.parametrize("named", [None, OPENING], ids=["no camera in the link", "the opening camera in the link"])
@pytest.mark.parametrize("undo", ["Control+z", "the button"])
def test_redo_stays_after_a_click_beside_it(page, server, undo, named):  # noqa: F811
    first = _open(page, server, named)
    _change(page, first)
    if undo == "the button":
        page.click("#view-undo")
    else:
        page.keyboard.press(undo)
    _wait(page, lambda: _seen(page)["at"] == first["at"], "the step back", timeout=20)
    wait_until_settled(page)
    _click_beside(page)
    expect_stays(lambda: _seen(page)["at"] == first["at"] and _seen(page)["redo"], "Redo is not taken away by a click: no event tells",
                 page=page, seconds=QUIET, interval=0.5)
    page.click("#view-redo")
    _wait(page, lambda: _seen(page)["font"] == 21, "Redo brings the change back", timeout=20)


def test_redo_by_hand_from_the_first_view(page, server):  # noqa: F811
    """No script changes anything here: a click, a font size by its menu, Undo by keys to the view the page opened with, a click, Redo by keys."""
    first = _open(page, server)
    _click_beside(page)
    expect_stays(lambda: _seen(page)["at"] >= first["at"], "whatever the click makes has come: no event tells", page=page, seconds=QUIET, interval=0.5)
    clicked = _seen(page)
    _menu(page, A, "text")
    _set(page, f"#font-size-{A}", 21)
    _wait(page, lambda: _seen(page)["at"] > clicked["at"] and _seen(page)["font"] == 21, "the change has its entry", timeout=20)
    _close_menu(page, A)
    wait_until_settled(page)
    changed = _seen(page)
    for at in range(changed["at"] - 1, first["at"] - 1, -1):
        page.keyboard.press("Control+z")
        _wait(page, lambda at=at: _seen(page)["at"] == at, "one step back", timeout=20)
        wait_until_settled(page)
    _click_beside(page)
    expect_stays(lambda: _seen(page)["at"] == first["at"] and _seen(page)["redo"], "Redo is not taken away by a click: no event tells",
                 page=page, seconds=QUIET, interval=0.5)
    for at in range(first["at"] + 1, changed["at"] + 1):
        page.keyboard.press("Control+Shift+z")
        _wait(page, lambda at=at: _seen(page)["at"] == at, "one step on", timeout=20)
        wait_until_settled(page)
    _wait(page, lambda: _seen(page)["font"] == 21, "Redo brings the change back", timeout=20)


def _turn(page):  # noqa: F811
    """The user drags the plot in space with the mouse."""
    box = page.locator(f'.tile[data-tile-id="{A}"] .js-plotly-plot').bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    for i in range(1, 9):
        page.mouse.move(x + 12 * i, y + 3 * i)
    page.mouse.up()


def test_a_plot_the_user_turns_has_its_entry(page, server):  # noqa: F811
    first = _open(page, server)
    _turn(page)
    _wait(page, lambda: _seen(page)["of"] == first["of"] + 1 and _seen(page)["camera"], "the turn has its entry", timeout=20)
    page.click("#view-undo")
    _wait(page, lambda: _seen(page)["at"] == first["at"] and _seen(page)["camera"] is None, "the step back to the camera it opened with", timeout=20)


def test_a_turn_right_after_an_undo_has_its_entry(page, server):  # noqa: F811
    first = _open(page, server)
    _change(page, first)
    page.keyboard.press("Control+z")
    _wait(page, lambda: _seen(page)["at"] == first["at"] and _seen(page)["font"] != 21, "the step back", timeout=20)
    wait_until_settled(page)
    _turn(page)
    _wait(page, lambda: _seen(page)["at"] == first["at"] + 1 and _seen(page)["camera"] and not _seen(page)["redo"], "an entry of its own, in place of the one ahead", timeout=20)
    page.click("#view-undo")
    _wait(page, lambda: _seen(page)["at"] == first["at"] and _seen(page)["camera"] is None, "the view before the turn", timeout=20)
