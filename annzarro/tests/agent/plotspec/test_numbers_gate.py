"""Test 9 of the design (design-0100-plot-spec.md section 7): no number without the scope.

A store whose numbers are unmistakable (a bin of exactly 7,919 cells, a maximum of exactly 1234.5; nothing else of the store is either) is specified in
every combination of ``agent.values`` and the grant's Values tick. Unless both are on, neither number is anywhere in the answer's bytes, in the JSON or
in the script, every ``value`` is null, and no column is read (the reader is a spy).
"""
import itertools
import json
import re

import pytest

from annzarro.agent.plotspec import evaluate, export
from annzarro.agent.plotspec.build import build
from annzarro.core import get_reader
from annzarro.tests import store_cache  # noqa: F401  (the store is cached across the session)
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.numbers_helpers import DATASET

BIN, MAXIMUM = 7919, 1234.5
FOUND = re.compile(r"(?<![\w.])7919(?![\w])|(?<![\w.])1234\.5(?![\w])")


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("gate") / "store.zarr")


@pytest.fixture(scope="module")
def document():
    whole = next(c["document"] for c in cs.CASES if c["name"] == "histogram_numeric")
    configs = whole["view"]["layout"]["panelConfigs"]
    only = {"cell-count-c": configs["cell-count-c"]}                  # the weights: four equal-width bins over 10 to 1234.5
    return cs.panel_set("gate", only)


class Spy:
    """A reader opener that remembers it was called."""

    def __init__(self, path):
        self.path, self.opened = str(path), 0

    def __call__(self):
        self.opened += 1
        return get_reader(self.path), self.path


def run(document, path, values, tick, numbers=True, evaluator=None):
    spy = Spy(path)
    spec = build(document, dataset=DATASET)
    answer = (evaluator or evaluate.evaluate)(spec, document, spy, values_setting=values, grant_tick=tick, numbers=numbers, strict=True)
    return answer, spy


def values_of(answer):
    """Every ``value`` inside a ``numbers`` of the answer."""
    found = []

    def walk(node, inside):
        if isinstance(node, dict):
            for key, item in node.items():
                walk(item, inside or key == "numbers")
            if inside and "value" in node and ("why" in node or "by" in node):
                found.append(node["value"])
        elif isinstance(node, list):
            for item in node:
                walk(item, inside)
    walk(answer, False)
    return found


def for_export(answer):
    """The export reads the elements of the panels: it is given ``order`` without the names that are no element (``view#subset``) nor as an input (lane 12 joins the two)."""
    nodes = {n: {**v, "inputs": [i for i in v.get("inputs", []) if i in answer["nodes"]]} for n, v in answer["nodes"].items()}
    return {**answer, "nodes": nodes, "order": [n for n in answer["order"] if n in answer["nodes"]]}


def withheld(answer, spy):
    """What must hold unless both are on: no read, no number in the bytes, every value null."""
    text = json.dumps(answer, ensure_ascii=False)
    assert spy.opened == 0, "a reader was opened before the scope was checked"
    assert not FOUND.search(text), "a number of the data is in the answer"
    assert all(v is None for v in values_of(answer)), "a value is not null"
    assert not FOUND.search(export.script(for_export(answer), {})), "a number of the data is in the script"


@pytest.mark.parametrize("values,tick", [(False, False), (True, False), (False, True)])
def test_unless_both_are_on_the_answer_holds_no_number_and_nothing_is_read(document, path, values, tick):
    answer, spy = run(document, path, values, tick)
    assert answer["numbers"]["status"] == "not_allowed"
    withheld(answer, spy)
    shown = [v for node in answer["nodes"].values() for rule in (node.get("numbers") or {}).values() for v in rule.values()]
    assert shown and all(v == {"value": None, "why": "not_allowed"} for v in shown)


def test_with_numbers_off_the_answer_is_the_rules_alone_and_nothing_is_read(document, path):
    answer, spy = run(document, path, True, True, numbers=False)
    assert answer["numbers"] == {"status": "off"}
    withheld(answer, spy)


def test_with_both_on_the_unmistakable_numbers_are_in_the_answer(document, path):
    answer, spy = run(document, path, True, True)
    text = json.dumps(answer, ensure_ascii=False)
    assert spy.opened >= 1 and answer["numbers"]["status"] == "ok"
    assert re.search(r"(?<![\w.])7919(?![\w])", text), "the bin of 7,919 cells is not in the answer"
    assert re.search(r"(?<![\w.])1234\.5(?![\w])", text), "the maximum 1234.5 is not in the answer"


def test_every_combination_is_tried(document, path):
    seen = {}
    for values, tick in itertools.product((False, True), repeat=2):
        answer, spy = run(document, path, values, tick)
        seen[(values, tick)] = (answer["numbers"]["status"], spy.opened > 0)
    assert seen == {(False, False): ("not_allowed", False), (True, False): ("not_allowed", False), (False, True): ("not_allowed", False), (True, True): ("ok", True)}


def test_a_gate_checked_after_the_computation_fails_this_test(document, path, monkeypatch):
    """The mutation: the answer is computed first and the gate only blanks it afterwards. The reader has been opened and the check above says so."""
    def late(spec, document_, open_reader, *, values_setting, grant_tick, **kw):
        monkeypatch.setattr(evaluate, "numbers_allowed", lambda *a: True)
        try:
            return evaluate.evaluate(spec, document_, open_reader, values_setting=True, grant_tick=True, **kw)
        finally:
            monkeypatch.undo()
    answer, spy = run(document, path, False, False, evaluator=late)
    with pytest.raises(AssertionError):
        withheld(answer, spy)
