"""What ``check``'s loop finding says of chains that pass through one panel twice, by different parts of it. The finding comes from the
plot specification's element graph (design-0100-plot-spec.md section 5, Q26 (a)): its nodes are the parts of a panel (a table's filter, its
shown column, a grouping's groups and statistic) and an edge exists only where one part is computed from another. A chain that passes through a
panel twice is a loop only when a part feeds itself. The page's own graph (``static/js/utils/panel-references.js`` ``dependsOn``) is pinned over the
same four documents by ``annzarro/tests/js/reference-chains.test.mjs``; the two now agree on all four.
"""
import pytest

from annzarro.agent.check import check_document


def doc(configs):
    return {"name": "t", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": k} for k in configs], "controlState": {},
                                                     "panelConfigs": configs}}}


def loops(document):
    return [f["value"] for f in check_document(document, None).findings if f["code"] == "reference_loop"]


def codes(document):
    return {f["code"] for f in check_document(document, None).findings}


def condition(column_key):
    return {"logic": "AND", "criteria": [{"origData": column_key, "condition": "=", "value": ["x"]}]}


# D1: the rows passing table A's filter make grouping B; A shows B as a column and does not filter on it.
# By parts: A.filter -> B.groups -> A.column. No part feeds itself.
TABLE = {"id": "cell-table-a", "columns": [{"type": "cell-group", "key": "cell-grouping-b"}]}
GROUPING_OF_TABLE = {"id": "cell-grouping-b", "partitionings": [{"source": {"type": "table", "key": "cell-table-a"}}]}

# D2: the score of gene table A's genes makes grouping B; A shows B's statistic per gene as a column.
GENE_TABLE = {"id": "gene-table-a", "columns": [{"type": "group-stat", "key": "cell-grouping-b", "column": "mean"}]}
GROUPING_OF_SCORE = {"id": "cell-grouping-b",
                     "partitionings": [{"source": {"type": "gene-score", "key": "gene-table-a"}, "binning": {"method": "equal_count"}}]}


def test_a_table_that_only_shows_a_grouping_made_from_its_rows_is_no_loop():
    """D1, acyclic by parts (A.filter -> B.groups -> A.column): ALLOWED, as the page opens and computes it."""
    assert loops(doc({"cell-table-a": TABLE, "cell-grouping-b": GROUPING_OF_TABLE})) == []


def test_the_same_table_filtered_on_that_column_is_refused_as_a_loop_of_panels():
    """D1 closed (A.column:B -> A.filter): a true loop, REFUSED, with the finding's words and panel path as before."""
    table = {**TABLE, "searchBuilderConfig": condition("cell-group_cell-grouping-b_main")}
    result = check_document(doc({"cell-table-a": table, "cell-grouping-b": GROUPING_OF_TABLE}), None)
    found = [f for f in result.findings if f["code"] == "reference_loop"]
    assert [f["value"] for f in found] == ["cell-grouping-b -> cell-table-a -> cell-grouping-b"]
    assert found[0]["level"] == "error" and found[0]["message"] == "Panels point at each other in a circle."


def test_a_group_statistic_column_that_is_only_shown_is_no_loop():
    """D2, acyclic by parts: ALLOWED, as before."""
    assert "reference_loop" not in codes(doc({"gene-table-a": GENE_TABLE, "cell-grouping-b": GROUPING_OF_SCORE}))


def test_a_true_loop_through_a_group_statistic_filter_is_refused():
    """D2 closed: A filters on the statistic of a grouping made from A's own genes. REFUSED (a miss before): the page shows "Circular references"."""
    table = {**GENE_TABLE, "searchBuilderConfig": condition("group-stat_cell-grouping-b_mean")}
    assert loops(doc({"gene-table-a": table, "cell-grouping-b": GROUPING_OF_SCORE})) == ["cell-grouping-b -> gene-table-a -> cell-grouping-b"]


def test_a_plot_that_reads_one_table_by_two_ways_is_no_loop():
    """A plot masked by table T and coloured by a grouping made from T: two paths into the plot, nothing computed from the plot."""
    document = doc({"cell-table-t": {"id": "cell-table-t"},
                    "cell-grouping-b": {"id": "cell-grouping-b", "partitionings": [{"source": {"type": "table", "key": "cell-table-t"}}]},
                    "cell-plot-a": {"id": "cell-plot-a", "tableFilter": "cell-table-t", "color": {"type": "cell-group", "key": "cell-grouping-b"}}})
    assert "reference_loop" not in codes(document)


def test_the_site_defaults_are_public():
    """The builder reads them (the default subset); a private name would be an import across modules."""
    from annzarro.agent import check
    assert check.site_defaults()["subset_threshold"] > 0 and not hasattr(check, "_site_defaults")


# A document the first tiers already refuse is not read by the loop test: the builder assumes well-formed values.
MALFORMED = {
    "criteria_is_a_number": {"name": "t", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-table-a"}],
                             "panelConfigs": {"cell-table-a": {"searchBuilderConfig": {"criteria": 7}}}}}},
    "signature_down_holds_an_object": {"name": "t", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "gene-signature-s"}, {"type": "tile", "id": "cell-gene-a"}],
                                       "panelConfigs": {"gene-signature-s": {"down": [{}]}, "cell-gene-a": {"sections": [{"source": "gene-signature-s", "rows": "set"}]}}}}},
}


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_a_malformed_document_gives_its_own_finding_and_no_exception(name):
    result = check_document(MALFORMED[name], None)
    assert {"wrong_type"} <= {f["code"] for f in result.findings}
    assert "reference_loop" not in {f["code"] for f in result.findings}


def test_a_ring_of_three_groupings_reads_in_the_direction_each_points():
    """x is partitioned by y, y by z, z by x: the value follows "points at", as the page's findCycle and the earlier check did."""
    def grouping(me, source):
        return {"id": me, "partitionings": [{"source": {"type": "cell-group", "key": source}}]}
    ring = doc({"cell-grouping-x": grouping("cell-grouping-x", "cell-grouping-y"), "cell-grouping-y": grouping("cell-grouping-y", "cell-grouping-z"),
                "cell-grouping-z": grouping("cell-grouping-z", "cell-grouping-x")})
    assert loops(ring) == ["cell-grouping-x -> cell-grouping-y -> cell-grouping-z -> cell-grouping-x"]
