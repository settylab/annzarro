"""The evaluator of the family cellplot reads what the page reads: the grouping's ``visible`` field, the grey points in the colour range, a category as
level text, the large-plot line, and the table trace's own range filter. Each case is computed by hand in numpy; each fix has a mutation of the
evaluator's own source that these tests (with ``test_review_cellplot.py``) catch.

``mutant`` compiles ``evaluators/cellplot.py`` with one textual edit and puts its functions in place of the evaluator's, so a mutation reaches the
wiring of the evaluator (what it passes to the reference functions), not only the reference functions themselves.
"""
import json
import shutil
import subprocess
import time
import types
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.evaluators import _normalize as normalize, cellplot
from annzarro.core import get_reader
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec import test_numbers_cellplot as lane
from annzarro.tests.agent.plotspec import test_review2_cellplot as review2
from annzarro.tests.agent.plotspec import test_review_cellplot as review

FAILS = (AssertionError, pytest.fail.Exception)       # what a test that fails raises
GROUPING = {"id": "cell-grouping-b", "version": 1, "partitionings": [{"source": cs.obs("with_na")}]}


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("cellplot_round2") / "store.zarr")


def mutant(monkeypatch, *edits):
    """The evaluator with each ``(old, new)`` edit made once in its source, in place of the real one."""
    source = Path(cellplot.__file__).read_text(encoding="utf-8")
    for old, new in edits:
        assert source.count(old) == 1, f"the mutation's text is not in the evaluator once: {old!r}"
        source = source.replace(old, new)
    made = types.ModuleType("cellplot_mutant")
    made.__file__ = cellplot.__file__
    exec(compile(source, cellplot.__file__, "exec"), made.__dict__)
    for rule, fn in made.EVALUATORS.items():
        monkeypatch.setitem(ev.EVALUATORS, rule, fn)


def grouped_colour(visible=None, inner=None, **plot):
    grouping = {**GROUPING, **({"visible": visible} if visible else {})}
    configs = {"cell-grouping-b": grouping, "cell-plot-c": {"id": "cell-plot-c", **cs.umap(color={"type": "cell-group", "key": "cell-grouping-b"}),
                                                              "hideNaN": True, **plot}}
    if inner is not None:
        configs["cell-grouping-a"] = inner
        grouping["partitionings"] = [{"source": {"type": "cell-group", "key": "cell-grouping-a"}}]
    return cs.panel_set("round2_groups", configs)


def drawn(answer):
    return nh.number(answer, "cell-plot-c#mask", "points.drop", "drawn")


# ------------------------------------------------------------------------------------------------ finding 3: a group turned off is not drawn

def test_groups_turned_off_by_except_are_not_drawn(path, data):
    answer = nh.run(grouped_colour({"mode": "except", "keys": [["c:group_a"]]}), path)
    level = data.obs["with_na"].astype(str).to_numpy()
    assert drawn(answer) == nh.held("int", int(np.count_nonzero(level != "group_a")))
    assert nh.number(answer, "cell-plot-c#mask", "points.drop", "no_color") == nh.held("int", 0)       # a hidden group is no missing colour


def test_with_no_group_off_every_cell_is_drawn(path):
    assert drawn(nh.run(grouped_colour(), path)) == nh.held("int", st.N_OBS)
    assert drawn(nh.run(grouped_colour({"mode": "except", "keys": []}), path)) == nh.held("int", st.N_OBS)   # the page stores none of this


def test_under_only_every_group_not_named_is_off(path, data):
    answer = nh.run(grouped_colour({"mode": "only", "keys": [["c:group_b"]]}), path)
    level = data.obs["with_na"].astype(str).to_numpy()
    assert drawn(answer) == nh.held("int", int(np.count_nonzero(level == "group_b")))


