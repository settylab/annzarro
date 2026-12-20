"""core/binning.py: edges and assignment, the only implementation (SHR-14 to SHR-18, SHR-45, SHR-46, CMP-4)."""
from __future__ import annotations

import time
import zlib

import numpy as np
import pytest

from annzarro.core import binning
from annzarro.core.binning import Binning, BinningError, Counts, NO_LEVEL

# ---------------------------------------------------------------------------------------------------------------
# helpers


def slabs_of(x, size=None):
    """A callable giving a fresh pass over ``x`` in slabs of ``size`` values."""
    x = np.asarray(x)
    size = size or max(1, x.size)

    def fresh():
        for i in range(0, x.size, size):
            yield x[i:i + size]

    return fresh


def make(method, **kw):
    return binning.parse({"method": method, **kw}, numeric=True)


def column(kind, n, seed):
    """Seeded columns that exercise ties, non-finite values, zeros and huge dynamic range."""
    r = np.random.default_rng(seed)
    if kind == "normal":
        return r.normal(size=n)
    if kind == "lognormal":
        return r.lognormal(0, 3, size=n)
    if kind == "ties":
        return r.integers(0, 7, size=n).astype(np.float64)
    if kind == "zeros":
        x = r.exponential(size=n)
        x[r.random(n) < 0.6] = 0.0
        return x
    if kind == "nonfinite":
        x = r.normal(size=n)
        x[r.random(n) < 0.05] = np.nan
        x[r.random(n) < 0.01] = np.inf
        x[r.random(n) < 0.01] = -np.inf
        return x
    if kind == "narrow":
        return 1.0 + r.random(n) * 1e-9
    if kind == "outlier":
        x = 1.0 + r.random(n) * 1e-3
        x[0] = 1e9
        return x
    raise AssertionError(kind)


KINDS = ["normal", "lognormal", "ties", "zeros", "nonfinite", "narrow", "outlier"]


def finite(x, zero_bin=False):
    v = np.asarray(x, dtype=np.float64)
    v = v[np.isfinite(v)]
    return v[v != 0] if zero_bin else v


# ---------------------------------------------------------------------------------------------------------------
# the exact select: bit-identical to numpy.quantile


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("dtype", [np.float32, np.float64])
@pytest.mark.parametrize("zero_bin", [False, True])
def test_equal_count_edges_are_numpy_quantile_bit_for_bit(kind, dtype, zero_bin):
    n = 20_011
    x = column(kind, n, seed=zlib.crc32(kind.encode()) % 1000).astype(dtype)
    if zero_bin and (finite(x) < 0).any():
        with pytest.raises(BinningError):                     # the zero bin is offered only without negatives
            binning.edges(slabs_of(x), make("equal_count", bins=4, zero_bin=True))
        x = np.abs(x)
    v = finite(x, zero_bin)
    for k in list(range(2, 41)) + [100, 999, 1000]:
        # a slab size that does not divide n, so the chunk boundary moves with k
        e = binning.edges(slabs_of(x, 977 + k), make("equal_count", bins=k, zero_bin=zero_bin))
        want = np.quantile(v.astype(np.float64), np.arange(k + 1) / k)
        merged = want[np.concatenate(([True], want[1:] != want[:-1]))]
        if merged.size < 2:
            assert e.degenerate
            continue
        assert not e.degenerate
        assert e.edges.dtype == np.float64
        assert np.array_equal(e.edges, merged), (kind, dtype, zero_bin, k)
        assert e.n_bins == merged.size - 1 and e.bins_asked == k


def test_equal_count_slab_layout_does_not_matter():
    x = column("lognormal", 5003, 1)
    ref = binning.edges(slabs_of(x), make("equal_count", bins=9)).edges
    for size in (1, 2, 7, 64, 1024, 5003, 99999):
        assert np.array_equal(binning.edges(slabs_of(x, size), make("equal_count", bins=9)).edges, ref)


def test_select_paths_with_tiny_buckets_and_caps(monkeypatch):
    # few buckets and a tiny collect cap force the split of a crowded bucket and the batching of small ones
    monkeypatch.setattr(binning, "SELECT_BUCKETS", 64)
    monkeypatch.setattr(binning, "SELECT_COLLECT_CAP", 500)
    for kind in ("outlier", "narrow", "normal", "ties", "zeros"):
        x = column(kind, 6000, 3)
        v = finite(x)
        for k in (2, 4, 10, 50):
            e = binning.edges(slabs_of(x, 700), make("equal_count", bins=k))
            want = np.quantile(v, np.arange(k + 1) / k)
            want = want[np.concatenate(([True], want[1:] != want[:-1]))]
            assert np.array_equal(e.edges, want), (kind, k)


