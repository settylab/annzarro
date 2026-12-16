"""The numbers of the family Gene Signature (``evaluators/scores.py``): ``signature.genes`` and ``score.<method>`` (design-0100-plot-spec.md
11.1 to 11.5; M3B-PLAN lane 10).

The evaluator runs the product's ``parse_recipe``, ``plan`` and ``compute`` in process on the recipe the page would send; the reference function
(``reference/scores.py``) is the second party, held equal to it on the fixture store: ``zscore_mean`` and ``control_adjusted`` within 1e-6
relative, the others identical after rounding to float32. The expected values here are computed by the reference function and the
reference resolver by hand, never through the evaluator.
"""
import time

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluators import EVALUATORS
from annzarro.agent.plotspec.evaluators import scores as family
from annzarro.agent.plotspec.reference import scores as ref
from annzarro.core import get_reader
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

UP, DOWN, CONSTANT, NON_FINITE = cs.UP, cs.DOWN, cs.CONSTANT, cs.NON_FINITE
RULES = ("score.zscore_mean", "score.mean", "score.sum", "score.control_adjusted", "score.fraction_of_genes", "score.fraction_of_total")
LOOSE = ("score.zscore_mean", "score.control_adjusted")
RTOL = 1e-6                                   # design 11.5: the tolerance class

#: A signature for each method, one panel each (``gene-signature-<id>``), with what each rule is about: a name that is not in the store, the
#: constant gene and the gene with a non-finite value, down genes on each rule, controls from a seed (and the default seed), a layer.
DOCUMENT = cs.panel_set("scores_methods", {
    "gene-signature-zs": cs.signature("gene-signature-zs", [*UP, CONSTANT, NON_FINITE, "no_such_gene"], DOWN, clip=2),
    "gene-signature-zside": cs.signature("gene-signature-zside", UP, DOWN, clip=1.5, down_weight="side"),
    "gene-signature-zoneside": cs.signature("gene-signature-zoneside", [], DOWN, clip=None),
    "gene-signature-mean": cs.signature("gene-signature-mean", [*UP, NON_FINITE], DOWN, method="mean"),
    "gene-signature-meanside": cs.signature("gene-signature-meanside", UP, DOWN, method="mean", down_weight="side"),
    "gene-signature-sum": cs.signature("gene-signature-sum", [*UP, NON_FINITE], method="sum"),
    "gene-signature-ca": cs.signature("gene-signature-ca", UP, DOWN, method="control_adjusted", seed=3, bins=5, controls=3),
    "gene-signature-ca0": cs.signature("gene-signature-ca0", UP, method="control_adjusted", bins=5, controls=3),
    "gene-signature-fg": cs.signature("gene-signature-fg", [*UP, NON_FINITE], method="fraction_of_genes", detect_above=0.5),
    "gene-signature-ft": cs.signature("gene-signature-ft", UP, method="fraction_of_total", input="counts"),
})
SUBSET_ROWS = st.fixture_subset()


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return str(st.make_store(tmp_path_factory.mktemp("scores") / "store.zarr"))


@pytest.fixture(scope="module")
def answer(path):
    return nh.run(DOCUMENT, path)


def _panels():
    """(panel id, rule id of its score) for each panel of ``DOCUMENT``."""
    spec = build(DOCUMENT, dataset=nh.DATASET)
    return [(n["panel"], n["steps"][0]["rule"].partition("@")[0]) for k, n in spec["nodes"].items() if k.endswith("#score")]


def _config(panel):
    return DOCUMENT["view"]["layout"]["panelConfigs"][panel]


def _resolved(config):
    """What the reference resolver says of the names of a signature: ``(up columns, down columns, found, missing, duplicated)``."""
    found, missing, duplicated = ref.resolve_genes(st.GENES, config["genes"], config["down"])
    up = [found[n] for n in config["genes"] if n in found]
    down = [found[n] for n in config["down"] if n in found and n not in config["genes"]]
    return up, down, found, missing, duplicated


def expected(data, panel, method, rows=None, **mutate):
    """The score of the signature ``panel`` by the reference function (float32, or None), its parameters as the page stores them."""
    config = _config(panel)
    x = data.counts if config.get("input") == "counts" else data.x
    up, down, *_ = _resolved(config)
    kw = {"clip": config["clip"] if "clip" in config else 10.0, "detect_above": config.get("detect_above", 0.0),
          "down_weight": config.get("down_weight", "gene"), "seed": config.get("seed") or 0, "bins": config.get("bins", 25),
          "controls": config.get("controls", 50)}
    kw.update(mutate)
    return ref.gene_score(x, up, down, method.partition(".")[2], rows=rows, **kw)


