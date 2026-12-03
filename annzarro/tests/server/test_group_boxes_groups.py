"""Boxes over groups (annzarro/core/group_boxes_groups.py, Cell-Gene slice A7a).

Every record equals the record made from the grouping shape's own ``feature_moments`` (what the browser's tier draws
from): the statistic and the scaling by ``core/group_statistics.py`` (held to the browser's oracle in
tests/core/test_group_statistics.py), the matrix as ``buildMatrix`` makes it, the boxes as ``boxesOf`` makes them, each
box by tests/core/test_group_boxes.py's NumPy reference. Both arrangements, every scaling, several statistics, one-row
sections under each gene step, a score row, a count row and an empty row, several sections under Group over genes, a
z-scored statistic, a missing gene, a subset and a small group; the ``box_values`` refusal with its numbers; both read
routes forced in turn (records within 1e-12); the estimate and its route, cancel and pause, the stream, and the
refusals of the body.
"""
import json

import numpy as np
import pytest

from annzarro.core import cell_groups as cg
from annzarro.core import cost_limits
from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.core import group_boxes as gb
from annzarro.core import group_boxes_groups as gbg
from annzarro.core import group_features as gf
from annzarro.core import group_statistics as st
from annzarro.tests.core import grouping_store as gstore
from annzarro.tests.core.test_group_boxes import AT, EXACT, ref_box
from annzarro.tests.server.test_cell_groups_genes_route import (  # noqa: F401  (fixtures)
    CELL_TYPE, client, data, fresh, layout, post)
from annzarro.tests.server.test_cell_groups_route import parse

SIG = {"genes": gstore.GENE_SETS["b_markers"], "method": "mean", "input": "logged"}
CONDITION = {"type": "obs", "key": "condition"}


def gene(fid, i, layer="logged", **kw):
    return {"id": fid, "kind": "gene", "name": gstore.gene(i), "layer": layer, **kw}


def features_and_rows(transform=False):
    """Three sections: gene rows; a one-row section of genes; a section with a score row, a count row and an empty
    row; and a gene the dataset lacks."""
    extra = {"transform": "zscore", "clip": 3} if transform else {}
    feats = [gene(f"g{i}", i, **extra) for i in (0, 1, 2, 4, 5, 6, 7)]
    feats.append({"id": "nogene", "kind": "gene", "name": "NOGENE", "layer": "logged", **extra})
    feats.append({"id": "sig", "kind": "score", "recipe": SIG, "column": "mean", "layer": "logged"})
    rows = [{"section": 0, "kind": "gene", "feature": "g0"}, {"section": 0, "kind": "gene", "feature": "g1"},
            {"section": 0, "kind": "gene", "feature": "g2"}, {"section": 0, "kind": "gene", "feature": "nogene"},
            {"section": 1, "kind": "set", "step": "rows_mean", "features": ["g4", "g5", "g6", "nogene"]},
            {"section": 2, "kind": "set", "feature": "sig"}, {"section": 2, "kind": "set", "count": True},
            {"section": 2, "kind": "empty"}, {"section": 3, "kind": "gene", "feature": "g7"}]
    return feats, rows


def body(feats, rows, stat="mean", scaling="none", boxes="gene_groups", parts=({"source": CELL_TYPE},), **kw):
    return {"shape": "boxes", "over": "groups", "partitionings": list(parts), "features": feats, "rows": rows,
            "boxes": boxes, "statistic": {"stat": stat, "layer": "logged"}, "scaling": scaling, **kw}


def run(path, b, rows=None, **kw):
    p = gb.plan(get_reader(path), path, gb.parse_request(b))
    events = list(gb.compute(p, rows, **kw))
    assert events[-1][0] == "result" and {e for e, _ in events[:-1]} <= {"progress"}
    return events[-1][1]


def grouping_moments(path, b, rows=None):
    """The grouping shape's own feature moments for the same partitionings and features: {id: [k, 5]}, sizes."""
    gr = cg.parse_request({"shape": "grouping", "partitionings": b["partitionings"], "small": b.get("small"),
                           "features": b["features"], "subset": b.get("subset")})
    p = gf.plan(get_reader(path), path, gr)
    res = [r for e, r in gf.compute(p, rows) if e == "result"][0]
    off = {tuple(key) for key in b.get("groups_off", [])}
    on = [g for g, group in enumerate(res.grouping.groups) if tuple(group["key"]) not in off]     # narrowMoments
    out = {f["id"]: np.asarray(res.feature_moments[i])[on] for i, f in enumerate(b["features"])}
    status = {f["id"]: f["status"] for f in res.features}
    return out, np.asarray([res.grouping.groups[g]["n"] for g in on], dtype=np.float64), status