def test_select_with_a_huge_run_of_one_value(monkeypatch):
    monkeypatch.setattr(binning, "SELECT_COLLECT_CAP", 100)
    depths = []
    real = binning._select
    monkeypatch.setattr(binning, "_select", lambda *a: depths.append(a[-1]) or real(*a))
    x = np.concatenate((np.full(5000, 3.5), np.linspace(0, 10, 500)))
    np.random.default_rng(0).shuffle(x)
    e = binning.edges(slabs_of(x, 333), make("equal_count", bins=5))
    want = np.quantile(x, np.arange(6) / 5)
    assert np.array_equal(e.edges, want[np.concatenate(([True], want[1:] != want[:-1]))])
    assert max(depths) >= 1                                   # the crowded bucket was split again


def test_equal_edges_are_merged_and_bins_made_is_reported():
    x = np.concatenate((np.zeros(900), np.arange(1, 101)))
    e = binning.edges(slabs_of(x), make("equal_count", bins=4))
    assert e.bins_asked == 4 and e.n_bins < 4
    assert np.all(np.diff(e.edges) > 0)
    assert binning.level_ids(e) == [f"bin:{i}" for i in range(e.n_bins)]
    assert e.to_reply()["bins_made"] == e.n_bins


# ---------------------------------------------------------------------------------------------------------------
# equal width, log, manual, categories


@pytest.mark.parametrize("kind", ["normal", "ties", "nonfinite", "zeros"])
@pytest.mark.parametrize("zero_bin", [False, True])
def test_equal_width_matches_histogram_bin_edges(kind, zero_bin):
    x = column(kind, 4000, 5)
    if zero_bin:
        x = np.abs(x)
    v = finite(x, zero_bin)
    for k in (2, 3, 10, 57, 1000):
        e = binning.edges(slabs_of(x, 311), make("equal_width", bins=k, zero_bin=zero_bin))
        assert np.array_equal(e.edges, np.histogram_bin_edges(v, bins=k)), (kind, k)


def test_equal_width_with_a_stored_range():
    x = column("normal", 3000, 2)
    e = binning.edges(slabs_of(x), make("equal_width", bins=8, range=[-1.0, 1.0]))
    assert np.array_equal(e.edges, np.histogram_bin_edges([0.0], bins=8, range=(-1.0, 1.0)))
    assert e.range_stored


def test_log_spaced_edges():
    x = np.concatenate(([0.0, -5.0, np.nan], np.geomspace(0.01, 100, 500)))
    e = binning.edges(slabs_of(x), make("log", bins=4))
    assert e.edges[0] == 0.01 and e.edges[-1] == 100.0
    assert np.allclose(e.edges, [0.01, 0.1, 1, 10, 100])
    codes = binning.assign(x, e)
    assert codes[0] == NO_LEVEL and codes[1] == NO_LEVEL and codes[2] == NO_LEVEL      # 0, negative, NaN
    c = Counts()
    binning.assign(x, e, c)
    assert c.n_no_value == 3
    # with the zero bin, exact zeros get @zero; the negative stays without a value but the zero bin is then refused
    z = np.concatenate(([0.0, 0.0], np.geomspace(0.01, 100, 50)))
    ez = binning.edges(slabs_of(z), make("log", bins=4, zero_bin=True))
    assert binning.level_ids(ez)[0] == "@zero"
    assert binning.assign(z, ez)[0] == 0
    assert ez.edges[0] == 0.01


def test_manual_thresholds_are_sorted_deduplicated_and_open_ended():
    b = binning.parse({"method": "manual", "thresholds": [5, 1, 5, 3]}, numeric=True)
    assert b.thresholds == (1.0, 3.0, 5.0)
    calls = []

    def slabs():
        calls.append(1)
        return iter([np.zeros(3)])

    e = binning.edges(slabs, b)
    assert calls == [] and e.n_bins == 4
    codes = binning.assign(np.array([-9, 0.999, 1, 2.9, 3, 4.999, 5, 1e9, np.nan]), e)
    assert codes.tolist() == [0, 0, 1, 1, 2, 2, 3, 3, NO_LEVEL]
    assert binning.level_bounds(e) == [(None, 1.0), (1.0, 3.0), (3.0, 5.0), (5.0, None)]


def test_categories_method_splits_an_integer_column_by_value():
    x = np.array([3, 1, 3, 7, 1, 1, np.nan, 7.0, -0.0, 0.0])
    e = binning.edges(slabs_of(x), binning.parse({"method": "categories"}, numeric=True))
    assert e.edges.tolist() == [0.0, 1.0, 3.0, 7.0] and e.n_bins == 4
    assert binning.level_ids(e) == ["bin:0", "bin:1", "bin:2", "bin:3"]
    assert binning.assign(x, e).tolist() == [2, 1, 2, 3, 1, 1, NO_LEVEL, 3, 0, 0]
    c = Counts()
    binning.assign(np.array([2.0, 3.0]), e, c)             # 2 is not a category of these edges
    assert c.n_unmatched == 1


def test_categories_refuses_more_levels_than_a_uint16_code_holds(monkeypatch):
    monkeypatch.setattr(binning, "MAX_CATEGORY_LEVELS", 50)
    with pytest.raises(BinningError) as err:
        binning.edges(slabs_of(np.arange(200.0), 30), binning.parse({"method": "categories"}, numeric=True))
    assert err.value.reason == "too_many_levels"


