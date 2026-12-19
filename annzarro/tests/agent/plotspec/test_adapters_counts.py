"""The adapters of the Cell Count family (``annzarro/agent/plotspec/adapters/counts.py``) held to the reference called directly.

For each rule: the adapter's result equals the reference's with the arguments the step names (two settings of the params, one of them with every
param set to a value that makes the result differ from the default's), a step that sets nothing equals the reference's defaults, inputs that are
None or missing give None, the result is JSON-writable, and a mutation of the adapter's text (a dropped param, two swapped arguments, an input
picked by the wrong aspect) makes the equality fail. ``venn.fit`` has no reference function: its node stays pseudocode.
"""
import re
import types
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import reference
from annzarro.agent.plotspec.adapters import NO_STEP
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec.adapter_util import encodable, load, make_ctx, ref_module, same
from annzarro.tests.agent.plotspec.cases import CASES

ref = ref_module("counts")
FAMILY = ["order.levels", "count.top_level", "bar.height", "count.range", "sets.regions", "density.kde"]
#: A rule of the family with no reference function, so no adapter
NOT_ADAPTED = {"venn.fit@1": "the page's own fit of circle areas has no reference function; its node stays pseudocode"}
#: A registry param of a family rule that its adapter does not read, and why
NOT_READ = {
    ("order.levels", "factor_by"): "the factor's own order is not a parameter of the reference function (it orders by height or the base order)",
    ("order.levels", "factor_reverse"): "the factor's own order is not a parameter of the reference function",
    ("sets.regions", "sets"): "the config's list of sets names them for the page; the grid's axes carry the sets",
    ("density.kde", "scale"): "the density's colour normalisation is drawn by the page, not part of the bandwidth reference",
    ("density.kde", "n"): "an output measured from the data (registry '@data'), not an input",
    ("density.kde", "sigma"): "an output measured from the data (registry '@data'), not an input",
    ("density.kde", "bandwidth"): "an output measured from the data (registry '@data'), not an input",
}
ADAPTER_PATH = Path(load("counts").__file__)
NAME_OF = {"order.levels@1": "level_order", "count.top_level@1": "count_top_level", "bar.height@1": "bar_height", "count.range@1": "count_range",
           "sets.regions@1": "set_regions", "density.kde@1": "density_bandwidth"}


def invoke(module, rule, value, step, inputs, aspects, node=None, spec=None):
    """What the script does for one step with the adapter module ``module``."""
    ctx = make_ctx(ref, node=node, aspects=aspects, flows=["data"] * len(aspects), spec=spec)
    return module.ADAPTERS[rule](ctx["refs"][NAME_OF[rule]], value, step, list(inputs), ctx)


def mutant(old, new):
    """The adapter module with ``old`` replaced by ``new`` in its text, exec-ed."""
    text = ADAPTER_PATH.read_text()
    assert old in text, old
    module = types.ModuleType("mutant_counts")
    exec(compile(text.replace(old, new), "mutant_counts", "exec"), module.__dict__)
    return module


# --- fixtures --------------------------------------------------------------------------------------------------------------------------------

GRID = {"counts": np.array([4, 1, 0, 3, 2, 5], dtype=np.uint32), "shape": [3, 2], "cells_counted": 15, "cells_shown": 20}
FX = np.array(["t2", "t0", "t1", "t0", "t2"])                      # three levels: t0 t1 t2
FS = np.array(["u", "v", "u", "v", "v"])                           # two levels
ASPECTS = ["counts", "factor:x", "factor:split"]
INPUTS = [GRID, FX, FS]
COUNTS = [4.0, 1.0, 0.0, 3.0, 2.0, 5.0]
AXES = [{"input": "x", "levels": 3}, {"input": "split", "levels": 2}]


def plain_spec(share_base="x", color_mode="bar"):
    """A specification holding the nodes that feed a draw node: a value node (share of a base) and a colour node."""
    return {"nodes": {"v#values": {"steps": [{"rule": f"count.share:{share_base}@1", "base": share_base}]},
                      "v#color": {"steps": [{"rule": "count.range@1", "mode": color_mode, "kind": "share"}]}}}


def draw_node(names, steps):
    return {"inputs": names, "steps": steps}


# --- bar.height ------------------------------------------------------------------------------------------------------------------------------

