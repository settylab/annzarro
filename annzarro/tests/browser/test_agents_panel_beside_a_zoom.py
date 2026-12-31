"""A plot under Equal aspect that the user zoomed, and a plot of another size: the Agents panel beside it opens or closes, or the window changes. The zoom is the
user's and stays as it was made; what shows it at the new size is drawn and not stored: no entry, and Undo and Redo go on. It comes about by itself in every window that
gives the panel a place beside the view (64rem and wider). A real server; the zoom, the panel and the click on a cell by the mouse."""

import pytest

from annzarro.tests.browser.test_agents_levels import P1, browser, owner_server, plot, world  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_agents_proposals import _wait
from annzarro.tests.browser.waits import expect_stays

UMAP = {axis: {"type": "obsm", "key": "X_umap", "column": str(i)} for i, axis in enumerate("xy")}
SEEN = """(id) => { const c = window.PanelManager.getPanel(id).getConfig(), gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), f = gd && gd._fullLayout, x = f && f.xaxis, y = f && f.yaxis;
    return x && y && { at: (history.state || {}).azIdx || 0, redo: document.getElementById('view-redo').getAttribute('aria-disabled') !== 'true', size: c.pointSize, zoom: c.viewport2D || null, width: gd.offsetWidth,
        centre: [(x.range[0] + x.range[1]) / 2, (y.range[0] + y.range[1]) / 2], perPixel: [(x.range[1] - x.range[0]) / x._length, (y.range[1] - y.range[0]) / y._length], ranges: [[...x.range], [...y.range]] }; }"""
SETTLED = "() => { const s = JSON.parse(window.annzarroPlotState()); return s.pending === 0 && !s.loading; }"
QUIET = 5
P2 = "cell-plot-second"
#: the cell the page has marked: it opens with one of its own choice
FOCUSED = "() => window.sessionManager.captureView().constants.focusedCell || null"
#: a cell in sight that is not the marked one; the point on the page
ANOTHER_CELL = """(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), f = gd._fullLayout, box = gd.getBoundingClientRect(), t = gd._fullData.find((d) => d.x && d.x.length > 1),
        at = (d, i) => [f.xaxis.l2p(d.x[i]), f.yaxis.l2p(d.y[i])], mark = gd._fullData.find((d) => /Focused/.test(d.name || '')), marked = mark ? at(mark, 0) : [-99, -99];
    for (let i = 0; i < t.x.length; i++) { const [x, y] = at(t, i);
        if (x > 60 && y > 60 && x < f.xaxis._length - 60 && y < f.yaxis._length - 60 && Math.hypot(x - marked[0], y - marked[1]) > 25) return [box.x + f.margin.l + x, box.y + f.margin.t + y]; } return null; }"""


def _resize(page, size):
    """The point size, by hand: a key, and the setting."""
    page.keyboard.press("Shift")
    page.evaluate("([id, size]) => { window.PanelManager.getPanel(id).updateConfig({ pointSize: size, autoPointSize: false }); document.dispatchEvent(new Event('change', { bubbles: true })); }", [P1, size])


def _seen(page, panel=P1):
    """Once the plot stands: a step takes it away and builds it anew."""
    return page.wait_for_function(SEEN, arg=panel, timeout=20000).json_value()


def _drag(page, start, end, on=".nsewdrag"):
    box = page.locator(f".tile[data-tile-id='{P1}'] .js-plotly-plot {on}").first.bounding_box()
    at = [(box["x"] + box["width"] * x, box["y"] + box["height"] * y) for x, y in (start, end)]
    page.mouse.move(*at[0])
    page.mouse.down()
    page.mouse.move(*at[1], steps=8)
    page.mouse.up()


def _rest(page, why):
    at = _seen(page)["at"]
    expect_stays(lambda: _seen(page)["at"] == at, f"{why}: no event tells", page=page, seconds=QUIET, interval=0.5)
    return _seen(page)


def _mouse_through_the_message(page):
    """Where the page says that the browser has no graphics, its message lies over the plot and takes the mouse: here it lets it through. The message in a browser that has graphics is
    a fault, and falls."""
    if page.locator(".no-webgl").count():
        assert not page.evaluate("() => !!document.createElement('canvas').getContext('webgl')"), "the page says there are no graphics, and there are"
        page.add_style_tag(content=".no-webgl { pointer-events: none !important; }")