def reference(path, b, rows=None):
    """The records the browser's tier would draw: buildMatrix's values from the grouping shape's moments, the
    scaling, then boxesOf, each box by ref_box."""
    moments, sizes, status = grouping_moments(path, b, rows)
    k = sizes.size
    stat, scaling = b["statistic"]["stat"], b["scaling"]
    have = lambda fid: status.get(fid) == "ok"                       # noqa: E731
    raw, refs = [], []
    for r in b["rows"]:
        ref = None
        if r["kind"] == "empty":
            v = np.full(k, np.nan)
        elif stat == "count" or r.get("count"):
            v = sizes.copy()
        elif "step" in r:
            got = [moments[f] for f in r["features"] if have(f)]
            v = st.combine_rows(r["step"], stat, got, k) if got else np.full(k, np.nan)
        else:
            m = moments[r["feature"]] if have(r["feature"]) else None
            v = np.full(k, np.nan) if m is None else st.statistic_column(stat, m, k)
            ref = None if m is None else st.pooled_reference(m)
        raw.append(v)
        refs.append(ref)
    flat = np.concatenate(raw)
    refs = [ref if ref is not None else st.across_groups(flat, i, k) for i, ref in enumerate(refs)]
    values = st.scale(flat, len(raw), k, scaling, refs).reshape(len(raw), k)
    bins, ext, whisker = b.get("bins", 256), b.get("extremes", 20), b.get("whisker", 1.5)
    if b["boxes"] == "gene_groups":
        return [ref_box(values[i], bins, ext, whisker) for i in range(len(raw))]
    out, order = [], []
    for r in b["rows"]:
        if r["section"] not in order:
            order.append(r["section"])
    for s in order:
        idx = [i for i, r in enumerate(b["rows"]) if r["section"] == s]
        out += [ref_box(values[idx, g], bins, ext, whisker) for g in range(k)]
    return out


def assert_records(res, want, rtol=1e-12):
    assert res.stats.shape[0] == len(want)
    for i, (s, h, e) in enumerate(want):
        assert np.array_equal(res.stats[i, [AT["n"], AT["n_no_value"]]], s[[AT["n"], AT["n_no_value"]]]), i
        np.testing.assert_allclose(res.stats[i], s, rtol=rtol, atol=1e-12, equal_nan=True, err_msg=str(i))
        if rtol == 1e-12:
            assert abs(res.hist[i] - h).sum() <= 2, i                  # a value on a bin edge may move by its last bit
        np.testing.assert_allclose(res.extreme_values[i], e, rtol=rtol, atol=1e-12, equal_nan=True, err_msg=str(i))


STORES = ["csc.zarr", "chunked_csr.zarr", "dense.h5ad"]


@pytest.mark.parametrize("name", STORES)
@pytest.mark.parametrize("boxes", gbg.ARRANGEMENTS)
@pytest.mark.parametrize("scaling", st.SCALINGS)
def test_every_record_is_the_one_made_from_the_grouping_shapes_moments(layout, name, boxes, scaling):
    path = str(layout / "data" / name)
    feats, rows = features_and_rows()
    b = body(feats, rows, scaling=scaling, boxes=boxes)
    res = run(path, b)
    assert_records(res, reference(path, b))
    assert [f["status"] for f in res.features] == ["ok"] * 7 + ["missing", "ok"]
    if boxes == "gene_groups":
        assert res.boxes == [{"section": r["section"], "row": i, "count": 6} for i, r in enumerate(rows)]
    else:
        assert res.boxes[0] == {"section": 0, "group": 0, "count": 4} and len(res.boxes) == 4 * 6
        assert [b["count"] for b in res.boxes[6:24:6]] == [1, 3, 1]