def check_bar_height(module):
    """True when the adapter equals the reference on three settings of the step (a grid, with and without the nodes that say the value)."""
    refs = make_ctx(ref)["refs"]
    out = []
    # every param set: a 3D height of its own
    step = {"rule": "bar.height@1", "height": "share:split", "arrangement": "fill"}
    got = invoke(module, "bar.height@1", None, step, INPUTS, ASPECTS)
    out.append(same(got, refs["bar_height"](COUNTS, AXES, None, None, height="share:split", arrangement="fill", mode="bar")))
    # the arrangement alone changes a flat bar
    step = {"rule": "bar.height@1", "height": None, "arrangement": "fill"}
    got = invoke(module, "bar.height@1", None, step, INPUTS, ASPECTS)
    out.append(same(got, refs["bar_height"](COUNTS, AXES, None, None, arrangement="fill", mode="bar")))
    # a value that is a share of a base, said by the node that made the values, in a heatmap
    names = ["v#counts", "v#values", "v#color", "v#fx", "v#fs"]
    asp = ["counts", "values", "color", "factor:x", "factor:split"]
    step = {"rule": "bar.height@1", "height": None, "arrangement": "dodge"}
    got = invoke(module, "bar.height@1", None, step, [GRID, np.zeros(6), {}, FX, FS], asp, node=draw_node(names, [step]), spec=plain_spec("split", "heatmap"))
    out.append(same(got, refs["bar_height"](COUNTS, AXES, None, None, value={"kind": "share", "of": "split"}, arrangement="dodge", mode="heatmap")))
    return all(out)


def test_the_bar_height_equals_the_reference_for_each_setting_of_the_step():
    assert check_bar_height(load("counts"))


def test_the_bar_height_with_every_param_set_differs_from_the_default():
    step_all = {"rule": "bar.height@1", "height": "share:split", "arrangement": "fill"}
    step_none = {"rule": "bar.height@1", "height": None, "arrangement": None}
    a = invoke(load("counts"), "bar.height@1", None, step_all, INPUTS, ASPECTS)
    b = invoke(load("counts"), "bar.height@1", None, step_none, INPUTS, ASPECTS)
    assert not same(a, b)
    assert same(b, ref.bar_height(COUNTS, AXES))
    assert encodable(a) and encodable(b)


def test_the_bar_height_of_a_measure_is_the_values_input_when_the_node_holds_no_moments():
    names = ["v#counts", "v#values", "v#color", "v#fx"]
    asp = ["counts", "values", "color", "factor:x"]
    grid = {"counts": np.array([2, 3, 1], dtype=np.uint32), "shape": [3], "cells_counted": 6, "cells_shown": 6}
    spec = {"nodes": {"v#values": {"steps": [{"rule": "count.stat@1", "stat": "mean"}]}, "v#color": {"steps": [{"rule": "count.range@1", "mode": "bar"}]}}}
    values = np.array([0.5, np.nan, 2.0])
    step = {"rule": "bar.height@1", "height": None, "arrangement": "stack"}
    got = invoke(load("counts"), "bar.height@1", None, step, [grid, values, {}, FX], asp, node=draw_node(names, [step]), spec=spec)
    assert same(got, [0.5, float("nan"), 2.0]) and encodable(got)
    # with the moments the reference computes the statistic
    moments = [3, 6, 14, 3, 6, 0, 0, 0, 0, 0, 2, 4, 9, 1, 2]
    measure = {"moments": moments, "pooled": (5.0, 10.0, 23.0)}
    asp2 = ["counts", "measure", "values", "color", "factor:x"]
    names2 = ["v#counts", "v#measure", "v#values", "v#color", "v#fx"]
    step2 = {"rule": "bar.height@1", "height": None, "arrangement": "stack"}
    got = invoke(load("counts"), "bar.height@1", None, step2, [grid, measure, values, {}, FX], asp2, node=draw_node(names2, [step2]), spec=spec)
    assert same(got, ref.bar_height([2.0, 3.0, 1.0], [{"input": "x", "levels": 3}], moments, (5.0, 10.0, 23.0), value={"kind": "measure"}, measure_stat="mean", mode="bar"))


def test_the_bar_height_gives_none_for_inputs_that_do_not_fit():
    step = {"rule": "bar.height@1", "height": None, "arrangement": None}
    adapter = load("counts")
    assert invoke(adapter, "bar.height@1", None, step, [None, FX, FS], ASPECTS) is None
    assert invoke(adapter, "bar.height@1", None, step, [GRID, FX], ["counts", "factor:x"]) is None       # two axes, one factor
    assert invoke(adapter, "bar.height@1", None, step, [GRID], ["counts"]) is None
    assert invoke(adapter, "bar.height@1", None, step, [FX, FS], ["factor:x", "factor:split"]) is None


# --- order.levels ----------------------------------------------------------------------------------------------------------------------------

