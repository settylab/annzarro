"""The universe of a group on the ``genes`` shape (A5 P2a, design 1.1 and 1.3): per gene ``(n, mean, M2)`` of the cells
the grouping puts in a group, so a browser can make "mean difference vs. rest" from the group's own moments.

The oracle is NumPy on the layer read whole as float64, never another AnnZarro path. Every layout (CSC, CSR, dense) and
backend (zarr, h5ad); every shape of universe; the value ``mean(group) - mean(rest)`` made from the two blocks; a gene
shifted to a mean of 1e6; the three server paths against each other; the entries read; the guard of the moments file (a
chunk that moves under the read: one rerun, twice is ``store_changing``); the reply of a request that does not ask is the
reply it always was.
"""
import base64
import hashlib
import itertools
import json
import os

import numpy as np
import pytest

from annzarro.core import gene_moments as gm
from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.core import moments_cache as mc
from annzarro.tests import zarr_compat
from annzarro.tests.core import gene_score_store as store
from annzarro.tests.core.moments_helpers import age_recent, dense_of, overwrite_a_chunk, settle
from annzarro.tests.core.test_gene_moments import masks, reference

CASES = list(itertools.product(("csc", "csr", "dense"), store.BACKENDS))
EPS = np.finfo(np.float64).eps
GOLDEN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "golden",
                      "gene_moments_plain_reply.json")


@pytest.fixture(scope="module")
def x():
    return store.make_matrix()


@pytest.fixture(scope="module")
def stores(tmp_path_factory, x):
    base = tmp_path_factory.mktemp("gmu")
    return {(lay, be): settle(store.make_store(base / f"{lay}_{be}.{'zarr' if be == 'zarr' else 'h5ad'}", x, lay, be))
            for lay, be in CASES}


def bitset(mask):
    return {"encoding": "bitset-base64", "length": int(mask.size),
            "data": base64.b64encode(np.packbits(mask, bitorder="little").tobytes()).decode()}


def request_of(group, universe=True, **extra):
    body = {"shape": "genes", "member": "t", "sets": {"t": bitset(group)}, "layer": "X", **extra}
    if universe is not None:
        body["universe"] = universe
    return body


def run(path, group, cells, layer_extra=None, plan_hook=None):
    """``(plan, result, progress)`` of a request for the universe ``cells`` of ``group``."""
    plan = gm.plan(get_reader(path), path, gm.parse_request(request_of(group, **(layer_extra or {}))))
    if plan_hook is not None:
        plan_hook(plan)
    events = list(gm.compute(plan, group, universe=cells))
    return plan, events[-1][1], [p for k, p in events if k == "progress"]


def universes(n):
    rng = np.random.default_rng(11)
    every = np.ones(n, dtype=bool)
    subset = np.zeros(n, dtype=bool)
    subset[rng.choice(n, 150, replace=False)] = True
    holes = every.copy()
    holes[np.r_[5:25, 90:100, 150:170]] = False                 # a level excluded, small groups hidden
    table = np.zeros(n, dtype=bool)
    table[20:140] = True
    return {"every": every, "subset": subset, "holes": holes, "table": table}


def group_in(cells, kind):
    """A group inside ``cells``: ``kind`` is how it is picked."""
    idx = np.flatnonzero(cells)
    g = np.zeros(cells.size, dtype=bool)
    if kind == "third":
        g[idx[::3]] = True
    elif kind == "block":
        g[idx[10:50]] = True
    elif kind == "one":
        g[idx[7]] = True
    elif kind == "rest_one":
        g[idx[:-1]] = True
    return g


def oracle(x, cells):
    """``(n, mean, M2)`` of every column over the finite values of the rows of ``cells``."""
    v = x.astype(np.float64)
    use = np.isfinite(v) & cells[:, None]
    n = use.sum(axis=0).astype(np.float64)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(n > 0, np.where(use, v, 0.0).sum(axis=0) / np.maximum(n, 1), 0.0)
    m2 = (np.where(use, v - mean, 0.0) ** 2).sum(axis=0)
    return n, mean, m2


