"""The adapters of the page family against the reference called directly (M3b lane 12): each rule with the step's params set and unset, None
inputs, the JSON form, the registry's params, and mutations of the adapter that the checks must catch."""
import ast
import math
import re
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import reference
from annzarro.agent.plotspec.adapters import NO_STEP
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.adapter_util import encodable, load, make_ctx, ref_module, same

PAGE = ref_module("page")
RULES = {"color.log10@1": "log_color_values", "points.drop@1": "drawn_points", "color.domain@1": "color_domain",
         "draw.order@1": "draw_order", "cellgene.range@1": "color_range"}
#: reference functions of the module that are marked with no rule of this family: none (``categorical_colours`` is the rule ``colour.categorical@1``,
#: which ``adapters.NO_STEP`` names: no node holds a step of it)
NOT_ADAPTED = {}
#: step params the registry names that no adapter reads, with the reason
UNREAD = {"lo": "an output (@data), not an input", "hi": "an output (@data), not an input",
          "dot_min": "the reference computes the colour range only and takes no dot range",
          "dot_max": "the reference computes the colour range only and takes no dot range",
          "height_limits": "the reference computes the colour range only and takes no bar-height range"}

X = np.array([0.0, 1.0, np.nan, 3.0, 4.0, 5.0, 6.0, 7.0])
Y = np.array([1.0, 2.0, 3.0, 4.0, np.nan, 6.0, 7.0, 8.0])
Z = np.array([1.0, 1.0, 1.0, 1.0, 1.0, np.nan, 1.0, 1.0])
COLOR = np.array([0.0, 1.0, 5.0, np.nan, 100.0, 10.0, 0.3, 2.0])
SPEC = {"nodes": {"color": {"aspect": "color", "steps": [{"rule": "color.log10@1", "on": True}]},
                  "scale": {"aspect": "colorScale", "steps": [{"rule": "color.domain@1", "center": True}]},
                  "mask": {"aspect": "mask", "inputs": ["color", "x", "y"]}}}


def run(module, rule, value, step, inputs=(), aspects=(), node=None, spec=None):
    """What the script does for one step, with ``module`` (an adapter module or a namespace holding ADAPTERS)."""
    adapters = module["ADAPTERS"] if isinstance(module, dict) else module.ADAPTERS
    ctx = make_ctx(PAGE, node=node, aspects=aspects, spec=spec)
    return adapters[rule](ctx["refs"][RULES[rule]], value, step, list(inputs), ctx)


def mask_of(adapters, **step):
    return run(adapters, "points.drop@1", None, {"rule": "points.drop@1", **step}, [COLOR, X, Y], ["color", "x", "y"])


MASK_STEP = {"hide_nan": True, "hide_outliers": True, "min": 0.5, "max": 50.0}
SCALE_STEP = {"min": 10.0, "max": 60.0, "units": "data", "locked": True, "center": False, "hide_outliers": True}
RANGE_STEP = {"limits": [0.5, 3.0], "center": 1.0}
MATRIX = np.array([[0.0, 1.0, np.nan], [2.0, 5.0, 4.0], [-1.0, 0.5, 9.0]])


def check_log10(adapters):
    ok = True
    for step, args in (({"floor": 2.0}, (2.0,)), ({"floor": None}, ()), ({"on": True, "floor": 0.5}, (0.5,))):
        got = run(adapters, "color.log10@1", COLOR, {"rule": "color.log10@1", **step})
        ok &= same(got, PAGE.log_color_values(COLOR, *args)[0])
    return bool(ok)


def check_mask(adapters):
    ok = True
    for step, kw in ((MASK_STEP, {"hide_nan": True, "hide_outliers": True, "color_min": 0.5, "color_max": 50.0}), ({}, {})):
        got = mask_of(adapters, **step)
        want = PAGE.drawn_points(X, Y, None, COLOR, "numerical", **kw)
        ok &= same({k: got[k] for k in want}, want)
    return bool(ok)