HEIGHTS = [1.0, 7.0, 3.0, float("nan"), 5.0, 5.0]
LEVEL_OF_ROW = [0, 0, 1, 1, 2, 2]
STEP_OFF = {"rule": "order.levels@1", "sort": None, "reverse": None, "sort_reverse": None, "set_order": None, "sort_groups": None, "group_order": None,
            "factor_by": None, "factor_reverse": None}
STEP_ALL = {"rule": "order.levels@1", "sort": "height", "reverse": True, "sort_reverse": True, "set_order": None, "sort_groups": True,
            "group_order": ["t2", "t0"], "factor_by": "count", "factor_reverse": True}
GROUPS = {"groups": ["a", "b", "c"], "keys": [["a"], ["b"], ["@small"]], "sizes": [5, 9, 2], "cells_grouped": 16}
SETS_GRID = {"counts": np.array([0, 3, 1, 2, 4, 6, 5, 8], dtype=np.uint32), "shape": [2, 2, 2], "cells_counted": 29, "cells_shown": 31}
SETS_ASPECTS = ["counts", "factor:a", "factor:b", "factor:c"]
SETS_FACTORS = [np.array(["@out", "@in", "@in"])] * 3
SETS_AXES = [{"set": s, "levels": ["@in", "@out"]} for s in range(3)]


def check_order_axis(module):
    out = []
    levels = ["t0", "t1", "t2"]
    got = invoke(module, "order.levels@1", HEIGHTS, STEP_ALL | {"sort_groups": None}, INPUTS[:2] + [FS], ASPECTS)
    out.append(same(got, ref.level_order("axis", levels=levels, listed=["t2", "t0"], level_of_row=LEVEL_OF_ROW, values=HEIGHTS, sort="height", reverse=True)))
    got = invoke(module, "order.levels@1", None, STEP_OFF, INPUTS, ASPECTS)
    out.append(same(got, ref.level_order("axis", levels=levels, level_of_row=LEVEL_OF_ROW, reverse=False)))
    got = invoke(module, "order.levels@1", HEIGHTS, STEP_OFF | {"sort": "height"}, INPUTS, ASPECTS)
    out.append(same(got, ref.level_order("axis", levels=levels, level_of_row=LEVEL_OF_ROW, values=HEIGHTS, sort="height", reverse=False)))
    return all(out)


def test_the_order_of_an_axis_equals_the_reference():
    assert check_order_axis(load("counts"))


def test_the_order_of_an_axis_with_every_param_set_differs_from_the_default():
    adapter = load("counts")
    a = invoke(adapter, "order.levels@1", HEIGHTS, STEP_ALL | {"sort_groups": None}, INPUTS, ASPECTS)
    b = invoke(adapter, "order.levels@1", HEIGHTS, STEP_OFF, INPUTS, ASPECTS)
    assert a["order"] != b["order"] and encodable(a) and encodable(b)
    assert b["order"] == [0, 1, 2] and b["levels"] == ["t0", "t1", "t2"]


def test_the_order_of_a_raw_column_and_of_a_binned_factor_agree():
    binned = {"codes": np.array([2, 0, 1, 0, 2]), "levels": ["t0", "t1", "t2"]}
    a = invoke(load("counts"), "order.levels@1", HEIGHTS, STEP_ALL | {"sort_groups": None}, [GRID, binned, FS], ASPECTS)
    b = invoke(load("counts"), "order.levels@1", HEIGHTS, STEP_ALL | {"sort_groups": None}, INPUTS, ASPECTS)
    assert same(a, b)


def test_a_stored_order_rule_the_page_does_not_know_is_applied_not_even_reversed_with_reverse_true():
    """Lane 12, B6: the page's ``ruleOf`` reads an unknown ``by`` as no rule and drops its ``reverse``; the adapter takes a stored dict as no listed order."""
    adapter = load("counts")
    unknown = {"by": "weird", "reverse": True}
    for inputs, aspects, value in ((INPUTS, ASPECTS, HEIGHTS), ([GROUPS], ["groups"], None)):
        plain = invoke(adapter, "order.levels@1", value, STEP_OFF, inputs, aspects)
        assert same(invoke(adapter, "order.levels@1", value, STEP_OFF | {"group_order": unknown}, inputs, aspects), plain)
        assert same(invoke(adapter, "order.levels@1", value, STEP_OFF | {"group_order": unknown, "sort": "height"}, inputs, aspects),
                    invoke(adapter, "order.levels@1", value, STEP_OFF | {"sort": "height"}, inputs, aspects))
    assert invoke(adapter, "order.levels@1", None, STEP_OFF | {"group_order": unknown}, INPUTS, ASPECTS)["order"] == [0, 1, 2]


