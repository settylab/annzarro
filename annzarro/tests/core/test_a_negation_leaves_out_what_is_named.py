"""A negation leaves out the cells that hold what it names, and nothing else: a cell without a value stays.

One truth, counted here from the values the columns are made of; the server reads the stored file. Every kind of column: names stored
as categories, as text, and as text with a mark for the missing ones (there an empty text is a value of its own), whole numbers and
decimals, categories that are numbers, True/False; with missing values, without one, and with nothing else.

- "is not one of", "is not", and the negations of the text conditions; alone, in a group, and with "is not empty" beside them.
- A number of cells asked for is drawn from all that pass, the ones without a value too.
- Every other condition takes no cell without a value.
"""
import anndata as ad
import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.core import subset as cs
from annzarro.core.h5ad_reader import h5adReader
from annzarro.core.zarr_reader import ZarrReader

N = 60
#: what a cell holds, by its place: None is no value
PARTS = {"some": lambda these: [these[i % len(these)] if i % 4 else None for i in range(N)], "none": lambda these: [these[i % len(these)] for i in range(N)],
         "all": lambda these: [None] * N}
NAMES, NUMBERS = ["1", "01", "1.1", "T cell", "<LOD>"], [0, 1, 2, 3.5]
KINDS = {"category": NAMES, "text": NAMES, "marked_text": [*NAMES, ""], "whole": [0, 1, 2, 3], "decimal": NUMBERS, "number_category": NUMBERS, "yes_no": [True, False]}
HELD = {(kind, part): PARTS[part](these) for kind, these in KINDS.items() for part in PARTS}


def _stored(kind, held):
    if kind == "category":
        return pd.Categorical(held, categories=NAMES)
    if kind == "number_category":
        return pd.Categorical(held, categories=NUMBERS)
    if kind == "text":
        return np.array(["" if v is None else v for v in held], dtype=object)      # a text column holds an empty text where there is none
    if kind == "decimal":
        return np.array([np.nan if v is None else v for v in held], dtype="f4")
    return pd.array(held, dtype={"whole": "Int64", "yes_no": "boolean", "marked_text": "string"}[kind])


@pytest.fixture(scope="module")
def nullable_text():
    with ad.settings.override(allow_write_nullable_strings=True):
        yield


@pytest.fixture(scope="module", params=["zarr", "h5ad"])
def dataset(request, tmp_path_factory, nullable_text):
    obs = pd.DataFrame({f"{kind}_{part}": _stored(kind, held) for (kind, part), held in HELD.items()}, index=[f"cell{i}" for i in range(N)])
    path = str(tmp_path_factory.mktemp("negation") / f"cells.{request.param}")
    data = ad.AnnData(np.ones((N, 2), dtype="f4"), obs=obs)
    if request.param == "zarr":
        data.write_zarr(path)
        zarr.consolidate_metadata(path)
        return ZarrReader(), path
    data.write_h5ad(path)
    return h5adReader(), path


def cells(dataset, *where, n=None):
    reader, path = dataset
    cs.clear()
    got = cs.resolve(reader, path, {"n": n, "seed": 0, "where": list(where)})
    return list(range(N)) if got is None else got.indices.tolist()


def those(kind, part, test):
    return [i for i, v in enumerate(HELD[kind, part]) if test(v)]


def _text(v):
    return {True: "true", False: "false"}[v] if isinstance(v, bool) else str(v)


@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("kind", KINDS)
def test_is_not_one_of(dataset, kind, part):
    col, one, two = f"{kind}_{part}", KINDS[kind][1], KINDS[kind][0]
    stays = those(kind, part, lambda v: v is None or v != one)
    assert cells(dataset, {"col": col, "op": "not_in", "values": [_text(one)]}) == stays
    assert cells(dataset, {"col": col, "op": "not_in", "values": [_text(one), _text(two)]}) == those(kind, part, lambda v: v is None or v not in (one, two))
    # as a table's "Not" was copied before, and as its days were
    assert cells(dataset, {"any": [{"col": col, "op": "not_in", "values": [_text(one)]}, {"col": col, "op": "empty"}]}) == stays
    with_value = those(kind, part, lambda v: v not in (None, "", one))
    assert cells(dataset, {"col": col, "op": "not_in", "values": [_text(one)]}, {"col": col, "op": "not_empty"}) == with_value
    assert cells(dataset, {"all": [{"col": col, "op": "not_in", "values": [_text(one)]}, {"col": col, "op": "not_empty"}]}) == with_value


