"""Boxes of the single cells of each group (annzarro/core/group_boxes_cells.py, ``over: "group_cells"``).

Every record is tests/core/test_group_boxes.py's NumPy reference on the group's own cells (a sparse gene's unstored
cells as zeros), in every layout of the grouping fixture: feature-major boxes, the groups turned off left out, a
subset, a z-scored gene, a score, a missing gene and a small group. The sample: seeded, repeatable, drawn once per
group so every gene shows the same cells, whole when the group is small, with the matrix's own value at each cell. The
refusals (``box_count``, ``box_points``) come with their numbers before any gene is read; the stream, the estimate and
the body's refusals.
"""
import numpy as np
import pytest

from annzarro.core import cost_limits
from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.core import group_boxes as gb
from annzarro.tests.core import grouping_store as gstore
from annzarro.tests.core.test_group_boxes import AT, EXACT, _zscored, assert_box, ref_box
from annzarro.tests.server.test_cell_groups_genes_route import (  # noqa: F401  (fixtures)
    CELL_TYPE, client, data, fresh, layout, post)
from annzarro.tests.server.test_cell_groups_route import parse

SIG = {"genes": gstore.GENE_SETS["b_markers"], "method": "mean", "input": "logged"}
LAYOUTS = ["csc.zarr", "csr.zarr", "dense.h5ad"]
SHOWN = np.asarray(gstore.SHOWN_THIRD, dtype=np.int64)


def gene(fid, i, layer="logged", **kw):
    return {"id": fid, "kind": "gene", "name": gstore.gene(i), "layer": layer, **kw}


FEATURES = [gene("a", 1), gene("b", 2, "X"), gene("c", 3, "counts"), gene("d", 5)]


def body(feats=FEATURES, **kw):
    return {"shape": "boxes", "over": "group_cells", "partitionings": [{"source": CELL_TYPE}], "features": feats, **kw}


def run(path, b, rows=None, **kw):
    p = gb.plan(get_reader(path), path, gb.parse_request(b))
    events = list(gb.compute(p, rows, **kw))
    assert events[-1][0] == "result" and {e for e, _ in events[:-1]} <= {"progress"}
    return events[-1][1]


def path_of(layout, name):
    return str(layout / "data" / name)


def column(data, layer, name):
    return data.layer(layer)[:, data.var_names.index(name)].astype(np.float64)


def cells_of(data, res, g, rows=None):
    """The dataset rows of reply group ``g`` among the cells shown."""
    mask = (data.obs["cell_type"].astype(str) == res.grouping.groups[g]["key"][0][2:]).to_numpy()
    idx = np.flatnonzero(mask)
    return idx if rows is None else np.intersect1d(idx, rows)


@pytest.mark.parametrize("name", LAYOUTS)
@pytest.mark.parametrize("subset", ["all", "third"])
def test_every_record_is_numpys_on_the_groups_own_cells(layout, data, name, subset):
    rows = None if subset == "all" else SHOWN
    res = run(path_of(layout, name), body(), rows=rows)
    on = [g for g in range(len(res.grouping.groups))]
    assert res.boxes == [{"row": i, "group": g} for i in range(len(FEATURES)) for g in on]
    assert res.stats.shape == (len(FEATURES) * len(on), 14)
    assert [f["status"] for f in res.features] == ["ok"] * len(FEATURES)
    for i, f in enumerate(FEATURES):
        col = column(data, f["layer"], f["name"])
        for j, g in enumerate(on):
            at = i * len(on) + j
            assert_box(res.stats[at], res.hist[at], res.extreme_values[at], ref_box(col[cells_of(data, res, g, rows)]))


def test_the_layouts_give_the_same_reply(layout):
    a = run(path_of(layout, "csc.zarr"), body())
    for name in LAYOUTS[1:]:
        b = run(path_of(layout, name), body())
        assert np.array_equal(a.stats[:, EXACT], b.stats[:, EXACT], equal_nan=True)
        assert np.array_equal(a.hist, b.hist)


def test_groups_turned_off_have_no_box(layout, data):
    full = run(path_of(layout, "csc.zarr"), body())
    off = [full.grouping.groups[1]["key"], full.grouping.groups[3]["key"]]
    res = run(path_of(layout, "csc.zarr"), body(groups_off=off))
    assert res.off == [1, 3]
    assert [b["group"] for b in res.boxes[:4]] == [0, 2, 4, 5] and len(res.boxes) == 4 * len(FEATURES)
    want = [i * 6 + g for i in range(len(FEATURES)) for g in (0, 2, 4, 5)]
    assert np.array_equal(res.stats, full.stats[want], equal_nan=True)


def test_a_z_scored_gene_a_score_and_a_missing_gene(layout, data):
    feats = [gene("z", 5, transform="zscore", clip=3), {"id": "s", "kind": "score", "recipe": SIG},
             {"id": "m", "kind": "gene", "name": "NOGENE", "layer": "logged"}]
    path = path_of(layout, "csr.zarr")
    res = run(path, body(feats), rows=SHOWN)
    k = len(res.grouping.groups)
    assert [f["status"] for f in res.features] == ["ok", "ok", "missing"]
    z = _zscored(column(data, "logged", gstore.gene(5)), 3.0)
    p = gsc.plan(get_reader(path), path, gsc.parse_recipe(SIG))
    score = [r for e, r in gsc.compute(p, SHOWN) if e == "result"][0].values.astype(np.float64)
    full = np.full(gstore.N_OBS, np.nan)
    full[SHOWN] = score
    for g in range(k):
        idx = cells_of(data, res, g, SHOWN)
        for i, col in ((0, z), (1, full)):
            want = ref_box(col[idx])
            np.testing.assert_allclose(res.stats[i * k + g], want[0], rtol=1e-12, atol=1e-12, equal_nan=True)
        assert res.stats[2 * k + g][AT["n"]] == 0 and res.stats[2 * k + g][AT["n_no_value"]] == idx.size


