"""The reference functions of a Gene Signature's score equal ``annzarro.core.gene_score`` (design-0100-plot-spec.md
section 7, tests 1 and 2: the case "Signature score").

Each case builds a store (dense, csc and csr), runs the product through ``plan`` and ``compute``, and runs
``reference/scores.py`` on the same matrix. Equal means (11.5): ``mean``, ``sum``, ``fraction_of_genes`` and
``fraction_of_total`` identical after rounding both to float32; ``zscore_mean`` and ``control_adjusted`` within 1e-6
relative (the product sums a sparse matrix as a baseline plus corrections), NaN in the same cells; the control genes
identical lists. Each method also names one mutation of the function that must make its case fail: it proves the
fixture reaches the edge the rule is about.
"""
import ast
import itertools
import pathlib

import numpy as np
import pytest
import scipy.sparse as sp

from annzarro.agent.plotspec import reference as package
from annzarro.agent.plotspec.reference import scores as ref
from annzarro.core import gene_score as gs
from annzarro.core import get_reader
from annzarro.tests import zarr_compat
from annzarro.tests.core import gene_score_store
from annzarro.tests.core.gene_score_store import gene, make_matrix, make_store, wide_matrix, wide_names

LAYOUTS = ("dense", "csc", "csr")
EXACT = ("mean", "sum", "fraction_of_genes", "fraction_of_total")
SCORES_PATH = pathlib.Path(ref.__file__)
#: Chosen (not a tool default): the tolerance class of design 11.5, with an absolute floor for a score of exactly 0.
RTOL, ATOL = 1e-6, 1e-12

NAMES = {"small": [gene(i) for i in range(20)], "wide": wide_names()}
#: the 20 gene matrix again with the name of gene 12 spelt as gene 11's: the first occurrence wins
NAMES["dup"] = [gene(11) if i == 12 else gene(i) for i in range(20)]


def wide_matrix_with_missing():
    """The wide matrix with NaN in the cells of genes 290 to 310 and 690 to 710 (the signature's neighbours), so that
    counting a missing value as detected or as zero moves them across bins."""
    x = wide_matrix()
    rng = np.random.default_rng(12)
    for lo in (290, 690):
        x[:, lo:lo + 20] = np.where(rng.random((x.shape[0], 20)) < 0.4, np.nan, x[:, lo:lo + 20])
    return x


NAMES["wide_nan"] = wide_names()
MATRICES = {"small": make_matrix, "wide": wide_matrix, "dup": make_matrix, "wide_nan": wide_matrix_with_missing}
THIRD = np.arange(0, 200, 3)                       # shown cells fewer than the dataset's 200


def case(matrix="small", method="zscore_mean", up=(), down=(), rows=None, **recipe):
    return dict(matrix=matrix, method=method, up=list(up), down=list(down), rows=rows, recipe=recipe)


