"""Review probes (local only): the walk's handling of a refused subset, and bounds on a non-finite int."""
import copy

import numpy as np
import pytest

from annzarro.agent.plotspec import bounds
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluate import evaluate
from annzarro.core import get_reader
from annzarro.core import subset as cell_subset
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review_core") / "store.zarr")


def document(subset):
    doc = copy.deepcopy(next(c for c in cs.CASES if c["name"] == "embedding_gene")["document"])
    doc["view"]["subset"] = subset
    return doc


def run(doc, path):
    spec = build(doc, dataset=nh.DATASET)
    spec["order"] = [n for n in spec["order"] if n in spec["nodes"] or n == "view#subset"]
    return evaluate(spec, doc, lambda: (get_reader(str(path)), str(path)), values_setting=True, grant_tick=True, strict=True)


BAD = {"n": 3000, "seed": 7, "where": [{"col": "no_such_column", "op": "in", "values": ["x"]}]}


def server_numbers(answer):
    return {(nid, rule, out): v for nid, node in answer["nodes"].items() for rule, outs in (node.get("numbers") or {}).items()
            for out, v in outs.items() if v.get("by") == "server"}


def test_probe_a_refused_subset_leaves_later_numbers_given_by_server_over_every_cell(path):
    bad = run(document(BAD), path)
    whole = run(document(None), path)
    assert nh.number(bad, "view#subset", "subset.rank", "taken")["why"] == "refused"
    given = server_numbers(bad)
    print("PROBE later server numbers after a refused subset:", len(given), sorted({k[1] for k in given}))
    assert given, "no later number is given (the defect is absent)"
    assert given == server_numbers(whole), "the later numbers are not those over every cell"


def test_probe_an_int_output_that_is_nan_raises_outside_the_refusal_path():
    with pytest.raises((ValueError, OverflowError)):
        bounds.present("int", float("nan"))


