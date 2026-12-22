"""A table's computed columns in the check: a formula and the line of the selection tool are columns, and their form is judged as the page reads it."""
import pytest

from annzarro.tests.agent.test_check_tier12_schema import codes

SCORE = {"type": "obs", "key": "score", "column": ""}
FORMULA = {"type": "derived", "key": "score * 2", "column": "", "formula": {"f": "$0 * 2", "of": [SCORE], "text": "score * 2"}}
LINE = {"type": "derived", "key": "a - 2·b", "column": "", "expr": {"y": SCORE, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "m": 2}}
OF_THE_TABLE = {**FORMULA, "formula": {"f": "$0 + 1", "of": [{"col": "obs_score_main"}], "text": "score + 1"}}


def formula_of(*operands):
    return {**FORMULA, "formula": {"f": "$0 * 2", "of": list(operands), "text": "t"}}


def found(column, **more):
    return codes({"cell-table-a": {"columns": [column], **more}})


@pytest.mark.parametrize("column", [FORMULA, LINE, {**FORMULA, "name": "Twice"}, {**SCORE, "name": "Counts"}, {**SCORE, "name": None},
                                    formula_of(LINE), {**FORMULA, "formula": {"f": "[$7] * $0", "of": [SCORE], "text": "t"}}])
def test_a_computed_column_is_a_column(column):
    assert found(column) == []


def test_a_formula_reads_another_column_of_the_table():
    assert codes({"cell-table-a": {"columns": [SCORE, OF_THE_TABLE]}}) == []


def test_a_formula_that_reads_itself_is_an_error():
    itself = {**FORMULA, "key": "a", "formula": {"f": "$0 + 1", "of": [{"col": "derived_a_main"}], "text": "a"}}
    assert codes({"cell-table-a": {"columns": [itself]}}) == [("error", "reference_loop", "cell-table-a/columns/0/formula/of/0/col")]


def test_the_fold_of_the_filter_is_a_known_key():
    assert found(SCORE, filterFolded=True) == []


def formula(**changes):
    return {**FORMULA, "formula": {**FORMULA["formula"], **changes}}


@pytest.mark.parametrize("column,code,path", [
    ({k: v for k, v in FORMULA.items() if k != "formula"}, "missing_key", "formula"),
    (formula(f=2), "wrong_type", "formula/f"),
    (formula(f=None), "missing_key", "formula/f"),
    (formula(f=""), "missing_key", "formula/f"),
    (formula(f="$0 + $1"), "bad_format", "formula/f"),
    (formula(of=[]), "bad_format", "formula/f"),
    (formula(of=None), "missing_key", "formula/of"),
    (OF_THE_TABLE, "reference_missing", "formula/of/0/col"),
    (formula_of(FORMULA), "missing_key", "formula/of/0/expr"),
    (formula(of=["score"]), "wrong_type", "formula/of/0"),
    (formula(of=[{**SCORE, "key": "gone"}]), "field_missing", "formula/of/0/key"),
    (formula(of=[{"type": "var", "key": "symbol"}]), "bad_source_type", "formula/of/0/type"),
    ({**LINE, "expr": {**LINE["expr"], "m": "2"}}, "wrong_type", "expr/m"),
    ({**LINE, "expr": {**LINE["expr"], "x": None}}, "missing_key", "expr/x"),
])
def test_a_computed_column_the_page_cannot_compute_is_an_error(column, code, path):
    assert ("error", code, f"cell-table-a/columns/0/{path}") in found(column)


def test_a_computed_column_is_one_of_a_table_only():
    assert ("error", "bad_source_type", "cell-plot-a/x/type") in codes({"cell-plot-a": {"x": FORMULA}})
