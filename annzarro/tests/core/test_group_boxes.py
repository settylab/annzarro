"""Box summaries over the cells shown (annzarro/core/group_boxes.py, Cell-Gene "Gene, over cells", slice A5).

Every record is checked against a NumPy reference on the dense column of the cells shown (a sparse gene's unstored
cells written out as zeros): the quantiles with ``numpy.quantile`` bit for bit, the whisker ends and the counts beyond
them as ``matplotlib.cbook.boxplot_stats`` makes them (written out in NumPy here), the histogram with
``numpy.histogram``, the extremes by sorting, and the mean and SD with ``numpy.mean`` and ``numpy.std`` within
1e-12. In every layout (CSC, CSR, dense) and backend (zarr, h5ad), every cell and a subset; the layouts give the same
reply (the mean and SD within 1e-12, every other number bit for bit). By hand: signed sparse genes with implicit
zeros, an all-zero gene, non-finite values, a z-scored gene, a score, a missing gene, the extremes' padding, the
request's refusals, cancel and pause. The moments of the grouping shape, whose reads are the same driver's
(``group_features.drive``), are held by test_group_features.py and the route's tests.
"""
import itertools
import json
import os

import numpy as np
import pytest

from annzarro.core import cell_groups as cg
from annzarro.core import gene_score as gsc
from annzarro.core import get_reader
from annzarro.core import group_boxes as gb
from annzarro.core import group_features as gf
from annzarro.tests.core import grouping_store as gs

LAYOUT_BACKEND = list(itertools.product(gs.LAYOUTS, gs.BACKENDS))
SUBSETS = {"all": None, "third": np.asarray(gs.SHOWN_THIRD, dtype=np.int64)}
RTOL = 1e-12
AT = {name: i for i, name in enumerate(gb.STATS)}
#: the stats that are exact (everything but the mean and the SD)
EXACT = [i for i, name in enumerate(gb.STATS) if name not in ("mean", "sd")]


def _signed(data):
    """X (z-scores) with 40% of its entries set to zero: a signed layer a sparse store holds without its zeros."""
    rng = np.random.default_rng(7)
    x = np.where(rng.random(data.x.shape) < 0.4, 0, data.x).astype(np.float32)
    return gs.GroupingData(data.obs, x, data.logged, data.counts, data.obsm, data.obsp)


def _with_non_finite(data):
    x, logged = data.x.copy(), data.logged.copy()
    rng = np.random.default_rng(4)
    for arr in (x, logged):
        idx = rng.choice(arr.size, 600, replace=False)
        arr.flat[idx[:300]] = np.nan
        arr.flat[idx[300:450]] = np.inf
        arr.flat[idx[450:]] = -np.inf
    x[:, 7] = np.nan                                               # a gene with no finite value at all
    return gs.GroupingData(data.obs, x, logged, data.counts, data.obsm, data.obsp)


@pytest.fixture(scope="module")
def data():
    return _signed(gs.make_data())


@pytest.fixture(scope="module")
def stores(tmp_path_factory, data):
    base = tmp_path_factory.mktemp("gb")
    return {(lay, be): gs.make_store(base / f"{lay}_{be}.{'zarr' if be == 'zarr' else 'h5ad'}", lay, be, data=data)
            for lay, be in LAYOUT_BACKEND}


# --------------------------------------------------------------------------------------------------------------
# The reference
# --------------------------------------------------------------------------------------------------------------


