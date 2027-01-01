"""A plot whose load is canceled once its figure stands is finished all the same: the numbers at its color bar, the order of its points, its labels, and
the image that is saved of it are those of the same plot with nothing pressed.

How a user comes there: the drawing of many points holds the page for a second or more, and Cancel is pressed while it is drawn. The figure is there, its last
steps are not. The rows let the first of these steps end late, as it does by itself where the browser changes every point of a large figure.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import re

import numpy as np
import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests import zarr_compat
from annzarro.tests.browser import rapid_helpers as rapid
from annzarro.tests.browser.loading_helpers import press, start_server
from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import WAITS, _choose, _held, _hold_the_gene
from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import _press as _by_hand
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture: every engine)
from annzarro.tests.browser.test_image_and_its_recipe import A, KINDS, _open, _press, _quiet, _same, server  # noqa: F401  (server: a fixture)
from annzarro.tests.browser.test_large_plot_interact import _link
from annzarro.tests.browser.test_large_plot_interact import server as interact_server  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_options_during_draw import WATCH_COLOUR_READ
from annzarro.tests.browser.test_rapid_changes import LARGE, large_server  # noqa: F401  (a fixture: every plot of all its cells is a large one)
from annzarro.tests.browser.test_render_drift import _menu_control
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

B, C, GP = "cell-plot-B", "cell-plot-C", "gene-plot-A"
COUNTS = {"type": "obs", "key": "total_counts", "column": ""}
LOG = {**KINDS[A], "color": {**COUNTS, "log": True}}
PLOTS = {"cells, log": (A, LOG), "cells, linear": (A, {**KINDS[A], "color": COUNTS}),
         "genes, log": (GP, {**KINDS[GP], "color": {"type": "layer", "key": "X", "column": "cell_0002", "log": True}})}
#: what follows a drawing ends late: the first step after it (the labels under the mouse), the last one (the points in the order of their color), or the drawing itself, as a large one does
LATE = """(what) => { let plotly; window.__steps = 0; const go = new Promise((done) => { window.__goOn = done; });
    const late = (lib, name, when) => { const own = lib[name]; lib[name] = async function (...args) { const out = own.apply(this, args);
        if (when(...args)) { window.__steps += 1; await go; } return out; }; };
    const wrap = (lib) => { plotly = lib; if (what === 'the drawing') late(lib, 'react', (gd, traces, layout, config) => !(config && config._exportedPlot));
        else late(lib, 'restyle', (gd, update) => !!(update && (what === 'the last step' ? update.x : update.hovertemplate))); };
    if (window.Plotly) wrap(window.Plotly); else Object.defineProperty(window, 'Plotly', { configurable: true, get: () => plotly, set: wrap }); }"""
LOOK = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`), t = gd.data.find((one) => one.x && one.x.length > 1);
    return { ticks: [...gd.querySelectorAll('.cbaxis text')].map((e) => e.textContent), colors: Array.from(t.marker.color), names: Array.from(t.customdata || []), label: t.hovertemplate }; }"""
NOW = "async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length"


@pytest.fixture(scope="module")
def large_3d_server(tmp_path_factory):
    """As large_server; a large plot in 3D is drawn, and one grouping has colors of its own and cells without a value."""
    def prepare(data):
        rapid.prepare(data)
        g = zarr_compat.open_group(data / "fixture_small.zarr", mode="r+")
        for key in ("cell_type", "leiden"):
            g["obs"][key]["codes"][:20] = -1
        colors = zarr_compat.write_array(g["uns"], "cell_type_colors", np.array(["#b04040", "#40b040", "#4040b0"]))
        colors.attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
        zarr_compat.consolidate(data / "fixture_small.zarr")
    root, proc, data = start_server(tmp_path_factory, prepare=prepare, config=LARGE.replace("    three_d_max_points: 0\n", ""))
    yield root, data
    proc.terminate()
    proc.wait(10)


def _tile(plot):
    return f".tile[data-tile-id='{plot}']"


def _canceled(page, plot):  # noqa: F811
    return page.locator(f"{_tile(plot)} .ps-tag[data-tag='cancelled']").filter(visible=True).count()