def check_block(block, expect):
    n, mean, m2 = expect
    np.testing.assert_array_equal(block[:, 0], n)
    np.testing.assert_allclose(block[:, 1], mean, rtol=1e-9, atol=1e-12)
    np.testing.assert_allclose(block[:, 2], m2, rtol=1e-9, atol=1e-10)


# --- the universe block ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout,backend", CASES)
@pytest.mark.parametrize("shape", ["every", "subset", "holes", "table"])
@pytest.mark.parametrize("pick", ["third", "block"])
def test_the_universe_block_equals_numpy(stores, x, layout, backend, shape, pick):
    cells = universes(x.shape[0])[shape]
    group = group_in(cells, pick)
    _, result, _ = run(stores[layout, backend], group, cells)
    head, blocks = result.to_reply()
    assert [b["name"] for b in head["blocks"]] == ["moments", "universe"]
    assert head["blocks"][1] == {"name": "universe", "dtype": "float64", "shape": [x.shape[1], 3]}
    assert head["universe"]["cells"] == int(cells.sum()) and head["universe"]["n_obs"] == x.shape[0]
    check_block(dict(blocks)["universe"], oracle(x, cells))


@pytest.mark.parametrize("layout", ["csc", "csr", "dense"])
def test_kind_and_source_say_where_the_universe_came_from(stores, x, layout):
    path = stores[layout, "zarr"]
    cells = universes(x.shape[0])
    every = run(path, group_in(cells["every"], "third"), cells["every"])[1].universe
    assert every["kind"] == "dataset" and every["source"] == ("pass" if layout == "csc" else "file")
    assert (("signature" in every) == (layout != "csc")) and every["n_obs"] == x.shape[0]
    assert every["cells"] == x.shape[0]
    part = run(path, group_in(cells["holes"], "third"), cells["holes"])[1].universe       # a table's cells under a subset
    assert part["kind"] == "shown" and part["source"] == "pass" and "signature" not in part
    assert part["cells"] == int(cells["holes"].sum())


# --- the value -------------------------------------------------------------------------------------------------------

def value_of(moments, block):
    """The statistic of design 1.1 from the two blocks: NaN where a side has no cell with a value."""
    n_g, s_g = moments[:, 0, 0], moments[:, 0, 1]
    big_n, mu = block[:, 0], block[:, 1]
    n_r = big_n - n_g
    with np.errstate(invalid="ignore", divide="ignore"):
        value = s_g / n_g - (big_n * mu - s_g) / n_r
        bound = 1e-9 * np.abs(value) + 8 * EPS * (np.abs(mu) + np.abs(s_g / n_g)) * big_n / n_r
    ok = (n_g >= 1) & (n_r >= 1)
    return np.where(ok, value, np.nan), np.where(ok, bound, np.nan)


def true_value(x, group, cells):
    v = x.astype(np.float64)
    f = np.isfinite(v)
    out = np.full(x.shape[1], np.nan)
    for g in range(x.shape[1]):
        a, b = group & f[:, g], cells & ~group & f[:, g]
        if a.any() and b.any():
            out[g] = v[a, g].mean() - v[b, g].mean()
    return out


@pytest.mark.parametrize("layout,backend", CASES)
@pytest.mark.parametrize("shape", ["every", "subset", "holes"])
@pytest.mark.parametrize("pick", ["third", "block", "one", "rest_one"])
def test_the_value_from_the_two_blocks_equals_numpy(stores, x, layout, backend, shape, pick):
    cells = universes(x.shape[0])[shape]
    group = group_in(cells, pick)
    _, result, _ = run(stores[layout, backend], group, cells)
    got, bound = value_of(result.moments, result.universe_block)
    want = true_value(x, group, cells)
    assert np.array_equal(np.isnan(got), np.isnan(want)), "a gene with no cell on one side has no value"
    ok = ~np.isnan(want)
    assert (np.abs(got[ok] - want[ok]) <= bound[ok] + 1e-12).all()


