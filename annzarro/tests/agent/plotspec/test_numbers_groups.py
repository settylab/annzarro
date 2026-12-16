"""The numbers of ``groups.build`` (evaluator family ``groups``): the groups of a Cell Grouping, from the product's own functions.

What each test holds the evaluator to. The expected value is made INDEPENDENTLY: a request body written by hand in this file (never through
``requests.py``), the product run in process (``cell_groups.parse_request``, ``group_features.plan``, ``compute`` with its grouping event),
the codes narrowed from ``uint8``/``uint16`` (255/65535 in no group) to ``int32`` with -1 by hand, a group's name made by hand (its key's level
ids, a category's ``c:`` dropped, joined by `` | ``). Integers, names and orders are identical; the codes are compared as the answer holds them
(``numbers_helpers.held``: a hash).

Cases: ``grouping_mixed`` and ``embedding_masked`` through ``evaluate`` (the whole path), and documents of this file through the function
(``call``: a context whose ``rows`` and ``raw`` the test sets: a subset, a table's rows, ``groups.build`` of a node that is not a grouping).
The reference ``group_cells`` is held to the product on the fixture store (second party), with its mutations.
"""
import logging
import pathlib
import time

import numpy as np
import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec import requests as rq
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluators import groups as G
from annzarro.agent.plotspec.reference import groups as R
from annzarro.core import cell_groups as cg
from annzarro.core import get_reader
from annzarro.core import group_features as gf
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

SEP = " | "
RULE = "groups.build"
KINDS = {"groups": "text[]", "sizes": "int[]", "cells_grouped": "int", "codes": "cells:int32", "n_small": "int", "n_small_cells": "int"}
BINNED = {"method": "equal_width", "bins": 3, "zero_bin": True, "outside": "clamp", "edges_from": "all"}
SIGNATURE_RECIPE = {"genes": st.SIGNATURE["up"], "method": "zscore_mean", "input": "X", "version": 1}


@pytest.fixture(autouse=True)
def _quiet_readers():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("plotspec") / "store.zarr")


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


def case_of(name):
    return next(c for c in cs.CASES if c["name"] == name)


# --------------------------------------------------------------------------------------------------------------
# What the product says (a request body by hand)
# --------------------------------------------------------------------------------------------------------------


def product(path, body, rows=None):
    """The ``GroupingResult`` of the body: the product's route in process (plan, compute, the grouping event)."""
    parsed = cg.parse_request({"shape": "grouping", "want": {"codes": True}, **body})
    plan = gf.plan(get_reader(str(path)), str(path), parsed)
    for kind, payload in gf.compute(plan, None if rows is None else np.asarray(rows, dtype=np.int64), grouping_event=True):
        if kind == "grouping":
            return payload
    raise AssertionError("no grouping event")


def level_name(level_id):
    return level_id[2:] if level_id.startswith("c:") else level_id


def expected_of(result):
    """The six outputs of the product's result as the rule declares them."""
    none = np.iinfo(result.codes.dtype).max
    return {"groups": [SEP.join(level_name(i) for i in g["key"]) for g in result.groups], "sizes": [g["n"] for g in result.groups],
            "cells_grouped": result.n_grouped, "codes": np.where(result.codes == none, -1, result.codes.astype(np.int64)).astype(np.int32),
            "n_small": result.small["n_small"], "n_small_cells": result.small["n_cells"]}


def same(out, expected):
    """Each output of ``expected`` is in ``out`` and equal; a missing output is None, which is not equal."""
    for name, want in expected.items():
        got = out.get(name)
        assert got is not None, f"{name}: the evaluator gave nothing"
        if name == "codes":
            assert np.asarray(got).dtype == np.int32, f"codes are {np.asarray(got).dtype}"
            assert np.array_equal(got, want), "codes differ"
        else:
            assert list(got) == list(want) if isinstance(want, list) else got == want, f"{name}: {got!r} is not {want!r}"


def obs_part(key, **extra):
    return {"source": {"type": "obs", "key": key}, **extra}


def binned_part(key):
    return {"source": {"type": "obs", "key": key}, "rest": "exclude", "binning": dict(BINNED)}


MIXED_BODY = {"partitionings": [obs_part("rare"), binned_part("measure")], "small": {"threshold": 10, "mode": "collect"}}
MASKED_BODY = {"partitionings": [obs_part("levels70"), obs_part("with_na")], "small": {"threshold": 10, "mode": "keep"}}