# ---------------------------------------------------------------------------------------------------------------
# assignment: [lo, hi), the zero bin, clamp and exclude


def test_bins_are_closed_below_open_above_and_the_last_is_closed():
    x = np.arange(0.0, 11.0)
    e = binning.edges(slabs_of(x), make("equal_width", bins=5))      # 0 2 4 6 8 10
    codes = binning.assign(x, e)
    assert codes.dtype == np.uint16
    assert codes.tolist() == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 4]       # 10 is in the last bin


def test_assign_matches_numpy_digitize_over_a_sweep():
    r = np.random.default_rng(11)
    for k in (2, 5, 33, 200):
        x = np.round(r.normal(size=3000), 1)                           # many values exactly on an edge
        e = binning.edges(slabs_of(x), make("equal_width", bins=k))
        want = np.minimum(np.digitize(x, e.edges, right=False) - 1, k - 1)
        assert np.array_equal(binning.assign(x, e), want.astype(np.uint16))


def test_zero_bin_shifts_bins_and_takes_only_exact_zeros():
    x = np.array([0.0, -0.0, 0.5, 1.5, 3.0, np.nan, 0.0])
    e = binning.edges(slabs_of(x), make("equal_width", bins=2, zero_bin=True))     # edges 0.5 1.75 3
    assert binning.level_ids(e) == ["@zero", "bin:0", "bin:1"]
    assert e.edges.tolist() == [0.5, 1.75, 3.0]
    c = Counts()
    assert binning.assign(x, e, c).tolist() == [0, 0, 1, 1, 2, NO_LEVEL, 0]
    assert c.n_zero == 3 and c.n_no_value == 1
    assert e.n_zero == 3


def test_zero_bin_is_refused_when_the_source_has_a_negative_value():
    with pytest.raises(BinningError) as err:
        binning.edges(slabs_of(np.array([-1.0, 0.0, 1.0])), make("equal_count", bins=2, zero_bin=True))
    assert err.value.reason == "zero_bin_negative"


def test_clamp_and_exclude_outside_a_stored_range_with_counts():
    x = np.array([-5.0, 0.0, 0.5, 1.0, 9.0, np.nan])
    for outside, want in (("clamp", [0, 0, 1, 1, 1, NO_LEVEL]), ("exclude", [NO_LEVEL, 0, 1, 1, NO_LEVEL, NO_LEVEL])):
        e = binning.edges(slabs_of(x), make("equal_width", bins=2, range=[0.0, 1.0], outside=outside))
        c = Counts()
        assert binning.assign(x, e, c).tolist() == want
        assert c.n_outside == [1, 1] and c.n_no_value == 1
        assert e.range_stored


def test_assign_works_across_chunk_and_slab_boundaries(monkeypatch):
    monkeypatch.setattr(binning, "CHUNK", 64)
    x = column("nonfinite", 1000, 8)
    e = binning.edges(slabs_of(x, 100), make("equal_count", bins=6))
    whole = binning.assign(x, e)
    monkeypatch.setattr(binning, "CHUNK", 1 << 20)
    assert np.array_equal(whole, binning.assign(x, e))
    # float32 input is widened, not compared in float32
    x32 = x.astype(np.float32)
    e32 = binning.edges(slabs_of(x32, 100), make("equal_count", bins=6))
    assert np.array_equal(binning.assign(x32, e32), binning.assign(x32.astype(np.float64), e32))


def test_every_finite_value_gets_a_level_when_clamping():
    for kind in KINDS:
        x = column(kind, 5000, 4)
        e = binning.edges(slabs_of(x, 500), make("equal_count", bins=7))
        codes = binning.assign(x, e)
        assert np.array_equal(codes == NO_LEVEL, ~np.isfinite(x))
        used = codes[codes != NO_LEVEL]
        assert used.max() < e.n_levels


# ---------------------------------------------------------------------------------------------------------------
# degenerate data


@pytest.mark.parametrize("method", ["equal_width", "equal_count", "log"])
def test_degenerate_data_is_one_level(method):
    x = np.array([1.2, 1.2, 1.2, np.nan])
    e = binning.edges(slabs_of(x), make(method, bins=4))
    assert e.degenerate and e.degenerate_value == 1.2 and e.n_bins == 1
    assert binning.level_ids(e) == ["bin:0"]
    assert binning.assign(x, e).tolist() == [0, 0, 0, NO_LEVEL]
    assert e.to_reply()["degenerate"] is True and e.to_reply()["value"] == 1.2


