"""Undo, Redo, Back: a step that lands while the view of the step before it still reads its cells shows its own view at once, not when those cells have come. What the store
brings later changes nothing, and a plot that both views share has its points. It comes about by itself on a store that answers slowly, when Undo is pressed twice.

A real server; the reads of a column are held by the browser until they are let go. A reload before the steps: the page has none of the columns yet.
"""
import base64
import json

import pytest

from annzarro.tests.browser.test_plot_options import A, B, DRAWN, _cfgs, _link, page, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_view_undo import Park, _paste_link
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

AT_ONCE = 10            # seconds: the cells are held far longer
LEIDEN = {"type": "obs", "key": "leiden", "column": ""}
PLAIN = {"type": "none", "key": "", "column": ""}
CHANGE = """([id, change]) => { window.PanelManager.getPanel(id).updateConfig(change); document.dispatchEvent(new Event('change', { bubbles: true })); return window.PanelManager.getPanel(id).refreshPlot(); }"""
#: per plot its colour, its size, and what is drawn: the points, and whether each has a value of its own for its colour
SEEN = """(ids) => ({ at: (history.state || {}).azIdx || 0, entries: navigation.entries().length, redo: document.getElementById('view-redo').getAttribute('aria-disabled') !== 'true',
    failed: document.body.textContent.includes('View not restored'),
    plots: ids.map((id) => { const p = window.PanelManager.getPanel(id), c = p && p.getConfig(), gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), traces = ((gd && gd.data) || []).filter((t) => t.x && t.x.length > 1);
        return c && { colour: (c.color || {}).key || null, size: c.fontSize ?? null, points: traces.reduce((n, t) => n + t.x.length, 0), byNumber: traces.some((t) => t.marker && t.marker.color && typeof t.marker.color !== 'string' && t.marker.color.length > 1) }; }) })"""


MARK = "(id) => { document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).__stood = true; }"
MARKED = "(id) => !!document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).__stood"
#: two cells of the dataset that are not among the cells shown
NOT_SHOWN = """async () => { const { DataManager } = await import('/static/js/data-manager.js'); const shown = new Set(DataManager.getCells()); return [...Array(200).keys()].map((i) => `cell_${String(i).padStart(4, '0')}`).filter((name) => !shown.has(name)).slice(0, 2); }"""
FOCUSED = "async () => (await import('/static/js/data-manager.js')).DataManager.getFocusedCell()"


def _seen(page):  # noqa: F811
    return page.evaluate(SEEN, [A, B])


def _step(page, pid, change):  # noqa: F811
    at = _seen(page)["at"]
    page.keyboard.press("Shift")
    page.evaluate(CHANGE, [pid, change])
    _wait(page, lambda: _seen(page)["at"] == at + 1, "the change has its entry")
    wait_until_settled(page)


def _three_views(page, server):  # noqa: F811
    """Plot A without a colour, coloured by `leiden`, and without one again; each view has another text size. On the last one, after a reload."""
    page.goto(_link(server, _cfgs({"color": PLAIN, "fontSize": 11}, {"color": PLAIN})))
    for pid in (A, B):
        page.wait_for_function(DRAWN, arg=pid, timeout=60000)
    page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30000)
    wait_until_settled(page)
    _step(page, A, {"color": LEIDEN, "fontSize": 17})
    _step(page, A, {"color": PLAIN, "fontSize": 21})
    return _seen(page)


def _again(page):  # noqa: F811
    page.reload()
    for pid in (A, B):
        page.wait_for_function(DRAWN, arg=pid, timeout=60000)
    page.wait_for_function("() => document.getElementById('view-undo').getAttribute('aria-disabled') !== 'true'", timeout=30000)


def _nothing_more(page, stands, why):  # noqa: F811
    """No entry and no other view: not by itself, not by a key, not by a click beside the plots."""
    for act in (lambda: None, lambda: page.keyboard.press("Shift"), lambda: page.mouse.click(700, 6)):
        act()
        expect_stays(lambda: _seen(page) == stands, f"{why}: no event tells", page=page, seconds=4, interval=0.25)


def _with_cells(server, plot, subset, **constants):  # noqa: F811
    """A link to the two plots with other cells."""
    head, view = _link(server, _cfgs(plot, {"color": PLAIN})).split("#view=")
    view = {**json.loads(base64.urlsafe_b64decode(view + "=" * (-len(view) % 4))), "subset": subset, **({"constants": constants} if constants else {})}
    return f"{head}#view={base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip('=')}"


