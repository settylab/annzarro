"""Text as a store holds it: a damaged chunk is refused before it is decoded, a sound one is read as it was written."""
import json
import os
import struct

import numcodecs
import numpy as np
import pytest

from annzarro.core import get_reader
from annzarro.core.user_error import client_text
from annzarro.core.zarr_reader import StoreReadError
from annzarro.tests.zarr_compat import ZARR_V3, open_group

FORMATS = [2, 3] if ZARR_V3 else [2]
#: empty at both ends and in the middle, longer than one byte a letter, a length that is a multiple of 256; 7 in chunks of 3 leave a padded one
TEXTS = ["", "a", "zwei Wörter", "", "細胞", "x" * 512, ""]
PLACES = {"names": "obs/_index", "column": "obs/label", "categories": "obs/kind/categories", "uns": "uns/note"}


def _array(group, name, values, chunk, raw=False):
    """A plain array of texts (bytes with ``raw``), uncompressed, in the group's format."""
    data = np.empty(len(values), dtype=object)
    data[:] = values
    if not ZARR_V3:
        codec = numcodecs.VLenBytes() if raw else numcodecs.VLenUTF8()
        group.create_dataset(name, data=data, dtype=object, object_codec=codec, chunks=(chunk,), compressor=None)
        return
    from zarr.dtype import VariableLengthBytes
    array = group.create_array(name, shape=data.shape, dtype=VariableLengthBytes() if raw else str, chunks=(chunk,), compressors=None)
    array[...] = data


@pytest.fixture(params=FORMATS)
def store(request, tmp_path):
    path = str(tmp_path / "small.zarr")
    root = open_group(path, zarr_format=request.param)
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    n = len(TEXTS)
    for axis in ("obs", "var"):
        table = root.create_group(axis)
        table.attrs.update({"encoding-type": "dataframe", "encoding-version": "0.2.0", "_index": "_index",
                            "column-order": ["label", "kind"] if axis == "obs" else []})
        _array(table, "_index", [f"{axis}{i}" for i in range(n)], 3)
    _array(root["obs"], "label", TEXTS, 3)
    kind = root["obs"].create_group("kind")
    kind.attrs.update({"encoding-type": "categorical", "encoding-version": "0.2.0", "ordered": False})
    _array(kind, "categories", ["", "ä"], 2)
    codes = np.array([0, 1, -1, 1, 0, 1, 1], dtype="i1")
    kind["codes"] = codes
    _array(root.create_group("uns"), "note", TEXTS, 3)
    return path


def _read(path, place):
    reader = get_reader(path)
    if place == "names":
        return reader.get_cell_gene_names(path, "cells")
    if place == "uns":
        return reader.get_uns("note", dataset_path=path)
    column = "label" if place == "column" else "kind"
    return reader.get_obs_var("cells", path, column_names=[column])["data"][column]


def _damage(path, node):
    """The first chunk of the array is too short for its items."""
    chunk = os.path.join(path, node, *(("0",) if os.path.exists(os.path.join(path, node, ".zarray")) else ("c", "0")))
    assert os.path.exists(chunk)
    with open(chunk, "wb") as fh:
        fh.write(struct.pack("<I", 9) + b"\0" * 16)


@pytest.mark.parametrize("place", PLACES)
def test_a_damaged_text_is_refused_before_it_is_decoded(store, place, monkeypatch):
    _damage(store, PLACES[place])
    decoded, decode = [], numcodecs.VLenUTF8.decode

    def seen(self, buf, out=None):
        if bytes(memoryview(buf)[:4]) == struct.pack("<I", 9):
            decoded.append(place)
        return decode(self, buf, out)

    monkeypatch.setattr(numcodecs.VLenUTF8, "decode", seen)
    with pytest.raises(Exception) as said:
        _read(store, place)
    assert decoded == []
    if place in ("column", "categories"):
        assert isinstance(said.value, StoreReadError) and said.value.reason == "read_failed"


@pytest.mark.parametrize("place, wanted", [("names", [f"obs{i}" for i in range(7)]), ("column", TEXTS),
                                           ("categories", ["", "ä", None, "ä", "", "ä", "ä"]), ("uns", TEXTS)])
def test_sound_texts_are_read_as_they_were_written(store, place, wanted):
    assert list(_read(store, place)) == wanted