# --------------------------------------------------------------------------------------------------------------
# Calling the function on a context of the test's own
# --------------------------------------------------------------------------------------------------------------


def panel_document(configs, subset=None):
    """A panel set of ``configs`` and a plot coloured by ``cell-grouping-a``: a grouping nothing reads has no ``groups`` element."""
    plot = {"cell-plot-z": {"id": "cell-plot-z", **cs.umap(color={"type": "cell-group", "key": "cell-grouping-a"})}}
    return cs.panel_set("numbers-groups", {**configs, **plot}, subset)


def grouping_document(partitionings, small=None, **extra):
    config = {"id": "cell-grouping-a", "version": 1, "partitionings": partitionings, **({"small": small} if small else {}), **extra}
    return panel_document({"cell-grouping-a": config})


def call(document, path, node_id="cell-grouping-a#groups", rows=None, raw=None, rule_id=RULE):
    """What the function of ``groups.build`` returns for ``node_id`` of the document (``{}`` while the family has no function)."""
    spec = build(document, dataset=nh.DATASET)
    ctx = ev.Context(spec, document, lambda: (get_reader(str(path)), str(path)), time.monotonic)
    ctx.rows = None if rows is None else np.asarray(rows, dtype=np.int64)
    for node, rules in (raw or {}).items():
        ctx.raw[node] = rules
    node = spec["nodes"][node_id]
    step = next(s for s in node["steps"] if s["rule"].split("@")[0] == rule_id)
    fn = G.EVALUATORS.get(rule_id)
    return fn(ctx, node_id, node, step) if fn else {}


# --------------------------------------------------------------------------------------------------------------
# Through the whole path: the two cases
# --------------------------------------------------------------------------------------------------------------


def check_case(path, name, node_id, body):
    answer = nh.run(case_of(name)["document"], path)
    expected = expected_of(product(path, body))
    for output, kind in KINDS.items():
        assert nh.number(answer, node_id, RULE, output) == nh.held(kind, expected[output]), f"{name} {output}"
    return answer


def test_grouping_mixed_the_groups_of_a_categorical_and_a_binned_factor(path):
    answer = check_case(path, "grouping_mixed", "cell-grouping-a#groups", MIXED_BODY)
    # the case's own claims: small groups are collected, cells (NaN, infinite) are in no group
    sizes = nh.number(answer, "cell-grouping-a#groups", RULE, "sizes")["value"]
    groups = nh.number(answer, "cell-grouping-a#groups", RULE, "groups")["value"]
    assert groups[-1] == "@small" and sizes[-1] == 1
    assert nh.number(answer, "cell-grouping-a#groups", RULE, "cells_grouped")["value"] < st.N_OBS


def test_embedding_masked_the_grouping_of_two_factors(path):
    answer = check_case(path, "embedding_masked", "cell-grouping-b#groups", MASKED_BODY)
    groups = nh.number(answer, "cell-grouping-b#groups", RULE, "groups")
    assert groups["value"] is not None and groups["by"] == "server"        # 280 groups: the answer cuts the list, the hash is of all


def test_the_answer_holds_every_output_the_rule_declares(path):
    answer = nh.run(case_of("grouping_mixed")["document"], path)
    made = answer["nodes"]["cell-grouping-a#groups"]["numbers"]
    key = next(k for k in made if k.startswith(RULE))
    assert set(made[key]) >= set(KINDS)
    for output in KINDS:
        assert made[key][output].get("by") == "server", f"{output}: {made[key][output]}"


def test_a_factor_step_of_the_rule_holds_no_numbers(path):
    """The step of ``groups.build`` in a factor element carries the factor's own params (``rest``, levels): the groups are the grouping's, so
    each output there says ``not_computed`` and none is a number given by the server."""
    answer = nh.run(case_of("grouping_mixed")["document"], path)
    for node in ("cell-grouping-a#factor:0", "cell-grouping-a#factor:1"):
        held = [out for k, outs in answer["nodes"][node].get("numbers", {}).items() if k.startswith(RULE) for out in outs.values()]
        assert all(out.get("by") != "server" and out.get("why") == "not_computed" for out in held), node
    # and the step does exist there: the test would pass on a spec without it
    assert any(s["rule"].startswith(RULE) for s in answer["nodes"]["cell-grouping-a#factor:1"]["steps"])