def ref_box(column, bins=gb.BINS_DEFAULT, extremes=gb.EXTREMES_DEFAULT, whisker=gb.WHISKER_DEFAULT):
    """(stats, hist, extremes) of a dense column, in NumPy: the record group_boxes must give."""
    col = np.asarray(column, dtype=np.float64)
    fin = np.isfinite(col)
    x = col[fin]
    stats = np.full(len(gb.STATS), np.nan)
    stats[AT["n"]], stats[AT["n_no_value"]] = x.size, col.size - x.size
    stats[AT["n_zero"]] = np.count_nonzero(x == 0)
    stats[AT["n_below"]] = stats[AT["n_above"]] = 0
    hist = np.zeros(bins)
    ext = np.full((2, extremes), np.nan)
    if not x.size:
        return stats, hist, ext
    q1, med, q3 = np.quantile(x, [0.25, 0.5, 0.75])
    iqr = q3 - q1
    lo, hi = q1 - whisker * iqr, q3 + whisker * iqr                # matplotlib.cbook.boxplot_stats
    inside_hi = x[x <= hi]
    upper = q3 if inside_hi.size == 0 or inside_hi.max() < q3 else inside_hi.max()
    inside_lo = x[x >= lo]
    lower = q1 if inside_lo.size == 0 or inside_lo.min() > q1 else inside_lo.min()
    stats[AT["min"]], stats[AT["max"]] = x.min(), x.max()
    stats[AT["q1"]], stats[AT["median"]], stats[AT["q3"]] = q1, med, q3
    stats[AT["lower"]], stats[AT["upper"]] = lower, upper
    stats[AT["mean"]], stats[AT["sd"]] = np.mean(x), np.std(x)
    stats[AT["n_below"]], stats[AT["n_above"]] = np.count_nonzero(x < lower), np.count_nonzero(x > upper)
    hist = np.histogram(x, bins=bins, range=(x.min(), x.max()))[0].astype(np.float64)
    s = np.sort(x)
    if extremes:
        low, high = s[:extremes], s[::-1][:extremes]
        ext[0, :low.size], ext[1, :high.size] = low, high
    return stats, hist, ext


def assert_box(stats, hist, ext, want):
    ws, wh, we = want
    assert np.array_equal(stats[EXACT], ws[EXACT], equal_nan=True), (stats, ws)
    for name in ("mean", "sd"):
        np.testing.assert_allclose(stats[AT[name]], ws[AT[name]], rtol=RTOL, atol=1e-14, equal_nan=True)
    assert np.array_equal(hist, wh), (hist, wh)
    assert np.array_equal(ext, we, equal_nan=True), (ext, we)


# --------------------------------------------------------------------------------------------------------------
# Running
# --------------------------------------------------------------------------------------------------------------


def body(features, **kw):
    return {"shape": "boxes", "over": "cells", "features": list(features), **kw}


def run(path, features, rows=None, should_stop=None, pause=None, on_entries=None, **kw):
    p = gb.plan(get_reader(path), path, gb.parse_request(body(features, **kw)))
    events = list(gb.compute(p, rows, should_stop=should_stop, pause=pause, on_entries=on_entries))
    kinds = [e for e, _ in events]
    assert kinds[-1] == "result" and set(kinds[:-1]) <= {"progress"}
    assert all(payload["stage"] == "features" for e, payload in events[:-1])
    return events[-1][1]


def gene(fid, name, layer="X", **kw):
    return {"id": fid, "kind": "gene", "name": name, "layer": layer, **kw}


def column(data, layer, name, rows=None):
    col = data.layer(layer)[:, data.var_names.index(name)].astype(np.float64)
    return col if rows is None else col[rows]


# genes chosen for what their columns hold: signed with implicit zeros, all zero, mostly zero, dense positive
GENES = [("X", gs.gene(1)), ("X", gs.gene(2)), ("X", gs.gene(3)), ("logged", gs.gene(5)), ("counts", gs.gene(0)),
         ("counts", gs.gene(3))]


@pytest.mark.parametrize("layout,backend", LAYOUT_BACKEND)
@pytest.mark.parametrize("subset", list(SUBSETS))
def test_every_number_is_numpys_on_the_dense_column(stores, data, layout, backend, subset):
    rows = SUBSETS[subset]
    feats = [gene(f"f{i}", name, layer) for i, (layer, name) in enumerate(GENES)]
    res = run(stores[layout, backend], feats, rows=rows)
    assert res.n_shown == (gs.N_OBS if rows is None else rows.size)
    assert [f["status"] for f in res.features] == ["ok"] * len(GENES)
    for i, (layer, name) in enumerate(GENES):
        assert_box(res.stats[i], res.hist[i], res.extreme_values[i], ref_box(column(data, layer, name, rows)))


@pytest.mark.parametrize("subset", list(SUBSETS))
def test_the_layouts_and_backends_give_the_same_reply(stores, subset):
    rows = SUBSETS[subset]
    feats = [gene(f"f{i}", name, layer) for i, (layer, name) in enumerate(GENES)]
    first = None
    for key in LAYOUT_BACKEND:
        res = run(stores[key], feats, rows=rows)
        if first is None:
            first = res
            continue
        assert np.array_equal(res.stats[:, EXACT], first.stats[:, EXACT], equal_nan=True), key
        np.testing.assert_allclose(res.stats, first.stats, rtol=RTOL, atol=1e-14, equal_nan=True)
        assert np.array_equal(res.hist, first.hist), key
        assert np.array_equal(res.extreme_values, first.extreme_values, equal_nan=True), key