def agrees(got, want, rule):
    """The design's classes: ``zscore_mean`` and ``control_adjusted`` within 1e-6 relative, NaN in the same cells; the others identical."""
    got, want = np.asarray(got), np.asarray(want)
    if got.shape != want.shape or got.dtype != np.float32 or not np.array_equal(np.isnan(got), np.isnan(want)):
        return False
    if rule not in LOOSE:
        return bool(np.array_equal(got, want, equal_nan=True))
    scale = float(np.nanmax(np.abs(want))) if np.isfinite(want).any() else 1.0
    return bool(np.allclose(got, want, rtol=RTOL, atol=RTOL * scale, equal_nan=True))


def evaluator(rule):
    return EVALUATORS.get(rule) or (lambda ctx, node_id, node, step: {})


def called(path, document, panel, aspect, rows=None):
    """What the function of the node ``<panel>#<aspect>`` returns (its rule's, with ``rows`` the cells shown), after the nodes it reads."""
    spec = build(document, dataset=nh.DATASET)
    ctx = ev.Context(spec, document, lambda: (get_reader(path), path), time.monotonic)
    ctx.rows = rows
    out = None
    for aspect_ in ("genes", "score"):
        node_id = f"{panel}#{aspect_}"
        node = spec["nodes"][node_id]
        for step in node["steps"]:
            rule_id = step["rule"].partition("@")[0]
            out = evaluator(rule_id)(ctx, node_id, node, step)
            ctx.raw.setdefault(node_id, {})[rule_id] = out
        if aspect_ == aspect:
            return out
    raise AssertionError(aspect)


# ------------------------------------------------------------------------------------------------ the score

@pytest.mark.parametrize("panel,rule", _panels())
def test_score_equals_the_reference(path, data, panel, rule):
    got = called(path, DOCUMENT, panel, "score").get("score")
    want = expected(data, panel, rule)
    assert got is not None and want is not None, f"{rule}: no score (got {got!r})"
    assert agrees(got, want, rule), f"{rule}: the score is not the reference's"


@pytest.mark.parametrize("panel,rule", _panels())
def test_score_of_the_cells_shown(path, data, panel, rule):
    """With a subset the score is of those cells, the genes' mean and SD still those of the whole dataset."""
    got = called(path, DOCUMENT, panel, "score", rows=SUBSET_ROWS).get("score")
    want = expected(data, panel, rule, rows=SUBSET_ROWS)
    assert got is not None and want is not None and len(got) == len(SUBSET_ROWS), f"{rule}: no score for the shown cells"
    assert agrees(got, want, rule), f"{rule}: the score of the shown cells is not the reference's"


def test_the_answer_holds_the_score(answer, data):
    """Through ``evaluate``: the answer holds the score as its kind says (a hash for float32 cells; min and max where the output is approx)."""
    rules = facts.rules()
    for panel, rule in _panels():
        out = rules[rule]["outputs"]["score"]
        got = nh.number(answer, f"{panel}#score", rule, "score")
        want = expected(data, panel, rule)
        assert got.get("by") == "server", f"{panel}: {got}"
        if out.get("approx"):
            summary = nh.held(out["kind"], want, approx=True)["value"]
            assert got["value"]["n"] == summary["n"], panel
            for k in ("min", "max"):
                assert got["value"][k] == pytest.approx(summary[k], rel=RTOL, abs=1e-9), f"{panel} {k}"
        else:
            assert got == nh.held(out["kind"], want), f"{panel}: the hash of the score"


def test_every_declared_server_output_is_held(answer):
    """(b) Each output a rule of the family declares by ``server`` has a number in the answer, or says why."""
    rules = facts.rules()
    for panel, rule in _panels():
        for name, out in rules[rule]["outputs"].items():
            if out.get("by", "server") != "server":
                continue
            got = nh.number(answer, f"{panel}#score", rule, name)
            assert got.get("value") is not None or got.get("why") not in (None, "no_reference"), f"{panel} {rule} {name}: {got}"
    for panel in {p for p, _ in _panels()}:
        for name in rules["signature.genes"]["outputs"]:
            got = nh.number(answer, f"{panel}#genes", "signature.genes", name)
            assert got.get("value") is not None or got.get("why") not in (None, "no_reference"), f"{panel} {name}: {got}"


def test_genes_found_and_controls_used(answer, data):
    for panel, rule in _panels():
        up, down, found, *_ = _resolved(_config(panel))
        assert nh.number(answer, f"{panel}#score", rule, "genes_found") == nh.held("int", len(found)), panel
        if rule == "score.control_adjusted":
            stat = ref.detection_rate(data.x)
            config = _config(panel)
            made = sum(len(ref.control_genes(stat, cols, config.get("seed") or 0, config["bins"], config["controls"])) for cols in (up, down) if cols)
            assert nh.number(answer, f"{panel}#score", rule, "controls_used") == nh.held("int", made), panel


