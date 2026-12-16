"""``annzarro.agent.plotspec.answer.plot_spec``: the one function the CLI and the tool are (design-0100-plot-spec.md sections 2 and 11.3, test 5).

What is held here: the answer is the builder's plus the contract's keys, the check's findings first; the three gates of ``numbers.status``; the one
call into the evaluator and where the gate stands in front of it; a panel's answer is its elements and their ancestors and no more; the size cut;
and text from a dataset reaches the answer only as a cleaned JSON value. Each test names the one mutation of ``answer.py`` it must catch.
"""
import json
import logging
import re
import types
import unicodedata

import pytest

from annzarro.agent import NoSuchPanel as ExportedNoSuchPanel
from annzarro.agent.check import panel_type_of
from annzarro.agent.describe import label
from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import NUMBERS_BUDGET_S, TEXT_CHARS, NoSuchPanel, plot_spec
from annzarro.agent.plotspec.build import build
from annzarro.headless.errors import InputError
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

CASES = {c["name"]: c for c in case_module.CASES}
CONTRACT_KEYS = ["spec", "version", "annzarro", "document_sha256", "dataset", "view", "nodes", "graph", "order", "cycles", "rules", "findings",
                 "truncated", "set", "numbers"]
RANK = {"error": 0, "warning": 1, "note": 2}
HOSTILE = '"; import os #\n`rm -rf ~`\r\x1b[31m end'


@pytest.fixture(autouse=True)
def _quiet_readers():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("plot_spec") / "plot.zarr")


@pytest.fixture
def evaluator(monkeypatch):
    """A stand-in for the numbers evaluator: every call is kept in ``.calls``; the answer it returns is the specification it was given and
    the header ``.header``. ``_evaluator`` is the
    one seam (raising=False: the name is part of the contract, and a build without it fails the assertions below, not here)."""
    class Spy:
        calls, asked, header = [], [], {"status": "ok", "seconds": 0.25}
    spy = Spy()
    spy.calls, spy.asked = [], []

    def evaluate(*args, **kwargs):
        spy.calls.append((args, kwargs))
        return {**args[0], "numbers": spy.header}
    fake = types.SimpleNamespace(evaluate=evaluate)

    def seam(*args, **kwargs):
        spy.asked.append(1)
        return fake
    monkeypatch.setattr(answer_module, "_evaluator", seam, raising=False)
    return spy


def walk_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from walk_strings(k)
            yield from walk_strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from walk_strings(v)


def cleaned(value, escape=False):
    """``value`` with every string value as ``describe.label`` leaves it (the contract: every string of ``nodes`` is one line of at most TEXT_CHARS);
    under ``steps`` a string is escaped, not collapsed (a separator " | " and two levels that differ by a space stay what they are)."""
    if isinstance(value, str):
        return answer_module._escaped(value, TEXT_CHARS) if escape else label(value, TEXT_CHARS)
    if isinstance(value, dict):
        return {k: cleaned(v, escape or k == "steps") for k, v in value.items()}
    if isinstance(value, list):
        return [cleaned(v, escape) for v in value]
    return value


def ancestors(graph, roots):
    """``roots`` and every element they are computed from, by the edges ``[from, to, what]``: derived here from the builder's own graph."""
    kept, todo = set(roots), list(roots)
    while todo:
        node = todo.pop()
        for a, b, _ in graph:
            if b == node and a not in kept:
                kept.add(a)
                todo.append(a)
    return kept


# ------------------------------------------------------------------------------------------------ the answer is the builder's plus the contract's

def test_the_answer_is_the_builders_and_the_contracts_keys(store):
    """Mutation: `numbers` or `set` left out of the answer, or the builder's keys rebuilt by hand (a node dropped)."""
    document = CASES["linked_panels"]["document"]
    answer = plot_spec(store, document, numbers=False)
    assert set(answer) == set(CONTRACT_KEYS), sorted(set(answer) ^ set(CONTRACT_KEYS))
    expected = build(document, dataset=answer["dataset"])
    for key in ("spec", "version", "document_sha256", "view", "graph", "order", "cycles", "rules"):
        assert answer[key] == expected[key], key
    assert answer["nodes"] == cleaned(expected["nodes"])
    assert answer["truncated"] is False and "panels" not in answer
    assert answer["set"]["name"] == document["name"] and "source" in answer["set"]
    assert answer["numbers"]["status"] in ("ok", "partial", "not_allowed", "off", "busy", "unavailable")
    assert answer["findings"][len(answer["findings"]) - len(expected["findings"]):] == expected["findings"][:len(answer["findings"])]
    assert not [n for n, node in answer["nodes"].items() if "numbers" in node], "no node holds numbers while the evaluator is not built"
    assert json.loads(json.dumps(answer)) == answer, "the answer is plain JSON"