def check_mask_axes(adapters):
    got = run(adapters, "points.drop@1", None, {"rule": "points.drop@1", "hide_nan": True}, [X, Y, Z, COLOR], ["x", "y", "z", "color"])
    want = PAGE.drawn_points(X, Y, Z, COLOR, "numerical", True)
    return same({k: got[k] for k in want}, want)


def check_domain(adapters):
    ok = True
    unlocked = {"min": 10.0, "max": 60.0, "locked": False}      # typed bounds of an unlocked range: held on the first draw
    centred = {"min": 10.0, "max": 60.0, "locked": True, "center": True}
    for step in (SCALE_STEP, {}, {"center": True, "hide_outliers": True}, unlocked, centred):
        mask = mask_of(adapters, hide_outliers=bool(step.get("hide_outliers")), min=10.0, max=60.0)
        for logged, spec in ((True, SPEC), (False, {"nodes": {**SPEC["nodes"], "color": {"aspect": "color", "steps": []}}})):
            got = run(adapters, "color.domain@1", None, {"rule": "color.domain@1", **step}, [mask], ["mask"],
                      node={"inputs": ["mask"]}, spec=spec)
            want = PAGE.color_domain(COLOR, step.get("min"), step.get("max"), bool(step.get("locked")), bool(step.get("center")),
                                     bool(step.get("hide_outliers")), logged, step.get("units") or "drawn", True, None, mask["keep"])
            ok &= same(got, list(want))
    return bool(ok)


def check_order(adapters):
    ok = True
    scale = [1.0, 20.0]
    for step, centred, args in (({"by_color": False}, False, {"by_color": False}), ({}, False, {}), ({"by_color": True}, True, {"by_color": True})):
        node = {"inputs": ["color", "scale"]}
        spec = {"nodes": {"color": {"aspect": "color"}, "scale": {"aspect": "colorScale",
                                                                   "steps": [{"rule": "color.domain@1", "center": centred}]}}}
        got = run(adapters, "draw.order@1", None, {"rule": "draw.order@1", **step}, [COLOR, scale], ["color", "colorScale"], node=node, spec=spec)
        want = PAGE.draw_order(COLOR, None, centred, 1.0, 20.0, **args)
        ok &= same(got, want)
    got = run(adapters, "draw.order@1", None, {"rule": "draw.order@1"}, [COLOR, Z], ["color", "z"])
    ok &= same(got, PAGE.draw_order(COLOR, three_d=True))
    got = run(adapters, "draw.order@1", None, {"rule": "draw.order@1", "by_color": None}, [COLOR], ["color"])
    ok &= same(got, PAGE.draw_order(COLOR))
    return bool(ok)


def check_range(adapters):
    ok = True
    for step, kw in ((RANGE_STEP, {"color_min": 0.5, "color_max": 3.0, "center": 1.0}), ({}, {}), ({"limits": [None, 3.0]}, {"color_max": 3.0})):
        got = run(adapters, "cellgene.range@1", MATRIX, {"rule": "cellgene.range@1", **step})
        ok &= same(got, list(PAGE.color_range(MATRIX, **kw)))
    return bool(ok)


CHECKS = [check_log10, check_mask, check_mask_axes, check_domain, check_order, check_range]
module = load("page")


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_the_adapter_equals_the_reference_called_directly(check):
    assert check(module)


