"""After each ordinary change of a Cell or Gene Plot, once it is drawn, Export gives a file, and the file names what is drawn: the check that keeps back a
plot beside its settings (test_a_plot_beside_its_settings_is_not_saved.py) never keeps back a good one. The changes are those of test_render_drift.py,
which holds the drawing against a fresh one and asks after every step of its walks whether the plot may be saved; here the file itself is made."""
import pytest

from annzarro.tests.browser import test_render_drift as drift
from annzarro.tests.browser.figure_reads import DATA_OF
from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.test_a_plot_beside_its_settings_is_not_saved import _cancel, _no_file
from annzarro.tests.browser.test_gene_plot_group_stat import B_KEY
from annzarro.tests.browser.test_image_and_its_recipe import _file, _press
from annzarro.tests.browser.test_opener_panel_entries import ROW as ENTRY
from annzarro.tests.browser.test_render_drift import CG_COLOUR, CP, CT_TABLE, GA_D, GENES, GP, OBS, SCORE, SIG, UMAP, browser, served, served_large  # noqa: F401  (fixtures)
from annzarro.tests.ui_helpers import wait_until_settled
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.integration.test_export_headless import split_recipe

CONFIG = "(id) => window.PanelManager.getPanel(id).getConfig()"
GENE_COLOR = {"type": "layer", "key": "X", "column": GENES[3]}
GT = "gene-table-D"
MEAN = {"type": "group-stat", "key": GA_D, "column": B_KEY, "stat": "mean", "layer": "logged", "groupWas": ["B cell"]}


def _sources(config):
    return {role: [str((config.get(role) or {}).get(part) or "") for part in ("type", "key", "column")] if (config.get(role) or {}).get("type", "none") != "none" else None
            for role in ("x", "y", "z", "color")}


WHY_NOT = "async (id) => (await import('/static/js/utils/load-scope.js')).notFinal(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`))"


def _comes(h, plot=None):
    """A press gives a file, and its recipe names the sources the plot has."""
    plot = plot or h.pid
    wait_until_settled(h.page)           # values still on their way are no refusal of the plot
    assert h.page.evaluate(WHY_NOT, plot) == "", "nothing speaks against the image"
    with h.page.expect_download(timeout=60000) as got:
        _press(h.page, plot, "png", "full")
    h.page.keyboard.press("Escape")
    says = split_recipe(_file(got), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][plot]
    now = h.page.evaluate(CONFIG, plot)
    assert _sources(says) == _sources(now)
    return _sources(now)


def _made(h, edits):
    try:
        for name, act in edits:
            h.step(name, act)
        assert h.steps, "the case: a change was made"
        return _comes(h)
    finally:
        h.close()


CELL = drift.CELLS[1]
GROUPING = {"id": GA_D, "title": "Cell types", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}], "order": {"by": "name"}}
SIGNATURE = {"id": SIG, "title": "Markers", "genes": GENES[0:6]}
GENE_PLOT = {"id": GP, "title": "Gene Plot 1", "x": {"type": "layer", "key": "logged", "column": CELL}, "y": {"type": "layer", "key": "X", "column": CELL}, "z": None, "color": drift.NONE}
#: a plot of each kind, and the panel its color is made of
JUST_OPENED = {"by a gene": (dict(color=GENE_COLOR), None), "by a column": (dict(color=OBS("cell_type")), None), "by a score": (dict(color=SCORE("zscore_mean")), SIGNATURE),
               "by a grouping": (dict(color=CG_COLOUR), GROUPING), "by no color": (dict(color=drift.NONE), None), "a gene as an axis": (dict(x=GENE_COLOR, color=OBS("score")), None),
               "in space, by a gene": (dict(z=UMAP(0), color=GENE_COLOR), None), "a gene plot": (None, None), "a gene plot by a mean over the cells": (None, GROUPING)}


def _of(kind):
    """The panels of the case, its plot first."""
    more, beside = JUST_OPENED[kind]
    plot = drift._cell_plot_config(**more) if more else {**GENE_PLOT, "color": MEAN} if beside else GENE_PLOT
    return {one["id"]: one for one in (plot, beside) if one}


class Opened:
    """A page and the plot asked of (as the harness of test_render_drift.py has them), opened on `cells`."""
    def __init__(self, browser, served, pid, view):  # noqa: F811
        self.pid, (self.ctx, self.page) = pid, drift._harness_page(browser)
        self.page.goto(drift._link(served, drift._encode(view)))


PART = {"subset": {"n": 300, "seed": 1, "part": 1}}


