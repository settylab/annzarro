"""Why cell or gene names are not read, said where it matters: the check's two notes and the gene of a describe give the ONE cause it was, and say to ask again
where that helps. A read that ran out of time is remembered for five minutes, one refused for what the store is until the store changes. No test waits for a
machine: the clock is given in. Synthetic names only."""
import threading

import numcodecs
import numpy as np
import pytest

from annzarro.agent import check, describe_dataset, names_cache
from annzarro.core import names_gateway as ng
from annzarro.tests.core.test_names_gateway import _array, _frame

NAMES = np.array([f"cell_{i}" for i in range(50)], dtype=object)
#: what each cause is told as; the whole of it, so that a sentence with two of them is found
TOLD = {
    "MANY": "there are more than 3,000,000 of them",
    "LARGE": "they are larger than what is read of names at once",
    "FORM": "what the dataset stores of them cannot be read here",
    "REMOTE": "the dataset is remote",
    "OLD": "the installed h5py is too old to read them a part at a time",
    "FAILED": "reading them failed",
    "SLOW": "reading them took more than 8 seconds. Ask again in 5 minutes",
    "BUSY": "another read of names did not end in time. Ask again",
        "CHANGED": "the dataset was changed while they were read. Ask again",
}


class _Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(ng, "clock", clock, raising=False)
    names_cache.clear()
    yield clock
    names_cache.clear()


def _store(path, codec=None):
    root = _frame(str(path))
    for axis in ("obs", "var"):
        if "_index" in root[axis]:
            del root[axis]["_index"]
        _array(root[axis], "_index", NAMES, 10, codec)
    return str(path)


def _slow(monkeypatch, clock, reads=None):
    """Every piece of names takes nine seconds while ``on`` is true."""
    state, real = {"on": True}, ng.ZarrArray.pieces

    def pieces(self, budget):
        for piece in real(self, budget):
            if reads is not None:
                reads.append(1)
            clock.now += 9 if state["on"] else 0
            yield piece
    monkeypatch.setattr(ng.ZarrArray, "pieces", pieces)
    return state


def _raises(exc):
    def raising(*a, **k):
        raise exc
    return raising


def _arrange(cause, tmp_path, monkeypatch, clock):
    """A store whose names are not read for ``cause``; gives its path and what ends the cause."""
    path, done = _store(tmp_path / "s.zarr", numcodecs.BZ2() if cause == "FORM" else None), (lambda: None)
    from annzarro.core.zarr_reader import ZarrReader
    if cause == "MANY":
        monkeypatch.setattr(ng.Stream, "count", property(lambda self: 3_000_001, lambda self, n: None), raising=False)
    elif cause == "LARGE":
        monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", 1 << 20)
        monkeypatch.setattr(ng, "READ_LIMIT", 1 << 20)
    elif cause == "REMOTE":
        real = ng.ZarrArray.__init__
        monkeypatch.setattr(ng.ZarrArray, "__init__", lambda self, array, directory: real(self, array, None))
    elif cause == "OLD":
        monkeypatch.setattr(ZarrReader, "name_stream", _raises(ng.NotRead("an old h5py", *([ng.Cause.OLD] if hasattr(ng, "Cause") else []))))
    elif cause == "FAILED":
        monkeypatch.setattr(ZarrReader, "name_stream", _raises(OSError("the disk went away")))
    elif cause == "CHANGED":
        monkeypatch.setattr(ZarrReader, "name_stream", _raises(ng.NotRead("a shard was changed", ng.Cause.CHANGED)))
    elif cause == "SLOW":
        _slow(monkeypatch, clock)
    elif cause == "BUSY":
        monkeypatch.setattr(ng, "WAIT_S", 0.2)
        started, go = threading.Event(), threading.Event()

        def hold():
            with ng.turn():
                started.set()
                go.wait(60)
        thread = threading.Thread(target=hold)
        thread.start()
        started.wait(60)
        done = lambda: (go.set(), thread.join())                                # noqa: E731
    return path, done


def _document():
    return {"name": "s", "view": {"layout": {"panelConfigs": {}, "hierarchy": []}, "constants": {"focusedCell": "cell_x", "focusedGene": "cell_1"}}}


def _note(path, values):
    """The message of the one note that says the cell names were not read: with Values, without Values."""
    facts = check.DatasetFacts.read(path)
    found = check.check_document(_document(), facts, values=values, stored=True).as_dict()["findings"]
    if values:
        return [f["message"] for f in found if f["code"] == "names_not_checked" and "cell names" in f["message"]]
    return [f["message"] for f in found if f["code"] == "free_text_withheld"]


