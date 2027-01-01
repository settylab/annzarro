"""Names that look like numbers, in a choice of cells: "is" and "is not" take each name as it is written in the dataset.

Clusters and sub-clusters are often named 1, 1.1 and 1.10. Asked through the readers of both file types, for each way a name is stored. A
condition on order reads such names as numbers, as the table does, and one that holds a number and no name takes every name of that number.
"""
import anndata as ad
import h5py
import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.core import subset as cs
from annzarro.core.h5ad_reader import h5adReader
from annzarro.core.zarr_reader import ZarrReader

NAMES = ["1", "01", "1.0", "1.1", "1.10", "1e1", "10", "2", " 1.1", "1.1 ", "two words", "two\nlines", None]
CELLS = NAMES * 3
HOLDS = [name for name in NAMES if name is not None]
#: the ways a column can be stored; a plain array of text has no missing value: it is an empty text there
STORED = ["category", "text", "fixed"]


@pytest.fixture(scope="module", params=["zarr", "h5ad"])
def dataset(request, tmp_path_factory):
    obs = pd.DataFrame(index=[f"cell{i}" for i in range(len(CELLS))])
    obs["category"] = pd.Categorical(CELLS)
    obs["text"] = np.array([name or "" for name in CELLS], dtype=object)
    obs["number"] = pd.Categorical([[1, 2, 10][i % 3] for i in range(len(CELLS))])
    obs["whole"] = pd.array([[1, 2, 10, None][i % 4] for i in range(len(CELLS))], dtype="Int64")
    data = ad.AnnData(np.ones((len(CELLS), 2), dtype="f4"), obs=obs)
    path = str(tmp_path_factory.mktemp("names") / f"names.{request.param}")
    if request.param == "zarr":
        data.write_zarr(path)
        zarr.open_group(path, mode="r+")["obs"]["fixed"] = np.array([name or "" for name in CELLS], dtype="U12")
        zarr.consolidate_metadata(path)
        return ZarrReader(), path
    data.write_h5ad(path)
    with h5py.File(path, "r+") as store:
        store["obs"]["fixed"] = np.array([name or "" for name in CELLS], dtype="S12")
    return h5adReader(), path


def cells_of(dataset, *where):
    reader, path = dataset
    cs.clear()
    return cs.resolve(reader, path, {"n": None, "where": list(where)}).indices.tolist()


def those(test):
    return [i for i, name in enumerate(CELLS) if test(name)]


@pytest.mark.parametrize("col", STORED)
@pytest.mark.parametrize("name", HOLDS)
def test_is_takes_the_cells_of_that_name_alone(dataset, col, name):
    assert cells_of(dataset, {"col": col, "op": "in", "values": [name]}) == those(lambda it: it == name)


@pytest.mark.parametrize("col", STORED)
@pytest.mark.parametrize("name", HOLDS)
def test_is_not_with_empty_leaves_out_the_cells_of_that_name_alone(dataset, col, name):
    keeps = {"any": [{"col": col, "op": "not_in", "values": [name]}, {"col": col, "op": "empty"}]}
    assert cells_of(dataset, keeps) == those(lambda it: it != name)


@pytest.mark.parametrize("name", HOLDS)
def test_is_not_alone_leaves_out_the_cells_of_that_name_alone(dataset, name):
    assert cells_of(dataset, {"col": "category", "op": "not_in", "values": [name]}) == those(lambda it: it != name)


@pytest.mark.parametrize("col", STORED)
def test_a_condition_on_order_reads_the_names_as_numbers(dataset, col):
    small = {"1", "01", "1.0", "1.1", "1.10", " 1.1", "1.1 "}
    assert cells_of(dataset, {"col": col, "op": "<", "value": 2, "as": "number"}) == those(lambda it: it in small)
    assert cells_of(dataset, {"col": col, "op": "between", "value": [2, 10], "as": "number"}) == those(lambda it: it in {"2", "10", "1e1"})


@pytest.mark.parametrize("col", STORED)
def test_a_choice_that_holds_a_number_takes_every_name_of_that_number(dataset, col):
    """A choice of cells kept from an earlier release holds the number alone: which name was meant is not in it."""
    assert cells_of(dataset, {"col": col, "op": "==", "value": 1.1, "as": "number"}) == those(lambda it: it in {"1.1", "1.10", " 1.1", "1.1 "})


def test_categories_that_are_numbers_are_asked_as_numbers_and_by_their_text(dataset):
    twos = [i for i in range(len(CELLS)) if i % 3 == 1]
    assert cells_of(dataset, {"col": "number", "op": "==", "value": 2}) == twos
    assert cells_of(dataset, {"col": "number", "op": "in", "values": ["2"]}) == twos


@pytest.mark.parametrize("read", [{}, {"as": "number"}])
def test_whole_numbers_with_missing_ones_are_asked_as_numbers(dataset, read):
    """A missing number is not the number named: "is not" leaves out the cells of that number alone."""
    ones, others = ([i for i in range(len(CELLS)) if i % 4 in at] for at in ((0,), (1, 2, 3)))
    assert cells_of(dataset, {"col": "whole", "op": "==", "value": 1, **read}) == ones
    assert cells_of(dataset, {"col": "whole", "op": "!=", "value": 1, **read}) == others


def test_a_change_of_dataset_keeps_the_very_name(dataset):
    reader, path = dataset
    cs.clear()
    asked = cs.parse_spec({"n": None, "where": [{"col": "category", "op": "in", "values": ["1.1", "1.100"]}]})
    carried, report = cs.carry_spec(reader, path, asked)
    assert carried.canonical()["where"] == [{"col": "category", "op": "in", "values": ["1.1"]}]
    assert [lost["values"] for lost in report["missing_values"]] == [["1.100"]]