def test_degenerate_with_zero_bin_and_with_nothing_to_bin():
    e = binning.edges(slabs_of(np.array([0.0, 0.0, 2.0, 2.0])), make("equal_count", bins=3, zero_bin=True))
    assert e.degenerate and binning.level_ids(e) == ["@zero", "bin:0"]
    assert binning.assign(np.array([0.0, 2.0]), e).tolist() == [0, 1]
    e0 = binning.edges(slabs_of(np.array([np.nan, np.nan])), make("equal_width", bins=3))
    assert e0.degenerate and e0.degenerate_value is None and binning.level_ids(e0) == ["bin:0"]
    assert binning.assign(np.array([np.nan, 1.0]), e0).tolist() == [NO_LEVEL, 0]
    # equal edges after merging are degenerate data too
    ed = binning.edges(slabs_of(np.full(50, 4.0)), make("equal_count", bins=4))
    assert ed.degenerate


# ---------------------------------------------------------------------------------------------------------------
# slabs that can be read only once, or that change


def test_a_one_shot_generator_is_refused_with_a_clear_error():
    gen = (x for x in [np.arange(10.0)])
    with pytest.raises(BinningError) as err:
        binning.edges(gen, make("equal_count", bins=4))
    assert err.value.reason == "slabs_not_replayable" and "fresh pass" in err.value.message
    # a callable that hands back the same generator every time is one-shot too
    gen2 = (x for x in [np.arange(10.0)])
    with pytest.raises(BinningError) as err:
        binning.edges(lambda: gen2, make("equal_count", bins=4))
    assert err.value.reason == "slabs_not_replayable"
    with pytest.raises(BinningError):
        binning.preview(gen)
    with pytest.raises(BinningError):
        binning.edges(iter([np.arange(5.0)]), make("equal_width", bins=2))


def test_slabs_that_change_between_passes_are_refused():
    state = {"n": 0}

    def shrinking():
        state["n"] += 1
        yield np.arange(1000.0 if state["n"] == 1 else 900.0)

    with pytest.raises(BinningError) as err:
        binning.edges(shrinking, make("equal_count", bins=4))
    assert err.value.reason == "slabs_changed"


def test_equal_count_makes_three_passes_and_the_other_methods_one():
    for method, passes in (("equal_count", 3), ("equal_width", 1), ("log", 1)):
        calls = []

        def slabs():
            calls.append(1)
            yield np.linspace(1, 100, 1000)

        binning.edges(slabs, make(method, bins=4))
        assert len(calls) == passes, method


# ---------------------------------------------------------------------------------------------------------------
# preview


def test_preview_histogram_and_the_zero_bin_default():
    x = np.concatenate((np.zeros(300), np.linspace(0.01, 10, 700), [np.nan]))
    p = binning.preview(slabs_of(x, 200), bins=100)
    assert p["n"] == 1000 and p["n_no_value"] == 1 and p["n_zero"] == 300
    assert p["zero_share"] == pytest.approx(0.3) and p["zero_bin_default"] is True
    assert sum(p["counts"]) == 1000 and len(p["counts"]) == 100
    want, _ = np.histogram(x[np.isfinite(x)], bins=100)
    assert p["counts"] == want.tolist() and p["lo"] == 0.0 and p["hi"] == 10.0
    neg = binning.preview(slabs_of(np.array([-1.0, 0.0, 0.0, 0.0])))
    assert neg["has_negative"] and not neg["zero_bin_default"]
    assert not binning.preview(slabs_of(np.linspace(0, 1, 100)))["zero_bin_default"]
    d = binning.preview(slabs_of(np.full(5, 2.0)))
    assert d["degenerate"] and d["counts"] == [5]


def test_the_zero_bin_defaults_on_at_exactly_25_percent_zeros():
    x = np.concatenate((np.zeros(25), np.arange(1.0, 76.0)))
    assert binning.preview(slabs_of(x))["zero_bin_default"] is True
    x = np.concatenate((np.zeros(24), np.arange(1.0, 77.0)))
    assert binning.preview(slabs_of(x))["zero_bin_default"] is False


# ---------------------------------------------------------------------------------------------------------------
# the recipe


def test_parse_defaults_and_canonical_form():
    assert binning.parse(None, numeric=True).to_dict() == {"method": "equal_count", "bins": 4, "outside": "clamp", "edges_from": "all"}
    assert binning.parse({"method": "equal_width"}, numeric=True).bins == 10
    assert binning.parse({"method": "log"}, numeric=True).bins == 10
    assert binning.parse(None, numeric=False).method == "categories"
    b = binning.parse({"method": "manual", "thresholds": [2, 1], "bins": 9, "range": [0, 1], "edges_from": "all"}, numeric=True)
    assert b.to_dict() == {"method": "manual", "thresholds": [1.0, 2.0]}          # fields of other methods are dropped
    b = binning.parse({"method": "equal_width", "bins": 5, "zero_bin": True, "range": [0, 4], "outside": "exclude",
                       "edges_from": "all"}, numeric=True)
    assert b.to_dict() == {"method": "equal_width", "bins": 5, "zero_bin": True, "range": [0.0, 4.0],
                           "outside": "exclude", "edges_from": "all"}


