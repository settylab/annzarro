"""The server's Cell-Gene statistics (annzarro/core/group_statistics.py, slice A7a) against the browser's, through the
shared oracle ``tests/data/oracle/group_statistics.json`` (written from cell-gene-model.js and sections.js by
``export_group_statistics_json.mjs``; a Node test keeps it current): every statistic of every gene, the pooled
references, every scaling of matrices with missing values, a constant row and column, ``acrossGroups``, and every gene
step of a one-row section. 1e-12 relative; NaN exactly where the JavaScript gives NaN.
"""
import json
import os

import numpy as np
import pytest

from annzarro.core import group_statistics as st

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "oracle",
                    "group_statistics.json")
ORACLE = json.load(open(PATH, encoding="utf-8"))
SIZES = ORACLE["sizes"]
G = len(SIZES)
MOMENTS = {k: np.asarray(v, dtype=np.float64).reshape(G, 5) for k, v in ORACLE["moments"].items()}


def arr(values):
    return np.array([np.nan if v is None else v for v in values], dtype=np.float64)


def same(mine, want):
    mine, want = np.asarray(mine, dtype=np.float64), arr(want)
    assert np.array_equal(np.isnan(mine), np.isnan(want)), (mine, want)
    np.testing.assert_allclose(mine, want, rtol=1e-12, atol=0, equal_nan=True)


@pytest.mark.parametrize("case", ORACLE["columns"], ids=lambda c: f"{c['gene']}-{c['stat']}")
def test_every_statistic_of_every_gene(case):
    m = None if case["stat"] == "count" else MOMENTS[case["gene"]]
    same(st.statistic_column(case["stat"], m, G, SIZES), case["values"])


@pytest.mark.parametrize("case", ORACLE["references"], ids=lambda c: f"{c['gene']}-{c['counted']}")
def test_the_pooled_reference(case):
    mean, sd = st.pooled_reference(MOMENTS[case["gene"]], case["counted"])
    same([mean, sd], [case["mean"], case["sd"]])


@pytest.mark.parametrize("case", ORACLE["matrices"], ids=lambda c: c["stat"])
def test_every_scaling_and_the_set_row_reference(case):
    values, rows, groups = arr(case["values"]), case["rows"], case["groups"]
    refs = [(np.nan if a is None else a, np.nan if b is None else b) for a, b in case["references"]]
    assert set(case["scaled"]) == set(st.SCALINGS)
    for scaling, want in case["scaled"].items():
        same(st.scale(values, rows, groups, scaling, refs if scaling == "z_pooled" else None), want)
    for r, want in enumerate(case["across"]):
        same(st.across_groups(values, r, groups), want)


@pytest.mark.parametrize("case", ORACLE["combined"], ids=lambda c: f"{c['step']}-{c['stat']}-{'+'.join(c['genes'])}")
def test_every_gene_step_of_a_one_row_section(case):
    inputs = [MOMENTS[g] for g in case["genes"]]
    same(st.combine_rows(case["step"], case["stat"], inputs, G), case["values"])
    one = st.RowCombiner(case["step"], case["stat"], G)
    for m in inputs:
        one.add(m)
    assert np.array_equal(one.out(), st.combine_rows(case["step"], case["stat"], inputs, G), equal_nan=True)


def test_groups_turned_off_leave_the_rest_and_the_reference():
    off = ORACLE["off"]
    m = MOMENTS[off["gene"]][off["on"]]                       # narrowMoments
    k = len(off["on"])
    column = st.statistic_column("mean_vs_rest", m, k)
    same(column, off["mean_vs_rest"])
    ref = st.pooled_reference(m)
    same(ref, off["reference"])
    same(st.scale(column, 1, k, "z_pooled", [ref]), off["z_pooled"])


def test_the_oracle_covers_the_hard_cases():
    m = MOMENTS
    assert (m["expressed"][:, 0] == 0).any()                        # an empty group
    assert (m["expressed"][:, 0] == 1).any()                        # a group of one cell
    assert (m["none_expressing"][:, 3] == 0).all()                   # no expressing cell anywhere
    assert (m["signed"][:, 1] < 0).any()                             # negative values
    assert {c["stat"] for c in ORACLE["columns"]} == set(st.STATISTIC_IDS)
    assert {c["step"] for c in ORACLE["combined"]} == set(st.ROW_STEPS)