def test_a_signature_that_cannot_be_scored_is_refused(path):
    """The product's own refusals, with its word: down genes on a sum, no gene of the signature in the store, a constant gene alone."""
    doc = cs.panel_set("refused", {
        "gene-signature-a": cs.signature("gene-signature-a", UP, DOWN, method="sum"),
        "gene-signature-b": cs.signature("gene-signature-b", ["no_such_gene"]),
        "gene-signature-c": cs.signature("gene-signature-c", [CONSTANT])})
    answer = nh.run(doc, path)
    for panel, rule, reason in (("a", "score.sum", "method_no_down"), ("b", "score.zscore_mean", "no_gene_present"),
                                ("c", "score.zscore_mean", "no_usable_gene")):
        got = nh.number(answer, f"gene-signature-{panel}#score", rule, "score")
        assert got.get("why") == "refused" and got.get("reason") == reason, f"{panel}: {got}"


def test_a_score_whose_genes_were_not_made_is_not_ok(path):
    spec = build(DOCUMENT, dataset=nh.DATASET)
    ctx = ev.Context(spec, DOCUMENT, lambda: (get_reader(path), path), time.monotonic)
    node = spec["nodes"]["gene-signature-zs#score"]
    fn = EVALUATORS.get("score.zscore_mean")
    assert fn is not None, "no evaluator for score.zscore_mean"
    with pytest.raises(ev.Refused) as caught:
        fn(ctx, "gene-signature-zs#score", node, node["steps"][0])
    assert caught.value.reason == "input_not_ok"


# ------------------------------------------------------------------------------------------------ signature.genes

def test_genes_found_missing_duplicated(answer):
    for panel in sorted({p for p, _ in _panels()}):
        *_, found, missing, duplicated = _resolved(_config(panel))
        for name, value in (("found", len(found)), ("missing", len(missing)), ("duplicated", len(duplicated))):
            assert nh.number(answer, f"{panel}#genes", "signature.genes", name) == nh.held("int", value), f"{panel} {name}"
    assert nh.number(answer, "gene-signature-zs#genes", "signature.genes", "missing")["value"] == 1


def test_genes_on_both_sides_count_as_up(path):
    doc = cs.panel_set("both", {"gene-signature-a": cs.signature("gene-signature-a", UP, [*DOWN, UP[0]], clip=3)})
    answer = nh.run(doc, path)
    found = ref.resolve_genes(st.GENES, UP, [*DOWN, UP[0]])[0]
    assert nh.number(answer, "gene-signature-a#genes", "signature.genes", "found") == nh.held("int", len(found))


def test_the_family_holds_every_rule_it_can():
    """No rule of the family is silently missing: each of the seven is evaluated (or named in the report with its reason)."""
    assert sorted(EVALUATORS.keys() & {"signature.genes", *RULES}) == sorted({"signature.genes", *RULES})


# ------------------------------------------------------------------------------------------------ mutations

def _mutated_score(path, panel, **patch):
    return called(path, DOCUMENT, panel, "score", rows=patch.pop("rows", None)).get("score")


def test_mutation_the_subset_left_out(path, monkeypatch):
    """The function ignores the cells shown: the score has every cell, not the shown ones (the test of the shown cells sees it by length)."""
    monkeypatch.setattr(family, "_shown", lambda ctx: None, raising=False)
    got = _mutated_score(path, "gene-signature-zs", rows=SUBSET_ROWS)
    assert got is not None and len(got) != len(SUBSET_ROWS)


@pytest.mark.parametrize("panel,rule,key,wrong", [
    ("gene-signature-ca", "score.control_adjusted", "seed", None),         # the controls' seed is not sent
    ("gene-signature-zs", "score.zscore_mean", "clip", 10),                # the clip is not sent
    ("gene-signature-zside", "score.zscore_mean", "down_weight", "gene")])
def test_mutation_a_parameter_not_mapped(path, data, monkeypatch, panel, rule, key, wrong):
    real = getattr(family, "_page_recipe", lambda *a, **k: {})
    monkeypatch.setattr(family, "_page_recipe", lambda *a, **k: {**real(*a, **k), key: wrong}, raising=False)
    got = _mutated_score(path, panel)
    assert got is not None and not agrees(got, expected(data, panel, rule), rule)


def test_mutation_the_wrong_signature_read(answer, path, monkeypatch):
    """The names are read from another signature's configuration: the counts of ``gene-signature-zs`` (one name not in the store) are not its own."""
    other = _config("gene-signature-mean")
    monkeypatch.setattr(family, "_config_of", lambda ctx, node: other, raising=False)
    fresh = nh.run(DOCUMENT, path)
    assert nh.number(fresh, "gene-signature-zs#genes", "signature.genes", "missing") != nh.number(answer, "gene-signature-zs#genes", "signature.genes", "missing")


