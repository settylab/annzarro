"""A zarr store whose names or text columns are fixed-width byte strings (numpy ``S``) reads like the same data as text."""
import re

import numpy as np
import pytest

from annzarro.core import fingerprint, nested_columns
from annzarro.core.zarr_reader import ZarrReader
from annzarro.server.core import create_app
from annzarro.tests import zarr_compat

GENES = [f"gene{i}" for i in range(7)] + ["Größe"]
CELLS = [f"cell{i}" for i in range(5)]


def _put(group, name, values, as_bytes, **attrs):
    if as_bytes:
        data = np.array([v.encode("utf-8") for v in values])
        array = zarr_compat.new_array(group, name, shape=data.shape, dtype=data.dtype, chunks=(3,))
        array[:] = data
    else:
        zarr_compat.write_strings(group, name, values)
    group[name].attrs.update(attrs)


def _store(path, as_bytes, fmt):
    root = zarr_compat.open_group(str(path), zarr_format=fmt)
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    x = zarr_compat.new_array(root, "X", shape=(len(CELLS), len(GENES)), dtype="f4")
    x[:] = np.arange(len(CELLS) * len(GENES), dtype="f4").reshape(len(CELLS), -1)
    for table, names in (("obs", CELLS), ("var", GENES)):
        g = root.create_group(table)
        g.attrs.update({"encoding-type": "dataframe", "encoding-version": "0.2.0", "_index": "_index", "column-order": []})
        _put(g, "_index", names, as_bytes)
        _put(g, "text", names[::-1], as_bytes)
        cat = g.create_group("cat")
        cat.attrs.update({"encoding-type": "categorical", "encoding-version": "0.2.0", "ordered": False})
        codes = zarr_compat.new_array(cat, "codes", shape=(len(names),), dtype="i1")
        codes[:] = np.arange(len(names)) % 2
        _put(cat, "categories", ["no", "yes"], as_bytes)
        old = zarr_compat.new_array(g, "old", shape=(len(names),), dtype="i1")
        old[:] = np.arange(len(names)) % 2
        old.attrs["categories"] = nested_columns.LEGACY_CATEGORIES + "/old"
        _put(g.create_group(nested_columns.LEGACY_CATEGORIES), "old", ["no", "yes"], as_bytes)
        null = g.create_group("null")
        null.attrs.update({"encoding-type": "nullable-string-array", "encoding-version": "0.1.0"})
        _put(null, "values", names, as_bytes)
        mask = zarr_compat.new_array(null, "mask", shape=(len(names),), dtype="?")
        mask[:] = np.arange(len(names)) == 1
    frame = root.create_group("obsm").create_group("frame")
    frame.attrs.update({"encoding-type": "dataframe", "encoding-version": "0.1.0", "_index": "_index", "column-order": ["wrapped"]})
    _put(frame, "_index", CELLS, as_bytes)
    _put(frame.create_group("wrapped"), "0", CELLS[::-1], as_bytes)
    root.create_group("uns")
    return str(path)


@pytest.fixture(params=[2] + ([3] if zarr_compat.ZARR_V3 else []))
def stores(tmp_path, request):
    return [_store(tmp_path / f"{name}.zarr", as_bytes, request.param) for name, as_bytes in (("bytes", True), ("text", False))]


def _names(reader, path, entity, how):
    if how == "all":
        return reader.get_cell_gene_names(path, entity)
    if how == "some":
        return reader.get_cell_gene_names_at(path, entity, [1, 4])
    out = []
    for chunk in reader.iter_cell_gene_name_chunks(path, entity):
        out += chunk[0].decode("utf-8").split("\n") if isinstance(chunk, tuple) else list(chunk)
    return out


@pytest.mark.parametrize("how", ["all", "some", "chunks"])
def test_the_names_read_as_text(stores, how):
    reader = ZarrReader(enable_caching=False)
    for entity, names in (("cells", CELLS), ("genes", GENES)):
        wanted = [names[1], names[4]] if how == "some" else names
        assert [_names(reader, path, entity, how) for path in stores] == [wanted, wanted]


@pytest.mark.parametrize("column", ["text", "cat", "old", "null"])
@pytest.mark.parametrize("rows", [None, [3, 1]])
def test_the_columns_read_as_text(stores, column, rows):
    reader = ZarrReader(enable_caching=False)
    of_bytes, of_text = [reader.get_obs_var("genes", path, column_names=[column], indices=rows) for path in stores]
    assert of_bytes == of_text


@pytest.mark.parametrize("rows", [None, [3, 1]])
def test_a_column_of_a_wrapped_frame_reads_as_text(stores, rows):
    reader = ZarrReader(enable_caching=False)
    wanted = CELLS[::-1] if rows is None else [CELLS[::-1][i] for i in rows]
    assert [list(reader.get_obsm_varm("cells", "frame", path, indices=rows, column_name="wrapped")) for path in stores] == [wanted] * 2


def test_cells_are_grouped_by_text(stores, tmp_path):
    client = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path),
                         "log_file": str(tmp_path / "t.log")}).test_client()
    body = {"shape": "grouping", "partitionings": [{"source": {"type": "obs", "key": "text"}}]}
    said = []
    for path in stores:
        answer = client.post("/api/v1/data/cell_groups", query_string={"dataset_path": path}, json=body)
        said.append((answer.status_code, re.findall(r"c:[^\"]*cell\d[^\"]*", answer.get_data(as_text=True))))    # read to its end before the next
    assert said[1][0] == 200 and "c:cell1" in said[1][1]
    assert said[0] == said[1]


def test_the_names_have_one_digest_however_they_are_stored(stores):
    reader = ZarrReader(enable_caching=False)
    assert len({fingerprint.index_digest(reader, path, "genes") for path in stores}) == 1


def test_a_gene_is_found_by_its_name(stores, tmp_path):
    client = create_app({"TESTING": True, "auth_enabled": False, "host": "127.0.0.1", "data_dir": str(tmp_path),
                         "log_file": str(tmp_path / "t.log")}).test_client()
    for url, query in (("/api/v1/data/X", {"gene": "gene3"}), ("/api/v1/data/genes", {"search": "gene3"})):
        answers = [client.get(url, query_string={"dataset_path": path, **query}) for path in stores]
        bodies = [r.get_data(as_text=True).replace("bytes.zarr", "text.zarr") for r in answers]
        assert answers[1].status_code == 200, bodies[1][:300]
        assert (answers[0].status_code, bodies[0]) == (200, bodies[1]), url


def test_a_name_that_is_not_utf8_is_shown_and_does_not_stop_the_others(tmp_path):
    root = zarr_compat.open_group(str(tmp_path / "s.zarr"), zarr_format=2)
    g = root.create_group("var")
    g.attrs["_index"] = "_index"
    array = zarr_compat.new_array(g, "_index", shape=(2,), dtype="S3")
    array[:] = np.array([b"a\xff", b"ok"])
    reader = ZarrReader(enable_caching=False)
    for how in ("all", "chunks"):
        assert _names(reader, str(tmp_path / "s.zarr"), "genes", how) == ["a\\xff", "ok"]
