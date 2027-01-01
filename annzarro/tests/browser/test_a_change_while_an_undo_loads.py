"""What the user changes while the view of an Undo or a Redo still reads its cells has an entry of its own: a reload or the next step does not lose it.
This comes about by itself on every store that is slower than the user's next act.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser.loading_helpers import make_link, start_server
from annzarro.tests.browser.subset_menu_helpers import open_dialog, row
from annzarro.tests.browser.test_plot_options import _menu
from annzarro.tests.browser.test_view_undo import AZ_IDX, _paste_link, _session, server  # noqa: F401  (`server` is a fixture)
from annzarro.tests.browser.waits import _wait, expect_stays

A, TABLE = "cell-plot-A", "cell-table-C"
FILTER = {"logic": "AND", "criteria": [{"condition": ">", "data": "total_counts", "origData": "obs_total_counts_main", "type": "num", "value": ["1"]}]}
#: the size and colour of A and the table's filter on screen
LOOK = """([a, t]) => { const c = window.sessionManager.captureView().layout.panelConfigs, plot = c[a] || {}, table = c[t] || {};
    return [plot.pointSize ?? null, (plot.color || {}).key ?? null, ((table.searchBuilderConfig || {}).criteria || []).length]; }"""
#: the same of the entry the page stands on, as a reload would open it; null where the address holds no view
WRITTEN = """async ([a, t]) => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(window.location);
    if (!link || !link.payload) return null;
    const c = (await deep.decodeViewPayload(link.payload)).layout.panelConfigs, plot = c[a] || {}, table = c[t] || {};
    return [plot.pointSize ?? null, (plot.color || {}).key ?? null, ((table.searchBuilderConfig || {}).criteria || []).length]; }"""
RESIZE = """(a) => { window.PanelManager.getPanel(a).updateConfig({ pointSize: 5.43, autoPointSize: false }); document.dispatchEvent(new Event('change', { bubbles: true })); }"""
OPENED, CHANGED = [9, "leiden", 1], [5.43, "leiden", 1]


def _own(root, store, more=None, beside=None, colour="leiden"):  # noqa: F811
    """A view of the user's: another size and colour, and a table with a filter. A `focus` in `more` or `beside` is the focused gene of the view."""
    more, beside = dict(more or {}), beside and dict(beside)
    focus = more.pop("focus", None) or (beside and beside.pop("focus", None))
    head, payload = make_link(root, store).split("#view=")
    view = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    configs = view["layout"]["panelConfigs"]
    configs[A].update(pointSize=9, autoPointSize=False, color={"type": "obs", "key": colour, "column": ""}, **more)
    if focus:
        view["constants"] = {"focusedGene": focus}
    if beside is not None:
        view["layout"]["hierarchy"].append({"type": "tile", "id": BESIDE, "controlsVisible": True})
        view["layout"]["controlState"][BESIDE] = True
        configs[BESIDE] = {"id": BESIDE, "title": "Beside", **beside}
    configs[TABLE].update(columns=[{"type": "obs", "key": "total_counts", "column": ""}], searchBuilderConfig=FILTER)
    return head, view


def _opened(page, root, store, how, more=None, beside=None, colour="leiden"):  # noqa: F811
    """The view is open and its panels stand; the colour's cells are out. Returns what lets them come, and the entry before."""
    held, holds, before = [], [True], page.evaluate(AZ_IDX)
    page.route(lambda url: "/api/v1/data/" in url and colour in urllib.parse.unquote(url), lambda route: held.append(route) if holds[0] else route.fallback())
    head, view = _own(root, store, more, beside, colour)
    if how == "a link":
        _paste_link(page, head + "#view=" + base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("="))
        page.click("#open-link-open")
    else:
        page.evaluate("(set) => { window.sessionManager.loadSessionDocument(set); }",
                      {"name": "own", "dataset": str(store), "datasetName": store.name, "timestamp": "2026-01-01T00:00:00Z", "panelConfigs": {}, "view": view})
    page.wait_for_function("(a) => { const p = window.PanelManager.getPanel(a); return !!p && p.getConfig().pointSize === 9; }", arg=A, timeout=30000)
    _wait(page, lambda: held, "the colour's cells are asked for")
    assert page.evaluate(AZ_IDX) == before + 1

    def come():
        holds[0] = False
        for route in held:
            try:
                route.fallback()
            except Exception:  # noqa: BLE001  (a read the page has given up)
                pass
        held.clear()
    return come, before