def test_a_gene_without_cells_on_one_side_has_no_value_and_is_not_zero(stores, x):
    cells = universes(x.shape[0])["every"]
    group = group_in(cells, "block")
    _, result, _ = run(stores["csr", "zarr"], group, cells)
    got, _ = value_of(result.moments, result.universe_block)
    assert np.isnan(got[5]), "gene 5 is NaN in every cell"
    assert not np.isnan(got[0])


# --- a shifted gene --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", ["csc", "csr", "dense"])
@pytest.mark.parametrize("whole", [True, False])
def test_a_gene_shifted_to_a_mean_of_a_million_keeps_its_precision(tmp_path, x, layout, whole):
    y = x.copy().astype(np.float64)
    rng = np.random.default_rng(2)
    y[:, 0] = 1e6 + rng.normal(0.0, 1.0, y.shape[0])
    y[:, 8] = 1e6 + 3 * rng.normal(0.0, 1.0, y.shape[0]) * (rng.random(y.shape[0]) < 0.5)      # half of it unstored
    y = y.astype(np.float32)
    path = settle(store.make_store(tmp_path / f"shift_{layout}.zarr", y, layout, "zarr"))
    cells = universes(y.shape[0])["every" if whole else "holes"]
    _, result, _ = run(path, group_in(cells, "third"), cells)
    block = result.universe_block
    want = oracle(y, cells)
    np.testing.assert_allclose(block[[0, 8], 1], want[1][[0, 8]], rtol=1e-12)
    np.testing.assert_allclose(block[[0, 8], 2], want[2][[0, 8]], rtol=1e-9)
    assert 0.5 * cells.sum() < want[2][0] < 2.0 * cells.sum(), "the spread of the shifted gene is about 1"


# --- the three paths agree -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", ["csr", "dense"])
def test_the_file_and_the_two_bin_pass_give_the_same_blocks(stores, x, layout):
    path = stores[layout, "zarr"]
    cells = universes(x.shape[0])["every"]
    group = group_in(cells, "third")
    _, by_file, _ = run(path, group, cells)
    _, by_pass, _ = run(path, group, cells, plan_hook=lambda p: setattr(p, "reference", None))
    assert by_file.universe["source"] == "file" and by_pass.universe["source"] == "pass"
    np.testing.assert_array_equal(by_file.moments, by_pass.moments)
    for col, tol in ((0, 0.0), (1, 1e-9), (2, 1e-9)):
        np.testing.assert_allclose(by_file.universe_block[:, col], by_pass.universe_block[:, col], rtol=tol, atol=1e-10)


def test_every_layout_gives_the_same_blocks(stores, x):
    cells = universes(x.shape[0])["every"]
    group = group_in(cells, "third")
    blocks = [run(stores[lay, "zarr"], group, cells)[1].universe_block for lay in ("csc", "csr", "dense")]
    for other in blocks[1:]:
        np.testing.assert_allclose(other, blocks[0], rtol=1e-9, atol=1e-10)


# --- the reads -------------------------------------------------------------------------------------------------------

def last_genes_done(progress):
    return [p for p in progress if p["stage"] == "genes"][-1]["done"]


def plain_done(path, mask):
    """Entries a request without a universe reads for the group ``mask`` (the existing read counter)."""
    plan = gm.plan(get_reader(path), path, gm.parse_request(request_of(mask, universe=None)))
    return last_genes_done([p for k, p in gm.compute(plan, mask) if k == "progress"])


@pytest.mark.parametrize("layout", ["csr", "dense"])
def test_the_file_path_reads_the_groups_chunks_and_a_subset_the_universes(stores, x, layout, monkeypatch):
    path = stores[layout, "zarr"]
    cells = universes(x.shape[0])
    group = group_in(cells["every"], "block")
    run(path, group, cells["every"])                                  # the file is current from here on
    blocks = []
    monkeypatch.setattr(mc, "_on_block_read", blocks.append)
    plan, result, progress = run(path, group, cells["every"])
    assert blocks == [] and result.universe["source"] == "file"
    cover = gm.coverage(plan, group, cells["every"])
    assert cover["universe"] == {"cells": x.shape[0], "whole": True}
    assert last_genes_done(progress) == plain_done(path, group) <= cover["entries"] < plan.layer_entries
    group = group_in(cells["subset"], "block")
    plan, result, progress = run(path, group, cells["subset"])
    assert result.universe["source"] == "pass"
    cover = gm.coverage(plan, group, cells["subset"])
    assert last_genes_done(progress) == plain_done(path, cells["subset"]) <= cover["entries"]
    assert cover["universe"]["whole"] is False


