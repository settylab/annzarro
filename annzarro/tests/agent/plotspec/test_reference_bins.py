"""The reference functions of binning and of the subset equal ``annzarro/core`` number for number.

``annzarro/agent/plotspec/reference/bins.py`` is the definition of the rules ``bin.<method>`` and ``subset.rank`` in
Python, written without a line of the product's. Every test here compares it with the product on the same input and
requires identity: edges as float64 bytes, bin indices, counters and rows. No tolerance anywhere.
"""
import hashlib
import json
import os
import struct

import numpy as np
import pytest

from annzarro.agent.plotspec import reference as package
from annzarro.agent.plotspec.reference import bins as R
from annzarro.core import binning as B
from annzarro.core import subset as S

VECTORS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       "data", "binning_recipe_vectors.json")
NO_LEVEL = B.NO_LEVEL
COUNTERS = ("n_no_value", "n_below", "n_above", "n_unmatched", "n_zero", "n_not_positive")


# --------------------------------------------------------------------------------------------------------------
# What the product says
# --------------------------------------------------------------------------------------------------------------


def product_edges(values, raw):
    a = np.asarray(values)
    return B.edges(lambda: [a], B.parse(raw, numeric=True))


def product_index(values, e):
    counts = B.Counts()
    codes = B.assign(values, e, counts)
    return codes, {k: getattr(counts, k) for k in COUNTERS}


def same_bytes(a, b):
    """Two float64 arrays are identical to the bit (so -0.0 is not 0.0, and a NaN is a NaN)."""
    a, b = np.asarray(a), np.asarray(b)
    return a.dtype == np.float64 and b.dtype == np.float64 and a.shape == b.shape and a.tobytes() == b.tobytes()


def check_edges(values, raw):
    """The reference's edges and facts against the product's, or the same refusal."""
    try:
        e = product_edges(values, raw)
    except B.BinningError as refusal:
        with pytest.raises(ValueError) as caught:
            R.bin_edges(values, raw)
        assert refusal.reason in str(caught.value)
        return None, None
    ref = R.bin_edges(values, raw)
    assert same_bytes(ref["edges"], e.edges), (ref["edges"].tolist(), e.edges.tolist())
    assert ref["bins_made"] == e.n_bins
    assert ref["degenerate"] is e.degenerate
    assert ref["value"] == e.degenerate_value
    assert ref["range"] == e.range_used
    assert ref["edges_n"] == e.edges_n
    assert ref["n_zero"] == e.n_zero
    assert ref["n_no_value"] == e.n_no_value
    assert ref["has_negative"] is e.has_negative
    return ref, e


def check_index(values, ref, e):
    codes, counters = product_index(values, e)
    got, got_counters = R.bin_index(values, ref, e.binning.to_dict())
    assert got.dtype == np.uint16
    assert got.tolist() == codes.tolist()
    assert got_counters == counters
    return codes, counters


# --------------------------------------------------------------------------------------------------------------
# The vectors of the product
# --------------------------------------------------------------------------------------------------------------


def _vector_cases():
    with open(VECTORS, encoding="utf-8") as fh:
        data = json.load(fh)["data"]
    return [pytest.param(c, id=f"case{i}-{c['binning'].get('method')}") for i, c in enumerate(data)]


@pytest.mark.parametrize("case", _vector_cases())
def test_the_product_vectors_edges_and_indices_are_reproduced(case):
    values = np.asarray([np.nan if v is None else v for v in case["values"]], dtype=np.float64)
    ref, e = check_edges(values, case["binning"])
    # the file says the same as the live product, written down: edges, bins made, the degenerate value, the codes
    assert ref["edges"].tolist() == case["reply"]["edges"]
    assert ref["bins_made"] == case["reply"]["bins_made"]
    assert ref["degenerate"] == case["reply"]["degenerate"]
    assert ref.get("value") == case["reply"].get("value")
    codes, _ = check_index(values, ref, e)
    assert codes.tolist() == case["codes"]


# --------------------------------------------------------------------------------------------------------------
# Arrays of our own
# --------------------------------------------------------------------------------------------------------------

_RNG = np.random.default_rng(20261215)          # chosen: any fixed seed
_LOGNORMAL = _RNG.lognormal(0.0, 2.0, 5000)
_COUNTS = _RNG.poisson(1.2, 5000).astype(np.float64)
_MIXED = np.concatenate([_RNG.normal(0, 3, 3000), np.zeros(1200), [np.nan, np.inf, -np.inf] * 5])
_MERGED = np.array([1.0] * 60 + [2.0] * 25 + [3.0, 4.0, 5.0, 9.0], dtype=np.float64)
_INNER = np.array([0.0, 2.0, 2.0, 4.0, 5.5, 8.0, 8.0], dtype=np.float64)   # 4 bins of [0, 8): edges 0 2 4 6 8
_ZEROS = np.array([0.0, 0.0, 0.0, 1.0, 2.0, 7.0, 10.0, np.nan], dtype=np.float64)
_NONPOS = np.array([-5.0, -0.5, 0.0, 0.0, 0.01, 1.0, 10.0, 100.0, np.nan, np.inf], dtype=np.float64)
_F32 = (np.arange(1, 400, dtype=np.float32) * np.float32(0.1)) ** np.float32(1.5)

