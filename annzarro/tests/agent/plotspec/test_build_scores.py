"""The stored options of a score as the builder reads them (``build._stored_input``): the layer, and whose ``scoreOptions`` count.

A gene table keeps its score options under ``scoreOptions`` (gene-table.js); a gene signature keeps them flat and the page never reads a
``scoreOptions`` key on it (gene-signature.js). The gate is the schema (``panel_schema()``), not a type name: a stray ``scoreOptions`` on a
signature must not change its layer. If the gate is removed (options read on any panel), the signature below, whose own ``input`` is empty,
is scored on layer ``counts``, and ``test_a_stray_score_options_on_a_signature_is_not_read`` fails.
"""
import json

import pytest

from annzarro.agent.plotspec.build import build
from annzarro.agent.schema import panel_schema
from annzarro.core import gene_score as gs
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

UP = st.GENES[0:6]
STRAY = {"input": "counts", "layers": ["counts"], "offered": ["sum"]}


def score_node(panel_id, cfg):
    return build(cm.panel_set("scores", {panel_id: cfg}), dataset=nh.DATASET)["nodes"].get(panel_id + "#score")


def signature_score(**stored):
    """The score of a signature with ``stored`` as its own options (no ``input`` or ``method`` unless given)."""
    return score_node("gene-signature-a", {"id": "gene-signature-a", "title": "a", "genes": list(UP), "down": [], "version": 1, **stored})


def table_score(**table):
    return score_node("gene-table-a", {"id": "gene-table-a", "columns": [], "filteredGenes": [UP[0]], **table})


def layers(node):
    return [(s["rule"], s["input"]) for s in node["steps"]]


# ------------------------------------------------------------------------------------------------ a signature

@pytest.mark.parametrize("stored, layer", [({"layers": ["counts"]}, "X"), ({"input": "", "layers": ["", "counts", "other"]}, "X"), ({"input": "", "layers": []}, "X"),
                                           ({"input": "lognorm", "layers": ["counts"]}, "lognorm"), ({"input": "X"}, "X"), ({}, "X"),
                                           ({"input": 5}, "X"), ({"input": True}, "X"), ({"input": ["counts"]}, "X"), ({"input": None}, "X")])
def test_the_builder_reads_the_layer_of_a_stored_score_as_the_page_does(stored, layer):
    assert layers(signature_score(method="mean", **stored)) == [("score.mean@1", layer)]


def test_a_stray_score_options_on_a_signature_is_not_read():
    node = signature_score(input="X", method="mean", scoreOptions=dict(STRAY))
    assert layers(node) == [("score.mean@1", "X")], node["steps"]
    assert layers(signature_score(input="", method="mean", scoreOptions=dict(STRAY))) == [("score.mean@1", "X")]


def test_the_score_node_reads_the_subset_as_its_row_input():
    configs = {"gene-signature-s": cm.signature("gene-signature-s", cm.UP[:3])}
    spec = build(cm.panel_set("subset", configs, subset={"n": 2500, "seed": 11}), dataset=nh.DATASET)
    assert spec["nodes"]["gene-signature-s#score"]["inputs"] == ["gene-signature-s#genes", "view#subset"]
    assert ["view#subset", "gene-signature-s#score", "rows"] in spec["graph"]


# ------------------------------------------------------------------------------------------------ a gene table

def test_only_the_gene_table_declares_score_options_among_the_score_panels():
    types = panel_schema()["panelTypes"]
    assert {t for t, e in types.items() if "score" in (e.get("aspects") or {})} == {"gene-table", "gene-signature"}
    assert {t for t, e in types.items() if "scoreOptions" in (e.get("keys") or {})} == {"gene-table"}


@pytest.mark.parametrize("options, layer", [(STRAY, "counts"), ({"input": "", "layers": ["counts"]}, "X"), ({"input": 5, "layers": [3, "counts"]}, "X")])
def test_a_gene_table_reads_its_score_options(options, layer):
    assert layers(table_score(scoreOptions={"method": "mean", **options})) == [("score.mean@1", layer)]


def test_a_gene_table_reads_its_score_options_not_its_top_level():
    for own in ("X", ""):
        node = table_score(method="sum", input="counts", offered=["sum"], layers=["counts"], scoreOptions={"method": "mean", "input": own})
        assert layers(node) == [("score.mean@1", "X")]


@pytest.mark.parametrize("options", ["junk", [], 3, None])
def test_a_gene_table_whose_score_options_is_no_dict_takes_nothing_from_its_top_level(options):
    assert table_score(method="sum", input="counts", offered=["sum"], layers=["counts"], scoreOptions=options) is None


# ------------------------------------------------------------------------------------------------ the seed the page sends

#: a stored seed: what ``JSON.stringify`` of the page's double sends, and whether the server takes it
SENT = {"9223372036854775807": ("9223372036854776000", False), "18446744073709551616": ("18446744073709552000", False),
        "1e300": ("1e+300", False), "9.2e18": ("9200000000000000000", True), "4611686018427387904": ("4611686018427388000", True),
        "9007199254740993": ("9007199254740992", True), "1152921504606846976": ("1152921504606847000", True)}


@pytest.mark.parametrize("method", ["mean", "zscore_mean"])
def test_the_server_takes_or_refuses_the_seed_the_page_sends_also_for_a_method_that_reads_none(method):
    for stored, (sent, taken) in SENT.items():
        raw = {"genes": ["a"], "down": [], "input": "X", "method": method, "seed": json.loads(sent)}
        if taken:
            assert gs.parse_recipe(raw).seed == json.loads(sent), stored
        else:
            with pytest.raises(gs.ScoreError):
                gs.parse_recipe(raw)
