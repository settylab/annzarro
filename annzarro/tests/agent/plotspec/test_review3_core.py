"""Review round 3 probes (local only): the two removed round-1 probes, inverted to assert the corrected behaviour."""
import copy

import pytest

from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluate import evaluate
from annzarro.core import get_reader
from annzarro.core import subset as cell_subset
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review3_core") / "store.zarr")


def document(subset):
    doc = copy.deepcopy(next(c for c in cs.CASES if c["name"] == "embedding_gene")["document"])
    doc["view"]["subset"] = subset
    return doc


def test_narrowed_spec_asked_by_panel_keeps_the_subset(path):
    doc = document({"n": 3000, "seed": 7})
    spec = build(doc, dataset=nh.DATASET)
    spec["order"] = [n for n in spec["order"] if n in spec["nodes"] or n == "view#subset"]
    keep = set(spec["nodes"])
    spec["graph"] = [e for e in spec["graph"] if e[0] in keep and e[1] in keep]
    answer = evaluate(spec, doc, lambda: (get_reader(str(path)), str(path)), values_setting=True, grant_tick=True, strict=False,
                      panel="cell-plot-a")
    shown = nh.number(answer, "cell-plot-a#draw", "draw.order", "order")
    print("PROBE3 narrowed then panel=:", shown)
    assert shown.get("by") != "server" or shown["value"]["n"] == 3000, shown


def test_refused_subset_on_a_large_store_falls_back_to_auto_not_every_cell(path, monkeypatch):
    monkeypatch.setattr(cell_subset, "DEFAULT_THRESHOLD", 5000)
    monkeypatch.setattr(cell_subset, "DEFAULT_SIZE", 3000)
    doc = document({"n": 3000, "seed": 7, "where": [{"col": "no_such_column", "op": "in", "values": ["x"]}]})
    spec = build(doc, dataset=nh.DATASET)
    spec["order"] = [n for n in spec["order"] if n in spec["nodes"] or n == "view#subset"]
    answer = evaluate(spec, doc, lambda: (get_reader(str(path)), str(path)), values_setting=True, grant_tick=True, strict=True)
    shown = nh.number(answer, "cell-plot-a#draw", "draw.order", "order")
    print("PROBE3 fallback:", shown, answer["view"]["subset"].get("fallback"))
    assert shown.get("by") != "server" or shown["value"]["n"] == 3000, shown
