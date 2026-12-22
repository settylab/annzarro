"""Which points a Cell Plot draws and the range its colour bar covers, in a normal and in a large plot (0.9.9).

The same configuration must give the same points and the same range on both paths, and after a redraw. Each test opens a store made
for it: an embedding with gaps and a number with infinities. A limit nobody set is null in the config and follows the data; a number
is a limit the user set.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import numpy as np
import pytest

from annzarro.tests.browser import test_focus_outside_subset as _focus
from annzarro.tests.browser.rapid_helpers import Holder
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_names_dataset_scope import _serve
from annzarro.tests.browser.test_render_drift import CP, CT_TABLE, GP, OBS, ROW as LAYER, TILE, UMAP, _encode, _link, _new_page, _settle, _view, browser  # noqa: F401
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.core import grouping_store as gstore

BASE = gstore.make_data()
N = gstore.N_OBS
SIGNED = BASE.obs["signed"].to_numpy()
IN_TABLE = (BASE.obs["cell_type"] == "B cell").to_numpy()
TEXT_NUMBERS = np.arange(len(BASE.obs)) / 2 + 1.5      # stored as text, all different: written as text, not as a category
TEXT_DATES = (np.datetime64("2021-02-05") + np.arange(N).astype("timedelta64[D]")).astype(str).tolist()
POSITIVE = np.exp(SIGNED)                # above 0, for Log
NO_PLACE = np.abs(SIGNED) > 1.5          # the cells with the largest values have no place in X_gaps
INFINITE = np.arange(N) % 60 == 7        # 20 cells whose value in obs "infinite" is +inf or -inf


def _data():
    """The grouping fixture and the columns these tests need."""
    obs, obsm = BASE.obs.copy(), dict(BASE.obsm)
    obs["text_numbers"] = [str(v) for v in TEXT_NUMBERS]
    obs["text_dates"] = TEXT_DATES
    gaps = BASE.obsm["X_umap"].copy()
    gaps[NO_PLACE, 0] = np.nan
    obsm["X_gaps"] = gaps
    infinite = SIGNED.copy()
    infinite[INFINITE] = np.where(np.arange(INFINITE.sum()) % 2 == 0, np.inf, -np.inf)
    obs["infinite"] = infinite
    obs["positive"] = POSITIVE
    return gstore.GroupingData(obs, BASE.x, BASE.logged, BASE.counts, obsm, BASE.obsp)


DATA = _data()


@pytest.fixture(scope="module", params=["normal", "large"])
def served(request, tmp_path_factory):
    """(root, store, whether its plots are large: above 10 points)."""
    def make(path):
        gstore.make_store(str(path), "csc", "zarr", data=DATA)
        return str(path)
    original = _focus._make_store
    _focus._make_store = make
    large = request.param == "large"
    try:
        proc, root, store = _serve(tmp_path_factory, "ui:\n  defaults:\n    large_plot_points: 10\n" if large else None)
    finally:
        _focus._make_store = original
    yield root, store, large
    proc.terminate()
    proc.wait(10)


READ = """(sel) => { const gd = document.querySelector(sel + ' .js-plotly-plot');
  const at = (t, i) => t.x[i] !== null && t.y[i] !== null && !Number.isNaN(Number(t.x[i])) && !Number.isNaN(Number(t.y[i]));
  const drawn = (t) => { let n = 0; for (let i = 0; i < (t.x || []).length; i++) if (at(t, i)) n++; return n; };
  const bar = gd.data.find((t) => t.marker && t.marker.colorscale !== undefined && t.marker.cmin !== undefined);
  const points = gd.data.filter((t) => t.meta !== 'az-legend' && t.meta !== 'az-colorbar');
  const names = gd.data.filter((t) => t.showlegend !== false && t.name);
  return { large: !!gd.__isLarge, range: bar ? [bar.marker.cmin, bar.marker.cmax] : null,
    points: points.reduce((n, t) => n + drawn(t), 0), grey: points.filter((t) => t.name === 'Not in table').reduce((n, t) => n + drawn(t), 0),
    legend: Object.fromEntries(names.map((t) => [t.name, points.filter((p) => (p.legendgroup || p.name) === (t.legendgroup || t.name)).reduce((n, p) => n + drawn(p), 0)])) }; }"""


class Plot:
    """One Cell Plot, opened from a link, beside a Cell Table searched for "B cell"."""

    def __init__(self, page, served, **config):
        root, store, self.large = served
        self.page = page
        cfg = {"id": CP, "title": "Cell Plot 1", "x": UMAP(0), "y": UMAP(1), "z": None, "highlightFocusedCell": False, **config}
        table = {"id": CT_TABLE, "title": "Cells", "columns": [OBS("cell_type")], "searchText": "B cell"}
        configs, ids = ({CP: cfg, CT_TABLE: table}, [CP, CT_TABLE]) if "tableFilter" in config else ({CP: cfg}, [CP])
        page.goto(_link((root, store), _encode(_view(configs, ids))))
        self.settle()

    def settle(self):
        _settle(self.page, CP, "plot")

    def read(self):
        got = self.page.evaluate(READ, TILE.format(CP))
        assert got["large"] is self.large
        return got

    def redraw(self):
        """The whole plot is loaded and drawn anew, as a change of an axis or of the drawing mode does."""
        self.page.evaluate("(id) => window.PanelManager.getPanel(id).refreshPlot()", CP)
        self.settle()

    def type_bound(self, which, value):
        self.page.fill(f"#color-{which}-{CP}", str(value))
        self.page.press(f"#color-{which}-{CP}", "Enter")
        until(self.page, "([id, key, v]) => window.PanelManager.getPanel(id).getConfig()[key] === v", [CP, f"color{which.title()}", value])
        self.settle()


@pytest.fixture
def page(browser):  # noqa: F811
    ctx, page = _new_page(browser)
    yield page
    errors = list(page.errors)
    ctx.close()
    assert not errors, errors


# ------------------------------------------------------------------ limits that were typed

def test_typed_limits_hold_when_the_plot_is_drawn_anew(page, served):
    plot = Plot(page, served, color=OBS("signed"), hideOutliers=True)
    assert plot.read()["range"] == pytest.approx([SIGNED.min(), SIGNED.max()])
    plot.type_bound("min", -1)
    plot.type_bound("max", 1)
    plot.redraw()
    got = plot.read()
    assert got["range"] == [-1, 1]
    assert got["points"] == int((np.abs(SIGNED) <= 1).sum())


def test_a_limit_typed_at_a_value_of_the_data_holds_through_two_redraws(page, served):
    """With Hide outliers on, the largest value left is the typed Max itself: it must not pass for the data's own end."""
    top = float(np.sort(SIGNED)[-50])
    plot = Plot(page, served, color=OBS("signed"), hideOutliers=True)
    plot.type_bound("max", top)
    for _ in range(2):
        plot.redraw()
        got = plot.read()
        assert got["range"] == pytest.approx([SIGNED.min(), top])
        assert got["points"] == N - 49


