"""POST /api/v1/data/cell_groups, ``shape: "genes"`` with ``"groups": "all"`` (Cell-Gene P4a; cache-followons-082 1.5):
the moments of every gene over every group of a grouping, from one pass.

Guarantee 2: group ``g``'s slice equals the one-group reply for ``g`` exactly (``numpy.array_equal``), on CSC, CSR and
dense, zarr and h5ad, stores with small chunks included, at two thresholds (one negative: the implicit zeros count above
it), every cell and a subset, hidden small groups and ``rest: exclude`` (cells in no group are in no slice), non-finite
values and a gene with no stored entry. Guarantee 3: against the grouping shape's ``feature_moments`` (other read
pieces) ``n`` and ``n_above`` exactly, ``sum``, ``sumsq`` and ``sum_above`` within 1e-12. Then the limit
(``genes_all_groups_mb``: refused before any gene is read, plain or in the stream), the estimate, cancel and pause, and
the refusals of the body.
"""
import json

import numpy as np
import pytest

from annzarro.core import cost_limits
from annzarro.core import gene_moments as gm
from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.server.routes import cell_groups as route
from annzarro.tests.core import grouping_store as gstore
from annzarro.tests.server.test_cell_groups_genes_route import (  # noqa: F401  (fixtures)
    CELL_TYPE, client, data, fresh, layout, post)
from annzarro.tests.server.test_cell_groups_route import parse

STORES = ["csc.zarr", "csr.zarr", "dense.zarr", "csc.h5ad", "csr.h5ad", "dense.h5ad", "chunked_csc.zarr",
          "chunked_csr.zarr", "chunked_dense.zarr"]
THRESHOLDS = [0.5, -1.0]
SAMPLE = {"type": "obs", "key": "sample"}          # 30 groups, one of them hidden small below
RTOL = 1e-12


def body(parts=({"source": CELL_TYPE},), **kw):
    return {"shape": "genes", "partitionings": list(parts), "groups": "all", **kw}


def stream(client, layout, b, name):
    resp = post(client, layout, b, name=name)
    assert resp.status_code == 200, resp.get_data(as_text=True)
    frames, blocks = parse(resp.get_data())
    return frames[-1], blocks


def one_group(client, layout, b, key, name):
    one = {k: v for k, v in b.items() if k != "groups"}
    head, blocks = stream(client, layout, {**one, "group": key}, name)
    assert "refused" not in head, head
    return blocks["moments"]


@pytest.mark.parametrize("name", STORES)
@pytest.mark.parametrize("layer", ["logged", "X", "counts"])
def test_each_group_slice_is_its_one_group_reply_exactly(client, layout, name, layer):
    b = body(layer=layer, thresholds=THRESHOLDS)
    head, blocks = stream(client, layout, b, name)
    assert head["groups"] and head["group"] is None and head["n_var"] == gstore.N_VAR
    allm = blocks["moments"]
    assert allm.shape == (len(head["groups"]), gstore.N_VAR, 5 * len(THRESHOLDS))
    for g, key in enumerate(head["groups"]):
        assert np.array_equal(allm[g], one_group(client, layout, b, key, name)), (name, layer, key)


@pytest.mark.parametrize("name", ["csc.zarr", "chunked_csr.zarr", "dense.h5ad"])
def test_a_subset_hidden_small_groups_and_rest_exclude_leave_out_their_cells(client, layout, name):
    # Platelet is left out (rest: exclude); with 700 cells shown, Monocyte and Dendritic are under 100 and hidden
    kept = ["c:B cell", "c:T cell", "c:NK cell", "c:Monocyte", "c:Dendritic"]
    b = body([{"source": CELL_TYPE, "rest": "exclude", "levels": kept}], layer="logged", thresholds=[0.0],
             small={"threshold": 100, "mode": "hide"}, subset={"n": 700, "seed": 3})
    head, blocks = stream(client, layout, b, name)
    assert head["n_shown"] == 700 and head["groups"] == [["c:B cell"], ["c:T cell"], ["c:NK cell"]]
    allm = blocks["moments"]
    for g, key in enumerate(head["groups"]):
        assert np.array_equal(allm[g], one_group(client, layout, b, key, name))
    assert allm[:, 0, 0].sum() < 700 - 100                            # the cells left out are in no slice


