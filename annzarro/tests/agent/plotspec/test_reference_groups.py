"""The reference functions of the grid and of the grouping equal ``annzarro/core`` number for number.

``annzarro/agent/plotspec/reference/groups.py`` is the definition of the rules ``count.count`` / ``grid.counts`` and
``groups.build`` in Python. Each case here runs the product as the routes do (``parse_request``, ``plan``, the
``compute`` generator, without HTTP) over the grouping fixture, hands the reference the per-cell level codes of each
factor (read from the product's own single-factor grouping, so no binning is re-implemented), and requires the
same integers, names and order. No tolerance anywhere (design 11.5).
"""
import ast
import itertools
import pathlib

import numpy as np
import pytest

from annzarro.agent.plotspec import reference as package
from annzarro.agent.plotspec.reference import groups as R
from annzarro.core import cell_grid as cgr
from annzarro.core import cell_groups as cg
from annzarro.core import get_reader
from annzarro.tests.core import grouping_store as gs

GROUPS_PATH = pathlib.Path(R.__file__)
N = gs.N_OBS
THIRD = gs.SHOWN_THIRD
obs, binned = gs._obs, gs._binned


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return gs.make_store(tmp_path_factory.mktemp("groups") / "csc_zarr.zarr", "csc", "zarr")


# --------------------------------------------------------------------------------------------------------------
# What the product says
# --------------------------------------------------------------------------------------------------------------


def run_groups(path, parts, rows=None, small=None):
    body = {"shape": "grouping", "partitionings": parts}
    if small is not None:
        body["small"] = small
    plan = cg.plan(get_reader(path), path, cg.parse_request(body))
    events = list(cg.compute(plan, None if rows is None else np.asarray(rows, dtype=np.int64)))
    assert events[-1][0] == "result"
    return events[-1][1]


def run_grid(path, mode, parts, rows=None):
    plan = cgr.plan(get_reader(path), path, cgr.parse_request({"shape": "grid", "mode": mode, "partitionings": parts}))
    events = list(cgr.compute(plan, None if rows is None else np.asarray(rows, dtype=np.int64)))
    assert events[-1][0] == "result"
    return events[-1][1]


def factor_input(path, part, rows=None):
    """``(codes, names)`` of one factor: the product's own level of each cell shown (-1: in no level) and the levels it lists."""
    res = run_groups(path, [part], rows, {"threshold": 1, "mode": "keep"})
    assert res.refused is None, res.refused
    names = [lv["id"] for lv in res.partitionings[0]["levels"]]
    none = 0xFF if res.codes.dtype == np.uint8 else 0xFFFF
    of_group = np.asarray([names.index(g["key"][0]) for g in res.groups] + [-1], dtype=np.int64)
    return of_group[np.where(res.codes == none, len(res.groups), res.codes)], names


def inputs(path, parts, rows=None):
    pairs = [factor_input(path, p, rows) for p in parts]
    return [c for c, _ in pairs], [n for _, n in pairs]


def product_codes(res):
    none = 0xFF if res.codes.dtype == np.uint8 else 0xFFFF
    return np.where(res.codes == none, -1, res.codes.astype(np.int64)).astype(np.int32)


# --------------------------------------------------------------------------------------------------------------
# The grouping
# --------------------------------------------------------------------------------------------------------------

CT, COND, SAMPLE, DOUBLET = obs("cell_type"), obs("condition"), obs("sample"), obs("is_doublet")
PSEUDO = binned("pseudotime", "equal_width", 4)
TWO_OF_SIX = obs("cell_type", levels=["c:B cell", "c:T cell"], rest="exclude")
KEPT_OTHER = obs("cell_type", levels=["c:B cell", "c:T cell"], rest="other")

