"""Z-score mean of a group on a CSR or dense layer, through the moments file (package G1b).

The group's moments of the clipped z-score equal the definition (NumPy, every cell's z against all cells) in both layouts
and backends, for each shape of group and clip; they equal a one-gene signature's score, the number of S1's z-scored
gene feature; a second request reads no block of the layer again; an ordinary (not z-scored) request is untouched.
"""
import base64
import itertools

import numpy as np
import pytest

from annzarro.core import gene_moments as gm
from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.core import moments_cache as mc
from annzarro.tests.core import gene_score_store as store
from annzarro.tests.core.moments_helpers import settle
from annzarro.tests.core.test_gene_moments import masks
from annzarro.tests.core.test_gene_moments_zscore import reference

CASES = list(itertools.product(("csr", "dense"), store.BACKENDS))


@pytest.fixture(scope="module")
def x():
    return store.make_matrix()


@pytest.fixture(scope="module")
def stores(tmp_path_factory, x):
    base = tmp_path_factory.mktemp("gmzc")
    return {(lay, be): settle(store.make_store(base / f"{lay}_{be}.{'zarr' if be == 'zarr' else 'h5ad'}", x, lay, be))
            for lay, be in CASES}


def bitset(mask):
    return {"encoding": "bitset-base64", "length": int(mask.size),
            "data": base64.b64encode(np.packbits(mask, bitorder="little").tobytes()).decode()}


def run(path, mask, clip=10.0, thresholds=None):
    body = {"shape": "genes", "member": "t", "sets": {"t": bitset(mask)}, "layer": "X", "transform": "zscore",
            "clip": clip}
    if thresholds:
        body["thresholds"] = thresholds
    plan = gm.plan(get_reader(path), path, gm.parse_request(body))
    cells = gm.mask_of(plan, None, None)
    events = list(gm.compute(plan, cells))
    return plan, events[-1][1], [p for k, p in events if k == "progress"]


@pytest.mark.parametrize("layout,backend", CASES)
@pytest.mark.parametrize("clip", [10.0, 3.0, None])
@pytest.mark.parametrize("which", ["contiguous", "scattered", "odd", "all", "none"])
def test_group_moments_of_the_z_score_equal_the_definition(stores, x, layout, backend, which, clip):
    mask = masks(x.shape[0])[which]
    _, result, _ = run(stores[layout, backend], mask, clip)
    np.testing.assert_allclose(result.moments[:, 0, :3], reference(x, mask, clip)[:, :3], rtol=1e-9, atol=1e-10)
    assert (result.moments[:, 0, 3:] == 0).all()
    assert result.reference["state"] in ("built", "kept") and result.reference["signature"]


@pytest.mark.parametrize("layout,backend", CASES)
def test_constant_empty_and_all_nan_genes_have_n_zero(stores, x, layout, backend):
    _, result, _ = run(stores[layout, backend], masks(x.shape[0])["all"])
    for gene in (2, 3, 5):
        assert (result.moments[gene] == 0).all(), gene
    assert result.moments[0, 0, 0] > 0


def test_the_first_request_builds_and_the_second_reads_no_block(stores, x, monkeypatch):
    path = stores["csr", "zarr"]
    plan, first, _ = run(path, masks(x.shape[0])["contiguous"])
    assert plan.reference.state == "build" and first.reference["state"] == "built"
    reads = []
    monkeypatch.setattr(mc, "_on_block_read", reads.append)
    plan, second, _ = run(path, masks(x.shape[0])["scattered"])
    assert plan.reference.state == "valid" and plan.reference.entries == 0
    assert second.reference["state"] == "kept" and second.reference["signature"] == first.reference["signature"]
    assert reads == []


def test_the_estimate_counts_the_reference_pass_until_it_exists(stores, x):
    path = stores["dense", "zarr"]
    cells = np.ones(x.shape[0], dtype=bool)
    plan, _, _ = run(path, cells)
    before = gm.estimate(gm.plan(get_reader(path), path, gm.parse_request(
        {"shape": "genes", "member": "t", "sets": {"t": bitset(cells)}, "layer": "X", "transform": "zscore"})),
        gm.coverage(plan, cells))
    assert before["reference"]["state"] == "valid" and before["reference"]["entries"] == 0     # built by the run above
    assert before["entries"] == before["coverage"]["entries"]


def test_the_progress_runs_through_the_reference_stage_then_the_genes(tmp_path, x):
    path = settle(store.make_store(tmp_path / "p.zarr", x, "csr", "zarr"))
    plan, _, progress = run(path, masks(x.shape[0])["contiguous"])
    stages = [p["stage"] for p in progress]
    assert stages[0] == "reference" and stages[-1] == "genes" and stages.index("genes") > 0
    total = {p["total"] for p in progress if p["stage"] == "genes"}
    assert len(total) == 1 and progress[-1]["done"] <= total.pop()          # the reads stay within the coverage


@pytest.mark.parametrize("layout", ["csr", "dense"])
def test_the_group_mean_is_the_one_gene_signatures_score(stores, x, layout):
    path, mask = stores[layout, "zarr"], masks(x.shape[0])["contiguous"]
    _, result, _ = run(path, mask)
    got = result.moments[:, 0, :]
    for gene in (0, 1, 4, 6):
        p = gsc.plan(get_reader(path), path, gsc.parse_recipe({"genes": [store.gene(gene)], "method": "zscore_mean",
                                                               "input": "X"}))
        scores = [r for e, r in gsc.compute(p, None) if e == "result"][0].values.astype(np.float64)
        sel = scores[mask & np.isfinite(scores)]
        assert got[gene, 1] / got[gene, 0] == pytest.approx(sel.mean(), rel=1e-5, abs=1e-6), gene


def test_an_ordinary_request_does_not_touch_the_file(stores, x):
    path = stores["csr", "zarr"]
    body = {"shape": "genes", "member": "t", "sets": {"t": bitset(masks(x.shape[0])["all"])}, "layer": "X"}
    plan = gm.plan(get_reader(path), path, gm.parse_request(body))
    assert plan.reference is None
    est = gm.estimate(plan, gm.coverage(plan, gm.mask_of(plan, None, None)))
    assert "reference" not in est