_OWN = [
    ("equal_width: a value on an inner edge and one at the maximum", {"method": "equal_width", "bins": 4}, _INNER, None),
    ("equal_width: the default bins", {"method": "equal_width"}, _LOGNORMAL, None),
    ("equal_width: a stored range, values beyond it, clamped", {"method": "equal_width", "bins": 5, "range": [1, 6]},
     _COUNTS, None),
    ("equal_width: a stored range, values beyond it, excluded",
     {"method": "equal_width", "bins": 5, "range": [1, 6], "outside": "exclude"}, _COUNTS, None),
    ("equal_width: one side stored", {"method": "equal_width", "bins": 3, "range": [None, 4]}, _COUNTS, None),
    ("equal_width: the other side stored", {"method": "equal_width", "bins": 3, "range": [2, None]}, _COUNTS, None),
    ("equal_width: zeros with the zero bin", {"method": "equal_width", "bins": 3, "zero_bin": True}, _ZEROS, None),
    ("equal_width: zeros without the zero bin", {"method": "equal_width", "bins": 3}, _ZEROS, None),
    ("equal_width: NaN and the infinities", {"method": "equal_width", "bins": 6}, _MIXED, None),
    ("equal_width: the zero bin refused for a negative value", {"method": "equal_width", "bins": 4, "zero_bin": True},
     _MIXED, None),
    ("equal_width: 1000 bins", {"method": "equal_width", "bins": 1000}, _LOGNORMAL, None),
    ("equal_width: float32 input", {"method": "equal_width", "bins": 7}, _F32, None),
    ("equal_width: a degenerate range", {"method": "equal_width", "bins": 4}, np.full(9, 3.5), None),
    ("equal_width: a degenerate range with a NaN", {"method": "equal_width"}, np.array([2.0, 2.0, np.nan]), None),
    ("equal_width: no value at all", {"method": "equal_width"}, np.array([np.nan, np.inf]), None),
    ("equal_width: no value but a stored range", {"method": "equal_width", "bins": 2, "range": [0, 1]},
     np.array([np.nan]), None),
    ("equal_width: a stored side beyond every value", {"method": "equal_width", "range": [50, None]}, _COUNTS, None),
    ("equal_width: a range too wide for a float", {"method": "equal_width", "bins": 3},
     np.array([-1.7e308, 1.7e308]), None),
    ("equal_width: integers", {"method": "equal_width", "bins": 4}, np.arange(-10, 30, dtype=np.int32), None),
    ("equal_width: edges from one array, indices of another", {"method": "equal_width", "bins": 4, "outside": "exclude"},
     _INNER, np.array([-3.0, 0.0, 2.0, 8.0, 8.5, 99.0, np.nan, -np.inf])),
    ("equal_count: the default", {"method": "equal_count"}, _LOGNORMAL, None),
    ("equal_count: 8 bins", {"method": "equal_count", "bins": 8}, _MIXED[:3000], None),
    ("equal_count: merged edges", {"method": "equal_count", "bins": 8}, _MERGED, None),
    ("equal_count: merged edges with the zero bin", {"method": "equal_count", "bins": 6, "zero_bin": True}, _COUNTS, None),
    ("equal_count: counts of a Poisson", {"method": "equal_count", "bins": 10}, _COUNTS, None),
    ("equal_count: NaN and the infinities", {"method": "equal_count", "bins": 5}, _MIXED, None),
    ("equal_count: float32 input", {"method": "equal_count", "bins": 9}, _F32, None),
    ("equal_count: a degenerate column", {"method": "equal_count"}, np.full(5, 7.0), None),
    ("equal_count: nothing but zeros under the zero bin", {"method": "equal_count", "zero_bin": True}, np.zeros(4), None),
    ("equal_count: no value", {"method": "equal_count"}, np.array([np.nan]), None),
    ("equal_count: the zero bin refused for a negative value", {"method": "equal_count", "zero_bin": True},
     np.array([-1.0, 0.0, 3.0]), None),
    ("log: positive values", {"method": "log", "bins": 6}, _LOGNORMAL, None),
    ("log: the default bins", {"method": "log"}, _LOGNORMAL, None),
    ("log: values at or below 0", {"method": "log", "bins": 4}, _NONPOS, None),
    ("log: values at or below 0, the zero bin", {"method": "log", "bins": 4, "zero_bin": True}, _NONPOS, None),
    ("log: a stored range", {"method": "log", "bins": 5, "range": [0.5, 500]}, _NONPOS, None),
    ("log: a stored range, excluded", {"method": "log", "bins": 5, "range": [0.5, 50], "outside": "exclude"},
     _NONPOS, None),
    ("log: one side stored", {"method": "log", "bins": 3, "range": [None, 100]}, _NONPOS, None),
    ("log: a range that merges its edges", {"method": "log", "bins": 1000, "range": [1, 1 + 4e-15]},
     np.array([1.0, 1 + 2e-15, 1 + 4e-15]), None),
    ("log: nothing positive", {"method": "log"}, np.array([-1.0, 0.0]), None),
    ("log: nothing positive, the zero bin", {"method": "log", "zero_bin": True}, np.array([-1.0, 0.0]), None),
    ("log: one positive value", {"method": "log"}, np.array([-1.0, 4.0]), None),
    ("log: float32 input", {"method": "log", "bins": 8}, _F32, None),
    ("log: a ratio too wide for a float", {"method": "log", "bins": 3}, np.array([1e-300, 1e300]), None),
    ("manual: thresholds, values on them", {"method": "manual", "thresholds": [1, 3, 5]},
     np.array([0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, np.nan]), None),
    ("manual: unsorted thresholds with a repeat", {"method": "manual", "thresholds": [5, 1, 3, 3]},
     np.array([0.0, 1.0, 3.0, 5.0, 9.0]), None),
    ("manual: one threshold", {"method": "manual", "thresholds": [2.5]}, _COUNTS, None),
    ("manual: the zero bin", {"method": "manual", "thresholds": [0.5, 2], "zero_bin": True}, _COUNTS, None),
    ("manual: a negative value with the zero bin", {"method": "manual", "thresholds": [-1, 1], "zero_bin": True},
     np.array([-3.0, -0.0, 0.0, 0.5, 3.0]), None),
    ("categories: a count column", {"method": "categories"}, _COUNTS, None),
    ("categories: negative zero is zero", {"method": "categories"}, np.array([0.0, -0.0, 1.0, np.nan, 1.0]), None),
    ("categories: a value that no category has",
     {"method": "categories"}, np.array([1.0, 2.0, 4.0]), np.array([0.0, 1.0, 3.0, 4.0, 5.0, np.nan])),
    ("categories: nothing", {"method": "categories"}, np.array([np.nan, np.inf]), None),
    ("categories: float32 input", {"method": "categories"}, np.array([0.5, 0.25, 0.5], dtype=np.float32), None),
]


