"""A read of names ends after ``names_gateway.READ_S`` seconds, whatever the store decodes to, and says which of the causes it was; an h5py without what the
gateway asks of it is a cause too. The clock is given in: every look at it is a second, so no test depends on a machine. Synthetic names only."""
import itertools

import numcodecs
import numpy as np
import pytest

from annzarro.core import get_reader
from annzarro.core import names_gateway as ng
from annzarro.tests import zarr_compat
from annzarro.tests.core.test_names_gateway import _array, _frame, _h5

ROWS = 40 * 1000


@pytest.fixture
def ticks(monkeypatch):
    """Every look at the clock takes a second; gives how many looks there were."""
    looks = []

    def clock():
        looks.append(1)
        return float(len(looks))
    monkeypatch.setattr(ng, "clock", clock, raising=False)
    return looks


def _said(call):
    """``"read"``, or the name of the cause a read was refused for."""
    try:
        call()
    except ng.NotRead as exc:
        return getattr(getattr(exc, "cause", None), "name", "no cause")
    return "read"


def _strings(obs):
    _array(obs, "_index", np.array([f"cell_{i}" for i in range(ROWS)], dtype=object), 1000)


def _fixed(obs):
    _array(obs, "_index", np.array([f"cell_{i}" for i in range(ROWS)], dtype="S12"), 1000)


def _group(obs, kind, **arrays):
    g = obs.create_group("_index")
    g.attrs.update({"encoding-type": kind, "encoding-version": "0.1.0"})
    for name, values in arrays.items():
        _array(g, name, values, 1000)


def _categorical(obs):                      # few categories, many codes: the time goes into the codes
    _group(obs, "categorical", categories=np.array(["a", "b"], dtype=object), codes=np.zeros(ROWS, dtype="i4"))


def _nullable(obs):
    _group(obs, "nullable-string-array", values=np.array(["a"] * ROWS, dtype=object), mask=np.zeros(ROWS, dtype=bool))


def _path(make, tmp_path):
    path = str(tmp_path / "s.zarr")
    make(_frame(path)["obs"])
    return path


@pytest.mark.parametrize("make", [_strings, _fixed, _categorical, _nullable])
@pytest.mark.parametrize("how", ["pieces", "listed"])
def test_a_read_ends_when_its_time_is_over(make, how, tmp_path, ticks):
    stream = get_reader(_path(make, tmp_path)).name_stream(_path_of(tmp_path), "cells")
    assert _said(lambda: list(stream.pieces(ng.Budget(ng.READ_LIMIT))) if how == "pieces" else stream.listed()) == "SLOW"
    assert len(ticks) < 4 * ng.READ_S, "it ended soon after the time was over, not at the end of the axis"


def _path_of(tmp_path):
    return str(tmp_path / "s.zarr")


@pytest.mark.parametrize("make", [_strings, _fixed, _categorical, _nullable])
def test_control_a_read_within_its_time_is_whole(make, tmp_path):
    stream = get_reader(_path(make, tmp_path)).name_stream(_path_of(tmp_path), "cells")
    assert _said(lambda: list(stream.pieces(ng.Budget(1 << 40)))) == "read" and len(stream.listed()) == ROWS


def test_names_that_were_never_written_end_too(tmp_path, ticks):
    """One chunk of fill values: no chunk is opened, and the pieces alone take the time."""
    path = _path_of(tmp_path)
    array = _array(_frame(path)["obs"], "_index", np.zeros(0, dtype="S1"), 1 << 22)
    array.resize((1 << 22,))
    assert _said(lambda: list(get_reader(path).name_stream(path, "cells").pieces(ng.Budget(1 << 40)))) == "SLOW"


def test_rows_that_have_no_index_end_too(ticks):
    rows = ng.PIECE_ROWS * 40
    assert _said(lambda: list(ng.Index(rows=rows).names(ng.Budget(1 << 40)))) == "SLOW"


