"""Other cells chosen while a view of the user's own still opens belong to that view: their entry of the history names it with them, so Undo, Redo and a reload keep both.

The page has no plots at that moment: a link or a panel set that names a focused cell waits for the cell's row before its plots are built, and here that answer
is held. An entry made then without a view lost the cells at the next Undo and Redo: every cell was shown.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser.subset_menu_helpers import PLOT, make_stores, open_dialog, open_view, row, tick_levels, wait_count, wait_preview
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.e2e.dsb_servers import Session, start
from annzarro.tests.ui_helpers import dataset_path, wait_until_settled

AT = "() => (history.state || {}).azIdx || 0"
SIZE = "(id) => { const plot = window.PanelManager.getPanel(id); return plot ? plot.getConfig().pointSize : null; }"
# the row of a cell is asked of the store as always; while the page has no plot, the answer waits for `letRows()`
HOLD_ROWS = """async () => { const { DataManager } = await import('/static/js/data-manager.js'), real = DataManager.locateCell, waits = [];
    window.rowsHeld = () => waits.length;
    window.letRows = () => { DataManager.locateCell = real; for (const go of waits.splice(0)) go(); };
    DataManager.locateCell = (...cell) => { const answer = real(...cell); if (document.querySelector('.tile[data-tile-id]')) return answer;
        answer.catch(() => {}); return new Promise((go) => { waits.push(() => go(answer)); }); }; }"""
IN_ADDRESS = """async (id) => { const D = await import('/static/js/utils/deeplink.js'), parts = D.parseDeepLinkLocation(window.location);
    const view = parts && parts.payload ? await D.decodeViewPayload(parts.payload) : null;
    if (!view) return null;
    const { subset, ...rest } = view, config = view.layout.panelConfigs[id];
    if (config.autoPointOpacity) delete config.pointOpacity;      // follows the number of cells
    return { size: config.pointSize, donors: JSON.stringify(subset ?? null).match(/donor_\\d/g) || [], rest: JSON.stringify(rest) }; }"""


def view():
    """One plot, its points of size 9."""
    umap = {axis: {"type": "obsm", "key": "X_umap", "column": str(i)} for i, axis in enumerate("xy")}
    return {PLOT: {"id": PLOT, "title": PLOT, **umap, "z": None, "color": {"type": "none", "key": "", "column": ""}, "pointSize": 9, "autoPointSize": False}}


def view_of(panels, **extra):
    return {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in panels], "controlState": {i: True for i in panels}, "panelConfigs": panels}, **extra}


def link(root, store, panels, **extra):
    enc = base64.urlsafe_b64encode(json.dumps(view_of(panels, **extra)).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("cells_while_opening")
    data = tmp / "data"
    data.mkdir()
    make_stores(data)
    base, proc = start(tmp, data)
    assert not base.endswith(":8798")
    yield base, str(data / "a.zarr"), str(data / "b.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.fixture
def page(server):
    s = Session(server[0], width=1400, height=900)
    try:
        open_view(s.page, server[0], server[1], "600")
        wait_until_settled(s.page)
        yield s.page
    finally:
        s.close()


def _open(page, server, how, store=None, **constants):
    """The user opens a view of one plot, its points of size 9."""
    base, a, _ = server
    panels = view()
    if how == "link":
        page.click("#btn-open-link")
        page.fill("#open-link-field", link(base, store or a, panels, constants=constants))
        page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=30000)
        page.click("#open-link-open")
    else:
        page.evaluate("(set) => { window.annzarroHeadless.open(set); }", {"name": "my set", "dataset": store or a, "view": view_of(panels, constants=constants)})


def _still_opens(page, server, how):
    """The view is asked for and has its entry, and its plot does not stand: the position of the entry of the view before."""
    first = page.evaluate(AT)
    page.evaluate(HOLD_ROWS)
    _open(page, server, how, focusedCell="c7")
    page.wait_for_function("(at) => window.rowsHeld() > 0 && history.state.azIdx === at && !document.querySelector('.tile[data-tile-id]')", arg=first + 1, timeout=30000)
    return first


def _choose(page, *donors, add=True, then=lambda: None):
    open_dialog(page)
    if add:
        page.click("#subset-add-condition")
        row(page).locator(".subset-col").select_option("donor")
    tick_levels(page, 0, on=list(donors))
    wait_preview(page, "pass the filter")
    then()
    page.click("#subset-apply")
    page.wait_for_selector("#subset-apply", state="hidden")


def _on(page, position):
    page.wait_for_function("(at) => ((history.state || {}).azIdx || 0) === at", arg=position, timeout=30000)


def _stands(page, size, cells):
    page.wait_for_function(f"([id, size]) => ({SIZE})(id) === size", arg=[PLOT, size], timeout=60000)
    wait_count(page, cells)
    wait_until_settled(page)


@pytest.mark.parametrize("how", ["link", "panel set"])
def test_undo_and_redo_bring_back_the_cells(page, server, how):
    first = _still_opens(page, server, how)
    _choose(page, "donor_1")
    _on(page, first + 2)
    named = page.evaluate(IN_ADDRESS, PLOT)
    assert named and named["size"] == 9 and named["donors"] == ["donor_1"], named
    for position in (first + 1, first):
        page.click("#view-undo")
        _on(page, position)
    page.evaluate("() => window.letRows()")
    _stands(page, 3, "600")
    page.click("#view-redo")
    _on(page, first + 1)
    _stands(page, 9, "600")
    page.click("#view-redo")
    _on(page, first + 2)
    _stands(page, 9, "100 of 600")
    expect_stays(lambda: page.evaluate(SIZE, PLOT) == 9 and page.inner_text("#cell-count").startswith("100 of 600"), "the view with their cells is the last one", page=page, seconds=2.0)


def test_a_reload_between_undo_and_redo_keeps_the_view_and_the_cells(page, server):
    first = _still_opens(page, server, "link")
    _choose(page, "donor_1")
    _on(page, first + 2)
    page.click("#view-undo")
    _on(page, first + 1)
    page.reload()
    _stands(page, 9, "600")
    page.click("#view-redo")
    _on(page, first + 2)
    _stands(page, 9, "100 of 600")


def test_two_choices_one_after_the_other_are_two_entries_and_the_last_is_on_screen(page, server):
    first = _still_opens(page, server, "link")
    _choose(page, "donor_1")
    _on(page, first + 2)
    _choose(page, "donor_2", add=False)
    _on(page, first + 3)
    page.evaluate("() => window.letRows()")
    _stands(page, 9, "200 of 600")
    page.click("#view-undo")
    _on(page, first + 2)
    _stands(page, 9, "100 of 600")
    page.click("#view-redo")
    _on(page, first + 3)
    _stands(page, 9, "200 of 600")


def _leaves(value, path=""):
    """A view's values by their path, whatever the order of its keys."""
    if isinstance(value, dict) and value:
        return {at: one for key, inner in value.items() for at, one in _leaves(inner, f"{path}/{key}").items()}
    return {path: value}