def _as_it_is_drawn(page, link, late="the drawing"):  # noqa: F811
    """The same link opened anew, till the figure stands and what follows has not ended."""
    page.goto("about:blank")
    page.add_init_script(f"({LATE})({late!r})")
    page.goto(link)
    page.wait_for_function("() => window.__steps > 0", timeout=60000)


def _canceled_as_it_is_drawn(page, plot, link, late="the first step"):  # noqa: F811
    """... and the user's own click on Cancel in that moment."""
    _as_it_is_drawn(page, link, late)
    _wait(page, lambda: page.locator(f"{_tile(plot)} .js-plotly-plot .cbaxis text").count(), "the case: the figure stands", timeout=20)
    press(page, _tile(plot), "cancel")


def _cancel_the_change(page, plot):  # noqa: F811
    """The change's own Cancel, in the badge of a plot that is drawn already: the badge stays while the plot is being finished."""
    page.locator(f"{_tile(plot)} {WAITS}").filter(visible=True).first.click()
    over = page.locator(".ps-pop[data-pop='wait']").filter(visible=True).first
    assert "Loading cells" in over.inner_text(), "the case: the change is among what it cancels"
    _by_hand(page, over.locator("button").filter(has_text="Cancel").first)


def _go_on(page):  # noqa: F811
    page.evaluate("() => window.__goOn()")
    wait_until_settled(page)


def _is(page, plot, whole):  # noqa: F811
    """The plot is `whole`, part by part, so that a red says which."""
    for part in whole:
        _wait(page, lambda: page.evaluate(LOOK, plot)[part] == whole[part], f"AT THE QUESTION: {part}", timeout=10)


def _log(page, on):  # noqa: F811
    page.click(f"#log-color-{A}")
    page.wait_for_function("([id, on]) => !!window.PanelManager.getPanel(id).getConfig().color.log === on", arg=[A, on])


@pytest.mark.parametrize("kind", PLOTS)
def test_a_plot_canceled_as_it_is_drawn_is_the_plot_not_canceled(page, server, kind):  # noqa: F811
    plot, config = PLOTS[kind]
    link = _open_first(page, server, {plot: config})
    whole, file = page.evaluate(LOOK, plot), _quiet(page, plot)
    _canceled_as_it_is_drawn(page, plot, link)
    _go_on(page)
    _is(page, plot, whole)
    assert not _canceled(page, plot), "a plot that shows its settings has nothing to say"
    _same(_quiet(page, plot), file)


def _open_first(page, server, configs, **more):  # noqa: F811
    page.goto(server[0])
    link = _open(page, server, configs, **more)
    page.goto("about:blank")
    page.goto(link)
    page.wait_for_function("(ids) => ids.every((id) => document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)?.calcdata)", arg=list(configs), timeout=60000)
    wait_until_settled(page)
    return link


def test_no_image_is_given_before_the_plot_is_finished(page, server):  # noqa: F811
    link = _open_first(page, server, {A: LOG})
    file = _quiet(page)
    _canceled_as_it_is_drawn(page, A, link)
    files = []
    page.on("download", lambda one: files.append(one))
    _press(page, A, "png", "full")
    expect_stays(lambda: not files, "AT THE QUESTION: an image made now has the wrong numbers, and no event says that none comes", page=page, seconds=4)
    assert "Not exported" in page.locator(f"{_tile(A)} .ps-tag[data-tag='export']").inner_text(), "and the plot says so"
    page.keyboard.press("Escape")
    _go_on(page)
    _same(_quiet(page), file)


@pytest.mark.parametrize("log", [True, False])
def test_the_log_scale_switched_right_after_the_cancel(page, server, log):  # noqa: F811
    """A guard: the steps that are left and the switch write the numbers of one scale, the one chosen last."""
    link = _open_first(page, server, {A: {**LOG, "color": {**COUNTS, "log": not log}}})
    _log(page, log)
    wait_until_settled(page)
    whole = page.evaluate(LOOK, A)
    _canceled_as_it_is_drawn(page, A, link)
    _log(page, log)
    _go_on(page)
    _is(page, A, whole)


