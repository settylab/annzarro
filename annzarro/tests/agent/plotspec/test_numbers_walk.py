"""The walk over ``order`` (design-0100-plot-spec.md 11.2, 11.3, test 11): the time budget, one at a time, the size of the answer, why a number is missing.

The functions of the rules are the families' (``test_numbers_<family>.py``); here a rule is a small function of the test's own, so what is held is the walk.
"""
import json

import numpy as np
import pytest

from annzarro.agent.plotspec import evaluate
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec.numbers_helpers import DATASET, holder, number


def document(name):
    return next(c["document"] for c in cs.CASES if c["name"] == name)


def never_opened():
    raise AssertionError("no reader should be opened")


def walk(name, evaluators, **kw):
    doc = document(name)
    spec = build(doc, dataset=DATASET)
    kw.setdefault("values_setting", True)
    kw.setdefault("grant_tick", True)
    kw.setdefault("strict", True)
    return evaluate.evaluate(spec, doc, never_opened, **kw)


@pytest.fixture(autouse=True)
def bare(monkeypatch):
    """No rule has a function but the ones a test gives: the families' functions are tested in their own files."""
    monkeypatch.setattr(evaluate, "EVALUATORS", {})


@pytest.fixture
def small(monkeypatch):
    """Rules whose functions return a fixed number each; they open no reader."""
    monkeypatch.setitem(evaluate.EVALUATORS, "subset.rank", lambda ctx, nid, node, step: {"eligible": 9000, "taken": 3000})
    monkeypatch.setitem(evaluate.EVALUATORS, "color.log10", lambda ctx, nid, node, step: {"floor": 0.5})
    monkeypatch.setitem(evaluate.EVALUATORS, "draw.order", lambda ctx, nid, node, step: {"order": np.arange(3000)[::-1]})


def test_a_server_output_is_the_value_the_function_returned_with_its_owner_and_kind(small):
    answer = walk("embedding_gene", None)
    assert number(answer, "cell-plot-a#color", "color.log10", "floor") == {"value": 0.5, "by": "server", "type": "float32"}
    assert number(answer, "view#subset", "subset.rank", "taken") == {"value": 3000, "by": "server", "type": "int"}
    assert answer["numbers"]["status"] == "ok" and answer["numbers"]["seconds"] >= 0 and len(answer["numbers"]["subset_key"]) == 16


def test_a_value_per_cell_is_its_length_and_hash_never_the_values(small):
    answer = walk("embedding_gene", None)
    shown = number(answer, "cell-plot-a#draw", "draw.order", "order")
    assert shown["value"]["n"] == 3000 and set(shown["value"]) == {"n", "sha256"} and "2999" not in json.dumps(shown)


def test_an_output_the_page_owns_says_it_needs_a_page_and_the_page_number_is_taken_when_given(small):
    answer = walk("embedding_gene", None)
    assert number(answer, "cell-plot-a#draw", "point.auto_size", "size") == {"value": None, "why": "needs_page"}
    given = {"cell-plot-a#draw": {"point.auto_size@1": {"size": {"value": 3.2, "by": "page", "at": {"points": 3000, "area_px2": 219120}}}}}
    answer = walk("embedding_gene", None, page_numbers=given)
    assert number(answer, "cell-plot-a#draw", "point.auto_size", "size")["value"] == 3.2


def test_a_rule_with_no_function_says_so_for_every_output(small):
    answer = walk("embedding_gene", None)
    assert number(answer, "cell-plot-a#mask", "points.drop", "drawn") == {"value": None, "why": "no_reference"}


def test_a_function_that_returns_what_the_rule_does_not_declare_fails_loudly(monkeypatch):
    monkeypatch.setitem(evaluate.EVALUATORS, "subset.rank", lambda ctx, nid, node, step: {"eligible": 1, "secret": 2})
    with pytest.raises(ValueError, match="secret"):
        walk("embedding_gene", None)


def test_a_refusal_is_the_products_reason_and_limit(monkeypatch, small):
    def refuse(ctx, nid, node, step):
        raise evaluate.Refused("too_many_cells", "No.", limit=10)
    monkeypatch.setitem(evaluate.EVALUATORS, "color.log10", refuse)
    assert number(walk("embedding_gene", None), "cell-plot-a#color", "color.log10", "floor") == {"value": None, "why": "refused", "reason": "too_many_cells", "limit": 10}


