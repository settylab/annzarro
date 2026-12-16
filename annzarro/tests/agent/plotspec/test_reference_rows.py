"""The reference functions of a table's filter, a box's record and a swarm's sample
(``annzarro/agent/plotspec/reference/rows.py``), held to the page and to the server (design-0100-plot-spec.md section 7, tests 1 and 2).

Witnesses, none of them the function's own code:

* the page's vectors, ``tests/data/reference_rows_vectors.json``, written by ``tests/js/reference-rows-vectors.test.mjs``: the rows a
  filter builder passes (the vendored DataTables SearchBuilder behind a named stand-in, with the page's own ``searchBuilderPreDefined``,
  ``criteriaSearch`` and condition tables) and the record of a box (``utils/box-summary.js`` ``summarize`` and ``outliersOf``). Equal
  means (11.5): integers, row lists, histograms and counts identical; float64 within 1e-9 relative (chosen);
* ``annzarro.core.group_boxes.summarize`` on plain arrays, for the box: the five order statistics and the whisker ends identical, the
  counts, histogram and extremes identical, the mean and SD within 1e-9 relative;
* ``annzarro.core.group_boxes_points.sample`` on plain input, for the swarm: identical position and row lists.

Each function also names mutations that must make its equality fail (a ``>`` made ``>=``, the whisker multiple, the quantile method,
sampling with replacement): they prove the fixtures reach the edge each rule is about.

Findings in the comparisons are named in the tests: the page and the core agree on every box here; the core takes no ``range`` whisker
(the page does) and refuses a non-positive one; the filter's search text is not in the reference (it is DataTables'); a stored
criterion's ``type`` is never read on restore (the column's is).
"""
import ast
import json
import math
import pathlib
import types

import numpy as np
import pytest

from annzarro.agent.plotspec import reference as package
from annzarro.agent.plotspec.reference import rows as ref
from annzarro.core import group_boxes as gb
from annzarro.core import group_boxes_points as gp

DATA = pathlib.Path(__file__).resolve().parents[2] / "data"
VECTORS = json.loads((DATA / "reference_rows_vectors.json").read_text())
ROWS_PATH = pathlib.Path(ref.__file__)
#: Chosen (design 11.5): float64 numbers within 1e-9 relative of the page.
RTOL = 1e-9

TABLES = {t["name"]: t for t in VECTORS["tables"]}
BOXES = {b["name"]: b for b in VECTORS["boxes"]}
BOX_NUMBERS = ("min", "lower", "q1", "median", "q3", "upper", "max", "mean", "sd")
BOX_COUNTS = ("n", "n_no_value", "n_zero", "n_below", "n_above", "not_drawn")


# --- the two sides of a comparison -------------------------------------------------------------------------------

def table_diff(module, t):
    """None when the module's rows for the vector's table are the page's, else what differs."""
    got = module.table_rows(t["n_rows"], t["columns"], t["config"])
    got = [int(r) for r in got]
    return None if got == t["rows"] else f"{t['name']}: {got} != {t['rows']}"


def decode(values):
    return [float(v) if isinstance(v, str) else v for v in values]


def near(a, b):
    """Equal as 11.5 reads it: NaN with NaN (the page writes null), else 1e-9 relative; an infinity is written as text."""
    a = math.nan if a is None else float(a)
    b = math.nan if b is None else float(b)
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    return a == b or abs(a - b) <= RTOL * max(abs(a), abs(b))


def box_options(case):
    return {k: v for k, v in case["options"].items() if k in ("whisker", "bins", "extremes")}


def box_diff(module, case):
    """None when the module's record of the vector's box is the page's, else what differs."""
    got = module.box_summary(decode(case["values"]), **box_options(case))
    want = case["record"]
    for k in BOX_COUNTS:
        if int(got[k]) != want[k]:
            return f"{case['name']}: {k} {got[k]} != {want[k]}"
    for k in BOX_NUMBERS:
        if not near(float(got[k]), want[k]):
            return f"{case['name']}: {k} {got[k]} != {want[k]}"
    if [int(c) for c in got["hist"]] != want["hist"]:
        return f"{case['name']}: the histogram differs"
    for k in ("low", "high", "outliers"):
        g, w = list(got[k]), want[k]
        if len(g) != len(w) or not all(near(float(x), y) for x, y in zip(g, w)):
            return f"{case['name']}: {k} {g} != {w}"
    return None