@pytest.mark.parametrize("name, raw, values, other", _OWN, ids=[c[0] for c in _OWN])
def test_own_arrays_have_identical_edges_indices_and_counters(name, raw, values, other):
    ref, e = check_edges(values, raw)
    if ref is None:
        return
    check_index(values if other is None else other, ref, e)


def test_the_cases_reach_the_edges_they_are_about():
    """The fixtures are not idle: each of the edges the rules turn on is hit by some case."""
    seen = set()
    for name, raw, values, other in _OWN:
        try:
            e = product_edges(values, raw)
        except B.BinningError as refusal:
            seen.add("refused:" + refusal.reason)
            continue
        codes, counters = product_index(values if other is None else other, e)
        if e.degenerate:
            seen.add("degenerate")
        if e.zero_bin and counters["n_zero"]:
            seen.add("zero bin used")
        for key in ("n_below", "n_above", "n_unmatched", "n_not_positive", "n_no_value"):
            if counters[key]:
                seen.add(key)
        if (codes == NO_LEVEL).any():
            seen.add("no level")
        if e.method == "equal_count" and e.n_bins < raw.get("bins", 4):
            seen.add("merged edges")
        if e.method == "equal_width" and e.n_bins > 1 and np.isin(values, e.edges[1:-1]).any():
            seen.add("value on an inner edge")
        if e.method == "equal_width" and e.edges.size and np.isfinite(values).any() and np.nanmax(values[np.isfinite(values)]) == e.edges[-1]:
            seen.add("value at the maximum")
    wanted = {"degenerate", "zero bin used", "n_below", "n_above", "n_unmatched", "n_not_positive", "n_no_value",
              "no level", "merged edges", "value on an inner edge", "value at the maximum",
              "refused:zero_bin_negative", "refused:bad_range", "refused:range_too_wide"}
    assert wanted <= seen, sorted(wanted - seen)


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4], ids=lambda v: f"seed{v}")
@pytest.mark.parametrize("method", ["equal_width", "equal_count", "log"])
def test_random_columns_have_identical_edges_and_indices(seed, method):
    rng = np.random.default_rng(seed)
    values = np.concatenate([rng.lognormal(rng.normal(), 1.5, 2000), np.zeros(rng.integers(0, 600)),
                             np.full(rng.integers(0, 3), np.nan)])
    rng.shuffle(values)
    for zero_bin in (False, True):
        ref, e = check_edges(values, {"method": method, "bins": int(rng.integers(2, 40)), "zero_bin": zero_bin})
        check_index(values, ref, e)