def test_the_sample_is_once_per_group_seeded_whole_when_small_and_the_matrixs_value(layout, data):
    path = path_of(layout, "csc.zarr")
    res = run(path, body(points={"max": 40, "seed": 7}))
    k = len(res.grouping.groups)
    sizes = [g["n"] for g in res.grouping.groups]
    counts = np.diff(res.point_offsets.astype(np.int64))
    assert counts.tolist() == [min(40, n) for n in sizes] and counts.min() == 5            # the Platelets: whole
    assert res.point_rows.dtype == np.uint32 and res.point_values.shape == (len(FEATURES), counts.sum())
    for g in range(k):
        mine = res.point_rows[res.point_offsets[g]:res.point_offsets[g + 1]].astype(np.int64)
        assert set(mine.tolist()) <= set(cells_of(data, res, g).tolist()) and len(set(mine.tolist())) == mine.size
        if sizes[g] <= 40:
            assert sorted(mine.tolist()) == cells_of(data, res, g).tolist()
    for i, f in enumerate(FEATURES):
        want = column(data, f["layer"], f["name"])[res.point_rows.astype(np.int64)].astype(np.float32)
        assert np.array_equal(res.point_values[i], want)
    again = run(path, body(points={"max": 40, "seed": 7}))
    other = run(path, body(points={"max": 40, "seed": 8}))
    assert np.array_equal(res.point_rows, again.point_rows) and not np.array_equal(res.point_rows, other.point_rows)
    fewer = run(path, body(FEATURES[:2], points={"max": 40, "seed": 7}))
    assert np.array_equal(fewer.point_rows, res.point_rows), "the same cells for every gene, whatever the genes"
    plain = run(path, body())
    assert plain.point_values is None and np.array_equal(plain.stats, res.stats, equal_nan=True)


def test_the_sample_is_of_the_cells_shown_and_a_group_off_has_none(layout, data):
    path = path_of(layout, "csc.zarr")
    full = run(path, body())
    res = run(path, body(points={"max": 30}, groups_off=[full.grouping.groups[0]["key"]]), rows=SHOWN)
    assert res.point_offsets[1] == 0 and len(res.point_offsets) == len(res.grouping.groups) + 1
    assert set(res.point_rows.astype(np.int64).tolist()) <= set(SHOWN.tolist())


def test_the_score_values_ride_with_the_sample(layout, data):
    path = path_of(layout, "csc.zarr")
    res = run(path, body([{"id": "s", "kind": "score", "recipe": SIG}], points={"max": 25}), rows=SHOWN)
    p = gsc.plan(get_reader(path), path, gsc.parse_recipe(SIG))
    score = [r for e, r in gsc.compute(p, SHOWN) if e == "result"][0].values.astype(np.float32)
    at = np.searchsorted(SHOWN, res.point_rows.astype(np.int64))
    np.testing.assert_allclose(res.point_values[0], score[at], rtol=1e-6, atol=1e-6, equal_nan=True)


def test_too_many_boxes_or_points_are_refused_before_any_gene_is_read(layout, monkeypatch):
    path = path_of(layout, "csc.zarr")
    boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a gene was read"))      # noqa: E731
    monkeypatch.setattr("annzarro.core.group_features.drive", boom)
    with cost_limits.override(box_count=10):
        res = run(path, body())
    assert res.refused["reason"] == "box_count" and (res.refused["count"], res.refused["limit"]) == (24, 10)
    head, blocks = res.to_reply()
    assert head["refused"]["reason"] == "box_count" and blocks == []
    with cost_limits.override(box_points=1000):
        res = run(path, body(points={"max": 50}))
    assert res.refused["reason"] == "box_points" and (res.refused["count"], res.refused["limit"]) == (1200, 1000)


def test_the_stream_and_the_estimate(client, layout):
    b = body(points={"max": 20, "seed": 1}, bins=32, extremes=5)
    resp = post(client, layout, b)
    assert resp.status_code == 200, resp.get_data(as_text=True)
    frames, blocks = parse(resp.get_data())
    head = frames[-1]
    assert head["shape"] == "boxes" and head["over"] == "group_cells" and len(head["boxes"]) == 24
    assert head["points"] == {"drawn": 20 * 5 + 5, "n_shown": gstore.N_OBS}
    assert blocks["box_stats"].shape == (24, 14) and blocks["box_hist"].shape == (24, 32)
    assert blocks["point_offsets"].shape == (7,) and blocks["point_values"].shape == (4, 105)
    res = run(path_of(layout, "csc.zarr"), b)
    assert np.array_equal(blocks["box_stats"], res.stats, equal_nan=True)
    assert np.array_equal(blocks["point_rows"], res.point_rows)
    est = post(client, layout, {**b, "estimate_only": True}).get_json()
    assert est["estimate"]["box_values"] > 0 and est["missing"] == {}


@pytest.mark.parametrize("change,reason", [
    ({"features": []}, "bad_feature"), ({"groups_off": ["c:B cell"]}, "bad_request"), ({"bins": 4}, "bad_request"),
    ({"whisker": 0}, "bad_request"), ({"points": {"max": 0}}, "bad_request"), ({"points": {"seed": 1}}, "bad_request"),
    ({"rows": []}, "unknown_field"), ({"boxes": "gene_groups"}, "unknown_field"), ({"partitionings": []}, "bad_request")])
def test_a_bad_body_is_refused(client, layout, change, reason):
    resp = post(client, layout, {**body(), **change})
    assert resp.status_code == 400 and resp.get_json()["reason"] == reason, resp.get_data(as_text=True)
