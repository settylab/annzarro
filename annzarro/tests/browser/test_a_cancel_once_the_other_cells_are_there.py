"""Other cells are chosen, and Cancel is pressed when the page has them already and its panels still read for them: each panel that keeps
what it showed says "Loading canceled" and offers Load. By itself: Cancel at "Updating…" where the cells' names come fast and their values slowly.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more
engines (default chromium).
"""
import re

import pytest

from annzarro.tests.browser import test_large_refusal_clears as clears
from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import C, CELLS, G, KINDS, STORE, TABLE, _dialog, _open, _plot, _table, _until, _wait, page, server  # noqa: F401
from annzarro.tests.browser.test_large_refusal_clears import server as limited  # noqa: F401  (a fixture: large above 100 cells)
from annzarro.tests.browser import test_gene_table_group_stat as gene_tables
from annzarro.tests.browser.test_cell_gene_panel import served  # noqa: F401  (a fixture: a dataset with groups)
from annzarro.tests.browser.test_gene_plot_group_stat import G as OF_GROUPS, _plot as _gene_plot, _stat
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import start_open_dataset, wait_for_open, wait_until_settled

VALUES = ("/data/layer", "/data/obs?", "/data/obsm", "/data/var?")
LARGE = "cell-plot-L"
#: per panel, how many points or rows it shows; and the panels that say that their load was canceled
SHOWN = """(ids) => Object.fromEntries(ids.map((id) => { const tile = document.querySelector(`.tile[data-tile-id='${id}']`), gd = tile?.querySelector('.js-plotly-plot'), info = tile?.querySelector('.dataTables_info');
    if (info) return [id, Number(((info.textContent.match(/of ([0-9,]+)/) || [])[1] || '-1').replace(/,/g, ''))];
    const of = (t) => (Array.isArray(t.customdata) ? t.x.length : 0);
    return [id, gd && gd.data ? gd.data.reduce((n, t) => n + of(t), 0) || gd.data.reduce((n, t) => Math.max(n, (t.x || []).length), 0) : 0]; }))"""
SAY = """() => [...document.querySelectorAll('.tile')].filter((tile) => [...tile.querySelectorAll('.ps-tag[data-tag="cancelled"]')].some((e) => e.offsetParent)
    || tile.innerText.includes('Loading canceled')).map((tile) => tile.dataset.tileId).sort()"""
WAITS = ".ps-tag[data-tag='wait']"
NOW = "async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length"


def _view(page, server, views):  # noqa: F811
    page.goto(server[0])
    link = _open(page, server, views, store=STORE)
    page.goto("about:blank")
    page.goto(link)
    _wait(page, lambda: all(n > 0 for n in page.evaluate(SHOWN, list(views)).values()), "every panel is drawn")
    wait_until_settled(page)


def _choose(page, n):  # noqa: F811
    _dialog(page, n)
    page.click("#subset-apply")
    page.wait_for_selector(".modal-backdrop", state="detached")


def _held(page, urls):  # noqa: F811
    """Requests whose address matches are kept until the returned function is called; also the addresses kept so far."""
    kept, asked, state = [], [], {"open": False}

    def handler(route):
        asked.append(route.request.url)
        if state["open"]:
            route.continue_()
        else:
            kept.append(route)

    def release():
        state["open"] = True
        while kept:
            kept.pop(0).continue_()
    page.route(re.compile(urls), handler)
    return release, asked


def _hold_the_gene(page, number):  # noqa: F811
    """The values of one gene (a request names it by its number)."""
    return _held(page, rf"/data/layer/X\?(.*&)?cols={number}(&|$)")


def _press(page, button):
    """By the mouse; in a browser without graphics (WebGL) Plotly's message over a drawn plot takes the pointer, so there the page presses, and the log says so."""
    button.wait_for()
    if not page.locator(".no-webgl").filter(visible=True).count():
        return button.click()
    assert not page.evaluate("() => document.createElement('canvas').getContext('webgl')"), "the case: this browser has no graphics"
    button.evaluate("(one) => one.click()")
    print("NO WEBGL HERE: pressed by the page, not by the mouse")