@pytest.mark.parametrize("size, replies", [("regular", "at once"), ("regular", "late"), ("large", "at once")])
def test_a_newer_load_ends_what_is_left_of_the_one_before(page, server, large_server, size, replies):  # noqa: F811
    """Other cells chosen right after the Cancel draw the plot anew: nothing of the load before is written into it, nor does the plot say that it was canceled.
    `late`: the older one is finished while the newer one still waits for its own values."""
    link = _open_first(page, server if size == "regular" else large_server, {A: LOG})
    _choose(page, 50)
    _wait(page, lambda: page.evaluate(NOW) == 50, "the cells are there")
    wait_until_settled(page)
    whole = page.evaluate(LOOK, A)
    _canceled_as_it_is_drawn(page, A, link, "the first step" if size == "regular" else "the drawing")
    if replies == "late":
        release, asked = _held(page, r"/data/(obs|obsm|layer)\b")
        _choose(page, 50)
        _wait(page, lambda: asked, "the case: the newer load waits for its values")
        page.evaluate("() => window.__goOn()")
        expect_stays(lambda: page.evaluate("() => window.__steps") == 1, "the case: the newer one is not drawn while the older one ends, and no event says that nothing comes", page=page, seconds=1)
        release()
    else:
        _choose(page, 50)
    _wait(page, lambda: page.evaluate("() => window.__steps") > 1, "the plot of the other cells is drawn")
    _go_on(page)
    _is(page, A, whole)
    assert not _canceled(page, A), "AT THE QUESTION: the newer load speaks for itself"


def test_a_plot_closed_right_after_the_cancel_leaves_no_error(page, server):  # noqa: F811
    """A guard: the steps that are left find no plot."""
    errors = []
    link = _open_first(page, server, {A: LOG, GP: KINDS[GP]})
    page.on("pageerror", lambda error: errors.append(str(error)) if "due to access control checks" not in str(error) else None)      # WebKit's own line as a page is left
    _canceled_as_it_is_drawn(page, A, link)
    page.locator(f"{_tile(A)} .tile-close").first.click()
    page.wait_for_selector(_tile(A), state="detached")
    _go_on(page)
    assert not errors


def test_other_cells_chosen_twice_as_the_first_are_drawn(page, server):  # noqa: F811
    """A guard: the user chooses 100 cells, and 50 as these are drawn: the plot is that of the 50, and nothing of the other is written into it."""
    _open_first(page, server, {A: LOG})
    _choose(page, 50)
    _wait(page, lambda: page.evaluate(NOW) == 50, "the cells are there")
    wait_until_settled(page)
    whole = page.evaluate(LOOK, A)
    page.evaluate(LATE, "the first step")
    _choose(page, 100)
    page.wait_for_function("() => window.__steps > 0", timeout=60000)
    _choose(page, 50)
    _go_on(page)
    _wait(page, lambda: page.evaluate(NOW) == 50, "the cells chosen last are there")
    wait_until_settled(page)
    _is(page, A, whole)
    assert not _canceled(page, A)


def test_other_cells_asked_for_while_a_refresh_draws_and_then_canceled(page, server):  # noqa: F811
    """Nobody cancels the drawing here: the choice of other cells ends it, and that choice is given up before the cells come."""
    genes = PLOTS["genes, log"][1]
    _open_first(page, server, {A: LOG, GP: genes})
    whole = {plot: page.evaluate(LOOK, plot) for plot in (A, GP)}
    page.evaluate(LATE, "the first step")
    page.click("#refresh-dataset")
    _wait(page, lambda: page.evaluate("() => window.__steps") > 1, "the case: Refresh has drawn both plots, and what follows their drawing has not ended")
    release, _ = _held(page, "/data/cells")
    _choose(page, 50)
    _cancel_the_change(page, A)
    release()
    _go_on(page)
    assert page.evaluate(NOW) == 200, "the case: the page has the cells of before"
    for plot in whole:
        _is(page, plot, whole[plot])
        assert not _canceled(page, plot), f"{plot} shows its settings and has nothing to say"


