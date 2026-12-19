"""The walk's own guarantees on the cells shown (design-0100-plot-spec.md 11.2): a refused subset, a stored part, a missing number and a failing function.

A subset the product refuses is replaced by the default for the dataset, as the page does (data-manager.js ``_resolveSubset``), and ``view.subset``
says so. The cells shown are never "every cell" by omission: reading them before the subset ran is an error.
"""
import copy
import json

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluate import Context, evaluate
from annzarro.agent.plotspec.evaluators import EVALUATORS
from annzarro.core import get_reader
from annzarro.core import subset as cell_subset
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

BAD = {"n": 3000, "seed": 7, "where": [{"col": "no_such_column", "op": "in", "values": ["x"]}]}


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("numbers_core") / "store.zarr")


def document(subset):
    doc = copy.deepcopy(next(c for c in cs.CASES if c["name"] == "embedding_gene")["document"])
    doc["view"]["subset"] = subset
    return doc


def opener(path):
    return lambda: (get_reader(str(path)), str(path))


def run(doc, path, **kw):
    spec = build(doc, dataset=nh.DATASET)
    spec["order"] = [n for n in spec["order"] if n in spec["nodes"] or n == "view#subset"]
    kw.setdefault("strict", True)
    return evaluate(spec, doc, opener(path), values_setting=True, grant_tick=True, **kw)


def auto_rows(path, threshold, size):
    old = cell_subset.DEFAULT_THRESHOLD, cell_subset.DEFAULT_SIZE
    cell_subset.DEFAULT_THRESHOLD, cell_subset.DEFAULT_SIZE = threshold, size
    try:
        return cell_subset.resolve(get_reader(str(path)), str(path), "auto", None)
    finally:
        cell_subset.DEFAULT_THRESHOLD, cell_subset.DEFAULT_SIZE = old


# ------------------------------------------------------------------------------------------------ a refused subset

def test_a_refused_subset_is_replaced_by_the_default_the_page_shows_and_the_subset_says_so(path):
    answer = run(document(BAD), path, site={"subset_threshold": 5000, "subset_size": 3000})
    assert nh.number(answer, "view#subset", "subset.rank", "taken")["why"] == "refused"
    assert answer["view"]["subset"]["fallback"] == {"to": "auto", "n": 3000}
    shown = nh.number(answer, "cell-plot-a#draw", "draw.order", "order")
    assert shown.get("by") == "server" and shown["value"]["n"] == 3000, shown


def test_a_refused_subset_on_a_store_below_the_threshold_falls_back_to_every_cell_and_says_so(path):
    answer = run(document(BAD), path)
    assert answer["view"]["subset"]["fallback"] == {"to": "auto", "n": None}
    assert nh.number(answer, "cell-plot-a#draw", "draw.order", "order")["value"]["n"] == st.N_OBS


def test_a_subset_that_resolves_carries_no_fallback(path):
    assert "fallback" not in run(document({"n": 3000, "seed": 7}), path)["view"]["subset"]


def test_a_failing_subset_function_is_replaced_by_the_default_too(path, monkeypatch):
    def broken(ctx, nid, node, step):
        raise RuntimeError("the function broke")
    monkeypatch.setitem(EVALUATORS, "subset.rank", broken)
    answer = run(document({"n": 3000, "seed": 7}), path, strict=False, site={"subset_threshold": 5000, "subset_size": 2500})
    assert answer["view"]["subset"]["fallback"] == {"to": "auto", "n": 2500}
    assert nh.number(answer, "cell-plot-a#draw", "draw.order", "order")["value"]["n"] == 2500


def test_when_not_even_the_default_resolves_no_later_number_is_given_over_the_cells(path, monkeypatch):
    from annzarro.agent.plotspec.evaluators import subset as subset_evaluator

    def none(ctx):
        raise ev.Refused("unavailable", "no default")
    monkeypatch.setattr(subset_evaluator, "auto_rows", none)
    answer = run(document(BAD), path)
    assert answer["view"]["subset"]["fallback"] == {"to": "auto", "failed": True}
    shown = nh.number(answer, "cell-plot-a#draw", "draw.order", "order")
    assert shown["value"] is None and shown["why"] == "refused" and shown["reason"] == "subset_not_resolved"


# ------------------------------------------------------------------------------------------------ the cells shown are set before they are read

def test_the_cells_shown_are_not_every_cell_until_the_subset_has_run():
    ctx = Context({}, {}, lambda: None, None)
    with pytest.raises(RuntimeError, match="view#subset"):
        ctx.rows
    ctx.rows = None
    assert ctx.rows is None


