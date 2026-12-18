"""Review probe, lane 11 round 11: the round-10 vlen parse fuzz at its original 1500 chunks a window, on NEW seeds (the lane cut it to 300 on the
round-10 seeds), against the round-11 parser (minor 3: n < valid refused; minor 4: an item larger than a window taken by its length).
Also windows chosen so items of 65,536 bytes exceed them (the new by-length path) and a window equal to the largest window cap."""
import random

import numpy as np
import pytest

from annzarro.core import string_chunks as sc
from annzarro.tests.agent.plotspec.test_review_probe_tool10_hash import CODEC, _item, _parse

SEEDS = [7, 8]          # chosen: new seeds


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("window", [64, 1000, 70000, 4 << 20])
def test_random_chunks_1500_new_seeds(window, seed, monkeypatch):
    monkeypatch.setattr(sc, "WINDOW_BYTES", window)
    monkeypatch.setattr(sc, "MAX_WINDOW_BYTES", 2 * window)
    monkeypatch.setattr(sc, "MAX_ITEM_BYTES", 4 * window)
    r = random.Random(seed * 100003 + window)
    accepted = 0
    for _ in range(1500):
        n = r.choice([1, 2, 3, 5, 10, 50])
        items = ["".join(r.choice("ACGT") for _ in range(r.choice([1, 4, 10, 256])))] * n if r.random() < 0.3 else [_item(r) for _ in range(n)]
        pad = r.choice([0, 0, 1, 3])
        enc = CODEC.encode(np.array(items + [""] * pad, dtype=object))
        valid = n if pad else r.choice([None, n])
        want = CODEC.decode(enc).tolist()[:valid]
        try:
            got = _parse(enc, valid)
        except sc.Unparsable:
            continue
        accepted += 1
        assert got == want, f"accepted parse differs: items={items!r} pad={pad} valid={valid}"
    assert accepted > 300, f"accepted {accepted}"


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("window", [64, 1000, 70000, 4 << 20])
def test_mutated_chunks_1500_new_seeds(window, seed, monkeypatch):
    monkeypatch.setattr(sc, "WINDOW_BYTES", window)
    monkeypatch.setattr(sc, "MAX_WINDOW_BYTES", 2 * window)
    monkeypatch.setattr(sc, "MAX_ITEM_BYTES", 4 * window)
    r = random.Random(seed * 7919 + window)
    for _ in range(1500):
        n = r.choice([1, 2, 3, 5, 10])
        items = [_item(r) if r.random() < 0.5 else f"cell_{r.randrange(10**4):04d}" for _ in range(n)]
        valid = r.choice([None, n, n + 1])          # chosen: n + 1 probes minor 3 (fewer items than rows); n - 1 is left out: invalid UTF-8 in a padding row past valid is harmless
        enc = bytearray(CODEC.encode(np.array(items, dtype=object)))
        for _ in range(3):
            b = bytearray(enc)
            op = r.random()
            if op < 0.4:
                i = r.randrange(len(b))
                b[i] = r.randrange(256)
            elif op < 0.6:
                b = b[:r.randrange(len(b) + 1)]
            elif op < 0.8:
                b += bytes(r.randrange(256) for _ in range(r.randint(1, 8)))
            else:
                i = r.randrange(len(b) + 1)
                b[i:i] = bytes(r.randint(1, 4))
            try:
                ref, err = CODEC.decode(bytes(b)).tolist(), None
            except Exception as exc:
                ref, err = None, exc
            try:
                got = _parse(bytes(b), valid)
            except (sc.Unparsable, UnicodeDecodeError):
                continue
            assert ref is not None, f"accepted a chunk numcodecs refuses ({err!r}): {bytes(b)[:200]!r}"
            assert valid is None or len(ref) >= valid, f"accepted a chunk of {len(ref)} items for {valid} rows"
            assert got == ref[:valid], f"accepted parse differs from numcodecs: {bytes(b)[:200]!r}"


# ---- minor 7 (round 10): a ``|S`` index, the SHORT axis (fewer than CHUNKED_FROM names: get_cell_gene_names, not iter_pieces) -----------------

@pytest.mark.parametrize("fmt", [2, 3])
def test_defect_a_bytes_index_on_a_short_axis_is_held_as_the_names(fmt, tmp_path):
    """Round 11 decodes ``|S`` in iter_chunks/iter_pieces only. An axis under CHUNKED_FROM (500,000) is read by get_cell_gene_names, which gives
    bytes; the set then holds ``b'cell_0013'`` and a stored set's title that names cell_0013 is not withheld."""
    from annzarro.agent import names_cache
    from annzarro.agent.plotspec import redact
    from annzarro.tests.agent.plotspec.test_review_probe_tool10_hash import ASCII, _plain
    path = _plain(tmp_path, fmt, ASCII, dtype="|S16")
    held = names_cache.read_set(path, "cells", len(ASCII))
    table = redact.stored_table({"panels": [{"title": "Around cell_0013"}]}, held)
    assert "cell_0013" in table, f"{type(held).__name__} of {len(held)}, e.g. {sorted(held, key=str)[:2]!r}; table {table!r}"


@pytest.mark.parametrize("fmt", [2, 3])
def test_control_a_str_index_on_a_short_axis_is_held_as_the_names(fmt, tmp_path):
    from annzarro.agent import names_cache
    from annzarro.agent.plotspec import redact
    from annzarro.tests.agent.plotspec.test_review_probe_tool10_hash import ASCII, _plain
    path = _plain(tmp_path, fmt, ASCII)
    held = names_cache.read_set(path, "cells", len(ASCII))
    assert "cell_0013" in redact.stored_table({"panels": [{"title": "Around cell_0013"}]}, held)