def _written(page):
    """What the address says once the page has written the view on screen in its own form (a link need not name the program), its focused gene and cell too, which come a moment after the plots."""
    def whole():
        said = page.evaluate(IN_ADDRESS, PLOT)
        return bool(said) and page.evaluate("""async () => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(window.location);
            const view = await deep.decodeViewPayload(link.payload), told = view.constants || {}, on = window.sessionManager.captureView().constants || {};
            return !!view.annzarro && ['focusedGene', 'focusedCell', 'cellRows'].every((one) => !!on.focusedGene && JSON.stringify(told[one] ?? null) === JSON.stringify(on[one] ?? null)); }""")
    _wait(page, whole, "the address has the view on screen, with its focus")
    return page.evaluate(IN_ADDRESS, PLOT)


def test_once_the_view_stands_its_entry_is_what_it_was_before(page, server):
    """The entry of the view with other cells, left to open in peace, says the same as that of the view alone, but for the cells."""
    first = _still_opens(page, server, "link")
    page.evaluate("() => window.letRows()")
    _stands(page, 9, "600")
    alone = _written(page)
    page.click("#view-undo")
    _stands(page, 3, "600")
    assert _still_opens(page, server, "link") == first
    _choose(page, "donor_1")
    _on(page, first + 2)
    page.evaluate("() => window.letRows()")
    _stands(page, 9, "100 of 600")
    chosen = _written(page)
    assert chosen["donors"] == ["donor_1"]
    a, b = _leaves(json.loads(alone["rest"])), _leaves(json.loads(chosen["rest"]))
    differ = {path: (a.get(path), b.get(path)) for path in {*a, *b} if path not in a or path not in b or a[path] != b[path]}
    assert not differ, f"alone and with other cells: {differ}"


