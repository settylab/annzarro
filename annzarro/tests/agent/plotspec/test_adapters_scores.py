"""The adapters of a Gene Signature's rules (``annzarro/agent/plotspec/adapters/scores.py``) equal the reference functions called directly."""
import inspect

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import reference
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import adapter_util as au
from annzarro.tests.agent.plotspec.cases import CASES

FAMILY = "scores"
REF = au.ref_module("scores")
MODULE = au.load(FAMILY)
RULES = ["signature.genes@1"] + [f"score.{m}@1" for m in REF.METHODS]
#: a rule of the family with a reference function that has no adapter, with the reason (none today)
NOT_ADAPTED = {}
#: a step param the registry names for a rule and the adapter does not read, with the reason
NOT_READ = {"input": "the layer is chosen by whoever passes the matrix as the node's value; the adapter cannot read another one"}
N_CELLS, N_GENES = 120, 80
NAMES = [f"gene_{i:02d}" for i in range(1, N_GENES + 1)]
UP = NAMES[:6] + ["gene_not_there"]
DOWN = NAMES[6:10]
ROWS = np.arange(0, N_CELLS, 3, dtype=np.int64)
GENES_NODE, SCORE_NODE, ROWS_NODE = "p#genes", "p#score", "view#subset"


def matrix():
    rng = np.random.default_rng(5)
    rate = rng.uniform(0.1, 0.9, N_GENES)
    return (rng.gamma(2.0, 1.0, (N_CELLS, N_GENES)) * (rng.random((N_CELLS, N_GENES)) < rate)).astype(np.float32)


X = matrix()
#: every non-default setting of the params of each rule, as the step names them
SETTINGS = {
    "score.zscore_mean@1": {"input": "other", "clip": 0.5, "down_weight": "side"},
    "score.mean@1": {"input": "other", "down_weight": "side"},
    "score.sum@1": {"input": "other"},
    "score.control_adjusted@1": {"input": "other", "bins": 5, "controls": 3, "seed": 3},
    "score.fraction_of_genes@1": {"input": "other", "detect_above": 1.5},
    "score.fraction_of_total@1": {"input": "other"},
}
NO_DOWN = {"score.sum@1", "score.fraction_of_genes@1", "score.fraction_of_total@1"}


def spec_for(up, down):
    return {"nodes": {GENES_NODE: {"steps": [{"rule": "signature.genes@1", "genes": up, "down": down}]}}}


def run_score(module, rule, step_params, up=UP, down=DOWN, rows=None, matrix_value=X, genes=True, with_rows=False, settings=None):
    """What the script does for the score node: its value the matrix, its inputs the genes (and the rows) of the signature."""
    resolved = REF.resolve_genes(NAMES, up, down)
    inputs, aspects, names = [resolved if genes else None], ["genes"], [GENES_NODE]
    if with_rows:
        inputs.append(rows)
        aspects.append("subset")
        names.append(ROWS_NODE)
    step = {"rule": rule, **step_params}
    node = {"inputs": names, "steps": [step], **({"settings": settings} if settings else {})}
    ctx = au.make_ctx(REF, node=node, aspects=aspects, flows=[None] * len(inputs), row_input=1 if with_rows else None, spec=spec_for(up, down))
    return module.ADAPTERS[rule](ctx["refs"]["gene_score"], matrix_value, step, inputs, ctx)


def expected(rule, step_params, up=UP, down=DOWN, rows=None):
    """The reference called directly: the columns resolved, ``gene_score`` with the params the step names."""
    found, _, _ = REF.resolve_genes(NAMES, up, down)
    up_cols = [found[n] for n in up if n in found]
    down_cols = [found[n] for n in down if n in found]
    options = {k: v for k, v in step_params.items() if k in ("clip", "down_weight", "bins", "controls", "seed", "detect_above")}
    return REF.gene_score(X, up_cols, down_cols, rule.split("@")[0].split(".")[1], rows=rows, **options)


