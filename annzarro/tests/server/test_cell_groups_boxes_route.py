"""POST /api/v1/data/cell_groups with ``shape: "boxes"`` (Cell-Gene "Gene, over cells", slice A5).

The arithmetic is the engine's (tests/core/test_group_boxes.py); these tests cover what the route adds: the stream
and its blocks equal the engine's records, a subset, ``estimate_only``, the cost tiers (409, 413, Try anyway),
refusals of the body before anything is read, and that the other shapes do not take the boxes' fields.
"""
import json

import numpy as np
import pytest

from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.core import group_boxes as gb
from annzarro.tests.core import grouping_store as gstore
from annzarro.tests.server.test_cell_groups_route import (  # noqa: F401  (fixtures)
    app, client, ds, fresh, layout, parse, post)

GENE = {"id": "a", "kind": "gene", "name": gstore.gene(1), "layer": "logged"}
SIG = {"genes": gstore.GENE_SETS["b_markers"], "method": "mean", "input": "logged"}


def boxes(features=(GENE,), **kw):
    return {"shape": "boxes", "over": "cells", "features": list(features), **kw}


def engine(path, body, rows=None):
    p = gb.plan(get_reader(path), path, gb.parse_request(body))
    return [r for e, r in gb.compute(p, rows) if e == "result"][0]


def test_the_stream_carries_the_engines_records(client, layout):
    body = boxes([GENE, {"id": "s", "kind": "score", "recipe": SIG}, {"id": "m", "kind": "gene", "name": "NOGENE"}])
    resp = post(client, layout, body)
    assert resp.status_code == 200 and resp.mimetype == "application/x-annzarro-groups-stream"
    frames, blocks = parse(resp.get_data())
    assert frames[0]["type"] == "start" and "codes" not in frames[0]
    assert {f["stage"] for f in frames if f["type"] == "progress"} == {"features"}
    head = frames[-1]
    assert head["type"] == "result" and head["shape"] == "boxes" and head["n_shown"] == gstore.N_OBS
    assert head["stats"] == list(gb.STATS) and head["bins"] == 256 and head["extremes"] == 20
    assert [f["status"] for f in head["features"]] == ["ok", "ok", "missing"]
    want = engine(ds(layout), body)
    assert np.array_equal(blocks["box_stats"], want.stats, equal_nan=True)
    assert np.array_equal(blocks["box_hist"], want.hist)
    assert np.array_equal(blocks["box_extremes"], want.extreme_values, equal_nan=True)


def test_a_subset_is_the_cells_shown(client, layout, app):
    body = boxes(subset={"n": 300, "seed": 2})
    frames, blocks = parse(post(client, layout, body).get_data())
    assert frames[-1]["n_shown"] == 300
    assert blocks["box_stats"][0, 0] + blocks["box_stats"][0, 1] == 300
    full = parse(post(client, layout, boxes()).get_data())[1]
    assert not np.array_equal(blocks["box_stats"], full["box_stats"], equal_nan=True)


def test_estimate_only_answers_the_estimate_and_what_is_missing(client, layout):
    resp = post(client, layout, boxes([GENE, {"id": "m", "kind": "gene", "name": "NOGENE"}], estimate_only=True))
    assert resp.status_code == 200
    out = resp.get_json()
    assert out["missing"] == {"genes": ["NOGENE"]}
    est = out["estimate"]
    assert est["tier"] == "auto" and est["lane"] == "light" and est["box_values"] > 0 and "box_seconds" in est


def test_a_request_between_the_limits_asks_first_and_runs_when_confirmed(client, layout, monkeypatch):
    entries = post(client, layout, boxes(estimate_only=True)).get_json()["estimate"]["entries"]
    monkeypatch.setitem(gsc.RATES, "csc", entries / 120.0)
    resp = post(client, layout, boxes())
    assert resp.status_code == 409 and resp.get_json()["reason"] == "confirmation_required"
    resp = post(client, layout, boxes(confirm=True))
    assert resp.status_code == 200 and parse(resp.get_data())[0][-1]["type"] == "result"


def test_a_request_above_the_refusal_is_413_and_try_anyway_runs_it(client, layout, monkeypatch):
    entries = post(client, layout, boxes(estimate_only=True)).get_json()["estimate"]["entries"]
    monkeypatch.setitem(gsc.RATES, "csc", entries / 3000.0)
    for extra in ({}, {"confirm": True}):
        resp = post(client, layout, boxes(**extra))
        assert resp.status_code == 413 and resp.get_json()["reason"] == "groups_too_expensive"
    resp = post(client, layout, boxes(force=True))
    assert resp.status_code == 200
    frames, blocks = parse(resp.get_data())
    assert frames[0]["forced"] is True and frames[-1]["type"] == "result" and blocks["box_stats"].shape == (1, 14)


@pytest.mark.parametrize("extra,status,reason", [
    ({"bins": 8}, 400, "bad_request"), ({"extremes": 500}, 400, "bad_request"), ({"whisker": 0}, 400, "bad_request"),
    ({"over": "groups"}, 400, "bad_request"), ({"partitionings": []}, 400, "unknown_field"),
    ({"want": {}}, 400, "unknown_field")])
def test_a_bad_body_is_refused_before_anything_is_read(client, layout, extra, status, reason):
    resp = post(client, layout, boxes(**extra))
    assert resp.status_code == status and resp.get_json()["reason"] == reason


def test_a_field_no_shape_takes_is_refused_by_the_body_reader(client, layout):
    resp = post(client, layout, boxes(whiskers=1.5))
    assert resp.status_code == 400


def test_the_grouping_and_grid_shapes_do_not_take_the_boxes_fields(client, layout):
    body = {"shape": "grouping", "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}], "whisker": 1.5}
    resp = post(client, layout, body)
    assert resp.status_code == 400 and resp.get_json()["reason"] == "unknown_field"


def test_an_unknown_gene_layer_or_store_answers_plainly(client, layout):
    resp = post(client, layout, boxes([{"id": "a", "kind": "gene", "name": gstore.gene(1), "layer": "nolayer"}]))
    assert resp.status_code in (400, 404)
    resp = client.post("/api/v1/data/cell_groups", query_string={"dataset_path": ds(layout, "none.zarr")},
                       data=json.dumps(boxes()), content_type="application/json")
    assert resp.status_code == 404


def test_no_extremes_asked_streams_an_empty_block(client, layout):
    frames, blocks = parse(post(client, layout, boxes(extremes=0)).get_data())
    assert frames[-1]["type"] == "result" and blocks["box_extremes"].shape == (1, 2, 0)
    assert blocks["box_stats"].shape == (1, 14)
