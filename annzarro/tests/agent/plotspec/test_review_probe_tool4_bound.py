"""Review probes (tool round 4, B1/M3: the answer's bound) of ``plot_spec`` at 225d8b1f2. Each test asserts the correct behaviour and FAILS
on the defect it names; a fix makes it pass. ``_fit``'s own ``assert`` is caught and turned into the probe's failure, so a failure reads as the
defect, never as setup."""
import json
import logging

import pytest

from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

LONG = "x" * 390                   # under TEXT_CHARS: ``_clean`` cuts no string of it


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("probe_tool4_bound") / "plot.zarr")


def one_plot(subset=None, **envelope):
    doc = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset=subset)
    doc.update(envelope)
    return doc


def answer_of(dataset, document, **kw):
    """``plot_spec``'s answer; the bound's own assert firing is the defect, reported as a failure."""
    try:
        return plot_spec(dataset, document, **kw)
    except AssertionError as error:
        pytest.fail(f"_fit's assert fired on a reachable input: {error}")


# ------------------------------------------------------------------------------------------------ P1: view.subset.n / seed copied raw

@pytest.mark.parametrize("key", ["n", "seed"])
def test_P1_a_subset_n_or_seed_that_is_a_long_list_still_fits(store, key):
    """build._subset (build.py:157) copies ``n`` and ``seed`` as given; ``_fit`` cuts ``where``/``balance``/``part`` but never these, so a
    400 KB list (each string under the 400-char cut) leaves the answer over the bound and the assert fires. check_panel_set does not refuse a
    non-int ``n``; the MCP body cap is 16 MiB, and the CLI reads the file as is."""
    answer = answer_of(store, one_plot({key: [LONG] * 1000}), numbers=False)
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES


def test_P1_b_a_subset_n_that_is_a_large_object_still_fits(store):
    """As P1a with ``n`` an object of 1,000 keys."""
    answer = answer_of(store, one_plot({"n": {f"k{i}": LONG for i in range(1000)}}), numbers=False)
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES


def test_P1_c_a_set_file_on_disk_with_a_long_subset_n_still_fits(store, tmp_path):
    """The CLI path (``annzarro panel-sets spec DATASET FILE``): the same document read from a file."""
    path = tmp_path / "set.json"
    path.write_text(json.dumps(one_plot({"n": [LONG] * 1000})))
    answer = answer_of(store, str(path), numbers=False)
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES


# ------------------------------------------------------------------------------------------------ P2: left_out is added after the last measure

def _near_bound(store, tail):
    """A document whose answer, after the elements, graph, order, panels and findings go, is within a few hundred bytes of the bound."""
    return one_plot({"n": [LONG] * 665 + ["y" * tail]})


def test_P2_left_out_is_measured_with_the_answer(store):
    """answer.py:225-231: the final loop stops as soon as the answer fits, and only then ``left_out`` (about 60 bytes) is written, so an
    answer that fit by less than that is over the bound. Any cut that lands just under the bound has this hole, not only ``n``."""
    over = []
    for tail in range(0, 260, 10):
        try:
            answer = plot_spec(store, _near_bound(store, tail), numbers=False)
        except AssertionError:
            over.append(tail)
            continue
        if answer_module._size(answer) > MAX_ANSWER_BYTES:
            over.append(tail)
    assert not over, f"over the bound once left_out was written, for tails {over}"


def test_P2_left_out_names_each_part_once(store):
    """answer.py:216-229: ``findings`` is appended in the while loop and again in the final loop, so ``left_out`` says it twice."""
    seen = []
    for tail in range(0, 260, 10):
        try:
            answer = plot_spec(store, _near_bound(store, tail), numbers=False)
        except AssertionError:
            continue
        left = answer.get("left_out", [])
        if len(left) != len(set(left)):
            seen.append((tail, left))
    assert not seen, seen


# ------------------------------------------------------------------------------------------------ P3: the check's errors go before the subset's conditions

def test_P3_the_checks_error_survives_when_cutting_the_subset_conditions_alone_fits(store):
    """answer.py:213-224: the while loop pops every finding (errors too, down to the cut note) before ``view.subset.where`` becomes its count;
    here cutting ``where`` alone gives an answer of under 1 KB, and the error that says the set is broken is lost. The docstring says the
    *lesser* findings go."""
    where = [{"key": "population", "op": "in", "values": ["v" * 390 + str(i)]} for i in range(1000)]
    answer = answer_of(store, one_plot({"where": where}, description=5), numbers=False)
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES and "view.subset.where" in answer["left_out"]
    assert any(f.get("level") == "error" for f in answer["findings"]), (answer_module._size(answer), answer["findings"])