def sides_for(rule):
    return (UP, []) if rule in NO_DOWN else (UP, DOWN)


def checks(module):
    """The equalities the adapters have to keep, as a list of booleans (the mutation tests turn one of them false)."""
    out = []
    found, _, _ = REF.resolve_genes(NAMES, UP, DOWN)
    out.append(au.same(module.ADAPTERS["signature.genes@1"](REF.resolve_genes, np.array(NAMES), {"rule": "signature.genes@1", "genes": UP, "down": DOWN}, [], au.make_ctx(REF)),
                       REF.resolve_genes(NAMES, UP, DOWN)))
    for rule in RULES[1:]:
        up, down = sides_for(rule)
        for params in ({}, SETTINGS[rule]):
            got = run_score(module, rule, params, up, down, rows=ROWS, with_rows=True)
            out.append(au.same(got, expected(rule, params, up, down, rows=ROWS)))
    return out


def test_the_signature_names_resolve_as_the_reference_resolves_them():
    step = {"rule": "signature.genes@1", "genes": UP, "down": DOWN}
    got = au.call(FAMILY, "signature.genes@1", "resolve_genes", REF, np.array(NAMES), step)
    assert au.same(got, REF.resolve_genes(NAMES, UP, DOWN))
    assert got[1] == ["gene_not_there"]
    both = {"rule": "signature.genes@1", "genes": [NAMES[0], NAMES[1]], "down": [NAMES[1], NAMES[2]]}
    assert au.same(au.call(FAMILY, "signature.genes@1", "resolve_genes", REF, np.array(NAMES), both), REF.resolve_genes(NAMES, both["genes"], both["down"]))
    twice = np.array(NAMES + [NAMES[0]])
    assert au.same(au.call(FAMILY, "signature.genes@1", "resolve_genes", REF, twice, step), REF.resolve_genes(list(twice), UP, DOWN))
    assert au.call(FAMILY, "signature.genes@1", "resolve_genes", REF, twice, step)[2] == [NAMES[0]]


def test_a_signature_step_that_sets_nothing_resolves_no_name():
    step = {"rule": "signature.genes@1", "genes": None, "down": None}
    assert au.same(au.call(FAMILY, "signature.genes@1", "resolve_genes", REF, np.array(NAMES), step), REF.resolve_genes(NAMES, [], []))


def test_a_signature_without_the_variable_names_gives_none():
    assert au.call(FAMILY, "signature.genes@1", "resolve_genes", REF, None, {"rule": "signature.genes@1", "genes": UP, "down": DOWN}) is None


@pytest.mark.parametrize("rule", RULES[1:])
def test_the_score_equals_the_reference_with_every_param_set(rule):
    up, down = sides_for(rule)
    params = SETTINGS[rule]
    got = run_score(MODULE, rule, params, up, down)
    assert au.same(got, expected(rule, params, up, down))
    default = expected(rule, {}, up, down)
    if len(params) > 1:
        assert not au.same(got, default), "the settings must change the score, or the test cannot see a param dropped"


@pytest.mark.parametrize("rule", RULES[1:])
def test_a_score_step_that_sets_nothing_equals_the_reference_defaults(rule):
    up, down = sides_for(rule)
    nothing = {k: None for k in SETTINGS[rule] if k != "clip"}        # a clip of None is the page's "not clipped" (test_a_clip_of_none_is_not_clipped...), no default
    got = run_score(MODULE, rule, nothing, up, down)
    assert au.same(got, expected(rule, {}, up, down))
    assert got is not None and au.same(got, run_score(MODULE, rule, {}, up, down))


@pytest.mark.parametrize("rule", RULES[1:])
def test_the_score_of_the_cells_shown_equals_the_reference_with_those_rows(rule):
    up, down = sides_for(rule)
    got = run_score(MODULE, rule, {}, up, down, rows=ROWS, with_rows=True)
    assert got.shape == (len(ROWS),)
    assert au.same(got, expected(rule, {}, up, down, rows=ROWS))
    assert not au.same(got, run_score(MODULE, rule, {}, up, down))


