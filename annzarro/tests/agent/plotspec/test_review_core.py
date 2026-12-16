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


def test_probe_the_page_falls_back_to_auto_which_is_not_every_cell_on_a_large_store(path, monkeypatch):
    """data-manager.js _resolveSubset: a refused subset is replaced by 'auto'; above the threshold auto is a sample, not every cell."""
    monkeypatch.setattr(cell_subset, "DEFAULT_THRESHOLD", 5000)
    monkeypatch.setattr(cell_subset, "DEFAULT_SIZE", 3000)
    reader = get_reader(str(path))
    auto = cell_subset.resolve(reader, str(path), "auto", None)
    assert auto is not None and len(auto.indices) == 3000
    bad = run(document(BAD), path)
    shown = nh.number(bad, "cell-plot-a#draw", "draw.order", "order")
    print("PROBE draw order after a refused subset:", shown)
    assert shown.get("by") == "server" and shown["value"]["n"] == st.N_OBS != len(auto.indices)


def test_probe_an_int_output_that_is_nan_raises_outside_the_refusal_path():
    with pytest.raises((ValueError, OverflowError)):
        bounds.present("int", float("nan"))


def test_probe_a_spec_narrowed_as_lane_11_narrows_then_asked_by_panel_skips_the_subset(path):
    """answer._narrow (local/v0100-m3b-tool) keeps only edges between kept nodes: view#subset's edges go. Asked again with panel=, the
    evaluator's own closure no longer reaches view#subset, ctx.rows stays None and every cell is read."""
    doc = document({"n": 3000, "seed": 7})
    spec = build(doc, dataset=nh.DATASET)
    spec["order"] = [n for n in spec["order"] if n in spec["nodes"] or n == "view#subset"]
    keep = set(spec["nodes"])
    spec["graph"] = [e for e in spec["graph"] if e[0] in keep and e[1] in keep]
    answer = evaluate(spec, doc, lambda: (get_reader(str(path)), str(path)), values_setting=True, grant_tick=True, strict=True,
                      panel="cell-plot-a")
    shown = nh.number(answer, "cell-plot-a#draw", "draw.order", "order")
    print("PROBE narrowed then panel=:", shown, "subset numbers:", answer["view"]["subset"].get("numbers"))
    assert shown.get("by") == "server" and shown["value"]["n"] == st.N_OBS