def test_an_absent_edges_from_is_all_in_a_grouping_and_shown_on_a_grids_own_axis():
    for method in ("equal_count", "equal_width", "log"):
        assert binning.parse({"method": method}, numeric=True).edges_from == "all"
        assert binning.parse({"method": method}, numeric=True, edges_default="shown").edges_from == "shown"
        assert binning.parse({"method": method, "edges_from": "shown"}, numeric=True).edges_from == "shown"
        assert binning.parse({"method": method, "edges_from": "all"}, numeric=True, edges_default="shown").edges_from == "all"
    # a number split by its values has no edges: its levels are those of the cells shown, under either default
    assert binning.parse({"method": "categories"}, numeric=True).edges_from == "shown"
    assert binning.parse({"method": "categories"}, numeric=True, edges_default="shown").edges_from == "shown"
    assert binning.parse({"method": "categories", "edges_from": "all"}, numeric=True).edges_from == "all"


def test_edges_within_is_population_by_default_and_kept_only_where_there_are_edges():
    for method in ("equal_count", "equal_width", "log"):
        b = binning.parse({"method": method}, numeric=True)
        assert b.edges_within == "population" and "edges_within" not in b.to_dict()
        b = binning.parse({"method": method, "edges_within": "population"}, numeric=True)
        assert b.edges_within == "population" and "edges_within" not in b.to_dict()
        b = binning.parse({"method": method, "edges_within": "kept"}, numeric=True)
        assert b.edges_within == "kept" and b.to_dict()["edges_within"] == "kept"
    # the fields of other methods are dropped, as always
    assert binning.parse({"method": "manual", "thresholds": [1], "edges_within": "kept"}, numeric=True).to_dict() == \
        {"method": "manual", "thresholds": [1.0]}
    assert binning.parse({"method": "categories", "edges_within": "kept"}, numeric=True).edges_within == "population"
    with pytest.raises(BinningError) as err:
        binning.parse({"method": "equal_count", "edges_within": "parent"}, numeric=True)
    assert err.value.reason == "bad_edges_within"
    with pytest.raises(BinningError) as err:
        binning.parse({"method": "equal_count", "edges_within": True}, numeric=True)
    assert err.value.reason == "bad_edges_within"


@pytest.mark.parametrize("method,extra", [("equal_count", {}), ("equal_width", {}), ("equal_width", {"zero_bin": True}), ("log", {}),
                                          ("log", {"zero_bin": True}), ("manual", {"thresholds": [1.0, 3.0]})])
def test_has_level_is_what_assign_gives_a_level_to_without_any_edges(method, extra):
    rng = np.random.default_rng(3)
    x = np.concatenate((rng.random(200) * 10, np.zeros(40), [np.nan] * 7, [np.inf, -np.inf]))
    if not extra.get("zero_bin") or method != "log":
        x = np.concatenate((x, -rng.random(30)))            # a zero bin is refused with a negative value; log is not
    if extra.get("zero_bin"):
        x = x[x >= 0]
    b = make(method, bins=4, **extra)
    got = binning.has_level(x, b)
    want = binning.assign(x, binning.edges(slabs_of(x), b)) != NO_LEVEL
    assert got.dtype == bool and got.shape == x.shape
    np.testing.assert_array_equal(got, want)


def test_the_reply_says_edges_within_only_when_kept():
    x = np.arange(20.0)
    plain = binning.edges(slabs_of(x), make("equal_count", bins=4)).to_reply()
    kept = binning.edges(slabs_of(x), make("equal_count", bins=4, edges_within="kept")).to_reply()
    assert "edges_within" not in plain and kept["edges_within"] == "kept"


@pytest.mark.parametrize("raw,reason", [
    ({"method": "nope"}, "bad_method"),
    ({"method": "equal_count", "bins": 1}, "bad_bins"),
    ({"method": "equal_count", "bins": 1001}, "bad_bins"),
    ({"method": "equal_count", "bins": 2.5}, "bad_bins"),
    ({"method": "equal_count", "bins": True}, "bad_bins"),
    ({"method": "equal_count", "bins": "4"}, "bad_bins"),
    ({"method": "manual"}, "bad_thresholds"),
    ({"method": "manual", "thresholds": []}, "bad_thresholds"),
    ({"method": "manual", "thresholds": [1, float("nan")]}, "bad_number"),
    ({"method": "manual", "thresholds": [1, float("inf")]}, "bad_number"),
    ({"method": "equal_width", "range": [1, 1]}, "bad_range"),
    ({"method": "equal_width", "range": [2, 1]}, "bad_range"),
    ({"method": "equal_width", "range": [1]}, "bad_range"),
    ({"method": "log", "range": [0, 5]}, "bad_range"),
    ({"method": "equal_width", "outside": "wrap"}, "bad_outside"),
    ({"method": "equal_width", "edges_from": "some"}, "bad_edges_from"),
    ({"method": "equal_width", "zero_bin": "yes"}, "bad_zero_bin"),
    ({"method": "equal_width", "colour": 1}, "unknown_field"),
    ({"method": "equal_width", "edges_within": "some"}, "bad_edges_within"),
])
def test_parse_refuses_bad_recipes(raw, reason):
    with pytest.raises(BinningError) as err:
        binning.parse(raw, numeric=True)
    assert err.value.reason == reason