CASES = {
    # zscore_mean
    "zscore_clip_bites": case(up=[0, 1, 6, 8, 9, 10]),
    "zscore_tight_clip": case(up=[0, 8, 9, 10], clip=1.0),
    "zscore_no_clip": case(up=[0, 1, 8, 9], clip=None),
    "zscore_down_gene": case(up=[0, 8, 9, 12], down=[10, 11], down_weight="gene"),
    "zscore_down_side": case(up=[0, 8, 9, 12], down=[10, 11], down_weight="side"),
    "zscore_down_only": case(down=[10, 11, 13]),
    "zscore_nonfinite_gene": case(up=[0, 8], down=[4, 7, 9], down_weight="gene"),
    "zscore_nonfinite_side": case(up=[0, 4, 7, 8], down=[9, 10], down_weight="side"),
    "zscore_nonfinite_up": case(up=[0, 4, 7, 8, 9]),
    "zscore_constant_genes": case(up=[0, 2, 3, 5, 8]),
    "zscore_only_constant_genes": case(up=[2, 3, 5]),
    "zscore_shown_rows": case(up=[0, 1, 8, 9], down=[10, 4], down_weight="gene", rows=THIRD),
    "zscore_shown_rows_side": case(up=[0, 1, 8, 9], down=[10, 4], down_weight="side", rows=THIRD),
    "zscore_sparse_shown_rows": case(up=[1, 6, 8], rows=np.array([3, 17, 90, 91, 150])),
    # mean
    "mean_plain": case(method="mean", up=[0, 1, 2, 4, 8]),
    "mean_down_gene": case(method="mean", up=[0, 4, 8], down=[7, 9, 10], down_weight="gene"),
    "mean_down_side": case(method="mean", up=[0, 4, 8], down=[7, 9, 10], down_weight="side"),
    "mean_down_only": case(method="mean", down=[0, 4, 8]),
    "mean_shown_rows": case(method="mean", up=[0, 4, 8], down=[7, 9], down_weight="gene", rows=THIRD),
    # sum
    "sum_plain": case(method="sum", up=[0, 1, 2, 4, 7, 8]),
    "sum_shown_rows": case(method="sum", up=[0, 4, 8], rows=THIRD),
    # fraction_of_genes
    "fraction_of_genes_zero": case(method="fraction_of_genes", up=[0, 1, 4, 7, 8, 9]),
    "fraction_of_genes_above": case(method="fraction_of_genes", up=[0, 1, 4, 7, 8, 9], detect_above=1.5),
    "fraction_of_genes_shown_rows": case(method="fraction_of_genes", up=[0, 1, 8, 9], rows=THIRD),
    # the page's "any gene" recipe of a down-only signature: the down genes are the genes, there are no down genes
    "fraction_of_genes_any_gene_recipe": case(method="fraction_of_genes", up=[10, 11, 13], detect_above=1.0),
    # fraction_of_total
    "fraction_of_total_plain": case(method="fraction_of_total", up=[0, 1, 8, 9]),
    "fraction_of_total_nonfinite": case(method="fraction_of_total", up=[0, 4, 7, 8]),
    "fraction_of_total_shown_rows": case(method="fraction_of_total", up=[0, 8, 9], rows=THIRD),
    # control_adjusted, on the wide matrix (the 20 gene one has no bin with a spare gene)
    "control_seed_0": case("wide", "control_adjusted", up=[2, 10, 50, 300, 700, 1200], seed=0),
    "control_seed_1": case("wide", "control_adjusted", up=[2, 10, 50, 300, 700, 1200], seed=1),
    "control_down": case("wide", "control_adjusted", up=[2, 10, 50, 300, 700], down=[5, 400, 900], seed=2),
    "control_down_only": case("wide", "control_adjusted", down=[5, 400, 900], seed=2),
    "control_few_bins": case("wide", "control_adjusted", up=[2, 10, 50, 300, 700], seed=7, bins=10, controls=20),
    "control_shown_rows": case("wide", "control_adjusted", up=[2, 10, 50, 300, 700], seed=3, rows=THIRD),
    "control_missing_values": case("wide_nan", "control_adjusted", up=[2, 10, 50, 300, 700], down=[295, 400, 705],
                                   seed=4),
    # names
    "names_missing_repeated_overlap": case("dup", "mean", up=["GENE000", "NOPE", "GENE000", gene(8), gene(11)],
                                           down=[gene(9), "NOPE2", gene(8)], down_weight="gene"),
    "names_none_present": case(up=["NOPE", "NOPE2"]),
}


# --- the stores and the two sides of a comparison ---------------------------------------------------------------

@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    base = tmp_path_factory.mktemp("plotspec_scores")
    return {(matrix, layout): make_store(base / f"{matrix}_{layout}.zarr", MATRICES[matrix](), layout, "zarr",
                                         var_names=NAMES[matrix])
            for matrix, layout in itertools.product(MATRICES, LAYOUTS)}


def names_of(matrix, wanted):
    return [NAMES[matrix][w] if isinstance(w, int) else w for w in wanted]


def recipe_of(c):
    return {"genes": names_of(c["matrix"], c["up"]), "down": names_of(c["matrix"], c["down"]),
            "method": c["method"], **c["recipe"]}


def run_product(path, c):
    """(plan, result) of the product for the case, through ``plan`` and ``compute`` as the route does."""
    reader = get_reader(path)
    p = gs.plan(reader, path, gs.parse_recipe(recipe_of(c)))
    result = None
    for kind, payload in gs.compute(p, c["rows"]):
        if kind == "result":
            result = payload
    return p, result