@pytest.mark.parametrize("fails,told", [("**/api/v1/data/subset?*", "Cell subset not applied"), ("**/api/v1/data/**", "Cell subset not changed")])
def test_a_choice_that_fails_leaves_the_cells_on_screen_to_its_entry(page, server, fails, told):
    """The chosen cells cannot be read while the view still opens: the page says so, and Undo and Redo show what it showed. (No Cancel then: it stands on the plots.)"""
    first = _still_opens(page, server, "link")
    # from Apply on: the dialog counts the cells by the same address
    _choose(page, "donor_1", then=lambda: page.route(fails, lambda asked: asked.fulfill(status=500, json={"detail": "the disk"})))
    page.wait_for_selector(f".notification:has-text('{told}')", timeout=60000)
    page.unroute(fails)
    page.evaluate("() => window.letRows()")
    _stands(page, 9, "600")
    there = page.evaluate(AT)
    assert there == first + 2

    def told_right():
        named = page.evaluate(IN_ADDRESS, PLOT) or {}
        return named.get("donors") == [] and named.get("size") == 9
    _wait(page, told_right, "written once more now that the view stands (0.4 to 3 s): the entry names no cells that never came", timeout=5)
    expect_stays(told_right, "and it stays so", page=page, seconds=2.0)
    page.click("#view-undo")
    _on(page, there - 1)
    page.click("#view-redo")
    _on(page, there)
    _stands(page, 9, "600")


def test_a_view_that_could_not_be_opened_after_all_leaves_the_choice_and_its_own_entry(page, server):
    """A panel set of another dataset, whose path in the listing comes late; the user chooses cells of the open one, and the other cannot be read."""
    first = page.evaluate(AT)
    page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js'), real = DataManager.loadDatasets; let go;
        const gate = new Promise((open) => { go = open; });
        window.letList = () => { DataManager.loadDatasets = real; go(); };
        window.listAsked = () => asked; let asked = 0;
        DataManager.loadDatasets = async (...how) => { if (((history.state || {}).azIdx || 0) > %d) { asked += 1; await gate; } return real(...how); }; }""" % first)
    _open(page, server, "panel set", store=server[2])
    page.wait_for_function("(at) => history.state.azIdx === at && window.listAsked() > 0", arg=first + 1, timeout=30000)
    _choose(page, "donor_1")
    _on(page, first + 2)
    page.route(lambda url: "b.zarr" in url and "/api/" in url, lambda asked: asked.fulfill(status=500, body='{"error": "the disk"}', content_type="application/json"))
    page.evaluate("() => window.letList()")
    page.wait_for_selector(".notification", timeout=60000)
    _stands(page, 3, "100 of 600")
    assert page.evaluate(AT) == first + 2, "their choice is the entry on screen"
    named = page.evaluate(IN_ADDRESS, PLOT)
    assert named and named["size"] == 3 and named["donors"] == ["donor_1"], named
    # the entry of the set that did not open lies below theirs: Undo tries it once more, and as it fails again its view is shown without data, with a notice, as
    # after any step to a dataset that is gone; Redo from there is their view with their cells again
    page.click("#view-undo")
    _on(page, first + 1)
    page.wait_for_selector(".notification:has-text('b.zarr')", timeout=60000)
    page.wait_for_function("() => document.getElementById('view-redo').getAttribute('aria-disabled') !== 'true'", timeout=30000)
    page.click("#view-redo")
    _on(page, first + 2)
    _stands(page, 3, "100 of 600")
    assert dataset_path(page) == server[1]