def _press_cancel(page, tile):  # noqa: F811
    """The badge's Cancel, in a tile that waits for the change of cells alone: one that is drawn already, beside one that is not, or any before the cells land."""
    page.locator(f"{tile} {WAITS}").filter(visible=True).first.click()
    over = page.locator(".ps-pop[data-pop='wait']").filter(visible=True).first
    assert "Loading cells" in over.inner_text(), "the case: the change is among what it cancels"
    _press(page, over.locator("button").filter(has_text="Cancel").first)
    _wait(page, lambda: not page.locator(f"{tile} {WAITS}").filter(visible=True).count(), "the change has ended")


#: Cancel in the open badge, as soon as the page has the new cells (its own event says so): a panel's own load takes the badge over a quarter of a second later
AS_THEY_LAND = """async (n) => { const { DataManager } = await import('/static/js/data-manager.js'); window.__pressed = null;
    const press = () => { const over = [...document.querySelectorAll(".ps-pop[data-pop='wait']")].find((e) => e.offsetParent), button = over && [...over.querySelectorAll('button')].find((e) => e.textContent.trim() === 'Cancel');
        window.__pressed = button ? over.innerText : 'no Cancel'; if (button) button.click(); };
    document.addEventListener('cellsChanged', () => { if (DataManager.getCells().length === n) setTimeout(press, 0); }); }"""


def _canceled(page, tile, n=50, values=VALUES):  # noqa: F811
    """`n` cells are chosen and the badge of this tile is opened; the cells come, their values are held, and the change's Cancel is pressed in that moment.
    Returns what lets the values come. The moment comes about by itself where the user reaches for Cancel as the cells land."""
    release, _ = _held(page, "|".join(re.escape(one) for one in values))
    land, _ = _held(page, "/data/cells")
    _choose(page, n)
    page.locator(f".tile[data-tile-id='{tile}'] {WAITS}").filter(visible=True).first.click()
    page.locator(".ps-pop[data-pop='wait'] button").filter(has_text="Cancel").filter(visible=True).first.wait_for()
    page.evaluate(AS_THEY_LAND, n)
    land()
    _wait(page, lambda: page.evaluate("() => window.__pressed"), "Cancel is pressed as the cells land")
    assert "Loading cells" in page.evaluate("() => window.__pressed"), "the case: it is the change's own Cancel"
    return release


VIEWS = {"Cell Plot": C, "the plot whose Cancel is pressed": None, "Gene Plot": G, "Cell Table": TABLE[C], "large Cell Plot": LARGE}


def _shown_beside(page, server, limited, monkeypatch, panel):  # noqa: F811
    """The panel, and (but for the large one) another plot beside it, whose badge has the Cancel that is pressed."""
    if panel == LARGE:
        monkeypatch.setattr(clears, "Z_AXIS", None)
        page.goto(clears._link(limited, {"type": "obs", "key": "cell_type", "column": ""}, None))
        page.wait_for_function("(id) => !!document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)?.__isLarge", arg=panel, timeout=60000)
        wait_until_settled(page)
        return [panel], panel, 100
    if panel is None:
        _view(page, server, {C: KINDS[C]})
        return [C], C, 50
    beside = "cell-plot-B"
    views = {beside: KINDS[C]}
    if panel == G:
        views |= {G: {**_plot(server, G), "tableFilter": TABLE[G]}, TABLE[G]: _table(G)}
    else:
        views[panel] = KINDS[C] if panel == C else {"columns": _table(C)["columns"]}
    _view(page, server, views)
    return [beside, panel], beside, 50


OUT = {"Load": None, "Refresh": lambda page: page.click("#refresh-dataset"), "Undo": lambda page: page.click("#view-undo"), "other cells": lambda page: _choose(page, 100)}