def test_a_grouping_with_no_group_gives_an_empty_block(client, layout):
    b = body([{"source": CELL_TYPE, "rest": "exclude", "levels": ["c:Platelet"]}], layer="logged",
             small={"threshold": 100, "mode": "hide"})
    head, blocks = stream(client, layout, b, "csr.zarr")
    assert head["groups"] == [] and blocks["moments"].shape == (0, gstore.N_VAR, 5)


def _grouping_moments(client, layout, name, layer, thresholds):
    feats = [{"id": f"t{i}g{j}", "kind": "gene", "name": gstore.gene(j), "layer": layer, "detect_above": t}
             for i, t in enumerate(thresholds) for j in range(gstore.N_VAR)]
    head, blocks = stream(client, layout, {"shape": "grouping", "partitionings": [{"source": CELL_TYPE}],
                                           "features": feats}, name)
    fm = blocks["feature_moments"]                                    # [features, groups, 5]
    return [g["key"] for g in head["groups"]], fm.reshape(len(thresholds), gstore.N_VAR, len(head["groups"]), 5)


@pytest.mark.parametrize("name", ["csc.zarr", "csr.h5ad", "chunked_dense.zarr"])
def test_against_the_grouping_shapes_feature_moments(client, layout, name):
    head, blocks = stream(client, layout, body(layer="logged", thresholds=THRESHOLDS), name)
    keys, fm = _grouping_moments(client, layout, name, "logged", THRESHOLDS)
    allm = blocks["moments"].reshape(len(head["groups"]), gstore.N_VAR, len(THRESHOLDS), 5)
    assert keys == head["groups"]
    for t in range(len(THRESHOLDS)):
        mine = allm[:, :, t, :]                                       # [groups, genes, 5]
        theirs = np.transpose(fm[t], (1, 0, 2))                       # [groups, genes, 5]
        assert np.array_equal(mine[..., [0, 3]], theirs[..., [0, 3]])
        np.testing.assert_allclose(mine[..., [1, 2, 4]], theirs[..., [1, 2, 4]], rtol=RTOL, atol=1e-12)


def _with_non_finite(d):
    x, logged = d.x.copy(), d.logged.copy()
    rng = np.random.default_rng(4)
    for arr in (x, logged):
        idx = rng.choice(arr.size, 600, replace=False)
        arr.flat[idx[:300]] = np.nan
        arr.flat[idx[300:450]] = np.inf
        arr.flat[idx[450:]] = -np.inf
    x[:, 7] = np.nan
    return gstore.GroupingData(d.obs, x, logged, d.counts, d.obsm, d.obsp)


@pytest.mark.parametrize("lay,backend", [("csc", "zarr"), ("csr", "zarr"), ("dense", "h5ad")])
def test_non_finite_values_and_a_gene_with_no_stored_entry(client, layout, data, lay, backend):
    name = f"nf_{lay}.{'zarr' if backend == 'zarr' else 'h5ad'}"
    gstore.make_store(layout / "data" / name, lay, backend, data=_with_non_finite(data))
    for layer in ("X", "counts"):                                     # counts: gene 3 has no stored entry at all
        b = body(layer=layer, thresholds=THRESHOLDS)
        head, blocks = stream(client, layout, b, name)
        for g, key in enumerate(head["groups"]):
            assert np.array_equal(blocks["moments"][g], one_group(client, layout, b, key, name))
    assert (blocks["moments"][:, 3, [1, 2, 4]] == 0).all()           # an all-zero gene: no sum, but its cells


def test_the_reply_and_the_estimate(client, layout):
    est = post(client, layout, {**body(layer="logged"), "estimate_only": True}).get_json()["estimate"]
    one = post(client, layout, {**{k: v for k, v in body(layer="logged").items() if k != "groups"},
                                "group": ["c:B cell"], "estimate_only": True}).get_json()["estimate"]
    assert est["entries"] == one["entries"] and est["tier"] == "auto"        # CSC: the layer, either way
    head, blocks = stream(client, layout, body(layer="logged"), "csc.zarr")
    assert head["shape"] == "genes" and head["thresholds"] == [0.0] and head["moments"] == list(gm.MOMENTS)
    assert head["blocks"] == [{"name": "moments", "dtype": "float64", "shape": [6, gstore.N_VAR, 5]}]
    assert head["n_group"] == gstore.N_OBS and len(head["groups"]) == 6