def _zoomed(world, by="the mouse", beside=False):
    """The user's UMAP, zoomed; `beside`: a second one below or next to it, with a zoom of its own from the link."""
    whole = {"equalAspect": True, "pointSize": 3, "autoPointSize": False, **UMAP}
    zoom = {"viewport2D": {"axes": "obsm.X_umap.0|obsm.X_umap.1|-", "xrange": [-1, 1], "yrange": [-1, 1]}}
    page = world.page(panels={P1: plot(P1, **whole, **(zoom if by == "a link" else {})), **({P2: plot(P2, **whole, **zoom)} if beside else {})})
    page.wait_for_selector(f".tile[data-tile-id='{P1}'] .js-plotly-plot .nsewdrag", state="attached", timeout=60000)
    page.wait_for_function(SETTLED, timeout=30000)
    _mouse_through_the_message(page)
    opened = _rest(page, "the view that opened")
    if by == "the mouse":
        _drag(page, (.35, .35), (.6, .65))
        _wait(page, lambda: _seen(page)["zoom"] and _seen(page)["at"] == opened["at"] + 1, "the zoom is stored, with its entry")
    assert _seen(page)["zoom"]
    return page, _rest(page, "the zoomed view")


def _panel(page, opens):
    """By the mouse; the plot has its new width."""
    was = _seen(page)["width"]
    page.click("#btn-agents" if opens else "#agents-panel .btn-close")
    _wait(page, lambda: (_seen(page)["width"] < was - 100) if opens else (_seen(page)["width"] > was + 100), "the plot makes room" if opens else "the plot takes the room back")
    page.wait_for_function(SETTLED, timeout=30000)


def _drawn(page):
    """The plot is drawn at its tile's width: the tile has that some frames sooner, and until then the plot shows its old picture and takes nothing from the mouse. Not in `_panel`: who steps at once does not wait for it."""
    page.wait_for_function("(id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), f = gd && gd._fullLayout; return f && f.xaxis && Math.abs(f.width - gd.offsetWidth) < 2 && !gd.classList.contains('az-refitting'); }", arg=P1, timeout=20000)


def _undone(page, first):
    """A size of the user's, and taken back by the keyboard."""
    _resize(page, 5)
    _wait(page, lambda: _seen(page)["at"] == first["at"] + 1, "the size has its entry")
    page.keyboard.press("Control+z")
    _wait(page, lambda: _seen(page)["at"] == first["at"] and _seen(page)["size"] == 3 and _seen(page)["redo"], "one Undo")


def _redo(page, first):
    page.keyboard.press("Control+Shift+z")
    _wait(page, lambda: _seen(page)["at"] == first["at"] + 1 and _seen(page)["size"] == 5, "one Redo brings the size back")


def _same_picture(was, now, why):
    for i in (0, 1):
        step = abs(was["perPixel"][i])
        assert abs(now["perPixel"][i] - was["perPixel"][i]) <= step * .01 and abs(now["centre"][i] - was["centre"][i]) <= 2 * step, (why, was, now)


@pytest.mark.parametrize("then", ["opened", "opened and closed", "closed, it stood open"])
def test_the_panel_beside_a_zoomed_plot_leaves_redo(world, then):  # noqa: F811
    page, first = _zoomed(world)
    if then.startswith("closed"):
        _panel(page, True)
        first = _rest(page, "the panel stands beside it")
    _undone(page, first)
    for opens in {"opened": [True], "opened and closed": [True, False], "closed, it stood open": [False]}[then]:
        _panel(page, opens)
        expect_stays(lambda: _seen(page)["at"] == first["at"] and _seen(page)["redo"] and _seen(page)["zoom"] == first["zoom"],
                     "the zoom and Redo are as they were: no event tells", page=page, seconds=QUIET, interval=0.25)
    _redo(page, first)


def test_redo_at_once_as_the_panel_closes(world):  # noqa: F811
    """A step writes first what is still to be written: nothing may be."""
    page, _ = _zoomed(world)
    _panel(page, True)
    first = _rest(page, "the panel stands beside it")
    _undone(page, first)
    _panel(page, False)
    _redo(page, first)


def test_one_undo_is_enough_after_the_window_got_smaller(world):  # noqa: F811
    page, first = _zoomed(world)
    _resize(page, 5)
    _wait(page, lambda: _seen(page)["at"] == first["at"] + 1, "the size has its entry")
    was = _seen(page)["width"]
    page.set_viewport_size({"width": 1240, "height": 1000})
    _wait(page, lambda: _seen(page)["width"] < was - 100, "the plot is narrower")
    _rest(page, "the window at its new size")
    page.keyboard.press("Control+z")
    _wait(page, lambda: _seen(page)["at"] == first["at"] and _seen(page)["size"] == 3, "one Undo takes the size back")