def run_reference(c, module=ref):
    """The reference score for the case: names resolved, then ``gene_score`` on the dense matrix."""
    names, x = NAMES[c["matrix"]], MATRICES[c["matrix"]]()
    up, down = names_of(c["matrix"], c["up"]), names_of(c["matrix"], c["down"])
    found, _, _ = module.resolve_genes(names, up, down)
    up_cols = [found[n] for n in up if n in found]
    down_cols = [found[n] for n in down if n in found and n not in up]
    return module.gene_score(x, up_cols, down_cols, c["method"], rows=c["rows"], **c["recipe"])


def same(method, expected, got):
    """The comparison of 11.5 for one method; a string says what differs, None says nothing does."""
    if expected is None or got is None:
        return None if expected is None and got is None else f"one side has no score: {expected is None=}, {got is None=}"
    if got.dtype != np.float32 or got.shape != expected.shape:
        return f"dtype {got.dtype}, shape {got.shape} against {expected.dtype}, {expected.shape}"
    if np.isnan(expected).tolist() != np.isnan(got).tolist():
        return f"NaN in other cells: {np.flatnonzero(np.isnan(expected) != np.isnan(got))[:10]}"
    if method in EXACT:
        return None if np.array_equal(expected, got, equal_nan=True) else \
            f"differ in {int((expected != got).sum())} cells, first {np.flatnonzero(expected != got)[:5]}"
    return None if np.allclose(expected, got, rtol=RTOL, atol=ATOL, equal_nan=True) else \
        f"beyond {RTOL}: largest relative gap {np.nanmax(np.abs(expected - got) / np.abs(expected))}"


@pytest.fixture(scope="module")
def product(stores):
    cache = {}

    def get(name, layout):
        if (name, layout) not in cache:
            cache[name, layout] = run_product(stores[CASES[name]["matrix"], layout], CASES[name])
        return cache[name, layout]
    return get


# --- the equality -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(CASES))
def test_the_reference_equals_the_product_on_every_layout(name, product):
    c = CASES[name]
    got = run_reference(c)
    for layout in LAYOUTS:
        p, result = product(name, layout)
        assert same(c["method"], result.values, got) is None, f"{name} on {layout}: " \
            f"{same(c['method'], result.values, got)}"
        if result.values is None:
            assert result.reason in ("no_gene_present", "no_usable_gene", "no_control_genes")


def test_the_control_genes_of_the_reference_are_the_products(product):
    for name in ("control_seed_0", "control_seed_1", "control_down", "control_few_bins", "control_shown_rows",
                 "control_missing_values"):
        c = CASES[name]
        m = c["matrix"]
        x, r = MATRICES[m](), c["recipe"]
        stat = ref.detection_rate(x)
        wanted = names_of(m, c["up"]) + names_of(m, c["down"])
        found, _, _ = ref.resolve_genes(NAMES[m], names_of(m, c["up"]), names_of(m, c["down"]))
        assert found == {n: NAMES[m].index(n) for n in wanted}, name
        up = [found[n] for n in names_of(m, c["up"])]
        down = [found[n] for n in names_of(m, c["down"])]
        args = (r.get("seed", 0), r.get("bins", 25), r.get("controls", 50))
        mine = sorted(set(ref.control_genes(stat, up, *args).tolist() if up else [])
                      | set(ref.control_genes(stat, down, *args).tolist() if down else []))
        for layout in LAYOUTS:
            _, result = product(name, layout)
            assert mine == result.controls, f"{name} on {layout}"
        assert mine, name


def test_the_control_genes_equal_choose_controls_for_ties_and_missing_figures():
    rng = np.random.default_rng(5)
    stat = np.round(rng.random(900), 1)                     # ties: ten values
    stat[rng.choice(900, 40, replace=False)] = np.nan       # genes with no figure
    for seed, bins, controls in ((0, 25, 50), (1, 25, 50), (9, 10, 5), (3, 200, 1000)):
        for cols in ([4], [4, 5, 6, 700, 701], list(range(0, 900, 37)), [stat.size - 1]):
            mine = ref.control_genes(stat, cols, seed, bins, controls)
            assert mine.tolist() == gs.choose_controls(stat, cols, seed, bins, controls).tolist(), (seed, bins, cols)
    assert ref.control_genes(stat, [4, 5], 0, 25, 50).size > 0