def test_a_signed_sparse_gene_places_its_unstored_zeros_by_rank(stores, data):
    col = column(data, "X", gs.gene(1))
    assert (col < 0).any() and (col > 0).any() and (col == 0).sum() > 100   # the case the select must handle
    res = run(stores["csc", "zarr"], [gene("a", gs.gene(1))])
    want = ref_box(col)
    assert_box(res.stats[0], res.hist[0], res.extreme_values[0], want)
    assert res.stats[0, AT["n_zero"]] == (col == 0).sum()


def test_an_all_zero_gene_is_a_box_of_zeros(stores):
    res = run(stores["csr", "zarr"], [gene("z", gs.gene(3), "counts")])
    s = res.stats[0]
    assert s[AT["n"]] == gs.N_OBS and s[AT["n_zero"]] == gs.N_OBS
    for name in ("min", "lower", "q1", "median", "q3", "upper", "max", "mean", "sd", "n_below", "n_above"):
        assert s[AT[name]] == 0, name
    assert res.hist[0].sum() == gs.N_OBS


@pytest.mark.parametrize("layout,backend", LAYOUT_BACKEND)
def test_non_finite_values_are_left_out_and_counted(tmp_path, data, layout, backend):
    nf = _with_non_finite(data)
    path = gs.make_store(tmp_path / f"nf.{'zarr' if backend == 'zarr' else 'h5ad'}", layout, backend, data=nf)
    rows = np.arange(0, gs.N_OBS, 2)
    feats = [gene("a", gs.gene(1)), gene("b", gs.gene(2), "logged"), gene("c", gs.gene(7))]
    res = run(path, feats, rows=rows)
    for i, f in enumerate(feats):
        col = column(nf, f["layer"], f["name"], rows)
        assert_box(res.stats[i], res.hist[i], res.extreme_values[i], ref_box(col))
    s = res.stats[2]                                               # no finite value: n 0, every cell without one
    assert s[AT["n"]] == 0 and s[AT["n_no_value"]] == rows.size and np.isnan(s[AT["median"]])


def _zscored(col_all, clip):
    """The z-score group_features takes: mean and SD over every cell of the dataset, clipped, non-finite kept."""
    fin = np.isfinite(col_all)
    ref = gsc.gene_reference(col_all, col_all.size)
    out = col_all.copy()
    z = (col_all[fin] - ref.mean) / ref.sd
    out[fin] = z if clip is None else np.clip(z, -clip, clip)
    return out


@pytest.mark.parametrize("layout", gs.LAYOUTS)
@pytest.mark.parametrize("clip", [None, 1.0])
def test_a_z_scored_gene_is_the_summary_of_its_z_scored_column(stores, data, layout, clip):
    rows = SUBSETS["third"]
    f = gene("z", gs.gene(5), "logged", transform="zscore", clip=clip)
    res = run(stores[layout, "zarr"], [f], rows=rows)
    want = ref_box(_zscored(column(data, "logged", gs.gene(5)), clip)[rows])
    s = res.stats[0]
    # the reference's mean and SD may differ from the store's in the last bit (summation order): within 1e-12
    np.testing.assert_allclose(s, want[0], rtol=1e-12, atol=1e-12, equal_nan=True)
    assert np.array_equal(s[[AT["n"], AT["n_no_value"]]], want[0][[AT["n"], AT["n_no_value"]]])
    assert abs(res.hist[0] - want[1]).sum() <= 2                  # a value on a bin edge may move by its last bit
    np.testing.assert_allclose(res.extreme_values[0], want[2], rtol=1e-12, atol=1e-12, equal_nan=True)
    if clip is not None:
        assert s[AT["max"]] <= clip and s[AT["min"]] >= -clip


def test_a_z_scored_gene_with_no_spread_is_constant(stores):
    res = run(stores["csc", "zarr"], [gene("c", gs.gene(3), "counts", transform="zscore"), gene("ok", gs.gene(1))])
    assert [f["status"] for f in res.features] == ["constant", "ok"]
    assert res.stats[0, AT["n"]] == 0 and res.stats[0, AT["n_no_value"]] == gs.N_OBS
    assert np.isnan(res.stats[0, AT["median"]])