def test_the_first_ranges_are_drawn_again_as_the_panel_closes(world):  # noqa: F811
    page, first = _zoomed(world)
    _panel(page, True)
    _drawn(page)
    narrow = _seen(page)
    _same_picture(first, narrow, "the panel open: the same centre and scale")
    _panel(page, False)
    _drawn(page)
    now = _seen(page)
    _same_picture(first, now, "the panel closed")
    for was, is_ in zip(first["ranges"], now["ranges"]):
        assert all(abs(a - b) <= .01 * abs(was[1] - was[0]) for a, b in zip(was, is_)), (first, now)


def _click_a_cell(page):
    was, at = page.evaluate(FOCUSED), page.evaluate(ANOTHER_CELL, P1)
    assert at, "a cell in sight"
    page.mouse.move(*at)
    _wait(page, lambda: page.locator(".js-plotly-plot .hoverlayer .hovertext, .js-plotly-plot .hoverlayer path").count() > 0, "the cell under the mouse")
    page.mouse.click(*at)
    _wait(page, lambda: page.evaluate(FOCUSED) not in (None, was), "another cell is marked")
    return was, page.evaluate(FOCUSED)


@pytest.mark.parametrize("act", ["a font size", "another colour", "a click on a cell"])
def test_what_is_drawn_does_not_jump_while_the_panel_is_open(world, act):  # noqa: F811
    page, _ = _zoomed(world)
    _panel(page, True)
    _drawn(page)
    was = _seen(page)
    if act == "a click on a cell":
        _click_a_cell(page)
    else:
        change = {"fontSize": 21} if act == "a font size" else {"color": {"type": "obsm", "key": "X_umap", "column": "0"}}
        page.evaluate("async ([id, change]) => { const p = window.PanelManager.getPanel(id); p.updateConfig(change); await p.refreshPlot(); }", [P1, change])
    page.wait_for_function(SETTLED, timeout=30000)

    def as_it_was():
        now = _seen(page)
        _same_scale(was, now, act)
        assert now["zoom"] == was["zoom"], ("the stored zoom is the user's, to the digit", was, now)
        return True
    expect_stays(as_it_was, "centre, scale and the stored zoom stay: no event tells", page=page, seconds=3, interval=0.5)


def _same_scale(was, now, why):
    """The space a new font or colour bar takes narrows the plot: the ranges asked for stay in it."""
    for i in (0, 1):
        span = abs(was["ranges"][i][1] - was["ranges"][i][0])
        assert abs(now["centre"][i] - was["centre"][i]) <= .02 * span, (why, was, now)
    assert min(abs(now["ranges"][i][1] - now["ranges"][i][0]) / abs(was["ranges"][i][1] - was["ranges"][i][0]) for i in (0, 1)) <= 1.02, (why, was, now)


@pytest.mark.parametrize("hand", ["a box", "along one axis"])
def test_a_zoom_by_hand_while_the_panel_is_open_is_stored(world, hand):  # noqa: F811
    page, _ = _zoomed(world)
    _panel(page, True)
    first = _rest(page, "the panel stands beside it")
    _drag(page, (.3, .3), (.6, .6)) if hand == "a box" else _drag(page, (.5, .5), (.3, .5), on=".ewdrag")
    _wait(page, lambda: _seen(page)["zoom"] != first["zoom"] and _seen(page)["at"] == first["at"] + 1, "a zoom of the user's, with an entry of its own")
    now = _rest(page, "the zoom is written")
    for key, drawn in zip(("xrange", "yrange"), now["ranges"]):
        assert all(abs(a - b) <= .02 * abs(drawn[1] - drawn[0]) for a, b in zip(now["zoom"][key], drawn)), (key, now)


@pytest.mark.parametrize("by", ["the mouse", "a link"])
def test_an_undo_beside_the_open_panel_does_not_jump(world, by):  # noqa: F811
    """A step builds the plot anew: at the centre and scale it was made with, and so it stays as the panel closes."""
    page, first = _zoomed(world, by)
    _panel(page, True)
    beside = _rest(page, "beside the panel")
    _same_picture(first, beside, "the panel open")
    _undone(page, beside)
    page.wait_for_function(SETTLED, timeout=30000)
    _same_picture(beside, _rest(page, "after the Undo"), "after the Undo")
    _redo(page, beside)
    page.wait_for_function(SETTLED, timeout=30000)
    _same_picture(beside, _rest(page, "after the Redo"), "after the Redo")
    _panel(page, False)
    now = _rest(page, "the panel closed")
    _same_picture(first, now, "the panel closed")
    assert now["zoom"] == first["zoom"], "stored to the digit as it was made"