@pytest.mark.parametrize("out", list(OUT))
@pytest.mark.parametrize("panel", list(VIEWS))
def test_each_panel_that_was_stopped_says_so_and_is_led_out(page, server, limited, monkeypatch, panel, out):  # noqa: F811
    stopped, at, n = _shown_beside(page, server, limited, monkeypatch, VIEWS[panel])
    before = page.evaluate(SHOWN, stopped)
    release = _canceled(page, at, n)
    _wait(page, lambda: page.evaluate(SAY) == sorted(stopped), "each panel that was stopped says that its load was canceled")
    release()
    expect_stays(lambda: page.evaluate(SAY) == sorted(stopped) and page.evaluate(SHOWN, stopped) == before, "what comes late does not draw, and the word stays", page=page, seconds=1)
    if out == "Load":
        for tile in stopped:
            page.locator(f".tile[data-tile-id='{tile}'] .ps-tag[data-tag='cancelled']").filter(visible=True).first.click()
            _press(page, page.locator(".ps-pop button").filter(has_text="Load").filter(visible=True).first)
            _wait(page, lambda tile=tile: tile not in page.evaluate(SAY), "Load reads again")
    else:
        OUT[out](page)
    _wait(page, lambda: page.evaluate(SAY) == [], "no panel says it any more")
    wait_until_settled(page)
    cells, shown = page.evaluate(NOW), page.evaluate(SHOWN, stopped)
    print("CELLS", cells, "SHOWN", shown)
    if stopped == [LARGE] and out == "Undo":      # large again: a trace for each group, as before the other cells
        assert cells == 200 and shown == before
    else:
        assert all(shown[tile] in (cells, cells + 1) for tile in stopped if tile != G), "every panel is of the page's cells (and the one in focus)"
    assert page.evaluate(SAY) == []


def test_panels_that_wait_for_a_groups_mean_go_on_to_that_of_the_new_cells(page, served):  # noqa: F811
    """The mean of a group colors a Gene Plot and is a column of a Gene Table: the Cancel does not stop it, so neither says that it was canceled."""
    view = {OF_GROUPS: _gene_plot(color=_stat(stat="mean")), gene_tables.TID: gene_tables._table([{"type": "var", "key": "gene_name", "column": ""}, gene_tables._column()]), gene_tables.GA: gene_tables._grouping()}
    both = [OF_GROUPS, gene_tables.TID]
    shows = """() => [[...document.querySelectorAll(".tile[data-tile-id='%s'] tbody tr")].map((r) => r.innerText), document.querySelector(".tile[data-tile-id='%s'] .js-plotly-plot").data.map((t) => JSON.stringify(t.marker && t.marker.color))]""" % (gene_tables.TID, OF_GROUPS)
    page.goto(gene_tables._url(served, both, view))
    _wait(page, lambda: all(n > 0 for n in page.evaluate(SHOWN, both).values()), "both are drawn")
    wait_until_settled(page)
    before = page.evaluate(shows)
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    n = int(page.locator("#subset-presets button[data-n]").first.get_attribute("data-n"))
    page.keyboard.press("Escape")
    page.wait_for_selector("#subset-modal", state="hidden")
    release = _canceled(page, OF_GROUPS, n, (*VALUES, "/data/cell_groups"))
    assert page.evaluate(shows)[1] == before[1], "the case: the new mean has not come"
    release()
    _wait(page, lambda: page.evaluate(shows)[1] != before[1], "the new mean colors the plot")
    wait_until_settled(page)
    seen = page.evaluate(shows)
    page.click("#refresh-dataset")
    wait_until_settled(page)
    assert page.evaluate(SAY) == [] and seen[0] != before[0] and seen[1] != before[1] and seen == page.evaluate(shows), "the means are of the cells chosen, as after a Refresh"


def test_of_six_plots_only_the_one_that_was_still_read_says_it(page, server):  # noqa: F811
    slow, *fast = [f"cell-plot-{k}" for k in "ABDEFH"]
    layer = {"type": "layer", "key": "X", "locked": True}
    _view(page, server, {slow: {**KINDS[C], "color": {**layer, "column": "GENE007"}}, **{one: {**KINDS[C], "color": {**layer, "column": "GENE004"}} for one in fast}})
    release, asked = _hold_the_gene(page, 7)
    _choose(page, 50)
    _until(page, CELLS, 50, "the case: the page has the new cells")
    _wait(page, lambda: all(n in (50, 51) for n in page.evaluate(SHOWN, fast).values()), "the case: five of them are drawn")
    assert asked and page.evaluate(SHOWN, [slow])[slow] not in (50, 51), "the case: one is still read"
    _press_cancel(page, f".tile[data-tile-id='{fast[-1]}']")
    _wait(page, lambda: page.evaluate(SAY) == [slow], "the one that was still read says so, and nobody else")
    release()
    wait_until_settled(page)
    assert page.evaluate(SAY) == [slow]