def test_an_element_read_with_no_subset_in_the_walk_fails_loudly_and_is_never_a_number_of_every_cell(path):
    doc = document({"n": 3000, "seed": 7})
    spec = build(doc, dataset=nh.DATASET)
    spec["order"] = [n for n in spec["order"] if n in spec["nodes"]]
    with pytest.raises(RuntimeError, match="view#subset"):
        evaluate(spec, doc, opener(path), values_setting=True, grant_tick=True, strict=True)
    answer = evaluate(spec, doc, opener(path), values_setting=True, grant_tick=True, strict=False)
    shown = nh.number(answer, "cell-plot-a#draw", "draw.order", "order")
    assert shown["value"] is None and shown["why"] == "refused" and shown["reason"] == "failed"


def test_a_specification_narrowed_without_the_subset_edges_and_asked_by_panel_is_over_the_subset(path):
    """The tool narrows the graph to the kept nodes, which drops the subset's edges; the cells shown are the subset's whichever panel is asked."""
    doc = document({"n": 3000, "seed": 7})
    spec = build(doc, dataset=nh.DATASET)
    spec["order"] = [n for n in spec["order"] if n in spec["nodes"] or n == "view#subset"]
    keep = set(spec["nodes"])
    spec["graph"] = [e for e in spec["graph"] if e[0] in keep and e[1] in keep]
    answer = evaluate(spec, doc, opener(path), values_setting=True, grant_tick=True, strict=True, panel="cell-plot-a")
    assert nh.number(answer, "cell-plot-a#draw", "draw.order", "order")["value"]["n"] == 3000
    assert nh.number(answer, "view#subset", "subset.rank", "taken")["value"] == 3000


# ------------------------------------------------------------------------------------------------ a stored part

def rows_of(path, body):
    resolved = cell_subset.resolve(get_reader(str(path)), str(path), json.dumps(body), None, client=None, low=False)
    return np.sort(np.asarray(resolved.indices, dtype=np.int64))


def test_a_stored_subset_part_is_the_part_shown(path):
    body = {"n": 2000, "seed": 11, "part": 1}
    answer = run(document(dict(body)), path)
    part1, part0 = rows_of(path, body), rows_of(path, {"n": 2000, "seed": 11})
    assert not np.array_equal(part0, part1)
    assert answer["view"]["subset"]["part"] == 1
    assert nh.number(answer, "view#subset", "subset.rank", "rows") == nh.held("cells:int64", part1)


def test_part_zero_is_not_written_into_the_specification(path):
    assert "part" not in run(document({"n": 2000, "seed": 11}), path)["view"]["subset"]


# ------------------------------------------------------------------------------------------------ a number the function did not make

def test_an_output_a_function_does_not_return_says_not_computed(path, monkeypatch):
    monkeypatch.setitem(EVALUATORS, "subset.rank", lambda ctx, nid, node, step: {"taken": 5})
    answer = run(document(None), path, strict=False)
    declared = facts.rules()["subset.rank"]["outputs"]
    assert set(declared) > {"taken"}
    for name in declared:
        shown = nh.number(answer, "view#subset", "subset.rank", name)
        assert shown == ({"value": 5, "by": "server", "type": "int"} if name == "taken" else {"value": None, "why": "not_computed"}), name


# ------------------------------------------------------------------------------------------------ a function or a bound that fails is an answer

def test_a_function_that_returns_an_undeclared_name_is_failed_not_a_crash(path, monkeypatch):
    monkeypatch.setitem(EVALUATORS, "subset.rank", lambda ctx, nid, node, step: {"taken": 5, "invented": 1})
    with pytest.raises(ValueError, match="invented"):
        run(document(None), path)
    answer = run(document(None), path, strict=False)
    assert nh.number(answer, "view#subset", "subset.rank", "taken") == {"value": None, "why": "refused", "reason": "failed"}


def test_an_int_output_that_is_not_a_number_is_failed_not_a_crash(path, monkeypatch):
    monkeypatch.setitem(EVALUATORS, "subset.rank", lambda ctx, nid, node, step: {"taken": float("nan")})
    answer = run(document(None), path, strict=False)
    assert nh.number(answer, "view#subset", "subset.rank", "taken") == {"value": None, "why": "refused", "reason": "failed"}


# ------------------------------------------------------------------------------------------------ the page's number goes through the bounds

def test_a_number_from_the_page_is_bounded_as_a_server_number_is(path):
    given = {"cell-plot-a#draw": {"point.auto_size@1": {"size": {"value": float("nan"), "by": "page", "at": {"points": 3000}}}}}
    answer = run(document(None), path, page_numbers=given)
    shown = nh.number(answer, "cell-plot-a#draw", "point.auto_size", "size")
    assert shown["value"] is None and shown.get("nonfinite") and shown["by"] == "page" and shown["at"] == {"points": 3000}
    assert json.dumps(answer, allow_nan=False)                      # no NaN reaches the JSON