def test_the_down_genes_are_subtracted_with_the_weight_the_step_names():
    by_gene = run_score(MODULE, "score.mean@1", {"down_weight": "gene"})
    by_side = run_score(MODULE, "score.mean@1", {"down_weight": "side"})
    assert not au.same(by_gene, by_side)
    assert au.same(by_side, expected("score.mean@1", {"down_weight": "side"}))


@pytest.mark.parametrize("rule", RULES[1:])
def test_a_score_without_its_matrix_or_its_genes_or_its_rows_gives_none(rule):
    assert run_score(MODULE, rule, {}, matrix_value=None) is None
    assert run_score(MODULE, rule, {}, matrix_value=X[:, 0]) is None
    assert run_score(MODULE, rule, {}, genes=False) is None
    assert run_score(MODULE, rule, {}, rows=None, with_rows=True) is None
    step = {"rule": rule}
    ctx = au.make_ctx(REF, node={"inputs": []}, aspects=[], flows=[], spec={})
    assert MODULE.ADAPTERS[rule](ctx["refs"]["gene_score"], X, step, [], ctx) is None
    ctx = au.make_ctx(REF, node={"inputs": ["gone#genes"]}, aspects=["genes"], flows=[None], spec={"nodes": {}})
    assert MODULE.ADAPTERS[rule](ctx["refs"]["gene_score"], X, step, [REF.resolve_genes(NAMES, UP, [])], ctx) is None


def test_a_signature_with_no_gene_found_scores_none_as_the_reference_does():
    assert run_score(MODULE, "score.mean@1", {}, up=["gene_not_there"], down=[]) is None


def test_the_results_can_be_written_by_the_script():
    assert au.encodable(au.call(FAMILY, "signature.genes@1", "resolve_genes", REF, np.array(NAMES), {"rule": "signature.genes@1", "genes": UP, "down": DOWN}))
    for rule in RULES[1:]:
        up, down = sides_for(rule)
        got = run_score(MODULE, rule, SETTINGS[rule], up, down)
        assert au.encodable(got) and au.encodable(run_score(MODULE, rule, {}, up, down, rows=ROWS, with_rows=True))


def test_needs_and_adapters_name_the_same_rules_and_every_reference_rule_is_adapted():
    assert set(MODULE.NEEDS) == set(MODULE.ADAPTERS)
    for rule in MODULE.NEEDS:
        assert all(isinstance(a, str) for a in MODULE.NEEDS[rule])
    family = {f"{rid}@{version}" for rid, (version, function) in reference.REFERENCES.items() if function.__module__ == REF.__name__}
    assert family == set(RULES)
    assert family - set(MODULE.ADAPTERS) == set(NOT_ADAPTED)
    for rule in RULES[1:]:
        assert MODULE.NEEDS[rule] == ("genes", "@matrix")         # the genes input, and the dataset's matrix as the node's start
    assert MODULE.NEEDS["signature.genes@1"] == ("@var_names",)


def test_every_step_param_the_registry_names_is_read_by_the_adapter_or_listed_with_a_reason():
    text = inspect.getsource(MODULE)
    for rule in RULES:
        base = rule.split("@")[0]
        for param in facts.rules()[base]["params"]:
            assert f'"{param}"' in text or param in NOT_READ, (rule, param)
    assert all(NOT_READ.values())


def test_the_adapter_module_is_plain_python():
    text = inspect.getsource(MODULE)
    assert "annzarro" not in text.lower()
    imports = [line for line in text.splitlines() if line.startswith(("import ", "from "))]
    assert all(line.split()[1].split(".")[0] in ("numpy", "re", "math") for line in imports)
    assert text.lstrip().startswith('"""')


