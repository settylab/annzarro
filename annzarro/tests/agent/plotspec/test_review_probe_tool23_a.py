"""Review probes (tool round 3, reviewer A) of ``plot_spec`` joined with the evaluator, at aa01fbef8. Each test FAILS on the defect it names
(see findings.md); a fix makes it pass. Copy to annzarro/tests/agent/plotspec/ and run with pytest. Each test names the finding it pins."""
import copy
import json
import logging

import pytest

from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec import evaluate as evaluate_module
from annzarro.agent.check import check_panel_set
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

CASES = {c["name"]: c for c in case_module.CASES}


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("probe_tool23_a") / "plot.zarr")


@pytest.fixture(scope="module")
def alike_store(tmp_path_factory):
    """The store with two levels of ``population`` that differ only by a doubled space: ``T cell`` (4,000 cells) and ``T  cell`` (3,000)."""
    data = copy.copy(store_module.make_data(store_module.SEED))
    data.obs = data.obs.copy()
    data.obs["population"] = data.obs["population"].cat.rename_categories({"group_a": "T cell", "group_b": "T  cell"})
    path = str(tmp_path_factory.mktemp("alike_levels") / "alike.zarr")
    store_module._write_store(path, "csc", data)
    return path


def grouping_set(**partitioning):
    return case_module.panel_set("g", {
        "cell-grouping-b": {"id": "cell-grouping-b", "version": 1, "partitionings": [{"source": case_module.obs("population"), **partitioning}]},
        "cell-plot-c": {"id": "cell-plot-c", **case_module.umap(color={"type": "cell-group", "key": "cell-grouping-b"})}})


def given_numbers(answer):
    """Every number the answer gives (an output with a value, by the server or the page), with where it stands."""
    out = []

    def walk(value, path):
        if isinstance(value, dict):
            if value.get("by") in ("server", "page") and value.get("value") is not None:
                out.append(path)
            for k, v in value.items():
                walk(v, f"{path}.{k}")
        elif isinstance(value, list):
            for v in value:
                walk(v, path)
    walk(answer, "$")
    return out


def audit_says_numbers(answer):
    """The audit line's test, the one ``server/agent/tools.py`` uses for "with their numbers": the answer holds a number."""
    return answer_module.numbers_given(answer)


# ------------------------------------------------------------------------------------------------ F1: cleaning merges distinct dataset text

def test_F1a_two_levels_that_clean_alike_stay_two_in_the_numbers(alike_store):
    """F1. Two levels of a column ("T cell", "T  cell") are two groups of 4,000 and 3,000 cells; the answer lists them under one text twice,
    so which count is whose cannot be read (lane 10's bounds.present label(…, 100), then answer._clean)."""
    answer = plot_spec(alike_store, grouping_set())
    made = answer["nodes"]["cell-grouping-b#groups"]["numbers"]["groups.build@1"]
    groups, sizes = made["groups"]["value"], made["sizes"]["value"]
    assert sorted(sizes) == [2000, 3000, 4000]
    assert len(set(groups)) == len(groups), groups


def test_F1b_two_ticked_levels_that_clean_alike_stay_two_in_the_steps(store):
    """F1. A spec an agent can rebuild: `ticked: ["T  cell", "T cell"]` reads back as two equal entries, one level is lost."""
    answer = plot_spec(store, grouping_set(ticked=["T  cell", "T cell"], fixed=True), numbers=False)
    step = answer["nodes"]["cell-grouping-b#factor:0"]["steps"][0]
    assert len(set(step["ticked"])) == 2, step["ticked"]


def test_F1c_two_panels_whose_ids_clean_alike_keep_two_summary_lines(store, monkeypatch):
    """F1. After a cut, `panels` is keyed by the cleaned panel id: `cell-plot-a\\x07b` and `cell-plot-a b` merge into one line."""
    doc = case_module.panel_set("p", {pid: {"id": pid, **case_module.umap()} for pid in ("cell-plot-a\x07b", "cell-plot-a b")})
    whole = plot_spec(store, doc, numbers=False)
    assert len({n for n in whole["nodes"]}) == len(whole["nodes"])
    monkeypatch.setattr(answer_module, "MAX_ANSWER_BYTES", answer_module._size(whole) - 1)
    cut = plot_spec(store, doc, numbers=False)
    assert cut["truncated"] is True and "panels" not in cut.get("left_out", [])
    assert len(cut["panels"]) == 2, cut["panels"]