def test_the_function_of_a_factor_gives_nothing(path):
    assert G.EVALUATORS.get(RULE) is not None, "the family has no function for groups.build"
    assert call(case_of("grouping_mixed")["document"], path, node_id="cell-grouping-a#factor:1") == {}


# --------------------------------------------------------------------------------------------------------------
# The subset, the small groups
# --------------------------------------------------------------------------------------------------------------


def check_subset(path):
    rows = st.fixture_subset()
    document = case_of("grouping_mixed")["document"]
    expected = expected_of(product(path, MIXED_BODY, rows))
    out = call(document, path, rows=rows)
    same(out, expected)
    assert np.asarray(out.get("codes")).size == rows.size
    full = expected_of(product(path, MIXED_BODY))
    assert expected["cells_grouped"] != full["cells_grouped"]            # the subset changes the answer: the test sees it left out


def test_the_groups_of_the_cells_shown(path):
    check_subset(path)


SMALL = [("keep", 10), ("collect", 10), ("hide", 10), ("collect", 468), ("collect", 469), ("hide", 469), ("hide", 468)]


def check_small(path, mode, threshold):
    """A threshold on a group's own size (``c:group_c | bin:0`` has 468 cells): fewer cells is small, equal is not."""
    body = {"partitionings": [obs_part("rare"), binned_part("measure")], "small": {"threshold": threshold, "mode": mode}}
    document = grouping_document(body["partitionings"], body["small"])
    expected = expected_of(product(path, body))
    same(call(document, path), expected)
    return expected


@pytest.mark.parametrize("mode,threshold", SMALL)
def test_small_groups_in_each_mode(path, mode, threshold):
    expected = check_small(path, mode, threshold)
    if (mode, threshold) == ("collect", 468):
        assert "group_c | bin:0" in expected["groups"] and 468 in expected["sizes"]        # equal to the threshold: kept
    if (mode, threshold) == ("collect", 469):
        assert "group_c | bin:0" not in expected["groups"] and expected["groups"][-1] == "@small"


def test_hide_leaves_the_cells_of_small_groups_in_no_group(path):
    out = call(grouping_document(MIXED_BODY["partitionings"], {"threshold": 469, "mode": "hide"}), path)
    assert out.get("codes") is not None, "the evaluator gave nothing"
    codes = np.asarray(out["codes"])
    assert out["cells_grouped"] == int((codes >= 0).sum()) and "@small" not in out["groups"]
    assert codes.dtype == np.int32 and codes.min() == -1


# --------------------------------------------------------------------------------------------------------------
# The sources of a factor
# --------------------------------------------------------------------------------------------------------------


def rows_of_population(data, value, shown=None):
    population = data.obs["population"].to_numpy()
    population = population if shown is None else population[shown]
    return np.flatnonzero(population == value).astype(np.int64)


def bitset(length, rows):
    import base64
    flags = np.zeros(length, dtype=bool)
    flags[rows] = True
    return {"encoding": "bitset-base64", "length": length, "data": base64.b64encode(np.packbits(flags, bitorder="little").tobytes()).decode("ascii")}


def table_node(spec, panel):
    return next(n for n, node in spec["nodes"].items() if node.get("panel") == panel and any(s["rule"].startswith("table.filter") for s in node["steps"]))


@pytest.mark.parametrize("shown", [False, True])
def test_a_factor_from_a_table_the_rows_passing(path, data, shown):
    document = case_of("linked_panels")["document"]
    rows = st.fixture_subset() if shown else None
    passing = rows_of_population(data, "group_b", rows)
    n = st.N_OBS if rows is None else rows.size
    body = {"partitionings": [{"source": {"type": "table", "ref": "s0", "key": "cell-table-a"}}, obs_part("population")],
            "sets": {"s0": bitset(n, passing)}, "small": {"threshold": 10, "mode": "keep"}}
    expected = expected_of(product(path, body, rows))
    raw = {table_node(build(document, dataset=nh.DATASET), "cell-table-a"): {"table.filter": {"passing": int(passing.size), "rows": passing}}}
    out = call(document, path, node_id="cell-grouping-b#groups", rows=rows, raw=raw)
    same(out, expected)
    assert expected["cells_grouped"] == n and expected["groups"] == ["@in | group_b", "@out | group_a", "@out | group_c"]


def test_a_table_that_was_not_evaluated_is_refused(path):
    document = case_of("linked_panels")["document"]
    with pytest.raises(ev.Refused) as e:
        call(document, path, node_id="cell-grouping-b#groups")
    assert e.value.reason == "input_not_ok"