SIG = {"genes": gs.GENE_SETS["b_markers"], "method": "mean", "input": "logged"}


@pytest.mark.parametrize("subset", list(SUBSETS))
def test_a_score_feature_is_the_summary_of_the_score_engines_values(stores, subset):
    rows = SUBSETS[subset]
    path = stores["csc", "zarr"]
    p = gsc.plan(get_reader(path), path, gsc.parse_recipe(SIG))
    values = [r for e, r in gsc.compute(p, rows) if e == "result"][0].values.astype(np.float64)
    res = run(path, [{"id": "s", "kind": "score", "recipe": SIG}, gene("g", gs.GENE_SETS["b_markers"][0], "logged")],
              rows=rows)
    assert [f["status"] for f in res.features] == ["ok", "ok"]
    assert_box(res.stats[0], res.hist[0], res.extreme_values[0], ref_box(values))


def test_a_missing_gene_says_so_and_has_no_value(stores):
    res = run(stores["csc", "zarr"], [gene("m", "NOGENE"), gene("a", gs.gene(1))])
    assert res.features[0] == {"id": "m", "status": "missing"}
    assert res.stats[0, AT["n"]] == 0 and res.stats[0, AT["n_no_value"]] == gs.N_OBS
    assert np.isnan(res.stats[0, AT["q1"]]) and (res.hist[0] == 0).all() and np.isnan(res.extreme_values[0]).all()


def test_two_features_of_one_gene_share_its_read_and_its_box(stores, monkeypatch):
    reads = []
    real = gsc.pipeline

    def counting(tasks, *a, **kw):
        tasks = list(tasks)
        reads.extend(c for t in tasks for c in t.cols)
        return real(tasks, *a, **kw)
    monkeypatch.setattr(gsc, "pipeline", counting)
    res = run(stores["csc", "zarr"], [gene("a", gs.gene(1)), gene("b", gs.gene(1), detect_above=2)])
    assert reads.count(1) == 1                                     # gene(1) is column 1
    assert np.array_equal(res.stats[0], res.stats[1], equal_nan=True)


def test_the_extremes_are_sorted_and_padded_with_nan(stores, data):
    rows = np.arange(0, 9, dtype=np.int64)                          # 9 cells, 20 extremes asked
    res = run(stores["dense", "zarr"], [gene("a", gs.gene(5), "logged")], rows=rows, extremes=20, bins=16)
    low, high = res.extreme_values[0]
    col = np.sort(column(data, "logged", gs.gene(5), rows))
    assert np.array_equal(low[:9], col) and np.isnan(low[9:]).all()
    assert np.array_equal(high[:9], col[::-1]) and np.isnan(high[9:]).all()
    assert res.hist.shape == (1, 16)


@pytest.mark.parametrize("whisker", [0.5, 3.0])
def test_the_whisker_length_is_the_requests(stores, data, whisker):
    res = run(stores["csc", "h5ad"], [gene("a", gs.gene(1))], whisker=whisker)
    assert_box(res.stats[0], res.hist[0], res.extreme_values[0], ref_box(column(data, "X", gs.gene(1)),
                                                                        whisker=whisker))


def test_no_extremes_asked_gives_an_empty_block(stores):
    res = run(stores["csc", "zarr"], [gene("a", gs.gene(1))], extremes=0)
    head, blocks = res.to_reply()
    assert dict(blocks)["box_extremes"].shape == (1, 2, 0)
    assert head["blocks"][2] == {"name": "box_extremes", "dtype": "float64", "shape": [1, 2, 0]}


def test_the_reply(stores):
    res = run(stores["csc", "zarr"], [gene("a", gs.gene(1)), gene("m", "NOGENE")])
    head, blocks = res.to_reply()
    assert head == {"type": "result", "version": 1, "shape": "boxes", "n_shown": gs.N_OBS,
                    "features": [{"id": "a", "status": "ok"}, {"id": "m", "status": "missing"}],
                    "stats": list(gb.STATS), "bins": 256, "extremes": 20,
                    "blocks": [{"name": "box_stats", "dtype": "float64", "shape": [2, 14]},
                               {"name": "box_hist", "dtype": "float64", "shape": [2, 256]},
                               {"name": "box_extremes", "dtype": "float64", "shape": [2, 2, 20]}]}
    assert [name for name, _ in blocks] == ["box_stats", "box_hist", "box_extremes"]