# ------------------------------------------------------------------------------------------------ F2: the 256 KiB bound

def test_F2a_a_large_subset_condition_list_still_fits(store):
    """F2. `view` is never cut by _fit: 1,000 conditions in view.subset.where give an answer of ~430 KB."""
    where = [{"key": "population", "op": "in", "values": ["v" * 390 + str(i)]} for i in range(1000)]
    doc = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset={"n": 100, "seed": 1, "where": where})
    answer = plot_spec(store, doc, numbers=False)
    assert answer_module._size(answer) <= answer_module.MAX_ANSWER_BYTES, (answer_module._size(answer), answer.get("left_out"))


def test_F2b_a_long_cycle_still_fits(store):
    """F2. `cycles` is never cut by _fit: 800 groupings that read each other in a ring, ids ~390 characters, give an answer of ~640 KB."""
    n = 800
    ids = [f"cell-grouping-{i:04d}" + "g" * 370 for i in range(n)]
    configs = {ids[i]: {"id": ids[i], "version": 1, "partitionings": [{"source": {"type": "cell-group", "key": ids[(i + 1) % n]}}]} for i in range(n)}
    answer = plot_spec(store, case_module.panel_set("c", configs), numbers=False)
    assert answer_module._size(answer) <= answer_module.MAX_ANSWER_BYTES, (answer_module._size(answer), answer.get("left_out"))


# ------------------------------------------------------------------------------------------------ F3: the room handed to the evaluator

def near_alike_columns(n=60):
    """A table of ``n`` columns whose keys share 374 characters: their element ids are 397 characters, cut to 395 + "…" and told apart by ``~N``."""
    keys = ["k" * 374 + f"{i:03d}" for i in range(n)]
    return case_module.panel_set("p", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": k} for k in keys]},
                                       "cell-plot-c": {"id": "cell-plot-c", **case_module.umap(), "tableFilter": "cell-table-a"}})


def test_F3_an_answer_the_evaluator_fit_into_its_room_is_not_cut_to_the_graph(store, monkeypatch):
    """F3 (J5). Cleaning grows the specification ("…" is 3 bytes, "~N" adds 2 to 4): the room handed to the evaluator leaves a margin for it,
    so the evaluator cuts numbers instead and the final answer keeps every element, even where MAX is at the edge of the raw answer."""
    doc = near_alike_columns()
    real, seen = evaluate_module.evaluate, {}

    def watching(spec, document, open_reader, **kwargs):
        out = real(spec, document, open_reader, **kwargs)
        seen.update(size=answer_module._size(out), room=kwargs["max_bytes"], status=out["numbers"]["status"])
        return out
    monkeypatch.setattr(evaluate_module, "evaluate", watching)
    whole = plot_spec(store, doc)
    raw_size = seen["size"]
    given = check_panel_set(store, doc).as_dict()
    order = {"error": 0, "warning": 1, "note": 2}
    rest = answer_module._size({"set": given["set"], "findings": sorted(given["findings"], key=lambda f: order.get(f.get("level"), 3))})
    monkeypatch.setattr(answer_module, "MAX_ANSWER_BYTES", raw_size + rest)            # the raw answer fits its room exactly
    answer = plot_spec(store, doc)
    assert seen["room"] < raw_size, seen                                       # the evaluator was given less than the raw answer needs
    assert answer["truncated"] is False and len(answer["nodes"]) == len(whole["nodes"]), (answer_module._size(answer), answer_module.MAX_ANSWER_BYTES)
    assert answer_module._size(answer) <= answer_module.MAX_ANSWER_BYTES


