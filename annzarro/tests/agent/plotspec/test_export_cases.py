"""The export joined to the builder and the references (M3B-PLAN lane 12): adapters, the view's own nodes, stops, and the specifications of the cases.

The first half writes small specifications and toy adapters by hand and holds the join's own rules; the second half builds the specification of
every case of ``cases.py``, exports it with the real references and adapters, runs it on the fixture store and compares the numbers.
"""
import ast
import copy
import json

import numpy as np
import pytest

from annzarro.agent.plotspec import export
from annzarro.tests.agent.plotspec.test_export import HOSTILE, SHA, make_spec, needs_run, outside, run, write_store, tokens

TOY_MODULE = '''"""A toy reference module; it names the product annzarro in a docstring and a comment."""
import math
import numpy as np
from . import rule

# annzarro/core/toy.py is where this is computed in the product


def _twice(values):
    return np.asarray(values, dtype=float) * 2


@rule("toy.double", 1)
def double(values, offset=0.0):
    return (_twice(values) + math.floor(offset)).tolist()


def sibling(values):
    return len(values)


@rule("toy.rows", 1)
def pick(n, seed):
    return list(range(0, n, seed))
'''

TOY_ADAPTERS = '''"""Toy adapters: what the context holds, and a plain call of the function."""
import numpy as np

NEEDS = {"toy.double@1": (), "toy.ctx@1": ("x",), "toy.rows@1": (), "toy.fail@1": (), "toy.none@1": ()}


def adapt_double(function, value, step, inputs, ctx):
    return function(value, step["offset"])


def adapt_ctx(function, value, step, inputs, ctx):
    return {"aspects": ctx["aspects"], "flows": ctx["flows"], "row_input": ctx["row_input"], "sibling": ctx["refs"]["sibling"](list(value)),
            "node": ctx["node_id"], "nodes": len(ctx["spec"]["nodes"])}


def adapt_rows(function, value, step, inputs, ctx):
    return np.asarray(function(len(value), step["every"]), dtype=np.int64)


def adapt_fail(function, value, step, inputs, ctx):
    raise ZeroDivisionError("no")


def adapt_none(function, value, step, inputs, ctx):
    return None


ADAPTERS = {"toy.double@1": adapt_double, "toy.ctx@1": adapt_ctx, "toy.rows@1": adapt_rows, "toy.fail@1": adapt_fail, "toy.none@1": adapt_none}
'''

TOY_MODULES = {"double": (TOY_MODULE, ["toy.double@1"]), "pick": (TOY_MODULE, ["toy.rows@1"]), "sibling": (TOY_MODULE, ["toy.ctx@1", "toy.fail@1", "toy.none@1"])}
SPEC_HEAD = {"spec": "annzarro.plot-spec", "version": "1.0", "annzarro": "0.10.0", "document_sha256": SHA, "dataset": {"name": "d", "n_obs": 6, "n_var": 3},
             "cycles": [], "findings": [], "truncated": False}


def node(aspect, inputs, steps, source=None, status="ok"):
    made = {"panel": "p", "aspect": aspect, "status": status, "inputs": inputs, "steps": steps}
    if source:
        made["source"] = source
    return made


def toy_spec():
    """A view subset of every second row (toy.rows), a focused name, a column read at those rows, and a node that reports its context."""
    nodes = {
        "p#x": node("x", ["view#subset"], [{"rule": "toy.double@1", "offset": 1.5}], {"slot": "obs", "axis": "cells", "column": "level_value"}),
        "p#ctx": node("color", ["view#focus.gene", "p#x"], [{"rule": "toy.ctx@1"}], {"slot": "obs", "axis": "cells", "column": "level_value"}),
    }
    return dict(SPEC_HEAD, nodes=nodes, graph=[["view#subset", "p#x", "rows"], ["view#focus.gene", "p#ctx", "rows"], ["p#x", "p#ctx", "rows"]],
                order=["view#subset", "view#focus.gene", "p#x", "p#ctx"],
                view={"subset": {"rule": "toy.rows@1", "every": 2, "n": 3}, "focus": {"gene": "gene_a", "cell": None}}, rules={})