@pytest.mark.parametrize("stat", ["fraction_of_cells", "mean_expressing", "sd", "sum", "mean_vs_rest", "count"])
@pytest.mark.parametrize("step", st.ROW_STEPS)
def test_every_statistic_and_gene_step(layout, stat, step):
    path = str(layout / "data" / "csc.zarr")
    feats, rows = features_and_rows()
    rows = [dict(r, step=step) if "step" in r else r for r in rows]
    for scaling in ("none", "z_pooled", "group"):
        b = body(feats, rows, stat=stat, scaling=scaling, boxes="group_genes")
        assert_records(run(path, b), reference(path, b))


def test_a_z_scored_statistic(layout):
    path = str(layout / "data" / "csr.zarr")
    feats, rows = features_and_rows(transform=True)
    rows = [r for r in rows if r.get("feature") != "sig"]
    feats = [f for f in feats if f["id"] != "sig"]
    for boxes in gbg.ARRANGEMENTS:
        b = body(feats, rows, stat="zscore_mean", scaling="z_groups", boxes=boxes)
        assert_records(run(path, b), reference(path, b))


def test_a_subset_and_a_small_group(layout):
    path = str(layout / "data" / "chunked_csc.zarr")
    feats, rows = features_and_rows()
    b = body(feats, rows, scaling="var", small={"threshold": 50, "mode": "collect"}, subset={"n": 600, "seed": 1})
    p = gb.plan(get_reader(path), path, gb.parse_request(b))
    from annzarro.core import subset as cell_subset
    from annzarro.server.core import create_app
    app = create_app({"TESTING": True, "data_dir": str(layout / "data")})
    resolved = cell_subset.resolve(get_reader(path), path, json.dumps(b["subset"]), app.config, client=None, low=False)
    shown = resolved.indices
    res = [r for e, r in gb.compute(p, shown) if e == "result"][0]
    assert_records(res, reference(path, b, shown))
    head, _ = res.to_reply()
    assert head["n_shown"] == 600 and any(g["key"] == ["@small"] for g in head["groups"])


@pytest.mark.parametrize("name", ["csc.zarr", "csr.h5ad", "chunked_dense.zarr"])
def test_both_read_routes_give_the_same_records(layout, monkeypatch, name):
    path = str(layout / "data" / name)
    feats = [gene(f"g{i}", i) for i in (0, 1, 2, 5)]
    rows = [{"section": 0, "kind": "gene", "feature": f["id"]} for f in feats[:3]] + \
           [{"section": 1, "kind": "set", "step": "rows_z", "features": ["g0", "g5"]}]
    got = {}
    for route in ("genes", "one_pass"):
        monkeypatch.setattr(gbg, "FORCE_ROUTE", route)
        for boxes in gbg.ARRANGEMENTS:
            res = run(path, body(feats, rows, scaling="z_pooled", boxes=boxes))
            assert res.route == route
            got[route, boxes] = res
    for boxes in gbg.ARRANGEMENTS:
        a, b = got["genes", boxes], got["one_pass", boxes]
        assert np.array_equal(a.stats[:, [AT["n"], AT["n_no_value"]]], b.stats[:, [AT["n"], AT["n_no_value"]]])
        np.testing.assert_allclose(a.stats, b.stats, rtol=1e-12, atol=1e-12, equal_nan=True)


def test_the_one_pass_falls_back_when_its_block_would_not_fit(layout, monkeypatch):
    path = str(layout / "data" / "csc.zarr")
    monkeypatch.setattr(gbg, "FORCE_ROUTE", "one_pass")
    feats = [gene("g0", 0)]
    b = body(feats, [{"section": 0, "kind": "gene", "feature": "g0"}])
    monkeypatch.setattr(gbg.gm, "all_groups_bytes", lambda k, n_var, t: 1 << 40)
    res = run(path, b)
    assert res.route == "genes"
    assert_records(res, reference(path, b))


def test_over_box_values_is_refused_before_any_gene_is_read(layout, monkeypatch):
    path = str(layout / "data" / "csc.zarr")
    reads = []
    monkeypatch.setattr(gbg, "_by_gene", lambda *a, **kw: reads.append(1) or iter(()))
    feats, rows = features_and_rows()
    with cost_limits.override(box_values=40):
        res = run(path, body(feats, rows, boxes="group_genes"))             # 9 rows x 6 groups = 54 values
        head, blocks = res.to_reply()
        assert head["refused"]["reason"] == "box_values" and blocks == []
        assert head["refused"]["count"] == 54 and head["refused"]["limit"] == 40 and reads == []
        res = run(path, body(feats, rows, boxes="gene_groups", scaling="group"))
        assert res.to_reply()[0]["refused"]["count"] == 54
    monkeypatch.undo()
    with cost_limits.override(box_values=40):                                # a row-wise scaling holds no matrix
        assert "refused" not in run(path, body(feats, rows, boxes="gene_groups", scaling="z_groups")).to_reply()[0]