def test_F3b_numbers_that_cleaning_pushes_over_are_dropped_before_the_elements(store, monkeypatch):
    """F3 (J5), the last guard: whatever the evaluator fit, an answer over the limit loses its numbers first and keeps its elements."""
    doc = near_alike_columns()
    whole = plot_spec(store, doc)
    bare = plot_spec(store, doc, numbers=False)
    limit = answer_module._size(bare) + 600                                   # room for the header of the numbers and no number
    assert answer_module.numbers_given(whole) and answer_module._size(whole) > limit
    real = answer_module._numbers
    monkeypatch.setattr(answer_module, "_numbers", lambda spec, document, dataset, wanted, allowed, holder, room, site:
                        real(spec, document, dataset, wanted, allowed, holder, 10 ** 9, site))       # an evaluator that was given too much room
    monkeypatch.setattr(answer_module, "MAX_ANSWER_BYTES", limit)
    cut = plot_spec(store, doc)
    assert cut["truncated"] is False and len(cut["nodes"]) == len(whole["nodes"]) and not answer_module.numbers_given(cut)
    assert cut["numbers"]["status"] == "partial" and cut["numbers"]["why"] == "size" and answer_module._size(cut) <= limit


# ------------------------------------------------------------------------------------------------ F4: the audit's "with their numbers"

def test_F4a_no_number_given_is_not_logged_as_given(store, monkeypatch):
    """F4. Out of time before the first element: status `partial`, not one number, and the audit line says "with their numbers"."""
    monkeypatch.setattr(answer_module, "NUMBERS_BUDGET_S", -1.0)
    answer = plot_spec(store, CASES["linked_panels"]["document"])
    assert answer["numbers"]["status"] == "partial" and given_numbers(answer) == []
    assert audit_says_numbers(answer) is False


def test_F4b_a_cut_answer_holds_no_number_and_the_audit_does_not_say_so(store, monkeypatch):
    """F4. A cut answer keeps no number (the numbers go before the elements, with `view.subset`'s: eligible, taken, the rows' hash), so
    the audit line, which asks the answer, says nothing of numbers; and the status says why."""
    doc = near_alike_columns()
    monkeypatch.setattr(answer_module, "MAX_ANSWER_BYTES", answer_module._size(plot_spec(store, doc, numbers=False)) - 1)
    answer = plot_spec(store, doc)
    assert answer["truncated"] is True and answer["numbers"]["status"] == "partial" and answer["numbers"]["why"] == "size"
    assert given_numbers(answer) == [] and audit_says_numbers(answer) is False
    assert "numbers" not in answer["view"]["subset"]


def test_F4c_an_answer_with_numbers_is_logged_with_them(store):
    """F4. The audit says "with their numbers" when, and only when, some output of the answer has a value."""
    answer = plot_spec(store, CASES["linked_panels"]["document"])
    assert given_numbers(answer) and audit_says_numbers(answer) is True
    assert audit_says_numbers(plot_spec(store, CASES["linked_panels"]["document"], numbers=False)) is False


# ------------------------------------------------------------------------------------------------ F5: Q65 (a), cell names without Values

def test_F5a_an_unlocked_cell_reference_keeps_its_cell_name_without_values(store):
    """F5. An obsp colour that follows the focus stores the last focused cell in `column`; _take_source withholds it only when locked."""
    doc = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap(color={"type": "obsp", "key": "L", "column": "cell_0042"})}})
    ref = store_module.store_set(store, doc)               # only a stored set is redacted (ruling J4b-r2)
    assert "cell_0042" not in json.dumps(check_panel_set(store, ref, values=False).as_dict())
    assert "cell_0042" not in json.dumps(plot_spec(store, ref, values=False))


def test_F5b_a_condition_on_cell_ids_keeps_its_cell_names_without_values(store):
    """F5. A Cell Table condition on the cell ids (`origData: _index`) is copied whole into the step `conditions`, its cell names included."""
    doc = case_module.panel_set("p", {
        "cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                         "searchBuilderConfig": {"logic": "AND", "criteria": [{"condition": "=", "data": "Cell ID", "origData": "_index",
                                                                               "type": "string", "value": ["cell_0042"]}]}},
        "cell-plot-c": {"id": "cell-plot-c", **case_module.umap(), "tableFilter": "cell-table-a"}})
    ref = store_module.store_set(store, doc)               # only a stored set is redacted (ruling J4b-r2)
    assert "cell_0042" not in json.dumps(check_panel_set(store, ref, values=False).as_dict())
    assert "cell_0042" not in json.dumps(plot_spec(store, ref, values=False))