def test_a_factor_from_a_signature_score(path):
    configs = {"gene-signature-a": cs.signature("gene-signature-a", st.SIGNATURE["up"]),
               "cell-grouping-a": {"id": "cell-grouping-a", "version": 1, "partitionings": [
                   {"source": {"type": "gene-score", "key": "gene-signature-a", "column": "zscore_mean", "layer": "X"},
                    "binning": {"method": "equal_count", "bins": 3}}, obs_part("population")]}}
    document = panel_document(configs)
    body = {"partitionings": [{"source": {"type": "gene-score", "key": "gene-signature-a", "column": "zscore_mean", "layer": "X", "recipe": SIGNATURE_RECIPE},
                               "binning": {"method": "equal_count", "bins": 3, "outside": "clamp", "edges_from": "all"}}, obs_part("population")]}
    rows = st.fixture_subset()
    same(call(document, path, rows=rows), expected_of(product(path, body, rows)))
    same(call(document, path), expected_of(product(path, body)))


def test_a_factor_from_another_grouping(path):
    inner = {"id": "cell-grouping-g", "version": 1, "partitionings": [obs_part("population", unticked=["c:group_c"])]}
    configs = {"cell-grouping-g": inner,
               "cell-grouping-a": {"id": "cell-grouping-a", "version": 1, "partitionings": [{"source": {"type": "cell-group", "key": "cell-grouping-g"}}, obs_part("rare")]}}
    document = panel_document(configs)
    body = {"partitionings": [{"source": {"type": "cell-group", "key": "cell-grouping-g", "recipe": {
        "partitionings": [obs_part("population", unticked=["c:group_c"])], "small": {"threshold": 10, "mode": "keep"}}}}, obs_part("rare")]}
    rows = st.fixture_subset()
    same(call(document, path, rows=rows), expected_of(product(path, body, rows)))


def test_a_grouping_the_product_would_refuse_is_refused(path):
    document = grouping_document([obs_part("levels300"), obs_part("levels70")])
    assert G.EVALUATORS.get(RULE) is not None, "the family has no function for groups.build"
    with pytest.raises(ev.Refused) as e:
        call(document, path)
    assert e.value.reason
    answer = nh.run(document, path)
    assert nh.holder(answer, "cell-grouping-a#groups")["numbers"][next(k for k in nh.holder(answer, "cell-grouping-a#groups")["numbers"])]["codes"]["why"] == "refused"


# --------------------------------------------------------------------------------------------------------------
# The reference held to the product on the fixture store (second party)
# --------------------------------------------------------------------------------------------------------------


def factor_input(path, part, rows=None):
    """``(codes, level names)`` of one factor: the product's own level of each cell shown (-1: in no level) and the levels it lists."""
    res = product(path, {"partitionings": [part], "small": {"threshold": 1, "mode": "keep"}}, rows)
    assert res.refused is None, res.refused
    ids = [lv["id"] for lv in res.partitionings[0]["levels"]]
    none = np.iinfo(res.codes.dtype).max
    of_group = np.asarray([ids.index(g["key"][0]) for g in res.groups] + [-1], dtype=np.int64)
    return of_group[np.where(res.codes == none, len(res.groups), res.codes)], [level_name(i) for i in ids]


def reference_of(path, body, rows=None, module=R):
    pairs = [factor_input(path, p, rows) for p in body["partitionings"]]
    return module.group_cells([c for c, _ in pairs], [n for _, n in pairs], small=body["small"], separator=SEP)


def reference_difference(path, body, rows=None, module=R):
    """None where the reference gives what the product does, else the output that differs."""
    got = reference_of(path, body, rows, module)
    want = expected_of(product(path, body, rows))
    for name in ("groups", "sizes", "cells_grouped", "n_small", "n_small_cells"):
        if got[name] != want[name]:
            return name
    return None if np.array_equal(got["codes"], want["codes"]) else "codes"


SECOND_PARTY = {
    "mixed": MIXED_BODY, "masked": MASKED_BODY,
    "hide": {"partitionings": MIXED_BODY["partitionings"], "small": {"threshold": 469, "mode": "hide"}},
    "collect at the size": {"partitionings": MIXED_BODY["partitionings"], "small": {"threshold": 468, "mode": "collect"}},
}