def _open(page, link):  # noqa: F811
    _paste_link(page, link)
    page.click("#open-link-open")


def _shows(page, size, colour, at, points=200):  # noqa: F811
    now = _seen(page)
    a = now["plots"][0]
    return a and now["at"] == at and (a["size"], a["colour"], a["points"]) == (size, colour, points) and not now["failed"]


@pytest.mark.parametrize("apart", [0, 1.5], ids=["at once", "a moment later"])
@pytest.mark.parametrize("then", ["Undo", "Redo", "Back", "Forward"])
def test_the_view_of_the_later_step_stands_at_once(page, server, then, apart):  # noqa: F811
    last = _three_views(page, server)
    _again(page)
    page.evaluate(MARK, B)
    park = Park(page, lambda url: "leiden" in url and "/data/" in url)
    page.click("#view-undo")
    _wait(page, lambda: park.seen, "the view between reads its colour")
    if apart:
        expect_stays(lambda: _seen(page)["at"] == last["at"] - 1, "the reads are held by this test", page=page, seconds=apart, interval=0.25)
    {"Undo": lambda: page.click("#view-undo"), "Redo": lambda: page.click("#view-redo"), "Back": lambda: page.evaluate("() => history.back()"), "Forward": lambda: page.evaluate("() => history.forward()")}[then]()
    size, at = (11, last["at"] - 2) if then in ("Undo", "Back") else (21, last["at"])
    try:
        _wait(page, lambda: _shows(page, size, None, at), "the later view", timeout=AT_ONCE)
    except AssertionError:
        raise AssertionError(f"the view of the later step stands at once: {AT_ONCE} s after it there is still {json.dumps(_seen(page))}") from None
    park.release()
    wait_until_settled(page)
    stands = _seen(page)
    assert _shows(page, size, None, at) and stands["entries"] == last["entries"], stands
    _nothing_more(page, stands, "the later view")
    assert page.evaluate(MARKED, B), "the other plot, alike in every view and drawn, was built anew"
    if then in ("Undo", "Back"):
        page.click("#view-redo")
        _wait(page, lambda: _shows(page, 17, "leiden", last["at"] - 1), "Redo brings the view between, with its colour")


def test_a_change_while_the_cells_of_the_step_before_are_still_out_has_its_entry(page, server):  # noqa: F811
    """The step has ended: nothing on screen still reads."""
    last = _three_views(page, server)
    _again(page)
    park = Park(page, lambda url: "leiden" in url and "/data/" in url)
    page.click("#view-undo")
    _wait(page, lambda: park.seen, "the view between reads its colour")
    page.click("#view-undo")
    _wait(page, lambda: _shows(page, 11, None, last["at"] - 2), "the later view", timeout=AT_ONCE)
    page.keyboard.press("Shift")
    page.evaluate(CHANGE, [A, {"fontSize": 19}])
    _wait(page, lambda: _shows(page, 19, None, last["at"] - 1), "the change has its entry, the cells still out", timeout=AT_ONCE)
    page.click("#view-undo")
    _wait(page, lambda: _shows(page, 11, None, last["at"] - 2), "one Undo takes it back", timeout=AT_ONCE)
    park.release()
    wait_until_settled(page)
    page.click("#view-redo")
    _wait(page, lambda: _shows(page, 19, None, last["at"] - 1), "Redo brings it")


@pytest.mark.parametrize("steps", ["two Undos", "three Undos"])
def test_a_plot_that_both_views_share_and_that_still_reads_has_its_points(page, server, steps):  # noqa: F811
    """The first Undo brings B coloured by a number, sizing its points itself, as every view before it has it: it reads on under the later steps, and what it fills in
    once it is drawn is no change of the user's."""
    _three_views(page, server)
    _step(page, B, {"color": {"type": "obs", "key": "total_counts", "column": ""}, "autoPointSize": True})
    _step(page, A, {"color": LEIDEN, "fontSize": 23})
    _step(page, A, {"color": PLAIN, "fontSize": 25})
    _step(page, B, {"color": PLAIN})
    last = _seen(page)
    _again(page)
    park = Park(page, lambda url: ("leiden" in url or "total_counts" in url) and "/data/" in url)
    page.click("#view-undo")
    _wait(page, lambda: any("total_counts" in url for url in park.seen), "the other plot reads")
    page.click("#view-undo")
    _wait(page, lambda: any("leiden" in url for url in park.seen), "the second view reads its colour, the other plot still reads")
    size, colour, at = 23, "leiden", last["at"] - 2
    if steps == "three Undos":
        size, colour, at = 21, None, last["at"] - 3
        page.click("#view-undo")
        _wait(page, lambda: _shows(page, size, colour, at), "the third view stands at once", timeout=AT_ONCE)
    park.release()
    _wait(page, lambda: _shows(page, size, colour, at) and (_seen(page)["plots"][1] or {}).get("points") == 200 and _seen(page)["plots"][1]["byNumber"], "the other plot has its points and their colours")
    wait_until_settled(page)
    stands = _seen(page)
    assert stands["entries"] == last["entries"] and stands["redo"], stands
    _nothing_more(page, stands, "every plot is drawn")
    page.click("#view-redo")
    _wait(page, lambda: _shows(page, *((25, None) if steps == "two Undos" else (23, "leiden")), at + 1), "Redo goes on")


