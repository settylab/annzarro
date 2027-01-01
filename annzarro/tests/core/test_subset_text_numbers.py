"""Number conditions of a cell subset on numbers that are stored as text (clusters "0" to "4").

With "as": "number", which the copy of a table's filter writes, a text that is a number counts as it, as in the table: "01", "1.0"
and " 1" are 1. Without it a text passes no number condition, as before, but for "is not": that leaves out the number named and nothing else,
marked or not.
"""
import numpy as np
import pytest

from annzarro.core.subset import SubsetError, _Codes, _Values, _kind_fits, parse_spec, select_indices

#: text -> the number the browser reads (NaN: none)
NUMBERS = {"0": 0, "1": 1, "01": 1, "1.0": 1, " 1 ": 1, "+1": 1, "2": 2, "-3": -3, ".5": .5, "2.": 2, "1e1": 10, "0x10": 16,
           "": np.nan, "x": np.nan, "1 2": np.nan, "1_0": np.nan, "nan": np.nan, "inf": np.nan, "1e999": np.nan, "-": np.nan, "1,5": np.nan, None: np.nan}
TEXT = [t for t in NUMBERS for _ in range(3)]
X = np.array([NUMBERS[t] for t in TEXT], dtype=float)
CATS = [t for t in NUMBERS if t is not None]
OPS = {"==": np.equal, "!=": np.not_equal, "<": np.less, "<=": np.less_equal, ">": np.greater, ">=": np.greater_equal}


def _rows(where, kind):
    codes = np.array([-1 if t is None else CATS.index(t) for t in TEXT], dtype=np.int16)
    stored = {"text": lambda name: None, "category": lambda name: (codes, CATS)}[kind]
    rows, _ = select_indices(len(TEXT), parse_spec({"n": None, "where": where}), lambda name: TEXT, stored)
    return rows.tolist()


@pytest.mark.parametrize("kind", ["text", "category"])
@pytest.mark.parametrize("value", [0, 1, 1.5, -3])
@pytest.mark.parametrize("op", OPS)
def test_read_as_numbers(kind, op, value):
    want = np.flatnonzero(OPS[op](X, value) & (~np.isnan(X) | (op == "!="))).tolist()     # "is not" takes the texts that are no number, and None
    assert (len(want) < len(TEXT)) == ((op, value) != ("!=", 1.5)) and bool(want) == ((op, value) != ("==", 1.5) and (op, value) != ("<", -3))
    assert _rows([{"col": "c", "op": op, "value": value, "as": "number"}], kind) == want


@pytest.mark.parametrize("kind", ["text", "category"])
def test_between_read_as_numbers(kind):
    want = np.flatnonzero((X >= 0) & (X <= 1)).tolist()
    assert _rows([{"col": "c", "op": "between", "value": [1, 0], "as": "number"}], kind) == want


@pytest.mark.parametrize("kind", ["text", "category"])
@pytest.mark.parametrize("op", [*(op for op in OPS if op != "!="), "between"])
def test_a_condition_of_an_old_link_passes_no_text_as_before(kind, op):
    cond = {"col": "c", "op": op, "value": [0, 1] if op == "between" else 1}
    assert _rows([cond], kind) == []
    assert parse_spec({"n": None, "where": [cond]}).key() == ('{"n":null,"seed":0,"where":[{"col":"c","op":"%s","value":%s}]}'
                                                              % (op, "[0,1]" if op == "between" else "1"))


@pytest.mark.parametrize("kind", ["text", "category"])
def test_is_not_of_an_old_link_leaves_out_the_texts_of_that_number_alone(kind):
    cond = {"col": "c", "op": "!=", "value": 1}
    assert _rows([cond], kind) == [i for i, text in enumerate(TEXT) if text not in ("1", "01", "1.0", " 1 ", "+1")]
    assert parse_spec({"n": None, "where": [cond]}).key() == '{"n":null,"seed":0,"where":[{"col":"c","op":"!=","value":1}]}'


def test_the_mark_is_kept_in_the_key_and_anything_else_is_refused():
    spec = {"n": None, "seed": 0, "where": [{"col": "c", "op": "<", "value": 3, "as": "number"}]}
    assert parse_spec(spec).canonical() == spec
    assert parse_spec(spec).key().endswith('{"col":"c","op":"<","value":3,"as":"number"}]}')
    with pytest.raises(SubsetError, match="'as' can only be"):
        parse_spec({"n": None, "where": [{"col": "c", "op": "<", "value": 3, "as": "text"}]})


def test_a_dataset_switch_keeps_the_condition_on_text_and_on_numbers():
    marked, plain = (parse_spec({"n": None, "where": [{"col": "c", "op": "<", "value": 3, **more}]}).where[0] for more in ({"as": "number"}, {}))
    for col, fits in ((_Codes([0, 1], ["0", "1"]), False), (_Values(["0", "1"]), False), (_Values(np.array([0., 1.])), True)):
        assert _kind_fits(marked, col) and _kind_fits(plain, col) == fits
        assert col.mask(marked).tolist() == [True, True]