GROUP_CASES = {
    "one_factor_keep": dict(parts=[CT]),
    "two_factors": dict(parts=[CT, COND]),
    "three_factors": dict(parts=[CT, COND, DOUBLET]),
    "na_level": dict(parts=[PSEUDO, COND]),
    "other_level": dict(parts=[KEPT_OTHER, COND]),
    "group_of_one_cell": dict(parts=[CT, COND], rows=[7], small={"threshold": 1, "mode": "keep"}),
    "keep": dict(parts=[CT, COND], small={"threshold": 30, "mode": "keep"}),
    "collect": dict(parts=[CT, COND], small={"threshold": 30, "mode": "collect"}),
    "hide": dict(parts=[CT, COND], small={"threshold": 30, "mode": "hide"}),
    "threshold_equal_is_kept": dict(parts=[CT], small={"threshold": 45, "mode": "collect"}),
    "threshold_one_over_is_small": dict(parts=[CT], small={"threshold": 46, "mode": "hide"}),
    "no_group": dict(parts=[TWO_OF_SIX, COND], small={"threshold": 10, "mode": "collect"}),
    "subset": dict(parts=[CT, COND], rows=THIRD, small={"threshold": 20, "mode": "collect"}),
    "empty_selection": dict(parts=[CT, COND], rows=[], small={"threshold": 10, "mode": "collect"}),
    "separator": dict(parts=[CT, COND], separator=" / "),
    "visible_only": dict(parts=[CT, COND], small={"threshold": 30, "mode": "collect"},
                         visible={"mode": "only", "keys": [["c:B cell", "c:ctrl"], ["c:T cell", "c:treated"]]}),
    "visible_except": dict(parts=[CT, COND], visible={"mode": "except", "keys": [["c:B cell", "c:ctrl"]]}),
}


def reference_of(path, c, module=R, mask=None):
    rows = c.get("rows")
    codes, names = inputs(path, c["parts"], None if mask is not None else rows)
    return module.group_cells(codes, names, c.get("small"), c.get("separator", " | "), c.get("visible"), mask=mask), names


def compare_groups(res, got, names, c):
    """The first difference between the product's result and the reference's, or None."""
    keys = [g["key"] for g in res.groups]
    checks = {
        "keys": got["keys"] == keys,
        "sizes": got["sizes"] == [g["n"] for g in res.groups],
        "cells_grouped": got["cells_grouped"] == res.n_grouped,
        "codes": got["codes"].dtype == np.int32 and got["codes"].tolist() == product_codes(res).tolist(),
        "n_small": (got["n_small"], got["n_small_cells"]) == (res.small["n_small"], res.small["n_cells"]),
        "names": got["groups"] == [c.get("separator", " | ").join(k) for k in keys],
        "shown": got["shown"] == shown_by_hand(keys, c.get("visible")),
    }
    return next((k for k, ok in checks.items() if not ok), None)


def shown_by_hand(keys, visible):
    if visible is None:
        return [True] * len(keys)
    listed = {tuple(k) for k in visible["keys"]}
    return [k == ["@small"] or ((tuple(k) in listed) == (visible["mode"] == "only")) for k in keys]


def difference_of_group_case(path, c, module=R):
    got, names = reference_of(path, c, module)
    res = run_groups(path, c["parts"], c.get("rows"), c.get("small"))
    assert res.refused is None, res.refused
    return compare_groups(res, got, names, c)


@pytest.mark.parametrize("name", list(GROUP_CASES))
def test_group_cells_equals_the_product(name, store):
    difference = difference_of_group_case(store, GROUP_CASES[name])
    assert difference is None, f"{name}: {difference} differs"


def test_the_cases_reach_what_they_name(store):
    """Each case is the case it says: the fixture has the groups the assertions rely on."""
    def res(name):
        c = GROUP_CASES[name]
        return run_groups(store, c["parts"], c.get("rows"), c.get("small"))
    assert [g["n"] for g in res("one_factor_keep").groups][-1] == 5                      # the small Platelet group
    assert res("na_level").partitionings[0]["levels"][-1]["id"] == "@na"
    assert any("@other" in g["key"] for g in res("other_level").groups)
    assert [g["n"] for g in res("group_of_one_cell").groups] == [1]
    assert res("collect").groups[-1]["key"] == ["@small"] and res("collect").small["n_small"] > 0
    assert not any(g["key"] == ["@small"] for g in res("hide").groups) and res("hide").n_grouped < N
    assert 45 in [g["n"] for g in res("threshold_equal_is_kept").groups]
    assert res("threshold_equal_is_kept").small["n_small"] == 1                          # only the 5 is small at 45
    assert res("threshold_one_over_is_small").small["n_small"] == 2                      # the 45 joins it at 46
    assert res("no_group").n_grouped < N                                                 # cells in no group
    assert res("empty_selection").groups == [] and res("empty_selection").codes.size == 0
    assert res("subset").n_shown == len(THIRD)


