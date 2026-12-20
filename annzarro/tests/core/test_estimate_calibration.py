"""The time estimates against what was measured on the 95.6M-cell store (A4 perf pass, 2026-12-01; one M3 Max, current
version, every rung under run-timed; raw lines in the lead's a4-perf-082/perf2/results). The estimate must never be low
and at most ESTIMATE_HIGH times the time measured, and the z-score mean's estimate must grow with the group's share of the
cells, as its time does.

The store: 95,624,334 cells, 5,000 genes of which 200 hold values, 10,500,473,009 stored entries, CSC, one matrix.

| rung | what | measured | estimate before |
|---|---|---|---|
| z1  | z-score mean, clip 10, a group of 1.00 % of the cells (200 genes clip) | 322.5 s (second read 76.4 s) | 350.2 s |
| z10 | the same, 6.32 % | 346.8 s (82.9 s) | 350.2 s |
| z50 | the same, 52.42 % | 609.0 s (134.1 s) | 350.2 s (0.57x) |
| anyup | a 50-gene "detected" score over 50 cell lines, 2.66G entries | 40.3 s | 91.0 s |
| E5 | the same, 200 genes, 10.5G entries | 150.4 s, 146.3 s | 352.5 s |
| cellgene | 50 z-scored gene features over 50 cell lines, 2.66G entries | 69.6 s | 89.9 s |
"""
import numpy as np
import pytest

from annzarro.core import cell_groups as cg
from annzarro.core import gene_moments as gm
from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.core import group_features as gf
from annzarro.tests.core import gene_score_store as store

#: An estimate may be at most this many times the measured time (and never below it).
ESTIMATE_HIGH = 1.35

N_CELLS = 95_624_334
ENTRIES = 10_500_473_009
ENTRIES_50 = 2_655_504_456                     # the 50 genes of the anyup and cellgene rungs
#: The grouping's resolve on the store (cell_line_id, 50 groups), as the grouping's own plan charges it: in both
#: group_features rungs' estimates beside the reads
RESOLVE_S = cg.RESOLVE_SECONDS_PER_MCELL * N_CELLS / 1e6

Z_RUNGS = [(954_199, 322.52), (6_040_371, 346.82), (50_127_293, 608.96)]     # (cells in the group, wall s)


def z_estimate(n_group, clip=10.0):
    return gsc.BASE_SECONDS + gm.zscore_seconds("csc", ENTRIES, n_group / N_CELLS, clip, False)


@pytest.mark.parametrize("n_group,measured", Z_RUNGS)
def test_the_zscore_estimate_is_within_its_factor_of_each_measured_rung(n_group, measured):
    est = z_estimate(n_group)
    assert measured <= est <= ESTIMATE_HIGH * measured, f"{n_group}: estimate {est:.0f} s, measured {measured} s"


def test_the_zscore_estimate_grows_with_the_groups_share():
    shares = np.linspace(0, 1, 51)
    est = [gm.zscore_seconds("csc", ENTRIES, s, 10.0, False) for s in shares]
    assert all(b > a for a, b in zip(est, est[1:]))
    # the measured growth from 1 % to 52 % (1.89x) is in the estimate (not the flat 350 s of before)
    ratio = z_estimate(Z_RUNGS[2][0]) / z_estimate(Z_RUNGS[0][0])
    assert ratio == pytest.approx(Z_RUNGS[2][1] / Z_RUNGS[0][1], rel=0.1)


def test_no_clip_has_no_second_read_and_its_term_grows_with_the_share():
    for share in (0.01, 0.5, 1.0):
        with_clip = gm.zscore_seconds("csc", ENTRIES, share, 10.0, False)
        without = gm.zscore_seconds("csc", ENTRIES, share, None, False)
        assert without < with_clip
    second = [gm.zscore_seconds("csc", ENTRIES, s, 10.0, False) - gm.zscore_seconds("csc", ENTRIES, s, None, False)
              for s in (0.01, 0.0632, 0.5242)]
    measured = [76.36, 82.92, 134.13]
    assert all(b > a for a, b in zip(second, second[1:]))
    assert all(m <= s <= ESTIMATE_HIGH * m for s, m in zip(second, measured)), (second, measured)