def test_a_level_turned_off_in_a_grouping_this_one_uses_is_refused(path):
    inner = {"id": "cell-grouping-a", "version": 1, "partitionings": [{"source": cs.obs("with_na")}], "visible": {"mode": "except", "keys": [["c:group_a"]]}}
    made = drawn(nh.run(grouped_colour(inner=inner), path))
    assert made.get("why") == "refused" and made.get("reason") == "groups_off_inner", made


VISIBLE_FIELDS = [None, {"mode": "x", "keys": []}, {"mode": "except", "keys": []}, {"mode": "only", "keys": []}, {"mode": "only"}, "text",
                  {"mode": "only", "keys": [["a"], ["a"], [], [""], ["@small"], "x", ["b", "c"], [1]]}, {"mode": "except", "keys": [["a"]], "extra": 1}]


def test_the_visible_field_is_read_as_the_page_normalises_it():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not on PATH")
    module = (Path(cellplot.__file__).parents[4] / "static" / "js" / "utils" / "group-visible.js").resolve().as_uri()
    script = (f"import {{ normalizeVisible }} from {json.dumps(module)};\n"
              f"const cases = {json.dumps(VISIBLE_FIELDS)};\n"
              "console.log(JSON.stringify(cases.map((c) => { const v = normalizeVisible(c, () => {}); return v && {mode: v.mode, keys: v.keys}; })));\n")
    out = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr[-2000:]
    norm = [normalize.normalize_visible(c) for c in VISIBLE_FIELDS]
    assert json.loads(out.stdout) == [v and {"mode": v["mode"], "keys": v["keys"]} for v in norm]


def test_mutation_the_visible_field_not_read_fails(monkeypatch, path, data):
    answer = nh.run(grouped_colour({"mode": "except", "keys": [["c:group_a"]]}), path)
    mutant(monkeypatch, ('    visible = config.get("visible")', "    visible = None; _ = config.get(\"visible\")"))
    wrong = nh.run(grouped_colour({"mode": "except", "keys": [["c:group_a"]]}), path)
    assert drawn(wrong) != drawn(answer)


def test_mutation_the_off_cells_not_left_out_of_drawn_fails(monkeypatch, path):
    mutant(monkeypatch, ("    m.counts[\"drawn\"] = int(np.count_nonzero(m.mask))\n", ""), ("full[\"mask\"] & ~off[t_idx]", "full[\"mask\"]"))
    assert drawn(nh.run(grouped_colour({"mode": "except", "keys": [["c:group_a"]]}), path)) == nh.held("int", st.N_OBS)


# ------------------------------------------------------------------------------------------------ finding 6: the grey points are in the colour range

def test_mutation_the_grey_points_left_out_of_the_colour_range_fails(monkeypatch, path, data):
    mutant(monkeypatch, ("        m.keep[o_idx] = shown\n", ""))
    with pytest.raises(FAILS):
        review.test_finding_grey_points_are_in_the_colour_range(path, data)


# ------------------------------------------------------------------------------------------------ finding 7: a category is level text

def _population_ctx(path, monkeypatch, levels, hide_nan=True):
    nodes = {**review._axes("p"), "p#color": {"panel": "p", "aspect": "color", "inputs": [], "steps": [],
                                              "source": {"slot": "obs", "key": "population", "axis": "cells"}},
             "p#mask": review._mask_node("p", hide_nan=hide_nan)}
    ctx = ev.Context({"nodes": nodes, "order": list(nodes)}, {}, lambda: (get_reader(str(path)), str(path)), time.monotonic)
    ctx.rows = None  # every cell: no subset step in this case
    real = ctx.read_source

    def read(source, rows="shown"):
        col = real(source, rows)
        return ev.Column(col.values, "category", levels) if source.get("key") == "population" else col
    monkeypatch.setattr(ctx, "read_source", read)
    return ctx, nodes


