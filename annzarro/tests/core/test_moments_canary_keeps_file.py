"""F6: the canary acts only on a file that still validates (my own twin of w75's canary test, which re-stamps every chunk with
settle() and so makes every block legitimately stale)."""
import os
import time

import numpy as np
import pytest

from annzarro.core import gene_score as gsc
from annzarro.core import moments_cache as mc
from annzarro.tests import zarr_compat
from annzarro.tests.core import gene_score_store as store
from annzarro.tests.core.moments_helpers import build, settle, dense_of, overwrite_a_chunk, age_recent

pytestmark = pytest.mark.skipif(zarr_compat.SHARDED, reason="one shard is one block")


def test_the_canary_leaves_a_file_the_listing_knows_is_out_of_date_to_a_block_update(tmp_path, monkeypatch):
    x = store.make_matrix()
    path = settle(store.make_store(tmp_path / "s.zarr", x, "csr", "zarr"))
    build(path)
    k, _, _ = overwrite_a_chunk(path, "csr", 2)
    age_recent(path, 30)                                       # only the chunk just written is re-stamped
    col = dense_of(path, "csr")[:, 0].astype(np.float64)
    assert mc.canary(path, "X", 0, gsc.gene_reference(col, x.shape[0])) is True
    reads = []
    monkeypatch.setattr(mc, "_on_block_read", reads.append)
    build(path)
    assert reads == [k], f"the canary deleted a file whose one changed block block-level revalidation would update: {reads}"