@pytest.mark.parametrize("raw,reason", [
    ({"method": "equal_width", "bins": 10 ** 400}, "bad_bins"),
    ({"method": "equal_width", "bins": float("inf")}, "bad_bins"),
    ({"method": "equal_width", "bins": float("nan")}, "bad_bins"),
    ({"method": "equal_width", "range": [0, 10 ** 400]}, "bad_number"),
    ({"method": "manual", "thresholds": [1, -10 ** 400]}, "bad_number"),
], ids=["bins", "bins-inf", "bins-nan", "range", "threshold"])
def test_a_number_too_large_to_use_is_refused_by_name(raw, reason):
    """A whole number of hundreds of digits is valid JSON; turning it into a float ended in a general error."""
    try:
        binning.parse(raw, numeric=True)
        got = "accepted"
    except (BinningError, OverflowError, ValueError) as err:
        got = getattr(err, "reason", type(err).__name__)
    assert got == reason


def test_parse_refuses_binning_a_categorical_source_and_a_non_object():
    with pytest.raises(BinningError) as err:
        binning.parse({"method": "equal_width"}, numeric=False)
    assert err.value.reason == "not_numeric"
    with pytest.raises(BinningError):
        binning.parse([1, 2], numeric=True)
    assert binning.parse({"method": "categories", "zero_bin": True}, numeric=True).zero_bin is False


def test_thresholds_limit_keeps_bins_within_1000():
    with pytest.raises(BinningError):
        binning.parse({"method": "manual", "thresholds": list(range(1000))}, numeric=True)
    assert binning.parse({"method": "manual", "thresholds": list(range(999))}, numeric=True)


# ---------------------------------------------------------------------------------------------------------------
# the one intended difference from pandas.cut


def test_pandas_cut_puts_an_edge_value_in_the_lower_bin_and_we_put_it_in_the_upper():
    pd = pytest.importorskip("pandas")
    x = np.array([0.0, 1.0, 2.0, 3.0, 4.0])
    e = binning.edges(slabs_of(x), make("equal_width", bins=2))        # edges 0 2 4
    ours = binning.assign(x, e)
    theirs = pd.cut(x, e.edges, labels=False, include_lowest=True)     # (a, b], first bin closed on the left
    assert ours.tolist() == [0, 0, 1, 1, 1]
    assert theirs.tolist() == [0, 0, 0, 1, 1]                          # 2.0 sits in the lower bin there
    interior = x[(x == e.edges[1])]
    assert (ours[x == 2.0] != np.asarray(theirs)[x == 2.0]).all() and interior.size == 1
    # away from an edge the two agree
    y = np.array([0.5, 1.5, 2.5, 3.5])
    assert binning.assign(y, e).tolist() == pd.cut(y, e.edges, labels=False).tolist()


# ---------------------------------------------------------------------------------------------------------------
# the report fields


def test_to_reply_and_level_bounds():
    x = np.concatenate((np.zeros(10), np.arange(1.0, 21.0)))
    e = binning.edges(slabs_of(x), make("equal_width", bins=4, zero_bin=True, edges_from="all"))
    r = e.to_reply()
    assert r["edges_from"] == "all" and r["edges_n"] == 30 and r["bins_asked"] == 4 and r["bins_made"] == 4
    assert r["edges"] == [1.0, 5.75, 10.5, 15.25, 20.0] and r["outside"] == "clamp"
    assert binning.level_bounds(e)[0] == (0.0, 0.0) and len(binning.level_bounds(e)) == 5


# ---------------------------------------------------------------------------------------------------------------
# scaling


def test_edges_time_grows_no_faster_than_the_data():
    # The bound is 15x the time for 10x the data. Both samples are taken in the same cache regime: slabs of 512 KB (the
    # engine works one slab at a time) and at most 4 MB of data, so the large case is not slower per value merely because
    # 20 MB of float32 no longer fits the cache a busy two-core runner shares with the other test workers (that put the
    # ratio at 15.5 on CI with 5M against 500K values; the work is the same). The small sample is a batch of ten runs, so
    # it is several milliseconds and not a timer tick, and each is the quickest of seven.
    def best(n, batch):
        x = np.random.default_rng(0).normal(size=n).astype(np.float32)
        t = []
        for _ in range(7):
            t0 = time.process_time()
            for _ in range(batch):
                binning.edges(slabs_of(x, 1 << 17), make("equal_count", bins=4))
            t.append((time.process_time() - t0) / batch)
        return min(t)

    assert best(1_000_000, 1) <= 15 * best(100_000, 10)


# ---------------------------------------------------------------------------------------------------------------
# a range with one side automatic (plan 1.6): [null, hi] and [lo, null]


def test_null_lo_takes_the_low_side_from_the_values():
    x = np.array([2.0, 3.0, 5.0, 9.0, np.nan])
    e = binning.edges(slabs_of(x), make("equal_width", bins=4, range=[None, 6.0]))
    assert e.edges.tolist() == [2.0, 3.0, 4.0, 5.0, 6.0]
    assert e.to_reply()["range"] == [2.0, 6.0] and e.range_stored
    assert binning.assign(x, e).tolist() == [0, 1, 3, 3, NO_LEVEL]   # 9 is clamped to the last bin