@pytest.mark.parametrize("kind", JUST_OPENED)
@pytest.mark.parametrize("size", ["ordinary", "large"])
def test_a_plot_just_opened_over_a_part_of_the_cells(browser, served, served_large, size, kind):  # noqa: F811
    """By a link, with nothing touched before Export."""
    panels = _of(kind)
    pid = next(iter(panels))
    h = Opened(browser, served if size == "ordinary" else served_large, pid, {**drift._view(panels, list(panels), {"focusedGene": GENES[3], "focusedCell": CELL}), **PART})
    try:
        drift._at_rest(h.page, pid, "plot")
        assert h.page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length") == 300, "the case"
        _comes(h)
    finally:
        drift.retire(h.ctx)


@pytest.mark.parametrize("door", ["a panel set", "a closed panel opened by hand"])
@pytest.mark.parametrize("kind", ["by a gene", "a gene as an axis", "by a score", "a gene plot"])
def test_a_plot_opened_over_a_part_by_another_door(browser, served, door, kind):  # noqa: F811
    """A panel set, and a closed panel of the list opened by its own button: the plot's first load is on the part."""
    panels, first = _of(kind), {**drift._cell_plot_config(), "id": "cell-plot-F"}
    pid = next(iter(panels))
    view = {**drift._view({"cell-plot-F": first, **panels}, ["cell-plot-F"], {"focusedGene": GENES[3], "focusedCell": CELL}), **PART}
    view["layout"]["hierarchy"] = [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}], "children": [{"type": "tile", "id": "cell-plot-F", "controlsVisible": True}, {"type": "selector"}]}]
    h = Opened(browser, served, pid, view)
    try:
        drift._at_rest(h.page, "cell-plot-F", "plot")
        if door == "a panel set":
            made = {"name": "a set", "dataset_path": served[1], "view": {**drift._view(panels, list(panels), {"focusedGene": GENES[3], "focusedCell": CELL}), **PART}}
            h.page.evaluate("(set) => { window.sessionManager.loadSessionDocument(set, { mode: 'full', name: 'a set' }); }", made)
        else:
            h.page.locator(f".panel-closed-btn[data-id='{pid}']").first.click()
        h.page.wait_for_selector(f".tile[data-tile-id='{pid}'] .js-plotly-plot", timeout=60000)
        drift._at_rest(h.page, pid, "plot")
        _comes(h)
    finally:
        drift.retire(h.ctx)


@pytest.mark.parametrize("name", sorted(drift.CELL_PLOT_RISKY))
def test_a_cell_plot(browser, served, name):  # noqa: F811
    _made(drift._cell_plot(browser, served), drift.CELL_PLOT_RISKY[name])


@pytest.mark.parametrize("name", sorted(drift.CELL_PLOT_RISKY))
def test_a_large_cell_plot(browser, served_large, name):  # noqa: F811
    _made(drift._cell_plot(browser, served_large), drift.CELL_PLOT_RISKY[name])


@pytest.mark.parametrize("name", sorted(drift.GENE_PLOT_RISKY))
def test_a_gene_plot(browser, served, name):  # noqa: F811
    _made(drift._gene_plot(browser, served), drift.GENE_PLOT_RISKY[name])


@pytest.mark.parametrize("name", sorted(drift.GROUPING_LOOK))
def test_a_plot_whose_groupings_look_changes(browser, served, name):  # noqa: F811
    _made(drift._grouped_cell_plot(browser, served), drift.GROUPING_LOOK[name])


def test_a_plot_whose_grouping_is_made_of_another_column(browser, served):  # noqa: F811
    _made(drift._grouped_cell_plot(browser, served), [("by condition", drift._update(GA_D, {"partitionings": [{"source": {"type": "obs", "key": "condition"}}]}))])


def test_a_plot_whose_score_gets_another_gene(browser, served):  # noqa: F811
    _made(drift._cell_plot(browser, served), [("a score", drift._axis(CP, "color", SCORE("zscore_mean"))),
                                              ("another gene in it", lambda page: page.evaluate("([id, gene]) => { window.PanelManager.getPanel(id).addGenes([gene]); }", [SIG, GENES[9]]))])


def _type_gene(name):
    def act(page):
        page.fill("#focused-gene", name)
        page.press("#focused-gene", "Enter")
        page.wait_for_function("([id, name]) => window.PanelManager.getPanel(id).getConfig().color.column === name", arg=[CP, name], timeout=20000)
    return act


def test_a_gene_typed_as_the_focused_one(browser, served):  # noqa: F811
    assert _made(drift._cell_plot(browser, served, color=GENE_COLOR), [("a gene typed", _type_gene(GENES[7]))])["color"][2] == GENES[7]