def check_order_groups(module):
    got = invoke(module, "order.levels@1", None, STEP_ALL | {"group_order": [1, 0, 2], "set_order": None}, [GROUPS], ["groups"])
    want = ref.level_order("groups", sizes=[5, 9, 2], collected=[False, False, True], base=[1, 0, 2], sort_groups=True, names=["a", "b", "c"])
    off = invoke(module, "order.levels@1", None, STEP_OFF, [GROUPS], ["set"])
    listed = invoke(module, "order.levels@1", None, STEP_OFF | {"group_order": [1, 0, 2]}, [GROUPS], ["groups"])
    listed_ok = same(listed, ref.level_order("groups", sizes=[5, 9, 2], collected=[False, False, True], base=[1, 0, 2], names=["a", "b", "c"])) and listed["order"] == [1, 0, 2]
    return listed_ok and same(got, want) and same(off, ref.level_order("groups", sizes=[5, 9, 2], collected=[False, False, True], names=["a", "b", "c"])) and got != off


def test_the_order_of_the_groups_of_a_cell_gene_plot_equals_the_reference():
    assert check_order_groups(load("counts"))


def check_order_sets(module):
    adapter_sizes = ref.set_regions([float(c) for c in SETS_GRID["counts"]], SETS_AXES, 31, mode="upset")["set_size"]
    out = []
    for set_order in ({"by": "size", "reverse": True}, {"by": "size", "reverse": False}, None):
        got = invoke(module, "order.levels@1", None, STEP_OFF | {"set_order": set_order}, [SETS_GRID] + SETS_FACTORS, SETS_ASPECTS)
        out.append(same(got, ref.level_order("sets", n=3, set_order=set_order, sizes=adapter_sizes)))
    first = invoke(module, "order.levels@1", None, STEP_OFF | {"set_order": {"by": "size", "reverse": True}}, [SETS_GRID] + SETS_FACTORS, SETS_ASPECTS)
    second = invoke(module, "order.levels@1", None, STEP_OFF | {"set_order": {"by": "size", "reverse": False}}, [SETS_GRID] + SETS_FACTORS, SETS_ASPECTS)
    return all(out) and first["order"] != second["order"]


def test_the_order_of_the_sets_of_a_set_plot_equals_the_reference():
    assert check_order_sets(load("counts"))


def test_the_order_of_sets_by_name_is_none_because_the_collator_rank_is_not_computable_here():
    step = STEP_OFF | {"set_order": {"by": "name", "reverse": False}}
    assert invoke(load("counts"), "order.levels@1", None, step, [SETS_GRID] + SETS_FACTORS, SETS_ASPECTS) is None


def test_the_order_gives_none_for_inputs_that_do_not_fit():
    adapter = load("counts")
    assert invoke(adapter, "order.levels@1", None, STEP_OFF, [None, FX, FS], ASPECTS) is None
    assert invoke(adapter, "order.levels@1", None, STEP_OFF, [GRID], ["counts"]) is None
    assert invoke(adapter, "order.levels@1", None, STEP_OFF, [GRID, None, FS], ASPECTS) is None
    assert invoke(adapter, "order.levels@1", None, STEP_OFF, [], []) is None
    assert invoke(adapter, "order.levels@1", None, STEP_OFF, [None], ["set"]) is None


# --- count.range -----------------------------------------------------------------------------------------------------------------------------

RANGE_OFF = {"rule": "count.range@1", "min": None, "max": None, "center": None, "mode": None, "view": None, "kind": None, "stat": None, "lo": None, "hi": None}
RANGE_ALL = {"rule": "count.range@1", "min": 3, "max": 7, "center": 0.5, "mode": "heatmap", "view": "3d", "kind": "measure", "stat": "zscore", "lo": 2, "hi": 9}
VALUES = np.array([1.0, 8.0, float("nan"), 4.0, float("inf"), 2.0])


