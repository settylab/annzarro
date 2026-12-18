"""The gate on a stored score's ``scoreOptions`` (build.py ``_stored_pair``): only a panel whose schema declares the key reads it.

A gene table keeps its score options under ``scoreOptions`` (gene-table.js); a gene signature keeps them flat and the page never reads a
``scoreOptions`` key on it (gene-signature.js). The gate is the schema (``panel_schema()``), not a type name: a stray ``scoreOptions`` on a
signature must change neither its layer nor its ``offered`` list. If the gate is removed (options read on any panel), the signature
below is scored on layer ``counts`` and keeps ``offered``, and ``test_a_stray_score_options_on_a_signature_is_not_read`` fails.
"""
import pytest

from annzarro.agent.plotspec.build import build
from annzarro.agent.schema import panel_schema
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_review3_export_stats import UP

DS = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
STRAY = {"input": "counts", "layers": ["counts"], "offered": ["sum"]}


def score_node(panel_id, cfg):
    return build(cm.panel_set("gate", {panel_id: cfg}), dataset=DS)["nodes"][panel_id + "#score"]


def test_the_schema_names_the_panel_that_declares_score_options():
    types = panel_schema()["panelTypes"]
    assert {t for t, e in types.items() if "scoreOptions" in (e.get("keys") or {})} == {"gene-table"}


def test_a_stray_score_options_on_a_signature_is_not_read():
    node = score_node("gene-signature-a", cm.signature("gene-signature-a", UP, method="mean", scoreOptions=dict(STRAY)))
    assert [(s["rule"], s["input"]) for s in node["steps"]] == [("score.mean@1", "X")], node["steps"]
    assert "offered" not in (node.get("settings") or {}), node.get("settings")


@pytest.mark.parametrize("options,layer", [(STRAY, "counts"), ({"input": "", "layers": ["counts"]}, "counts")])
def test_a_gene_table_reads_its_score_options(options, layer):
    node = score_node("gene-table-a", {"id": "gene-table-a", "columns": [], "filteredGenes": [UP[0]], "scoreOptions": {"method": "mean", **options}})
    assert [(s["rule"], s["input"]) for s in node["steps"]] == [("score.mean@1", layer)], node["steps"]