@pytest.mark.parametrize("text", ["nan", "NaN", "NAN", ""])
def test_a_level_the_page_reads_as_missing_is_hidden_by_hide_nan(path, data, monkeypatch, text):
    ctx, nodes = _population_ctx(path, monkeypatch, ["group_a", text, "group_c"])
    made = ev.EVALUATORS["points.drop"](ctx, "p#mask", nodes["p#mask"], nodes["p#mask"]["steps"][0])
    n = int(np.count_nonzero(data.obs["population"].astype(str).to_numpy() == "group_b"))
    assert (made["no_color"], made["color_nan"], made["drawn"]) == (n, n, st.N_OBS - n)


def test_a_level_named_nan_is_drawn_without_hide_nan(path, monkeypatch):
    ctx, nodes = _population_ctx(path, monkeypatch, ["group_a", "nan", "group_c"], hide_nan=False)
    assert ev.EVALUATORS["points.drop"](ctx, "p#mask", nodes["p#mask"], nodes["p#mask"]["steps"][0])["drawn"] == st.N_OBS


def test_a_colour_of_more_than_64_categories_under_hide_nan_is_refused_as_the_page_may_hold_ranks(path):
    nodes = {**review._axes("p"), "p#color": {"panel": "p", "aspect": "color", "inputs": [], "steps": [],
                                              "source": {"slot": "obs", "key": "levels70", "axis": "cells"}},
             "p#mask": review._mask_node("p", hide_nan=True)}
    ctx = ev.Context({"nodes": nodes, "order": list(nodes)}, {}, lambda: (get_reader(str(path)), str(path)), time.monotonic)
    ctx.rows = None  # every cell: no subset step in this case
    with pytest.raises(ev.Refused) as e:
        ev.EVALUATORS["points.drop"](ctx, "p#mask", nodes["p#mask"], nodes["p#mask"]["steps"][0])
    assert e.value.reason == "decided_at_open"
    nodes["p#mask"]["steps"][0]["hide_nan"] = False
    assert ev.EVALUATORS["points.drop"](ctx, "p#mask", nodes["p#mask"], nodes["p#mask"]["steps"][0])["drawn"] == st.N_OBS


def test_mutation_a_category_read_as_codes_fails(monkeypatch, path, data):
    mutant(monkeypatch, ('np.asarray(_cells_of(column)[0], dtype=object), "categorical", len(categories)',
                         'np.where(np.asarray(column.values) < 0, None, np.asarray(column.values)).astype(object), "categorical", len(categories)'))
    with pytest.raises(FAILS):
        review.test_finding_a_category_level_named_nan_is_hidden_by_hide_nan(path, data, monkeypatch)


# ------------------------------------------------------------------------------------------------ finding 8: large-plot mode is refused

def _plot_ctx(path, n, site=None):
    nodes = {**review._axes("p"), "p#mask": review._mask_node("p")}
    del nodes["p#mask"]["inputs"][:]
    ctx = ev.Context({"nodes": nodes, "order": list(nodes)}, {}, lambda: (get_reader(str(path)), str(path)), time.monotonic)
    ctx.rows = None  # every cell: no subset step in this case
    if site is not None:
        ctx.site = site
    return ctx, nodes


def test_a_plot_above_the_sites_large_plot_points_is_refused_and_one_at_the_line_is_not(path):
    ctx, nodes = _plot_ctx(path, st.N_OBS, {"large_plot_points": st.N_OBS - 1})
    with pytest.raises(ev.Refused) as e:
        ev.EVALUATORS["points.drop"](ctx, "p#mask", nodes["p#mask"], nodes["p#mask"]["steps"][0])
    assert (e.value.reason, e.value.limit) == ("large_plot_mode", st.N_OBS - 1)
    ctx, nodes = _plot_ctx(path, st.N_OBS, {"large_plot_points": st.N_OBS})
    assert ev.EVALUATORS["points.drop"](ctx, "p#mask", nodes["p#mask"], nodes["p#mask"]["steps"][0])["drawn"] == st.N_OBS


