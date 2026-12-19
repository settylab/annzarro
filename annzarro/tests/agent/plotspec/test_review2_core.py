"""Review round 2 probes, core: the subset fallback, the walk order, the gate and leaks after the refactor."""
import copy
import json

import numpy as np
import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluators import EVALUATORS
from annzarro.core import get_reader
from annzarro.core import subset as cell_subset
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

SITE = {"subset_threshold": 4000, "subset_size": 2600}
BALANCE_BAD = {"n": 2000, "seed": 3, "balance": "no_such_column"}
PART_BAD = {"n": 2000, "seed": 3, "part": 9}


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review2_core") / "store.zarr")


def doc_of(name, subset):
    doc = copy.deepcopy(next(c for c in cs.CASES if c["name"] == name)["document"])
    doc["view"]["subset"] = subset
    return doc


def numbers_of(answer):
    return {n: v.get("numbers") for n, v in answer["nodes"].items()}


@pytest.mark.parametrize("name", ["grouping_mixed", "signature_score", "linked_panels"])
@pytest.mark.parametrize("bad", [BALANCE_BAD, PART_BAD], ids=["balance", "part"])
def test_fallback_numbers_equal_the_explicit_auto_spec(path, name, bad):
    """auto at (4000, 2600) on 9,000 cells is n 2600 seed 0 (core.subset.auto_spec): every later number must equal that subset's."""
    fell = nh.run(doc_of(name, dict(bad)), path, site=SITE)
    assert nh.number(fell, "view#subset", "subset.rank", "taken")["why"] == "refused"
    assert fell["view"]["subset"]["fallback"] == {"to": "auto", "n": 2600}
    explicit = nh.run(doc_of(name, {"n": 2600, "seed": 0}), path)
    assert nh.number(explicit, "view#subset", "subset.rank", "taken")["value"] == 2600
    a, b = numbers_of(fell), numbers_of(explicit)
    assert a == b
    assert any(v for v in a.values())                      # something was computed


def test_fallback_rows_equal_the_products_auto(path):
    config = {"ui_subset_threshold": SITE["subset_threshold"], "ui_subset_size": SITE["subset_size"]}
    want = np.sort(np.asarray(cell_subset.resolve(get_reader(str(path)), str(path), "auto", config).indices, dtype=np.int64))
    explicit = nh.run(doc_of("embedding_gene", {"n": 2600, "seed": 0}), path)
    assert nh.number(explicit, "view#subset", "subset.rank", "rows") == nh.held("cells:int64", want)


def test_a_site_seed_is_carried_into_the_fallback(path):
    """A site that moves ui.defaults.subset_seed opens on other cells: the fallback uses that seed, as the page does."""
    config = {"ui_subset_threshold": 4000, "ui_subset_size": 2600, "ui_subset_seed": 5}
    seeded = np.sort(np.asarray(cell_subset.resolve(get_reader(str(path)), str(path), "auto", config).indices, dtype=np.int64))
    fell = nh.run(doc_of("embedding_gene", dict(PART_BAD)), path, site={**SITE, "subset_seed": 5})
    explicit5 = nh.run(doc_of("embedding_gene", {"n": 2600, "seed": 5}), path)
    explicit0 = nh.run(doc_of("embedding_gene", {"n": 2600, "seed": 0}), path)
    assert nh.number(explicit5, "view#subset", "subset.rank", "rows") == nh.held("cells:int64", seeded)
    assert numbers_of(fell) == numbers_of(explicit5)
    assert numbers_of(fell) != numbers_of(explicit0)


def test_the_default_subset_of_a_spec_takes_the_sites_seed():
    """The builder writes the default subset with the site's seed (n only above the threshold)."""
    doc = cs.CASES[0]["document"]
    doc = {**doc, "view": {k: v for k, v in doc["view"].items() if k != "subset"}}
    big = dict(nh.DATASET, n_obs=9000)
    spec = build(doc, dataset=big, site={"subset_threshold": 4000, "subset_size": 2600, "subset_seed": 5})
    assert (spec["view"]["subset"]["n"], spec["view"]["subset"]["seed"]) == (2600, 5)
    small = build(doc, dataset=big, site={"subset_threshold": 40000, "subset_size": 2600, "subset_seed": 5})
    assert small["view"]["subset"]["n"] is None


