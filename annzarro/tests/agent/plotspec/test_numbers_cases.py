"""The nine cases, D1 and the large ones, evaluated whole (design-0100-plot-spec.md tests 7 and 11).

The families' own files hold each rule's number to the product's; here the cases run end to end, so the links between families (a table's rows into a grouping
into a plot, a signature into a section) and the bounds of a real answer are held.
"""
import json

import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import bounds, evaluate
from annzarro.agent.plotspec.evaluators import EVALUATORS
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.numbers_helpers import number, run

#: Rules with a reference function and no evaluator, each with why (the framework answers ``no_reference``): a gap is named here or it fails.
NO_EVALUATOR = {
    "colour.categorical": "the builder makes no step of this rule for a categorical colour, so no element would run it (cellplot, grids and the report name it)",
    "swarm.sample": "the builder makes no step for it (cellgene report); the reference function is ready",
}


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("numbers") / "store.zarr")


@pytest.fixture(scope="module")
def answers(path):
    return {c["name"]: run(c["document"], path) for c in cs.CASES}


def numbers_of(answer):
    for element, holder in [("view#subset", answer["view"]["subset"])] + list(answer["nodes"].items()):
        for rule, outputs in (holder.get("numbers") or {}).items():
            for name, shown in outputs.items():
                yield element, rule, name, shown


def test_every_case_is_evaluated_to_its_end(answers):
    assert set(answers) == {c["name"] for c in cs.CASES}
    assert all(a["numbers"]["status"] == "ok" for a in answers.values())


def test_every_server_output_of_a_rule_that_ran_holds_a_value_or_says_why(answers):
    registry = facts.rules()
    bare = []
    for name, answer in answers.items():
        for element, rule, output, shown in numbers_of(answer):
            if registry[rule.partition("@")[0]]["outputs"][output].get("by") == "server" and not ("by" in shown or "why" in shown):
                bare.append((name, element, rule, output))
    assert bare == []


def test_a_number_missing_is_never_unexplained_and_every_why_is_one_the_design_names(answers):
    allowed = {"not_allowed", "time", "size", "refused", "needs_page", "loading", "decided_at_open", "no_reference", "not_computed", "busy", "ok", "cyclic", "blocked", "unresolved"}
    seen = {shown["why"] for a in answers.values() for *_, shown in numbers_of(a) if "why" in shown}
    assert seen <= allowed, seen - allowed


def test_every_output_a_rule_with_a_function_declares_is_in_the_answer_as_a_value_or_with_why(answers):
    registry, absent, ran = facts.rules(), [], 0
    for name, answer in answers.items():
        holders = [("view#subset", answer["view"]["subset"], [{"rule": answer["view"]["subset"]["rule"]}])]
        holders += [(nid, node, node.get("steps") or []) for nid, node in answer["nodes"].items()]
        for element, holder, steps in holders:
            if holder.get("status", "ok") != "ok":
                continue
            for step in steps:
                rule_id = step["rule"].partition("@")[0]
                if rule_id not in EVALUATORS or registry[rule_id].get("pseudocode"):
                    continue
                for output in registry[rule_id].get("outputs") or {}:
                    ran += 1
                    shown = ((holder.get("numbers") or {}).get(step["rule"]) or {}).get(output)
                    if shown is None or not ("by" in shown or "why" in shown):
                        absent.append((name, element, step["rule"], output))
    assert ran > 100
    assert absent == []


def test_no_value_per_cell_and_no_long_list_is_ever_in_an_answer(answers):
    for name, answer in answers.items():
        for element, rule, output, shown in numbers_of(answer):
            value = shown.get("value")
            if isinstance(value, list):
                assert len(value) <= bounds.LIST_MAX or shown.get("shape"), (name, element, output)
            if shown.get("type", "").startswith("cells:"):
                assert set(value) <= {"n", "sha256", "min", "max"}, (name, element, output)
    assert json.dumps(answers["embedding_gene"]).count("sha256") >= 1


def test_a_column_of_300_levels_lists_256_with_its_total_and_truncated(path):
    doc = cs.panel_set("levels", {"cell-table-t": {"id": "cell-table-t", "columns": [{"type": "cell-group", "key": "cell-grouping-a"}]},
                                  "cell-grouping-a": {"id": "cell-grouping-a", "version": 1, "partitionings": [{"source": cs.obs("levels300")}]}})
    shown = number(run(doc, path), "cell-grouping-a#groups", "groups.build", "groups")
    assert len(shown["value"]) == 256 and shown["total"] == 300 and shown["truncated"] is True


def test_a_64_by_64_grid_is_a_summary_with_its_hash(answers):
    shown = number(answers["grid_64"], "cell-count-a#counts", "grid.counts", "counts")
    assert set(shown["value"]) == {"shape", "sum", "min", "max", "sha256"} and shown["value"]["shape"] == [64, 64] and shown["value"]["sum"] == 9000


def test_a_per_cell_array_is_its_length_and_hash(answers):
    shown = number(answers["embedding_gene"], "view#subset", "subset.rank", "rows")
    assert set(shown["value"]) == {"n", "sha256"} and shown["value"]["n"] == st.SUBSET_N


def test_the_approx_scores_have_no_hash_and_the_exact_ones_have_one(answers):
    kinds = {}
    for element, rule, output, shown in numbers_of(answers["signature_score"]):
        if output == "score":
            kinds[rule.partition("@")[0]] = set(shown["value"])
    assert kinds["score.zscore_mean"] == {"n", "min", "max"} and kinds["score.control_adjusted"] == {"n", "min", "max"}
    assert all(v == {"n", "sha256"} for k, v in kinds.items() if k not in ("score.zscore_mean", "score.control_adjusted"))


def test_d1_is_evaluated_with_the_table_twice_and_d1_filtered_has_no_number_but_why(answers):
    assert number(answers["d1_shown"], "cell-table-a#filter", "table.filter", "passing")["by"] == "server"
    assert number(answers["d1_filtered"], "cell-grouping-b#groups", "groups.build", "groups")["why"] == "cyclic"


def test_the_linked_panels_feed_each_other(answers):
    assert number(answers["linked_panels"], "cell-table-a#filter" if "cell-table-a#filter" in answers["linked_panels"]["nodes"] else
                  next(n for n in answers["linked_panels"]["nodes"] if n.endswith("#filter")), "table.filter", "passing")["by"] == "server"


def test_a_set_of_24_panels_is_evaluated_within_the_budget(answers):
    assert answers["panels_24"]["numbers"]["seconds"] < evaluate.TIME_BUDGET_S


def test_every_rule_with_a_reference_has_an_evaluator_or_is_named_as_a_gap():
    missing = {r for r, e in facts.rules().items() if e.get("reference") and e.get("outputs") and r not in EVALUATORS and e["outputs"]}
    assert missing - set(NO_EVALUATOR) == set(), sorted(missing - set(NO_EVALUATOR))
    assert set(NO_EVALUATOR) <= missing