def test_a_step_onto_other_cells_does_not_wait_either(page, server):  # noqa: F811
    """The view between shows fewer cells: it opens as a link does, and is ended with its reads."""
    last = _three_views(page, server)
    _open(page, _with_cells(server, {"color": LEIDEN, "fontSize": 18}, {"n": 50, "seed": 1, "part": 0}))
    _wait(page, lambda: _shows(page, 18, "leiden", last["at"] + 1, 50), "a link with 50 cells")
    wait_until_settled(page)
    _open(page, _with_cells(server, {"color": PLAIN, "fontSize": 25}, None))
    _wait(page, lambda: _shows(page, 25, None, last["at"] + 2), "a link with every cell")
    wait_until_settled(page)
    _again(page)
    park = Park(page, lambda url: "leiden" in url and "/data/" in url)
    page.click("#view-undo")
    _wait(page, lambda: park.seen, "the 50 cells read their colour")
    page.click("#view-undo")
    _wait(page, lambda: _shows(page, 21, None, last["at"]), "the view before the links, every cell, at once", timeout=AT_ONCE)
    park.release()
    wait_until_settled(page)
    _nothing_more(page, _seen(page), "the later view")


def test_a_view_of_other_cells_left_before_its_plots_are_built_leaves_nothing_behind(page, server):  # noqa: F811
    """The view between waits for where its focused cell is: its 50 cells are in, its plots are not. The later view has those cells too, the settings on screen, and another
    focused cell: every plot shows the 50, and the cell of the view left is not marked later."""
    some = {"n": 50, "seed": 1, "part": 0}
    page.goto(_with_cells(server, {"color": PLAIN, "fontSize": 11}, some))
    _wait(page, lambda: (_seen(page)["plots"][0] or {}).get("points") == 50, "50 cells")
    wait_until_settled(page)
    mine, other = page.evaluate(NOT_SHOWN)
    at = _seen(page)["at"]
    for size, cell, subset, points in ((11, mine, some, 50), (17, other, some, 50), (11, mine, None, 200)):
        _open(page, _with_cells(server, {"color": PLAIN, "fontSize": size}, subset, focusedCell=cell))
        at += 1
        _wait(page, lambda: _shows(page, size, None, at, points) and page.evaluate(FOCUSED) == cell, f"a link: {points} cells, size {size}, {cell}")
        wait_until_settled(page)
    entries = _seen(page)["entries"]
    _again(page)
    park = Park(page, lambda url: f"q={other}&" in url or "_index" in url and "dataset_rows" in url)
    page.click("#view-undo")
    _wait(page, lambda: park.seen, "the view between asks where its cell is")
    page.click("#view-undo")

    def later():
        return _shows(page, 11, None, at - 2, 50) and _seen(page)["plots"][1]["points"] == 50 and page.evaluate(FOCUSED) == mine
    try:
        _wait(page, later, "the later view", timeout=AT_ONCE)
    except AssertionError:
        raise AssertionError(f"every plot shows the 50 cells of the later view, and its cell {mine}: {page.evaluate(FOCUSED)}, {json.dumps(_seen(page))}") from None
    expect_stays(later, "the later step has ended before the look-up is let go", page=page, seconds=2, interval=0.25)
    park.release()
    expect_stays(later, "the cell of the view left is looked up now and is not marked", page=page, seconds=4, interval=0.25)
    stands = _seen(page)
    assert stands["entries"] == entries and stands["redo"], stands
    _nothing_more(page, stands, "the later view")
    assert later(), page.evaluate(FOCUSED)