def check_count_range(module):
    out = []
    got = invoke(module, "count.range@1", None, RANGE_ALL, [VALUES], ["values"])
    out.append(same(got, ref.count_range(3, 7, 0.5, mode="3d", diverging=True, data_range=[2, 9])))
    got = invoke(module, "count.range@1", None, RANGE_ALL | {"view": None}, [VALUES], ["values"])
    out.append(same(got, ref.count_range(3, 7, 0.5, mode="heatmap", diverging=True, data_range=[2, 9])))
    got = invoke(module, "count.range@1", None, RANGE_OFF | {"min": 3, "mode": "bar"}, [VALUES], ["values"])              # a lone limit takes the data's end
    out.append(same(got, ref.count_range(3, None, None, mode="bar", data_range=[1.0, 8.0])))
    got = invoke(module, "count.range@1", None, RANGE_OFF | {"max": 3, "kind": "measure", "stat": "zscore", "mode": "hist2d"}, [GRID], ["counts"])
    out.append(same(got, ref.count_range(None, 3, None, mode="hist2d", diverging=True, data_range=[0.0, 5.0])))
    got = invoke(module, "count.range@1", None, RANGE_OFF | {"kind": "measure", "stat": "mean", "mode": "hist2d"}, [VALUES], ["values"])
    out.append(same(got, ref.count_range(None, None, None, mode="hist2d", diverging=False, data_range=[1.0, 8.0])))
    got = invoke(module, "count.range@1", None, RANGE_OFF | {"view": "3d", "kind": "measure", "stat": "zscore", "mode": "bar"}, [VALUES], ["values"])
    out.append(same(got, ref.count_range(None, None, None, mode="3d", diverging=True, data_range=[1.0, 8.0])) and got["mid"] == 0)
    return all(out)


def test_the_colour_range_equals_the_reference():
    assert check_count_range(load("counts"))


def test_the_colour_range_with_every_param_set_differs_from_the_default():
    a = invoke(load("counts"), "count.range@1", None, RANGE_ALL, [VALUES], ["values"])
    b = invoke(load("counts"), "count.range@1", None, RANGE_OFF, [VALUES], ["values"])
    assert a == {"lo": 3, "hi": 7, "mid": 0.5} and b == {"lo": None, "hi": None, "mid": None}
    assert encodable(a) and encodable(b)
    assert same(b, ref.count_range(mode="", data_range=[1.0, 8.0]))


def test_the_colour_range_of_a_node_with_no_data_input_is_the_reference_with_no_data_range():
    # a fixed range needs no data; a lone limit stands alone when the node has no data input at all, as the reference says (so no input is "needed": NEEDS is empty)
    assert load("counts").NEEDS["count.range@1"] == ()
    step = RANGE_OFF | {"min": 3, "mode": "bar"}
    assert same(invoke(load("counts"), "count.range@1", None, step, [], []), ref.count_range(3, None, None, mode="bar"))


def test_the_colour_range_with_a_data_input_that_is_not_computed_is_not_known_when_a_limit_needs_the_data():
    module = load("counts")
    for lone in ({"min": 3}, {"max": 3}):
        step = RANGE_OFF | lone | {"mode": "bar"}
        assert invoke(module, "count.range@1", None, step, [None], ["values"]) is None, lone
        assert invoke(module, "count.range@1", None, step, [None, GRID], ["values", "counts"]) is None, "the counts are not the data of a measure's values"
        assert invoke(module, "count.range@1", None, step, [None], ["counts"]) is None
        assert invoke(module, "count.range@1", None, step, [VALUES], ["values"]) is not None
    # what needs no data is a number whatever the input holds: both limits, a fixed range, or no limit (automatic)
    for done in (RANGE_OFF | {"min": 3, "max": 7, "mode": "bar"}, RANGE_OFF | {"min": 3, "lo": 1, "hi": 9, "mode": "bar"}, RANGE_OFF | {"mode": "bar"}):
        assert invoke(module, "count.range@1", None, done, [None], ["values"]) is not None, done
    # a data input with no finite number in it is a known "no data": the lone limit stands alone, as the reference says
    nothing = invoke(module, "count.range@1", None, RANGE_OFF | {"min": 3, "mode": "bar"}, [np.array([np.nan])], ["values"])
    assert same(nothing, ref.count_range(3, None, None, mode="bar"))


# --- sets.regions ----------------------------------------------------------------------------------------------------------------------------

REGIONS_OFF = {"rule": "sets.regions@1", "sets": None, "top": None, "min_size": None}
REGIONS_ALL = {"rule": "sets.regions@1", "sets": [{"name": "s"}], "top": 2, "min_size": 3}
SET_INPUTS = [SETS_GRID] + SETS_FACTORS


def regions_node(order_step, regions_step):
    return {"inputs": ["v#counts", "v#a", "v#b", "v#c", "v#color"], "steps": [order_step, regions_step]}