def test_every_signature_and_score_step_of_the_cases_is_accepted():
    seen = set()
    for case in CASES:
        spec = build(case["document"])
        for node_id, node in spec["nodes"].items():
            for step in node.get("steps") or []:
                rule = step.get("rule")
                if rule not in RULES:
                    continue
                seen.add(rule)
                if rule == "signature.genes@1":
                    got = MODULE.ADAPTERS[rule](REF.resolve_genes, np.array(NAMES), step, [], au.make_ctx(REF, node=node))
                    assert au.same(got, REF.resolve_genes(NAMES, step["genes"], step["down"]))
                else:
                    (genes_id,) = [i for i in node["inputs"] if spec["nodes"].get(i, {}).get("aspect") == "genes"]     # the subset is its other input
                    genes_step = spec["nodes"][genes_id]["steps"][0]
                    resolved = REF.resolve_genes(NAMES, genes_step["genes"], genes_step["down"])
                    ctx = au.make_ctx(REF, node=node, aspects=["genes"], flows=[None], spec=spec)
                    got = MODULE.ADAPTERS[rule](ctx["refs"]["gene_score"], X, step, [resolved], ctx)
                    assert got is None or got.shape == (N_CELLS,)
    assert {"signature.genes@1", "score.zscore_mean@1", "score.control_adjusted@1"} <= seen


# --- the recipe is read as the page reads it (lane 12 round 2, finding 1) ---------------------------------------------------------------------

X_OUT = X.copy()
X_OUT[7, 0] = 400.0                                  # one cell far out on gene_01 (an up gene): its z-score there is above 10, the default clip
#: (rule, param, a stored value, the value the page's normaliser gives it): the page's cleanClip, cleanThreshold, seed, cleanWhole and cleanDownWeight
CLEANED = (
    [("score.zscore_mean@1", "clip", v, 10.0) for v in (0, -2, -0.5, "abc", float("nan"), float("inf"), float("-inf"), True, [1], {})]
    + [("score.fraction_of_genes@1", "detect_above", v, 0.0) for v in (-1, -0.25, "x", float("nan"), float("-inf"), None, False)]
    + [("score.control_adjusted@1", "seed", v, 0) for v in (3.5, -1, "a", True, None, float("nan"), [3])]
    + [("score.control_adjusted@1", "bins", v, 25) for v in (500, 1, 2.5, "x", True, None, float("nan"))]
    + [("score.control_adjusted@1", "controls", v, 50) for v in (0, 1001, 2.5, "x", True, None)]
    + [("score.mean@1", "down_weight", v, "gene") for v in ("weird", "", None, 3, ["side"])]
)
#: stored values the page keeps (a whole number as 3.0 is one)
KEPT = (("score.zscore_mean@1", "clip", 1.5, 1.5), ("score.zscore_mean@1", "clip", 3, 3.0), ("score.fraction_of_genes@1", "detect_above", 0, 0.0),
        ("score.fraction_of_genes@1", "detect_above", 1.5, 1.5), ("score.control_adjusted@1", "seed", 3.0, 3), ("score.control_adjusted@1", "seed", 0, 0),
        ("score.control_adjusted@1", "bins", 5.0, 5), ("score.control_adjusted@1", "bins", 2, 2), ("score.control_adjusted@1", "controls", 3, 3),
        ("score.control_adjusted@1", "controls", 1000, 1000), ("score.mean@1", "down_weight", "side", "side"))
#: a recipe whose other params change the score, so a param changed by the cleaning shows
BASE = {"score.control_adjusted@1": {"bins": 5, "controls": 3, "seed": 3}, "score.zscore_mean@1": {}, "score.fraction_of_genes@1": {"detect_above": 1.5},
        "score.mean@1": {}}


def scored_with(module, rule, param, stored, matrix_value=X):
    up, down = sides_for(rule)
    return run_score(module, rule, {**BASE[rule], param: stored}, up, down, matrix_value=matrix_value)


def expected_on(matrix_value, rule, **options):
    up, down = sides_for(rule)
    found, _, _ = REF.resolve_genes(NAMES, up, down)
    return REF.gene_score(matrix_value, [found[n] for n in up if n in found], [found[n] for n in down if n in found], rule.split("@")[0].split(".")[1], **options)