@pytest.fixture
def small(server):  # noqa: F811
    root, data = server
    pw, browser, page, errors = _session(root, data / "fixture_small.zarr")
    yield root, data, page
    page.unroute_all(behavior="ignoreErrors")
    browser.close()
    pw.stop()
    assert errors == [], errors


def _look(page):  # noqa: F811
    return page.evaluate(LOOK, [A, TABLE])


def _written(page):  # noqa: F811
    return page.evaluate(WRITTEN, [A, TABLE])


#: a step ends late: after the whole layout is there (the default), or after `replacePanel`, by which a step puts in the one plot whose settings differ
LATE_END = """(given) => { const what = given || 'restoreLayout', own = window.PanelManager[what]; window.__azOver = false;
    window.PanelManager[what] = async (...args) => { const made = await own(...args); window.__azHeld = true;
        while (!window.__azOver) await new Promise((r) => setTimeout(r, 30)); window.PanelManager[what] = own; return made; }; }"""


def _undone_to_the_own_view(page, root, data, more=None, colour="leiden", late=None):  # noqa: F811
    """Two entries: the user's view (size 9, by `colour`) and one by cell_type after it. One Undo has come to the first, whose cells are out.
    `late`: what that Undo does last ends late, as LATE_END has it."""
    come, before = _opened(page, root, data / "fixture_small.zarr", "a link", more, colour=colour)
    come()
    _wait(page, lambda: page.evaluate("() => !window.sessionManager.restoreMarker()"), "the view has loaded")
    page.evaluate("""(a) => { window.PanelManager.getPanel(a).updateConfig({ color: { type: 'obs', key: 'cell_type', column: '' } }); document.dispatchEvent(new Event('change', { bubbles: true })); }""", A)
    _wait(page, lambda: page.evaluate(AZ_IDX) == before + 2 and (_written(page) or [])[1:2] == ["cell_type"], "another colour, an entry of its own")
    page.unroute_all(behavior="ignoreErrors")
    page.evaluate("async () => { const m = await import('/static/js/data-manager.js'); if (m.DataManager.clearCache) m.DataManager.clearCache(); }")
    held, holds = [], [True]
    page.route(lambda url: "/api/v1/data/" in url and colour in urllib.parse.unquote(url), lambda route: held.append(route) if holds[0] else route.fallback())
    if late:
        page.evaluate(LATE_END, late)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == before + 1 and _look(page) == [9, colour, 1], "one Undo: the user's view stands")
    _wait(page, lambda: held, "its cells are asked for")

    def drawn(over=True):
        holds[0] = False
        while held:
            held.pop().fallback()
        if not over:
            return
        _wait(page, lambda: page.evaluate("() => !window.sessionManager.restoreMarker()"), "the view has loaded")
    return drawn, before + 1