def test_with_center_at_0_the_limits_of_a_link_are_the_bars_too(page, served):
    """Hide outliers hid by the typed limits while the bar covered the whole data."""
    plot = Plot(page, served, color=OBS("signed"), hideOutliers=True, centeringActive=True, colorMin=-1, colorMax=1)
    for _ in range(2):
        got = plot.read()
        assert got["range"] == [-1, 1]
        assert got["points"] == int((np.abs(SIGNED) <= 1).sum())
        plot.redraw()


def test_typed_limits_hold_beside_the_points_a_table_greys_out(page, served):
    if served[2]:
        pytest.skip("a large plot applies no table filter")
    plot = Plot(page, served, color=OBS("signed"), hideOutliers=True, tableFilter=CT_TABLE, removeNonTableEntries=False)
    plot.type_bound("min", -1)
    plot.type_bound("max", 1)
    plot.redraw()
    got = plot.read()
    assert got["range"] == [-1, 1]
    assert (got["grey"], got["points"] - got["grey"]) == (int((~IN_TABLE).sum()), int((IN_TABLE & (np.abs(SIGNED) <= 1)).sum()))


def test_limits_nobody_typed_still_follow_the_data(page, served):
    """Only the table's cells, then every cell again: the range is that of the cells drawn each time, and Hide outliers hides none."""
    if served[2]:
        pytest.skip("a large plot applies no table filter")
    plot = Plot(page, served, color=OBS("signed"), hideOutliers=True, tableFilter=CT_TABLE, removeNonTableEntries=True)
    some = SIGNED[IN_TABLE]
    got = plot.read()
    assert (got["points"], got["range"]) == (some.size, pytest.approx([some.min(), some.max()]))
    page.evaluate("([id]) => { const p = window.PanelManager.getPanel(id); p.updateConfig({ ...p.getConfig(), tableFilter: 'none' }); }", [CP])
    plot.settle()
    plot.redraw()
    got = plot.read()
    assert (got["points"], got["range"]) == (N, pytest.approx([SIGNED.min(), SIGNED.max()]))