@pytest.mark.parametrize("rule,param,stored,page", CLEANED, ids=lambda v: repr(v)[:24])
def test_a_stored_value_the_page_cleans_is_passed_as_the_page_cleans_it(rule, param, stored, page):
    got = scored_with(MODULE, rule, param, stored)
    assert au.same(got, expected_on(X, rule, **{**BASE[rule], param: page}))


@pytest.mark.parametrize("rule,param,stored,page", CLEANED[:1] + CLEANED[10:11] + CLEANED[17:18] + CLEANED[24:25] + CLEANED[31:32] + CLEANED[37:38],
                         ids=lambda v: repr(v)[:24])
def test_the_value_the_page_cleans_would_have_changed_the_score_if_passed_as_it_is(rule, param, stored, page):
    """The cleaned cases are not vacuous: the stored value as it is gives another score (or the reference refuses it)."""
    raw = {**BASE[rule], param: stored}
    cleaned = expected_on(X, rule, **{**BASE[rule], param: page})
    try:
        as_stored = expected_on(X, rule, **raw)
    except (ValueError, TypeError, OverflowError):
        return
    assert not au.same(as_stored, cleaned), (rule, param, stored)


@pytest.mark.parametrize("rule,param,stored,page", KEPT)
def test_a_stored_value_the_page_keeps_is_passed_as_it_is(rule, param, stored, page):
    assert au.same(scored_with(MODULE, rule, param, stored), expected_on(X, rule, **{**BASE[rule], param: page}))


def test_a_clip_of_none_is_not_clipped_and_differs_from_the_default_clip_of_10():
    none = scored_with(MODULE, "score.zscore_mean@1", "clip", None, matrix_value=X_OUT)
    assert au.same(none, expected_on(X_OUT, "score.zscore_mean@1", clip=None))
    default = expected_on(X_OUT, "score.zscore_mean@1")
    assert not au.same(none, default)
    assert float(none[7]) > float(default[7])                       # the outlier is above the clip of 10: unclipped it counts more
    assert au.same(scored_with(MODULE, "score.zscore_mean@1", "clip", 10, matrix_value=X_OUT), default)


def test_a_param_the_step_does_not_hold_is_the_functions_default():
    up, down = sides_for("score.zscore_mean@1")
    assert au.same(run_score(MODULE, "score.zscore_mean@1", {}, up, down, matrix_value=X_OUT), expected_on(X_OUT, "score.zscore_mean@1"))


def page_checks(module):
    """The equalities of the page's cleaning, as booleans (the mutation test turns one false)."""
    out = []
    for rule, param, stored, page in (CLEANED[0], CLEANED[1], CLEANED[10], CLEANED[17], CLEANED[18], CLEANED[24], CLEANED[31], CLEANED[37], *KEPT[:1], *KEPT[4:5], *KEPT[6:7]):
        try:
            out.append(au.same(scored_with(module, rule, param, stored), expected_on(X, rule, **{**BASE[rule], param: page})))
        except (ValueError, TypeError, OverflowError):
            out.append(False)
    out.append(au.same(scored_with(module, "score.zscore_mean@1", "clip", None, matrix_value=X_OUT), expected_on(X_OUT, "score.zscore_mean@1", clip=None)))
    return out


