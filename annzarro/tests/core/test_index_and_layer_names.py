"""An index or a layer whose name looks like a path."""
import json
import os
import shutil

import numpy as np
import pytest
import zarr

from annzarro.core import gene_score, moments_cache, string_chunks
from annzarro.core.zarr_reader import ZarrReader
from annzarro.tests import zarr_compat

FIXTURE = os.path.join(os.path.dirname(__file__), "..", "data", "fixture_small.zarr")


def _groups(folder, top):
    while folder != top:
        with open(os.path.join(folder, ".zgroup"), "w", encoding="utf-8") as handle:
            json.dump({"zarr_format": 2}, handle)
        folder = os.path.dirname(folder)


@pytest.fixture
def two(tmp_path):
    """Two datasets; in the first, the index of each axis and a layer have names with separators, and arrays of these names."""
    one, other = str(tmp_path / "one.zarr"), str(tmp_path / "other.zarr")
    for path in (one, other):
        shutil.copytree(FIXTURE, path)
        zarr_compat.drop_consolidated(path)
    for axis in ("obs", "var"):
        zarr.open(other, path=f"{axis}/_index", mode="a")[:2] = np.array(["NAME_1", "NAME_2"], dtype=object)
    for group, source in (("obs", "obs/_index"), ("var", "var/_index"), ("layers", "X")):
        name = os.path.join(other, *source.split("/"))
        for top in (os.path.join(one, group), one):                     # zarr 3 looks in the group for such a name, zarr 2 from the root
            shutil.copytree(os.path.join(one, *source.split("/")), top + name)
            _groups(os.path.dirname(top + name), top)
    with open(os.path.join(one, "var", ".zgroup"), "w", encoding="utf-8") as handle:           # the fixture's holds an empty copy of its own
        json.dump({"zarr_format": 2}, handle)
    for axis in ("obs", "var"):
        with open(os.path.join(one, axis, ".zattrs"), encoding="utf-8") as handle:
            attrs = json.load(handle)
        with open(os.path.join(one, axis, ".zattrs"), "w", encoding="utf-8") as handle:
            json.dump({**attrs, "_index": os.path.join(other, axis, "_index")}, handle)
    return one, other


def _in_chunks(reader, path, axis):
    first = next(iter(reader.iter_cell_gene_name_chunks(path, axis)))
    return bytes(first[0]).decode().split("\n") if isinstance(first, tuple) else list(first)


@pytest.mark.parametrize("axis, first", [("cells", ["cell_0000", "cell_0001"]), ("genes", ["GENE000", "GENE001"])])
@pytest.mark.parametrize("read", [lambda r, p, a: r.get_cell_gene_names(p, a), lambda r, p, a: r.get_cell_gene_names_at(p, a, [0, 1]), _in_chunks],
                         ids=["all", "some", "in chunks"])
def test_an_index_whose_name_looks_like_a_path(two, read, axis, first):
    assert [str(name) for name in read(ZarrReader(), two[0], axis)][:2] == first


def test_the_chunk_reader_takes_the_root_it_is_given(two):
    one, other = two
    assert string_chunks._LocalVlenArray.open(os.path.join(other, "obs", "_index"), other) is not None
    assert string_chunks._LocalVlenArray.open(os.path.join(other, "obs", "_index"), one) is None


@pytest.mark.parametrize("name", ["whole", os.path.join("..", "..", "other.zarr", "X")])
def test_a_layer_whose_name_looks_like_a_path(two, name):
    one, other = two
    with pytest.raises(gene_score.ScoreError) as refused:
        moments_cache._node_dir(one, os.path.join(other, "X") if name == "whole" else name)
    assert refused.value.status == 404