def test_the_parameters_set_to_non_default_values_change_each_result():
    assert not same(run(module, "color.log10@1", COLOR, {"rule": "x", "on": True, "floor": 2.0}), run(module, "color.log10@1", COLOR, {"rule": "x"}))
    assert not same(run(module, "color.log10@1", COLOR, {"rule": "x", "on": False}), run(module, "color.log10@1", COLOR, {"rule": "x"}))
    assert mask_of(module, **MASK_STEP)["drawn"] != mask_of(module)["drawn"]
    mask = mask_of(module, hide_outliers=True, min=10.0, max=60.0)
    node = {"inputs": ["mask"]}
    full = run(module, "color.domain@1", None, {"rule": "x", **SCALE_STEP}, [mask], ["mask"], node=node, spec=SPEC)
    assert full != run(module, "color.domain@1", None, {"rule": "x"}, [mask], ["mask"], node=node, spec=SPEC)
    flat = {"nodes": {**SPEC["nodes"], "color": {"aspect": "color", "steps": []}}}
    assert full != run(module, "color.domain@1", None, {"rule": "x", **SCALE_STEP}, [mask], ["mask"], node=node, spec=flat)
    colors = [COLOR, [1.0, 20.0]]
    a = run(module, "draw.order@1", None, {"rule": "x", "by_color": False}, colors, ["color", "colorScale"])
    assert not same(a, run(module, "draw.order@1", None, {"rule": "x"}, colors, ["color", "colorScale"]))
    assert run(module, "cellgene.range@1", MATRIX, {"rule": "x", **RANGE_STEP}) != run(module, "cellgene.range@1", MATRIX, {"rule": "x"})


def test_a_step_that_sets_nothing_gives_the_reference_with_its_defaults():
    unset = {"on": None, "floor": None}
    assert same(run(module, "color.log10@1", COLOR, {"rule": "x", **unset}), PAGE.log_color_values(COLOR)[0])
    unset = {"hide_nan": None, "hide_outliers": None, "min": None, "max": None}
    got, want = mask_of(module, **unset), PAGE.drawn_points(X, Y, None, COLOR, "numerical")
    assert same({k: got[k] for k in want}, want)
    mask = mask_of(module)
    unset = {k: None for k in ("min", "max", "units", "locked", "center", "hide_outliers")}
    got = run(module, "color.domain@1", None, {"rule": "x", **unset}, [mask], ["mask"], node={"inputs": ["mask"]}, spec=SPEC)
    assert same(got, list(PAGE.color_domain(COLOR, log=True, keep=mask["keep"])))
    got = run(module, "draw.order@1", None, {"rule": "x", "by_color": None}, [COLOR], ["color"])
    assert same(got, PAGE.draw_order(COLOR))
    got = run(module, "cellgene.range@1", MATRIX, {"rule": "x", "limits": None, "center": None})
    assert same(got, list(PAGE.color_range(MATRIX)))


def test_a_categorical_colour_is_masked_by_its_missing_labels_and_has_no_scale():
    factor = {"codes": np.array([0, 1, -1, 0, 1, 1, -1, 0]), "levels": ["a", "b"]}
    labels = ["a", "b", None, "a", "b", "b", None, "a"]
    got = run(module, "points.drop@1", None, {"rule": "x", "hide_nan": True}, [factor, X, Y], ["color", "x", "y"])
    want = PAGE.drawn_points(X, Y, None, labels, "categorical", True)
    assert same({k: got[k] for k in want}, want) and "color" not in got
    assert run(module, "color.domain@1", None, {"rule": "x"}, [got], ["mask"], node={"inputs": ["mask"]}, spec=SPEC) is None
    order = run(module, "draw.order@1", None, {"rule": "x"}, [factor], ["color"])
    assert same(order, np.arange(8, dtype=np.int64))
    names = np.array(["a", "", "b", "nan", "a", "b", "a", "b"])
    text = run(module, "points.drop@1", None, {"rule": "x", "hide_nan": True}, [names, X, Y], ["color", "x", "y"])
    want = PAGE.drawn_points(X, Y, None, names, "categorical", True)
    assert want["color_nan"] == 2 and same({k: text[k] for k in want}, want)


def test_the_mask_carries_the_colour_and_the_points_drawn_apart_from_the_outlier_rule():
    mask = mask_of(module, **MASK_STEP)
    assert same(mask["color"], COLOR)
    loose = PAGE.drawn_points(X, Y, None, COLOR, "numerical", True, False, 0.5, 50.0)["mask"]
    assert same(mask["keep"], loose) and not same(mask["keep"], mask["mask"])