def test_the_cancel_of_a_change_of_cells_as_a_plot_is_drawn(page, server):  # noqa: F811
    """Three plots of other cells: one is done, one is being drawn, one waits for its values, and the change's own Cancel is pressed in the one that is done.
    The one being drawn is finished, the one that waits says what it is."""
    slow = {B: {**LOG, "color": {"type": "layer", "key": "X", "column": "GENE005", "locked": True, "log": True}}, C: {**LOG, "color": {"type": "layer", "key": "X", "column": "GENE007", "locked": True}}}
    link = _open_first(page, server, {A: LOG, **slow})
    _choose(page, 50)
    _wait(page, lambda: page.evaluate(NOW) == 50, "the cells are there")
    wait_until_settled(page)
    whole = {plot: page.evaluate(LOOK, plot) for plot in (A, B)}
    page.goto("about:blank")
    page.goto(link)
    page.wait_for_function("(ids) => ids.every((id) => document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)?.calcdata)", arg=[A, B, C], timeout=60000)
    wait_until_settled(page)
    before = page.evaluate(LOOK, C)
    (drawn, asked), (never, waits) = _hold_the_gene(page, 5), _hold_the_gene(page, 7)
    _choose(page, 50)
    _wait(page, lambda: asked and waits and page.evaluate(LOOK, A) == whole[A], "the case: the first plot is done, the two others wait for their values", timeout=20)
    page.evaluate(LATE, "the first step")
    drawn()
    _wait(page, lambda: page.evaluate("() => window.__steps") == 1, "the case: the second is being drawn")
    _cancel_the_change(page, A)
    never()
    _go_on(page)
    assert page.evaluate(NOW) == 50, "the case: the page has the new cells"
    for plot in whole:
        _is(page, plot, whole[plot])
        assert not _canceled(page, plot), f"{plot} is drawn and has nothing to say"
    assert page.evaluate(LOOK, C) == before and _canceled(page, C), "the third keeps its picture of the cells before, and says so"


TAGS = """(id) => Object.fromEntries([...document.querySelectorAll(`.tile[data-tile-id="${id}"] .ps-tag`)].filter((e) => e.offsetParent).map((e) => [e.dataset.tag, e.textContent.trim()]))"""


def _refused(page, plot):  # noqa: F811
    """Export pressed by the user: no file comes, and the plot says so."""
    files = []
    page.on("download", lambda one: files.append(one))
    _press(page, plot, "png", "full")
    _wait(page, lambda: files or "export" in page.evaluate(TAGS, plot), "a file or a word", timeout=20)
    assert not files, "AT THE QUESTION: the file would name a table's filter that its picture does not have"
    page.keyboard.press("Escape")


@pytest.mark.parametrize("end", ["Cancel", "other cells asked for and given up"])
def test_a_large_plot_says_that_its_filter_is_not_applied_however_its_load_ends(page, interact_server, end):  # noqa: F811
    """A link to a plot filtered by a table, and more cells than a filter is applied to: every cell is drawn, the plot says so and gives no file."""
    plot, link = "cell-plot-L", _link(interact_server, table_filter=True, search="5")
    page.goto(link)
    _wait(page, lambda: "table-large" in page.evaluate(TAGS, plot), "the case: with nothing pressed it is said")
    said = page.evaluate(TAGS, plot)["table-large"]
    _as_it_is_drawn(page, link)
    if end == "Cancel":
        press(page, _tile(plot), "cancel")
    else:
        release, _ = _held(page, "/data/cells")
        _choose(page, 100)
        _cancel_the_change(page, plot)
        release()
    _go_on(page)
    assert page.evaluate(NOW) == 200, "the case: the page has all its cells"
    assert page.evaluate(TAGS, plot).get("table-large") == said, "AT THE QUESTION: what is not applied is said"
    _refused(page, plot)


