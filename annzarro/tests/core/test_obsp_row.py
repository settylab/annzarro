"""One row of an obsp matrix as the cells that have a value (core/obsp_row.py), and an obsp source that names its row.

The row is read from csr, csc and dense matrices and equals what the stored matrix holds; what a read costs is sized
from the metadata and refused above the limits; an obsp source with ``row`` gives the same values as the one that
names the cell, and needs neither the cell names nor the cell cap.
"""
import numpy as np
import pytest

from annzarro.core import cell_sources as cs
from annzarro.core import get_reader, read_guard
from annzarro.core import obsp_row
from annzarro.core.gene_score import ScoreError
from annzarro.tests.core.cell_sources_store import make_cell_store
from annzarro.tests.core.gene_score_store import N_OBS

ROWS = (0, 41, N_OBS - 1)


@pytest.fixture(scope="module", params=["zarr", "h5ad"])
def made(request, tmp_path_factory):
    suffix = ".zarr" if request.param == "zarr" else ".h5ad"
    return make_cell_store(tmp_path_factory.mktemp("row") / f"s{suffix}", "csc", request.param)


def _dense_of(columns, values, n):
    out = np.full(n, np.nan, dtype=np.float64)
    out[columns] = values
    return out


@pytest.mark.parametrize("row", ROWS)
@pytest.mark.parametrize("key", ["knn_csr", "knn_csc", "dense_p"])
def test_the_row_is_what_the_stored_matrix_holds(made, key, row):
    path, e = made
    reader = get_reader(path)
    if key == "knn_csc" and path.endswith(".h5ad"):
        with pytest.raises(ScoreError) as info:
            obsp_row.read_row(reader, path, key, row)
        assert info.value.reason == "obsp_row_too_costly"
        return
    columns, values, width = obsp_row.read_row(reader, path, key, row)
    assert width == N_OBS
    assert (np.diff(columns) > 0).all()
    if key == "dense_p":
        want = e["dense_p"][row]
        assert columns.tolist() == list(range(N_OBS)) and np.array_equal(values, want)
        return
    row_of = e["knn"].tocsr()[row]
    assert columns.tolist() == sorted(row_of.indices.tolist())
    assert np.array_equal(_dense_of(columns, values, N_OBS)[columns], e["knn"].toarray()[row][columns])


def test_a_row_outside_the_matrix_and_a_missing_key_are_refused(made):
    path, _ = made
    reader = get_reader(path)
    with pytest.raises(ScoreError) as info:
        obsp_row.read_row(reader, path, "knn_csr", N_OBS)
    assert (info.value.status, info.value.reason) == (400, "row_invalid")
    with pytest.raises(ScoreError) as info:
        obsp_row.read_row(reader, path, "nope", 0)
    assert info.value.status == 404


def test_a_csc_row_is_refused_by_the_stored_entries_it_would_scan(made, cost_limit):
    path, e = made
    if path.endswith(".h5ad"):
        pytest.skip("zarr reader only")
    reader = get_reader(path)
    stored = int(e["knn"].nnz)
    cost_limit(obsp_row_scan_max_entries=stored)
    obsp_row.read_row(reader, path, "knn_csc", 3)                            # exactly the limit is allowed
    cost_limit(obsp_row_scan_max_entries=stored - 1)
    with pytest.raises(ScoreError) as info:
        obsp_row.read_row(reader, path, "knn_csc", 3)
    assert (info.value.status, info.value.reason) == (422, "obsp_row_too_costly")
    assert info.value.extra == {"entries": stored, "limit": stored - 1}
    obsp_row.read_row(reader, path, "knn_csr", 3)                            # csr is not limited by the scan


def test_a_dense_row_over_the_read_limit_is_refused_and_a_csr_row_is_not(made, monkeypatch):
    path, _ = made
    reader = get_reader(path)
    monkeypatch.setattr(read_guard, "limit_bytes", lambda: N_OBS * obsp_row.ENTRY_BYTES - 1)
    with pytest.raises(read_guard.ReadTooLargeError):
        obsp_row.read_row(reader, path, "dense_p", 3)
    obsp_row.read_row(reader, path, "knn_csr", 3)                            # a few entries


def test_a_csr_row_reads_two_entries_of_the_pointer_not_all_of_it(tmp_path_factory, monkeypatch):
    path, _ = make_cell_store(tmp_path_factory.mktemp("ptr") / "s.zarr", "csc", "zarr")
    reader = get_reader(path)
    seen = []
    with cs.root(reader, path) as store:
        indptr_cls = type(store["obsp"]["knn_csr"]["indptr"])
        real = indptr_cls.__getitem__

        def spy(self, item):
            if self.shape == store["obsp"]["knn_csr"]["indptr"].shape:
                seen.append(item)
            return real(self, item)
        monkeypatch.setattr(indptr_cls, "__getitem__", spy)
        obsp_row.read_row(reader, path, "knn_csr", 7)
    pointer = [i for i in seen if isinstance(i, slice) and i.start == 7 and i.stop == 9]
    assert pointer and not [i for i in seen if i == slice(None)], seen


# ---- an obsp source that names its row -----------------------------------------------------------------------

def _values(reader, path, source):
    return np.concatenate([s.values for s in cs.column(reader, path, source, None)])


@pytest.mark.parametrize("key", ["knn_csr", "knn_csc", "dense_p"])
def test_a_source_with_a_row_gives_what_the_source_with_the_cell_name_gives(made, key):
    path, _ = made
    reader = get_reader(path)
    for row in ROWS:
        by_name = _values(reader, path, {"type": "obsp", "key": key, "column": str(row)})
        by_row = _values(reader, path, {"type": "obsp", "key": key, "row": row})
        assert np.array_equal(by_name, by_row, equal_nan=True)


def test_an_old_link_that_names_the_cell_resolves_as_before(made):
    path, e = made
    reader = get_reader(path)
    got = _values(reader, path, {"type": "obsp", "key": "dense_p", "column": "41"})
    assert np.array_equal(got, e["dense_p"][41])
    name = list(reader.get_cell_gene_names(path, "cells"))[41]
    named = _values(reader, path, {"type": "obsp", "key": "dense_p", "column": name})
    assert np.array_equal(named, got)


def test_a_row_needs_no_cell_names_and_no_cell_cap(made, monkeypatch, cost_limit):
    path, _ = made
    reader = get_reader(path)
    cost_limit(obsp_source_max_cells=N_OBS - 1)

    def listed(*a, **k):
        raise AssertionError("the list of every cell name was built")
    monkeypatch.setattr(type(reader), "get_cell_gene_names", listed)
    source = {"type": "obsp", "key": "knn_csr", "row": 5}
    assert cs.cost(reader, path, source).n_cells == N_OBS
    assert _values(reader, path, source).shape == (N_OBS,)
    with pytest.raises(cs.CellSourceError) as info:                           # the name still needs the cap
        cs.cost(reader, path, {"type": "obsp", "key": "knn_csr", "column": "5"})
    assert info.value.reason == "obsp_too_large"


@pytest.mark.parametrize("row", [-1, N_OBS, 1.5, "3", True])
def test_a_row_outside_the_dataset_or_not_a_row_is_refused(made, row):
    path, _ = made
    reader = get_reader(path)
    with pytest.raises(cs.CellSourceError) as info:
        list(cs.column(reader, path, {"type": "obsp", "key": "knn_csr", "row": row}, None))
    assert (info.value.status, info.value.reason) == (400, "row_invalid")