def test_a_gene_clicked_in_a_gene_plot(browser, served):  # noqa: F811
    cell = drift.CELLS[1]
    genes = {"id": GP, "title": "Gene Plot 1", "x": {"type": "layer", "key": "logged", "column": cell}, "y": {"type": "layer", "key": "X", "column": cell}, "z": None, "color": drift.NONE, "pointSize": 12}
    h = drift.Harness(browser, served, CP, "plot", {CP: drift._cell_plot_config(color=GENE_COLOR), GP: genes}, [CP, GP], constants={"focusedGene": GENES[3], "focusedCell": cell})

    def click(page):
        sel = f".tile[data-tile-id='{GP}'] .js-plotly-plot"
        page.wait_for_function("(sel) => ((" + DATA_OF + ")(sel) || []).some((t) => (t.x || []).length > 5)", arg=sel, timeout=30000)
        # the harness gives each plot 900 px, more than its tile here has: the outermost gene that is in the window has no other over it
        page.mouse.click(*page.evaluate("""(sel) => { const gd = document.querySelector(sel), fl = gd._fullLayout, box = gd.getBoundingClientRect(), t = gd.data.find((one) => (one.x || []).length > 5);
            const at = (i) => [box.left + fl.xaxis._offset + fl.xaxis.d2p(t.x[i]), box.top + fl.yaxis._offset + fl.yaxis.d2p(t.y[i])];
            const seen = [...t.x.keys()].filter((i) => { const e = document.elementFromPoint(...at(i)); return !!e && gd.contains(e) && e.classList.contains('nsewdrag'); });
            return at(seen.reduce((a, b) => (t.x[b] + t.y[b] > t.x[a] + t.y[a] ? b : a))); }""", sel))
        page.wait_for_function("([id, was]) => window.PanelManager.getPanel(id).getConfig().color.column !== was", arg=[CP, GENES[3]], timeout=20000)
    assert _made(h, [("a gene clicked", click)])["color"][2] != GENES[3]


def test_undo_and_redo_of_a_color(browser, served):  # noqa: F811
    h = drift._cell_plot(browser, served, color=GENE_COLOR)
    at = "() => (history.state && history.state.azIdx) || 0"

    def step(button, to):
        def act(page):
            page.click(button)
            page.wait_for_function(f"(to) => ({at})() === to", arg=to, timeout=20000)
        return act
    try:
        first = h.page.evaluate(at)
        expect_stays(lambda: h.page.evaluate(at) == first, "for 3 s a view just opened takes what no hand changed as its own", page=h.page, seconds=3.5, interval=0.5)
        h.step("another gene", _type_gene(GENES[7]))
        h.page.wait_for_function(f"(to) => ({at})() === to", arg=first + 1, timeout=20000)
        for button, to, gene in (("#view-undo", first, GENES[3]), ("#view-redo", first + 1, GENES[7])):
            h.step(button, step(button, to))
            assert _comes(h)["color"][2] == gene
    finally:
        h.close()