def test_a_mask_selects_the_cells_as_a_shown_subset_does(store):
    mask = np.zeros(N, dtype=bool)
    mask[::3] = True
    c = dict(parts=[CT, COND], small={"threshold": 20, "mode": "collect"})
    codes, names = inputs(store, c["parts"])                                             # categorical: a level does not move with rows
    got = R.group_cells(codes, names, c["small"], mask=mask)
    res = run_groups(store, c["parts"], np.flatnonzero(mask), c["small"])
    assert compare_groups(res, got, names, c) is None
    assert got["codes"].size == int(mask.sum())
    empty = R.group_cells(codes, names, c["small"], mask=np.zeros(N, dtype=bool))
    assert empty["groups"] == [] and empty["cells_grouped"] == 0 and empty["codes"].size == 0


def test_codes_are_int32_and_sizes_are_python_integers_that_add_up(store):
    got, _ = reference_of(store, GROUP_CASES["collect"])
    assert got["codes"].dtype == np.int32
    assert all(type(s) is int for s in got["sizes"]) and type(got["cells_grouped"]) is int
    assert sum(got["sizes"]) == got["cells_grouped"] == int((got["codes"] >= 0).sum())
    assert got["codes"].max() == len(got["groups"]) - 1


def test_a_name_is_the_level_names_joined_by_the_separator_and_a_listed_key_is_shown_or_not(store):
    codes, ids = inputs(store, [CT, COND])
    labels = [[i[2:] for i in names] for names in ids]
    got = R.group_cells(codes, labels, {"threshold": 30, "mode": "collect"}, separator=" / ",
                        visible={"mode": "except", "keys": [["B cell", "ctrl"]]})
    assert got["groups"][:1] == ["B cell / ctrl"] and got["keys"][:1] == [["B cell", "ctrl"]]
    assert got["groups"][-1:] == ["@small"] and got["shown"][-1:] == [True]
    assert got["shown"][:1] == [False] and all(got["shown"][1:]) and len(got["shown"]) == len(got["groups"]) > 1
    only = R.group_cells(codes, labels, None, visible={"mode": "only", "keys": [["B cell", "ctrl"]]})
    assert only["shown"] == [k == ["B cell", "ctrl"] for k in only["keys"]]
    assert only["groups"][:1] == ["B cell | ctrl"]


# --------------------------------------------------------------------------------------------------------------
# The grid
# --------------------------------------------------------------------------------------------------------------

SET_T = obs("cell_type", member={"levels": ["c:T cell"]})
SET_DEPTH = obs("depth", member={"op": ">", "value": 2.0})
SET_DOUBLET = obs("is_doublet", member={"levels": ["c:true"]})

GRID_CASES = {
    "one_axis": dict(mode="categorical", parts=[CT]),
    "two_axes": dict(mode="categorical", parts=[CT, COND]),
    "three_axes": dict(mode="categorical", parts=[CT, COND, DOUBLET]),
    "unequal_axes": dict(mode="categorical", parts=[SAMPLE, COND]),
    "na_level_1d": dict(mode="1d", parts=[binned("pseudotime", "equal_width", 5), CT]),
    "zero_bin_1d": dict(mode="1d", parts=[binned("depth", "equal_width", 3, zero_bin=True), COND]),
    "two_dimensional": dict(mode="2d", parts=[binned("pseudotime", "equal_width", 4), binned("depth", "equal_width", 3, zero_bin=True), COND]),
    "other_level": dict(mode="categorical", parts=[obs("cell_type", levels=["c:T cell"], rest="other"), COND]),
    "cells_in_no_level": dict(mode="categorical", parts=[TWO_OF_SIX, COND]),
    "sets": dict(mode="sets", parts=[SET_T, SET_DEPTH, SET_DOUBLET]),
    "group_of_one_cell": dict(mode="categorical", parts=[CT, COND], rows=[7]),
    "subset": dict(mode="categorical", parts=[CT, COND], rows=THIRD),
    "empty_selection": dict(mode="categorical", parts=[CT, COND], rows=[]),
}