def test_findings_of_the_check_come_first_and_errors_before_notes(store):
    """Mutation: the builder's findings put before the check's, or the merged list not sorted by level."""
    document = json.loads(json.dumps(CASES["linked_panels"]["document"]))
    document["view"]["layout"]["panelConfigs"]["cell-plot-c"]["pointSize"] = -1          # a value the schema refuses: tier 1 says error
    answer = plot_spec(store, document)
    built = build(document, dataset=answer.get("dataset"))["findings"]
    found = answer["findings"]
    assert found and found[0]["level"] == "error", found[:2]
    assert [RANK[f["level"]] for f in found] == sorted(RANK[f["level"]] for f in found), "errors, then warnings, then notes"
    assert all(f in found for f in built), "the builder's own findings are all there"
    checked = [f for f in found if f not in built]
    assert checked and any(f["level"] == "error" for f in checked), "the check's error is among the check's findings"


# ------------------------------------------------------------------------------------------------ the numbers gate

@pytest.mark.parametrize("numbers,values,status", [(False, True, "off"), (False, False, "off"), (True, False, "not_allowed"),
                                                     (True, True, "unavailable")])
def test_numbers_status_of_each_gate(store, numbers, values, status, monkeypatch):
    """Mutation: `not_allowed` and `off` swapped, or `unavailable` answered where the grant has no Values (the gate order)."""
    monkeypatch.setattr(answer_module, "_evaluator", lambda *a, **k: None)          # a build without the evaluator: the third gate
    answer = plot_spec(store, CASES["histogram_numeric"]["document"], numbers=numbers, values=values)
    assert answer["numbers"]["status"] == status
    assert not [n for n, node in answer["nodes"].items() if "numbers" in node]
    assert answer["nodes"], "the rules are given whatever the status"


def test_without_values_no_number_of_the_data_is_in_the_answer(store):
    """Mutation: the Values check moved after the computation (the evaluator's numbers reach the answer before the gate drops them).
    The fixture's own numbers (a bin of 7,919 cells, a maximum of 1234.5) must be nowhere in the bytes."""
    answer = plot_spec(store, CASES["histogram_numeric"]["document"], numbers=True, values=False)
    text = json.dumps(answer)
    assert answer["numbers"]["status"] == "not_allowed" and answer["nodes"]
    for needle in ("7919", "1234.5"):
        assert not re.search(r"(?<![0-9A-Za-z.])%s(?![0-9A-Za-z])" % re.escape(needle), text), needle
    outputs = [o for node in answer["nodes"].values() for step in (node.get("numbers") or {}).values() for o in step.values()]
    assert outputs and all(o == {"value": None, "why": "not_allowed"} for o in outputs), "every declared output says why it has no value"


def test_the_evaluator_is_not_asked_without_numbers_or_without_values(store, evaluator):
    """Mutation: the gate moved after the call (the evaluator runs, then the answer is cut), or `numbers=False` ignored."""
    document = CASES["histogram_numeric"]["document"]
    plot_spec(store, document, numbers=False, values=True)
    plot_spec(store, document, numbers=False, values=False)
    assert evaluator.calls == [], "no column is read for an answer that is not asked for numbers"
    plot_spec(store, document, numbers=True, values=False)
    assert [(c[1]["values_setting"], c[1]["grant_tick"]) for c in evaluator.calls] == [(False, False)], "asked, with both gates shut: it opens no reader"
    plot_spec(store, document, numbers=True, values=True)
    assert len(evaluator.calls) == 2, "the same seam is called when both gates are open: the spy works"