def test_resolve_genes_reads_the_names_as_the_plan_does(stores):
    c = CASES["names_missing_repeated_overlap"]
    p, _ = run_product(stores["dup", "dense"], c)
    up, down = names_of("dup", c["up"]), names_of("dup", c["down"])
    found, missing, duplicated = ref.resolve_genes(NAMES["dup"], up, down)
    assert missing == p.missing == ["NOPE", "NOPE2"]
    assert duplicated == p.duplicated == [gene(11)]
    assert found[gene(11)] == 11 and sorted(set(found.values())) == p.columns       # the first occurrence wins
    assert found["GENE000"] == 0 and found[gene(8)] == 8 and gene(8) not in missing
    only_down = ref.resolve_genes(NAMES["dup"], [], [gene(8), gene(8)])
    assert only_down == ({gene(8): 8}, [], [])                                       # a repeated request counts once


def test_a_gene_named_on_both_sides_counts_as_up():
    names = NAMES["small"]
    found, _, _ = ref.resolve_genes(names, [gene(8)], [gene(8), gene(9)])
    assert found == {gene(8): 8, gene(9): 9}
    both = ref.gene_score(make_matrix(), [found[gene(8)]], [found[gene(8)], found[gene(9)]], "mean")
    up_only = ref.gene_score(make_matrix(), [8], [9], "mean")
    assert np.array_equal(both, up_only, equal_nan=True)


# --- the markers and the imports ----------------------------------------------------------------------------------

def test_every_method_of_the_product_has_a_marker():
    wanted = {f"score.{m}" for m in gs.METHODS} | {"signature.genes"}
    assert wanted <= set(package.REFERENCES), sorted(wanted - set(package.REFERENCES))
    assert {r for r in package.REFERENCES if r.startswith("score.")} == {f"score.{m}" for m in gs.METHODS}
    assert {package.REFERENCES[f"score.{m}"] for m in gs.METHODS} == {(1, ref.gene_score)}
    assert package.REFERENCES["signature.genes"] == (1, ref.resolve_genes)
    assert tuple(ref.METHODS) == tuple(gs.METHODS) and tuple(ref.DOWN_METHODS) == tuple(gs.DOWN_METHODS)