# --------------------------------------------------------------------------------------------------------------
# summarize, by hand
# --------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("values,implicit,count", [
    ([5.0], 0.0, 0), ([1.0, 2.0], 0.0, 0), ([3.0, 3.0, 3.0], 0.0, 0), ([-2.0, -1.0, 4.0], 0.0, 5),
    ([-2.0, 7.0], 0.5, 3), ([], 0.0, 4), ([1.0, 1e6, -1e6, 2.0, 2.0], 0.0, 1), ([np.nan, 1.0, -np.inf], 0.0, 2)])
def test_summarize_with_implicit_cells_equals_the_written_out_column(values, implicit, count):
    v = np.asarray(values, dtype=np.float64)
    box = gb.summarize([v], implicit, count, bins=16, extremes=4)
    assert_box(box.stats, box.hist, box.extremes, ref_box(np.concatenate([v, np.full(count, implicit)]), 16, 4))


def test_summarize_over_many_segments(monkeypatch):
    monkeypatch.setattr(gsc, "SEGMENT_ENTRIES", 7)
    rng = np.random.default_rng(3)
    v = np.round(rng.normal(0, 2, 500), 1)                         # ties
    pieces = [v[:123], v[123:]]
    box = gb.summarize(pieces, 0.0, 77, bins=32, extremes=10)
    assert_box(box.stats, box.hist, box.extremes, ref_box(np.concatenate([v, np.zeros(77)]), 32, 10))


def test_an_empty_box_is_nan_but_its_counts():
    box = gb.summarize([np.array([np.nan, np.inf])], 0.0, 0, bins=16, extremes=3)
    assert box.stats[AT["n"]] == 0 and box.stats[AT["n_no_value"]] == 2 and box.stats[AT["n_zero"]] == 0
    assert np.isnan(box.stats[[AT[k] for k in ("min", "q1", "median", "mean", "sd", "lower", "upper")]]).all()
    assert box.stats[AT["n_below"]] == 0 and box.stats[AT["n_above"]] == 0


# --------------------------------------------------------------------------------------------------------------
# The request
# --------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("extra,reason", [
    ({"bins": 8}, "bad_request"), ({"bins": 2000}, "bad_request"), ({"bins": 16.5}, "bad_request"),
    ({"bins": True}, "bad_request"), ({"extremes": -1}, "bad_request"), ({"extremes": 101}, "bad_request"),
    ({"whisker": 0}, "bad_request"), ({"whisker": -1.5}, "bad_request"), ({"whisker": "1.5"}, "bad_request"),
    ({"whisker": float("inf")}, "bad_request"), ({"over": "groups"}, "bad_request"),
    ({"partitionings": []}, "unknown_field"), ({"measures": []}, "unknown_field")])
def test_out_of_range_and_unknown_fields_are_refused(extra, reason):
    with pytest.raises(cg.GroupError) as err:
        gb.parse_request(body([gene("a", gs.gene(1))], **extra))
    assert err.value.status == 400 and err.value.reason == reason


def test_a_request_without_features_or_of_another_shape_is_refused():
    with pytest.raises(cg.GroupError) as err:
        gb.parse_request(body([]))
    assert err.value.reason == "bad_feature"
    with pytest.raises(cg.GroupError) as err:
        gb.parse_request({**body([gene("a", gs.gene(1))]), "shape": "grouping"})
    assert err.value.reason == "bad_shape"


def test_the_limits_of_bins_extremes_and_whisker_are_taken():
    r = gb.parse_request(body([gene("a", gs.gene(1))], bins=16, extremes=100, whisker=1e-3))
    assert (r.bins, r.extremes, r.whisker) == (16, 100, 1e-3)
    r = gb.parse_request(body([gene("a", gs.gene(1))], bins=1024, extremes=0))
    assert (r.bins, r.extremes, r.whisker, r.over) == (1024, 0, 1.5, "cells")


# --------------------------------------------------------------------------------------------------------------
# The plan, cancel and pause
# --------------------------------------------------------------------------------------------------------------