def test_over_the_limit_is_refused_before_any_gene_is_read(layout, tmp_path, monkeypatch):
    from annzarro.server.core import create_app
    reads = []
    real = gsc._CscSource.row_moments_all

    def counting(self, *a, **kw):
        reads.append(1)
        return real(self, *a, **kw)
    monkeypatch.setattr(gsc._CscSource, "row_moments_all", counting)
    many = body([{"source": SAMPLE}], layer="logged")                 # 30 groups x 40 genes x 40 B = 48,000 B
    path = str(layout / "data" / "csc.zarr")
    with cost_limits.override(genes_all_groups_mb=1):
        assert gm.check_all_groups(gm.plan(get_reader(path), path, gm.parse_request(many)), 30) is None
    monkeypatch.setattr(gm, "all_groups_bytes", lambda k, n_var, t: k * (1 << 20))    # 1 MB a group: 30 MB
    client = create_app({"TESTING": True, "data_dir": str(layout / "data"), "log_file": str(tmp_path / "t.log"),
                         "limits": {"genes_all_groups_mb": 8}}).test_client()
    head, blocks = stream(client, layout, many, "csc.zarr")             # resolved in the stream
    assert head["refused"]["reason"] == "all_groups_too_large" and blocks == {}
    assert head["refused"]["count"] == 30 << 20 and head["refused"]["limit"] == 8 << 20
    assert reads == []
    stream(client, layout, {"shape": "grouping", "partitionings": [{"source": SAMPLE}]}, "csc.zarr")   # now cached
    resp = post(client, layout, many)                                    # known before the stream: plain 422
    assert resp.status_code == 422 and resp.get_json()["reason"] == "all_groups_too_large"
    assert resp.get_json()["limit"] == 8 << 20 and resp.get_json()["count"] == 30 << 20
    assert reads == []


@pytest.mark.parametrize("extra", [{"member": "t", "sets": {}}, {"group": ["c:B cell"]}, {"groups": "some"},
                                   {"transform": "zscore"}, {"universe": True}, {"clip": 2}])
def test_a_body_that_does_not_go_with_every_group_is_refused(client, layout, extra):
    resp = post(client, layout, {**body(layer="logged"), **extra})
    assert resp.status_code == 400, resp.get_data(as_text=True)


class Pause:
    def __init__(self, every):
        self.every, self.asked, self.waits = every, 0, 0

    def wanted(self):
        self.asked += 1
        return self.asked % self.every == 0

    def wait(self):
        self.waits += 1


@pytest.mark.parametrize("name", ["chunked_csc.zarr", "chunked_csr.zarr", "chunked_dense.zarr"])
def test_pause_between_reads_gives_the_same_moments_and_cancel_stops(layout, monkeypatch, name):
    monkeypatch.setattr(gsc, "STAT_CHUNK", 1000)
    monkeypatch.setattr(gsc, "MAX_GROUP_ENTRIES", 500)
    monkeypatch.setattr(gsc, "SEGMENT_ENTRIES", 400)
    path = str(layout / "data" / name)
    codes = np.asarray(gstore.make_data().obs["cell_type"].cat.codes, dtype=np.uint8)

    def run(**kw):
        with gsc.open_source(get_reader(path), path, "logged") as src:
            steps = src.row_moments_all(codes, 6, [0.0], budget=1, **kw)      # one read at a time: many asks
            while True:
                try:
                    next(steps)
                except StopIteration as stop:
                    return stop.value
    plain = run()
    pause = Pause(2)
    paused = run(pause=pause)
    assert pause.waits > 0 and np.array_equal(plain, paused)
    asked = []
    with pytest.raises(gsc.ScoreCancelled):
        run(should_stop=lambda: asked.append(1) or len(asked) > 2)


def test_the_route_holds_room_for_every_groups_sums(layout):
    plan = gm.plan(get_reader(str(layout / "data" / "csc.zarr")), str(layout / "data" / "csc.zarr"),
                   gm.parse_request(body(layer="logged")))
    one = gm.plan(get_reader(str(layout / "data" / "csc.zarr")), str(layout / "data" / "csc.zarr"),
                  gm.parse_request({k: v for k, v in body(layer="logged").items() if k != "groups"} | {"group": ["c:B cell"]}))
    full, _ = route.genes_reservation(plan, gstore.N_OBS, 1000)
    full_one, _ = route.genes_reservation(one, gstore.N_OBS, 1000)
    assert full - full_one >= (64 << 20)
    assert json.loads(json.dumps(plan.request.thresholds)) == [0.0]