def test_a_remote_store_is_slower_by_the_remote_factor():
    local = gm.zscore_seconds("csc", ENTRIES, 0.1, 10.0, False)
    assert gm.zscore_seconds("csc", ENTRIES, 0.1, 10.0, True) == pytest.approx(local / gsc.REMOTE_RATE_FACTOR)


@pytest.mark.parametrize("entries,measured", [(ENTRIES_50, 40.34), (ENTRIES, 150.41), (ENTRIES, 146.34)])
def test_a_plain_csc_read_is_within_its_factor(entries, measured):
    est = gsc.estimate_seconds("csc", entries, False) + RESOLVE_S
    assert measured <= est <= ESTIMATE_HIGH * measured, f"{entries}: estimate {est:.0f} s, measured {measured} s"


def test_z_scored_gene_features_cost_their_factor_over_a_plain_read():
    est = gf.read_seconds("csc", ENTRIES_50, ENTRIES_50, False) + RESOLVE_S
    assert 69.61 <= est <= ESTIMATE_HIGH * 69.61, est
    assert gf.read_seconds("csc", ENTRIES_50, 0, False) == pytest.approx(gsc.estimate_seconds("csc", ENTRIES_50, False)
                                                                         - gsc.BASE_SECONDS)


# --------------------------------------------------------------------------------------------- the estimate route

@pytest.fixture(scope="module")
def csc(tmp_path_factory):
    x = store.make_matrix()
    return store.make_store(tmp_path_factory.mktemp("est") / "csc.zarr", x, "csc", "zarr")


def z_plan(path, mask, clip=10.0):
    request = gm.Request(None, None, {"t": mask}, "t", "X", (0.0,), None, False, False, "zscore", clip)
    return gm.plan(get_reader(path), path, request)


def test_the_route_estimate_of_a_zscore_grows_with_the_group_and_a_clip(csc, monkeypatch):
    # a few entries a second, so the fixture's few hundred entries take seconds the estimate shows
    monkeypatch.setattr(gm, "ZSCORE_RATE", 40.0)
    monkeypatch.setattr(gm, "ZSCORE_SECOND_RATE", 130.0)
    n = store.N_OBS
    seconds = []
    for k in (n // 50, n // 4, n // 2, n):
        mask = np.zeros(n, dtype=bool)
        mask[:k] = True
        p = z_plan(csc, mask)
        seconds.append(gm.estimate(p, gm.coverage(p, mask))["seconds"])
    assert all(b >= a for a, b in zip(seconds, seconds[1:])) and seconds[-1] > seconds[0], seconds
    mask = np.zeros(n, dtype=bool)
    mask[: n // 2] = True
    p, q = z_plan(csc, mask), z_plan(csc, mask, clip=None)
    assert gm.estimate(q, gm.coverage(q, mask))["seconds"] < gm.estimate(p, gm.coverage(p, mask))["seconds"]
    # before the grouping is resolved the share is not known: the estimate is that of every cell, never lower
    unknown = gm.estimate(p, gm.coverage(p, None))["seconds"]
    assert unknown >= seconds[-1]


def test_a_plain_moments_estimate_is_the_layers_read(csc):
    n = store.N_OBS
    mask = np.zeros(n, dtype=bool)
    mask[:10] = True
    request = gm.Request(None, None, {"t": mask}, "t", "X", (0.0,), None, False, False, None, None)
    p = gm.plan(get_reader(csc), csc, request)
    cover = gm.coverage(p, mask)
    assert gm.estimate(p, cover)["seconds"] == pytest.approx(round(gsc.estimate_seconds("csc", cover["entries"], False), 2))


#: A store stored by cell (CSR): 1e6 cells, 753,179,177 stored entries; a score of 30 genes (and a grouping by it) is two scans
#: of the matrix. Wall times of one run each, zarr and .h5ad, `annzarro serve` and `annzarro start` (2026-12-20).
CSR_ENTRIES = 753_179_177
CSR_MEASURED = [38.81, 40.81, 41.59, 36.18, 38.26, 39.54, 41.05, 37.94]


def test_a_scan_of_a_matrix_stored_by_cell_is_within_its_factor():
    estimate = gsc.estimate_seconds("csr", 2 * CSR_ENTRIES, False)
    assert max(CSR_MEASURED) <= estimate <= ESTIMATE_HIGH * min(CSR_MEASURED), estimate
