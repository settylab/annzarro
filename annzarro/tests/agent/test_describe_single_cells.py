"""For an agent without Values a group of one cell is counted and not named, and a value that one cell has is not told."""
import anndata
import numpy as np
import pandas as pd
import pytest

from annzarro.agent import describe_dataset

N = 12


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("single") / "a.zarr")
    lone = np.full(N, np.nan)
    lone[3] = 41.5
    obs = pd.DataFrame({"donor": pd.Categorical(["big"] * 8 + ["pair"] * 2 + ["LONE_1", "LONE_2"]), "id": pd.Categorical([f"P{i:02d}" for i in range(N)]),
                        "age": np.arange(N, dtype=float), "lone": lone}, index=[f"c{i}" for i in range(N)])
    var = pd.DataFrame({"symbol": pd.Categorical(["S1", "S2", "S3"])}, index=["g1", "g2", "g3"])
    anndata.AnnData(np.ones((N, 3), dtype="float32"), obs=obs, var=var).write_zarr(path)
    return path


def _columns(found, axis="obs"):
    return {c["name"]: c for c in found["stats"][axis]}


def test_a_group_of_one_cell_is_counted_and_not_named(store):
    found = describe_dataset(store, stats=True, name_single=False)
    donor, ident = _columns(found)["donor"], _columns(found)["id"]
    assert donor["levels"] == [{"level": "big", "cells": 8}, {"level": "pair", "cells": 2}]
    assert (donor["single_cell_levels"], donor["levels_total"], donor["levels_listed"]) == (2, 4, 2)
    assert ident["levels"] == [] and ident["single_cell_levels"] == N
    assert not any(name in str(found) for name in ("LONE_", "P00", "P11"))


def test_a_value_of_one_cell_is_not_told_and_a_range_of_many_is(store):
    columns = _columns(describe_dataset(store, stats=True, name_single=False))
    assert (columns["lone"]["min"], columns["lone"]["max"], columns["lone"]["missing"]) == (None, None, N - 1)
    assert (columns["age"]["min"], columns["age"]["max"]) == (0.0, 11.0)


def test_names_nobody_counted_are_left_out_and_said_to_be_in_stats(store):
    found = describe_dataset(store, name_single=False)
    assert not any("first_labels" in c for c in found["obs"]["columns"]) and "stats" in found["group_names"]
    assert not any(name in str(found) for name in ("LONE_", "P00", "big"))


def test_the_columns_of_the_genes_and_an_agent_with_values_get_every_name(store):
    genes = describe_dataset(store, stats=True, name_single=False)
    assert [v["level"] for v in _columns(genes, "var")["symbol"]["levels"]] == ["S1", "S2", "S3"] and genes["var"]["columns"][0]["first_labels"] == ["S1", "S2", "S3"]
    full = describe_dataset(store, stats=True)
    assert {v["level"] for v in _columns(full)["donor"]["levels"]} == {"big", "pair", "LONE_1", "LONE_2"} and _columns(full)["lone"]["max"] == 41.5
    assert "group_names" not in full and "single_cell_levels" not in _columns(full)["donor"]
