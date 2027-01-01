"""The Cancel of what a panel waits for, pressed by the mouse where it stands: nothing is scrolled into sight for the user.

Where a panel has drawn nothing yet, its line with "Updating…" is floated at the corner of the tile; a table's stands at the end of its info line. The user opens a
link whose values are slow and asks for other cells meanwhile, or opens a table whose score is being computed. This moment comes about by itself on a slow disk.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import re

import pytest

from annzarro.tests.browser import test_gene_score_tables as tables
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import C, CELLS, G, KINDS, LOADS, STORE, TABLE, _dialog, _open, _until, _table, _wait, hold, page, server  # noqa: F401
from annzarro.tests.browser.test_gene_score_plots import _served, _sig, _url

#: where the first button in sight stands, whether that place is in the window, and what a press there would meet
PLACE = """([tile, inside, words]) => { const b = [...document.querySelectorAll(`.tile[data-tile-id='${tile}'] ${inside}`)].find((e) => e.offsetParent && e.textContent.includes(words)); if (!b) return null;
    const r = b.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2, hit = document.elementFromPoint(x, y), own = b.closest('.tile').getBoundingClientRect();
    return { x, y, met: !!hit && (hit === b || b.contains(hit)), whole: r.left >= Math.max(0, own.left) - 1 && r.right <= Math.min(innerWidth, own.right) + 1 && r.top >= 0 && r.bottom <= innerHeight + 1,
             at: [r.left, r.right, r.top, r.bottom].map(Math.round), tile: [own.left, own.right].map(Math.round), under: r.bottom > innerHeight, over: hit && (hit.closest('.tile')?.dataset.tileId || hit.id || hit.className) }; }"""
#: whether a panel still says that other cells are read
CHANGING = """() => [...document.querySelectorAll('.ps-tag[data-tag="wait"]')].some((e) => e.offsetParent && e.title.includes('Loading cells'))"""
TILES = {"alone": (1400, False), "beside another": (1400, True), "narrow, beside another": (900, True), "390 px": (390, False)}


@pytest.fixture(scope="module")
def scored(tmp_path_factory):
    proc, root, store = _served(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


def _press(page, tile, inside, words):  # noqa: F811
    """By the mouse, at the middle of the button, as it stands. Where the panel goes on below the window's edge the user turns the wheel until the button is there."""
    _wait(page, lambda: page.evaluate(PLACE, [tile, inside, words]), f"the case: {words!r} is offered")
    page.mouse.move(page.viewport_size["width"] / 2, 600)

    seen = []

    def there():       # and stands still: a browser may still be scrolling as the wheel has long been turned, and nobody aims at what moves
        seen.append(page.evaluate(PLACE, [tile, inside, words]))
        if seen[-1]["under"]:
            page.mouse.wheel(0, 60)
        return not seen[-1]["under"] and len(seen) >= 30 and all(one == seen[-1] for one in seen[-30:])
    _wait(page, there, f"the case: the wheel brings {words!r} up")
    at = seen[-1]
    assert at["met"] and at["whole"], f"the button {words!r} stands in the window, in its own tile, and a press there meets it: {at}"
    page.mouse.click(at["x"], at["y"])


@pytest.mark.parametrize("tiles", list(TILES))
@pytest.mark.parametrize("panel", [C, TABLE[C]], ids=["a plot", "a table"])
def test_other_cells_are_given_up_by_the_mouse_while_a_panel_loads(page, server, panel, tiles):  # noqa: F811
    width, more = TILES[tiles]
    view = KINDS[C] if panel == C else {"columns": _table(C)["columns"]}      # without its filter: the rows stand while the column is read
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(server[0])
    link = _open(page, server, {panel: view, **({G: KINDS[G]} if more else {})}, store=STORE)
    page.goto("about:blank")
    release = hold(page, ("/data/layer", "/data/obs?", "/data/obsm"))
    page.goto(link)
    _until(page, "async () => (await import('/static/js/data-manager.js')).DataManager.getCells()?.length > 0", None, "the dataset is open")
    if panel == C:
        _until(page, LOADS, C, "the case: the plot loads")
    else:
        page.wait_for_selector(f".tile[data-tile-id='{panel}'] .dataTables_info", state="visible")
    number, asked = page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length"), []
    page.route("**/data/cells*", lambda route: asked.append(route))
    _dialog(page, 50)
    page.click("#subset-apply")
    _wait(page, lambda: asked, "the case: the new cells are asked for")
    page.wait_for_selector("#subset-apply", state="hidden")
    page.wait_for_selector(".modal-backdrop", state="detached")       # the dialog has faded: nothing of it takes the pointer
    _press(page, panel, ".ps-tag[data-tag='wait']", "Updating")
    _press(page, panel, ".ps-pop button", "Cancel")
    _wait(page, lambda: not page.evaluate(CHANGING), "the change has ended")
    page.unroute("**/data/cells*")
    release()
    _until(page, CELLS, number, "the cells of before are the ones shown")


@pytest.mark.parametrize("tiles", list(TILES))
def test_a_tables_score_is_given_up_by_the_mouse(page, scored, tiles):  # noqa: F811
    width, more = TILES[tiles]
    page.set_viewport_size({"width": width, "height": 900})
    held = []

    def compute(route):
        return route.continue_() if (route.request.post_data_json or {}).get("estimate_only") else held.append(route)
    page.route(re.compile("/data/gene_score"), compute)
    name, plot = tables._plot()
    page.goto(_url(scored, [tables.TID] + ([name] if more else []), {tables.TID: tables._table(columns=(tables.OBS, tables.SCORE_COL)), name: plot, tables.SIG: _sig()}))
    _wait(page, lambda: held, "the case: the score is being computed")
    _press(page, tables.TID, ".ps-tag[data-tag='wait']", "Updating")
    _press(page, tables.TID, ".ps-pop button", "Cancel")
    _wait(page, lambda: page.evaluate(PLACE, [tables.TID, ".ps-tag[data-tag='wait']", "Updating"]) is None, "nothing is waited for any more")