def test_the_module_imports_numpy_and_the_standard_library_only():
    tree = ast.parse(SCORES_PATH.read_text())
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules += [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules.append("." * node.level + (node.module or ""))
            if node.level:
                assert node.module is None and [a.name for a in node.names] == ["rule"], ast.dump(node)
    assert set(modules) <= {"numpy", "math", "."}, modules
    assert "." in modules                                   # the marker: ``from . import rule``


def test_a_down_gene_is_refused_by_the_methods_that_have_no_signed_score():
    for method in set(gs.METHODS) - set(gs.DOWN_METHODS):
        with pytest.raises(ValueError):
            ref.gene_score(make_matrix(), [0, 8], [9], method)
    with pytest.raises(ValueError):
        ref.gene_score(make_matrix(), [0], [], "median")
    with pytest.raises(ValueError):
        ref.gene_score(make_matrix(), [0], [9], "mean", down_weight="both")


# --- the edges the cases must reach (so that an equality is not a coincidence) -------------------------------------

def test_the_clip_bites_and_the_fixture_reaches_it():
    x = make_matrix().astype(np.float64)
    z = (x[:, 1] - x[:, 1].mean()) / x[:, 1].std()
    assert np.abs(z).max() > 10                                                       # gene 1 holds one huge value
    clipped = ref.gene_score(x, [0, 1, 8], [], "zscore_mean")
    open_ = ref.gene_score(x, [0, 1, 8], [], "zscore_mean", clip=None)
    assert not np.array_equal(clipped, open_)
    assert np.abs(open_ - clipped).max() > 0.5


def test_gene_weight_and_side_weight_differ_with_down_genes_and_not_without():
    x = make_matrix()
    by_gene = ref.gene_score(x, [0, 8, 9, 12], [10, 11], "mean", down_weight="gene")
    by_side = ref.gene_score(x, [0, 8, 9, 12], [10, 11], "mean", down_weight="side")
    assert not np.allclose(by_gene, by_side)
    assert np.array_equal(ref.gene_score(x, [0, 8], [], "mean", down_weight="gene"),
                          ref.gene_score(x, [0, 8], [], "mean", down_weight="side"))


def test_a_down_only_score_is_the_negative_of_the_up_only_score_of_the_same_genes():
    x = make_matrix()
    for method in ("zscore_mean", "mean"):
        up_only = ref.gene_score(x, [10, 11], [], method)
        assert np.abs(up_only).max() > 0
        assert np.array_equal(ref.gene_score(x, [], [10, 11], method), -up_only)


def test_the_reference_of_a_gene_is_the_whole_dataset_not_the_cells_shown():
    x = make_matrix()
    whole = ref.gene_score(x, [0, 1, 8, 9], [10], "zscore_mean")
    shown = ref.gene_score(x, [0, 1, 8, 9], [10], "zscore_mean", rows=THIRD)
    assert shown.shape == (THIRD.size,) and shown.dtype == np.float32 and np.abs(whole).max() > 0
    assert np.array_equal(shown, whole[THIRD], equal_nan=True)


def test_two_seeds_draw_different_controls_and_one_seed_the_same():
    x = wide_matrix()
    stat = ref.detection_rate(x)
    a, b = ref.control_genes(stat, [10, 50, 300], 0, 25, 50), ref.control_genes(stat, [10, 50, 300], 1, 25, 50)
    assert a.tolist() != b.tolist() and a.tolist() == ref.control_genes(stat, [10, 50, 300], 0, 25, 50).tolist()
    assert not set(a.tolist()) & {10, 50, 300} and a.tolist() == sorted(a.tolist())
    assert not np.array_equal(ref.gene_score(x, [10, 50, 300], [], "control_adjusted", seed=0),
                              ref.gene_score(x, [10, 50, 300], [], "control_adjusted", seed=1))


def test_detection_rate_leaves_a_missing_value_out_and_counts_an_infinity_as_detected():
    x = np.array([[0, 1, np.nan, 0, np.nan], [0, 2, 0, 0, np.nan], [3, 0, 0, np.inf, np.nan], [0, 0, 5, 0, np.nan]],
                 dtype=np.float32)
    got = ref.detection_rate(x)
    assert got[:4].tolist() == [0.25, 0.5, 1 / 3, 0.25] and np.isnan(got[4])


ORIGINAL_WRITER = gene_score_store._write_matrix


def write_with_stored_zeros(group, name, x, layout, chunks=64):
    """``gene_score_store._write_matrix`` with half of the zeros of a sparse layout kept as stored entries."""
    if layout == "dense":
        return ORIGINAL_WRITER(group, name, x, layout, chunks)
    rows, cols = np.nonzero((x != 0) | (np.random.default_rng(11).random(x.shape) < 0.5))
    m = sp.coo_matrix((x[rows, cols], (rows, cols)), shape=x.shape)
    m = m.tocsc() if layout == "csc" else m.tocsr()
    g = group.create_group(name)
    g.attrs["encoding-type"] = f"{layout}_matrix"
    g.attrs["encoding-version"] = "0.1.0"
    g.attrs["shape"] = list(x.shape)
    for part in ("data", "indices", "indptr"):
        arr = np.asarray(getattr(m, part))
        zarr_compat.write_array(g, part, arr, chunks=(max(1, min(len(arr), chunks)),))


@pytest.mark.xfail(strict=True, reason="The product bins the genes of a CSC or CSR store by their STORED entries "
                   "(core/gene_score.py column_stat); the reference counts non-zero values, as the product does on a "
                   "dense store. Which is the rule is the operator's decision; a fix of either turns this red.")
def test_explicit_stored_zeros_give_the_product_other_control_genes_than_the_reference(tmp_path, monkeypatch):
    monkeypatch.setattr(gene_score_store, "_write_matrix", write_with_stored_zeros)
    c = CASES["control_seed_0"]
    got = run_reference(c)
    for layout in ("csc", "csr"):
        path = make_store(tmp_path / f"zeros_{layout}.zarr", wide_matrix(), layout, "zarr", var_names=NAMES["wide"])
        _, result = run_product(path, c)
        assert same(c["method"], result.values, got) is None, layout


# --- one mutation of each method, which must make its case fail --------------------------------------------------

def mutant(old, new):
    """``scores.py`` with ``old`` (found once) replaced by ``new``, run as a module of its own."""
    source = SCORES_PATH.read_text()
    assert source.count(old) == 1, f"{old!r} is in scores.py {source.count(old)} times"
    assert source.count("from . import rule") == 1
    source = source.replace(old, new).replace("from . import rule", "rule = lambda *a: (lambda f: f)")
    namespace = {"__name__": "mutant"}
    exec(compile(source, "mutant_scores.py", "exec"), namespace)

    class Module:
        resolve_genes, gene_score = staticmethod(namespace["resolve_genes"]), staticmethod(namespace["gene_score"])
    return Module


MUTATIONS = {
    "zscore_mean: mu over the shown cells": ("zscore_shown_rows", "mean, sd = _moments(vf)",
                                             "mean, sd = _moments(v[rows][np.isfinite(v[rows])] if rows is not None else vf)"),
    "zscore_mean: ddof 1": ("zscore_clip_bites", "math.sqrt(squares / n)", "math.sqrt(squares / (n - 1))"),
    "zscore_mean: the clip before the centring": ("zscore_clip_bites", "t = (vf - mean) / sd",
                                                  "t = (np.clip(vf, -(clip or np.inf), clip or np.inf) - mean) / sd"),
    "mean: side for gene": ("mean_down_gene", 'down_weight == "gene" and method', 'down_weight == "side" and method'),
    "sum: divided like a mean": ("sum_plain", 'divide = own in ("zscore_mean", "mean", "fraction_of_genes")',
                                 'divide = own in ("zscore_mean", "mean", "fraction_of_genes", "sum")'),
    "control_adjusted: controls from the wrong bin": ("control_seed_0", "bins[pool] = ranks // per_bin",
                                                      "bins[pool] = (ranks + per_bin // 2) // per_bin"),
    "fraction_of_genes: at or above the threshold": ("fraction_of_genes_zero", "(vf > detect_above)",
                                                     "(vf >= detect_above)"),
    "control_adjusted: a missing value counted as detected": (
        "control_missing_values", "(has & (x != 0)).sum(axis=0) / np.maximum(n, 1)",
        "np.count_nonzero(x, axis=0) / max(x.shape[0], 1)"),
    "control_adjusted: a missing value counted as a cell that is not detected": (
        "control_missing_values", "n = has.sum(axis=0)", "n = np.full(x.shape[1], x.shape[0])"),
    "fraction_of_total: an infinite value kept in the total": ("fraction_of_total_nonfinite",
                                                               "np.where(np.isfinite(x64), x64, 0.0)",
                                                               "np.nan_to_num(x64, nan=0.0)"),
}


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_a_mutation_of_the_function_makes_its_case_fail(mutation, product):
    name, old, new = MUTATIONS[mutation]
    c = CASES[name]
    _, result = product(name, "dense")
    assert same(c["method"], result.values, run_reference(c)) is None                 # the function as it is passes
    broken = same(c["method"], result.values, run_reference(c, mutant(old, new)))
    assert broken is not None, f"{mutation}: the case {name} did not notice"


def test_a_mutation_that_changes_nothing_changes_no_case():
    """The negative control of the mutation tests: the harness itself leaves every result as the module has it."""
    unchanged = mutant("mean, sd = _moments(vf)", "mean, sd = _moments(vf)")
    for name, c in CASES.items():
        assert same(c["method"], run_reference(c), run_reference(c, unchanged)) is None, name


def test_every_method_has_a_mutation_and_a_case():
    methods = {CASES[name]["method"] for name, _, _ in MUTATIONS.values()}
    assert methods == set(gs.METHODS)
    assert {c["method"] for c in CASES.values()} >= set(gs.METHODS)