@pytest.mark.parametrize("then", ["Undo and Redo", "a reload"])
def test_what_is_changed_while_the_view_of_an_undo_loads_has_its_own_entry(small, then):
    """This moment comes about by itself on every store that is slower than the user's next act."""
    root, data, page = small
    drawn, own = _undone_to_the_own_view(page, root, data)
    page.evaluate(RESIZE, A)
    drawn()
    _wait(page, lambda: page.evaluate(AZ_IDX) == own + 1 and _written(page) == CHANGED, "the change is in the address, after the view the Undo came to")
    expect_stays(lambda: page.evaluate(AZ_IDX) == own + 1 and _written(page) == CHANGED, "one change makes one entry", page=page, seconds=2.0)
    if then == "a reload":
        page.reload()
        _wait(page, lambda: page.evaluate("(a) => !!window.sessionManager && !!window.PanelManager && !!window.PanelManager.getPanel(a)", A) and _look(page) == CHANGED, "the page opens with it")
        return
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == own and _look(page) == OPENED, "one Undo: the view as it was, not written over")
    page.wait_for_function("() => document.getElementById('view-redo').getAttribute('aria-disabled') !== 'true'", timeout=20000)
    page.click("#view-redo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == own + 1 and _look(page) == CHANGED, "Redo: the change")


#: the x axis of A on screen, of the entry the page stands on, and whether A is drawn as a large plot
AXIS = "(a) => window.PanelManager.getPanel(a).getConfig().x.column"
AXIS_WRITTEN = """async (a) => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(window.location);
    return link && link.payload ? (await deep.decodeViewPayload(link.payload)).layout.panelConfigs[a].x.column : null; }"""
IS_LARGE = "(a) => !!document.querySelector(`.tile[data-tile-id='${a}'] .js-plotly-plot`).__isLarge"


@pytest.fixture(params=["a regular plot", "a large plot"])
def sized(request, tmp_path_factory):
    large = request.param == "a large plot"
    root, proc, data = start_server(tmp_path_factory, config="ui:\n  defaults:\n    large_plot_points: 50\n" if large else None)
    pw = browser = None
    try:
        pw, browser, page, errors = _session(root, data / "fixture_small.zarr")
        assert page.evaluate(IS_LARGE, A) == large, "the case: the size of the plot"
        yield root, data, page
        page.unroute_all(behavior="ignoreErrors")
        assert errors == [], errors
    finally:
        if browser:
            browser.close()
            pw.stop()
        proc.terminate()
        proc.wait(10)


@pytest.mark.parametrize("then", ["Undo and Redo", "a reload"])
def test_an_axis_chosen_while_the_view_of_an_undo_loads_has_its_own_entry(sized, then):
    """The user presses Undo and chooses another axis in the plot's own controls before it is drawn. This moment comes about by itself on
    every store that is slower than the user's next act."""
    root, data, page = sized
    drawn, own = _undone_to_the_own_view(page, root, data)
    was = page.evaluate(AXIS, A)
    page.locator(f".tile[data-tile-id='{A}'] .axis-column-select[data-axis='x']").select_option("1")
    assert was == "0" and page.evaluate(AXIS, A) == "1", "the case: another axis on screen, the plot not drawn yet"
    drawn()
    _wait(page, lambda: page.evaluate(AXIS_WRITTEN, A) == "1" and page.evaluate(AZ_IDX) == own + 1, "AT THE QUESTION: the axis is in the address, after the view the Undo came to")
    if then == "a reload":
        page.reload()
        _wait(page, lambda: page.evaluate("(a) => !!window.sessionManager && !!window.PanelManager && !!window.PanelManager.getPanel(a)", A) and page.evaluate(AXIS, A) == "1", "the page opens with it")
        return
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == own and page.evaluate(AXIS, A) == "0" and page.evaluate(AXIS_WRITTEN, A) == "0", "one Undo: the view as it was")
    page.wait_for_function("() => document.getElementById('view-redo').getAttribute('aria-disabled') !== 'true'", timeout=20000)
    page.click("#view-redo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == own + 1 and page.evaluate(AXIS, A) == "1", "Redo: the axis")


def test_a_log_scale_switched_on_while_the_view_of_an_undo_loads_has_its_own_entry(small):
    """As the axis, and the entry names no scale. The page shows the switch once the plot's colors are read: so it is pressed while the plot is there and
    the Undo not over, which comes about by itself where the Undo changes a second plot that loads longer."""
    root, data, page = small
    drawn, own = _undone_to_the_own_view(page, root, data, colour="total_counts", late="replacePanel")
    drawn(over=False)
    _wait(page, lambda: page.evaluate("() => window.__azHeld === true"), "the case: the plot is there, the step is not over")
    page.click(f"#log-color-{A}")
    log = "(a) => !!window.PanelManager.getPanel(a).getConfig().color.log"
    assert page.evaluate(log, A) and page.evaluate(AZ_IDX) == own, "the case: the switch is on, the step not over"
    page.evaluate("() => { window.__azOver = true; }")
    drawn()

    def written():
        return bool(page.evaluate(VIEW)["layout"]["panelConfigs"][A]["color"].get("log"))
    _wait(page, lambda: page.evaluate(AZ_IDX) == own + 1 and written(), "AT THE QUESTION: the scale is in the address, after the view the Undo came to")
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == own and not page.evaluate(log, A) and not written(), "one Undo: the view as it was")


#: an axis or a colour that is not the user's alone: what the link or the view names, and the column that the plot shows
FOLLOWS = {"type": "layer", "key": "X", "column": "GENE001"}
BY_THE_PAGE = {"follows the gene in focus": ({"y": FOLLOWS}, "GENE001"), "names another gene than the one in focus": ({"y": FOLLOWS, "focus": "GENE002"}, "GENE002"),
               "names a gene that is not there": ({"y": {**FOLLOWS, "column": "NO_SUCH_GENE"}}, "NO_SUCH_GENE")}