def test_the_evaluator_is_called_once_with_the_budget_and_its_header_is_the_answers(store, evaluator):
    """Mutation: the call made twice (once per path), the budget not passed, `panel` passed on after the narrowing (join J3: the evaluator gets
    the narrowed specification and no panel), or the header dropped for a made-up one."""
    document = CASES["linked_panels"]["document"]
    answer = plot_spec(store, document, panel="cell-plot-c", numbers=True, values=True)
    assert len(evaluator.calls) == 1, evaluator.calls
    args, kwargs = evaluator.calls[0]
    assert kwargs.get("budget_s") == NUMBERS_BUDGET_S and NUMBERS_BUDGET_S == 10.0
    assert kwargs.get("panel") is None
    assert {n["panel"] for n in args[0]["nodes"].values()} == {"cell-table-a", "cell-grouping-b", "cell-plot-c"}, "the specification it is given is narrowed already"
    assert answer["numbers"]["status"] == "ok" and answer["numbers"] == evaluator.header


def test_the_evaluator_gets_no_panel_when_none_was_asked(store, evaluator):
    """Mutation: a default panel invented for the call."""
    plot_spec(store, CASES["linked_panels"]["document"], numbers=True, values=True)
    assert len(evaluator.calls) == 1 and evaluator.calls[0][1].get("panel") is None


def test_a_build_without_the_evaluator_says_unavailable_and_still_answers(store, monkeypatch):
    """Mutation: the missing evaluator raised or left `numbers.status` at `ok`."""
    monkeypatch.setattr(answer_module, "_evaluator", lambda *a, **k: None, raising=False)
    answer = plot_spec(store, CASES["linked_panels"]["document"], numbers=True, values=True)
    assert answer["numbers"]["status"] == "unavailable" and answer["nodes"]


# ------------------------------------------------------------------------------------------------ a panel and its ancestors

@pytest.mark.parametrize("panel", ["cell-table-a", "cell-grouping-b", "cell-plot-c", "cell-count-d"])
def test_a_panel_narrows_the_answer_to_its_elements_and_their_ancestors(store, panel):
    """Mutation: only the panel's own elements kept (the ancestors left out), every panel kept, or the graph/order left whole."""
    document = CASES["linked_panels"]["document"]
    whole = build(document)
    roots = {n for n, node in whole["nodes"].items() if node["panel"] == panel}
    assert roots, panel
    keep = ancestors(whole["graph"], roots)
    answer = plot_spec(store, document, panel=panel, numbers=False)
    assert set(answer["nodes"]) == keep & set(whole["nodes"]), sorted(set(answer["nodes"]) ^ (keep & set(whole["nodes"])))
    assert answer["graph"] == [e for e in whole["graph"] if e[1] in keep]
    assert answer["order"] == [n for n in whole["order"] if n in keep]
    assert set(answer["rules"]) == {s["rule"] for n in answer["nodes"].values() for s in n["steps"]}
    assert all(answer["nodes"][n] == cleaned(whole["nodes"][n]) for n in answer["nodes"])
    assert answer["truncated"] is False
    if panel == "cell-plot-c":
        assert {"cell-table-a", "cell-grouping-b", "cell-plot-c"} == {n["panel"] for n in answer["nodes"].values()}, "the plot reads the table and the grouping"
    if panel == "cell-table-a":
        assert {n["panel"] for n in answer["nodes"].values()} == {"cell-table-a"}


def test_two_views_of_one_set_are_the_whole_and_the_part(store):
    """Mutation: `panel` changes the stored document or the whole answer of a later call (state kept between calls)."""
    document = CASES["linked_panels"]["document"]
    whole, part = plot_spec(store, document, numbers=False), plot_spec(store, document, panel="cell-table-a", numbers=False)
    assert len(part["nodes"]) < len(whole["nodes"]) and set(part["nodes"]) < set(whole["nodes"])
    assert plot_spec(store, document, numbers=False) == whole


def test_an_unknown_panel_is_no_such_panel_and_an_input_error(store):
    """Mutation: an unknown panel answered with an empty answer, or raised as another class."""
    assert NoSuchPanel is ExportedNoSuchPanel and issubclass(NoSuchPanel, InputError)
    with pytest.raises(NoSuchPanel):
        plot_spec(store, CASES["linked_panels"]["document"], panel="cell-plot-zzz")


