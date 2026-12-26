"""A box or violin that looks like a distribution of cells and is made of a few group values, and keys the arrangement of the boxes leaves
without effect: ``check`` says both (step 6, points 6 and 7)."""
import pytest

from annzarro.agent.check import check_document
from annzarro.tests.agent.test_check_tier12_schema import document, make_facts, run

GENES = [{"gene": "g1"}, {"gene": "g2"}]


def plot(mode="violin", **cfg):
    return {"cell-gene-a": {"mode": mode, "sections": GENES, **cfg}}


def said(configs, code):
    return [f for f in run(configs) if f["code"] == code]


def axis(key="small", **more):
    return {"type": "obs", "key": key, **more}


@pytest.mark.parametrize("mode", ["violin", "box"])
def test_a_box_per_gene_over_three_groups_is_said_to_hold_three_values(mode):
    [f] = said(plot(mode, cellAxis=axis()), "few_values")
    assert f["level"] == "warning" and f["panel"] == "cell-gene-a" and f["path"].endswith("/boxes")
    assert "at most 3 values" in f["message"]
    assert "group_cells" in f["hint"] and "gene_cells" in f["hint"] and "swarm" in f["hint"]


def test_without_cell_groups_a_box_holds_one_value():
    [f] = said(plot(), "few_values")
    assert "at most 1 value" in f["message"] and "cellAxis" in f["hint"]


def test_levels_that_are_turned_off_are_not_counted():
    assert "at most 1 value" in said(plot(cellAxis=axis(unticked=["a", "b"])), "few_values")[0]["message"]
    assert "at most 2 values" in said(plot(cellAxis=axis(fixed=True, ticked=["a", "b"])), "few_values")[0]["message"]


def test_the_line_is_ten_values_for_a_violin_and_five_for_a_box():
    seven = plot("box", cellAxis=axis("ct", fixed=True, ticked=list("abcdefg")))
    assert said(seven, "few_values") == []
    seven["cell-gene-a"]["mode"] = "violin"
    assert len(said(seven, "few_values")) == 1
    assert said(plot("violin", cellAxis=axis("ct")), "few_values") == []


def test_boxes_over_cells_a_swarm_and_the_other_modes_are_not_said_to_hold_few():
    for configs in (plot(boxes="group_cells", cellAxis=axis()), plot(boxes="gene_cells", cellAxis=axis(), cells="groups"),
                    plot("swarm", cellAxis=axis()), plot("dots", cellAxis=axis()), plot("heatmap", cellAxis=axis())):
        assert said(configs, "few_values") == [], configs


def test_a_column_whose_levels_are_not_known_without_computing_says_nothing():
    assert said(plot(cellAxis=axis("score")), "few_values") == []


def test_the_groups_of_a_grouping_in_the_set_are_counted_as_the_product_of_its_factors():
    configs = plot(cellAxis={"type": "cell-group", "key": "cell-grouping-a"})
    configs["cell-grouping-a"] = {"partitionings": [{"source": {"type": "obs", "key": "small"}}]}
    assert "at most 3 values" in said(configs, "few_values")[0]["message"]
    configs["cell-grouping-a"]["partitionings"].append({"source": {"type": "obs", "key": "ct"}})
    assert said(configs, "few_values") == []


def test_a_group_over_genes_holds_the_rows_of_its_section():
    sig = {"genes": ["g1", "g2"], "down": []}
    configs = plot(boxes="group_genes", cellAxis=axis())
    assert "at most 2 values" in said(configs, "few_values")[0]["message"]          # two single genes run together as one section
    configs["gene-signature-a"] = {"genes": [f"g{i}" for i in range(12)]}
    configs["cell-gene-a"]["sections"] = [{"source": "gene-signature-a", "rows": "genes"}]
    assert said(configs, "few_values") == []
    configs["cell-gene-a"]["sections"] = [{"source": "gene-signature-a", "rows": "set"}]
    assert "at most 1 value" in said(configs, "few_values")[0]["message"]
    configs["gene-signature-a"] = sig
    configs["cell-gene-a"]["sections"] = [{"source": "gene-table-a", "rows": "genes"}]           # its rows are the filter's: not known here
    assert said(configs, "few_values") == []


