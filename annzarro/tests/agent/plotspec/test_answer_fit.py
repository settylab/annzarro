"""The answer's bound (``answer._fit``): a subset's ``n`` and ``seed`` that are not whole numbers, the names written before the size is measured,
and the check's errors kept while the lesser parts go. Synthetic stand-ins only."""
import logging

import pytest

from annzarro.agent import filter_intent
from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, plot_spec
from annzarro.agent.plotspec.build import _subset
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

LONG = "x" * 390


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("answer_fit") / "plot.zarr")


def one_plot(subset=None, **envelope):
    doc = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset=subset)
    doc.update(envelope)
    return doc


@pytest.mark.parametrize("bad,written", [(True, True), (1.5, 1.5), ("7", "7"), ([LONG] * 1000, "<list of 1000>"), ({"a": LONG}, "<dict of 1>")])
@pytest.mark.parametrize("key", ["n", "seed"])
@pytest.mark.parametrize("numbers", [False, True])
def test_a_subset_n_or_seed_the_server_refuses_is_kept_or_marked_and_the_answer_fits(store, key, bad, written, numbers):
    """Replaces ``..._is_null_with_a_finding``: the page refuses the subset and opens on its default, and the check says so; the
    value is kept as given, or is a bounded marker the evaluator refuses as well (test_spec_reads_every_key)."""
    answer = plot_spec(store, one_plot({key: bad}), numbers=numbers)
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES
    assert answer["view"]["subset"][key] == written
    assert [f["code"] for f in answer["findings"] if "subset" in f["code"]] == ["bad_subset"]


def test_a_whole_n_and_seed_are_kept_and_not_reported():
    out = _subset({"n": 50, "seed": 3}, True, None, None)
    assert (out["n"], out["seed"], filter_intent.subset_refused({"n": 50, "seed": 3})) == (50, 3, None)


def test_a_whole_float_part_is_its_int_and_is_not_reported():
    """``part`` is read as ``n`` and ``seed`` are (the server's ``_int`` takes 2.0): a whole float is its int, nothing is dropped."""
    out = _subset({"n": 100, "seed": 1, "part": 2.0}, True, None, None)
    assert out["part"] == 2 and isinstance(out["part"], int) and filter_intent.subset_refused({"n": 100, "seed": 1, "part": 2.0}) is None


@pytest.mark.parametrize("bad,written", [(0.5, 0.5), ("half", "half"), (True, True), ([1], "<list of 1>")])
def test_a_part_the_server_refuses_is_kept_or_marked_as_n_and_seed_are(store, bad, written):
    answer = plot_spec(store, one_plot({"n": 100, "seed": 1, "part": bad}), numbers=False)
    assert answer["view"]["subset"]["part"] == written
    assert [f["code"] for f in answer["findings"] if "subset" in f["code"]] == ["bad_subset"]


def test_a_subset_key_that_is_a_list_or_object_becomes_its_count_in_fit():
    answer = {"set": {"name": "s"}, "dataset": {"name": "d"}, "nodes": {}, "rules": {}, "graph": [], "order": [], "cycles": [], "findings": [],
              "view": {"subset": {"n": 1, "extra": ["y" * 300] * 1000, "other": {str(i): "z" * 300 for i in range(1000)}}}}
    answer_module._fit(answer)
    sub = answer["view"]["subset"]
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES
    assert sub["extra_total"] == 1000 and sub["other_total"] == 1000 and sub["n"] == 1
    assert {"view.subset.extra", "view.subset.other"} <= set(answer["left_out"])


def test_the_size_returned_is_the_size_measured_with_left_out_and_the_totals(store):
    sizes = []
    for tail in range(0, 120, 3):
        answer = plot_spec(store, one_plot({"where": [{"key": "population", "op": "in", "values": [LONG + str(i)]} for i in range(660)] +
                                                     [{"key": "population", "op": "in", "values": ["y" * tail]}]}), numbers=False)
        sizes.append(answer_module._size(answer))
    assert max(sizes) <= MAX_ANSWER_BYTES


def test_an_error_is_kept_when_everything_lesser_goes():
    answer = {"set": {"name": "s"}, "dataset": {"name": "d"}, "nodes": {}, "rules": {}, "graph": [], "order": [], "cycles": [], "view": {"subset": {}},
              "findings": [{"level": "error", "code": "wrong_type", "panel": None, "path": "/a", "message": "m" * 400, "value": "v" * 400}] * 400 +
                          [{"level": "warning", "code": "w", "panel": None, "path": "", "message": "m" * 400}] * 100}
    answer_module._fit(answer)
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES
    assert sum(f["level"] == "error" for f in answer["findings"]) == 400
    assert not any(f["level"] == "warning" for f in answer["findings"])
    assert any(f["code"] == "answer_truncated" for f in answer["findings"]) and len(answer["left_out"]) == len(set(answer["left_out"]))