def core_box(values, whisker=1.5, bins=256, extremes=20):
    a = np.array([math.nan if v is None else v for v in values], dtype=np.float64)
    box = gb.summarize([a], bins=bins, extremes=extremes, whisker=whisker)
    stats = dict(zip(gb.STATS, box.stats.tolist()))
    return stats, box.hist, box.extremes


def core_diff(module, values, **options):
    """None when the module's record is the core's on the plain array, else what differs."""
    got = module.box_summary(values, **options)
    stats, hist, extremes = core_box(values, **options)
    for k in ("n", "n_no_value", "n_zero", "n_below", "n_above"):
        if int(got[k]) != int(stats[k]):
            return f"{k} {got[k]} != {stats[k]}"
    for k in ("min", "lower", "q1", "median", "q3", "upper", "max"):
        a, b = float(got[k]), stats[k]
        if not (a == b or (math.isnan(a) and math.isnan(b))):
            return f"{k} {a!r} != {b!r}"
    for k in ("mean", "sd"):
        if not near(float(got[k]), stats[k]):
            return f"{k} {got[k]} != {stats[k]}"
    if [int(c) for c in got["hist"]] != [int(c) for c in hist]:
        return "the histogram differs"
    for name, row in (("low", extremes[0]), ("high", extremes[1])):
        g = np.asarray(got[name], dtype=np.float64)
        if g.shape != row.shape or not np.array_equal(g, row, equal_nan=True):
            return f"{name} {g} != {row}"
    return None


SWARMS = {
    "a sample of 3 of 10": dict(n=10, key="A", seed=0, limit=3),
    "a group no larger than the limit is sent whole, shuffled": dict(n=10, key="A", seed=0, limit=10),
    "a limit above the group": dict(n=10, key="A", seed=0, limit=25),
    "another seed": dict(n=10, key="A", seed=7, limit=3),
    "another group key": dict(n=10, key="B", seed=0, limit=3),
    "500 of 1000": dict(n=1000, key="x:y", seed=7, limit=500),
    "a key of non-ASCII text": dict(n=40, key="ßeta/β", seed=3, limit=9),
    "nearly all: 19 of 20 (a draw without replacement has no repeat)": dict(n=20, key="g", seed=1, limit=19),
    "a group of one cell": dict(n=1, key="solo", seed=0, limit=5),
    "the group's cells are rows of the dataset": dict(n=12, key="rows", seed=2, limit=5, rows=[40, 41, 5, 6, 90, 7, 8, 9, 100, 11, 12, 13]),
    "a large seed": dict(n=50, key="k", seed=2 ** 31 - 1, limit=10),
}


def swarm_reference(module, c):
    pos, rows = module.swarm_sample(c["n"], c["key"], c["seed"], c["limit"], c.get("rows"))
    return [int(p) for p in pos], [int(r) for r in rows]


def swarm_core(c):
    pos, rows = gp.sample(c["n"], gp.Points(max=c["limit"], seed=c["seed"]), c["key"],
                          None if c.get("rows") is None else np.asarray(c["rows"], dtype=np.int64))
    return [int(p) for p in pos], [int(r) for r in rows]


def swarm_diff(module, c):
    got, want = swarm_reference(module, c), swarm_core(c)
    return None if got == want else f"{got} != {want}"


# --- the markers and the imports ---------------------------------------------------------------------------------

def test_the_rules_of_this_module_are_the_two_named_at_version_1():
    mine = {rule: entry for rule, entry in package.REFERENCES.items() if entry[1].__module__ == ref.__name__}
    assert mine == {"table.filter": (1, ref.table_rows), "cellgene.boxes": (1, ref.box_summary)}


def test_the_swarm_sample_has_no_marker_because_no_rule_exists():
    assert all(entry[1] is not ref.swarm_sample for entry in package.REFERENCES.values())