def test_the_indices_of_a_large_column_cross_the_chunks_identically():
    values = np.random.default_rng(9).normal(0.0, 1.0, B.CHUNK + 4097)
    ref, e = check_edges(values, {"method": "equal_width", "bins": 37})
    check_index(values, ref, e)


def test_a_recipe_the_product_would_refuse_is_refused_for_its_method():
    with pytest.raises(ValueError):
        R.bin_edges(np.arange(5.0), {"method": "spline"})


def test_every_method_of_the_product_has_a_marker():
    for method in B.METHODS:
        assert f"bin.{method}" in package.REFERENCES, method
        version, function = package.REFERENCES[f"bin.{method}"]
        assert version == 1
        assert function is R.bin_edges
    assert package.REFERENCES["subset.rank"] == (1, R.subset_rows)


# --------------------------------------------------------------------------------------------------------------
# The subset
# --------------------------------------------------------------------------------------------------------------

SEEDS = (0, 1, 42, 2**31 + 5, S.MAX_SEED)
N_OBS = 3000


def _columns():
    rng = np.random.default_rng(31)
    return {
        "x": rng.normal(0, 1, N_OBS),
        "batch": np.array([f"b{i}" for i in rng.choice(7, N_OBS, p=[.4, .25, .15, .1, .06, .03, .01])], dtype=object),
    }


COLUMNS = _columns()


def product_rows(spec_raw):
    spec = S.parse_spec(spec_raw)
    rows, info = S.select_indices(N_OBS, spec, lambda name: COLUMNS[name])
    return rows.tolist(), info


def where_mask():
    return COLUMNS["x"] > -0.2


@pytest.mark.parametrize("seed", SEEDS, ids=lambda v: f"seed{v}")
@pytest.mark.parametrize("n", [1, 17, 600, 2999, 3000, 9000, None], ids=lambda v: f"n{v}")
def test_the_rows_of_a_subset_are_the_products(seed, n):
    expected, _ = product_rows({"n": n, "seed": seed})
    assert R.subset_rows(N_OBS, n, seed, None).tolist() == expected


@pytest.mark.parametrize("seed", SEEDS, ids=lambda v: f"seed{v}")
def test_the_rows_of_a_filtered_subset_are_the_products(seed):
    where = [{"col": "x", "op": ">", "value": -0.2}]
    expected, info = product_rows({"n": 500, "seed": seed, "where": where})
    got = R.subset_rows(N_OBS, 500, seed, where_mask())
    assert got.tolist() == expected
    assert info["n_eligible"] == int(where_mask().sum())


@pytest.mark.parametrize("seed", SEEDS, ids=lambda v: f"seed{v}")
@pytest.mark.parametrize("part", [0, 1, 2, 4], ids=lambda v: f"part{v}")
def test_the_rows_of_a_later_part_are_the_products(seed, part):
    where = [{"col": "x", "op": ">", "value": -0.2}]
    expected, info = product_rows({"n": 400, "seed": seed, "where": where, "part": part})
    assert info["parts"] >= 5
    assert R.subset_rows(N_OBS, 400, seed, where_mask(), part=part).tolist() == expected


def test_the_last_part_is_short_and_a_part_beyond_it_is_refused():
    where = [{"col": "x", "op": ">", "value": -0.2}]
    expected, info = product_rows({"n": 400, "seed": 3, "where": where, "part": info_parts(400) - 1})
    last = info_parts(400) - 1
    assert 0 < len(expected) < 400
    assert R.subset_rows(N_OBS, 400, 3, where_mask(), part=last).tolist() == expected
    with pytest.raises(S.SubsetError):
        product_rows({"n": 400, "seed": 3, "where": where, "part": last + 1})
    with pytest.raises(ValueError):
        R.subset_rows(N_OBS, 400, 3, where_mask(), part=last + 1)


