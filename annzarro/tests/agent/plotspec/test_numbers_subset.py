"""The numbers of the rule ``subset.rank`` and the element ``view#subset`` (design-0100-plot-spec.md 11.1; M3B-PLAN lane 10).

The evaluator's rows are held equal to two other parties, computed here without it: the product (``annzarro.core.subset.resolve``, which the routes
call) and the reference function ``subset_rows`` (which the lane-9 tests hold equal to the product), on the fixture store, five seeds each.
Each function of the evaluator has one mutation that a test here must catch.
"""
import copy
import json
import logging
import time

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluate import Context, evaluate
from annzarro.agent.plotspec.evaluators import subset as sub
from annzarro.agent.plotspec.reference.bins import subset_rows
from annzarro.core import get_reader
from annzarro.core import subset as cell_subset
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

SEEDS = [0, 1, 7, 123, 4294967295]
POP_IN = ["group_a", "group_b"]
EVALUATOR = "subset.rank"
ELEMENT = "view#subset"


@pytest.fixture(autouse=True)
def _quiet_readers():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("plotspec_subset") / "store.zarr")


def document(subset):
    """The case ``embedding_gene`` with ``subset`` as the view's subset (None: the document names a subset of every cell)."""
    doc = copy.deepcopy(next(c for c in cs.CASES if c["name"] == "embedding_gene")["document"])
    doc["view"]["subset"] = subset
    return doc


def run(doc, path):
    """``numbers_helpers.run`` on the specification without the focus names in its order: the walk of this head has no holder for them (reported)."""
    spec = build(doc, dataset=nh.DATASET)
    spec["order"] = [n for n in spec["order"] if n in spec["nodes"] or n == ELEMENT]
    return evaluate(spec, doc, lambda: (get_reader(str(path)), str(path)), values_setting=True, grant_tick=True, strict=True)


def kinds(data):
    """Each kind of subset the evaluator takes: ``(label, subset body, eligible mask or None, balance values or None)`` for a seed."""
    pop = data.obs["population"].astype(object).to_numpy()
    na = data.obs["with_na"].astype(object).to_numpy()
    signed = data.obs["signed"].to_numpy(dtype=np.float64)
    return [
        ("plain", lambda s: {"n": 3000, "seed": s}, None, None),
        ("where", lambda s: {"n": 1000, "seed": s, "where": [{"col": "population", "op": "in", "values": POP_IN}]}, np.isin(pop, POP_IN), None),
        ("balance", lambda s: {"n": 1500, "seed": s, "balance": "population"}, None, pop),
        ("where_number_balance_missing", lambda s: {"n": 900, "seed": s, "balance": "with_na", "where": [{"col": "signed", "op": ">", "value": 0}]},
         signed > 0, na),
        ("where_only", lambda s: {"seed": s, "where": [{"col": "population", "op": "in", "values": ["group_c"]}]}, pop == "group_c", None),
    ]


def product_rows(path, body):
    """What the routes make of ``body``: the sorted rows, or None for every cell."""
    resolved = cell_subset.resolve(get_reader(str(path)), str(path), json.dumps(body), None, client=None, low=False)
    return None if resolved is None else np.asarray(resolved.indices, dtype=np.int64)


def reference_rows(body, eligible, balance, part=0):
    return subset_rows(st.N_OBS, body.get("n"), body["seed"], eligible, part=part, balance=balance)


def check(data, path, label, make, eligible, balance, seed):
    """Run the answer for one subset and hold every output to the product's and the reference's number (AssertionError if any differs)."""
    body = make(seed)
    expected = product_rows(path, body)
    by_reference = reference_rows(body, eligible, balance)
    expected = np.arange(st.N_OBS, dtype=np.int64) if expected is None else expected
    assert np.array_equal(expected, by_reference), f"{label} seed {seed}: the product and the reference differ"
    answer = run(document(body), path)
    got = lambda out: nh.number(answer, ELEMENT, EVALUATOR, out)           # noqa: E731
    assert got("rows") == nh.held("cells:int64", expected), f"{label} seed {seed}: rows"
    assert got("taken") == nh.held("int", len(expected)), f"{label} seed {seed}: taken"
    n_eligible = st.N_OBS if eligible is None else int(np.count_nonzero(eligible))
    assert got("eligible") == nh.held("int", n_eligible), f"{label} seed {seed}: eligible"
    return answer