def store_for(tmp_path):
    import anndata
    import pandas as pd
    obs = pd.DataFrame({"level_value": np.arange(6.0) * 10}, index=[f"c{i}" for i in range(6)])
    path = tmp_path / "toy.h5ad"
    anndata.AnnData(X=np.arange(18, dtype="float32").reshape(6, 3), obs=obs, var=pd.DataFrame(index=["gene_a", "g2", "g3"])).write_h5ad(path)
    return path


def text_of(spec, **kw):
    return export.script(spec, TOY_MODULES, adapters={"toy": TOY_ADAPTERS}, **kw)


# --- the join's own rules, with toy adapters ----------------------------------------------------------------------------------------


@needs_run
def test_the_view_nodes_are_made_from_the_view_and_a_source_reads_only_the_rows_it_is_given(tmp_path):
    done, numbers, _ = run(text_of(toy_spec()), tmp_path, "--numbers", "x", "--strict", store=store_for(tmp_path))
    assert done.returncode == 0, done.stderr
    assert numbers["view#subset"] == [0, 2, 4]
    assert numbers["view#focus.gene"] == "gene_a"
    assert numbers["p#x"] == [2 * v + 1 for v in (0.0, 20.0, 40.0)]       # the column at rows 0, 2 and 4, doubled, plus floor(1.5)


@needs_run
def test_an_adapter_is_given_the_aspect_the_flow_and_the_row_input_of_each_input_and_the_whole_reference_module(tmp_path):
    done, numbers, _ = run(text_of(toy_spec()), tmp_path, "--numbers", "x", "--strict", store=store_for(tmp_path))
    assert done.returncode == 0, done.stderr
    # its inputs are the focus and the x node; neither holds row indices, so there is no row input and it reads every row
    assert numbers["p#ctx"] == {"aspects": ["focus.gene", "x"], "flows": ["rows", "rows"], "row_input": None, "sibling": 6, "node": "p#ctx", "nodes": 2}


@needs_run
def test_a_rule_of_an_adapter_whose_needs_are_not_among_the_inputs_makes_the_node_pseudocode():
    spec = toy_spec()
    spec["nodes"]["p#ctx"]["inputs"] = ["view#focus.gene"]
    text = text_of(spec)
    assert "# node 4: pseudocode" in text and "# pseudocode: its inputs lack what a rule needs" in text
    assert "out['p#ctx'] = None" in text