SEEN = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`), points = (gd?.data || []).filter((one) => one.meta === 'az-points');
    if (!points.length || !gd._fullLayout) return {}; const bar = gd.data.find((one) => one.marker?.showscale)?.marker, f = gd._fullLayout.scene || gd._fullLayout, y = f.yaxis;
    return { ticks: [...gd.querySelectorAll('.cbaxis text')].map((e) => e.textContent), bar: JSON.stringify(bar ? [bar.cmin, bar.cmax, bar.colorscale, !!bar.reversescale] : null),
        points: JSON.stringify(points.map((t) => [t.name, t.x.length, t.marker.color, Array.from(t.x).slice(0, 6)])), axes: JSON.stringify([f.xaxis.showgrid, y.autorange === 'reversed' || y.range[0] > y.range[1], y.scaleanchor || f.xaxis.scaleanchor || null]) }; }"""
#: what the user changes while the large plot is drawn: the control, and whether the plot is one in 3D
CHANGES = {"log scale": ("log-color", False), "center at 0": ("center-colormap", False), "reverse, 3D": ("reverse-colormap", True)}


def _use(page, control):  # noqa: F811
    assert _menu_control(A, control, "toggle")(page) is not False, f"the case: {control} can be pressed"


def _seen(page, due):  # noqa: F811
    for part in due:
        _wait(page, lambda: page.evaluate(SEEN, A).get(part) == due[part], f"AT THE QUESTION: {part}", timeout=10)


def _changed_after(page, link, control):  # noqa: F811
    """What is due: the plot whose option is changed when it stands."""
    before = page.evaluate(SEEN, A)
    _use(page, control)
    _wait(page, lambda: page.evaluate(SEEN, A) not in ({}, before), "the case: the change is seen in a plot that stands", timeout=20)
    wait_until_settled(page)
    return page.evaluate(SEEN, A)


@pytest.mark.parametrize("change", CHANGES)
def test_a_change_made_while_a_large_plot_is_drawn_is_drawn_too(page, large_3d_server, change):  # noqa: F811
    """The user changes an option while many points are drawn, for a second or more: the plot is the one of the options, as if they had been changed after it."""
    control, solid = CHANGES[change]
    link = _open_first(page, large_3d_server, {A: {**LOG, "z": COUNTS} if solid else LOG})
    due = _changed_after(page, link, control)
    _as_it_is_drawn(page, link)
    _use(page, control)
    _go_on(page)
    _seen(page, due)


PICK = """([id, axis, which, value]) => { const e = document.querySelector(`.tile[data-tile-id="${id}"] .axis-${which}-select[data-axis="${axis}"]`);
    if (![...e.options].some((one) => one.value === value)) e.add(new Option(value, value)); jQuery(e).val(value).trigger('change');
    const now = window.PanelManager.getPanel(id).getConfig()[axis]; return which === 'key' ? now.key : now.column; }"""
GENE = {"type": "layer", "key": "X", "column": "GENE001", "locked": True}


def _pick(page, axis, which, value):  # noqa: F811
    assert page.evaluate(PICK, [A, axis, which, value]) == value, "the case: the setting is the one chosen"


def _hold_before_the_drawing(page):  # noqa: F811
    """The values of the next drawing are read, and it waits before it takes the plot's options; then, once let past that, as its points are drawn."""
    page.evaluate("() => { window.__annzarroLargeDrawsHeld = 0; window.__annzarroHoldLargeDraw = new Promise((done) => { window.__valuesThere = done; }); }")
    page.evaluate(f"() => ({LATE})('the drawing')")


def _let_past(page):  # noqa: F811
    page.evaluate("() => window.__valuesThere()")
    page.wait_for_function("() => window.__steps > 0", timeout=60000)


def _whole(page, server, config):  # noqa: F811
    """What is due: the plot of this view, opened anew."""
    _open_first(page, server, {A: config})
    return page.evaluate(SEEN, A)


def test_cells_without_a_value_hidden_while_the_colors_of_the_groups_are_read(page, large_3d_server):  # noqa: F811
    """The user colors by another grouping, whose own colors are read as the plot is drawn, and presses "Hide NaN" in that time, on a slow connection."""
    def by(key):
        return {**KINDS[A], "color": {"type": "obs", "key": key, "column": ""}}
    _whole(page, large_3d_server, by("cell_type"))
    _use(page, "hide-nan")
    wait_until_settled(page)
    due = page.evaluate(SEEN, A)
    page.add_init_script(WATCH_COLOUR_READ)
    _whole(page, large_3d_server, by("leiden"))
    page.evaluate("() => { window.__drawReadsColours = false; }")
    release, _ = _held(page, "/data/uns/")
    _pick(page, "color", "key", "cell_type")
    page.wait_for_function("() => window.__drawReadsColours === true", timeout=60000)
    _use(page, "hide-nan")
    release()
    wait_until_settled(page)
    _seen(page, due)


def test_an_option_changed_and_changed_back_while_a_large_plot_is_drawn(page, large_3d_server):  # noqa: F811
    """The user chooses another axis, reverses the colors while its values load, and once more while the points are drawn: the plot is the one of the button as it is now."""
    due = _whole(page, large_3d_server, {**LOG, "x": {**GENE, "column": "GENE002"}})
    _whole(page, large_3d_server, {**LOG, "x": GENE})
    _hold_before_the_drawing(page)
    _pick(page, "x", "column", "GENE002")
    page.wait_for_function("() => window.__annzarroLargeDrawsHeld > 0", timeout=60000)
    _use(page, "reverse-colormap")
    _let_past(page)
    _use(page, "reverse-colormap")
    _go_on(page)
    _seen(page, due)


def test_an_axis_chosen_while_a_large_plot_is_drawn_has_its_own_values(page, large_3d_server):  # noqa: F811
    """The user goes from one embedding to another and back, reverses the colors, and chooses the other one again at once; the list of its columns comes late: no value
    stands under another axis' name."""
    _whole(page, large_3d_server, LOG)
    _pick(page, "x", "key", "X_pca")
    wait_until_settled(page)
    _use(page, "reverse-colormap")
    wait_until_settled(page)
    due = page.evaluate(SEEN, A)
    _use(page, "reverse-colormap")
    wait_until_settled(page)
    _pick(page, "x", "key", "X_umap")
    wait_until_settled(page)
    assert page.evaluate(SEEN, A)["points"] != due["points"], "the case: the two axes have other values"
    _hold_before_the_drawing(page)
    _use(page, "reverse-colormap")
    page.wait_for_function("() => window.__annzarroLargeDrawsHeld > 0", timeout=60000)
    page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js'), own = DataManager.getDatasetStructure, late = new Promise((done) => { window.__listThere = done; });
        DataManager.getDatasetStructure = async function (...args) { DataManager.getDatasetStructure = own; await late; return own.apply(this, args); }; }""")
    _pick(page, "x", "key", "X_pca")
    _let_past(page)
    page.evaluate("() => window.__listThere()")
    _go_on(page)
    _seen(page, due)


def test_undo_while_a_large_plot_is_drawn_with_a_change_it_took_along(page, large_3d_server):  # noqa: F811
    """A guard: the change made while the values load is in the drawing; Undo then builds the plot anew, and it is the one of the address."""
    _whole(page, large_3d_server, {**LOG, "x": GENE})
    page.wait_for_function("() => !!(history.state && history.state.azPage)", timeout=20000)
    expect_stays(lambda: page.evaluate("() => history.state.azIdx || 0") == 0, "for 3 s a view just opened takes what no hand changed as its own", page=page, seconds=3.5, interval=0.5)
    _hold_before_the_drawing(page)
    _pick(page, "x", "column", "GENE002")
    page.wait_for_function("() => window.__annzarroLargeDrawsHeld > 0", timeout=60000)
    _use(page, "reverse-colormap")
    page.wait_for_function("() => (history.state.azIdx || 0) > 0", timeout=20000)
    at = page.evaluate("() => history.state.azIdx")
    _let_past(page)
    page.click("#view-undo")
    page.wait_for_function("(at) => (history.state.azIdx || 0) === at - 1", arg=at, timeout=20000)
    _go_on(page)
    shown, link = page.evaluate(SEEN, A), page.url
    page.goto("about:blank")
    page.goto(link)
    page.wait_for_function("(id) => document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)?.calcdata", arg=A, timeout=60000)
    wait_until_settled(page)
    assert shown == page.evaluate(SEEN, A), "AT THE QUESTION: the plot is the one of its address"