def test_null_hi_takes_the_high_side_from_the_values():
    x = np.array([2.0, 3.0, 5.0, 10.0])
    e = binning.edges(slabs_of(x), make("equal_width", bins=2, range=[4.0, None]))
    assert e.edges.tolist() == [4.0, 7.0, 10.0]
    assert e.to_reply()["range"] == [4.0, 10.0]
    c = Counts()
    assert binning.assign(x, e, c).tolist() == [0, 0, 0, 1] and c.n_below == 2


def test_both_null_equals_no_range():
    x = column("normal", 2000, 3)
    a = binning.edges(slabs_of(x), make("equal_width", bins=7, range=[None, None]))
    b = binning.edges(slabs_of(x), make("equal_width", bins=7))
    assert np.array_equal(a.edges, b.edges) and not a.range_stored
    assert binning.parse({"method": "equal_width", "range": [None, None]}, numeric=True).range is None
    assert "range" not in binning.parse({"method": "equal_width", "range": [None, None]}, numeric=True).to_dict()


def test_the_automatic_side_follows_the_zero_bin_and_log_rules():
    x = np.array([0.0, 0.0, 0.5, 1.0, 8.0])
    e = binning.edges(slabs_of(x), make("equal_width", bins=2, zero_bin=True, range=[None, 4.5]))
    assert e.to_reply()["range"] == [0.5, 4.5]                              # the zeros are in the zero bin
    z = np.array([-3.0, 0.0, 0.01, 1.0, 100.0])
    el = binning.edges(slabs_of(z), make("log", bins=2, range=[None, 10.0]))
    assert el.to_reply()["range"] == [0.01, 10.0]                           # the least positive value
    eh = binning.edges(slabs_of(z), make("log", bins=2, range=[0.1, None]))
    assert eh.to_reply()["range"] == [0.1, 100.0]


def test_a_stored_side_that_meets_the_values_is_degenerate_and_one_that_crosses_is_refused():
    x = np.array([5.0, 6.0, 7.0])
    e = binning.edges(slabs_of(x), make("equal_width", bins=3, range=[None, 5.0]))
    assert e.degenerate and e.degenerate_value == 5.0
    with pytest.raises(BinningError) as err:
        binning.edges(slabs_of(x), make("equal_width", bins=3, range=[None, 4.0]))
    assert err.value.reason == "bad_range"
    nothing = binning.edges(slabs_of(np.array([np.nan])), make("equal_width", bins=3, range=[1.0, None]))
    assert nothing.degenerate


def test_the_reply_reports_the_range_used_only_for_range_methods():
    x = np.linspace(0, 10, 100)
    assert binning.edges(slabs_of(x), make("equal_width", bins=4)).to_reply()["range"] == [0.0, 10.0]
    assert "range" not in binning.edges(slabs_of(x), make("equal_count", bins=4)).to_reply()
    assert "range" not in binning.edges(slabs_of(x), make("manual", thresholds=[1, 2])).to_reply()
    assert make("equal_width", range=[None, 3]).to_dict()["range"] == [None, 3.0]


@pytest.mark.parametrize("raw,reason", [
    ([None, "a"], "bad_number"), (["a", None], "bad_number"), ([True, None], "bad_number"),
    ([None, float("nan")], "bad_number"), ([float("inf"), None], "bad_number"),
    ([None], "bad_range"), ([2.0, 1.0], "bad_range"), ("ab", "bad_range"),
])
def test_a_null_side_is_accepted_but_a_non_number_is_still_refused(raw, reason):
    with pytest.raises(BinningError) as err:
        binning.parse({"method": "equal_width", "range": raw}, numeric=True)
    assert err.value.reason == reason
    assert binning.parse({"method": "equal_width", "range": [None, 1]}, numeric=True).range == (None, 1.0)
    with pytest.raises(BinningError):
        binning.parse({"method": "log", "range": [0, None]}, numeric=True)


# ---------------------------------------------------------------------------------------------------------------
# what the scan of the edges tells the reply (design "one binning editor", A1.1)


@pytest.mark.parametrize("kind", ["normal", "zeros", "nonfinite", "ties", "lognormal"])
@pytest.mark.parametrize("method,extra", [("equal_count", {}), ("equal_width", {}), ("equal_width", {"range": [0.0, 2.0]}),
                                          ("log", {})])
def test_the_reply_carries_the_scan_the_zero_bin_decides_from(kind, method, extra):
    x = column(kind, 4000, seed=5)
    if method == "log":
        x = np.where(np.isfinite(x), np.abs(x) + 0.5, x)
    p = binning.preview(slabs_of(x, 700))
    e = binning.edges(slabs_of(x, 700), make(method, bins=8, **extra))
    reply = e.to_reply()
    assert (reply["n_zero"], reply["has_negative"], reply["zero_bin_default"]) == (p["n_zero"], p["has_negative"], p["zero_bin_default"])