def test_the_module_imports_numpy_and_the_standard_library_only():
    tree = ast.parse(ROWS_PATH.read_text())
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules += [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules.append("." * node.level + (node.module or ""))
            if node.level:
                assert node.module is None and [a.name for a in node.names] == ["rule"], ast.dump(node)
    assert set(modules) <= {"numpy", "math", "re", "zlib", "decimal", "."}, modules
    assert "." in modules                                   # the marker: ``from . import rule``


# --- the table: the page's rows -----------------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(TABLES))
def test_table_rows_equal_the_pages(name):
    assert table_diff(ref, TABLES[name]) is None


def test_the_vectors_cover_every_condition_of_every_type_and_the_functions_know_the_same_keys():
    assert VECTORS["searchbuilder"] == "DataTables SearchBuilder 1.4.2"
    for column_type, keys in VECTORS["condition_keys"].items():
        family = ref.condition_family(column_type)
        assert set(ref.CONDITIONS[family]) == set(keys), (column_type, family)


def test_every_condition_of_the_reference_is_run_by_some_vector_on_a_filled_criterion(monkeypatch):
    seen = set()
    for family, table in ref.CONDITIONS.items():
        for key, function in list(table.items()):
            monkeypatch.setitem(table, key, (lambda f, fam, k: lambda *a: (seen.add((fam, k)), f(*a))[1])(function, family, key))
    for t in TABLES.values():
        ref.table_rows(t["n_rows"], t["columns"], t["config"])
    assert seen == {(family, key) for family, table in ref.CONDITIONS.items() for key in table}


def test_the_numbers_are_written_as_javascript_writes_them():
    for v in VECTORS["number_strings"]:
        value = float(v["special"]) if v["special"] else v["value"]
        assert ref.js_number_string(value) == v["text"], v
    assert ref.js_number_string(True + 1) == "2"


def test_a_text_reads_as_a_number_as_javascript_reads_it():
    for v in VECTORS["to_number"]:
        want = float(v["value"]) if isinstance(v["value"], str) else float(v["value"])
        got = ref.js_to_number(v["text"])
        assert (math.isnan(want) and math.isnan(got)) or got == want, v


def test_a_formatted_number_is_read_as_the_vendored_file_reads_it():
    for v in VECTORS["parse_num_fmt"]:
        want = float(v["value"])
        got = ref.parse_num_fmt(v["text"])
        assert (math.isnan(want) and math.isnan(got)) or got == want, v


def test_a_boolean_column_is_one_of_booleans_and_nulls_with_at_least_one_boolean():
    assert ref.is_boolean_column([True, None, False])
    assert not ref.is_boolean_column([None, None]) and not ref.is_boolean_column([])
    assert not ref.is_boolean_column([True, 1]) and not ref.is_boolean_column(["Yes", "No"])
    assert [ref.filter_text(v, True) for v in (True, False, None)] == ["Yes", "No", ""]
    assert [ref.filter_text(v) for v in (None, "a", 1.5, 10, 1e21, 1e-7)] == ["", "a", "1.5", "10", "1e+21", "1e-7"]


def test_a_null_cell_reads_as_zero_in_a_number_condition():
    columns = [{"key": "k", "title": "t", "type": "num", "values": [None, 5, 0]}]
    config = {"logic": "AND", "criteria": [{"condition": "=", "data": "t", "origData": "k", "value": ["0"]}]}
    assert list(ref.table_rows(3, columns, config)) == [0, 2]


def test_the_stored_type_of_a_criterion_is_not_read_the_columns_is():
    columns = [{"key": "k", "title": "t", "type": "string", "values": ["B", "b", "C"]}]
    stored_as_num = {"condition": "contains", "data": "t", "origData": "k", "type": "num", "value": ["b"]}
    assert list(ref.table_rows(3, columns, {"logic": "AND", "criteria": [stored_as_num]})) == [0, 1]


def test_the_search_text_is_not_a_parameter():
    import inspect
    assert list(inspect.signature(ref.table_rows).parameters) == ["n_rows", "columns", "config"]


def test_the_input_is_not_changed():
    t = TABLES["AND with an OR inside"]
    before = json.dumps([t["columns"], t["config"]], sort_keys=True)
    ref.table_rows(t["n_rows"], t["columns"], t["config"])
    assert json.dumps([t["columns"], t["config"]], sort_keys=True) == before


# --- the box: the page's record and the core's --------------------------------------------------------------------

@pytest.mark.parametrize("name", list(BOXES))
def test_box_summary_equals_the_pages_record(name):
    assert box_diff(ref, BOXES[name]) is None


@pytest.mark.parametrize("name", [n for n, b in BOXES.items() if b["options"].get("whisker") != "range"])
def test_box_summary_equals_the_core_on_the_pages_cases(name):
    case = BOXES[name]
    assert core_diff(ref, decode(case["values"]), **box_options(case)) is None


def test_box_summary_equals_the_core_on_random_columns_with_ties_and_missing_values():
    rng = np.random.default_rng(20261216)          # chosen: a fixed seed, so a failure reruns
    for trial in range(60):
        n = int(rng.integers(0, 400))
        values = rng.normal(size=n) * rng.choice([1e-3, 1, 1e3])
        if trial % 2:
            values = np.round(values, 1)                                    # ties
        values[rng.random(n) < 0.05] = np.nan
        values[rng.random(n) < 0.02] = np.inf
        if trial % 5 == 0 and n:
            values[:] = values[0]                                            # a constant column
        options = dict(bins=int(rng.choice([16, 100, 256])), extremes=int(rng.choice([0, 5, 20])), whisker=float(rng.choice([0.5, 1.5, 3.0])))
        assert core_diff(ref, [float(v) for v in values], **options) is None, (trial, n, options)


def test_the_core_has_no_range_whisker_and_refuses_a_non_positive_one_where_the_page_takes_both():
    values = decode(BOXES["whisker range: min to max, no outliers"]["values"])
    assert ref.box_summary(values, whisker="range", bins=16)["n_above"] == 0
    with pytest.raises(TypeError):
        gb.summarize([np.array(values)], whisker="range", bins=16)


def test_a_quantile_is_numpys_linear_one():
    rng = np.random.default_rng(5)
    for n in (1, 2, 3, 4, 7, 8, 100, 101):
        v = rng.normal(size=n)
        got = ref.box_summary(list(v), bins=16, extremes=2)
        assert [got["q1"], got["median"], got["q3"]] == list(np.quantile(v, [0.25, 0.5, 0.75]))


def test_a_box_of_one_cell_has_the_value_everywhere_and_no_spread():
    got = ref.box_summary([4.25], bins=16, extremes=2)
    assert [got[k] for k in ("min", "lower", "q1", "median", "q3", "upper", "max", "mean")] == [4.25] * 8 and got["sd"] == 0
    assert list(got["hist"]).count(1) == 1 and sum(got["hist"]) == 1


def test_a_box_with_no_value_has_counts_and_no_numbers():
    got = ref.box_summary([None, math.nan, math.inf], bins=16, extremes=3)
    assert (got["n"], got["n_no_value"], got["n_zero"], got["n_below"], got["n_above"]) == (0, 3, 0, 0, 0)
    assert all(math.isnan(got[k]) for k in BOX_NUMBERS) and not any(got["hist"]) and got["outliers"] == []


def test_the_whisker_ends_are_values_of_the_box_never_inside_the_quartiles():
    got = ref.box_summary([1, 2, 3, 4, 5, 6, 7, 8, 9, 100], bins=16, extremes=4)
    assert got["upper"] == 9 and got["lower"] == 1 and got["outliers"] == [100] and got["not_drawn"] == 0


def test_outliers_beyond_the_kept_extremes_are_counted_not_drawn():
    got = BOXES["more outliers than the extremes kept: some are not drawn"]["record"]
    assert got["not_drawn"] > 0 and len(got["outliers"]) + got["not_drawn"] == got["n_below"] + got["n_above"]


# --- the swarm: the core's sample ---------------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(SWARMS))
def test_swarm_sample_equals_the_core(name):
    assert swarm_diff(ref, SWARMS[name]) is None


def test_a_sample_has_no_repeat_and_is_not_sorted():
    pos, _ = ref.swarm_sample(1000, "x:y", 7, 500)
    assert len(set(int(p) for p in pos)) == 500 and list(pos) != sorted(pos)
    whole, _ = ref.swarm_sample(10, "A", 0, 10)
    assert sorted(int(p) for p in whole) == list(range(10))


def test_the_seed_and_the_key_each_change_the_sample():
    a, _ = ref.swarm_sample(100, "A", 0, 10)
    assert list(a) == list(ref.swarm_sample(100, "A", 0, 10)[0])
    assert list(a) != list(ref.swarm_sample(100, "A", 1, 10)[0]) and list(a) != list(ref.swarm_sample(100, "B", 0, 10)[0])


# --- one mutation of each function, which must make its case fail -------------------------------------------------

def mutant(old, new):
    """``rows.py`` with ``old`` (found once) replaced by ``new``, run as a module of its own."""
    source = ROWS_PATH.read_text()
    assert source.count(old) == 1, f"{old!r} is in rows.py {source.count(old)} times"
    assert source.count("from . import rule") == 1
    source = source.replace(old, new).replace("from . import rule", "rule = lambda *a: (lambda f: f)")
    namespace = {"__name__": "mutant_rows"}
    exec(compile(source, "mutant_rows.py", "exec"), namespace)
    return types.SimpleNamespace(**namespace)


#: name -> (function, the case that must fail, the check, old, new)
MUTATIONS = {
    "table_rows: > as >=": ("table_rows", "num: >", table_diff, '">": lambda t, v: _num(t) > _num(v[0]),', '">": lambda t, v: _num(t) >= _num(v[0]),'),
    "table_rows: OR as AND": ("table_rows", "OR of two", table_diff, 'if logic == "OR":', 'if logic == "AND":'),
    "table_rows: an unfilled criterion is not skipped": ("table_rows", "an unfilled criterion (empty value) is skipped under AND", table_diff,
                                                        "if isinstance(node, _Criterion) and not node.filled:", "if False:"),
    "table_rows: a null cell is not 0 in a number condition": ("table_rows", "a null cell passes \"< 1\" on a number column", table_diff,
                                                              'if t == "":\n        return 0.0', 'if t == "":\n        return math.nan'),
    "box_summary: the quantile at n * p": ("box_summary", "odd n = 7, no outliers", box_diff,
                                          "position = (len(sorted_values) - 1) * p", "position = len(sorted_values) * p - 0.5"),
    "box_summary: whiskers at 1.0 IQR": ("box_summary", "whisker 3", box_diff,
                                         "low_fence = q1 - whisker * iqr", "low_fence = q1 - 1.0 * iqr"),
    "box_summary: a whisker value at the fence is outside": ("box_summary", "a value exactly on the fence is inside", box_diff,
                                                              "np.searchsorted(x, high_fence, side=\"right\")", "np.searchsorted(x, high_fence, side=\"left\")"),
    "box_summary: SD with n - 1": ("box_summary", "a box of two cells", box_diff,
                                   "sd = math.sqrt(squares / n)", "sd = math.sqrt(squares / max(n - 1, 1))"),
    "swarm_sample: with replacement": ("swarm_sample", "a sample of 3 of 10", None,
                                       "replace=False", "replace=True"),
    "swarm_sample: the key before the seed": ("swarm_sample", "another seed", None,
                                              'default_rng([seed, zlib.crc32(key.encode("utf-8"))])', 'default_rng([zlib.crc32(key.encode("utf-8")), seed])'),
}


def run_check(module, function, case_name):
    if function == "table_rows":
        return table_diff(module, TABLES[case_name])
    if function == "box_summary":
        return box_diff(module, BOXES[case_name]) or (None if BOXES[case_name]["options"].get("whisker") == "range"
                                                    else core_diff(module, decode(BOXES[case_name]["values"]), **box_options(BOXES[case_name])))
    return swarm_diff(module, SWARMS[case_name])


@pytest.mark.parametrize("name", list(MUTATIONS))
def test_a_mutation_of_the_function_makes_its_case_fail(name):
    function, case, _, old, new = MUTATIONS[name]
    assert run_check(ref, function, case) is None                         # the function as it is passes
    broken = run_check(mutant(old, new), function, case)
    assert broken is not None, f"{name}: the case {case!r} did not notice"


def test_a_mutation_that_changes_nothing_changes_no_case():
    """The negative control: the harness itself leaves every result as the module has it."""
    def all_diffs(module):
        return ([table_diff(module, TABLES[n]) for n in TABLES] + [box_diff(module, BOXES[n]) for n in BOXES]
                + [swarm_diff(module, SWARMS[n]) for n in SWARMS])
    assert set(all_diffs(ref)) == {None}                                   # the module as it is
    unchanged = mutant("sd = math.sqrt(squares / n)", "sd = math.sqrt(squares / n)")
    assert set(all_diffs(unchanged)) == {None}


def test_every_function_has_a_mutation_and_a_case():
    public = {f.__name__ for f in vars(ref).values() if isinstance(f, types.FunctionType) and f.__module__ == ref.__name__
              and f.__name__ in ("table_rows", "box_summary", "swarm_sample")}
    assert public == {"table_rows", "box_summary", "swarm_sample"}
    assert {function for function, *_ in MUTATIONS.values()} == public
    for function, case, *_ in MUTATIONS.values():
        assert case in {"table_rows": TABLES, "box_summary": BOXES, "swarm_sample": SWARMS}[function], (function, case)