@pytest.mark.parametrize("read", [{}, {"as": "number"}])
@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("kind", ["whole", "decimal", "number_category"])
def test_is_not_a_number(dataset, kind, part, read):
    col = f"{kind}_{part}"
    assert cells(dataset, {"col": col, "op": "!=", "value": 1, **read}) == those(kind, part, lambda v: v is None or v != 1)
    # "Not between" of a table is "below or above": it finds values outside the range, and takes no cell without one
    outside = [{"col": col, "op": "<", "value": 1, **read}, {"col": col, "op": ">", "value": 2, **read}]
    assert cells(dataset, {"any": outside}) == those(kind, part, lambda v: v is not None and not 1 <= v <= 2)


@pytest.mark.parametrize("read", [{}, {"as": "number"}])
@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("kind", ["category", "text", "marked_text"])
def test_is_not_a_number_on_names(dataset, kind, part, read):
    """A saved choice from an earlier release: a name that is no number is not the number named, one that is it goes, marked as a number or not."""
    assert cells(dataset, {"col": f"{kind}_{part}", "op": "!=", "value": 1, **read}) == those(kind, part, lambda v: v not in ("1", "01"))


@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("kind", ["category", "text", "marked_text"])
def test_the_negations_of_the_text_conditions(dataset, kind, part):
    for op, holds in (("contains", lambda v: "1" in v), ("starts_with", lambda v: v.startswith("1")), ("ends_with", lambda v: v.endswith("1"))):
        assert cells(dataset, {"col": f"{kind}_{part}", "op": f"not_{op}", "value": "1"}) == those(kind, part, lambda v: v is None or not holds(v)), op


@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("kind", KINDS)
def test_every_other_condition_takes_no_cell_without_a_value(dataset, kind, part):
    col, one = f"{kind}_{part}", KINDS[kind][1]
    assert cells(dataset, {"col": col, "op": "in", "values": [_text(one)]}) == those(kind, part, lambda v: v is not None and v == one)
    assert cells(dataset, {"col": col, "op": "not_empty"}) == those(kind, part, lambda v: v not in (None, ""))
    if kind in ("whole", "decimal", "number_category"):
        for op, holds in (("==", lambda v: v == 1), ("<", lambda v: v < 1), ("<=", lambda v: v <= 1), (">", lambda v: v > 1), (">=", lambda v: v >= 1)):
            assert cells(dataset, {"col": col, "op": op, "value": 1}) == those(kind, part, lambda v: v is not None and holds(v)), op
        assert cells(dataset, {"col": col, "op": "between", "value": [1, 2]}) == those(kind, part, lambda v: v is not None and 1 <= v <= 2)


def test_a_number_of_cells_is_drawn_from_all_that_pass(dataset):
    where = {"col": "decimal_some", "op": "!=", "value": 1}
    passing = cells(dataset, where)
    rank = cs.rank_keys(N, 0)
    drawn = cells(dataset, where, n=30)
    assert drawn == sorted(sorted(passing, key=lambda i: rank[i])[:30])
    assert any(HELD["decimal", "some"][i] is None for i in drawn)


def test_a_balanced_choice_counts_the_cells_without_a_value_as_a_group(dataset):
    reader, path = dataset
    cs.clear()
    got = cs.resolve(reader, path, {"n": 20, "seed": 0, "balance": "category_some", "where": [{"col": "category_some", "op": "not_in", "values": ["1"]}]})
    held = [HELD["category", "some"][i] for i in got.indices.tolist()]
    assert {name: held.count(name) for name in (None, *NAMES)} == {None: 4, "1": 0, "01": 4, "1.1": 4, "T cell": 4, "<LOD>": 4}