def test_a_colour_with_a_legend_taken_back_beside_the_panel(world):  # noqa: F811
    """The legend takes its width from the plot, whose outer size stays: what is drawn meanwhile is not the scale the zoom was made with."""
    page, first = _zoomed(world)
    page.evaluate("async (id) => { const p = window.PanelManager.getPanel(id); p.updateConfig({ color: { type: 'obs', key: 'A', column: '' } }); await p.refreshPlot(); }", P1)
    _wait(page, lambda: _seen(page)["at"] == first["at"] + 1, "the colour has its entry")
    coloured = _rest(page, "a colour with a legend")
    assert coloured["perPixel"][0] > 1.02 * first["perPixel"][0], ("the legend takes room, else this row asks nothing", first, coloured)
    _panel(page, True)
    page.keyboard.press("Control+z")
    _wait(page, lambda: _seen(page)["at"] == first["at"] and page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color.type", P1) == "none", "the colour is taken back")
    page.wait_for_function(SETTLED, timeout=30000)
    _same_picture(first, _rest(page, "after the Undo"), "after the Undo")
    _panel(page, False)
    now = _rest(page, "the panel closed")
    _same_picture(first, now, "the panel closed")
    assert now["zoom"] == first["zoom"]


def test_an_undo_moves_the_plot_it_is_about_alone(world):  # noqa: F811
    page, _ = _zoomed(world, "a link", beside=True)
    _panel(page, True)
    first = _rest(page, "beside the panel")
    other = _seen(page, P2)
    _undone(page, first)
    page.wait_for_function(SETTLED, timeout=30000)
    _same_picture(first, _rest(page, "after the Undo"), "the plot that was undone")
    now = _seen(page, P2)
    _same_picture(other, now, "the plot nobody touched")
    assert now["zoom"] == other["zoom"]


def test_an_undo_of_a_zoom_shows_the_zoom_before_as_it_was(world):  # noqa: F811
    """Made without the panel, taken back beside it: another stored zoom, and its own centre and scale."""
    page, first = _zoomed(world)
    _panel(page, True)
    beside = _rest(page, "beside the panel")
    _drag(page, (.3, .3), (.6, .6))
    _wait(page, lambda: _seen(page)["at"] == first["at"] + 1 and _seen(page)["zoom"] != first["zoom"], "a second zoom")
    second = _rest(page, "the second zoom")
    assert abs(second["perPixel"][0]) < .8 * abs(first["perPixel"][0])
    page.keyboard.press("Control+z")
    _wait(page, lambda: _seen(page)["at"] == first["at"] and _seen(page)["zoom"] == first["zoom"], "one Undo")
    _same_picture(beside, _rest(page, "after the Undo"), "the first zoom beside the panel")
    page.keyboard.press("Control+Shift+z")
    _wait(page, lambda: _seen(page)["at"] == first["at"] + 1 and _seen(page)["zoom"] == second["zoom"], "one Redo")
    _same_picture(second, _rest(page, "after the Redo"), "the second zoom")


def test_a_step_onto_a_marked_cell_beside_the_panel_leaves_redo(world):  # noqa: F811
    """The mark is drawn by the step, and the page puts its ranges back after it: no zoom of the user's."""
    page, first = _zoomed(world)
    before, marked = _click_a_cell(page)
    _wait(page, lambda: _seen(page)["at"] == first["at"] + 1, "the cell has its entry")
    _rest(page, "a cell is marked")
    page.keyboard.press("Control+z")
    _wait(page, lambda: _seen(page)["at"] == first["at"] and page.evaluate(FOCUSED) == before, "the mark is taken back")
    _panel(page, True)
    page.keyboard.press("Control+Shift+z")
    _wait(page, lambda: _seen(page)["at"] == first["at"] + 1 and page.evaluate(FOCUSED) == marked, "the mark is there again")
    _rest(page, "after the Redo")
    page.keyboard.press("Control+z")
    _wait(page, lambda: _seen(page)["at"] == first["at"], "taken back once more")
    page.keyboard.press("Shift")
    now = _rest(page, "a key that changes nothing")
    assert (now["at"], now["redo"], now["zoom"]) == (first["at"], True, first["zoom"])