def info_parts(n):
    return -(-int(where_mask().sum()) // n)


def test_the_parts_cover_every_eligible_row_once():
    eligible = where_mask()
    seen = np.concatenate([R.subset_rows(N_OBS, 400, 5, eligible, part=p) for p in range(info_parts(400))])
    assert sorted(seen.tolist()) == np.flatnonzero(eligible).tolist()


@pytest.mark.parametrize("seed", SEEDS, ids=lambda v: f"seed{v}")
@pytest.mark.parametrize("part", [0, 1, 3], ids=lambda v: f"part{v}")
def test_the_rows_of_a_balanced_subset_are_the_products(seed, part):
    where = [{"col": "x", "op": ">", "value": -0.2}]
    expected, info = product_rows({"n": 300, "seed": seed, "balance": "batch", "where": where, "part": part})
    got = R.subset_rows(N_OBS, 300, seed, where_mask(), part=part, balance=COLUMNS["batch"])
    assert got.tolist() == expected
    assert info["parts"] > part


@pytest.mark.parametrize("n", [50, 200, 1000, 2400], ids=lambda v: f"n{v}")
def test_a_balanced_subset_without_a_filter_is_the_products(n):
    expected, info = product_rows({"n": n, "seed": 11, "balance": "batch"})
    assert R.subset_rows(N_OBS, n, 11, None, balance=COLUMNS["batch"]).tolist() == expected
    assert info["groups"]


def test_a_balanced_subset_takes_a_small_group_whole_and_shares_what_is_left():
    got = R.subset_rows(N_OBS, 300, 11, None, balance=COLUMNS["batch"])
    labels = COLUMNS["batch"][got]
    sizes = {g: int((COLUMNS["batch"] == g).sum()) for g in set(COLUMNS["batch"])}
    taken = {g: int((labels == g).sum()) for g in sizes}
    assert sum(taken.values()) == 300
    assert taken["b6"] == sizes["b6"] < 300 // 7
    assert max(taken.values()) - min(v for g, v in taken.items() if v < sizes[g]) <= 1


@pytest.mark.parametrize("part", [0, 1], ids=lambda v: f"part{v}")
def test_a_missing_balance_value_is_a_group_of_its_own(part):
    labels = np.array(["a", None, "b", float("nan"), "a", "b", None, "c"] * (N_OBS // 8), dtype=object)
    expected = S.select_indices(N_OBS, S.parse_spec({"n": 700, "seed": 5, "balance": "g", "part": part}),
                                lambda name: labels)[0].tolist()
    assert R.subset_rows(N_OBS, 700, 5, None, part=part, balance=labels).tolist() == expected


def test_the_subset_is_the_smallest_keys_and_a_larger_n_keeps_every_row():
    small = set(R.subset_rows(N_OBS, 100, 7, None).tolist())
    large = set(R.subset_rows(N_OBS, 400, 7, None).tolist())
    assert small < large
    keys = S.rank_keys(N_OBS, 7)
    chosen = sorted(large)
    assert keys[chosen].max() < np.delete(keys, chosen).min()


def test_a_different_seed_chooses_other_rows():
    assert R.subset_rows(N_OBS, 300, 1, None).tolist() != R.subset_rows(N_OBS, 300, 2, None).tolist()


def test_the_rows_are_in_dataset_order_and_int64():
    rows = R.subset_rows(N_OBS, 300, 4, where_mask())
    assert rows.dtype == np.int64
    assert (np.diff(rows) > 0).all()


# --------------------------------------------------------------------------------------------------------------
# The hash
# --------------------------------------------------------------------------------------------------------------


def test_array_sha256_is_the_hash_of_little_endian_c_order_bytes():
    a = np.arange(12, dtype=np.float64).reshape(3, 4)
    expected = hashlib.sha256(struct.pack("<12d", *range(12))).hexdigest()
    assert R.array_sha256(a, "float64") == expected
    # the layout does not change it: a transposed copy and a view with strides give the same bytes as a C array
    assert R.array_sha256(a.T.T, "float64") == expected
    assert R.array_sha256(np.asfortranarray(a), "float64") == expected
    assert R.array_sha256(a.reshape(-1), "float64") == expected


def test_array_sha256_casts_to_the_named_type_and_ignores_the_byte_order_of_the_input():
    a = np.array([1, 2, 65535], dtype=np.int64)
    assert R.array_sha256(a, "uint16") == hashlib.sha256(struct.pack("<3H", 1, 2, 65535)).hexdigest()
    assert R.array_sha256(a, "int32") == hashlib.sha256(struct.pack("<3i", 1, 2, 65535)).hexdigest()
    big = np.array([1.5, -2.25], dtype=">f8")
    assert R.array_sha256(big, "float64") == hashlib.sha256(struct.pack("<2d", 1.5, -2.25)).hexdigest()
    assert R.array_sha256(np.array([0.1], dtype=np.float64), "float32") == \
        hashlib.sha256(struct.pack("<f", np.float32(0.1))).hexdigest()


def test_array_sha256_of_nothing_is_the_hash_of_nothing():
    assert R.array_sha256(np.empty(0), "float64") == hashlib.sha256(b"").hexdigest()


def forbidden_imports(source):
    """Every import a reference module may not have: anything but numpy, the standard library and
    ``from . import rule``, at any depth of the module."""
    import ast
    import sys
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.split(".")[0] not in sys.stdlib_module_names | {"numpy"}]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                if not (node.level == 1 and node.module is None and [a.name for a in node.names] == ["rule"]):
                    found.append("." * node.level + (node.module or "") + " import " + ", ".join(a.name for a in node.names))
            elif (node.module or "").split(".")[0] not in sys.stdlib_module_names | {"numpy"}:
                found.append(node.module)
    return found


def test_the_import_walk_finds_an_import_at_any_depth_and_of_any_form():
    assert forbidden_imports("import numpy as np\nimport hashlib\nfrom decimal import Decimal\nfrom . import rule\n") == []
    assert forbidden_imports("def f():\n    import annzarro.core.binning\n") == ["annzarro.core.binning"]
    assert forbidden_imports("from annzarro.core import subset\n") == ["annzarro.core"]
    assert forbidden_imports("from .. import x\n") == [".. import x"]
    assert forbidden_imports("from . import stats\n") == [". import stats"]
    assert forbidden_imports("from .stats import f\n") == [".stats import f"]
    assert forbidden_imports("try:\n    import scipy\nexcept ImportError:\n    pass\n") == ["scipy"]


def test_the_module_imports_numpy_the_standard_library_and_the_marker_only():
    with open(R.__file__, encoding="utf-8") as fh:
        text = fh.read()
    assert forbidden_imports(text) == []
    assert "from . import rule" in text


# --------------------------------------------------------------------------------------------------------------
# The balance column as the product groups it
# --------------------------------------------------------------------------------------------------------------

_G = np.random.default_rng(8)
_TEXTS = np.array(["a", "b", "True", "c"], dtype=object)
_BALANCE_COLUMNS = {
    "float with 0.0 and -0.0": _G.choice(np.array([0.0, -0.0, 1.0, 2.5]), N_OBS, p=[.1, .1, .4, .4]),
    "object with 1 and 1.0": np.array(_G.choice([1, 1.0, 2, 3.5], N_OBS, p=[.3, .3, .2, .2]).tolist(), dtype=object),
    "object with bools and text": np.array([[True, False, "True", "a"][i] for i in _G.integers(0, 4, N_OBS)], dtype=object),
    "object with np.float32 NaN and text": np.array([[np.float32("nan"), "a", "b", float("nan"), None][i]
                                                     for i in _G.integers(0, 5, N_OBS)], dtype=object),
    "int64": _G.choice(np.array([3, 10, 2, 100]), N_OBS, p=[.4, .3, .2, .1]),
    "float32 with NaN": _G.choice(np.array([1.5, 2.0, np.nan, 10.0], dtype=np.float32), N_OBS),
    "floats, ints and bools together": np.array([[1, 1.0, True, 0.5, np.int64(7), np.float64(7.0), -0.0, 0][i]
                                                 for i in _G.integers(0, 8, N_OBS)], dtype=object),
    "bytes and text": np.array([[b"x", "x", b"y", "z"][i] for i in _G.integers(0, 4, N_OBS)], dtype=object),
    "large floats": _G.choice(np.array([1e20, 123456789.0, 0.1, 2.0**60]), N_OBS),
}


@pytest.mark.parametrize("part", [0, 2], ids=lambda v: f"part{v}")
@pytest.mark.parametrize("name", list(_BALANCE_COLUMNS))
def test_a_balance_column_of_any_kind_is_grouped_as_the_product_groups_it(name, part):
    column = _BALANCE_COLUMNS[name]
    spec = S.parse_spec({"n": 200, "seed": 1, "balance": "g", "part": part})
    expected = S.select_indices(N_OBS, spec, lambda _: column)[0].tolist()
    assert R.subset_rows(N_OBS, 200, 1, None, part=part, balance=column).tolist() == expected


# --------------------------------------------------------------------------------------------------------------
# A recipe the product refuses
# --------------------------------------------------------------------------------------------------------------

_VALUES = np.array([0.0, 1.0, 2.0, 5.0, 10.0])
_REFUSED = [
    {"method": "equal_width", "range": [3, 3]},
    {"method": "equal_width", "range": [5, 3]},
    {"method": "equal_width", "range": [1]},
    {"method": "equal_width", "range": "ab"},
    {"method": "equal_width", "range": [0, float("inf")]},
    {"method": "equal_width", "range": [float("nan"), 3]},
    {"method": "equal_width", "range": ["a", 3]},
    {"method": "log", "range": [-1, 10]},
    {"method": "log", "range": [0, 10]},
    {"method": "manual", "thresholds": [1, float("nan")]},
    {"method": "manual", "thresholds": [1, "a"]},
    {"method": "manual", "thresholds": []},
    {"method": "manual", "thresholds": 3},
    {"method": "manual"},
    {"method": "manual", "thresholds": list(range(1500))},
    {"method": "equal_width", "bins": 0},
    {"method": "equal_width", "bins": 1},
    {"method": "equal_width", "bins": 1001},
    {"method": "equal_width", "bins": 5000},
    {"method": "equal_width", "bins": True},
    {"method": "equal_width", "bins": "5"},
    {"method": "equal_count", "bins": 2.5},
    {"method": "log", "bins": -3},
    {"method": "equal_width", "outside": "wrap"},
    {"method": "equal_width", "zero_bin": "yes"},
    {"method": "equal_width", "zero_bin": 1},
    {"method": "equal_width", "edges_from": "some"},
    {"method": "equal_width", "edges_within": "parent"},
    {"method": "equal_width", "colour": "red"},
    {"method": "spline"},
    "equal_width",
]


@pytest.mark.parametrize("raw", _REFUSED, ids=lambda r: json.dumps(r, default=str)[:60])
def test_every_recipe_the_product_refuses_is_refused_with_its_reason(raw):
    with pytest.raises(B.BinningError) as product:
        B.parse(raw, numeric=True)
    with pytest.raises(ValueError) as reference:
        R.bin_edges(_VALUES, raw)
    assert str(reference.value).startswith(product.value.reason + ":"), (product.value.reason, str(reference.value))
    with pytest.raises(ValueError) as reference:
        R.bin_index(_VALUES, np.array([0.0, 5.0, 10.0]), raw)
    assert str(reference.value).startswith(product.value.reason + ":")


@pytest.mark.parametrize("raw", [
    {"method": "equal_width", "bins": 2}, {"method": "equal_width", "bins": 1000}, {"method": "equal_width", "bins": 3.0},
    {"method": "equal_width", "range": [None, None]}, {"method": "equal_width", "range": (0, 6)},
    {"method": "equal_count", "bins": None}, {"method": None}, {}, {"method": "log", "range": [1e-9, None]},
    {"method": "manual", "thresholds": list(range(999))}, {"method": "equal_width", "bins": 4, "thresholds": [1, "a"]},
    {"method": "equal_count", "range": [3, 3]}, {"method": "categories", "bins": 0, "zero_bin": True},
    {"method": "equal_width", "zero_bin": np.bool_(True), "edges_from": "shown", "edges_within": "kept"},
], ids=lambda r: json.dumps(r, default=str)[:60])
def test_a_recipe_the_product_accepts_is_not_refused(raw):
    B.parse(raw, numeric=True)
    R.bin_edges(_VALUES, raw)


# --------------------------------------------------------------------------------------------------------------
# The most bins a consumer takes: 1000 for a grouping, 2000 on a 1-D count axis, 512 on a 2-D one
# --------------------------------------------------------------------------------------------------------------

_CAP_VALUES = np.random.default_rng(77).lognormal(0.0, 1.0, 3000)
_PROFILES = (512, 1000, 2000)                                # chosen: GRID_LIMITS of cell_grid.py and the grouping's default
_BIN_COUNTS = (2, 511, 512, 513, 999, 1000, 1001, 1999, 2000, 2001)


def _both(raw, max_bins):
    """The product's outcome for ``raw`` at ``max_bins``: its edges, or its reason."""
    try:
        return B.edges(lambda: [_CAP_VALUES], B.parse(raw, numeric=True, max_bins=max_bins)), None
    except B.BinningError as refusal:
        return None, refusal.reason


@pytest.mark.parametrize("max_bins", _PROFILES, ids=lambda v: f"cap{v}")
@pytest.mark.parametrize("bins", _BIN_COUNTS, ids=lambda v: f"bins{v}")
@pytest.mark.parametrize("method", ["equal_width", "equal_count", "log"])
def test_the_most_bins_is_the_consumers_as_in_the_product(method, bins, max_bins):
    raw = {"method": method, "bins": bins}
    e, reason = _both(raw, max_bins)
    if reason is not None:
        for call in (lambda: R.bin_edges(_CAP_VALUES, raw, max_bins=max_bins),
                     lambda: R.bin_index(_CAP_VALUES, np.array([0.0, 1.0, 2.0]), raw, max_bins=max_bins)):
            with pytest.raises(ValueError) as caught:
                call()
            assert str(caught.value).startswith(reason + ":")
        return
    ref = R.bin_edges(_CAP_VALUES, raw, max_bins=max_bins)
    assert same_bytes(ref["edges"], e.edges)
    codes, counters = product_index(_CAP_VALUES, e)
    got, got_counters = R.bin_index(_CAP_VALUES, ref, raw, max_bins=max_bins)
    assert got.tolist() == codes.tolist() and got_counters == counters


@pytest.mark.parametrize("max_bins", _PROFILES, ids=lambda v: f"cap{v}")
@pytest.mark.parametrize("count", (1, 510, 511, 512, 998, 999, 1000, 1001, 1998, 1999, 2000), ids=lambda v: f"thresholds{v}")
def test_the_most_thresholds_is_one_below_the_consumers_most_bins(count, max_bins):
    raw = {"method": "manual", "thresholds": [float(i) / 7 for i in range(count)]}
    e, reason = _both(raw, max_bins)
    if reason is not None:
        with pytest.raises(ValueError) as caught:
            R.bin_edges(_CAP_VALUES, raw, max_bins=max_bins)
        assert str(caught.value).startswith(reason + ":")
        return
    assert same_bytes(R.bin_edges(_CAP_VALUES, raw, max_bins=max_bins)["edges"], e.edges)


def test_the_default_is_the_groupings_1000():
    assert R.BINS_MAX == 1000
    with pytest.raises(ValueError):
        R.bin_edges(_CAP_VALUES, {"method": "equal_width", "bins": 1001})
    assert R.bin_edges(_CAP_VALUES, {"method": "equal_width", "bins": 1000})["bins_made"] == 1000


# --------------------------------------------------------------------------------------------------------------
# No recipe at all, a datetime column, and the text the grouping is made of
# --------------------------------------------------------------------------------------------------------------


def test_no_recipe_is_the_default_recipe_as_in_the_product():
    e = product_edges(_CAP_VALUES, None)
    ref = R.bin_edges(_CAP_VALUES, None)
    assert same_bytes(ref["edges"], e.edges) and ref["bins_made"] == e.n_bins == 4
    codes, counters = product_index(_CAP_VALUES, e)
    got, got_counters = R.bin_index(_CAP_VALUES, ref, None)
    assert got.tolist() == codes.tolist() and got_counters == counters


@pytest.mark.parametrize("seed", (1, 7, S.MAX_SEED), ids=lambda v: f"seed{v}")
def test_a_datetime_balance_column_is_grouped_as_the_product_groups_it(seed):
    days = np.random.default_rng(5).integers(0, 6, N_OBS)
    column = (np.datetime64("2020-01-01", "ns") + days.astype("timedelta64[D]")).astype("datetime64[ns]")
    column[::7] = np.datetime64("NaT")
    spec = S.parse_spec({"n": 200, "seed": seed, "balance": "g"})
    expected = S.select_indices(N_OBS, spec, lambda _: column)[0].tolist()
    assert R.subset_rows(N_OBS, 200, seed, None, balance=column).tolist() == expected


def _text_corpus():
    values = [True, False, np.True_, np.False_, 0, 1, -1, 2**63 - 1, -2**63, 2**64 - 1, np.int8(-128), np.uint8(255),
              np.int64(2**62), np.uint64(2**64 - 1), 0.0, -0.0, 1.0, 0.1, 1e20, 1e-20, 2.0**60, 1.5, float("inf"),
              float("-inf"), float("nan"), np.float32("nan"), np.float32(0.1), np.float32("inf"), np.float16(2.5),
              np.float16("nan"), np.longdouble(1) / 3, np.longdouble("nan"), 5e-324, b"", b"x", b"\xff\xfe", "", "x",
              "True", "nan", "None", None, complex(1, 2), np.datetime64("2020-01-01"), np.datetime64("NaT"),
              np.timedelta64(3, "s"), (1, 2), [3], {"a": 1}, object()]
    try:
        import pandas as pd
        values += [pd.NA, pd.NaT, pd.Timestamp("2020-01-01")]
    except ImportError:
        pass
    return values


@pytest.mark.parametrize("value", _text_corpus(), ids=lambda v: f"{type(v).__name__}-{str(v)[:20]}")
def test_the_grouping_text_is_the_products(value):
    def outcome(function):
        try:
            return "text", function(value)
        except Exception as error:               # the product's own failure (a timedelta64 is an integer that will not convert)
            return "raises", type(error).__name__
    assert outcome(R.value_text) == outcome(S.value_text)
    assert outcome(R._is_missing) == outcome(S._is_missing)


@pytest.mark.parametrize("bad", [10 ** 400, -10 ** 400, float("inf"), float("nan")])
def test_the_product_and_the_reference_refuse_a_threshold_too_large_as_bad_number(bad):
    with pytest.raises(B.BinningError) as caught:
        B._finite_number(bad, "thresholds")
    assert caught.value.reason == "bad_number"
    with pytest.raises(ValueError, match="bad_number"):
        R._finite_number(bad, "thresholds")