def test_the_built_in_line_is_the_pages(path):
    assert cellplot.LARGE_PLOT_POINTS == 1_000_000
    ctx, _ = _plot_ctx(path, st.N_OBS)
    assert cellplot._large_points(ctx) == 1_000_000
    ctx.site = {"large_plot_points": "many"}
    assert cellplot._large_points(ctx) == 1_000_000


def test_mutation_the_large_plot_line_not_checked_fails(monkeypatch, path):
    mutant(monkeypatch, ("    if m.n > _large_points(ctx):\n", "    if False:\n"))
    with pytest.raises(FAILS):
        test_a_plot_above_the_sites_large_plot_points_is_refused_and_one_at_the_line_is_not(path)


# ------------------------------------------------------------------------------------------------ finding 18: the table trace's own range filter

def table_outlier_case(remove):
    case = lane.measure_table()
    config = case["document"]["view"]["layout"]["panelConfigs"]["cell-plot-b"]
    config.update({"hideOutliers": True, "removeNonTableEntries": remove, "centeringActive": True, "lockColorRange": True, "colorLockedLimits": [10, 95]})
    return case["document"]


@pytest.mark.parametrize("remove", [True, False])
def test_the_draw_order_leaves_out_a_colour_the_table_trace_filters(path, data, remove):
    answer = nh.run(table_outlier_case(remove), path)
    """The mask's bounds are those of the whole column; the slider's range, centred on kept limits (-95 to 95), is narrower."""
    c = nh.as_page(data.obs["measure"])[st.fixture_subset()]
    table = c > 90
    trace = table & (c <= 95)
    assert 0 < np.count_nonzero(trace) < np.count_nonzero(table)
    order = np.argsort(c[trace], kind="stable").astype(np.int64)
    assert nh.number(answer, "cell-plot-b#draw", "draw.order", "order") == nh.held("cells:int64", order)
    drawn_ = int(np.count_nonzero(table))                                       # the page's count keeps them (createFilterMask)
    assert nh.number(answer, "cell-plot-b#mask", "points.drop", "outliers") == nh.held("int", 0)
    assert nh.number(answer, "cell-plot-b#mask", "points.drop", "drawn")["value"] >= drawn_


def test_mutation_the_table_traces_range_filter_not_modelled_fails(monkeypatch, path, data):
    mutant(monkeypatch, ('    if m.has_table and m.mask_step.get("hide_outliers"):\n', "    if False:\n"))
    with pytest.raises(FAILS):
        test_the_draw_order_leaves_out_a_colour_the_table_trace_filters(path, data, True)


# ------------------------------------------------------------------------------------------------ finding 20: the mutations the lane's tests did not catch

def test_mutation_hide_outliers_ignored_in_the_mask_fails(monkeypatch, path, data):
    mutant(monkeypatch, ('    hide_nan, hide_out = bool(step.get("hide_nan")), bool(step.get("hide_outliers"))\n',
                         '    hide_nan, hide_out = bool(step.get("hide_nan")), False\n'))
    with pytest.raises(FAILS):
        review.test_subset_where_balance_feeds_a_log_colour_with_both_hide_rules(path, data)


def test_mutation_color_nan_reported_as_zero_fails(monkeypatch, path, data):
    mutant(monkeypatch, ('m.counts = {k: full[k] for k in ("drawn", "no_xyz", "no_color", "outliers", "color_nan", "color_outliers")}',
                         'm.counts = {k: (0 if k == "color_nan" else full[k]) for k in ("drawn", "no_xyz", "no_color", "outliers", "color_nan", "color_outliers")}'))
    with pytest.raises(FAILS):
        review.test_subset_where_balance_feeds_a_log_colour_with_both_hide_rules(path, data)


