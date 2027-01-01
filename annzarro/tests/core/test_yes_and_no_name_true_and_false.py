"""A column of true and false is shown as Yes and No, and either pair of words names its values, in any case.

The value in the file is asked: a text is named as it is written, whatever it says. The columns are written by anndata and read from the
stored file; the cells are counted here from the values they are made of.
"""
import json
from pathlib import Path

import anndata as ad
import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.core import subset as cs
from annzarro.core.h5ad_reader import h5adReader
from annzarro.core.zarr_reader import ZarrReader

N = 60
WHOLE = [i % 3 == 0 for i in range(N)]
GAPS = [None if i % 4 == 0 else v for i, v in enumerate(WHOLE)]
WORDS = ["Yes", "yes", "true", "TRUE", "No", "1"]
TEXT = [WORDS[i % len(WORDS)] for i in range(N)]
HELD = {"plain": WHOLE, "nullable": GAPS, "category": GAPS, "text": TEXT, "text_category": TEXT}


def _write(folder, form, columns):
    obs = pd.DataFrame(columns, index=[f"cell{i}" for i in range(N)])
    path = str(folder / f"cells.{form}")
    data = ad.AnnData(np.ones((N, 2), dtype="f4"), obs=obs)
    if form == "zarr":
        data.write_zarr(path)
        zarr.consolidate_metadata(path)
        return ZarrReader(), path
    data.write_h5ad(path)
    return h5adReader(), path


@pytest.fixture(scope="module", params=["zarr", "h5ad"])
def dataset(request, tmp_path_factory):
    return _write(tmp_path_factory.mktemp("yes_no"), request.param, {
        "plain": np.array(WHOLE), "nullable": pd.array(GAPS, dtype="boolean"), "category": pd.Categorical(GAPS, categories=[False, True]),
        "text": np.array(TEXT, dtype=object), "text_category": pd.Categorical(TEXT)})


def cells(dataset, *where):
    reader, path = dataset
    cs.clear()
    got = cs.resolve(reader, path, {"n": None, "where": list(where)})
    return list(range(N)) if got is None else got.indices.tolist()


def those(column, test):
    return [i for i, v in enumerate(HELD[column]) if test(v)]


@pytest.mark.parametrize("word, value", [("Yes", True), ("yes", True), ("YES", True), ("true", True), ("True", True), ("TRUE", True),
                                         ("No", False), ("no", False), ("false", False), ("FALSE", False)])
@pytest.mark.parametrize("column", ["plain", "nullable", "category"])
def test_either_word_names_the_value(dataset, column, word, value):
    assert cells(dataset, {"col": column, "op": "in", "values": [word]}) == those(column, lambda v: v is value)
    assert cells(dataset, {"col": column, "op": "not_in", "values": [word]}) == those(column, lambda v: v is not value)


@pytest.mark.parametrize("column", ["plain", "nullable", "category"])
def test_both_words_for_one_value_are_that_value(dataset, column):
    assert cells(dataset, {"col": column, "op": "in", "values": ["Yes", "true"]}) == those(column, lambda v: v is True)
    assert cells(dataset, {"col": column, "op": "not_in", "values": ["Yes", "No"]}) == those(column, lambda v: v is None)


@pytest.mark.parametrize("column", ["plain", "nullable", "category"])
def test_another_word_names_nothing(dataset, column):
    for word in ("1", "0", "y", "Yes.", ""):
        assert cells(dataset, {"col": column, "op": "in", "values": [word]}) == []
        assert cells(dataset, {"col": column, "op": "not_in", "values": [word]}) == list(range(N))


@pytest.mark.parametrize("word", WORDS)
@pytest.mark.parametrize("column", ["text", "text_category"])
def test_a_text_is_named_as_it_is_written(dataset, column, word):
    assert cells(dataset, {"col": column, "op": "in", "values": [word]}) == those(column, lambda v: v == word)
    assert cells(dataset, {"col": column, "op": "not_in", "values": [word]}) == those(column, lambda v: v != word)


CASES = json.loads((Path(cs.__file__).parents[1] / "tests" / "js" / "yes-no-cases.json").read_text())


@pytest.mark.parametrize("word", CASES["words"])
def test_each_word_names_the_values_of_the_table_the_page_holds_too(word):
    """All its values stand in one column, read cell by cell and as categories."""
    values = [case["value"] for case in CASES["values"]]
    want = [word in case["named_by"] for case in CASES["values"]]
    codes = cs._Codes(range(len(values)), values)
    for op, passes in (("in", want), ("not_in", [not w for w in want])):
        cond = cs.Condition("c", op, (word,))
        assert cs._condition_mask(cond, values).tolist() == codes.mask(cond).tolist() == passes


@pytest.mark.parametrize("column", ["plain", "nullable", "category"])
def test_the_text_conditions_and_the_groups_know_true_and_false(dataset, column):
    assert cells(dataset, {"col": column, "op": "contains", "value": "ru"}) == those(column, lambda v: v is True)
    assert cells(dataset, {"col": column, "op": "contains", "value": "yes"}) == []
    assert (cs.value_text(True), cs.value_text(np.False_)) == ("true", "false")


@pytest.mark.parametrize("op", ["in", "not_in"])
@pytest.mark.parametrize("column", ["plain", "nullable", "category"])
def test_a_choice_carried_to_another_dataset_keeps_the_word(dataset, column, op):
    reader, path = dataset
    spec = cs.parse_spec({"n": None, "where": [{"col": column, "op": op, "values": ["Yes", "true"]}]})
    kept, report = cs.carry_spec(reader, path, spec)
    assert (kept.where, report["dropped"], report["missing_values"]) == (spec.where, [], [])


def test_a_carried_word_that_names_nothing_there_is_said(tmp_path):
    reader, path = _write(tmp_path, "zarr", {"c": pd.Categorical([True] * N, categories=[True]), "t": pd.Categorical(["yes"] * N)})
    spec = cs.parse_spec({"n": None, "where": [{"col": "c", "op": "in", "values": ["Yes", "No"]}, {"col": "t", "op": "in", "values": ["Yes", "yes"]}]})
    kept, report = cs.carry_spec(reader, path, spec)
    assert [c.values for c in kept.where] == [("Yes",), ("yes",)]
    assert report["missing_values"] == [{"col": "c", "values": ["No"], "more": 0}, {"col": "t", "values": ["Yes"], "more": 0}]