COLUMN = "([id, axis]) => window.PanelManager.getPanel(id).getConfig()[axis].column"


@pytest.mark.parametrize("more", [{}, {"z": {"type": "obs", "key": "total_counts", "column": ""}}, *(more for more, _ in BY_THE_PAGE.values())],
                         ids=["a flat plot", "a plot in space", *(f"an axis that {what}, as its entry has it" for what in BY_THE_PAGE)])
def test_an_act_that_changes_nothing_while_the_view_of_an_undo_loads_makes_no_entry(small, more):
    """Redo stays. A plot in space reports a camera of its own as it is drawn: none of the user's. Holds what is right already."""
    root, data, page = small
    drawn, own = _undone_to_the_own_view(page, root, data, more)
    page.keyboard.press("Shift")
    drawn()
    named = page.evaluate(VIEW)["layout"]["panelConfigs"][A]["y"].get("column")
    assert page.evaluate(COLUMN, [A, "y"]) == named, "the case: the page wrote this entry, and it names what the plot shows"
    expect_stays(lambda: page.evaluate(AZ_IDX) == own and _written(page) == OPENED, "an act that changes nothing makes no entry", page=page, seconds=3.0)
    page.click("#view-redo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == own + 1 and _look(page)[1] == "cell_type", "Redo goes on")


def test_another_gene_focused_while_the_view_of_an_undo_loads_is_one_entry(small):
    """The user's own act, and an axis follows it: one step, and one Undo takes both back. Holds what is right already."""
    root, data, page = small
    drawn, own = _undone_to_the_own_view(page, root, data, {"y": FOLLOWS})
    gene = "(a) => { const v = window.sessionManager.captureView(); return [v.constants.focusedGene, v.layout.panelConfigs[a].y.column]; }"
    assert page.evaluate(gene, A) == ["GENE001", "GENE001"]
    page.evaluate("""async (g) => { const { DataManager } = await import('/static/js/data-manager.js');
        document.dispatchEvent(new Event('pointerdown', { bubbles: true })); DataManager.setFocusedGene(g); }""", "GENE003")
    _wait(page, lambda: page.evaluate(gene, A) == ["GENE003", "GENE003"], "the axis follows while the view still loads")
    drawn()

    def written():
        view = page.evaluate(VIEW)
        return [(view.get("constants") or {}).get("focusedGene"), view["layout"]["panelConfigs"][A]["y"]["column"]]
    _wait(page, lambda: page.evaluate(AZ_IDX) == own + 1 and written() == ["GENE003", "GENE003"], "the gene and the axis are in the address")
    expect_stays(lambda: page.evaluate(AZ_IDX) == own + 1, "one change makes one entry", page=page, seconds=2.0)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == own and page.evaluate(gene, A) == ["GENE001", "GENE001"], "one Undo: both as they were")


BESIDE = "cell-plot-D"
#: the whole view of the entry the page stands on
VIEW = """async () => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(window.location);
    return link && link.payload ? deep.decodeViewPayload(link.payload) : {}; }"""


def _filter(page):  # noqa: F811
    open_dialog(page)
    page.click("#subset-add-condition")
    row(page).locator(".subset-col").select_option("cell_type")
    summary = row(page).locator(".subset-summary")
    if summary.get_attribute("aria-expanded") != "true":
        summary.click()
    row(page).locator("xpath=following-sibling::div[contains(@class,'subset-ticks')][1]").locator("input[type=checkbox]").first.check()
    page.click("#subset-apply")
    page.wait_for_function("() => !document.querySelector('#subset-modal').classList.contains('show')")


def _style(page):  # noqa: F811
    _menu(page, "gene-plot-B", "apply")
    page.click("#session-style-set-gene-plot-B")


def _zoom(page):  # noqa: F811
    page.evaluate("""() => { const gd = document.querySelector('.tile[data-tile-id="gene-plot-B"] .js-plotly-plot'), l = gd._fullLayout, half = ([a, b]) => [a + (b - a) / 4, b - (b - a) / 4];
        document.dispatchEvent(new Event('pointerdown', { bubbles: true }));
        return window.Plotly.relayout(gd, { 'xaxis.range': half(l.xaxis.range), 'yaxis.range': half(l.yaxis.range) }).then(() => null); }""")