def test_the_page_cleaning_holds_for_the_adapter_and_fails_for_each_mutation_of_it():
    assert all(page_checks(MODULE))
    for old, new in (
        ('"clip": lambda v: None if v is None else _clean(v, 10.0, 0, above=True),', '"clip": lambda v: 10.0 if v is None else _clean(v, 10.0, 0, above=True),'),
        ('"clip": lambda v: None if v is None else _clean(v, 10.0, 0, above=True),', '"clip": lambda v: v,'),
        ('_clean(v, 10.0, 0, above=True)', '_clean(v, 10.0, 0)'),
        ('"detect_above": lambda v: _clean(v, 0.0, 0),', '"detect_above": lambda v: v,'),
        ('"seed": lambda v: _clean(v, 0, 0, whole=True),', '"seed": lambda v: v,'),
        ('"seed": lambda v: _clean(v, 0, 0, whole=True),', '"seed": lambda v: _clean(v, 0, -1, whole=True),'),
        ('"bins": lambda v: _clean(v, 25, 2, 200, True),', '"bins": lambda v: v,'),
        ('"controls": lambda v: _clean(v, 50, 1, 1000, True),', '"controls": lambda v: _clean(v, 50, 0, 1000, True),'),
        ('"down_weight": lambda v: v if v in ("gene", "side") else "gene",', '"down_weight": lambda v: v,'),
        ('options = {k: _CLEAN[k](step[k]) for k in _PARAMS if k in step}', 'options = {k: step[k] for k in _PARAMS if step.get(k) is not None}'),
    ):
        mutant = mutated(old, new)
        try:
            caught_it = not all(page_checks(mutant))
        except (ValueError, TypeError, KeyError, IndexError, OverflowError):
            caught_it = True
        assert caught_it, (old, new)


# --- a seed the page sends as the double it parsed: a stop (lane 12, B8) ----------------------------------------------------------------------------

CONTROL = "score.control_adjusted@1"


def seed_stop(module, seed):
    try:
        run_score(module, CONTROL, {**BASE[CONTROL], "seed": seed}, *sides_for(CONTROL))
    except Exception as error:
        return type(error).__name__
    return None


@pytest.mark.parametrize("seed", [2 ** 53 + 1, 2 ** 63 - 1, 2 ** 64, float(2 ** 60), 1e300])
def test_a_seed_above_the_doubles_whole_numbers_is_a_stop(seed):
    assert seed_stop(MODULE, seed) == "SeedBeyondDouble"


@pytest.mark.parametrize("seed", [2 ** 53, 3, 0, 3.0, -2 ** 60, float("inf"), float("nan"), True, "9" * 20, None])
def test_a_seed_the_page_keeps_or_cleans_is_no_stop(seed):
    assert seed_stop(MODULE, seed) is None


def test_a_mutation_of_the_seed_stop_is_caught():
    for old, new in (('2 ** 53 < seed < float("inf")', "False"), ('2 ** 53 < seed < float("inf")', '2 ** 54 < seed < float("inf")'),
                     ('2 ** 53 < seed < float("inf")', "2 ** 53 < seed")):
        mutant = mutated(old, new)
        assert not (seed_stop(mutant, 2 ** 53 + 1) == "SeedBeyondDouble" and seed_stop(mutant, float("inf")) is None and seed_stop(mutant, 2 ** 53) is None), (old, new)


def mutated(old, new):
    """The module text with ``old`` replaced by ``new`` (it must occur), executed as a module of its own."""
    text = inspect.getsource(MODULE)
    assert old in text, old
    namespace = {}
    exec(compile(text.replace(old, new), "<mutated scores adapter>", "exec"), namespace)
    return type("Mutated", (), namespace)


def fails(module):
    """True when the equalities do not all hold for ``module``: one is false, or the reference refuses what the mutated adapter passed."""
    try:
        return not all(checks(module))
    except (ValueError, TypeError, KeyError, IndexError):
        return True


def test_the_equalities_hold_for_the_adapter_and_fail_for_a_mutated_one():
    assert not fails(MODULE)
    params = '_PARAMS = ("clip", "down_weight", "bins", "controls", "seed", "detect_above")'
    assert fails(mutated(params, '_PARAMS = ("down_weight", "bins", "controls", "seed", "detect_above")'))
    assert fails(mutated('"controls", "seed", "detect_above")', '"controls", "detect_above")'))
    assert fails(mutated("function(value, up, down, method", "function(value, down, up, method"))
    assert fails(mutated('.split(".", 1)[1]', '.split(".", 1)[0]'))
    assert fails(mutated('index = _input_of(ctx, inputs, ("genes",))', 'index = _input_of(ctx, inputs, ("subset",))'))
    assert fails(mutated("rows = None if rows_at is None else inputs[rows_at]", "rows = None"))
    assert fails(mutated('down = [found[n] for n in signature.get("down") or [] if n in found]', "down = []"))