@needs_run
def test_a_step_that_fails_leaves_its_node_without_a_value_and_says_so_unless_strict(tmp_path):
    spec = toy_spec()
    spec["nodes"]["p#bad"] = node("size", [], [{"rule": "toy.fail@1"}], {"slot": "obs", "axis": "cells", "column": "level_value"})
    spec["nodes"]["p#after"] = node("size", ["p#bad"], [{"rule": "toy.none@1"}], {"slot": "obs", "axis": "cells", "column": "level_value"})
    spec["order"] += ["p#bad", "p#after"]
    store = store_for(tmp_path)
    done, numbers, _ = run(text_of(spec), tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr
    assert numbers["p#bad"] is None and numbers["p#after"] is None and numbers["p#x"] is not None
    assert 'not computed: "p#bad" (ZeroDivisionError)' in done.stderr
    strict, _, _ = run(text_of(spec), tmp_path, "--numbers", "x", "--strict", store=store)
    assert strict.returncode != 0 and "ZeroDivisionError" in strict.stderr


def test_a_node_that_is_not_ok_is_a_stated_stop_after_the_order_and_never_code():
    spec = toy_spec()
    spec["nodes"]["p#loop"] = node("rows", ["p#loop2"], [{"rule": "toy.double@1", "offset": 0}], status="cyclic")
    spec["nodes"]["p#loop2"] = node("rows", ["p#loop"], [{"rule": "toy.double@1", "offset": 0}], status="cyclic")
    spec["nodes"]["p#down"] = node("rows", ["p#loop"], [{"rule": "toy.double@1", "offset": 0}], status="blocked")
    spec["nodes"]["p#gone"] = node("rows", [], [], status="unresolved")
    text = text_of(spec)
    assert "# stopped nodes: 4" in text and "# code nodes: 4" in text
    for name, words in (("p#loop", "it lies on a loop of references"), ("p#down", "it is computed from a node that is not computed"),
                        ("p#gone", "a source of it is missing")):
        assert "# stop: " + words + "; it is not computed\nout[%s] = None" % ascii(name) in text
    assert text.count("# node 5: stop") == 2       # the header's line and the block's
    assert text.index("out['p#ctx']") < text.index("out['p#down']")
    code_part = text[text.index("FUNCTIONS = {"):]
    assert "_run('p#loop')" not in code_part and "_run('p#down')" not in code_part
    assert text == text_of(copy.deepcopy(spec))


def test_the_product_name_in_a_docstring_or_a_comment_of_a_module_is_replaced_and_in_code_it_is_refused():
    text = text_of(toy_spec())
    assert "annzarro" not in outside(text).lower()
    assert "<product>/core/toy.py" in text
    coded = TOY_MODULE.replace("return len(values)", "return len('annzarro')")
    with pytest.raises(ValueError, match="names the product in code"):
        export.script(toy_spec(), {"sibling": (coded, []), "double": (coded, ["toy.double@1"])}, adapters={"toy": TOY_ADAPTERS})


@pytest.mark.parametrize("bad, why", [
    ("from annzarro.core import binning\nNEEDS = {}\nADAPTERS = {}\n", "numpy and the standard library only"),
    ("import anndata\nNEEDS = {}\nADAPTERS = {}\n", "numpy and the standard library only"),
    ("from . import rule\nNEEDS = {}\nADAPTERS = {}\n", "numpy and the standard library only"),
    ("NEEDS = {'a@1': ()}\nADAPTERS = {}\n", "must be the same"),
    ("ADAPTERS = {}\n", "holds NEEDS and ADAPTERS"),
])
def test_an_adapter_module_that_imports_the_package_or_whose_rules_disagree_is_refused(bad, why):
    with pytest.raises(ValueError, match=why):
        export.script(toy_spec(), TOY_MODULES, adapters={"bad": bad})


def test_two_adapter_modules_that_serve_one_rule_are_refused():
    with pytest.raises(ValueError, match="Two adapters serve one rule"):
        export.script(toy_spec(), TOY_MODULES, adapters={"a": TOY_ADAPTERS, "b": TOY_ADAPTERS})


def test_a_reference_module_with_standard_library_imports_is_copied_whole_into_its_own_function():
    text = text_of(toy_spec())
    assert text.count("import math") == 1 and text.count("def _twice(values):") == 1
    ast.parse(text)


# --- --check against the numbers of lane 10 (a stub: the evaluator is not built; the numbers are what ``--numbers`` writes, node by node) ---


def stub_numbers(script_text, tmp_path, store):
    """The stand-in for lane 10's output: the export's own numbers (counts as they are, Q37), to be replaced by the evaluator's."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    done, numbers, _ = run(script_text, tmp_path, "--numbers", "x", "--strict", store=store)
    assert done.returncode == 0, done.stderr
    return numbers


def run_in(tmp_path, name, script_text, *args, store):
    (tmp_path / name).mkdir(parents=True, exist_ok=True)
    return run(script_text, tmp_path / name, *args, store=store)[0]


@needs_run
def test_check_passes_on_the_numbers_the_export_itself_wrote_and_names_a_changed_node(tmp_path):
    store = store_for(tmp_path)
    numbers = stub_numbers(text_of(toy_spec()), tmp_path / "a", store)
    ok = run_in(tmp_path, "b", text_of(toy_spec(), numbers=numbers), "--check", "--strict", store=store)
    assert ok.returncode == 0, ok.stderr
    assert "compared 4, not computed here 0, differing 0" in ok.stderr
    changed = dict(numbers, **{"p#x": [v + 1 for v in numbers["p#x"]]})
    bad = run_in(tmp_path, "c", text_of(toy_spec(), numbers=changed), "--check", "--strict", store=store)
    assert bad.returncode == 1 and 'differs: "p#x"' in bad.stderr


@needs_run
def test_check_compares_counts_as_they_are_and_a_count_off_by_one_differs(tmp_path):
    store = store_for(tmp_path)
    numbers = stub_numbers(text_of(toy_spec()), tmp_path / "a", store)
    assert numbers["view#subset"] == [0, 2, 4]
    off = dict(numbers, **{"view#subset": [0, 2, 5]})
    bad = run_in(tmp_path, "b", text_of(toy_spec(), numbers=off), "--check", "--strict", store=store)
    assert bad.returncode == 1 and 'differs: "view#subset"' in bad.stderr


def test_the_classes_follow_the_registry_words_on_the_last_rule_of_a_node():
    spec = toy_spec()
    spec["nodes"]["p#a"] = node("x", [], [{"rule": "r.int@1"}])
    spec["nodes"]["p#b"] = node("x", [], [{"rule": "r.f32@1"}])
    spec["nodes"]["p#c"] = node("x", [], [{"rule": "r.f32@1"}, {"rule": "r.approx@1"}])
    spec["nodes"]["p#d"] = node("x", [], [{"rule": "r.f64@1"}])
    spec["nodes"]["p#e"] = node("x", [], [])
    spec["rules"] = {"r.int@1": {"outputs": {"n": {"kind": "cells:int64"}}}, "r.f32@1": {"outputs": {"v": {"kind": "float32"}}},
                     "r.approx@1": {"outputs": {"v": {"kind": "cells:float32", "approx": True}}}, "r.f64@1": {"outputs": {"v": {"kind": "float64"}}}}
    assert export.classes_for(spec) == {"p#a": "exact", "p#b": "float32", "p#c": "tolerance"}


# --- the cases of design-0100-plot-spec.md section 7, through the builder, the references and the adapters -----------------------------------

import re  # noqa: E402

from annzarro.agent.plotspec import adapters  # noqa: E402
from annzarro.agent.plotspec.build import build  # noqa: E402
from annzarro.core import get_reader  # noqa: E402
from annzarro.core import gene_score as gs  # noqa: E402
from annzarro.core import subset as product_subset  # noqa: E402
from annzarro.tests.agent.plotspec import cases as case_module  # noqa: E402
from annzarro.tests.agent.plotspec import store as st  # noqa: E402
from annzarro.tests.agent.plotspec.test_reference_groups import run_grid, run_groups  # noqa: E402
from annzarro.tests.agent.plotspec.test_spec_reads_every_key import corpus  # noqa: E402

NO_LIMIT = 10 ** 8
CASE_NAMES = [c["name"] for c in case_module.CASES]
#: The cases whose script is over the tool's 128 KiB: the tool reports ``truncated`` for these (none now: a script holds the adapters its rules reach).
OVER_THE_LIMIT = set()
#: The nodes that are code and have no value in a run, by case: what the references cannot start from (moments, the levels a grouping lists)
#: and what the document leaves unset (no gene in focus; a categorical colour has no range). Each is a gap, not an answer.
NO_VALUE = {
    "embedding_gene": ["view#focus.gene"],
    "embedding_masked": ["cell-plot-c#colorScale"],
    "bar_split": ["cell-count-e#counts"],
    "dots_signature": ["cell-grouping-g#factor:0", "cell-grouping-g#groups", "cell-gene-a#axis", "cell-gene-b#axis"],
}


def spec_of(name):
    case = next(c for c in case_module.CASES if c["name"] == name)
    return build(case["document"], dataset={"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR})


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("export_store") / "plot.zarr"))


#: Cases that hold a node the product refuses or the export does not compute, with the reason each such node is stopped with (the run is not strict).
STOPS_OF_CASE = {"bar_split": {"TooManyLevels"}, "dots_signature": {"NarrowedByLevels"}}


@pytest.fixture(scope="module")
def runs(tmp_path_factory, store_path):
    """``runs(name)`` is ``(specification, script text, numbers)`` of a case, run once on the fixture store."""
    cache = {}

    def get(name):
        if name not in cache:
            spec = spec_of(name)
            text = adapters.full_script(spec, limit=NO_LIMIT)
            folder = tmp_path_factory.mktemp("run_" + name)
            stops = STOPS_OF_CASE.get(name)
            done, numbers, _ = run(text, folder, "--numbers", "x", *(() if stops else ("--strict",)), store=store_path)
            assert done.returncode == 0, done.stderr[-2000:]
            if stops:      # the case holds what the product refuses: that node is a named stop, and no other node is
                named = {line.rsplit("(", 1)[1].rstrip(")") for line in done.stderr.splitlines() if line.startswith("not computed: ")}
                named = {n[len("after "):] if n.startswith("after ") else n for n in named}      # a node downstream of a stop says "after <the stop>" (it was "no value")
                assert stops <= named <= stops | {"no value", "rows not computed"}, named
            cache[name] = (spec, text, numbers)
        return cache[name]
    return get


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@needs_run
@pytest.mark.parametrize("name", CASE_NAMES)
def test_every_case_exports_a_script_that_compiles_and_the_size_limit_is_the_tools(name):
    spec = spec_of(name)
    text = adapters.full_script(spec, limit=NO_LIMIT)
    compile(text, name, "exec")
    if name in OVER_THE_LIMIT:
        assert len(text.encode("utf-8")) > export.MAX_SCRIPT_BYTES
        with pytest.raises(export.ExportTooLarge):
            adapters.full_script(spec)
    else:
        assert len(text.encode("utf-8")) <= export.MAX_SCRIPT_BYTES
        assert adapters.full_script(spec) == text


def test_a_script_over_a_lowered_limit_is_refused_and_no_text_is_made():
    spec = spec_of("embedding_gene")
    text = adapters.full_script(spec)
    with pytest.raises(export.ExportTooLarge):
        adapters.full_script(spec, limit=len(text.encode("utf-8")) - 1)
    assert adapters.full_script(spec, limit=len(text.encode("utf-8"))) == text


@needs_run
@pytest.mark.parametrize("name", CASE_NAMES)
def test_a_script_with_only_the_adapters_its_rules_reach_computes_the_numbers_of_the_whole_one(name, runs, store_path, tmp_path, monkeypatch):
    spec, text, numbers = runs(name)
    monkeypatch.setattr(export, "_CUT_ADAPTERS", False)
    whole = adapters.full_script(spec, limit=NO_LIMIT)
    monkeypatch.undo()
    assert len(text) < len(whole), "the cut script is shorter"
    stops = STOPS_OF_CASE.get(name)
    done, whole_numbers, _ = run(whole, tmp_path, "--numbers", "x", *(() if stops else ("--strict",)), store=store_path)
    assert done.returncode == 0, done.stderr[-2000:]
    assert json.dumps(numbers, sort_keys=True) == json.dumps(whole_numbers, sort_keys=True)


@needs_run
@pytest.mark.parametrize("name", CASE_NAMES)
def test_every_case_runs_and_a_node_without_a_value_is_a_named_gap_or_not_code(name, runs):
    spec, text, numbers = runs(name)
    assert set(numbers) == set(spec["order"]) | {n for n, v in spec["nodes"].items() if v["status"] != "ok"}
    code = [n for n in numbers if "out[%s] = _run(" % ascii(n) in text]
    drawn_by_nothing = {n for n in code if n in spec["nodes"] and spec["nodes"][n]["aspect"].split(":")[0] == "draw" and not spec["nodes"][n].get("steps")}
    without = sorted(n for n in code if numbers[n] is None and n not in drawn_by_nothing)
    assert without == sorted(NO_VALUE.get(name, [])), "a code node that computes nothing is a gap and is named here"
    for node_id, node in spec["nodes"].items():
        if node["status"] != "ok":
            assert numbers[node_id] is None and "# stop: " in text


@needs_run
def test_a_blocked_or_cyclic_node_is_a_stated_stop_and_never_code(runs):
    spec, text, numbers = runs("d1_filtered")
    stopped = sorted(n for n, v in spec["nodes"].items() if v["status"] != "ok")
    assert stopped and {spec["nodes"][n]["status"] for n in stopped} <= {"cyclic", "blocked", "unresolved"}
    assert "# stopped nodes: %d" % len(stopped) in text
    for node_id in stopped:
        assert "out[%s] = None" % ascii(node_id) in text and "_run(%s)" % ascii(node_id) not in text
    assert text.count("# stop: ") == len(stopped)


# test 1, for server math: the exported script's numbers are the product's


@needs_run
def test_the_subset_rows_are_the_products(runs):
    spec, text, numbers = runs("embedding_gene")
    rows, _ = product_subset.select_indices(st.N_OBS, product_subset.parse_spec({"n": st.SUBSET_N, "seed": st.SUBSET_SEED}), lambda name: [])
    assert numbers["view#subset"] == rows.tolist() and len(rows) == st.SUBSET_N


@needs_run
@pytest.mark.parametrize("name, panels", [("histogram_numeric", "abcd"), ("equal_count_and_log", "ab")])
def test_the_counts_of_a_binned_axis_are_the_products_with_the_missing_cells_in_their_level(name, panels, runs, store_path):
    spec, text, numbers = runs(name)
    case = next(c for c in case_module.CASES if c["name"] == name)
    for panel in panels:
        config = case["document"]["view"]["layout"]["panelConfigs"]["cell-count-" + panel]
        product = run_grid(store_path, "1d", [config["x"]])
        mine = numbers["cell-count-%s#counts" % panel]
        assert mine["counts"] == product.counts.tolist(), (name, panel)
        assert mine["cells_counted"] == product.n_counted and mine["cells_shown"] == product.n_shown


@needs_run
def test_the_groups_of_a_binned_and_a_categorical_factor_are_the_products_sizes(runs, store_path):
    spec, text, numbers = runs("grouping_mixed")
    case = next(c for c in case_module.CASES if c["name"] == "grouping_mixed")
    config = case["document"]["view"]["layout"]["panelConfigs"]["cell-grouping-a"]
    product = run_groups(store_path, config["partitionings"], None, config.get("small"))
    mine = numbers["cell-grouping-a#groups"]
    assert mine["sizes"] == [g["n"] for g in product.groups] and mine["cells_grouped"] == int(product.n_grouped)


@needs_run
def test_the_scores_of_the_signature_panels_are_the_products(runs, store_path):
    spec, text, numbers = runs("signature_score")
    case = next(c for c in case_module.CASES if c["name"] == "signature_score")
    reader = get_reader(store_path)
    checked = 0
    for panel_id, config in case["document"]["view"]["layout"]["panelConfigs"].items():
        recipe = {k: v for k, v in config.items() if k in ("genes", "down", "method", "clip", "down_weight", "seed", "bins", "controls", "detect_above")}
        plan = gs.plan(reader, store_path, gs.parse_recipe(recipe))
        result = [payload for kind, payload in gs.compute(plan, None) if kind == "result"][-1]
        mine = np.asarray(numbers["%s#score" % panel_id], dtype=np.float64)
        theirs = np.asarray(result.values, dtype=np.float64)
        assert mine.shape == theirs.shape
        assert np.array_equal(np.isnan(mine), np.isnan(theirs)), panel_id
        assert np.allclose(mine, theirs, rtol=1e-6, atol=1e-6, equal_nan=True), panel_id
        checked += 1
    assert checked == 4


@needs_run
def test_a_plot_coloured_by_a_gene_reads_the_embedding_and_the_gene_at_the_subset_rows(runs, data):
    spec, text, numbers = runs("embedding_gene")
    rows = np.asarray(numbers["view#subset"])
    assert np.array_equal(np.asarray(numbers["cell-plot-a#x"]), np.asarray(data.obsm["X_umap"])[rows, 0])
    gene = np.asarray(data.x[:, st.GENES.index(case_module.UP[0])], dtype=np.float64)[rows]
    floor = 0.5
    want = np.log10(np.where(gene > floor, gene, floor))
    assert np.allclose(np.asarray(numbers["cell-plot-a#color"], dtype=np.float64), want, atol=1e-6)
    assert len(numbers["cell-plot-a#mask"]["mask"]) == st.SUBSET_N


@needs_run
def test_a_plot_masked_by_a_table_filter_draws_only_the_table_rows_and_is_coloured_by_its_grouping(runs):
    spec, text, numbers = runs("embedding_masked")
    rows = numbers["cell-plot-c#rows"]
    assert 0 < len(rows) < st.N_OBS
    assert len(numbers["cell-plot-c#x"]) == st.N_OBS, "the coordinates are read at the subset's rows"
    assert len(rows) == len(numbers["cell-plot-c#color"]["codes"]) == len(numbers["cell-plot-c#mask"]["mask"]), "the mask and the colour are on the table's rows"


# one-source check 8, its export half: the specification of every fixture view round-trips through the script, and the script is the same bytes


def literal_of(text, name):
    line = next(line for line in text.split("\n") if line.startswith(name + " = json.loads("))
    return json.loads(ast.literal_eval(line[len(name + " = json.loads("):-1]))


def test_the_specification_of_every_case_and_every_view_of_the_corpus_round_trips_through_its_script_and_the_script_is_stable():
    documents = [(c["name"], c["document"]) for c in case_module.CASES] + corpus()
    assert len(documents) >= 200
    for index, (name, document) in enumerate(documents):
        spec = build(document, dataset={"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR})
        text = adapters.full_script(spec, limit=NO_LIMIT)
        compile(text, name, "exec")
        assert literal_of(text, "SPEC") == json.loads(json.dumps(spec)), name
        if index < len(case_module.CASES) or index % 10 == 0:               # the cases and every tenth document (a script takes about half a second)
            assert text == adapters.full_script(spec, limit=NO_LIMIT) == adapters.full_script(export_reordered(spec), limit=NO_LIMIT), name


def export_reordered(spec):
    """The specification with the keys of every object in reverse order."""
    def flip(value):
        if isinstance(value, dict):
            return {k: flip(value[k]) for k in reversed(list(value))}
        return [flip(v) for v in value] if isinstance(value, list) else value
    return flip(spec)


# --check, against a stub of the numbers lane (lane 10 is not built: its evaluator's numbers are replaced by the export's own)


@needs_run
def test_check_passes_on_a_cases_own_numbers_by_the_registrys_classes_and_names_a_count_that_is_one_off(tmp_path, runs, store_path):
    spec, text, numbers = runs("histogram_numeric")
    classes = export.classes_for(spec)
    assert set(classes.values()) <= {"exact", "float", "float32", "tolerance"}
    checked = adapters.full_script(spec, numbers=numbers, classes=classes, limit=NO_LIMIT)
    ok = run_in(tmp_path, "ok", checked, "--check", "--strict", store=store_path)
    assert ok.returncode == 0 and re.search(r"compared \d+, not computed here \d+, differing 0", ok.stderr), ok.stderr[-500:]
    off = json.loads(json.dumps(numbers))
    off["cell-count-a#counts"]["counts"][0] += 1                         # counts as they are (Q37): one cell off differs
    bad = run_in(tmp_path, "bad", adapters.full_script(spec, numbers=off, classes=classes, limit=NO_LIMIT), "--check", "--strict", store=store_path)
    assert bad.returncode == 1 and 'differs: "cell-count-a#counts"' in bad.stderr


# what the script is made of


@needs_run
def test_the_script_of_a_case_has_the_six_top_level_imports_and_only_standard_ones_below_and_never_the_product_name(runs):
    spec, text, numbers = runs("embedding_masked")
    top = set()
    for node in ast.parse(text).body:
        if isinstance(node, ast.Import):
            top |= {alias.name.split(".")[0] for alias in node.names}
    assert top == {"json", "sys", "argparse", "numpy", "anndata"}
    nested = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            nested |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            nested.add((node.module or "<relative>").split(".")[0])
    assert nested <= top | {"matplotlib", "math", "re", "zlib", "hashlib", "decimal", "itertools", "functools"}, nested
    assert "annzarro" not in "\n".join(line for line in text.split("\n") if not line.startswith(("SPEC = ", "VIRTUAL = ", "# annzarro "))).lower()


def test_only_the_functions_a_node_uses_are_copied_and_the_copy_keeps_what_they_reach():
    text = adapters.full_script(spec_of("embedding_gene"), limit=NO_LIMIT)
    assert "def log_color_values(" in text and "def subset_rows(" in text and "def _balanced_quota(" in text
    assert "def box_summary(" not in text and "def gene_score(" not in text and "def count_range(" not in text


def test_every_rule_with_a_reference_function_has_an_adapter_and_the_adapters_name_no_other_rule():
    from annzarro.agent.plotspec import reference
    for info in __import__("pkgutil").iter_modules(reference.__path__):
        __import__(f"{reference.__name__}.{info.name}")
    marked = {f"{rule_id}@{version}" for rule_id, (version, _) in reference.REFERENCES.items()} - set(adapters.NO_STEP)      # no step names a NO_STEP rule
    adapted = {rule_id for text in adapters.adapter_modules().values() for rule_id in ast.literal_eval(
        next(n.value for n in ast.parse(text).body if isinstance(n, ast.Assign) and n.targets[0].id == "NEEDS"))}
    assert marked == adapted, (sorted(marked - adapted), sorted(adapted - marked))


def test_an_adapter_module_runs_alone_with_numpy_and_nothing_else_of_the_package():
    for name, text in adapters.adapter_modules().items():
        namespace = {"__name__": "alone"}
        exec(compile(text, name, "exec"), namespace)
        assert set(namespace["NEEDS"]) == set(namespace["ADAPTERS"]), name