def test_the_split_by_groups_that_gene_over_cells_leaves_out_is_named():
    [f] = said(plot(boxes="gene_cells", cellAxis=axis()), "key_ignored")
    assert f["level"] == "warning" and f["path"].endswith("/cellAxis")
    assert '`cells: "groups"`' in f["hint"] and "group_cells" in f["hint"]
    assert said(plot(boxes="gene_cells", cellAxis=axis(), cells="groups"), "key_ignored") == []
    assert said(plot(boxes="gene_cells"), "key_ignored") == []


@pytest.mark.parametrize("configs, key", [
    (plot(cells="groups", cellAxis=axis()), "cells"),
    (plot(boxes="group_genes", cells="groups", cellAxis=axis()), "cells"),
    (plot(boxes="gene_cells", cells="groups"), "cells"),
    (plot(boxes="group_cells", cellAxis=axis(), color={"stat": "fraction_of_cells"}), "color/stat"),
    (plot(boxes="gene_cells", scale="group"), "scale"),
    (plot("violin", boxes="group_cells", cellAxis=axis(), box={"points": "all"}), "box/points"),
])
def test_a_key_the_arrangement_leaves_without_effect_is_named(configs, key):
    [f] = said(configs, "key_ignored")
    assert f["level"] == "warning" and f["path"].endswith("cell-gene-a/" + key), f


def test_keys_that_act_and_keys_kept_for_another_mode_are_not_named():
    for configs in (plot(boxes="group_cells", cellAxis=axis(), cells="groups", color={"stat": "mean", "layer": "counts"}, scale="var"),
                    plot(cellAxis=axis(), color={"stat": "fraction_of_cells"}, scale="group"),
                    plot("box", cellAxis=axis(), box={"points": "all"}),
                    plot("box", boxes="gene_cells", box={"points": "all"}),
                    plot("violin", boxes="gene_cells", box={"violinPoints": "all"}),
                    plot("box", boxes="gene_cells", box={"violinPoints": "all"}),
                    plot("dots", cells="groups", boxes="gene_cells", cellAxis=axis(), scale="group"),
                    plot("swarm", boxes="group_cells", cellAxis=axis(), box={"points": "all"})):
        assert said(configs, "key_ignored") == [], configs


def said_of(cells, configs, subset=None, **kw):
    """The ``key_ignored`` findings on a dataset of ``cells`` cells."""
    facts = make_facts(n_obs=cells)
    facts.n_obs = cells
    doc = document(configs)
    if subset is not None:
        doc["view"]["subset"] = subset
    return [f for f in check_document(doc, facts, **kw).findings if f["code"] == "key_ignored"]


def test_all_values_on_a_violin_is_named_above_the_points_a_plot_draws():
    for boxes, more in (("gene_cells", {}), ("group_cells", {"cellAxis": axis()}), ("gene_cells", {"cellAxis": axis(), "cells": "groups"})):
        configs = plot(boxes=boxes, box={"violinPoints": "all"}, **more)
        assert said_of(2500, configs) == []                                  # two genes: 5,000 points
        [f] = said_of(2501, configs)
        assert f["level"] == "warning" and f["path"].endswith("cell-gene-a/box/violinPoints") and "up to 5,000 points" in f["message"]
    assert said_of(10 ** 6, plot(cellAxis=axis(), box={"violinPoints": "all"})) == []      # three group values a gene, however many cells
    assert len(said_of(100, plot(cellAxis=axis("ct"), box={"violinPoints": "all"}, sections=[{"gene": f"g{i}"} for i in range(17)]))) == 1


def test_what_a_condition_leaves_is_not_told_by_it():
    """The dataset's own size and the genes of the set decide, so two conditions that leave few and many cells read the same, and no count is said."""
    configs = plot(boxes="gene_cells", box={"violinPoints": "all"})
    few, many = ({"where": [{"col": "count", "op": "<", "values": [n]}]} for n in (10, 10_000))
    [a], [b] = said_of(20_000, configs, few, values=False), said_of(20_000, configs, many, values=False)
    assert a == b == said_of(20_000, configs, values=False)[0]
    assert "20,000" not in a["message"] and "20000" not in str(a)
    assert said_of(2000, configs, few, values=False) == said_of(2000, configs, many, values=False) == []
