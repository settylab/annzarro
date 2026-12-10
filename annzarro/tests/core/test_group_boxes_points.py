"""The sampled cells of a boxes request over cells (``points``; core/group_boxes_points.py, Cell-Gene Swarm).

The sample is seeded and repeatable, the same cells for every gene, whole when the group is small, in the cells shown;
each value is the matrix's at that cell (a sparse gene's unstored cell a zero, a non-finite value NaN, a z-score the
records' z-score, a score the score engine's); the records beside it are the ones of a request with no ``points``;
a request with none gives today's reply exactly; the refusals.
"""
import itertools

import numpy as np
import pytest

from annzarro.core import cell_groups as cg
from annzarro.core import cost_limits
from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.core import group_boxes as gb
from annzarro.tests.core import grouping_store as gs
from annzarro.tests.core.test_group_boxes import (GENES, SIG, SUBSETS, _signed, _with_non_finite, _zscored, body,
                                                   column, gene, run)

LAYOUT_BACKEND = [("csc", "zarr"), ("csr", "zarr"), ("dense", "h5ad")]


@pytest.fixture(scope="module")
def data():
    return _with_non_finite(_signed(gs.make_data()))


@pytest.fixture(scope="module")
def stores(tmp_path_factory, data):
    base = tmp_path_factory.mktemp("gbp")
    return {(lay, be): gs.make_store(base / f"{lay}_{be}.{'zarr' if be == 'zarr' else 'h5ad'}", lay, be, data=data)
            for lay, be in LAYOUT_BACKEND}


def feats():
    return [gene(f"f{i}", name, layer) for i, (layer, name) in enumerate(GENES)]


@pytest.mark.parametrize("layout,backend", LAYOUT_BACKEND)
@pytest.mark.parametrize("subset", list(SUBSETS))
def test_every_value_is_the_matrixs_at_its_cell(stores, data, layout, backend, subset):
    rows = SUBSETS[subset]
    res = run(stores[layout, backend], feats(), rows=rows, points={"max": 50, "seed": 3})
    m = 50
    assert res.point_rows.dtype == np.uint32 and res.point_rows.shape == (m,)
    assert res.point_values.dtype == np.float32 and res.point_values.shape == (len(GENES), m)
    assert np.array_equal(res.point_offsets, [0, m]) and res.point_offsets.dtype == np.uint32
    shown = set(range(gs.N_OBS)) if rows is None else set(rows.tolist())
    assert set(res.point_rows.tolist()) <= shown and len(set(res.point_rows.tolist())) == m
    for i, (layer, name) in enumerate(GENES):
        want = column(data, layer, name)[res.point_rows].astype(np.float32)
        assert np.array_equal(res.point_values[i], want, equal_nan=True), name


def test_the_sample_is_seeded_repeatable_and_the_same_for_every_gene(stores):
    path = stores["csc", "zarr"]
    a = run(path, feats(), points={"max": 40, "seed": 1})
    b = run(path, feats(), points={"max": 40, "seed": 1})
    c = run(path, feats(), points={"max": 40, "seed": 2})
    assert np.array_equal(a.point_rows, b.point_rows) and np.array_equal(a.point_values, b.point_values, equal_nan=True)
    assert not np.array_equal(a.point_rows, c.point_rows)
    assert not np.array_equal(a.point_rows, np.sort(a.point_rows)), "in random order, never sorted"
    two = run(path, feats()[:2], points={"max": 40, "seed": 1})        # fewer genes, the same cells
    assert np.array_equal(two.point_rows, a.point_rows)


def test_a_group_smaller_than_max_is_sent_whole(stores):
    rows = np.asarray(gs.SHOWN_THIRD, dtype=np.int64)
    res = run(stores["csr", "zarr"], feats(), rows=rows, points={"max": 5000})
    assert sorted(res.point_rows.tolist()) == rows.tolist()
    assert res.point_offsets.tolist() == [0, rows.size]