OTHERS = {
    "a filter by its dialog": (_filter, lambda view: len(((view.get("subset") or {}).get("where")) or []) == 1),
    "the default style": (_style, lambda view: bool(view.get("sessionStyles"))),
    "a zoom": (_zoom, lambda view: bool(view["layout"]["panelConfigs"]["gene-plot-B"].get("viewport2D"))),
}


@pytest.mark.parametrize("when", ["at once", "after the change is shown"])
@pytest.mark.parametrize("what", OTHERS)
def test_other_changes_while_the_view_of_an_undo_loads_have_their_entry(small, what, when):
    """`when`: the view has loaded. A filter reads its cells first: they may come before the view has loaded or after."""
    root, data, page = small
    drawn, own = _undone_to_the_own_view(page, root, data)
    act, there = OTHERS[what]
    assert not there(page.evaluate(VIEW))
    act(page)
    if when == "after the change is shown":
        _wait(page, lambda: there(page.evaluate("() => window.sessionManager.captureView()")), "the change is on screen while the view still loads")
    drawn()
    _wait(page, lambda: there(page.evaluate("() => window.sessionManager.captureView()")), "the change is on screen")
    _wait(page, lambda: there(page.evaluate(VIEW)), "the change is in the address", timeout=60)
    assert page.evaluate(AZ_IDX) == own + 1, "the change has an entry of its own"
    expect_stays(lambda: page.evaluate(AZ_IDX) == own + 1, "one change makes one entry", page=page, seconds=2.0)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == own and not there(page.evaluate(VIEW)), "one Undo: the view as it was")


def _filter_in_a_step(small):
    """An Undo opens the first dataset again, and a filter is asked for before it stands. Returns what lets it open, and the entry before."""
    root, data, page = small
    come, before = _opened(page, root, data / "fixture_small.zarr", "a link")
    come()
    _wait(page, lambda: page.evaluate("() => !window.sessionManager.restoreMarker()"), "the view has loaded")
    page.evaluate("(p) => { window.annzarro.openDataset(p); }", str(data / "other_small.zarr"))
    _wait(page, lambda: page.evaluate(AZ_IDX) == before + 2 and page.evaluate("() => !window.sessionManager.restoreMarker()"), "another dataset, an entry of its own")
    page.evaluate("async () => { const m = await import('/static/js/data-manager.js'); if (m.DataManager.clearCache) m.DataManager.clearCache(); }")
    held, holds = [], [True]
    page.route(lambda url: "/api/v1/data/genes" in url, lambda route: held.append(route) if holds[0] else route.fallback())
    page.click("#view-undo")
    _wait(page, lambda: held and page.evaluate(AZ_IDX) == before + 1, "the first dataset opens again: its list of genes is out")
    _filter(page)
    assert held and page.evaluate("() => !!window.sessionManager.restoreMarker()"), "the filter is asked for while the dataset still opens"      # by its look alone the view is the other dataset's too

    def opens():
        holds[0] = False
        while held:
            held.pop().fallback()
    return opens, before


#: the layout of a step stands, and the step is not over until `__azOver`: its cells may come before its end or after
@pytest.mark.parametrize("order", ["as it comes", "its cells before the end of the step"])
def test_a_filter_while_an_undo_opens_its_dataset_again_has_its_entry(small, order):
    """The filter waits for the dataset and comes after the step's end: it does not take the place of the view the Undo came to. This moment comes about
    by itself where a dataset takes longer to open than the user to choose a filter."""
    page = small[2]
    opens, before = _filter_in_a_step(small)
    there = OTHERS["a filter by its dialog"][1]
    if order != "as it comes":
        page.evaluate(LATE_END)
    opens()
    _wait(page, lambda: _look(page) == OPENED and there(page.evaluate("() => window.sessionManager.captureView()")), "the view and the filter are on screen", timeout=60)
    if order != "as it comes":
        _wait(page, lambda: page.evaluate("() => window.__azHeld === true"), "the layout stands, the step is not over")
        expect_stays(lambda: page.evaluate(AZ_IDX) == before + 1, "no entry is written while the step is under way", page=page, seconds=1.0)
        page.evaluate("() => { window.__azOver = true; }")
    _wait(page, lambda: there(page.evaluate(VIEW)), "the filter is in the address", timeout=60)
    expect_stays(lambda: page.evaluate(AZ_IDX) == before + 2 and there(page.evaluate(VIEW)), "the filter has one entry of its own", page=page, seconds=2.0)
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == before + 1 and not there(page.evaluate(VIEW)) and _look(page) == OPENED, "one Undo: the view as it was")