def test_a_mask_with_no_colour_input_is_computed_from_the_axes_alone():
    got = run(module, "points.drop@1", None, {"rule": "x", "hide_nan": True}, [X, Y], ["x", "y"])
    want = PAGE.drawn_points(X, Y, None, None, "numerical", True)
    assert same({k: got[k] for k in want}, want) and "color" not in got


def test_a_none_input_or_a_missing_needed_input_gives_none():
    assert run(module, "color.log10@1", None, {"rule": "x"}) is None
    assert run(module, "points.drop@1", None, {"rule": "x"}, [None, X, Y], ["color", "x", "y"]) is None
    assert run(module, "points.drop@1", None, {"rule": "x"}, [COLOR, None, Y], ["color", "x", "y"]) is None
    assert run(module, "points.drop@1", None, {"rule": "x"}, [COLOR, X], ["color", "x"]) is None
    assert run(module, "color.domain@1", None, {"rule": "x"}, [None], ["mask"]) is None
    assert run(module, "color.domain@1", None, {"rule": "x"}, [], []) is None
    assert run(module, "draw.order@1", None, {"rule": "x"}, [None], ["color"]) is None
    assert run(module, "draw.order@1", None, {"rule": "x"}, [X], ["x"]) is None
    assert run(module, "cellgene.range@1", None, {"rule": "x"}) is None


def test_every_result_can_be_written_as_json():
    mask = mask_of(module, **MASK_STEP)
    scale = run(module, "color.domain@1", None, {"rule": "x", **SCALE_STEP}, [mask], ["mask"], node={"inputs": ["mask"]}, spec=SPEC)
    results = [run(module, "color.log10@1", COLOR, {"rule": "x"}), mask, scale,
               run(module, "draw.order@1", None, {"rule": "x"}, [COLOR, scale], ["color", "colorScale"]),
               run(module, "cellgene.range@1", MATRIX, {"rule": "x", **RANGE_STEP})]
    assert all(encodable(r) for r in results)


def test_needs_and_adapters_name_the_same_rules_and_cover_the_reference():
    assert set(module.NEEDS) == set(module.ADAPTERS) == set(RULES)
    marked = {f"{rule}@{version}": function.__name__ for rule, (version, function) in reference.REFERENCES.items() if function.__module__ == PAGE.__name__}
    assert {k: v for k, v in marked.items() if k not in NO_STEP} == RULES
    assert {k for k in marked if k in NO_STEP} == {"colour.categorical@1"}
    unmarked = {name for name, fn in vars(PAGE).items() if callable(fn) and getattr(fn, "__module__", None) == PAGE.__name__
                and not name.startswith("_") and name not in marked.values()}
    assert unmarked == set(NOT_ADAPTED)
    assert all(NOT_ADAPTED.values())