def _gene(path):
    return [describe_dataset(path, gene="cell_3")["gene"].get("note", "")]


PLACES = {"names_not_checked": lambda p: _note(p, True), "free_text_withheld": lambda p: _note(p, False), "describe_gene": _gene}


@pytest.mark.parametrize("place", list(PLACES))
@pytest.mark.parametrize("cause", list(TOLD))
def test_each_place_gives_the_one_cause_it_was(place, cause, tmp_path, monkeypatch, clock):
    if (cause, place) == ("MANY", "describe_gene"):
        pytest.skip("a describe reads the gene names whatever their number")
    path, done = _arrange(cause, tmp_path, monkeypatch, clock)
    try:
        said = PLACES[place](path)
    finally:
        done()
    assert len(said) == 1, said
    assert [c for c, text in TOLD.items() if text in said[0]] == [cause], said[0]
    assert ("sk again" in said[0]) is (cause in ("SLOW", "BUSY", "CHANGED")), said[0]


def test_every_cause_the_gateway_has_is_told_here():
    """A new cause needs its sentence in ``TOLD``; NO_DATASET is told by a check without a dataset."""
    assert {c.name for c in getattr(ng, "Cause", ())} == set(TOLD) | {"NO_DATASET"}


def test_a_check_without_a_dataset_says_so():
    found = check.check_document(_document(), None, values=False, stored=True).as_dict()["findings"]
    assert ["there is no dataset to read them from" in f["message"] for f in found if f["code"] == "free_text_withheld"] == [True], found


@pytest.mark.parametrize("place", list(PLACES))
def test_control_the_same_store_has_no_such_note_when_its_names_are_read(place, tmp_path, clock):
    path = _store(tmp_path / "s.zarr")
    if place == "describe_gene":
        assert describe_dataset(path, gene="cell_3")["gene"]["found"] is True
    else:
        assert PLACES[place](path) == []


# ------------------------------------------------------------------------------------------------ how long a refusal is remembered

def _outcome(call):
    try:
        got = call()
    except ng.NotRead as exc:
        return getattr(getattr(exc, "cause", None), "name", "no cause")
    return "none" if got is None else "read"


ASKS = {"names": lambda path: names_cache.names(path, "cells"), "listed": lambda path: names_cache.listed(path, "cells")}


@pytest.mark.parametrize("signed", [True, False])
@pytest.mark.parametrize("how", list(ASKS))
def test_a_read_that_ran_out_of_time_is_remembered_for_five_minutes(how, signed, tmp_path, monkeypatch, clock):
    """Also for a store with no signature: each request would hold the reader for its whole time again."""
    path, reads = _store(tmp_path / "s.zarr"), []
    state = _slow(monkeypatch, clock, reads)
    if not signed:
        monkeypatch.setattr(names_cache, "signature", lambda path, entity: None)
    assert _outcome(lambda: ASKS[how](path)) == "SLOW"
    state["on"], begun = False, len(reads)
    clock.now += 298
    assert _outcome(lambda: ASKS[how](path)) == "SLOW" and len(reads) == begun, "nothing is read"
    clock.now += 3
    assert _outcome(lambda: ASKS[how](path)) == "read", "the slowness has passed"


@pytest.mark.parametrize("how", list(ASKS))
def test_a_refusal_for_what_the_store_is_stays_until_the_store_changes(how, tmp_path, monkeypatch, clock):
    path = _store(tmp_path / "s.zarr", numcodecs.BZ2())
    opened, real = [], ng.ZarrArray._layout
    monkeypatch.setattr(ng.ZarrArray, "_layout", lambda *a: (opened.append(1), real(*a))[1])
    for _ in range(3):
        assert _outcome(lambda: ASKS[how](path)) == "FORM"
        clock.now += 10 ** 9
    assert len(opened) == 1
    _store(path)
    assert _outcome(lambda: ASKS[how](path)) == "read"


@pytest.mark.parametrize("how", list(ASKS))
def test_a_wait_that_was_too_long_is_not_remembered(how, tmp_path, monkeypatch, clock):
    path, done = _arrange("BUSY", tmp_path, monkeypatch, clock)
    try:
        assert _outcome(lambda: ASKS[how](path)) == "BUSY"
    finally:
        done()
    assert _outcome(lambda: ASKS[how](path)) == "read"