def grid_inputs(path, c):
    res = run_grid(path, c["mode"], c["parts"], c.get("rows"))
    assert res.refused is None, res.refused
    head, blocks = res.to_reply()
    codes, levels = [], []
    for part, axis in zip(c["parts"], head["axes"]):
        listed = list(axis["levels"])
        cell_codes, names = factor_input(path, part, c.get("rows"))
        lut = np.asarray([listed.index(n) if n in listed else -1 for n in names] + [-1], dtype=np.int64)
        codes.append(lut[np.where(cell_codes < 0, len(names), cell_codes)])
        levels.append(listed)
    return res, head, dict(blocks), codes, levels


def difference_of_grid_case(path, c, module=R):
    res, head, blocks, codes, levels = grid_inputs(path, c)
    got = module.cell_grid(codes, levels, c["mode"])
    shape = [len(a["levels"]) for a in head["axes"]]
    checks = {
        "shape": list(got["shape"]) == shape,
        "counts": got["counts"].dtype == np.uint32 and got["counts"].tolist() == np.asarray(blocks["counts"]).tolist(),
        "cells_counted": got["cells_counted"] == head["n_counted"],
        "cells_shown": got["cells_shown"] == head["n_shown"],
    }
    return next((k for k, ok in checks.items() if not ok), None)


@pytest.mark.parametrize("name", list(GRID_CASES))
def test_cell_grid_equals_the_product(name, store):
    difference = difference_of_grid_case(store, GRID_CASES[name])
    assert difference is None, f"{name}: {difference} differs"


def test_the_grid_cases_reach_what_they_name(store):
    def head_of(name):
        c = GRID_CASES[name]
        return grid_inputs(store, c)[1]
    assert [len(a["levels"]) for a in head_of("three_axes")["axes"]] == [6, 2, 2]
    assert head_of("na_level_1d")["axes"][0]["levels"][-1] == "@na"
    assert "@other" in head_of("other_level")["axes"][0]["levels"]
    assert head_of("cells_in_no_level")["n_counted"] < N
    assert head_of("sets")["axes"][0]["levels"] == ["@in", "@out"]
    assert head_of("group_of_one_cell")["n_counted"] == 1
    assert head_of("empty_selection")["n_shown"] == 0 and head_of("empty_selection")["n_counted"] == 0
    assert head_of("subset")["n_shown"] == len(THIRD)


def test_the_first_axis_is_slowest_in_a_hand_made_grid():
    got = R.cell_grid([np.array([0, 0, 1, 2]), np.array([1, 1, 0, 1])], [["a", "b", "c"], ["x", "y"]])
    assert got["shape"] == [3, 2] and got["counts"].tolist() == [0, 2, 1, 0, 0, 1]
    assert (got["cells_counted"], got["cells_shown"]) == (4, 4)
    masked = R.cell_grid([np.array([0, 0, 1, 2])], [["a", "b", "c"]], "categorical", mask=np.array([True, False, True, True]))
    assert masked["counts"].tolist() == [1, 1, 1] and masked["cells_shown"] == 3


def test_a_mode_takes_the_axes_the_product_does():
    for mode, (fewest, most) in cgr.AXES.items():
        assert R.AXES[mode] == (fewest, most if mode != "sets" else cgr.GRID_LIMITS["sets"]), mode
    with pytest.raises(ValueError):
        R.cell_grid([np.array([0])], [["a"]], "2d")
    with pytest.raises(ValueError):
        R.cell_grid([np.array([0])] * 4, [["a"]] * 4, "categorical")