def code_text():
    """The adapter module's text without its docstring (a param named only there is not read)."""
    path = Path(module.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    tree.body = tree.body[1:]
    return ast.unparse(tree)


def test_every_param_the_registry_names_is_read_by_an_adapter_or_listed_with_a_reason():
    rules = facts.rules()
    text = code_text()
    for rule_id in RULES:
        for param in rules[rule_id.split("@")[0]]["params"]:
            read = re.search(r"step\.get\(['\"]%s['\"]\)" % re.escape(param), text)
            assert read or UNREAD.get(param), (rule_id, param)
    assert all(UNREAD.values())
    for param in UNREAD:
        assert not re.search(r"step\.get\(['\"]%s['\"]\)" % param, text), param


def test_the_adapter_names_no_package_and_imports_only_numpy_and_the_standard_library():
    text = Path(module.__file__).read_text(encoding="utf-8")
    assert "annzarro" not in text
    imports = [n for n in ast.walk(ast.parse(text)) if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert {getattr(n, "module", None) or n.names[0].name for n in imports} <= {"numpy"}


# ------------------------------------------------------------------------------------------------ mutations
def mutated(old, new):
    text = Path(module.__file__).read_text(encoding="utf-8")
    assert text.count(old) >= 1, old
    namespace = {"__name__": "mutant"}
    exec(compile(text.replace(old, new, 1), "mutant", "exec"), namespace)
    return namespace


def grey_mask(adapters, rows, **step):
    """The mask beside a table's rows; None when the adapter stops with its named stop (GreyPointWouldBeHidden)."""
    try:
        return run(adapters, "points.drop@1", None, {"rule": "points.drop@1", **step}, [COLOR, X, Y, rows], ["color", "x", "y", "rows"])
    except Exception as error:
        if type(error).__name__ != "GreyPointWouldBeHidden":
            raise
        return None


def test_a_table_filter_that_is_not_computed_stops_a_mask_that_hides_points_with_a_named_stop():
    """Review r2 N1: a rows input that is None (the table's filter is a stop) is no 'no grey points': Hide NaN or Hide outliers stop the mask."""
    for step in ({"hide_nan": True}, {"hide_outliers": True, "min": 0.5, "max": 50.0}):
        with pytest.raises(Exception) as caught:
            run(module, "points.drop@1", None, {"rule": "points.drop@1", **step}, [COLOR, X, Y, None], ["color", "x", "y", "rows"])
        assert type(caught.value).__name__ == "TableFilterNotComputed"
    plain = run(module, "points.drop@1", None, {"rule": "points.drop@1"}, [COLOR, X, Y, None], ["color", "x", "y", "rows"])
    assert plain is not None and plain["drawn"] == PAGE.drawn_points(X, Y, None, COLOR, "numerical")["drawn"]


def test_hide_outliers_under_log_reads_a_bound_in_data_units_as_log10():
    """Review r2 N3: the page turns a data-unit bound into log10 before it masks (array-stats.js restoreColorRange); a bound in drawn units holds."""
    def spec(units):
        return {"nodes": {"color": {"aspect": "color", "panel": "p", "steps": [{"rule": "color.log10@1", "on": True}]},
                          "scale": {"aspect": "colorScale", "panel": "p", "steps": [{"rule": "color.domain@1", "units": units}]},
                          "mask": {"aspect": "mask", "panel": "p", "inputs": ["color", "x", "y"]}}}
    step = {"rule": "points.drop@1", "hide_outliers": True, "max": 10 ** 1.5}
    got = {}
    for units in ("data", "drawn"):
        sp = spec(units)
        got[units] = run(module, "points.drop@1", None, step, [COLOR, X, Y], ["color", "x", "y"], node=dict(sp["nodes"]["mask"]), spec=sp)
    want = PAGE.drawn_points(X, Y, None, COLOR, "numerical", False, True, None, 1.5)
    assert got["data"]["outliers"] == want["outliers"] and same(got["data"]["mask"], want["mask"])
    assert got["drawn"]["outliers"] == PAGE.drawn_points(X, Y, None, COLOR, "numerical", False, True, None, 10 ** 1.5)["outliers"] != want["outliers"]


def test_a_group_turned_off_in_the_colour_grouping_is_left_out_of_the_mask():
    """Review r2 N2: the page leaves the cells of an off group out (series.hide, offMask); ``shown`` is per level, a missing cell stays as it was."""
    factor = {"codes": np.array([0, 1, -1, 0, 1, 1, -1, 0]), "levels": ["a", "b"], "shown": [False, True]}
    got = run(module, "points.drop@1", None, {"rule": "x"}, [factor, X, Y], ["color", "x", "y"])
    plain = PAGE.drawn_points(X, Y, None, ["a", "b", None, "a", "b", "b", None, "a"], "categorical")
    off = np.array([True, False, False, True, False, False, False, True])
    assert same(got["mask"], plain["mask"] & ~off) and got["drawn"] == int(np.count_nonzero(plain["mask"] & ~off))
    assert got["off_hidden"] == int(np.count_nonzero(plain["mask"] & off))
    everything = run(module, "points.drop@1", None, {"rule": "x"}, [dict(factor, shown=[True, True]), X, Y], ["color", "x", "y"])
    assert same(everything["mask"], plain["mask"]) and "off_hidden" not in everything


def test_a_grey_point_the_page_would_hide_is_a_named_stop():
    with pytest.raises(Exception) as caught:
        run(module, "points.drop@1", None, {"rule": "points.drop@1", "hide_outliers": True, "min": 0.5, "max": 50.0},
            [COLOR, X, Y, np.arange(4)], ["color", "x", "y", "rows"])
    assert type(caught.value).__name__ == "GreyPointWouldBeHidden"


def check_grey_outliers(adapters):
    """Lane 12, B2: a table that keeps the other points hides an outlier on its own points only; the reference drops every outlier, so an outlier
    outside the table makes the mask not computed, with Center on zero or without."""
    step = {"hide_outliers": True, "min": 0.5, "max": 50.0}
    stopped = [grey_mask(adapters, np.arange(4), **step, **extra) is None for extra in ({}, {"hide_nan": True})]
    kept = grey_mask(adapters, np.arange(7), **step) is not None and grey_mask(adapters, np.arange(8), **step) is not None
    return all(stopped) and kept


def test_an_outlier_outside_a_table_that_keeps_the_other_points_makes_the_mask_not_computed():
    assert check_grey_outliers(module)
    assert grey_mask(module, np.arange(4), hide_outliers=True, min=0.5, max=50.0) is None
    centred = {"nodes": {**SPEC["nodes"], "scale": {"aspect": "colorScale", "steps": [{"rule": "color.domain@1", "center": True, "hide_outliers": True}]}}}
    assert run(module, "color.domain@1", None, {"rule": "color.domain@1", "center": True, "hide_outliers": True}, [None], ["mask"], node=centred["nodes"]["scale"], spec=centred) is None


MUTATIONS = [
    ("a floor dropped", 'floor = step.get("floor")', "floor = None", check_log10),
    ("the colour range's limits dropped", 'limits = step.get("limits")', "limits = None", check_range),
    ("an outlier outside the table not a stop", "return bool(np.any((plain != result[\"mask\"])[grey]))", "return False", check_grey_outliers),
    ("the centre dropped", 'center = step.get("center")\n    return list', "center = None\n    return list", check_range),
    ("the outlier bounds dropped from the mask", 'given["color_min"], given["color_max"])\n    if color', "None, None)\n    if color", check_mask),
    ("the two outlier bounds swapped", 'given["hide_outliers"], given["color_min"], given["color_max"])\n    if color',
     'given["hide_outliers"], given["color_max"], given["color_min"])\n    if color', check_mask),
    ("the bounds of the scale dropped", 'step.get("min"), step.get("max")', "None, None", check_domain),
    ("the first draw read as a later one", '"drawn" if units is None else units, True, None', '"drawn" if units is None else units, False, None',
     check_domain),
    ("the locked flag dropped", 'options["locked"], options["center"]', "False, options['center']", check_domain),
    ("the log flag read as off", 'log = bool(logged is not None and logged.get("on") is not False)', "log = False", check_domain),
    ("the colour picked by the wrong aspect", 'ic, color = _find(ctx, inputs, "color")\n    if color is None:\n        return None\n    iz',
     'ic, color = _find(ctx, inputs, "x")\n    if color is None:\n        return None\n    iz', check_order),
    ("the sort flag dropped", 'by_color = True if by_color is None else bool(by_color)', "by_color = True", check_order),
    ("the 3D flag dropped", "by_color, z is not None)", "by_color, False)", check_order),
]


@pytest.mark.parametrize("label,old,new,check", MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_a_mutated_adapter_fails_the_check_of_its_rule(label, old, new, check):
    assert check(module)
    assert not check(mutated(old, new))


# ------------------------------------------------------------------------------------------------ the specification's own steps
def test_every_step_of_the_family_in_the_cases_is_accepted_with_inputs_of_the_right_format():
    seen = set()
    for case in cm.CASES:
        spec = build(case["document"], site={"subset_threshold": 1, "subset_size": 1})
        for node in spec["nodes"].values():
            for step in node.get("steps") or []:
                if step["rule"] not in RULES:
                    continue
                seen.add(step["rule"])
                names = node.get("inputs") or []
                aspects = [str((spec["nodes"].get(n) or {}).get("aspect", "")) for n in names]
                inputs = []
                for aspect in map(lambda a: a.split(":")[0], aspects):
                    inputs.append({"x": X, "y": Y, "z": Z, "color": COLOR, "rows": np.arange(8), "mask": mask_of(module),
                                   "colorScale": [0.0, 10.0]}.get(aspect))
                value = COLOR if step["rule"] == "color.log10@1" else None
                if step["rule"] == "cellgene.range@1":
                    value = MATRIX
                got = run(module, step["rule"], value, step, inputs, aspects, node=node, spec=spec)
                assert got is None or encodable(got), (case["name"], step["rule"])
                if step["rule"] in ("points.drop@1", "color.domain@1", "draw.order@1", "color.log10@1"):
                    assert got is not None, (case["name"], step["rule"], aspects)
    assert {"color.log10@1", "points.drop@1", "color.domain@1", "draw.order@1"} <= seen


def test_the_log_flag_of_the_colour_node_in_a_built_specification_reaches_the_scale():
    spec = build(cm.CASES[0]["document"], site={"subset_threshold": 1, "subset_size": 1})
    node = spec["nodes"]["cell-plot-a#colorScale"]
    step = node["steps"][0]
    mask = mask_of(module, min=0.5)
    got = run(module, "color.domain@1", None, step, [mask], ["mask"], node=node, spec=spec)
    want = PAGE.color_domain(COLOR, step["min"], None, True, False, False, True, "data", False, None, mask["keep"])
    assert same(got, list(want)) and math.isfinite(got[0])


def test_no_document_of_the_corpus_and_no_case_builds_a_step_of_a_rule_the_export_leaves_out():
    from annzarro.tests.agent.plotspec.test_spec_reads_every_key import corpus
    documents = [d for _, d in corpus()] + [c["document"] for c in cm.CASES]
    used = {step["rule"] for document in documents for node in build(document)["nodes"].values() for step in node.get("steps") or []}
    assert documents and not used & set(NO_STEP), sorted(used & set(NO_STEP))


def test_no_key_of_the_schema_and_no_family_reaches_a_rule_the_export_leaves_out():
    """The corpus test above holds the documents; this holds the schema: no key names a NO_STEP rule (``rule``), and no family, by its prefix and any
    id or value a key of it takes, makes the id of one, so a document the corpus does not have cannot build a step of one either."""
    from annzarro.agent import facts
    from annzarro.agent.schema import panel_schema
    left_out = {r.partition("@")[0] for r in NO_STEP}
    prefixes = {name: v["prefix"] for name, v in facts.methods().items()}
    named, families, values, free = set(), set(), {}, []

    def walk(node):
        if isinstance(node, dict):
            rule = node.get("rule")
            named.update([rule] if isinstance(rule, str) else rule or [])
            if isinstance(node.get("family"), str):
                families.add(node["family"])
                if not (node.get("values") or node.get("enum")):
                    free.append(node["family"])                    # a family key with free values: any text could make the id of a rule
                values.setdefault(node["family"], set()).update(str(v) for v in node.get("values") or node.get("enum") or [])
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(panel_schema()["panelTypes"])
    assert named and families, "the walk found no keys: the schema's shape changed"
    assert not free, f"a family key without listed values: the guard cannot see the ids it reaches ({sorted(set(free))})"
    assert not {r.partition("@")[0] for r in named} & left_out, sorted({r.partition("@")[0] for r in named} & left_out)
    assert families <= set(prefixes), sorted(families - set(prefixes))
    for family in families:
        ids = {str(i) for i in facts.methods()[family].get("ids") or []} | values[family]
        reached = {f"{prefixes[family]}.{i}" for i in ids} & left_out
        assert not reached, (family, sorted(reached))