def test_the_estimate_and_the_route(layout, monkeypatch):
    path = str(layout / "data" / "csc.zarr")
    feats, rows = features_and_rows()
    p = gb.plan(get_reader(path), path, gb.parse_request(body(feats, rows)))
    est = p.estimate()
    assert est["route"] == "genes" and est["tier"] == "auto" and est["entries"] > 0       # a score: gene by gene
    plain = [gene(f"g{i}", i) for i in range(gstore.N_VAR)]
    many = body(plain, [{"section": 0, "kind": "gene", "feature": f["id"]} for f in plain])
    p = gb.plan(get_reader(path), path, gb.parse_request(many))
    assert p.estimate()["route"] in ("genes", "one_pass")
    monkeypatch.setitem(gsc.RATES, "csc", 1.0)
    assert gb.plan(get_reader(path), path, gb.parse_request(many)).tier == "refused"


class Pause:
    def __init__(self):
        self.asked, self.waits = 0, 0

    def wanted(self):
        self.asked += 1
        return self.asked % 2 == 0

    def wait(self):
        self.waits += 1


def test_pause_gives_the_same_records_and_cancel_stops(layout, monkeypatch):
    monkeypatch.setattr(gsc, "MAX_GROUP_ENTRIES", 1)
    path = str(layout / "data" / "csc.zarr")
    feats, rows = features_and_rows()
    b = body(feats, rows, boxes="group_genes", scaling="var")
    plain = run(path, b)
    pause = Pause()
    paused = run(path, b, pause=pause)
    assert pause.waits > 0 and np.array_equal(plain.stats, paused.stats, equal_nan=True)
    asked = []
    with pytest.raises(gsc.ScoreCancelled):
        run(path, b, should_stop=lambda: asked.append(1) or len(asked) > 5)


def test_the_stream(client, layout):
    feats, rows = features_and_rows()
    b = body(feats, rows, boxes="group_genes", scaling="z_groups", bins=32, extremes=5)
    resp = post(client, layout, b)
    assert resp.status_code == 200, resp.get_data(as_text=True)
    frames, blocks = parse(resp.get_data())
    head = frames[-1]
    assert head["shape"] == "boxes" and head["over"] == "groups" and head["route"] == "genes"
    assert [g["key"] for g in head["groups"]][0] == ["c:B cell"] and len(head["boxes"]) == 24
    assert blocks["box_stats"].shape == (24, 14) and blocks["box_hist"].shape == (24, 32)
    assert blocks["box_extremes"].shape == (24, 2, 5)
    res = run(str(layout / "data" / "csc.zarr"), b)
    assert np.array_equal(blocks["box_stats"], res.stats, equal_nan=True)
    est = post(client, layout, {**b, "estimate_only": True}).get_json()
    assert est["estimate"]["route"] == "genes" and est["missing"] == {"genes": ["NOGENE"]}


@pytest.mark.parametrize("change,reason", [
    ({"boxes": "group_gene"}, "bad_request"), ({"scaling": "log"}, "bad_request"),
    ({"statistic": {"stat": "median"}}, "bad_request"), ({"statistic": {"stat": "mean", "how": 1}}, "unknown_field"),
    ({"rows": []}, "bad_request"), ({"rows": [{"section": 0, "kind": "gene", "feature": "zz"}]}, "bad_feature"),
    ({"rows": [{"section": -1, "kind": "empty"}]}, "bad_request"),
    ({"rows": [{"section": 0, "kind": "set", "step": "rows_max", "features": ["g0"]}]}, "bad_request"),
    ({"rows": [{"section": 0, "kind": "gene"}]}, "bad_feature"), ({"bins": 4}, "bad_request"),
    ({"whisker": 0}, "bad_request"), ({"measures": []}, "unknown_field")])