def test_subset_last_in_order_never_gives_every_cell(path):
    doc = doc_of("embedding_gene", {"n": 2600, "seed": 0})
    spec = build(doc, dataset=nh.DATASET)
    spec["order"] = [n for n in spec["order"] if n != "view#subset"] + ["view#subset"]
    answer = ev.evaluate(spec, doc, lambda: (get_reader(str(path)), str(path)), values_setting=True, grant_tick=True, strict=False)
    for nid, node in answer["nodes"].items():
        for rule, outs in (node.get("numbers") or {}).items():
            for name, out in outs.items():
                if out.get("by") == "server" and isinstance(out.get("value"), dict) and "n" in out["value"]:
                    assert out["value"]["n"] != st.N_OBS, (nid, rule, name)


@pytest.mark.parametrize("gate", [(False, True), (True, False), (False, False)])
def test_gate_opens_no_reader_with_a_refused_subset_and_a_site(path, gate):
    def spy():
        raise AssertionError("reader opened")
    doc = doc_of("signature_score", dict(BALANCE_BAD))
    spec = build(doc, dataset=nh.DATASET)
    answer = ev.evaluate(spec, doc, spy, values_setting=gate[0], grant_tick=gate[1], strict=True, site=SITE)
    assert answer["numbers"] == {"status": "not_allowed"}
    assert "fallback" not in answer["view"]["subset"]
    held = json.dumps({"nodes": {n: v.get("numbers") for n, v in answer["nodes"].items()}, "subset": answer["view"]["subset"]})
    assert '"by": "server"' not in held and "2600" not in held and '"seconds"' not in json.dumps(answer["numbers"])
    assert all(o["value"] is None and o["why"] == "not_allowed" for v in answer["nodes"].values() for outs in (v.get("numbers") or {}).values() for o in outs.values())


def test_an_exception_text_never_reaches_the_answer(path, monkeypatch):
    secret = "SECRET-VALUE-31337"

    def broken(ctx, nid, node, step):
        raise RuntimeError(secret)

    def broken_auto(ctx):
        raise KeyError(secret)
    from annzarro.agent.plotspec.evaluators import subset as subset_evaluator
    monkeypatch.setitem(EVALUATORS, "subset.rank", broken)
    monkeypatch.setattr(subset_evaluator, "auto_rows", broken_auto)
    answer = nh.run(doc_of("signature_score", {"n": 2000, "seed": 1}), path, strict=False, site=SITE)
    assert secret not in json.dumps(answer)
    assert answer["view"]["subset"]["fallback"] == {"to": "auto", "failed": True}
    for node in answer["nodes"].values():
        for outs in (node.get("numbers") or {}).values():
            for out in outs.values():
                assert out.get("by") != "server" or out["value"] is None or not isinstance(out["value"], dict) or "n" not in out["value"]


def test_refused_auto_under_strict_is_an_answer_not_a_crash(path, monkeypatch):
    from annzarro.agent.plotspec.evaluators import subset as subset_evaluator

    def refuse(ctx):
        raise ev.Refused("unavailable", "x")
    monkeypatch.setattr(subset_evaluator, "auto_rows", refuse)
    answer = nh.run(doc_of("grouping_mixed", dict(PART_BAD)), path, strict=False)
    nums = [o for n in answer["nodes"].values() for outs in (n.get("numbers") or {}).values() for o in outs.values()]
    assert nums and all(o.get("by") != "server" for o in nums if o.get("value") is not None)


@pytest.mark.parametrize("at, kept", [
    ({"points": 3000, "area_px2": 12.5}, {"points": 3000, "area_px2": 12.5}),
    ({"points": float("inf"), "ok": 1}, {"ok": 1}),
    ({"flag": True, "nested": {"a": 1}, "list": [1], "none": None, "text": "x"}, {"text": "x"}),
    ({"t": "y" * 129, "k" * 129: 1, "fine": 2}, {"fine": 2}),
    ({f"k{i}": i for i in range(40)}, {f"k{i}": i for i in range(16)}),
    ({}, None), ("points", None), ([1], None), (None, None),
])
def test_a_page_numbers_at_is_cleaned(at, kept):
    assert ev._clean_at(at) == kept