# ------------------------------------------------------------------------------------------------ (a) the numbers

def test_embedding_gene_is_the_fixture_subset(data, path):
    answer = run(next(c for c in cs.CASES if c["name"] == "embedding_gene")["document"], path)
    rows = subset_rows(st.N_OBS, st.SUBSET_N, st.SUBSET_SEED, None)
    assert np.array_equal(rows, st.fixture_subset()) and np.array_equal(rows, product_rows(path, {"n": st.SUBSET_N, "seed": st.SUBSET_SEED}))
    assert nh.number(answer, ELEMENT, EVALUATOR, "rows") == nh.held("cells:int64", rows)
    assert nh.number(answer, ELEMENT, EVALUATOR, "taken") == nh.held("int", st.SUBSET_N)
    assert nh.number(answer, ELEMENT, EVALUATOR, "eligible") == nh.held("int", st.N_OBS)
    assert answer["numbers"]["subset_key"]


@pytest.mark.parametrize("seed", SEEDS)
def test_each_kind_of_subset_equals_the_product_and_the_reference(data, path, seed):
    for label, make, eligible, balance in kinds(data):
        check(data, path, label, make, eligible, balance, seed)


def test_a_different_seed_takes_different_rows(data, path):
    a = nh.number(run(document({"n": 3000, "seed": 1}), path), ELEMENT, EVALUATOR, "rows")
    b = nh.number(run(document({"n": 3000, "seed": 2}), path), ELEMENT, EVALUATOR, "rows")
    assert a["value"] is not None and a != b


def test_a_part_of_a_stepped_subset(data, path):
    spec = build(document({"n": 4000, "seed": 3}), dataset=nh.DATASET)
    step = {**spec["view"]["subset"], "part": 1}
    ctx = context(spec, document({"n": 4000, "seed": 3}), path)
    made = sub.EVALUATORS[EVALUATOR](ctx, ELEMENT, {"steps": [step]}, step)
    rows = subset_rows(st.N_OBS, 4000, 3, None, part=1)
    assert np.array_equal(made["rows"], rows) and made["taken"] == len(rows) and np.array_equal(ctx.rows, rows)


# ------------------------------------------------------------------------------------------------ (b) every declared output, the refusal

def test_the_answer_holds_every_output_the_rule_declares(data, path):
    answer = run(document({"n": 3000, "seed": 7}), path)
    declared = facts.rules()[EVALUATOR]["outputs"]
    assert {"eligible", "taken", "rows"} <= set(declared)
    for name, out in declared.items():
        made = nh.number(answer, ELEMENT, EVALUATOR, name)
        assert made.get("by") == "server" and made.get("value") is not None, f"{name}: {made}"


def test_a_balance_without_a_count_is_refused_with_the_products_reason(data, path):
    answer = run(document({"seed": 1, "balance": "population"}), path)
    made = nh.number(answer, ELEMENT, EVALUATOR, "rows")
    assert made["value"] is None and made["why"] == "refused" and made["reason"] == "bad_subset"


def test_an_unknown_column_is_refused(data, path):
    answer = run(document({"n": 10, "seed": 1, "where": [{"col": "no_such_column", "op": "in", "values": ["x"]}]}), path)
    made = nh.number(answer, ELEMENT, EVALUATOR, "taken")
    assert made["value"] is None and made["why"] == "refused"