def test_a_plot_drawn_by_a_newer_load_meanwhile_does_not_say_it(page, server):  # noqa: F811
    """Beside a slow neighbor the user gives this plot another color, and it is drawn with it before the Cancel."""
    slow, plot = "cell-plot-A", "cell-plot-B"
    by = {**KINDS[C], "color": {"type": "layer", "key": "X", "column": "GENE007", "locked": True}}
    _view(page, server, {slow: by, plot: by})
    release, asked = _hold_the_gene(page, 7)
    _choose(page, 50)
    _until(page, CELLS, 50, "the case: the page has the new cells")
    page.select_option(f".tile[data-tile-id='{plot}'] .axis-type-select[data-axis='color']", "none")
    _wait(page, lambda: page.evaluate(SHOWN, [plot])[plot] in (50, 51), "the case: it is drawn with the new color")
    assert asked and page.evaluate(SHOWN, [slow])[slow] not in (50, 51), "the case: its neighbor is still read"
    _press_cancel(page, f".tile[data-tile-id='{plot}']")
    _wait(page, lambda: slow in page.evaluate(SAY), "the slow one says that its load was canceled")
    release()
    wait_until_settled(page)
    assert page.evaluate(SAY) == [slow] and page.evaluate(SHOWN, [plot])[plot] in (50, 51)


def test_panels_that_read_on_draw_the_new_cells(page, server):  # noqa: F811
    """A Cell Count and a Cell-Gene Plot are not stopped by it: they go on to the page's cells, and say nothing of a Cancel."""
    views = {C: KINDS[C], "cell-count-A": KINDS["cell-count-A"], "cell-gene-A": KINDS["cell-gene-A"]}
    seen = "() => ['cell-count-A', 'cell-gene-A'].map((id) => document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)?.data?.map((t) => JSON.stringify([t.y, t.x, t.marker && t.marker.color])))"
    _view(page, server, views)
    before = page.evaluate(seen)
    _choose(page, 50)
    wait_until_settled(page)
    due = page.evaluate(seen)
    assert before[0] != due[0] and before[1] != due[1], "the case: the other cells are seen in both"
    _view(page, server, views)
    release = _canceled(page, C)
    release()
    _wait(page, lambda: page.evaluate(seen) == due, "both are of the page's cells")
    assert page.evaluate(SAY) == [C]


@pytest.mark.parametrize("then", ["before the cells are there", "other cells chosen meanwhile", "Undo meanwhile", "a panel closed meanwhile", "another dataset meanwhile"])
def test_nobody_says_canceled_of_what_goes_on(page, server, then):  # noqa: F811
    panels = [C, "cell-plot-B", TABLE[C]]
    _view(page, server, {C: KINDS[C], "cell-plot-B": KINDS[C], TABLE[C]: {"columns": _table(C)["columns"]}})
    number = page.evaluate(NOW)
    if then.startswith("before"):
        release = hold(page, ("/data/cells",))
        _choose(page, 50)
        _press_cancel(page, ".tile")
    else:
        release = hold(page, VALUES)
        _choose(page, 50)
        _until(page, CELLS, 50, "the case: the page has the new cells")
        if then.startswith("Undo"):
            page.click("#view-undo")
        elif then.startswith("a panel"):
            page.evaluate("(id) => { window.PanelManager.closePanel(id); }", panels.pop())
            number = 50
        elif then.startswith("another"):
            start_open_dataset(page, str(server[1] / "fixture_small.zarr"))
        else:
            _choose(page, 100)
            number = 100
    expect_stays(lambda: page.evaluate(SAY) == [], "nobody says that a load was canceled", page=page, seconds=1)
    release()
    if then.startswith("another"):
        wait_for_open(page, "fixture_small.zarr")
        number = page.evaluate(NOW)
    _until(page, CELLS, number, "the cells that are due")
    wait_until_settled(page)
    _wait(page, lambda: all(n in (number, number + 1) for n in page.evaluate(SHOWN, panels).values()), "every panel is of them")
    assert page.evaluate(SAY) == []
