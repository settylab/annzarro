"""Review probes, round 12, area changed tests: a replacement for the ``assert seen`` / ``assert not seen`` pair dropped from
test_redact_cost.py::test_the_names_read_chunk_by_chunk_are_the_names_the_reader_lists. What the pair protected, in the round-12 design: the
names read of ``names_cache.read_set`` is the piece-wise read under a Budget on BOTH sides of CHUNKED_FROM (no whole read of the index, no read
without a budget), and an ``.h5ad`` index is read in slices of ``H5_ROWS`` rows (not as one read). Synthetic names only; controls, pass."""
import numpy as np
import pytest

import annzarro.core as core_module
from annzarro.agent import names_cache
from annzarro.tests.agent.plotspec import store as store_module

WHOLE = ("get_cell_gene_names", "get_cell_gene_names_at", "iter_cell_gene_name_chunks")


def _spy(monkeypatch):
    from annzarro.core.string_chunks import Budget
    real = core_module.get_reader
    calls = {"budgets": [], "whole": []}
    from annzarro.core.h5ad_reader import h5adReader
    from annzarro.core.zarr_reader import ZarrReader
    for cls in (ZarrReader, h5adReader):                     # on the class: a whole read from inside the reader is seen too
        for name in WHOLE:
            if hasattr(cls, name):
                orig = getattr(cls, name)
                monkeypatch.setattr(cls, name, (lambda orig, name: lambda self, *a, **k: (calls["whole"].append(name), orig(self, *a, **k))[1])(orig, name))

    class Spy:
        def __init__(self, reader):
            self._reader = reader

        def __getattr__(self, name):
            return getattr(self._reader, name)

        def name_stream(self, path, entity):
            stream = self._reader.name_stream(path, entity)
            real_pieces = stream.pieces

            def pieces(budget=None):
                calls["budgets"].append(budget)
                return real_pieces(budget)
            stream.pieces = pieces
            return stream
    monkeypatch.setattr(core_module, "get_reader", lambda *a, **k: Spy(real(*a, **k)))
    return calls, Budget


def _h5ad(tmp_path, n=3000):
    import anndata
    import pandas as pd
    import scipy.sparse as sp
    names = [f"SAMPLE03_PATIENT12_{i:08d}-1" for i in range(n)]
    ad = anndata.AnnData(X=sp.csr_matrix((n, 2), dtype=np.float32), obs=pd.DataFrame(index=pd.Index(names)), var=pd.DataFrame(index=["g1", "g2"]))
    path = str(tmp_path / "n.h5ad")
    ad.write_h5ad(path)
    return path, set(names)


@pytest.mark.parametrize("side", ["below_chunked_from", "above_chunked_from"])
@pytest.mark.parametrize("kind", ["zarr", "h5ad"])
def test_read_set_reads_piece_wise_under_a_budget_on_both_sides_of_chunked_from(kind, side, tmp_path, monkeypatch):
    from annzarro.agent import name_set
    names_cache.clear()
    if kind == "zarr":
        path = str(store_module.make_store(tmp_path / "plot.zarr"))
        expected = set(core_module.get_reader(path).get_cell_gene_names(path, "cells", disable_caching=True))
    else:
        path, expected = _h5ad(tmp_path)
    if side == "above_chunked_from":
        monkeypatch.setattr(names_cache, "CHUNKED_FROM", 1)
    calls, Budget = _spy(monkeypatch)
    got = names_cache.read_set(path, "cells", count=len(expected))
    assert calls["whole"] == [], f"a whole read of the index was made: {calls['whole']}"
    assert len(calls["budgets"]) == 1 and isinstance(calls["budgets"][0], Budget), f"the pieces were not read under a Budget: {calls['budgets']}"
    if side == "above_chunked_from":
        assert isinstance(got, name_set.NameSet) and len(got) == len(expected) and all(n in got for n in expected)
    else:
        assert isinstance(got, set) and got == expected


def test_an_h5ad_index_is_read_in_slices_of_h5_rows(tmp_path, monkeypatch):
    from annzarro.core import get_reader
    from annzarro.core import string_chunks as sc
    path, expected = _h5ad(tmp_path)
    monkeypatch.setattr(sc, "H5_ROWS", 500)
    sizes = [len(sc.piece_names(p)) for p in get_reader(path).name_stream(path, "cells").pieces(sc.Budget(1 << 30))
             if p is not sc.COMMIT and p is not sc.RESTART]
    assert sum(sizes) == len(expected) and max(sizes) <= 500 and len(sizes) >= 6, sizes