def test_a_bad_body_is_refused(client, layout, change, reason):
    feats, rows = features_and_rows()
    resp = post(client, layout, {**body(feats, rows), **change})
    assert resp.status_code == 400 and resp.get_json()["reason"] == reason, resp.get_data(as_text=True)


def test_the_count_statistic_needs_no_feature(layout):
    path = str(layout / "data" / "csc.zarr")
    b = body([], [{"section": 0, "kind": "gene"}, {"section": 0, "kind": "set", "count": True}], stat="count")
    res = run(path, b)
    _, sizes, _ = grouping_moments(path, {**b, "features": []})
    assert res.stats[0, AT["n"]] == 6 and res.stats[0, AT["max"]] == sizes.max()
    assert np.array_equal(res.stats[0], res.stats[1], equal_nan=True)
    assert EXACT


@pytest.mark.parametrize("boxes", gbg.ARRANGEMENTS)
@pytest.mark.parametrize("stat,scaling", [("mean_vs_rest", "none"), ("mean", "z_pooled"), ("fraction_of_cells", "group"),
                                          ("sd", "var"), ("mean", "z_groups"), ("count", "none")])
def test_groups_turned_off_are_left_out_of_every_statistic(layout, monkeypatch, boxes, stat, scaling):
    """utils/drawn-groups.js: the browser narrows the reply's groups before the model, so an off group is in no box, no
    rest, no pooled reference and no scaling. Both routes."""
    path = str(layout / "data" / "csc.zarr")
    feats, rows = features_and_rows()
    full = run(path, body(feats, rows, stat=stat, scaling=scaling, boxes=boxes))
    keys = [g["key"] for g in full.grouping.groups]
    b = body(feats, rows, stat=stat, scaling=scaling, boxes=boxes, groups_off=[keys[1], keys[4], ["c:no such group"]])
    for route in ("genes", "one_pass"):
        monkeypatch.setattr(gbg, "FORCE_ROUTE", route)
        res = run(path, b)
        assert_records(res, reference(path, b))
        head, _ = res.to_reply()
        assert head["groups_off"] == [1, 4] and len(head["groups"]) == 6
        if boxes == "gene_groups":
            assert {x["count"] for x in res.boxes} == {4}
        else:
            assert [x["group"] for x in res.boxes[:4]] == [0, 2, 3, 5] and len(res.boxes) == 4 * 4
    if stat != "count":
        assert not np.array_equal(full.stats[:, AT["mean"]], res.stats[:, AT["mean"]][:full.stats.shape[0]],
                                  equal_nan=True)


@pytest.mark.parametrize("boxes", gbg.ARRANGEMENTS)
def test_no_group_on_or_only_empty_rows_replies_without_crashing(client, layout, boxes):
    path = str(layout / "data" / "csc.zarr")
    feats, rows = features_and_rows()
    keys = [g["key"] for g in run(path, body(feats, rows)).grouping.groups]
    for b in (body(feats, rows, boxes=boxes, groups_off=keys, scaling="group"),
              body(feats, [{"section": 0, "kind": "empty"}, {"section": 1, "kind": "empty"}], boxes=boxes)):
        res = run(path, b)
        head, blocks = res.to_reply()
        n = len(res.boxes)
        assert [a.shape[0] for _, a in blocks] == [n] * 3
        assert (res.stats[:, AT["n"]] == 0).all() and np.isnan(res.stats[:, AT["median"]]).all()
        resp = post(client, layout, b)
        assert resp.status_code == 200, resp.get_data(as_text=True)
        frames, got = parse(resp.get_data())
        assert frames[-1]["boxes"] == res.boxes and got["box_stats"].shape == (n, 14)
    assert len(run(path, body(feats, rows, boxes="group_genes", groups_off=keys)).boxes) == 0


def test_the_statistic_takes_the_plans_clip_and_threshold_as_given(layout):
    path = str(layout / "data" / "csc.zarr")
    feats = [gene("g0", 0, detect_above=0.5), gene("g1", 1, detect_above=0.5, transform="zscore", clip=2)]
    rows = [{"section": 0, "kind": "gene", "feature": "g0"}, {"section": 0, "kind": "gene", "feature": "g1"}]
    b = body(feats, rows, stat="fraction_of_cells")
    b["statistic"].update(detect_above=0.5, clip=2)
    assert_records(run(path, b), reference(path, b))