def test_another_colour_takes_its_own_range(page, served):
    plot = Plot(page, served, color=OBS("signed"))
    plot.type_bound("max", 1)
    page.select_option(f'{TILE.format(CP)} select.axis-key-select[data-axis="color"]', "score")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.key === 'score'", CP)
    plot.settle()
    plot.redraw()
    score = BASE.obs["score"].to_numpy()
    assert plot.read()["range"] == pytest.approx([score.min(), score.max()])


@pytest.mark.parametrize("through", ["link", "undo"])
def test_under_log_limits_nobody_typed_follow_the_data_after_a_link_or_undo(page, served, through):
    """A config holds 10^limit in 12 digits: the limit that came back differed in a late digit and passed for a typed one."""
    log = {**OBS("positive"), "log": True}
    plot = Plot(page, served, color=log)
    whole = pytest.approx([np.log10(POSITIVE.min()), np.log10(POSITIVE.max())])
    assert plot.read()["range"] == whole
    if through == "link":
        config = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", CP)
        assert (config["colorMin"], config["colorMax"]) == (None, None), "nobody set them"
        page.goto("about:blank")
        plot = Plot(page, served, **{k: v for k, v in config.items() if k not in ("id", "title")})
    else:
        page.click(f"#reverse-colormap-{CP}")           # Undo notes the user's own clicks only
        until(page, "(id) => window.PanelManager.getPanel(id).getConfig().colorReversed === true", CP)
        plot.settle()
        page.click(f"#plot-undo-{CP}:not([disabled])")
        until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().colorReversed", CP)
        plot.settle()
    assert plot.read()["range"] == whole
    page.select_option(f'{TILE.format(CP)} select.axis-key-select[data-axis="x"]', "X_gaps")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().x.key === 'X_gaps'", CP)
    plot.settle()
    plot.redraw()                                       # a normal plot changes an axis in place and keeps its range until then
    placed = np.log10(POSITIVE[~NO_PLACE])
    got = plot.read()
    assert (got["points"], got["range"]) == (placed.size, pytest.approx([placed.min(), placed.max()]))


def test_center_at_0_after_one_typed_limit_centres_on_the_larger_end_and_keeps_the_limit(page, served):
    """Center at 0 is drawn from the range: the typed Max and the data's Min. Off again, the typed Max is still the bar's end."""
    plot = Plot(page, served, color=OBS("signed"))
    plot.type_bound("max", 1)
    assert plot.read()["range"] == pytest.approx([SIGNED.min(), 1])
    top = max(abs(SIGNED.min()), 1)
    for on, want in ((True, [-top, top]), (False, [SIGNED.min(), 1])):
        page.evaluate("(id) => document.getElementById(`center-colormap-${id}`).click()", CP)
        until(page, "([id, on]) => !!window.PanelManager.getPanel(id).getConfig().centeringActive === on", [CP, on])
        plot.settle()
        assert plot.read()["range"] == pytest.approx(want)


# ------------------------------------------------------------------ limits nobody set, over other cells

ROW = {cell: i for i, cell in enumerate(BASE.obs.index)}
CONFIG = "(id) => JSON.parse(JSON.stringify(window.PanelManager.getPanel(id).getConfig()))"


def _show(plot, n):
    """Show `n` cells (None: all), as the Subset dialog does; the rows of the cells shown."""
    page = plot.page
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    if page.is_checked("#subset-enabled") != (n is not None):
        page.click("#subset-enabled")
    if n is not None:
        if page.is_checked("#subset-n-all"):
            page.click("#subset-n-all")
        page.fill("#subset-n", str(n))
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.click("#subset-apply")
    page.wait_for_selector("#subset-modal", state="hidden")
    return _shown(plot, n or N)