# --------------------------------------------------------------------------------------------------------------
# The markers and the imports
# --------------------------------------------------------------------------------------------------------------


def test_the_rule_set_of_the_module_is_the_named_functions_at_version_1():
    mine = {r: v for r, v in package.REFERENCES.items() if getattr(v[1], "__module__", "") == R.__name__}
    assert mine == {"count.count": (1, R.cell_grid), "grid.counts": (1, R.cell_grid), "groups.build": (1, R.group_cells)}


def test_the_module_imports_numpy_and_the_standard_library_only():
    tree = ast.parse(GROUPS_PATH.read_text())
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules += [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules.append("." * node.level + (node.module or ""))
            if node.level:
                assert node.module is None and [a.name for a in node.names] == ["rule"], ast.dump(node)
    assert set(modules) <= {"numpy", "."}, modules
    assert "." in modules


# --------------------------------------------------------------------------------------------------------------
# One mutation of each function, which must make its case fail
# --------------------------------------------------------------------------------------------------------------


def mutant(old, new):
    """``groups.py`` with ``old`` (found once) replaced by ``new``, run as a module of its own."""
    source = GROUPS_PATH.read_text()
    assert source.count(old) == 1, f"{old!r} is in groups.py {source.count(old)} times"
    assert source.count("from . import rule") == 1
    source = source.replace(old, new).replace("from . import rule", "rule = lambda *a: (lambda f: f)")
    namespace = {"__name__": "mutant"}
    exec(compile(source, "mutant_groups.py", "exec"), namespace)

    class Module:
        cell_grid, group_cells = staticmethod(namespace["cell_grid"]), staticmethod(namespace["group_cells"])
    return Module


#: name -> (function, case, old, new)
MUTATIONS = {
    "cell_grid: the last axis slowest": ("cell_grid", "two_axes", "for c, width in zip(axes, shape):",
                                         "for c, width in zip(axes[::-1], shape[::-1]):"),
    "cell_grid: every cell shown counted": ("cell_grid", "cells_in_no_level", '"cells_counted": int(ok.sum())',
                                            '"cells_counted": n'),
    "group_cells: a small group is at or under the threshold": ("group_cells", "threshold_equal_is_kept",
                                                                "is_small = counts < threshold", "is_small = counts <= threshold"),
    "group_cells: the collected group is not appended": ("group_cells", "collect", 'if mode == "collect":',
                                                         'if mode == "collect" and False:'),
    "group_cells: hide only collects": ("group_cells", "hide", 'if mode != "keep" and is_small.any():',
                                        'if mode == "collect" and is_small.any():'),
    "group_cells: the separator is fixed": ("group_cells", "separator", "separator.join(key)", '" | ".join(key)'),
    "group_cells: visible only reads as except": ("group_cells", "visible_only", 'return on if visible["mode"] == "only" else not on',
                                                  'return not on'),
}


def difference_with(module, function, case, path):
    if function == "cell_grid":
        return difference_of_grid_case(path, GRID_CASES[case], module)
    return difference_of_group_case(path, GROUP_CASES[case], module)


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_a_mutation_of_the_function_makes_its_case_fail(mutation, store):
    function, case, old, new = MUTATIONS[mutation]
    assert difference_with(R, function, case, store) is None                  # the function as it is passes
    assert difference_with(mutant(old, new), function, case, store) is not None, f"{mutation}: {case} did not notice"


def test_a_mutation_that_changes_nothing_changes_no_case(store):
    """The negative control: the harness itself leaves every result as the module has it."""
    unchanged = mutant("is_small = counts < threshold", "is_small = counts < threshold")
    for name in GROUP_CASES:
        assert difference_of_group_case(store, GROUP_CASES[name], unchanged) is None, name
    for name in GRID_CASES:
        assert difference_of_grid_case(store, GRID_CASES[name], unchanged) is None, name


def test_every_function_has_a_mutation():
    assert {f for f, _, _, _ in MUTATIONS.values()} == {"cell_grid", "group_cells"}
