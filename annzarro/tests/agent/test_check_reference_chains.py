"""What ``check``'s loop test (``annzarro.agent.check._references``) says of chains that pass through one panel twice, by different
parts of it. A characterization: these tests pin the behaviour of today, right or wrong (design-0100-plot-spec.md section 5 says which
is which). The loop test's nodes are whole panels and its edges are every ``panelRef`` and every data reference of type ``cell-group``,
``table`` or ``gene-score``; it reads no filter condition. The page's own graph (``static/js/utils/panel-references.js`` ``dependsOn``)
differs in both directions: ``annzarro/tests/js/reference-chains.test.mjs`` pins that side over the same four documents.
"""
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


def test_a_table_that_only_shows_a_grouping_made_from_its_rows_is_refused_as_a_loop_of_panels():
    """Today: REFUSED. The chain has no loop by parts, and the page opens and computes it."""
    assert loops(doc({"cell-table-a": TABLE, "cell-grouping-b": GROUPING_OF_TABLE})) == ["cell-grouping-b -> cell-table-a -> cell-grouping-b"]


def test_the_same_table_filtered_on_that_column_is_refused_too_and_no_differently():
    """A true loop (A.filter -> B.groups -> A.column -> A.filter) gets the same finding as the chain above: the check cannot tell them apart."""
    table = {**TABLE, "searchBuilderConfig": condition("cell-group_cell-grouping-b_main")}
    assert loops(doc({"cell-table-a": table, "cell-grouping-b": GROUPING_OF_TABLE})) == ["cell-grouping-b -> cell-table-a -> cell-grouping-b"]


def test_a_group_statistic_column_is_no_edge_so_the_chain_through_a_gene_table_passes():
    """Today: ALLOWED, because ``group-stat`` is not one of the reference types the loop test follows."""
    assert "reference_loop" not in codes(doc({"gene-table-a": GENE_TABLE, "cell-grouping-b": GROUPING_OF_SCORE}))


def test_a_true_loop_through_a_group_statistic_filter_is_not_seen():
    """Today: ALLOWED, a miss. A filters on the statistic of a grouping made from A's own genes; the page shows "Circular references"."""
    table = {**GENE_TABLE, "searchBuilderConfig": condition("group-stat_cell-grouping-b_mean")}
    assert "reference_loop" not in codes(doc({"gene-table-a": table, "cell-grouping-b": GROUPING_OF_SCORE}))


def test_a_plot_that_reads_one_table_by_two_ways_is_no_loop():
    """A plot masked by table T and coloured by a grouping made from T: two paths into the plot, nothing computed from the plot."""
    document = doc({"cell-table-t": {"id": "cell-table-t"},
                    "cell-grouping-b": {"id": "cell-grouping-b", "partitionings": [{"source": {"type": "table", "key": "cell-table-t"}}]},
                    "cell-plot-a": {"id": "cell-plot-a", "tableFilter": "cell-table-t", "color": {"type": "cell-group", "key": "cell-grouping-b"}}})
    assert "reference_loop" not in codes(document)