@pytest.mark.parametrize("letters, count", [("level", 170), ("L\u00f6\u00df", 180)], ids=["spaces", "umlauts"])
def test_a_filter_the_page_can_send_is_not_too_long_for_the_evaluator(data, path, letters, count):
    """The server takes 2,000 characters. The page writes no space after a comma and an \u00f6 as itself, and so does the evaluator."""
    levels = sorted(set(data.obs["population"].astype(str)))[:1] + [f"{letters}{i:03d}" for i in range(count)]
    where = [{"col": "population", "op": "in", "values": levels}]
    body = {"n": None, "seed": 0, "where": where}
    page = len(json.dumps(body, separators=(",", ":"), ensure_ascii=False))
    assert page <= 2000 < len(json.dumps(body)) and (letters != "level" or page > 1900), (page, len(json.dumps(body)))
    want = int((data.obs["population"].astype(str) == levels[0]).sum())
    assert want > 0 and nh.number(run(document(body), path), ELEMENT, EVALUATOR, "taken") == nh.held("int", want)


# ------------------------------------------------------------------------------------------------ the shown rows seen by a later node

def context(spec, doc, path):
    return Context(spec, doc, lambda: (get_reader(str(path)), str(path)), time.monotonic)


def run_subset(path, body):
    doc = document(body)
    spec = build(doc, dataset=nh.DATASET)
    ctx = context(spec, doc, path)
    step = spec["view"]["subset"]
    return spec, ctx, sub.EVALUATORS[EVALUATOR](ctx, ELEMENT, {"steps": [step]}, step)


def test_an_unsubset_store_leaves_the_rows_none(data, path):
    spec, ctx, made = run_subset(path, None)
    assert spec["view"]["subset"]["n"] is None
    assert ctx.rows is None
    assert made["taken"] == st.N_OBS and made["eligible"] == st.N_OBS and np.array_equal(made["rows"], np.arange(st.N_OBS))
    assert len(ctx.read_source(spec["nodes"]["cell-plot-a#x"]["source"]).values) == st.N_OBS


def test_a_later_node_reads_only_the_shown_cells(data, path):
    spec, ctx, made = run_subset(path, {"n": 3000, "seed": 7})
    assert ctx.rows is not None and len(ctx.rows) == made["taken"] == 3000
    col = ctx.read_source(spec["nodes"]["cell-plot-a#x"]["source"])
    assert len(col.values) == made["taken"]
    assert np.array_equal(np.asarray(col.values, dtype=np.float32), data.obsm["X_umap"][made["rows"], 0].astype(np.float32))


# ------------------------------------------------------------------------------------------------ (c) one mutation each

def mutate(monkeypatch, name, replacement):
    monkeypatch.setattr(sub, name, replacement, raising=False)


def run_checks(data, path, only=("plain", "where", "balance")):
    for label, make, eligible, balance in kinds(data):
        if label in only:
            check(data, path, label, make, eligible, balance, 7)


def test_mutation_the_seed_is_not_hashed(data, path, monkeypatch):
    run_checks(data, path)                                                                  # the clean function passes
    original = sub._body
    mutate(monkeypatch, "_body", lambda step: {**original(step), "seed": 0})
    with pytest.raises(AssertionError):
        run_checks(data, path)


def test_mutation_where_is_ignored(data, path, monkeypatch):
    run_checks(data, path)
    original = sub._body
    mutate(monkeypatch, "_body", lambda step: {k: v for k, v in original(step).items() if k != "where"})
    with pytest.raises(AssertionError):
        run_checks(data, path)


def test_mutation_the_rows_are_not_in_dataset_order(data, path, monkeypatch):
    run_checks(data, path)
    mutate(monkeypatch, "_dataset_order", lambda rows: np.asarray(rows)[::-1])
    with pytest.raises(AssertionError):
        run_checks(data, path)


def test_mutation_the_shown_rows_are_not_set(data, path, monkeypatch):
    spec, ctx, made = run_subset(path, {"n": 3000, "seed": 7})
    assert ctx.rows is not None
    mutate(monkeypatch, "_show", lambda ctx, rows: None)
    spec, ctx, made = run_subset(path, {"n": 3000, "seed": 7})
    with pytest.raises(RuntimeError, match="view#subset"):            # the later node would read every cell: the cells shown are unset, and reading them is an error
        ctx.read_source(spec["nodes"]["cell-plot-a#x"]["source"])
