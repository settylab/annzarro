"""The cost of redacting without Values: one table and one redactor for a call, and the names read once while the store is unchanged.
Synthetic data only. The 3,000,000-name case is ``test_redact_scale.py``."""
import logging
import os
import time

import pytest

import annzarro.core as core_module
from annzarro.agent.check import check_panel_set
from annzarro.agent.plotspec import redact as redact_module
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

REAL = "cell_0042"


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture
def store(tmp_path):
    return store_module.make_store(tmp_path / "plot.zarr")


def _doc(**more):
    return cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), **more}})


@pytest.fixture
def steps(monkeypatch):
    """How many times the table of a redaction and the scan of the stored document are built."""
    calls = {"table": 0, "scan": 0}
    table, scan = redact_module._table, redact_module.stored_table

    def counted_table(*args, **kwargs):
        calls["table"] += 1
        return table(*args, **kwargs)

    def counted_scan(*args, **kwargs):
        calls["scan"] += 1
        return scan(*args, **kwargs)
    monkeypatch.setattr(redact_module, "_table", counted_table)
    monkeypatch.setattr(redact_module, "stored_table", counted_scan)
    return calls


@pytest.fixture
def reads(monkeypatch):
    """The cell-name reads of the dataset's reader (a spy on ``get_reader``'s result)."""
    seen = []
    real = core_module.get_reader

    class Spy:
        def __init__(self, reader):
            self._reader = reader

        def __getattr__(self, name):
            return getattr(self._reader, name)

        def get_cell_gene_names(self, path, entity, *args, **kwargs):
            seen.append(entity)
            return self._reader.get_cell_gene_names(path, entity, *args, **kwargs)
    monkeypatch.setattr(core_module, "get_reader", lambda *a, **k: Spy(real(*a, **k)))
    return seen


def test_one_plot_spec_builds_the_scan_and_the_table_once(store, steps):
    ref = store_module.store_set(store, _doc(title=REAL))
    answer = plot_spec(store, ref, values=False)
    assert REAL not in str(answer)
    assert steps == {"table": 1, "scan": 1}, "the table was built for each redaction of the call (as_dict, then each round of the final boundary)"


def test_one_check_builds_the_scan_and_the_table_once_however_often_it_is_asked(store, steps):
    ref = store_module.store_set(store, _doc(title=REAL))
    checked = check_panel_set(store, ref, values=False)
    for _ in range(3):
        assert REAL not in str(checked.as_dict())
    assert steps == {"table": 1, "scan": 1}


def test_the_names_are_read_once_while_the_store_is_unchanged(store, reads):
    ref = store_module.store_set(store, _doc(title=REAL))
    for _ in range(3):
        assert REAL not in str(check_panel_set(store, ref, values=False).as_dict())
    assert reads.count("cells") == 1, reads


def test_a_store_whose_names_file_is_touched_is_read_again(store, reads):
    ref = store_module.store_set(store, _doc(title=REAL))
    check_panel_set(store, ref, values=False)
    check_panel_set(store, ref, values=False)
    assert reads.count("cells") == 1, "unchanged: read once"
    files = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(store, "obs")) for f in fs]
    assert files, "the fixture store has files under obs"
    later = time.time_ns() + 10 * 10 ** 9                       # chosen: ten seconds on, so a coarse clock tells it from the first read
    for path in files:
        os.utime(path, ns=(later, later))
    check_panel_set(store, ref, values=False)
    assert reads.count("cells") == 2, reads


def test_a_store_that_is_rewritten_is_read_again(store, reads):
    """A refresh of the dataset (``core.freshness.bump``) starts a new generation: the names are read again."""
    from annzarro.core import freshness
    ref = store_module.store_set(store, _doc(title=REAL))
    check_panel_set(store, ref, values=False)
    check_panel_set(store, ref, values=False)
    assert reads.count("cells") == 1, "unchanged: read once"
    freshness.bump(store)
    check_panel_set(store, ref, values=False)
    assert reads.count("cells") == 2, reads