@pytest.mark.parametrize("when", ["the filter still waits", "its cells would come after the second step", "its cells are there, the step is not over"])
def test_a_second_undo_leaves_the_filter_behind(small, when):
    """The user's newer step: neither the screen nor the address has the filter, and that step's end writes no entry for it, also where the user acts once more."""
    page, there = small[2], OTHERS["a filter by its dialog"][1]
    opens, before = _filter_in_a_step(small)
    late, holds = [], [True]
    if "come after" in when:      # by itself where the server takes longer for the cells of the filter than for the view
        page.route("**/api/v1/data/**", lambda route: late.append(route) if holds[0] and "Endothelial" in urllib.parse.unquote(route.request.url) + (route.request.post_data or "") else route.fallback())
    elif when != "the filter still waits":
        page.evaluate(LATE_END)
        opens()
        _wait(page, lambda: there(page.evaluate("() => window.sessionManager.captureView()")) and page.evaluate("() => window.__azHeld === true"), "the filter is on screen, the step is not over")
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == before, "the second step has landed")
    page.keyboard.press("Shift")      # the user acts once more and changes nothing
    opens()
    page.evaluate("() => { window.__azOver = true; }")
    if "come after" in when:
        _wait(page, lambda: _look(page) not in (None, OPENED) and page.evaluate("() => !window.annzarro.getDataset().status.includes('opening')"), "the second step's view stands", timeout=60)
        holds[0] = False
        for route in late:
            try:
                route.fallback()
            except Exception:  # noqa: BLE001  (a read the page has given up)
                pass
    _wait(page, lambda: page.evaluate("() => !window.sessionManager.restoreMarker()"), "its view has loaded")
    expect_stays(lambda: page.evaluate(AZ_IDX) == before and not there(page.evaluate("() => window.sessionManager.captureView()")) and not there(page.evaluate(VIEW)),
                 "no filter, no entry", page=page, seconds=3.0)


@pytest.mark.parametrize("when", ["after the step", "before its end"])
@pytest.mark.parametrize("ends", ["canceled", "failed"])
def test_a_filter_that_does_not_come_in_a_step_makes_no_entry(small, ends, when):
    """Canceled: by the page's own button, pressed by the page, for the panels take no press while a view of another dataset arrives."""
    # failed: the page says so and shows the cells it opens the dataset with, which are the view's own
    page, there, asked, fails = small[2], OTHERS["a filter by its dialog"][1], [], [False]
    opens, before = _filter_in_a_step(small)
    if when == "before its end":
        page.evaluate(LATE_END)

    def answer(route):
        if "Endothelial" not in urllib.parse.unquote(route.request.url) + (route.request.post_data or ""):
            return route.fallback()
        asked.append(route)
        if fails[0]:      # asked again, it fails again
            route.fulfill(status=500, json={"detail": "the file could not be read"})
    page.route("**/api/v1/data/**", answer)
    if ends == "canceled":      # while the filter waits for the dataset, where every panel offers it
        page.locator(".ps-tag[data-tag='wait'][title*='Loading cells']").first.evaluate("(e) => e.click()")
        page.locator(".ps-pop button").filter(has_text="Cancel").first.evaluate("(e) => e.click()")
    opens()
    if when == "before its end":
        _wait(page, lambda: page.evaluate("() => window.__azHeld === true"), "the layout stands, the step is not over")
    if ends == "failed":
        _wait(page, lambda: asked, "the filter's cells are asked for")
        fails[0] = True
        for route in asked[:]:
            route.fulfill(status=500, json={"detail": "the file could not be read"})
        page.locator("#notification-container .notification").filter(has_text="Cell subset not applied").first.wait_for(state="attached", timeout=20000)
    page.evaluate("() => { window.__azOver = true; }")
    _wait(page, lambda: page.evaluate("() => !window.sessionManager.restoreMarker()") and _look(page) == OPENED, "the view of the step stands")
    expect_stays(lambda: page.evaluate(AZ_IDX) == before + 1 and not there(page.evaluate(VIEW)), "no entry for a filter that did not come", page=page, seconds=3.0)
    assert not there(page.evaluate("() => window.sessionManager.captureView()"))
    page.wait_for_function("() => document.getElementById('view-redo').getAttribute('aria-disabled') !== 'true'", timeout=20000)
    assert ends == "failed" or not asked, "nobody reads the cells of a filter given up"