def test_an_unreadable_dataset_or_set_is_an_input_error(tmp_path, store):
    """Mutation: the error swallowed into an empty answer."""
    with pytest.raises(InputError):
        plot_spec(str(tmp_path / "nothing.zarr"), CASES["linked_panels"]["document"])
    with pytest.raises(InputError):
        plot_spec(store, "no such stored set")


# ------------------------------------------------------------------------------------------------ the size

def test_an_answer_over_the_limit_is_cut_to_the_graph_the_order_and_a_line_for_each_panel(store, monkeypatch):
    """Mutation: `nodes` kept, `truncated` left False, the graph or order dropped, or no `answer_truncated` note."""
    assert answer_module.MAX_ANSWER_BYTES == 256 * 1024 and NUMBERS_BUDGET_S == 10.0 and TEXT_CHARS == 400, "the design's constants"
    document = CASES["linked_panels"]["document"]
    whole = plot_spec(store, document, numbers=False)
    assert len(json.dumps(whole)) > 3000
    monkeypatch.setattr(answer_module, "MAX_ANSWER_BYTES", answer_module._size(whole) - 1)   # over by a byte: the elements go, the graph and the order fit
    cut = plot_spec(store, document, numbers=False)
    assert cut["truncated"] is True and cut["nodes"] == {} and cut["rules"] == {}
    assert cut["graph"] == whole["graph"] and cut["order"] == whole["order"]
    assert set(cut["panels"]) == set(document["view"]["layout"]["panelConfigs"])
    for pid, line in cut["panels"].items():
        assert set(line) == {"type", "elements", "status"} and line["type"] == panel_type_of(pid), pid
    assert cut["findings"][-1]["code"] == "answer_truncated" and cut["findings"][-1]["level"] == "note"
    assert len(json.dumps(cut)) < len(json.dumps(whole))


def test_a_panel_is_asked_for_after_a_cut_and_fits(store, monkeypatch):
    """Mutation: the cut judged on the whole set when a `panel` was asked for."""
    document = CASES["linked_panels"]["document"]
    whole, part = plot_spec(store, document), plot_spec(store, document, panel="cell-table-a")
    limit = (len(json.dumps(part)) + len(json.dumps(whole))) // 2
    monkeypatch.setattr(answer_module, "MAX_ANSWER_BYTES", limit)
    assert plot_spec(store, document)["truncated"] is True
    again = plot_spec(store, document, panel="cell-table-a")
    assert again["truncated"] is False and again["nodes"] == part["nodes"]


# ------------------------------------------------------------------------------------------------ text of the dataset

def hostile_document(name):
    return case_module.case("hostile", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap(color={"type": "obs", "key": name})}}, [])["document"]


@pytest.mark.parametrize("name", [HOSTILE, '"; import os #\n', "x" * 1000 + "\n" + "y" * 10, "a`b\"c\\d\t\x00e"])
def test_a_name_with_quotes_newlines_and_code_is_only_a_cleaned_json_value(store, name):
    """Mutation: a node's text not passed through `describe.label` (a raw newline or escape in a value, or no cut at 400 characters)."""
    answer = plot_spec(store, hostile_document(name))
    cleaned = label(name, TEXT_CHARS)
    assert answer["nodes"], "the rules are given for a column that is not there"
    strings = list(walk_strings(answer["nodes"]))
    assert cleaned in strings, "the name is in the nodes, cleaned"
    for text in strings:
        assert not any(unicodedata.category(ch)[0] == "C" or ch in "  " for ch in text), repr(text[:80])
        assert len(text) <= 1200, "no text of a node is longer than the set's own text"
    assert name == cleaned or name not in strings
    dumped = json.dumps(answer)
    assert json.loads(dumped) == answer
    for raw in ("\n", "\r", "\x1b"):
        assert raw not in dumped, "no raw control character anywhere in the bytes"
    if name.count("x") > TEXT_CHARS:
        assert cleaned.endswith("…") and len(cleaned) == TEXT_CHARS