def test_a_failure_that_is_no_refusal_is_refused_as_failed_unless_strict(monkeypatch, small):
    def broken(ctx, nid, node, step):
        raise KeyError("x")
    monkeypatch.setitem(evaluate.EVALUATORS, "color.log10", broken)
    with pytest.raises(KeyError):
        walk("embedding_gene", None)
    shown = number(walk("embedding_gene", None, strict=False), "cell-plot-a#color", "color.log10", "floor")
    assert shown == {"value": None, "why": "refused", "reason": "failed"}


def test_an_element_that_is_not_ok_has_no_number_but_its_status(small):
    answer = walk("d1_filtered", None)
    assert answer["nodes"]["cell-grouping-b#groups"]["numbers"]["groups.build@1"]["groups"] == {"value": None, "why": "cyclic"}
    assert answer["nodes"]["cell-table-a#filter"]["numbers"]["table.filter@1"]["passing"]["why"] == "cyclic"


def test_the_time_budget_leaves_the_rest_with_why_time_and_the_status_partial(small):
    now = [0.0]

    def tick(ctx, nid, node, step):
        now[0] += 11.0
        return {"floor": 1.0}
    evaluate.EVALUATORS["color.log10"] = tick
    answer = walk("embedding_gene", None, clock=lambda: now[0])
    assert answer["numbers"]["status"] == "partial"
    assert number(answer, "cell-plot-a#color", "color.log10", "floor")["value"] == 1.0
    assert number(answer, "cell-plot-a#draw", "draw.order", "order") == {"value": None, "why": "time"}


def test_a_clock_moved_past_the_budget_before_the_first_element_gives_time_everywhere(small):
    ticks = iter([0.0] + [100.0] * 50)
    answer = walk("embedding_gene", None, clock=lambda: next(ticks))
    assert answer["numbers"]["status"] == "partial"
    assert number(answer, "cell-plot-a#color", "color.log10", "floor")["why"] == "time"


def test_a_second_call_while_one_runs_is_busy_and_spends_nothing(monkeypatch, small):
    inner = {}

    def nested(ctx, nid, node, step):
        inner["answer"] = walk("embedding_gene", None, holder="grant-1")
        inner["other"] = walk("embedding_gene", None, holder="grant-2")
        return {"floor": 1.0}
    monkeypatch.setitem(evaluate.EVALUATORS, "color.log10", nested)
    answer = walk("embedding_gene", None, holder="grant-1")
    assert answer["numbers"]["status"] == "ok"
    assert inner["answer"]["numbers"] == {"status": "busy", "retry_after_s": evaluate.RETRY_AFTER_S}
    assert number(inner["answer"], "cell-plot-a#color", "color.log10", "floor")["why"] == "busy"
    assert inner["other"]["numbers"]["status"] == "ok"                                # another grant is not held up
    assert walk("embedding_gene", None, holder="grant-1")["numbers"]["status"] == "ok"      # and the lock is released


def test_the_lock_is_released_when_an_evaluator_raises(monkeypatch, small):
    def broken(ctx, nid, node, step):
        raise KeyError("x")
    monkeypatch.setitem(evaluate.EVALUATORS, "color.log10", broken)
    with pytest.raises(KeyError):
        walk("embedding_gene", None, holder="grant-3")
    assert evaluate._RUNNING.get("grant-3") is None


def test_an_answer_over_its_size_loses_the_numbers_of_the_last_elements_first(small):
    whole = walk("embedding_gene", None)
    size = evaluate._size(whole)
    cut = walk("embedding_gene", None, max_bytes=size - 50)
    assert cut["numbers"]["status"] == "partial"
    assert number(cut, "cell-plot-a#draw", "draw.order", "order") == {"value": None, "why": "size"}
    assert number(cut, "view#subset", "subset.rank", "taken")["value"] == 3000          # the first elements keep theirs
    assert evaluate._size(cut) <= size - 50


def test_one_panel_computes_what_it_reads_and_shows_only_its_own(small):
    answer = walk("embedding_gene", None, panel="cell-plot-a")
    assert "numbers" in answer["nodes"]["cell-plot-a#color"] and number(answer, "view#subset", "subset.rank", "taken")["value"] == 3000


def test_the_specification_given_is_not_changed(small):
    doc = document("embedding_gene")
    spec = build(doc, dataset=DATASET)
    before = json.dumps(spec, sort_keys=True)
    evaluate.evaluate(spec, doc, never_opened, values_setting=True, grant_tick=True)
    assert json.dumps(spec, sort_keys=True) == before


def test_without_numbers_the_answer_holds_the_rules_alone_and_nothing_is_read(small):
    answer = walk("embedding_gene", None, numbers=False)
    assert answer["numbers"] == {"status": "off"} and all("numbers" not in n for n in answer["nodes"].values())