def test_rows_that_have_no_index_are_listed_within_the_room():
    """Their number is what a shape says, however small the store is."""
    assert _said(lambda: ng.Index(rows=200_000).listed(limit=ng.WORKSPACE + (1 << 20))) == "LARGE"
    assert ng.Index(rows=3).listed().tolist() == ["0", "1", "2"]


def test_one_chunk_that_decodes_slowly_ends_inside_the_chunk(ticks):
    """gzip is inflated a part at a time and lzf an item at a time: a chunk of either looks at the clock itself."""
    import zlib
    raw = bytes(60 << 20)
    assert _said(lambda: ng._decompress("zlib", zlib.compress(raw, 1), len(raw), ng.Budget(1 << 40))) == "SLOW"
    items = bytes(itertools.chain.from_iterable((0, 65) for _ in range(1 << 20)))          # a literal of one byte each
    assert _said(lambda: ng._decompress("lzf", items, 1 << 20, ng.Budget(1 << 40))) == "SLOW"


def test_the_wait_for_a_turn_is_longer_than_a_read():
    """So a request that waits for one read has the turn after it."""
    assert getattr(ng, "READ_S", float("inf")) < ng.WAIT_S


# ------------------------------------------------------------------------------------------------ the causes

def test_names_that_do_not_fit_and_names_stored_another_way_have_their_own_cause(tmp_path):
    large, other = _frame(str(tmp_path / "a.zarr")), _frame(str(tmp_path / "b.zarr"))
    _strings(large["obs"])
    _array(other["obs"], "_index", np.array(["a", "b"], dtype=object), 2, numcodecs.BZ2())
    read = {k: lambda k=k: list(get_reader(str(tmp_path / k)).name_stream(str(tmp_path / k), "cells").pieces(ng.Budget(ng.WORKSPACE + 1000)))
            for k in ("a.zarr", "b.zarr")}
    assert {k: _said(call) for k, call in read.items()} == {"a.zarr": "LARGE", "b.zarr": "FORM"}


def test_every_cause_has_a_sentence_of_its_own_and_those_that_pass_say_to_ask_again():
    causes = {c.name: c.value for c in getattr(ng, "Cause", ())}
    assert len(set(causes.values())) == len(causes) >= 8
    assert {name for name, text in causes.items() if "Ask again" in text} == {"SLOW", "BUSY", "CHANGED"}


# ------------------------------------------------------------------------------------------------ an old h5py

class _Without:
    """A dataset (or its identifier) that has all that ``held`` has but ``missing``."""

    def __init__(self, held, missing):
        self._held, self._missing = held, missing

    def __getattr__(self, name):
        if name == self._missing:
            raise AttributeError(name)
        got = getattr(self._held, name)
        return _Without(got, self._missing) if name == "id" else got


@pytest.mark.parametrize("missing", ["chunk_iter", "read_direct_chunk"])
@pytest.mark.parametrize("bounded", [False, True])
def test_what_an_old_h5py_does_not_have_is_a_cause_and_no_attribute_error(missing, bounded, tmp_path, monkeypatch):
    """``chunk_iter`` came with h5py 3.8, and only over an HDF5 that has it; pyproject.toml allows 3.0."""
    import h5py
    names = [f"cell_{i}" for i in range(3000)]
    path = _h5(str(tmp_path / "s.h5ad"), lambda obs: obs.create_dataset("_index", data=names, dtype=h5py.string_dtype("utf-8"), chunks=(1000,), compression="gzip"))
    real = ng.H5Dataset.__init__
    monkeypatch.setattr(ng.H5Dataset, "__init__", lambda self, ds: (real(self, ds), setattr(self, "ds", _Without(ds, missing)))[0])

    def read():
        if not bounded:
            return list(get_reader(path).name_stream(path, "cells").pieces(ng.Budget(ng.READ_LIMIT)))
        with ng.bounded():
            return get_reader(path).get_cell_gene_names(path, "cells", disable_caching=True)
    try:
        said = _said(read)
    except AttributeError as exc:
        said = f"AttributeError: {exc}"
    assert said == "OLD"