def _shown(plot, n):
    until(plot.page, """async (n) => { const { DataManager } = await import('/static/js/data-manager.js');
        return (DataManager.getCells() || []).length === n; }""", n)
    plot.settle()
    assert plot.read()["points"] <= n
    # a large plot reads no names: they are asked for here
    names = plot.page.evaluate("""async () => { const { DataManager } = await import('/static/js/data-manager.js');
        const cells = DataManager.getCells(), rows = Array.from({ length: cells.length }, (_, i) => i);
        for (let i = 0; i < rows.length; i += 200) await DataManager.ensureCellNames(rows.slice(i, i + 200));
        return rows.map((i) => String(cells[i])); }""")
    assert all(c in ROW for c in names), names[:3]
    return np.array([ROW[c] for c in names])


def _ends(values):
    return pytest.approx([values.min(), values.max()])


def _colour(log):
    return ({**OBS("positive"), "log": True}, np.log10(POSITIVE)) if log else (OBS("signed"), SIGNED)


@pytest.mark.parametrize("log", [False, True], ids=["linear", "log"])
def test_undo_after_other_cells_are_shown_gives_the_range_of_those_cells(page, served, log):
    """Undo opens the config from before, whose limits are those of all the cells: nobody set them."""
    color, values = _colour(log)
    plot = Plot(page, served, color=color)
    page.click(f"#reverse-colormap-{CP}")
    page.wait_for_selector(f"#plot-undo-{CP}:not([disabled])")
    some = _show(plot, 300)
    assert values[some].max() < values.max(), "the cells shown have another range"
    page.click(f"#plot-undo-{CP}:not([disabled])")
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().colorReversed", CP)
    plot.settle()
    for _ in range(2):
        shown = _shown(plot, page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length"))
        assert plot.read()["range"] == _ends(values[shown])
        plot.redraw()


@pytest.mark.parametrize("log", [False, True], ids=["linear", "log"])
@pytest.mark.parametrize("way", ["link", "panel-set"])
def test_a_config_saved_with_other_cells_opens_with_the_range_of_the_cells_shown(page, served, way, log):
    """Saved with 300 cells, opened over all of them, with Hide outliers on: it hid the cells outside the old range."""
    color, values = _colour(log)
    plot = Plot(page, served, color=color, hideOutliers=True)
    some = _show(plot, 300)
    plot.redraw()
    assert plot.read()["range"] == _ends(values[some])
    if way == "link":
        config = page.evaluate(CONFIG, CP)
        page.goto("about:blank")
        plot = Plot(page, served, **config)
    else:
        page.evaluate("""async () => { const view = JSON.parse(JSON.stringify(window.sessionManager.captureView()));
            window.__set = { name: 'three hundred', view: { ...view, subset: null } }; }""")
        _show(plot, None)
        said = page.evaluate("() => window.sessionManager.loadSessionDocument(window.__set, { mode: 'current' })")
        assert said["status"] == "success", said
        _shown(plot, N)
    for _ in range(2):
        got = plot.read()
        assert (got["points"], got["range"]) == (N, _ends(values))
        plot.redraw()


def test_a_config_of_a_large_plot_opened_as_a_normal_one_follows_the_cells_shown(page, served):
    """A large plot holds the values in single precision, so the ends differ in a late digit between the two drawing modes."""
    if not served[2]:
        pytest.skip("the config is a large plot's")
    color, values = _colour(True)
    plot = Plot(page, served, color=color)
    config = page.evaluate(CONFIG, CP)
    page.goto("about:blank")
    plot = Plot(page, (*served[:2], False), **{**config, "drawMode": "normal"})
    assert plot.read()["range"] == _ends(values)
    some = _show(plot, 300)
    assert plot.read()["range"] == _ends(values[some])


@pytest.mark.parametrize("log", [False, True], ids=["linear", "log"])
def test_a_typed_limit_stays_over_other_cells_after_a_link_and_back(page, served, log):
    """Also one typed at the data's own largest value: the config says that it was typed. Min, which nobody set, follows the data."""
    color, values = _colour(log)
    top = float(f"{(POSITIVE if log else SIGNED).max():.12g}")      # as a config stores it
    plot = Plot(page, served, color=color)
    plot.type_bound("max", top)
    some = _show(plot, 300)
    assert values[some].max() < values.max()
    want = pytest.approx([values[some].min(), values.max()])
    for _ in range(2):
        assert plot.read()["range"] == want
        plot.redraw()
    config = page.evaluate(CONFIG, CP)
    page.go_back()
    _shown(plot, N)
    plot.redraw()
    assert plot.read()["range"] == _ends(values)
    page.goto("about:blank")
    plot = Plot(page, served, **config)
    assert plot.read()["range"] == _ends(values), "Min follows the cells shown, Max is the typed one"
    some = _show(plot, 300)
    assert plot.read()["range"] == pytest.approx([values[some].min(), values.max()])


def test_a_config_of_an_earlier_version_opens_with_its_limits(page, served):
    """Earlier versions stored the data's ends too: every number of a config is read as a limit the user set, and holds."""
    plot = Plot(page, served, color=OBS("signed"), hideOutliers=True, colorMin=float(SIGNED.min()), colorMax=1.0, colorRangeUnits="data")
    got = plot.read()
    assert (got["points"], got["range"]) == (int((SIGNED <= 1).sum()), pytest.approx([SIGNED.min(), 1]))
    some = _show(plot, 300)
    assert plot.read()["range"] == pytest.approx([SIGNED.min(), 1])


@pytest.mark.parametrize("hide", [False, True], ids=["all", "hide-outliers"])
def test_a_centred_config_of_an_earlier_version_opens_centred_on_its_limits(page, served, hide):
    """Read as it is, no rule of its own: its limits hold, in both drawing modes alike (v0.9.8 centred on the data)."""
    plot = Plot(page, served, color=OBS("signed"), hideOutliers=hide, centeringActive=True, colorMin=-1, colorMax=1, colorRangeUnits="data")
    drawn = SIGNED[np.abs(SIGNED) <= 1] if hide else SIGNED
    for _ in range(2):
        got = plot.read()
        assert (got["points"], got["range"]) == (drawn.size, [-1, 1])
        plot.redraw()


def test_a_number_coloured_again_after_groups_starts_with_its_own_range(page, served):
    """The limit typed before the groups was that colour's: both drawing modes let it go."""
    plot = Plot(page, served, color=OBS("signed"))
    plot.type_bound("max", 1)
    for key in ("cell_type", "signed"):
        page.select_option(f'{TILE.format(CP)} select.axis-key-select[data-axis="color"]', key)
        until(page, "([id, k]) => window.PanelManager.getPanel(id).getConfig().color.key === k", [CP, key])
        plot.settle()
    for _ in range(2):
        assert plot.read()["range"] == _ends(SIGNED)
        plot.redraw()


def test_an_emptied_limit_follows_the_data_and_the_other_stays(page, served):
    plot = Plot(page, served, color=OBS("signed"))
    plot.type_bound("min", -1)
    plot.type_bound("max", 1)
    page.fill(f"#color-min-{CP}", "")
    page.press(f"#color-min-{CP}", "Enter")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().colorMin === null", CP)
    plot.settle()
    for _ in range(2):
        assert plot.read()["range"] == pytest.approx([SIGNED.min(), 1])
        plot.redraw()


# ------------------------------------------------------------------ changes before the first draw

COUNTS = BASE.counts[1]             # the genes' counts in one cell, the Gene Plot's colour
AXIS = '{} select.axis-key-select[data-axis="{}"]'


NOT_DRAWN = "(s) => !document.querySelector(s + ' .js-plotly-plot')?._fullLayout"


def _open_held(page, served, pid, config):
    """Open a link and hold back the replies its plot draws from; the controls are live and nothing is drawn."""
    tile = TILE.format(pid)
    holder = Holder(page, series_only=True)
    holder.hold()
    cfg = {"id": pid, "title": "Plot 1", "z": None, ("highlightFocusedGene" if pid == GP else "highlightFocusedCell"): False, "colorRangeUnits": "data", **config}
    page.goto(_link(served[:2], _encode(_view({pid: cfg}, [pid]))))
    page.wait_for_selector(f'{tile} [data-axis-controls="ready"]')
    holder.settle(1)
    return holder


def _choose(page, pid, changes):
    """Make `changes` (axis, key) one after the other while the replies are held back."""
    tile = TILE.format(pid)
    nothing_drawn = lambda: page.evaluate(NOT_DRAWN, tile)  # noqa: E731
    for axis, key in changes:
        page.select_option(AXIS.format(tile, axis), key)
        until(page, "([id, a, k]) => window.PanelManager.getPanel(id).getConfig()[a].key === k", [pid, axis, key])
        expect_stays(nothing_drawn, "the replies are held back, so each change replaces a load that has drawn nothing", page=page)


def _changed_before_the_first_draw(page, served, pid, config, changes):
    """Open a link held back, make `changes`, let the replies through; the range drawn and the config then."""
    holder = _open_held(page, served, pid, config)
    _choose(page, pid, changes)
    return _drawn_then(page, served, pid, holder)


def _drawn_then(page, served, pid, holder):
    tile = TILE.format(pid)
    holder.drain()
    page.wait_for_selector(f"{tile} .js-plotly-plot")
    _settle(page, pid, "plot")
    got = page.evaluate(READ, tile)
    assert got["large"] is (served[2] and pid == CP), "a Gene Plot is never a large plot here"
    return got["range"], page.evaluate(CONFIG, pid)


@pytest.mark.parametrize("panel", ["cell-plot", "gene-plot"])
def test_limits_of_a_link_hold_when_its_first_load_is_replaced_twice(page, served, panel):
    """Nothing is drawn yet, so the limits are the link's. They were dropped."""
    if panel == "cell-plot":
        pid, limits, changes = CP, [-1, 1], [("x", "X_gaps"), ("x", "X_umap")]
        config = {"x": UMAP(0), "y": UMAP(1), "color": OBS("signed")}
        assert SIGNED.min() < -1 and SIGNED.max() > 1
    else:
        cell = gstore.cell(1)
        pid, limits, changes = GP, [COUNTS.min() + 0.25, COUNTS.max() - 0.25], [("x", "X"), ("x", "logged")]
        config = {axis: {**LAYER(layer), "column": cell, "locked": True} for axis, layer in (("x", "logged"), ("y", "X"), ("color", "counts"))}
        assert COUNTS.max() > COUNTS.min() + 0.5
    limits = [float(v) for v in limits]
    drawn, after = _changed_before_the_first_draw(page, served, pid, {**config, "colorMin": limits[0], "colorMax": limits[1]}, changes)
    assert drawn == pytest.approx(limits)
    assert [after["colorMin"], after["colorMax"]] == pytest.approx(limits), "the config still holds them"


@pytest.mark.parametrize("changes", [[("color", "score")], [("x", "X_gaps"), ("color", "score"), ("x", "X_umap")]], ids=["colour", "x-colour-x"])
def test_another_colour_chosen_before_the_first_draw_has_its_own_range(page, served, changes):
    """The limits of the link are those of the colour it was saved with."""
    config = {"x": UMAP(0), "y": UMAP(1), "color": OBS("signed"), "colorMin": -1, "colorMax": 1}
    drawn, _ = _changed_before_the_first_draw(page, served, CP, config, changes)
    assert drawn == _ends(BASE.obs["score"].to_numpy())


@pytest.mark.parametrize("back", [False, True], ids=["another", "and-back"])
@pytest.mark.parametrize("panel", ["cell-plot", "gene-plot"])
def test_a_copy_made_after_another_colour_was_picked_has_no_limits_of_the_old_one(page, served, panel, back):
    """Before the first picture: a link, a duplicate and a panel set are made from the config, which kept the old colour's limits as set."""
    if panel == "cell-plot":
        pid, old, new, config = CP, "signed", "score", {"x": UMAP(0), "y": UMAP(1), "color": OBS("signed")}
        values = {"signed": SIGNED, "score": BASE.obs["score"].to_numpy()}
    else:
        pid, old, new, cell = GP, "counts", "logged", gstore.cell(1)
        config = {axis: {**LAYER(layer), "column": cell, "locked": True} for axis, layer in (("x", "logged"), ("y", "X"), ("color", "counts"))}
        values = {"counts": COUNTS, "logged": BASE.logged[1]}
    holder = _open_held(page, served, pid, {**config, "colorMin": 0.5, "colorMax": 1})
    _choose(page, pid, [("color", new)] + ([("color", old)] if back else []))
    copy = page.evaluate(CONFIG, pid)
    want = _ends(values[old if back else new])
    drawn, _ = _drawn_then(page, served, pid, holder)
    assert drawn == want
    page.goto("about:blank")
    page.goto(_link(served[:2], _encode(_view({pid: copy}, [pid]))))
    _settle(page, pid, "plot")
    assert page.evaluate(READ, TILE.format(pid))["range"] == want, "the copy has the range of its own colour"


def test_a_limit_typed_after_another_colour_was_picked_holds_at_the_first_draw(page, served):
    """The colour arrives before an axis, so the boxes show while nothing is drawn. Clicked and typed as a user does."""
    holder = _open_held(page, served, CP, {"x": UMAP(0), "y": UMAP(1), "color": OBS("signed"), "colorMin": -1, "colorMax": 1})
    box = page.locator(f"#color-max-{CP}")
    assert not box.is_visible()
    assert holder.release_matching(lambda url: "signed" in url), "the case: the colour arrives, the axes do not"
    if served[2]:
        expect_stays(lambda: not box.is_visible() and page.evaluate(NOT_DRAWN, TILE.format(CP)),
                     "a large plot shows the boxes with its first picture only: nobody can type before it", page=page, seconds=2)
        return
    box.wait_for(state="visible")
    _choose(page, CP, [("color", "score")])
    score = BASE.obs["score"].to_numpy()
    typed = round(float(np.median(score)), 3)
    assert score.min() < typed < score.max()
    box.click()
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.type(str(typed))
    page.keyboard.press("Enter")
    until(page, "([id, v]) => window.PanelManager.getPanel(id).getConfig().colorMax === v", [CP, typed])
    assert page.evaluate(NOT_DRAWN, TILE.format(CP)), "the case: typed before the first picture"
    drawn, config = _drawn_then(page, served, CP, holder)
    assert drawn == pytest.approx([score.min(), typed])
    assert config["colorMax"] == typed and config["colorMin"] is None, "the config says that the user set it, and the other follows the data"


# ------------------------------------------------------------------ points with no place

def test_a_new_config_with_center_at_0_and_no_limits_covers_the_points_with_a_place(page, served):
    """A large plot took it for a config of an earlier version and covered the cells that have no coordinates too, on other cells as well."""
    gaps = lambda c: {"type": "obsm", "key": "X_gaps", "column": str(c)}  # noqa: E731
    config = {"x": gaps(0), "y": gaps(1), "color": OBS("signed"), "centeringActive": True}
    seen = {}
    for mode in ["large", "normal"] if served[2] else ["normal"]:
        plot = Plot(page, (*served[:2], mode == "large"), **config, **({"drawMode": "normal"} if served[2] and mode == "normal" else {}))
        seen[mode] = []
        for n in (None, 200):
            rows = _show(plot, n) if n else np.arange(N)
            placed = SIGNED[rows][~NO_PLACE[rows]]
            assert placed.size < rows.size, "the case: some cells shown have no place"
            got, top = plot.read(), np.abs(placed).max()
            assert (got["points"], got["range"]) == (placed.size, pytest.approx([-top, top]))
            seen[mode].append(got["range"])
        page.goto("about:blank")
    if served[2]:
        assert np.allclose(seen["large"], seen["normal"], rtol=1e-6)


def test_the_range_is_that_of_the_points_with_a_place(page, served):
    """The bar of a large plot covered values of cells that have no coordinates, so that no point drawn had its end colours."""
    gaps = lambda c: {"type": "obsm", "key": "X_gaps", "column": str(c)}  # noqa: E731
    plot = Plot(page, served, x=gaps(0), y=gaps(1), color=OBS("signed"))
    placed = SIGNED[~NO_PLACE]
    for _ in range(2):
        got = plot.read()
        assert got["points"] == placed.size
        assert got["range"] == pytest.approx([placed.min(), placed.max()])
        plot.redraw()


def test_the_range_after_a_change_of_colour_is_that_of_the_points_with_a_place(page, served):
    """A change of the colour alone restyles a normal plot; its range is the one a fresh draw has."""
    gaps = lambda c: {"type": "obsm", "key": "X_gaps", "column": str(c)}  # noqa: E731
    plot = Plot(page, served, x=gaps(0), y=gaps(1), color=OBS("score"))
    page.select_option(f'{TILE.format(CP)} select.axis-key-select[data-axis="color"]', "signed")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.key === 'signed'", CP)
    plot.settle()
    placed = SIGNED[~NO_PLACE]
    assert plot.read()["range"] == pytest.approx([placed.min(), placed.max()])


# ------------------------------------------------------------------ infinite values

def test_an_infinite_value_is_no_value(page, served):
    """A normal plot draws it as a missing value; a large one drew it in an end colour, hid it as an outlier and kept it under Hide NaN."""
    finite = SIGNED[~INFINITE]
    plot = Plot(page, served, color=OBS("infinite"), hideOutliers=True)
    got = plot.read()
    assert (got["points"], got["range"]) == (N, pytest.approx([finite.min(), finite.max()]))      # no value is no outlier
    page.evaluate("([id]) => { const p = window.PanelManager.getPanel(id); p.updateConfig({ ...p.getConfig(), hideOutliers: false, hideNaN: true }); }", [CP])
    plot.redraw()
    got = plot.read()
    assert (got["points"], got["range"]) == (finite.size, pytest.approx([finite.min(), finite.max()]))


# ------------------------------------------------------------------ the boxes, Hide outliers and Lock range with limits nobody set

def test_an_arrow_step_on_one_box_leaves_the_other_limit_following_the_data(page, served):
    """The boxes show the data's ends for limits nobody set. Going in and out of them sets nothing; a step on Max sets Max alone."""
    plot = Plot(page, served, color=OBS("signed"))
    for which in ("min", "max", "min"):
        page.click(f"#color-{which}-{CP}")
    plot.settle()
    assert [page.evaluate(CONFIG, CP)[k] for k in ("colorMin", "colorMax")] == [None, None]
    page.press(f"#color-max-{CP}", "ArrowDown")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().colorMax !== null", CP)
    plot.settle()
    config = page.evaluate(CONFIG, CP)
    assert config["colorMin"] is None and config["colorMax"] < SIGNED.max()
    some = _show(plot, 300)
    assert plot.read()["range"] == pytest.approx([SIGNED[some].min(), config["colorMax"]])


def test_hide_outliers_with_limits_nobody_set_hides_no_cell(page, served):
    """Over fewer cells and back to all of them: the range is that of the cells shown each time, and no cell is an outlier."""
    plot = Plot(page, served, color=OBS("signed"), hideOutliers=True)
    for n in (300, None):
        rows = _show(plot, n)
        got = plot.read()
        assert (got["points"], got["range"]) == (rows.size, _ends(SIGNED[rows]))


def test_lock_range_holds_the_range_drawn_over_other_cells_and_another_colour(page, served):
    plot = Plot(page, served, color=OBS("signed"))
    page.evaluate("(id) => document.getElementById(`lock-range-${id}`).click()", CP)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().colorMin !== null", CP)
    assert [page.evaluate(CONFIG, CP)[k] for k in ("colorMin", "colorMax")] == _ends(SIGNED)
    _show(plot, 300)
    assert plot.read()["range"] == _ends(SIGNED)
    page.select_option(f'{TILE.format(CP)} select.axis-key-select[data-axis="color"]', "score")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.key === 'score'", CP)
    plot.settle()
    assert plot.read()["range"] == _ends(SIGNED)


def test_log_keeps_a_typed_limit_as_the_same_value(page, served):
    """A typed Max is the same data value under Log and back; Min, which nobody set, follows the data in each."""
    plot = Plot(page, served, color=OBS("positive"))
    top = float(f"{np.sort(POSITIVE)[-50]:.6g}")
    plot.type_bound("max", top)
    for log, want in ((True, [np.log10(POSITIVE.min()), np.log10(top)]), (False, [POSITIVE.min(), top])):
        page.evaluate("(id) => document.getElementById(`log-color-${id}`).click()", CP)
        until(page, "([id, on]) => !!window.PanelManager.getPanel(id).getConfig().color.log === on", [CP, log])
        plot.settle()
        assert plot.read()["range"] == pytest.approx(want)
        assert page.evaluate(CONFIG, CP)["colorMin"] is None