def check_regions(module):
    out = []
    flat = [float(c) for c in SETS_GRID["counts"]]
    order = STEP_OFF | {"sort": "degree", "sort_reverse": True, "set_order": {"by": "size", "reverse": True}}
    spec = {"nodes": {"v#color": {"steps": [{"rule": "count.range@1", "mode": "venn"}]}}}
    inputs, aspects = SET_INPUTS + [{}], SETS_ASPECTS + ["color"]
    got = invoke(module, "sets.regions@1", None, REGIONS_ALL, inputs, aspects, node=regions_node(order, REGIONS_ALL), spec=spec)
    out.append(same(got, ref.set_regions(flat, SETS_AXES, 31, mode="venn", set_order={"by": "size", "reverse": True}, sort="degree", top=2, min_size=3, sort_reverse=True)))
    spec_upset = {"nodes": {"v#color": {"steps": [{"rule": "count.range@1", "mode": "upset"}]}}}
    got = invoke(module, "sets.regions@1", None, REGIONS_ALL, inputs, aspects, node=regions_node(order, REGIONS_ALL), spec=spec_upset)
    want = ref.set_regions(flat, SETS_AXES, 31, mode="upset", set_order={"by": "size", "reverse": True}, sort="degree", top=2, min_size=3, sort_reverse=True)
    out.append(same(got, want))
    plain = STEP_OFF | {"sort_reverse": False}
    got = invoke(module, "sets.regions@1", None, REGIONS_OFF, SET_INPUTS, SETS_ASPECTS, node=regions_node(plain, REGIONS_OFF))
    out.append(same(got, ref.set_regions(flat, SETS_AXES, 31)))
    out.append(not same(got, want))
    return all(out)


def test_the_regions_of_a_set_plot_equal_the_reference():
    assert check_regions(load("counts"))


def test_the_regions_are_encodable_and_none_when_the_grid_is_no_set_plot():
    adapter = load("counts")
    got = invoke(adapter, "sets.regions@1", None, REGIONS_ALL, SET_INPUTS, SETS_ASPECTS, node=regions_node(STEP_OFF, REGIONS_ALL))
    assert encodable(got)
    assert invoke(adapter, "sets.regions@1", None, REGIONS_ALL, INPUTS, ASPECTS) is None               # a bar grid: no level is @in
    assert invoke(adapter, "sets.regions@1", None, REGIONS_ALL, [None] + SETS_FACTORS, SETS_ASPECTS) is None
    assert invoke(adapter, "sets.regions@1", None, REGIONS_ALL, [SETS_GRID], ["counts"]) is None
    step = STEP_OFF | {"set_order": {"by": "name", "reverse": False}}
    assert invoke(adapter, "sets.regions@1", None, REGIONS_ALL, SET_INPUTS, SETS_ASPECTS, node=regions_node(step, REGIONS_ALL)) is None


# --- density.kde -----------------------------------------------------------------------------------------------------------------------------

DENSITY_OFF = {"rule": "density.kde@1", "adjust": None, "scale": None, "n": None, "sigma": None, "bandwidth": None}
DENSITY_ALL = {"rule": "density.kde@1", "adjust": 2.5, "scale": "level", "n": 3, "sigma": 1.0, "bandwidth": 0.2}
X = np.array([0.1, 0.4, 1.3, 2.2, 2.9, 3.1, 4.8, 5.0, 0.7, 1.1])
Y = np.array([5.0, 3.0, 2.0, 8.0, 1.0, 0.5, 6.0, 7.0, 4.0, 9.5])


def check_density(module):
    out = []
    got = invoke(module, "density.kde@1", None, DENSITY_ALL, [X], ["factor:x"])
    out.append(same(got, ref.density_bandwidth(X, dims=1, adjust=2.5)))
    got2 = invoke(module, "density.kde@1", None, DENSITY_OFF, [X], ["factor:x"])
    out.append(same(got2, ref.density_bandwidth(X)))
    out.append(not same(got, got2))
    both = invoke(module, "density.kde@1", None, DENSITY_ALL, [X, Y], ["factor:x", "factor:y"])
    out.append(same(both, {"x": ref.density_bandwidth(X, dims=2, adjust=2.5), "y": ref.density_bandwidth(Y, dims=2, adjust=2.5)}))
    return all(out)


def test_the_density_bandwidth_equals_the_reference():
    assert check_density(load("counts"))


def test_the_density_is_encodable_and_none_without_a_numeric_factor():
    adapter = load("counts")
    assert encodable(invoke(adapter, "density.kde@1", None, DENSITY_ALL, [X], ["factor:x"]))
    assert invoke(adapter, "density.kde@1", None, DENSITY_ALL, [None], ["factor:x"]) is None
    assert invoke(adapter, "density.kde@1", None, DENSITY_ALL, [], []) is None
    assert invoke(adapter, "density.kde@1", None, DENSITY_ALL, [FX], ["factor:x"]) is None               # text: no density
    assert invoke(adapter, "density.kde@1", None, DENSITY_ALL, [{"codes": np.array([0, 1]), "levels": ["a", "b"]}], ["factor:x"]) is None
    assert invoke(adapter, "density.kde@1", None, DENSITY_ALL, [GRID], ["counts"]) is None