# --- the method of an older link, the layer of a stored score, and the seed of a method that reads none (review round 2, stats N1, N5) ---------------------

def stop_of(rule, params, settings):
    try:
        run_score(MODULE, rule, params, *sides_for(rule), settings=settings)
    except Exception as error:
        return type(error).__name__
    return None


@pytest.mark.parametrize("offered", [["sum", "fraction_of_total"], ["fraction_of_total"], ["zscore_mean", "mean"]])
def test_an_older_links_offered_list_that_gives_the_page_another_method_is_a_stop(offered):
    assert stop_of("score.mean@1", {}, {"offered": offered}) == "OfferedNamesAnotherMethod"


@pytest.mark.parametrize("offered", [["mean"], ["mean", "sum"], ["nonsense", "mean"], [], ["detected"]])
def test_an_offered_list_that_gives_the_page_the_steps_method_is_no_stop(offered):
    assert stop_of("score.mean@1", {}, {"offered": offered}) is None
    assert stop_of("score.mean@1", {}, None) is None


def test_the_offered_stop_reads_the_page_menu_order_not_the_stored_order():
    assert stop_of("score.mean@1", {}, {"offered": ["sum", "mean"]}) is None
    assert stop_of("score.sum@1", {}, {"offered": ["sum", "mean"]}) == "OfferedNamesAnotherMethod"
    assert stop_of("score.mean@1", {}, {"offered": ["fraction_of_total", "mean"]}) is None


@pytest.mark.parametrize("rule", [r for r in RULES[1:] if r != CONTROL])
def test_a_seed_beyond_a_double_is_no_stop_for_a_method_that_reads_no_seed(rule):
    assert stop_of(rule, {"seed": 2 ** 53 + 1}, None) is None


@pytest.mark.parametrize("rule", [r for r in RULES[1:] if r != CONTROL])
@pytest.mark.parametrize("seed", [2 ** 63 - 1, 2 ** 64, 1e300])
def test_a_seed_the_server_refuses_is_a_named_stop_for_every_method(rule, seed):
    """The page sends the seed of every method as a double; the server refuses 2**63 or more, so the page shows no score."""
    assert stop_of(rule, {"seed": seed}, None) == "SeedRefusedByServer"
    assert stop_of(rule, {"seed": 2 ** 60}, None) is None


def spec_of_signature(**stored):
    from annzarro.tests.agent.plotspec import cases as cm
    config = cm.signature("gene-signature-s", NAMES[:3], **stored)
    for key in [k for k, v in stored.items() if v == "drop"]:
        config.pop(key)
    return build(cm.panel_set("r", {"gene-signature-s": config}), dataset={"name": "d", "n_obs": 100, "n_var": 10})["nodes"]["gene-signature-s#score"]


def test_the_builder_reads_the_layer_of_a_stored_score_as_the_page_does():
    layer = lambda **stored: [s.get("input") for s in spec_of_signature(**stored)["steps"]]
    assert layer(method="mean", input="drop", layers=["counts"]) == ["counts"]
    assert layer(method="mean", input="", layers=["", "counts", "other"]) == ["counts"]
    assert layer(method="mean", input="", layers=[]) == ["X"]
    assert layer(method="mean", input="lognorm", layers=["counts"]) == ["lognorm"]
    assert layer(method="mean", input="X") == ["X"]


def test_the_builder_keeps_an_older_links_offered_list_in_the_settings_and_nothing_else_of_it():
    assert spec_of_signature(method="mean", offered=["sum"])["settings"] == {"offered": ["sum"]}
    assert "offered" not in (spec_of_signature(method="mean").get("settings") or {})