def test_mutation_color_outliers_reported_as_zero_fails(monkeypatch, path, data):
    mutant(monkeypatch, ('m.counts = {k: full[k] for k in ("drawn", "no_xyz", "no_color", "outliers", "color_nan", "color_outliers")}',
                         'm.counts = {k: (0 if k == "color_outliers" else full[k]) for k in ("drawn", "no_xyz", "no_color", "outliers", "color_nan", "color_outliers")}'))
    with pytest.raises(FAILS):
        review.test_subset_where_balance_feeds_a_log_colour_with_both_hide_rules(path, data)


# ------------------------------------------------------------------------------------------------ round 3: the site's line, grey points, locked ranges

def test_the_site_line_is_read_as_the_page_reads_a_number(path):
    ctx, _ = _plot_ctx(path, st.N_OBS)
    for given, line in ((500000.0, 500000), (250000.5, 250000.5), ("300000", 300000), (None, 1_000_000), (float("nan"), 1_000_000),
                        (True, 1), (False, 0), ("", 0), (" ", 0), ("0x10", 16), ([5], 5), ("-5", 1_000_000), ("abc", 1_000_000), ([1, 2], 1_000_000),
                        ("Infinity", float("inf"))):                     # Number(v) as the page reads it, every form the review named
        ctx.site = {"large_plot_points": given}
        assert cellplot._large_points(ctx) == line, given
    ctx.site = {}
    assert cellplot._large_points(ctx) == 1_000_000


def test_a_float_line_of_the_site_refuses_a_plot_above_it(path):
    ctx, nodes = _plot_ctx(path, st.N_OBS, {"large_plot_points": float(st.N_OBS - 1)})
    with pytest.raises(ev.Refused) as e:
        ev.EVALUATORS["points.drop"](ctx, "p#mask", nodes["p#mask"], nodes["p#mask"]["steps"][0])
    assert e.value.reason == "large_plot_mode"


def test_a_locked_centred_range_with_two_typed_bounds_is_computed_under_hidden_outliers_and_grey_points(path):
    """Round 4 (NOTE 2): the round-3 test asserted a refusal; locked + centred [-1, 1] draws -1..1 whatever the grey points hold (lockedColorRange),
    so it is computed. A range with an untyped bound reads the data and stays refused (test_review3_cellplot, round 4)."""
    configs = dict(review2.centred_grey_doc()["view"]["layout"]["panelConfigs"])
    configs["cell-plot-g"] = {**configs["cell-plot-g"], "lockColorRange": True}
    answer = nh.run(cs.panel_set("r3_locked_grey", configs), path)
    assert nh.number(answer, "cell-plot-g#colorScale", "color.domain", "lo") == nh.held("float32", -1.0)
    assert nh.number(answer, "cell-plot-g#colorScale", "color.domain", "hi") == nh.held("float32", 1.0)
    assert nh.number(answer, "cell-plot-g#mask", "points.drop", "drawn")["by"] == "server"


def test_mutation_the_grey_points_left_in_the_off_mask_fails(monkeypatch, path, data):
    mutant(monkeypatch, ('shown = grey["mask"] & ~off[o_idx]', 'shown = grey["mask"]'))
    with pytest.raises(FAILS):
        review2.test_a_group_turned_off_hides_its_grey_points_too(path, data)


def test_mutation_the_nan_colour_dropped_from_the_table_trace_fails(monkeypatch, path, data):
    mutant(monkeypatch, ("drawn[np.isnan(c) | ((c >= lo) & (c <= hi))]", "drawn[(c >= lo) & (c <= hi)]"))
    with pytest.raises(FAILS):
        review2.test_the_table_trace_keeps_a_nan_colour_under_hide_outliers(path, data)


def test_mutation_the_outlier_rule_over_the_grey_points_fails(monkeypatch, path, data):
    mutant(monkeypatch, ("keep & ~(m.in_table & ~(", "keep & ~(~("))
    with pytest.raises(FAILS):
        review2.test_finding_centred_range_holds_the_grey_points_past_the_outlier_bounds(path, data)