@pytest.mark.parametrize("fmt", FORMATS)
def test_bytes_are_read_as_they_were_written_and_refused_when_damaged(tmp_path, fmt, monkeypatch):
    path, values = str(tmp_path / "bytes.zarr"), [b"", b"\0\0", b"abc", b"", b"\xff" * 300]
    _array(open_group(path, zarr_format=fmt), "raw", values, 2, raw=True)
    assert open_group(path, mode="r")["raw"][:].tolist() == values
    _damage(path, "raw")
    decoded, decode = [], numcodecs.VLenBytes.decode
    monkeypatch.setattr(numcodecs.VLenBytes, "decode", lambda self, buf, out=None: decoded.append(1) or decode(self, buf, out))
    with pytest.raises(ValueError):
        open_group(path, mode="r")["raw"][0:2]
    assert decoded == []


@pytest.mark.parametrize("cls, item", [("VLenUTF8", "text"), ("VLenBytes", b"bytes")])
def test_the_edges_of_a_chunk(cls, item):
    base = getattr(numcodecs, cls)()
    codec = numcodecs.get_codec(base.get_config())
    for values in ([], [item], [item[:0]] * 5, [item, item[:0]]):
        data = np.empty(len(values), dtype=object)
        data[:] = values
        chunk = base.encode(data)
        assert codec.decode(chunk).tolist() == values
        assert codec.encode(data) == chunk
    for chunk in (b"", b"\1\0", struct.pack("<I", 1), struct.pack("<I", 2) + b"\0" * 7):
        with pytest.raises(ValueError):
            codec.decode(chunk)


def test_lists_are_read_as_they_were_written_and_refused_when_damaged(monkeypatch):
    base = numcodecs.VLenArray("<i4")
    codec, data = numcodecs.get_codec(base.get_config()), np.empty(3, dtype=object)
    data[:] = [np.array(v, dtype="<i4") for v in ([1, 2], [], [3])]
    assert [v.tolist() for v in codec.decode(base.encode(data))] == [[1, 2], [], [3]]
    monkeypatch.setattr(numcodecs.VLenArray, "decode", lambda self, buf, out=None: pytest.fail("decoded"))
    with pytest.raises(ValueError):
        codec.decode(struct.pack("<I", 9) + b"\0" * 16)


# ---- arrays of Python objects ---------------------------------------------------------------------------------------------------

OBJECTS = {"id": "pickle", "protocol": 4}
#: where an array of format 2 can name them: (dtype, filters, compressor, fill value)
NAMED = {"object codec": ("|O", [OBJECTS], None, None), "filter": ("<i4", [OBJECTS], None, None), "compressor": ("<i4", None, OBJECTS, None),
         "fill value of a record": ([["a", "|O"]], [OBJECTS], None, "AAAA")}


@pytest.fixture
def decoded(monkeypatch):
    """How often numcodecs' own decoder was asked. It decodes nothing here."""
    calls = []
    monkeypatch.setattr(numcodecs.Pickle, "decode", lambda self, buf, out=None: calls.append(1))
    return calls


def test_python_objects_are_refused_and_the_words_say_what_to_do(decoded):
    with pytest.raises(ValueError, match="holds Python objects, which AnnZarro does not read. .*write the column anew as text or numbers"):
        numcodecs.get_codec(OBJECTS).decode(b"any bytes")
    assert decoded == []


@pytest.mark.parametrize("form", NAMED)
def test_an_array_of_python_objects_is_not_read_and_the_other_columns_are(store, form, decoded):
    if not os.path.exists(os.path.join(store, ".zgroup")):
        pytest.skip("format 3 has no such array")
    dtype, filters, compressor, fill = NAMED[form]
    folder, attrs_file = os.path.join(store, "obs", "own"), os.path.join(store, "obs", ".zattrs")
    os.makedirs(folder)
    with open(os.path.join(folder, ".zarray"), "w", encoding="utf-8") as fh:
        json.dump({"zarr_format": 2, "shape": [len(TEXTS)], "chunks": [len(TEXTS)], "dtype": dtype, "fill_value": fill, "order": "C",
                   "filters": filters, "compressor": compressor}, fh)
    with open(os.path.join(folder, "0"), "wb") as fh:
        fh.write(b"any bytes")
    with open(attrs_file, encoding="utf-8") as fh:
        attrs = json.load(fh)
    attrs["column-order"].append("own")
    with open(attrs_file, "w", encoding="utf-8") as fh:
        json.dump(attrs, fh)
    with pytest.raises(Exception):
        open_group(store, mode="r")["obs"]["own"][:]
    with pytest.raises(Exception) as said:
        get_reader(store).get_obs_var("cells", store, column_names=["own"])
    if not ZARR_V3 and fill is None:            # else zarr itself does not open the array, and says so in its own words
        assert "write the column anew as text or numbers" in client_text(said.value, "Reading failed")
    assert decoded == []
    assert list(_read(store, "column")) == TEXTS and len(_read(store, "names")) == len(TEXTS)