def test_a_panel_duplicated(browser, served):  # noqa: F811
    """The copy is made while the plot shows another color than it opened with; both have their file."""
    h = drift._cell_plot(browser, served, color=GENE_COLOR)
    try:
        page = h.page
        page.goto("about:blank")
        view = {"v": 1, "layout": {"v": 1, "controlState": {CP: True}, "panelConfigs": {CP: drift._cell_plot_config(color=GENE_COLOR)},
                                   "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 60}, {"percentage": 40}], "children": [{"type": "tile", "id": CP}, {"type": "selector"}]}]}}
        page.goto(drift._link(served, drift._encode(view)))
        h.settle()
        h.step("another color", drift._axis(CP, "color", OBS("score")))
        page.locator(f'{ENTRY}[data-id="{CP}"]').first.locator(".panel-duplicate-btn").click()
        page.wait_for_function("() => window.PanelManager.getActivePanels().length === 2", timeout=20000)
        copy = page.evaluate("(id) => window.PanelManager.getActivePanels().map((p) => p.getId()).find((one) => one !== id)", CP)
        drift._at_rest(page, copy, "plot")
        h.settle()
        assert _comes(h, copy) == _comes(h, CP)
    finally:
        h.close()


def test_a_gene_plot_and_other_cells(browser, served):  # noqa: F811
    """A Gene Plot of two cells is not told of other cells, for it does not read them: it stays as good as it was, with what is put on it then too. A color made
    over the cells is drawn anew with them, there and back; one that is canceled is not saved."""
    table = {"id": GT, "title": "Genes", "columns": [MEAN]}
    h = drift.Harness(browser, served, GP, "plot", {GP: GENE_PLOT, GA_D: GROUPING, GT: table}, [GP, GA_D, GT], constants={"focusedCell": CELL})
    try:
        for name, act in [("300 cells", drift._subset(300)), ("a hover line made over the cells", drift._update(GP, {"hoverInfo": [MEAN]})), ("200 cells", drift._subset(200)),
                          ("the genes of the table", drift._menu_control(GP, "table-filter", "select", GT)), ("250 cells", drift._subset(250)),
                          ("a color made over the cells", drift._update(GP, {"color": MEAN})), ("350 cells", drift._subset(350)),
                          ("a color that is not", drift._update(GP, {"color": drift.VAR("gene_name")})), ("every cell", drift._subset(None)),
                          ("the color over the cells again", drift._update(GP, {"color": MEAN})), ("no color", drift._update(GP, {"color": drift.NONE}))]:
            assert h.step(name, act), name
            _comes(h)
        _cancel(h.page, lambda: drift._axis(GP, "color", drift.ROW("counts"))(h.page), plot=GP)
        _no_file(h.page, plot=GP)
    finally:
        h.close()


def test_a_count_plot_in_space(browser, served):  # noqa: F811
    """Two groupings counted, turned into bars in space: a file at rest after each change, and its recipe has the settings of then."""
    tile, three = drift.C_TILE, drift._click(f"{drift.C_TILE} .ccnt-3d-btn")
    h = drift._count(browser, served, mode="heatmap", x=drift.CT, y=drift.COND, split=None)
    scene = "(sel) => { const gd = document.querySelector(sel + ' .js-plotly-plot'); return !!(gd && gd._fullLayout && gd._fullLayout.scene && gd._fullData.length); }"
    try:
        for name, act, space in [("in space", three, True), ("turned", drift._turn_scene(f"{tile} .ccnt-plot", {"x": 0.3, "y": -2, "z": 0.5}), True),
                                 ("labels upright", drift._update(drift.CC, {"labels3d": {"rotation": "xvertical"}}), True), ("narrower bars", drift._update(drift.CC, {"view3d": {"footprint": 0.6}}), True),
                                 ("no tick labels", drift._look(drift.CC, {"tickLabels": False}), True), ("other colors", drift._update(drift.CC, {"color": {"map": "Reds"}}), True),
                                 ("300 cells", drift._subset(300), True), ("counted as bars", drift._count_mode("bar"), False), ("the heatmap again", drift._count_mode("heatmap"), None),
                                 ("back and forth", three, None)]:
            asked = h.savable
            assert h.step(name, act), name
            assert h.savable == asked + 1, f"a drawing stands after: {name}"
            stood = h.page.evaluate(scene, tile)
            print("COUNT", name, "in space" if stood else "flat")
            assert space is None or stood == space, name
            assert h.page.evaluate(WHY_NOT, drift.CC) == "", name
            with h.page.expect_download(timeout=60000) as got:
                _press(h.page, drift.CC, "png", "full")
            h.page.keyboard.press("Escape")
            says = split_recipe(_file(got), "png")[1]["panel_set"]["view"]["layout"]["panelConfigs"][drift.CC]
            now = h.page.evaluate(CONFIG, drift.CC)
            assert {k: says.get(k) for k in ("mode", "x", "y", "color", "view3d", "labels3d")} == {k: now.get(k) for k in ("mode", "x", "y", "color", "view3d", "labels3d")}, name
    finally:
        h.close()


def test_other_cells_chosen_while_a_gene_plot_loads(browser, served):  # noqa: F811
    """Its values held at its first load; it is not told of the other cells, for it does not read them."""
    view = drift._view({CP: drift._cell_plot_config(), GP: GENE_PLOT}, [CP, GP], {"focusedCell": CELL})
    ctx, page = drift._harness_page(browser)
    try:
        release = hold(page, ("/data/layer", "/data/X"))
        page.goto(drift._link(served, drift._encode(view)))
        page.wait_for_function("(id) => { const g = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return !!g && !!g.calcdata; }", arg=CP, timeout=60000)
        assert not page.evaluate(f"() => !!document.querySelector(`.tile[data-tile-id='{GP}'] .js-plotly-plot .main-svg`)"), "the case: the Gene Plot is still loading"
        drift._subset(300)(page)
        _wait(page, lambda: page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length") == 300, "the 300 cells are there", 60)
        release()
        drift._at_rest(page, GP, "plot")
        h = Opened.__new__(Opened)
        h.pid, h.page = GP, page
        _comes(h)
    finally:
        drift.retire(ctx)