def test_a_z_scored_gene_and_a_score_and_a_missing_gene(stores, data):
    path = stores["csc", "zarr"]
    feat = [gene("z", gs.gene(5), "logged", transform="zscore", clip=3.0), {"id": "s", "kind": "score", "recipe": SIG},
            gene("m", "NOGENE"), gene("k", gs.gene(7), "X", transform="zscore")]
    rows = SUBSETS["third"]
    res = run(path, feat, rows=rows, points={"max": 30})
    p = gsc.plan(get_reader(path), path, gsc.parse_recipe(SIG))
    score = [r for e, r in gsc.compute(p, rows) if e == "result"][0].values
    at = np.searchsorted(rows, res.point_rows)                       # a score is one value per cell shown
    z = _zscored(column(data, "logged", gs.gene(5)), 3.0)[res.point_rows]
    np.testing.assert_allclose(res.point_values[0], z, rtol=1e-6, atol=1e-6, equal_nan=True)
    np.testing.assert_allclose(res.point_values[1], score[at], rtol=1e-6, atol=1e-6, equal_nan=True)
    assert np.isnan(res.point_values[2]).all()                       # missing: no value
    assert np.isnan(res.point_values[3]).all()                       # all of it NaN: a gene with no finite value


def test_the_records_are_those_of_a_request_with_no_points(stores):
    path = stores["csc", "zarr"]
    plain = run(path, feats())
    with_points = run(path, feats(), points={"max": 25})
    assert np.array_equal(plain.stats, with_points.stats, equal_nan=True)
    assert np.array_equal(plain.hist, with_points.hist) and np.array_equal(plain.extreme_values,
                                                                           with_points.extreme_values, equal_nan=True)


def test_a_request_with_no_points_gives_todays_reply_exactly(stores):
    head, blocks = run(stores["csc", "zarr"], feats()).to_reply()
    assert "points" not in head
    assert [name for name, _ in blocks] == ["box_stats", "box_hist", "box_extremes"]
    assert [b["name"] for b in head["blocks"]] == ["box_stats", "box_hist", "box_extremes"]


def test_the_reply_names_the_points_blocks(stores):
    head, blocks = run(stores["csc", "zarr"], feats(), points={"max": 25, "seed": 0}).to_reply()
    assert head["points"] == {"drawn": 25, "n_shown": gs.N_OBS}
    assert [name for name, _ in blocks][3:] == ["point_offsets", "point_rows", "point_values"]
    assert head["blocks"][3:] == [{"name": "point_offsets", "dtype": "uint32", "shape": [2]},
                                  {"name": "point_rows", "dtype": "uint32", "shape": [25]},
                                  {"name": "point_values", "dtype": "float32", "shape": [len(GENES), 25]}]


@pytest.mark.parametrize("points", [{}, {"max": 0}, {"max": -1}, {"max": 1.5}, {"max": True}, {"max": 5, "seed": -1},
                                    {"max": 5, "seed": "x"}, {"max": 5, "extra": 1}, 5, "all"])
def test_a_bad_points_field_is_refused(points):
    with pytest.raises(cg.GroupError) as err:
        gb.parse_request(body([gene("a", gs.gene(1))], points=points))
    assert err.value.status == 400 and err.value.reason in ("bad_request", "unknown_field")


def test_more_points_than_box_points_is_refused_with_its_numbers():
    two = [gene("a", gs.gene(1)), gene("b", gs.gene(2))]
    with cost_limits.override(box_points=1000):
        gb.parse_request(body(two, points={"max": 500}))
        with pytest.raises(cg.GroupError) as err:
            gb.parse_request(body(two, points={"max": 501}))
    assert err.value.reason == "box_points" and err.value.extra == {"count": 1002, "limit": 1000}


def test_a_budget_is_shared_by_the_boxes_and_counted_against_the_limit(stores):
    path = stores["csc", "zarr"]
    res = run(path, feats(), points={"max": 1000, "seed": 0, "budget": 120})
    assert res.point_rows.size == 120 // len(GENES) * 1 and res.point_offsets.tolist() == [0, 20]
    assert run(path, feats(), points={"max": 10, "budget": 10_000}).point_rows.size == 10
    with cost_limits.override(box_points=1000):
        gb.parse_request(body(feats(), points={"max": 10_000, "budget": 1000}))
        with pytest.raises(cg.GroupError) as err:
            gb.parse_request(body(feats(), points={"max": 10_000, "budget": 2000}))
    assert err.value.reason == "box_points"