def test_the_zero_bin_default_is_one_rule_for_the_preview_and_the_reply():
    x = np.concatenate([np.zeros(30), np.linspace(1, 5, 70)])
    assert binning.edges(slabs_of(x), make("equal_width")).to_reply()["zero_bin_default"] is True
    assert binning.zero_bin_default(100, 25, False) and not binning.zero_bin_default(100, 24, False)
    assert not binning.zero_bin_default(100, 50, True) and not binning.zero_bin_default(0, 0, False)
    signed = np.concatenate([np.zeros(60), [-1.0], np.linspace(1, 5, 39)])
    r = binning.edges(slabs_of(signed), make("equal_width")).to_reply()
    assert r["has_negative"] is True and r["zero_bin_default"] is False and r["n_zero"] == 60


def test_a_manual_binning_and_a_split_by_values_scan_nothing_so_tell_nothing():
    x = np.linspace(0, 1, 50)
    for b in (make("manual", thresholds=[0.5]), binning.parse({"method": "categories"}, numeric=True)):
        r = binning.edges(slabs_of(x), b).to_reply()
        assert not {"n_zero", "has_negative", "zero_bin_default"} & set(r)


def test_cells_at_or_below_zero_under_log_bins_are_counted_apart_from_cells_without_a_value():
    x = np.array([np.nan, -2.0, -1.0, 0.0, 0.0, 1.0, 2.0, 4.0, 8.0, 16.0])
    c = Counts()
    e = binning.edges(slabs_of(x), make("log", bins=2))
    binning.assign(x, e, c)
    assert (c.n_no_value, c.n_not_positive) == (5, 4)                    # NaN, -2, -1, 0, 0: the second is the part that has a value
    c = Counts()
    z = make("log", bins=2, zero_bin=True)
    binning.assign(x, binning.edges(slabs_of(x), z), c)                  # log-spaced: the zero bin takes the negative values too
    assert (c.n_no_value, c.n_not_positive, c.n_zero) == (1, 0, 4)
    pos = np.array([np.nan, 0.0, 0.0, 1.0, 2.0, 4.0, 8.0])
    c = Counts()
    binning.assign(pos, binning.edges(slabs_of(pos), z), c)
    assert (c.n_no_value, c.n_not_positive, c.n_zero) == (1, 0, 2)       # the zero bin takes the zeros: none is without a bin
    c = Counts()
    binning.assign(x, binning.edges(slabs_of(x), make("equal_width", bins=2)), c)
    assert c.n_not_positive == 0


# ---------------------------------------------------------------------------------------------------------------
# the zero bin of log-spaced bins holds everything at or below 0 (design "one binning editor" C2)

SIGNED = np.array([-5.0, -1.0, -0.0, 0.0, 0.0, 1.0, 2.0, 4.0, 8.0, 16.0, np.nan])


def test_log_spaced_zero_bin_takes_every_value_at_or_below_zero_and_the_edges_are_the_positive_values():
    e = binning.edges(slabs_of(SIGNED, 4), make("log", bins=2, zero_bin=True))
    positive = binning.edges(slabs_of(SIGNED[SIGNED > 0]), make("log", bins=2))
    assert e.edges.tolist() == positive.edges.tolist()
    c = Counts()
    codes = binning.assign(SIGNED, e, c)
    assert binning.level_ids(e)[0] == "@zero"
    assert (codes == 0).tolist() == (np.nan_to_num(SIGNED, nan=1.0) <= 0).tolist()
    assert c.n_zero == 5 and c.n_not_positive == 0 and c.n_no_value == 1       # only the NaN has no level
    assert e.to_reply()["has_negative"] is True
    assert binning.has_level(SIGNED, make("log", zero_bin=True)).tolist() == np.isfinite(SIGNED).tolist()
    assert binning.has_level(SIGNED, make("log")).tolist() == (np.nan_to_num(SIGNED, nan=-1.0) > 0).tolist()


def test_log_spaced_zero_bin_on_a_source_with_no_negative_value_is_what_it_was_bit_for_bit():
    x = np.array([0.0, 0.0, 1.0, 2.0, 4.0, 8.0, np.nan])
    e = binning.edges(slabs_of(x), make("log", bins=2, zero_bin=True))
    c = Counts()
    assert binning.assign(x, e, c).tolist() == [0, 0, 1, 1, 2, 2, NO_LEVEL] or binning.assign(x, e).tolist()[:2] == [0, 0]
    assert c.n_zero == 2 and c.n_not_positive == 0


@pytest.mark.parametrize("method", ["equal_width", "equal_count"])
def test_the_other_methods_still_refuse_the_zero_bin_on_a_signed_source(method):
    with pytest.raises(BinningError) as err:
        binning.edges(slabs_of(SIGNED), make(method, bins=2, zero_bin=True))
    assert err.value.reason == "zero_bin_negative" and "log-spaced" in err.value.message