#: a second plot of that link, and what it does not name
UNNAMED = {"every plot names all": None,
           "no colour named": {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}},
           "a colour of null": {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "color": None},
           "no axes named": {"color": {"type": "obs", "key": "cell_type", "column": ""}},
           "axes without a column": {"x": {"type": "obsm", "key": "X_umap"}, "y": {"type": "obsm", "key": "X_umap", "column": ""}, "color": {"type": "obs", "key": "cell_type", "column": ""}},
           "a log of names": {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
                              "color": {"type": "obs", "key": "cell_type", "column": "", "log": True}}}
#: ... and a colour it names that is not the user's alone. In two of them the plot shows another column than its entry names
COLOURS = {**BY_THE_PAGE, "names a column that is not there": ({"y": {"type": "obsm", "key": "X_umap", "column": "9"}}, "0")}
UNNAMED.update({f"a colour that {what}": {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
                                          "color": more["y"], **({"focus": more["focus"]} if "focus" in more else {})} for what, (more, _) in COLOURS.items()})


@pytest.mark.parametrize("beside", UNNAMED)
def test_a_link_left_while_it_was_read_and_come_back_to_makes_no_entry_by_a_key(small, beside):
    """Its entry holds the link as it was asked for, without what its plots fill in: that is no change of the user's, and Redo goes on."""
    root, data, page = small
    come, before = _opened(page, root, data / "fixture_small.zarr", "a link", beside=UNNAMED[beside])
    _paste_link(page, make_link(root, data / "fixture_small.zarr", ids=(A,)))
    page.click("#open-link-open")
    _wait(page, lambda: page.evaluate(AZ_IDX) == before + 2 and _look(page)[1] == "cell_type", "another link, while the first is read")
    page.click("#view-undo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == before + 1 and _look(page) == OPENED, "back on the first")
    page.keyboard.press("Shift")
    come()
    _wait(page, lambda: page.evaluate("() => !window.sessionManager.restoreMarker()"), "the view has loaded")
    if beside.startswith("a colour that "):
        assert page.evaluate(COLUMN, [BESIDE, "color"]) == COLOURS[beside[len("a colour that "):]][1], "the case: what the page has written there"
    if beside == "axes without a column":
        assert all(page.evaluate(COLUMN, [BESIDE, axis]) for axis in "xy"), "the case: the page has written the columns"
        assert not page.evaluate(VIEW)["layout"]["panelConfigs"][BESIDE]["x"].get("column"), "the case: the entry has the link's own"
    if beside == "a colour that names a column that is not there":
        # known, and left: the page's choice in place of a column that the dataset does not have cannot be told from the user's, so a key pressed as such a link loads makes an entry
        _wait(page, lambda: page.evaluate(AZ_IDX) == before + 2 and page.evaluate(VIEW)["layout"]["panelConfigs"][BESIDE]["color"]["column"] == "0", "the entry has the column that the plot shows")
        page.click("#view-undo")
        _wait(page, lambda: page.evaluate(AZ_IDX) == before + 1 and _look(page) == OPENED, "one Undo: the link again")
        return
    if beside.startswith("a colour that "):
        assert page.evaluate(VIEW)["layout"]["panelConfigs"][BESIDE]["color"]["column"] == UNNAMED[beside]["color"]["column"], "the case: the entry has the link's own"
    expect_stays(lambda: page.evaluate(AZ_IDX) == before + 1, "a key that changes nothing makes no entry", page=page, seconds=3.0)
    page.wait_for_function("() => document.getElementById('view-redo').getAttribute('aria-disabled') !== 'true'", timeout=20000)
    page.click("#view-redo")
    _wait(page, lambda: page.evaluate(AZ_IDX) == before + 2 and _look(page)[1] == "cell_type", "Redo goes on to the second")