def test_the_estimate_adds_the_box_passes_to_the_reads(stores):
    path = stores["csc", "zarr"]
    feats = [gene("a", gs.gene(1)), gene("b", gs.gene(2), "logged")]
    p = gb.plan(get_reader(path), path, gb.parse_request(body(feats)))
    work = gf.plan_work(get_reader(path), path, gf.parse_features(feats), ())
    est = p.estimate()
    assert est["entries"] == work.entries and est["box_values"] > 0
    assert est["seconds"] == pytest.approx(gsc.BASE_SECONDS + work.seconds + p.box_values / gb.PASS_RATE, abs=0.01)
    assert est["lane"] == "light" and est["tier"] == "auto"
    assert gb.plan(get_reader(stores["csr", "zarr"]), stores["csr", "zarr"],
                   gb.parse_request(body(feats))).lane == "heavy"          # a CSR read decodes the whole matrix


class Pause:
    def __init__(self, every):
        self.every, self.asked, self.waits = every, 0, 0

    def wanted(self):
        self.asked += 1
        return self.asked % self.every == 0

    def wait(self):
        self.waits += 1


@pytest.mark.parametrize("layout", gs.LAYOUTS)
def test_pause_between_genes_gives_the_same_reply_and_cancel_stops(stores, monkeypatch, layout):
    monkeypatch.setattr(gsc, "MAX_GROUP_ENTRIES", 1)                 # one gene per read: many batches
    monkeypatch.setattr(gsc, "MAX_BATCH_GENES", 2)
    path = stores[layout, "zarr"]
    feats = [gene(f"f{i}", gs.gene(i)) for i in range(8)] + [{"id": "s", "kind": "score", "recipe": SIG}]
    plain = run(path, feats)
    pause = Pause(2)
    paused = run(path, feats, pause=pause)
    assert pause.waits > 0
    assert np.array_equal(plain.stats, paused.stats, equal_nan=True)
    asked = []

    def stop():
        asked.append(1)
        return len(asked) > 3
    with pytest.raises(gsc.ScoreCancelled):
        run(path, feats, should_stop=stop)


def test_on_entries_adds_up_to_the_entries_read(stores):
    told = []
    path = stores["csc", "zarr"]
    run(path, [gene("a", gs.gene(1)), gene("b", gs.gene(4), "counts")], on_entries=told.append)
    p = gb.plan(get_reader(path), path, gb.parse_request(body([gene("a", gs.gene(1)), gene("b", gs.gene(4), "counts")])))
    assert sum(told) == p.entries


# --------------------------------------------------------------------------------------------------------------
# The client's oracle (A1): the server's record and the browser's are one record
# --------------------------------------------------------------------------------------------------------------

ORACLE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "oracle",
                           "box_summary.json")
ORACLE = json.load(open(ORACLE_PATH, encoding="utf-8"))


def _num(v):
    return np.nan if v is None else float(v)


@pytest.mark.parametrize("case", ORACLE["cases"], ids=[c["name"] for c in ORACLE["cases"]])
@pytest.mark.parametrize("zeros", ["written", "implicit"])
def test_the_record_is_the_client_oracles(case, zeros):
    """box_summary.json (numpy and matplotlib, made by export_box_summary_json.py) holds the Tukey record the browser's
    utils/box-summary.js matches to 1e-12; the server's equals it, also with the zeros as a sparse gene's unstored
    cells (placed by rank, never written out)."""
    values = np.array([_num(v) for v in case["values"]], dtype=np.float64)
    if zeros == "implicit":
        box = gb.summarize([values[values != 0]], 0.0, int(np.count_nonzero(values == 0)), bins=ORACLE["bins"],
                           extremes=ORACLE["extremes"], whisker=1.5)
    else:
        box = gb.summarize([values], bins=ORACLE["bins"], extremes=ORACLE["extremes"], whisker=1.5)
    want = np.array([_num(case["tukey"][name]) for name in gb.STATS])
    np.testing.assert_allclose(box.stats, want, rtol=1e-12, atol=0, equal_nan=True)
    assert np.array_equal(box.hist, np.array(case["hist"], dtype=np.float64))
    np.testing.assert_allclose(box.extremes[0], [_num(v) for v in case["low"]], rtol=0, atol=0, equal_nan=True)
    np.testing.assert_allclose(box.extremes[1], [_num(v) for v in case["high"]], rtol=0, atol=0, equal_nan=True)