def test_csc_reads_the_layer_as_it_does_without_a_universe(stores, x):
    path = stores["csc", "zarr"]
    cells = universes(x.shape[0])
    for shape in ("every", "subset"):
        group = group_in(cells[shape], "block")
        plan, result, progress = run(path, group, cells[shape])
        plain = gm.plan(get_reader(path), path, gm.parse_request(request_of(group, universe=None)))
        assert gm.coverage(plan, group, cells[shape])["entries"] == gm.coverage(plain, group)["entries"] \
            == plan.layer_entries
        assert last_genes_done(progress) == plain_done(path, group) <= plan.layer_entries


def test_the_estimate_counts_the_file_only_when_the_universe_is_every_cell(tmp_path, x):
    path = settle(store.make_store(tmp_path / "e.zarr", x, "csr", "zarr"))
    cells = universes(x.shape[0])
    group = group_in(cells["every"], "block")
    plan = gm.plan(get_reader(path), path, gm.parse_request(request_of(group)))
    assert plan.reference is not None and plan.reference.state == "build"
    whole = gm.estimate(plan, gm.coverage(plan, group, cells["every"]))
    assert whole["reference"]["state"] == "build" and whole["reference"]["entries"] > 0
    assert whole["entries"] == whole["coverage"]["entries"] + whole["reference"]["entries"]
    part_group = group_in(cells["subset"], "block")
    part = gm.estimate(plan, gm.coverage(plan, part_group, cells["subset"]))
    assert "reference" not in part and part["entries"] == part["coverage"]["entries"]
    unknown = gm.estimate(plan, gm.coverage(plan, None))
    assert "reference" not in unknown and unknown["coverage"]["known"] is False
    plain = gm.plan(get_reader(path), path, gm.parse_request(request_of(group, universe=None)))
    assert plain.reference is None and "reference" not in gm.estimate(plain, gm.coverage(plain, group))


# --- the guard -------------------------------------------------------------------------------------------------------

def hook_on_group_read(monkeypatch, fire_in, rewrite):
    """Run ``rewrite(read number)`` at the first entry of each of the first ``fire_in`` group reads."""
    calls = {"n": 0}
    original = gsc.MomentSums.add

    def wrapper(self, *args):
        if not getattr(self, "_fired", False):
            self._fired = True
            calls["n"] += 1
            if calls["n"] <= fire_in:
                rewrite(calls["n"])
        return original(self, *args)
    monkeypatch.setattr(gsc.MomentSums, "add", wrapper)
    return calls


pytestmark_guard = pytest.mark.skipif(zarr_compat.SHARDED, reason="a sharded array of this size is one file: no single chunk")


@pytestmark_guard
@pytest.mark.parametrize("layout", ["csr", "dense"])
def test_a_chunk_that_moves_during_the_group_read_is_one_rerun_then_correct(tmp_path, x, layout, monkeypatch):
    path = settle(store.make_store(tmp_path / f"g1_{layout}.zarr", x, layout, "zarr"))
    cells = universes(x.shape[0])["every"]
    group = group_in(cells, "third")
    run(path, group, cells)

    def rewrite(n):
        overwrite_a_chunk(path, layout, 1, seed=n)
        age_recent(path, 100 + n)
    calls = hook_on_group_read(monkeypatch, 1, rewrite)
    _, result, _ = run(path, group, cells)
    assert calls["n"] == 2, "the group was read twice"
    assert result.universe["source"] == "file" and "status" not in result.universe
    now = dense_of(path, layout)
    check_block(result.universe_block, oracle(now, cells))
    np.testing.assert_allclose(result.moments[:, :, :3], reference(now, group, [0.0])[:, :, :3], rtol=1e-9, atol=1e-10)