# the three mutations of the product's own math: the comparison must see each of them on the shown cells

def _reference_variant(data, panel, rows, variant):
    """The z-score mean of ``panel`` with one wrong step: mu over the shown cells, ddof 1, or the clip before the centring."""
    config = _config(panel)
    up, down, *_ = _resolved(config)
    clip = config["clip"]
    shown = np.asarray(rows)

    def side(cols):
        total, count = np.zeros(len(shown)), np.zeros(len(shown))
        for col in cols:
            v = data.x[:, col].astype(np.float64)
            finite = np.isfinite(v)
            if variant == "shown":
                mean, sd = v[shown][np.isfinite(v[shown])].mean(), v[shown][np.isfinite(v[shown])].std()
            else:
                mean, sd = v[finite].mean(), v[finite].std(ddof=1 if variant == "ddof1" else 0)
            if variant == "clip_first":
                t = (np.clip(v, -clip, clip) - mean) / sd
            else:
                t = np.clip((v - mean) / sd, -clip, clip)
            t = t[shown]
            total += np.where(np.isfinite(t), t, 0.0)
            count += np.isfinite(t)
        return total, count
    (su, nu), (sd_, nd) = side(up), side(down)
    return ((su - sd_) / np.maximum(nu + nd, 1)).astype(np.float32)


def test_the_variant_without_a_mutation_is_the_score(path, data):
    """The control of the three below: the hand-made computation with no wrong step agrees, so a disagreement is the step's."""
    got = called(path, DOCUMENT, "gene-signature-zs", "score", rows=SUBSET_ROWS).get("score")
    assert got is not None, "no score"
    with np.errstate(all="ignore"):
        right = _reference_variant(data, "gene-signature-zs", SUBSET_ROWS, "none")
    assert agrees(got, right, "score.zscore_mean")


@pytest.mark.parametrize("variant", ["shown", "ddof1", "clip_first"])
def test_mutation_of_the_math_is_seen(path, data, variant):
    got = called(path, DOCUMENT, "gene-signature-zs", "score", rows=SUBSET_ROWS).get("score")
    assert got is not None, "no score"
    with np.errstate(all="ignore"):
        wrong = _reference_variant(data, "gene-signature-zs", SUBSET_ROWS, variant)
    assert not agrees(got, wrong, "score.zscore_mean"), f"the comparison does not see {variant}"


def test_genes_missing_counts_the_down_names_too(path):
    """A down name absent from the store is missing as an up name is; held to the reference resolver (one missing on each side)."""
    up, down = [*UP, "no_such_up"], [*DOWN, "no_such_down"]
    doc = cs.panel_set("down-missing", {"gene-signature-a": cs.signature("gene-signature-a", up, down, clip=3)})
    answer = nh.run(doc, path)
    found, missing, duplicated = ref.resolve_genes(st.GENES, up, down)
    assert len(missing) == 2
    assert nh.number(answer, "gene-signature-a#genes", "signature.genes", "missing") == nh.held("int", 2)
    assert nh.number(answer, "gene-signature-a#genes", "signature.genes", "found") == nh.held("int", len(found))


def test_mutation_missing_counted_on_up_names_only_is_seen(path, monkeypatch):
    """The mutation of the review: ``missing`` without the down names (the plan's own ``missing_down``) fails the test above."""
    real = family._planned

    def planned(ctx, body):
        plan = real(ctx, body)
        return type("P", (), {"__getattr__": lambda self, k: getattr(plan, k),
                              "missing": [n for n in plan.missing if n not in set(plan.missing_down)]})()
    monkeypatch.setattr(family, "_planned", planned)
    with pytest.raises(AssertionError):
        test_genes_missing_counts_the_down_names_too(path)


def test_a_score_that_needs_a_confirmation_is_refused_with_the_products_word(path, monkeypatch):
    """The product answers ``confirmation_required`` for the middle tier, ``score_too_expensive`` for the top one; the evaluator says the same."""
    spec = build(DOCUMENT, dataset=nh.DATASET)
    ctx = ev.Context(spec, DOCUMENT, lambda: (get_reader(path), path), time.monotonic)
    real = family.gene_score.plan
    body = family._page_recipe(_config("gene-signature-zs"), "zscore_mean")
    for tier, word in (("confirm", "confirmation_required"), ("refused", "score_too_expensive")):
        def plan(reader, dataset_path, recipe, tier=tier):
            made = real(reader, dataset_path, recipe)
            made.tier = tier
            return made
        monkeypatch.setattr(family.gene_score, "plan", plan)
        with pytest.raises(ev.Refused) as caught:
            family._planned(ctx, body)
        assert caught.value.reason == word, tier