# --- count.top_level -------------------------------------------------------------------------------------------------------------------------

TOP_STEP = {"rule": "count.top_level@1"}
TOP_GRID = {"counts": np.array([3, 1, 2, 0, 0, 4, 1, 1, 5, 2, 0, 0], dtype=np.uint32), "shape": [2, 3, 2], "cells_counted": 19, "cells_shown": 19}


def expected_top(grid, at):
    """The reference over the cells of the grid summed over axis ``at``, the rows read in mixed radix over the others."""
    shape = grid["shape"]
    kept = [k for k in range(len(shape)) if k != at]
    cells = []
    for c, n in enumerate(grid["counts"].tolist()):
        index, rest = [], c
        for d in reversed(shape):
            index.append(rest % d)
            rest //= d
        index.reverse()
        row = 0
        for k in kept:
            row = row * shape[k] + index[k]
        cells.append((row, index[at], float(n)))
    return cells, int(np.prod([shape[k] for k in kept]))


def check_top_level(module):
    out = []
    fa, fb, fc = np.array(["p", "q"]), np.array(["m", "n", "o"]), np.array(["h", "g"])
    for order, at in ((["x", "split", "factor"], 2), (["factor", "x", "split"], 0), (["x", "factor", "split"], 1)):
        facs = {"x": fa, "split": fb, "factor": fc}
        shape_of = {"x": 2, "split": 3, "factor": 2}
        grid = dict(TOP_GRID, shape=[shape_of[k] for k in order])
        got = invoke(module, "count.top_level@1", None, TOP_STEP, [grid] + [facs[k] for k in order], ["counts"] + [f"factor:{k}" for k in order])
        cells, rows = expected_top(grid, at)
        out.append(same(got, ref.count_top_level(cells, rows, 2, ["g", "h"])))
        out.append(isinstance(got["level"], list) and len(got["level"]) == rows)
    return all(out)


def test_the_top_level_equals_the_reference_for_the_factor_in_any_place_of_the_grid():
    assert check_top_level(load("counts"))


def test_the_top_level_is_encodable_and_none_for_inputs_that_do_not_fit():
    adapter = load("counts")
    asp = ["counts", "factor:x", "factor:split", "factor:factor"]
    fac = [np.array(["p", "q"]), np.array(["m", "n", "o"]), np.array(["h", "g"])]
    assert encodable(invoke(adapter, "count.top_level@1", None, TOP_STEP, [TOP_GRID] + fac, asp))
    assert invoke(adapter, "count.top_level@1", None, TOP_STEP, [None] + fac, asp) is None
    assert invoke(adapter, "count.top_level@1", None, TOP_STEP, [TOP_GRID] + fac[:2], asp[:3]) is None      # no factor axis
    assert invoke(adapter, "count.top_level@1", None, TOP_STEP, [TOP_GRID], ["counts"]) is None


# --- the module's own shape ------------------------------------------------------------------------------------------------------------------

def test_the_needs_and_the_adapters_name_the_same_rules():
    module = load("counts")
    assert set(module.NEEDS) == set(module.ADAPTERS)
    assert set(module.NEEDS) == {f"{r}@1" for r in FAMILY}
    assert all(isinstance(v, tuple) and all(isinstance(a, str) for a in v) for v in module.NEEDS.values())


def test_every_rule_with_a_reference_function_has_an_adapter_or_a_reason():
    module = load("counts")
    for rule_id, (version, function) in reference.REFERENCES.items():
        if function.__module__ != ref.__name__:
            continue
        key = f"{rule_id}@{version}"
        assert key in module.ADAPTERS or key in NOT_ADAPTED or key in NO_STEP, key
    assert all(reason for reason in NOT_ADAPTED.values())
    assert all(k not in load("counts").ADAPTERS for k in NOT_ADAPTED)


def test_every_registry_param_of_the_family_is_read_or_has_a_reason():
    text = ADAPTER_PATH.read_text()
    registry = facts.rules()
    for rule in FAMILY:
        for param in registry[rule]["params"]:
            read = re.search(r'\.get\("%s"\)|\["%s"\]' % (param, param), text) is not None
            if (rule, param) in NOT_READ:
                assert not read, f"{rule}.{param} is read, drop its reason"
                assert NOT_READ[(rule, param)]
            else:
                assert read, f"{rule}.{param} is neither read nor excused"


def test_the_adapter_module_imports_numpy_and_the_standard_library_only_and_never_names_the_product():
    text = ADAPTER_PATH.read_text()
    assert re.findall(r"^(?:import|from) (\w+)", text, re.M) == ["numpy"]
    assert "annz" + "arro" not in text