@pytestmark_guard
@pytest.mark.parametrize("layout", ["csr", "dense"])
def test_a_chunk_that_moves_during_both_group_reads_is_store_changing(tmp_path, x, layout, monkeypatch):
    path = settle(store.make_store(tmp_path / f"g2_{layout}.zarr", x, layout, "zarr"))
    cells = universes(x.shape[0])["every"]
    group = group_in(cells, "third")
    run(path, group, cells)

    def rewrite(n):
        overwrite_a_chunk(path, layout, 1, seed=n)
        age_recent(path, 100 + n)
    calls = hook_on_group_read(monkeypatch, 2, rewrite)
    _, result, _ = run(path, group, cells)
    assert calls["n"] == 3, "two guarded reads, then the plain read of the group"
    assert result.universe["status"] == "store_changing" and result.universe["retry_after_s"] == mc.RETRY_AFTER_S
    assert result.universe["message"] and result.universe_block is None
    head, blocks = result.to_reply()
    assert [name for name, _ in blocks] == ["moments"] and [b["name"] for b in head["blocks"]] == ["moments"]
    monkeypatch.undo()
    plan = gm.plan(get_reader(path), path, gm.parse_request(request_of(group, universe=None)))
    plain = list(gm.compute(plan, group))[-1][1]
    np.testing.assert_array_equal(result.moments, plain.moments)


@pytest.mark.parametrize("layout", ["csr", "dense"])
def test_a_chunk_younger_than_the_racy_window_is_store_changing(tmp_path, x, layout):
    path = store.make_store(tmp_path / f"fresh_{layout}.zarr", x, layout, "zarr")          # written this second
    cells = universes(x.shape[0])["every"]
    group = group_in(cells, "third")
    _, result, _ = run(path, group, cells)
    assert result.universe["status"] == "store_changing" and result.universe_block is None
    plan = gm.plan(get_reader(path), path, gm.parse_request(request_of(group, universe=None)))
    np.testing.assert_array_equal(result.moments, list(gm.compute(plan, group))[-1][1].moments)


# --- a request that does not ask -------------------------------------------------------------------------------------

def plain_reply_of(path, mask):
    """What a request without ``universe`` answers: the head of the reply, the digest of its block, its estimate."""
    body = request_of(mask, universe=None)
    plan = gm.plan(get_reader(path), path, gm.parse_request(body))
    cells = gm.mask_of(plan, None, None)
    result = list(gm.compute(plan, cells))[-1][1]
    head, blocks = result.to_reply()
    return {"head": json.loads(json.dumps(head)),
            "blocks": {name: hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest() for name, a in blocks},
            "estimate": json.loads(json.dumps(gm.estimate(plan, gm.coverage(plan, cells))))}


def golden_inputs(tmp_path_factory_or_path, x):
    out = {}
    for layout in ("csc", "csr", "dense"):
        path = settle(store.make_store(os.path.join(str(tmp_path_factory_or_path), f"golden_{layout}.zarr"), x, layout,
                                       "zarr"))
        out[layout] = plain_reply_of(path, masks(x.shape[0])["contiguous"])
    return out


def test_a_request_that_does_not_ask_answers_as_it_always_did(tmp_path, x):
    with open(GOLDEN) as fh:
        golden = json.load(fh)
    assert golden_inputs(tmp_path, x) == golden


# --- refusals --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [1, "true", False, None, 0, [True]])
def test_universe_is_true_or_left_out(x, bad):
    body = request_of(np.ones(x.shape[0], dtype=bool), universe=True)
    body["universe"] = bad
    with pytest.raises(Exception) as err:
        gm.parse_request(body)
    assert err.value.status == 400 and err.value.reason == "bad_feature"


def test_universe_does_not_go_with_a_transform(x):
    with pytest.raises(Exception) as err:
        gm.parse_request(request_of(np.ones(x.shape[0], dtype=bool), transform="zscore"))
    assert err.value.status == 400 and err.value.reason == "bad_feature"
    assert "universe does not go with a transform" in err.value.message