@pytest.mark.parametrize("name", list(SECOND_PARTY))
@pytest.mark.parametrize("shown", [False, True])
def test_the_reference_equals_the_product_on_the_fixture_store(path, name, shown):
    rows = st.fixture_subset() if shown else None
    assert reference_difference(path, SECOND_PARTY[name], rows) is None


def mutant(old, new):
    source = pathlib.Path(R.__file__).read_text()
    assert source.count(old) == 1, f"{old!r} is in groups.py {source.count(old)} times"
    source = source.replace(old, new).replace("from . import rule", "rule = lambda *a: (lambda f: f)")
    namespace = {"__name__": "mutant"}
    exec(compile(source, "mutant_groups.py", "exec"), namespace)

    class Module:
        group_cells = staticmethod(namespace["group_cells"])
    return Module


REFERENCE_MUTATIONS = {
    "the last axis slowest": ("slots, inverse, counts = np.unique(joint, axis=0, return_inverse=True, return_counts=True)",
                              "slots, inverse, counts = np.unique(joint[:, ::-1], axis=0, return_inverse=True, return_counts=True)\n        slots = slots[:, ::-1]", "mixed"),
    "a small group is at or under the threshold": ("is_small = counts < threshold", "is_small = counts <= threshold", "collect at the size"),
}


@pytest.mark.parametrize("mutation", list(REFERENCE_MUTATIONS))
def test_a_mutation_of_the_reference_fails_the_comparison(path, mutation):
    old, new, case = REFERENCE_MUTATIONS[mutation]
    assert reference_difference(path, SECOND_PARTY[case], None, mutant(old, new)) is not None


# --------------------------------------------------------------------------------------------------------------
# One mutation of the evaluator, which must fail a test
# --------------------------------------------------------------------------------------------------------------


def test_the_subset_left_out_fails(path, monkeypatch):
    check_subset(path)
    monkeypatch.setattr(G, "_shown_rows", lambda ctx: None)
    with pytest.raises(AssertionError):
        check_subset(path)


def test_a_threshold_off_by_one_fails(path, monkeypatch):
    check_small(path, "collect", 468)
    real = rq.grouping_request

    def bumped(config, ctx):
        body = real(config, ctx)
        body["small"] = {**body["small"], "threshold": body["small"]["threshold"] + 1}
        return body
    monkeypatch.setattr(G.requests, "grouping_request", bumped)
    with pytest.raises(AssertionError):
        check_small(path, "collect", 468)


def test_codes_left_as_the_product_narrows_them_fail(path, monkeypatch):
    """The product's 255 for a cell in no group is not -1: a function that passes the codes through fails the case that has such cells."""
    check_case(path, "grouping_mixed", "cell-grouping-a#groups", MIXED_BODY)
    monkeypatch.setattr(G, "_int32_codes", lambda codes: np.asarray(codes).astype(np.int32))
    with pytest.raises(AssertionError):
        check_case(path, "grouping_mixed", "cell-grouping-a#groups", MIXED_BODY)


def test_the_small_groups_are_counted_in_every_mode_and_equal_the_reference(path):
    """n_small and n_small_cells: the groups under the threshold and their cells, whatever the mode; the second party holds the same."""
    for mode, threshold in SMALL:
        body = {"partitionings": MIXED_BODY["partitionings"], "small": {"threshold": threshold, "mode": mode}}
        out = call(grouping_document(body["partitionings"], body["small"]), path)
        want = reference_of(path, body)
        assert (out.get("n_small"), out.get("n_small_cells")) == (want["n_small"], want["n_small_cells"]), (mode, threshold)
    assert want["n_small"] > 0 and want["n_small_cells"] > want["n_small"]                  # the case counts something


def test_the_small_group_counts_swapped_or_left_out_fail(path, monkeypatch):
    """check_small holds n_small and n_small_cells to the product: a function that returns the groups' count for the cells, or none, fails."""
    check_small(path, "hide", 469)
    real = G.groups_build

    def swapped(ctx, node_id, node, step):
        out = real(ctx, node_id, node, step)
        out["n_small_cells"] = out["n_small"]
        return out

    def left_out(ctx, node_id, node, step):
        out = real(ctx, node_id, node, step)
        del out["n_small"]
        return out
    for wrong in (swapped, left_out):
        monkeypatch.setitem(G.EVALUATORS, "groups.build", wrong)
        with pytest.raises(AssertionError):
            check_small(path, "hide", 469)