def test_the_adapters_agree_with_the_registry_on_the_reference_names():
    registry = facts.rules()
    for rule_id, name in NAME_OF.items():
        assert registry[rule_id.split("@")[0]]["reference"] == name


# --- mutations of the adapter -----------------------------------------------------------------------------------------------------------------

MUTATIONS = [
    ("a dropped arrangement of the bar height", 'arrangement=step.get("arrangement")', "arrangement=None", check_bar_height),
    ("an input of the bar height picked by the wrong aspect", '_first(ctx, inputs, "counts"))\n    if grid is None:\n        return None\n    axes = _axes_of_grid(ctx, inputs, grid)',
     '_first(ctx, inputs, "values"))\n    if grid is None:\n        return None\n    axes = _axes_of_grid(ctx, inputs, grid)', check_bar_height),
    ("the swapped limits of the colour range", 'step.get("min"), step.get("max")', 'step.get("max"), step.get("min")', check_count_range),
    ("a dropped three-dimensional view of the colour range", 'if step.get("view") == "3d":', 'if False:', check_count_range),
    ("a dropped diverging flag of the colour range", 'diverging=step.get("kind") == "measure" and step.get("stat") == "zscore"', "diverging=False", check_count_range),
    ("the swapped counts of the top level", "return function(cells, rows, shape[at],", "return function(cells, shape[at], rows,", check_top_level),
    ("a dropped adjust of the density", 'adjust = step.get("adjust")', "adjust = None", check_density),
    ("a dropped top of the regions", "top=step.get(\"top\")", "top=None", check_regions),
    ("a dropped reverse of the axis order", 'reverse=bool(step.get("reverse"))', "reverse=False", check_order_axis),
    ("a dropped group order of the cell-gene groups", 'base=step.get("group_order")', "base=None", check_order_groups),
    ("a dropped set order of the sets", "set_order=set_order, sizes=sizes", "set_order=None, sizes=sizes", check_order_sets),
]


@pytest.mark.parametrize("what,old,new,check", MUTATIONS, ids=[m[0].replace(" ", "_") for m in MUTATIONS])
def test_a_mutation_of_the_adapter_fails_the_equality_with_the_reference(what, old, new, check):
    assert check(load("counts")), "the real adapter must pass the check"
    try:
        passed = check(mutant(old, new))
    except Exception:                      # a mutation that breaks the call fails the equality as surely as a different number
        passed = False
    assert not passed, what


def test_the_mutation_helper_changes_the_text_it_is_given():
    with pytest.raises(AssertionError):
        mutant("a phrase the adapter never holds", "x")


# --- every step of the specification builder's cases -----------------------------------------------------------------------------------------

def synthetic_input(aspect, node, spec, nodes):
    root = aspect.split(":")[0]
    if root == "counts":
        n = sum(1 for i in node["inputs"] if nodes[i]["aspect"].split(":")[0] == "factor")
        return {"counts": np.arange(3 ** n, dtype=np.uint32), "shape": [3] * n, "cells_counted": 3 ** n, "cells_shown": 3 ** n}
    if root == "factor":
        return np.array(["a", "b", "c", "a"])
    if root == "values":
        grid = [nodes[i] for i in node["inputs"] if nodes[i]["aspect"] == "counts"]
        n = sum(1 for i in grid[0]["inputs"] if nodes[i]["aspect"].split(":")[0] == "factor") if grid else 1
        return np.arange(3.0 ** max(1, n))
    if root == "measure":
        return np.array([0.5, 1.0, 2.0, 4.0])
    if root == "color":
        return {"lo": None, "hi": None, "mid": None}
    return {"sizes": [3, 1, 2], "keys": [["a"], ["b"], ["@small"]]}


def test_every_step_of_the_cases_in_the_family_is_accepted_on_synthetic_inputs():
    module = load("counts")
    seen = set()
    for case in CASES:
        spec = build(case["document"], site={"subset_threshold": 200_000, "subset_size": 100_000})
        nodes = spec["nodes"]
        for node_id, node in nodes.items():
            for step in node["steps"]:
                if step["rule"] not in module.ADAPTERS:
                    continue
                names = node.get("inputs") or []
                aspects = [nodes[n]["aspect"] for n in names]
                inputs = [synthetic_input(a, nodes[n], spec, nodes) for a, n in zip(aspects, names)]
                result = invoke(module, step["rule"], None, step, inputs, aspects, node=node, spec=spec)
                assert encodable(result), (node_id, step["rule"])
                seen.add(step["rule"])
    assert {"bar.height@1", "order.levels@1", "count.range@1", "density.kde@1", "sets.regions@1"} <= seen
