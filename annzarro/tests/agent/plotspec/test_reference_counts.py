"""The reference functions of the Cell Count's page math (``annzarro/agent/plotspec/reference/counts.py``), held to the page.

Two witnesses, neither of them the function's own code:

* the page's own vectors, ``tests/data/reference_counts_vectors.json``, written by ``tests/js/reference-counts-vectors.test.mjs`` from
  ``count-plot-model.js``, ``set-plot-model.js``, ``set-order.js``, ``cell-gene-order.js``, ``colour.js``, ``kde.js`` and ``pie-slices.js``;
* the server, ``annzarro.core.cell_grid``, for what it computes of a density (the count of values, the sample SD, the quantiles, the padded range).

Equal means (design-0100-plot-spec.md 11.5): integers, orders, levels and lists identical; float64 within 1e-9 relative (chosen); the density grid
within 1e-6 relative with an absolute floor of 1e-9 of its largest value (the tolerance class; the page's transform and the direct sum differ in
the last bits); the server's sigma and range within 1e-12 relative, its quantiles bit for bit.

Two tolerances are LOOSER than 11.5 and are disclosed here: (1) the density grid has an absolute floor of 1e-9 times its largest value, on top of the
1e-6 relative (11.5 gives the density grid the 1e-6 class only); (2) the server's sigma and padded range are compared at 1e-12 relative, where 11.5
says identical (the reference sums in plain loops, the server in chunks, so the last bits can differ). The quantiles are bit for bit, as 11.5 says.

The set order by name is held through ``name_rank``, an input the vectors take from the page's own ``displayOrder`` (the reference does not imitate
the collator, see the module docstring); the pairs the first reference ordered the wrong way (``B2``/``B cells``, ``CD 8``/``CD4 T``, ``set 1``/``set1``)
are vectors. A check calls a function through ``call``, which drops a keyword the module does not take (so the module as it was before this change can
be run, to show the new vectors fail on their equality); ``test_the_signatures`` holds ``counts.py`` itself to the new keywords.

Each function also names one mutation of its source that must make its equality test fail, which proves the vectors reach the edge the rule is
about; a mutation that changes nothing changes no result; every public function has one.
"""
import ast
import inspect
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from annzarro.agent.plotspec.reference import REFERENCES, counts as ref
from annzarro.tests.core import grouping_store as gs
from annzarro.tests.core.test_cell_grid import reply, run, values as column, width

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "data" / "reference_counts_vectors.json").read_text())
COUNTS_PY = Path(ref.__file__)
#: Chosen (design 11.5): float64 numbers of the page equal within 1e-9 relative; integers identical
RTOL = 1e-9
#: Chosen: the tolerance class of a density grid, relative to each value with an absolute floor relative to the grid's largest value
DENSITY_RTOL, DENSITY_ATOL = 1e-6, 1e-9
#: Chosen: the server's own sigma and padded range, which the reference computes another way (the chunked sums)
SERVER_RTOL = 1e-12
NAN = float("nan")


# --- the comparison ----------------------------------------------------------------------------------------------------------------------

def norm(x):
    """A result as JSON would hold it: arrays and tuples as lists, numpy scalars as numbers, NaN as None."""
    if isinstance(x, np.ndarray):
        return norm(x.tolist())
    if isinstance(x, np.generic):
        return norm(x.item())
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [norm(v) for v in x]
    if isinstance(x, float) and x != x:
        return None
    return x


def differ(actual, expected, path="", rtol=RTOL, atol=0.0):
    """The path of the first difference between a result and a vector, or None. An integer of the vector is matched exactly."""
    a, e = norm(actual), expected
    if isinstance(e, dict):
        if not isinstance(a, dict) or set(a) != set(e):
            return f"{path}: keys {sorted(a) if isinstance(a, dict) else a!r} against {sorted(e)}"
        for k in e:
            found = differ(a[k], e[k], f"{path}.{k}", rtol, atol)
            if found:
                return found
        return None
    if isinstance(e, list):
        if not isinstance(a, list) or len(a) != len(e):
            return f"{path}: length {len(a) if isinstance(a, list) else a!r} against {len(e)}"
        for i, (x, y) in enumerate(zip(a, e)):
            found = differ(x, y, f"{path}[{i}]", rtol, atol)
            if found:
                return found
        return None
    if e is None or a is None or isinstance(e, (str, bool)):
        return None if a == e and type(a) is type(e) else f"{path}: {a!r} against {e!r}"
    if isinstance(a, (str, bool)):
        return f"{path}: {a!r} against {e!r}"
    if isinstance(e, int):
        return None if a == e else f"{path}: {a!r} against {e!r}"
    return None if a == e or abs(a - e) <= rtol * abs(e) + atol else f"{path}: {a!r} against {e!r}"


def held(name, found):
    return None if found is None else f"{name}{found}"


def nan_list(values):
    """The heights of a vector as floats: null is NaN, the strings ``Infinity`` and ``-Infinity`` (JSON holds neither) are the infinities."""
    return None if values is None else [NAN if v is None else float(v) if isinstance(v, str) else v for v in values]


def call(m, name, *args, legacy=None, **kwargs):
    """``m.name(*args, **kwargs)`` for any module (the module, a mutant, the module as it was before this one): the keywords of ``legacy`` are added (``names`` of
    ``set_regions``, which the module no longer takes) and a keyword the function does not take is dropped, so that the old module is held to the same
    vectors by their equality. ``test_the_signatures`` holds the module itself to the new keywords."""
    function = getattr(m, name)
    taken = inspect.signature(function).parameters
    return function(*args, **{k: v for k, v in {**kwargs, **(legacy or {})}.items() if k in taken})


def order_of(got):
    """The indexes of a ``level_order`` result (the module before this one returned the list itself)."""
    return got["order"] if isinstance(got, dict) else got


def by_name(items, key="name"):
    return {t[key]: t for t in items}


TABLES = by_name(VECTORS["tables"])


# --- one checker per function: the first mismatch with the vectors, or None ------------------------------------------------------------------

def check_count_table(m):
    for t in VECTORS["tables"]:
        got = m.count_table(t["mode"], t["inputs"], t["grid"]["axes"], t["grid"]["counts"], t["grid"]["measures"], value_kind=t["value_kind"], rings=t["rings"],
                            slice_min=t["slice_min"], slices_max=t["slices_max"], counted=t["grid"]["n_counted"])
        found = differ(got, t["table"])
        if found:
            return f"table '{t['name']}'{found}"
    return None


def check_count_top_level(m):
    seen = 0
    for t in VECTORS["tables"]:
        if "top_cells" not in t:
            continue
        top = t["table"]["top"]
        got = call(m, "count_top_level", t["top_cells"], t["table"]["rows"], len(top["levels"]), levels=top["levels"])
        found = differ(got, {k: top[k] for k in ("levels", "level", "share", "held")} if "levels" in got else {k: top[k] for k in ("level", "share", "held")})
        if found:
            return f"top level of '{t['name']}'{found}"
        seen += 1
    assert seen >= 3
    return None


def table_inputs(name):
    """The table a bar's height is read from, as the function takes it: counts, axes with their level counts, moments, the pool."""
    t = TABLES[name]["table"]
    pool = t["pooled"]
    return dict(counts=t["count"], axes=[{"input": a["input"], "levels": d} for a, d in zip(t["axes"], t["dims"])], moments=t["moments"],
                pooled=None if pool is None else (pool["n"], pool["sum"], pool["sumsq"]))


def check_bar_height(m):
    for h in VECTORS["heights"]:
        t = table_inputs(h["case"])
        if h["height"] is not None:
            kwargs = dict(height=h["height"])
        elif h["label"] == "no value stored":
            kwargs = {}
        else:
            kwargs = dict(value={"kind": h["kind"], "of": h["of"]}, measure_stat=h["stat"])
        got = m.bar_height(t["counts"], t["axes"], t["moments"], t["pooled"], **kwargs)
        found = differ(got, h["values"])
        if found:
            return f"height '{h['label']}' of '{h['case']}'{found}"
    for a in VECTORS["arrangements"]:
        found = differ(m._arrangement_shown(a["mode"], a["stored"]), a["shown"])
        if found:
            return f"arrangement of {a['mode']} stored {a['stored']}{found}"
    return None


def level_of_row(o):
    return [(r // o["stride"]) % o["dims"] for r in range(o["rows"])] if o["dims"] else []


def levels_found(got, names, order):
    """The ``levels`` of a result are the names in the order's order (a plain mapping the page leaves to its callers: this is the one check not made by the page)."""
    if not isinstance(got, dict):
        return None
    return differ(got["levels"], None if names is None else [names[i] for i in order], ".levels")


def check_level_order(m):
    for o in VECTORS["axis_orders"]:
        got = call(m, "level_order", "axis", levels=o["levels"], listed=o["listed"], level_of_row=level_of_row(o), values=nan_list(o["values"]), sort=o["sort"], reverse=o["reverse"])
        found = differ(order_of(got), o["order"]) or levels_found(got, o["levels"], o["order"])
        if found:
            return f"axis order '{o['case']}' ({o['values_of']}, sort {o['sort']}, reverse {o['reverse']}){found}"
    for o in VECTORS["group_orders"]:
        size = len(o["sizes"])
        collected = [False] * (size - 1) + [True] if o["small"] and size else [False] * size
        got = call(m, "level_order", "groups", sizes=o["sizes"], collected=collected, base=o["base"], sort_groups=o["sort_groups"], names=o["names"])
        found = differ(order_of(got), o["order"]) or levels_found(got, o["names"], o["order"])
        if found:
            return f"group order '{o['case']}'{found}"
    for o in VECTORS["set_orders"]:
        got = call(m, "level_order", "sets", n=o["n"], set_order=o["set_order"], names=o["names"], name_rank=o["name_rank"], states=o["states"], sizes=o["sizes"])
        found = differ(order_of(got), o["order"]) or levels_found(got, o["names"], o["order"])
        if found:
            return f"set order '{o['case']}'{found}"
    return None


def check_count_range(m):
    for r in VECTORS["ranges"]:
        got = call(m, "count_range", r["min"], r["max"], r["center"], mode=r["mode"], diverging=r["diverging"], data_range=r["range"])
        found = differ(got, {"lo": r["lo"], "hi": r["hi"], "mid": r["mid"]})
        if found:
            return f"range '{r['name']}'{found}"
    return None


def check_set_regions(m):
    for s in VECTORS["sets"]:
        x, t = s["extra"], s["table"]
        got = call(m, "set_regions", t["counts"], t["axes"], t["shown"], mode=s["mode"], name_rank=s["name_rank"], states=s["states"],
                   set_order=x.get("setOrder"), sort=x.get("sort"), top=x.get("top"), min_size=x.get("minSize"), sort_reverse=x.get("sortReverse") is True,
                   legacy={"names": s["names"]})
        got = {("in_no_set" if k == "in_none" else k): v for k, v in got.items()}                 # the old name, so the old module is held to the regions
        found = differ(got, s["plot"])
        if found:
            return f"sets '{s['name']}'{found}"
    return None


def check_bandwidth_of(m):
    for b in VECTORS["bandwidths"]:
        got = m.bandwidth_of(b["sigma"], b["n"], b["dims"], b["adjust"], b["step"])
        found = differ(got, b["result"])
        if found:
            return f"bandwidth of {b}{found}"
    return None


def check_density_page(m):
    """The page's bandwidth for an adjust other than 1: each axis's ``bandwidth`` and ``floored`` are the page's ``bandwidthOf`` of the vector's sigma, n and
    step (not this module's ``bandwidth_of``); n, sigma, scott and step are the writer's glue from the same values."""
    for d in VECTORS["density_axes"]:
        got = m.density_bandwidth(d["values"], d["dims"], d["adjust"], d["bins"], tuple(d["stored_range"]))
        found = differ({k: got[k] for k in ("n", "sigma", "scott", "step", "bandwidth", "floored")}, {k: d[k] for k in ("n", "sigma", "scott", "step", "bandwidth", "floored")})
        if found:
            return f"density axis '{d['name']}'{found}"
    return None


def check_density_smooth(m):
    for s in VECTORS["smooth1"]:
        got = np.asarray(m.density_smooth(s["counts"], s["step"], s["h"]), dtype=np.float64)
        expected = nan_list(s["density"])
        found = differ(got, expected, rtol=DENSITY_RTOL, atol=DENSITY_ATOL * max([abs(v) for v in expected] + [0.0]))
        if found:
            return f"smooth1 '{s['name']}'{found}"
    for s in VECTORS["smooth2"]:
        got = np.asarray(m.density_smooth(s["counts"], (s["stepX"], s["stepY"]), (s["hx"], s["hy"]), shape=(s["nx"], s["ny"])), dtype=np.float64)
        expected = nan_list(s["density"])
        found = differ(got, expected, rtol=DENSITY_RTOL, atol=DENSITY_ATOL * max([abs(v) for v in expected] + [0.0]))
        if found:
            return f"smooth2 '{s['name']}'{found}"
    return None


def check_pie_slices(m):
    for p in VECTORS["pies"]:
        got = m.pie_slices(p["levels"], p["counts"], p["slice_min"], p["slices_max"], p["bins"])
        found = differ(got, p["marks"])
        if found:
            return f"pie '{p['name']}'{found}"
    return None


# --- the server's density: its pre-pass is the definition of n, sigma, the quantiles and the padded range --------------------------------------

@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """(path, data): a store as the core's own grid tests make it."""
    return gs.make_store(tmp_path_factory.mktemp("counts_density") / "grid.zarr", "csc", "zarr"), gs.make_data()


def density_cases(server):
    """The density axes the server reports, with the values each was computed from: (name, values, dims, bins, stored range, the axis of the reply)."""
    path, data = server
    score, signed, pseudotime = (column(data, k) for k in ("score", "signed", "pseudotime"))
    cut = np.flatnonzero(score < 9.5)
    out = []
    head, _ = reply(run(path, "1d", [width("score", 512)], density=True))
    out.append(("1d, every cell", score, 1, 512, None, head["axes"][0]))
    head, _ = reply(run(path, "1d", [width("score", 512)], cut, density=True))
    out.append(("1d, a tail cut by the shown cells", score[cut], 1, 512, None, head["axes"][0]))
    head, _ = reply(run(path, "1d", [width("pseudotime", 512)], density=True))
    out.append(("1d, cells with no value", pseudotime, 1, 512, None, head["axes"][0]))
    head, _ = reply(run(path, "1d", [width("score", 512, (None, 8.0))], density=True))
    out.append(("1d, a stored upper limit", score, 1, 512, (None, 8.0), head["axes"][0]))
    head, _ = reply(run(path, "2d", [width("score", 256), width("signed", 256)], density=True))
    out.append(("2d, score", score, 2, 256, None, head["axes"][0]))
    out.append(("2d, signed", signed, 2, 256, None, head["axes"][1]))
    return out


def check_density_bandwidth(m, cases):
    for name, v, dims, bins, stored, axis in cases:
        got = m.density_bandwidth(v, dims, 1.0, bins, stored)
        d = axis["density"]
        expected = {"n": d["n"], "sigma": d["sigma"], "scott": d["bandwidth"], "quantiles": d["quantiles"], "range": d["range"]}
        found = differ({k: got[k] for k in expected}, {**expected, "sigma": expected["sigma"]}, rtol=SERVER_RTOL)
        if found:
            return f"density '{name}'{found}"
        if got["quantiles"] != d["quantiles"]:
            return f"density '{name}': the quantiles are not the server's bit for bit"
        step = (d["range"][1] - d["range"][0]) / bins
        if abs(step - (axis["edges"][1] - axis["edges"][0])) > 1e-9 * step:
            return f"density '{name}': the step is not the grid's"
        want = m.bandwidth_of(d["sigma"], d["n"], dims, 1.0, step)
        found = differ({k: got[k] for k in ("step", "bandwidth", "floored")}, {"step": step, "bandwidth": want["h"], "floored": want["floored"]}, rtol=SERVER_RTOL)
        if found:
            return f"density '{name}' page bandwidth{found}"
    return None


# --- the equality: each function held to the page's vectors ----------------------------------------------------------------------------------

def test_count_table_equals_the_pages_tables():
    assert check_count_table(ref) is None, check_count_table(ref)


def test_count_top_level_equals_the_page_for_the_cells_that_reach_the_table():
    assert check_count_top_level(ref) is None, check_count_top_level(ref)


def test_bar_height_equals_the_page_for_every_value_and_height_choice():
    assert check_bar_height(ref) is None, check_bar_height(ref)


def test_level_order_equals_the_page_for_an_axis_the_groups_and_the_sets():
    assert check_level_order(ref) is None, check_level_order(ref)


def test_count_range_equals_the_pages_colour_keys():
    assert check_count_range(ref) is None, check_count_range(ref)


def test_set_regions_equals_the_page_set_plot():
    assert check_set_regions(ref) is None, check_set_regions(ref)


def test_bandwidth_of_equals_the_pages():
    assert check_bandwidth_of(ref) is None, check_bandwidth_of(ref)


def test_density_smooth_equals_the_page_within_the_tolerance_class():
    assert check_density_smooth(ref) is None, check_density_smooth(ref)


def test_pie_slices_equals_the_page():
    assert check_pie_slices(ref) is None, check_pie_slices(ref)


def test_density_bandwidth_equals_the_servers_pre_pass(server):
    cases = density_cases(server)
    assert check_density_bandwidth(ref, cases) is None, check_density_bandwidth(ref, cases)


# --- what the vectors must reach, and what no vector holds -------------------------------------------------------------------------------------

def test_the_vectors_name_every_share_base_and_statistic_the_page_has():
    assert VECTORS["share_bases"] == ["all", "x", "split", "row", "column", "total"]
    assert VECTORS["measure_stats"] == ["mean", "fraction_of_cells", "mean_expressing", "sum", "sd", "fraction_of_total", "zscore"]
    labels = {h["label"] for h in VECTORS["heights"]}
    assert {f"share:{b}" for b in VECTORS["share_bases"]} | {f"measure:{s}" for s in VECTORS["measure_stats"]} <= labels


def test_the_vectors_reach_the_levels_the_table_pads_and_collects():
    levels = {t["name"][:20]: t["table"]["axes"][0]["levels"] for t in VECTORS["tables"]}
    assert "@other" in TABLES[next(n for n in TABLES if n.startswith("a pie collects"))]["table"]["axes"][0]["levels"]
    assert any("@na" in a["levels"] for t in VECTORS["tables"] for a in t["table"]["axes"])
    assert any(t["table"]["rows"] == 0 for t in VECTORS["tables"]) and any(t["table"]["off"] for t in VECTORS["tables"]) and levels


def test_a_flat_bar_in_the_arrangement_fill_is_the_share_of_its_x_level():
    """The page leaves this to Plotly (``barnorm: 'fraction'``): no vector holds it, so it is derived here from the table by numpy."""
    t = table_inputs("bar x by split: ties of the tallest, an empty x level")
    counts = np.asarray(t["counts"], dtype=np.float64).reshape(3, 2)
    expected = np.where(counts.sum(axis=1, keepdims=True) > 0, counts / np.where(counts.sum(axis=1, keepdims=True) > 0, counts.sum(axis=1, keepdims=True), 1), np.nan)
    for mode in ("bar", "histogram"):
        got = np.asarray(ref.bar_height(t["counts"], t["axes"], arrangement="fill", mode=mode), dtype=np.float64).reshape(3, 2)
        assert np.array_equal(got, expected, equal_nan=True), mode
    shown = ref.bar_height(t["counts"], t["axes"], arrangement="fill", mode="heatmap")        # a heatmap has no bars: the count itself
    assert shown == [float(c) for c in t["counts"]]
    stacked = ref.bar_height(t["counts"], t["axes"], arrangement="stack", mode="bar")
    assert stacked == [float(c) for c in t["counts"]]
    shares = ref.bar_height(t["counts"], t["axes"], value={"kind": "share", "of": "split"}, arrangement="fill", mode="bar")
    assert np.allclose(np.asarray(shares).reshape(3, 2).sum(axis=1)[[0, 2]], 1.0)             # a share, filled to 100% per x level


def test_the_page_density_is_a_density_a_unit_mass_less_what_the_edges_lose():
    out = np.asarray(ref.density_smooth([0, 0, 5, 0, 0, 0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0], 1.0, 1.5))
    assert 0.9 < out.sum() <= 1.0 + 1e-12 and out.shape == (16,)


def test_the_server_sigma_is_the_sample_sd_with_ddof_1():
    v = np.array([1.0, 2.0, 4.0, 8.0, np.nan, np.inf])
    got = ref.density_bandwidth(v, 1, 1.0, 16)
    assert got["n"] == 4 and math.isclose(got["sigma"], float(np.std([1.0, 2.0, 4.0, 8.0], ddof=1)), rel_tol=1e-15)
    assert ref.density_bandwidth(np.array([np.nan]), 1, 1.0, 16)["n"] == 0
    one = ref.density_bandwidth(np.array([3.0]), 1, 1.0, 16)
    assert one["n"] == 1 and one["sigma"] == 0.0 and one["scott"] == 0.0


def test_the_page_bandwidth_of_a_density_with_an_adjust_other_than_1():
    assert check_density_page(ref) is None, check_density_page(ref)
    assert any(d["adjust"] != 1 and d["floored"] for d in VECTORS["density_axes"]) and any(d["adjust"] != 1 and not d["floored"] for d in VECTORS["density_axes"])


def test_the_set_order_by_name_is_the_pages_for_the_pairs_the_first_reference_had_wrong():
    """B cells before B2, CD 8 before CD4 T, set 1 before set1: the page puts the space before the digit. Held for the order and for the region codes."""
    cases = {o["case"]: o for o in VECTORS["set_orders"]}
    for what in ("B2 against B cells", "B cells against B2", "CD4 T against CD 8", "set1 against set 1", "the three pairs among others"):
        for kind in ("by name", "by name reversed"):
            o = cases[f"{kind}: {what}"]
            got = call(ref, "level_order", "sets", n=o["n"], set_order=o["set_order"], names=o["names"], name_rank=o["name_rank"], states=o["states"], sizes=o["sizes"])
            assert order_of(got) == o["order"], (o["case"], order_of(got), o["order"])
    assert cases["by name: B2 against B cells"]["order"] == [1, 0] and cases["by name: set1 against set 1"]["order"] == [1, 0]
    for s in VECTORS["sets"]:
        if s["name"].startswith("sets ordered by name: B2") or s["name"].startswith("sets ordered by name: CD 8") or s["name"].startswith("sets ordered by name: set1"):
            x, t = s["extra"], s["table"]
            got = call(ref, "set_regions", t["counts"], t["axes"], t["shown"], mode=s["mode"], name_rank=s["name_rank"], states=s["states"],
                       set_order=x.get("setOrder"), sort=x.get("sort"), top=x.get("top"), min_size=x.get("minSize"), sort_reverse=x.get("sortReverse") is True,
                       legacy={"names": s["names"]})
            assert got["order"] == s["plot"]["order"] and got["regions"] == s["plot"]["regions"] and got["set_index"] == s["plot"]["set_index"], s["name"]


def test_a_set_order_by_name_needs_the_collators_rank():
    with pytest.raises(ValueError, match="name_rank"):
        ref.level_order("sets", n=2, set_order={"by": "name"}, names=["a", "b"])
    assert ref.level_order("sets", n=2, set_order={"by": "size"}, sizes=[1, 2], names=["a", "b"]) == {"order": [1, 0], "levels": ["b", "a"]}


def test_the_results_carry_the_names_the_registry_declares():
    """order.levels: ``levels`` the names (the indexes are ``order``); sets.regions: ``in_no_set``; count.top_level: the page's own keys."""
    got = ref.level_order("axis", levels=["c:a", "c:b", "c:c"], level_of_row=[0, 1, 2], values=[1.0, 3.0, 2.0], sort="height")
    assert got == {"order": [1, 2, 0], "levels": ["c:b", "c:c", "c:a"]}
    assert ref.level_order("groups", sizes=[1, 2], collected=[False, False])["levels"] is None
    sets = next(s for s in VECTORS["sets"] if s["name"].startswith("cells in no set"))
    t = sets["table"]
    got = ref.set_regions(t["counts"], t["axes"], t["shown"], mode=sets["mode"], name_rank=sets["name_rank"])
    assert "in_no_set" in got and "in_none" not in got and got["in_no_set"] == sets["plot"]["in_no_set"] > 0
    top = ref.count_top_level([(0, 0, 1), (0, 1, 3)], 2, 2, ["p", "q"])
    assert set(top) == {"levels", "level", "share", "held"} and top["levels"] == ["p", "q"]


def test_the_signatures():
    for name, taken in {"level_order": {"names", "name_rank"}, "set_regions": {"name_rank"}, "count_range": {"mode"}, "count_top_level": {"levels"}}.items():
        assert taken <= set(inspect.signature(getattr(ref, name)).parameters), name


def test_an_unknown_share_base_raises_as_stats_does():
    """The two Python copies of the page's ``shareValues`` agree: a name that is no base raises (the page's bases are closed, no page vector reaches it)."""
    from annzarro.agent.plotspec.reference import stats
    for bad in ("nothing", "", "X"):
        with pytest.raises(ValueError):
            ref.bar_height([1.0, 2.0], [{"input": "x", "levels": 2}], height=f"share:{bad}")
        if bad:                                                     # an empty ``of`` is no base stored: the default, all
            with pytest.raises(ValueError):
                ref.bar_height([1.0, 2.0], [{"input": "x", "levels": 2}], value={"kind": "share", "of": bad})
        with pytest.raises(ValueError):
            stats.count_share([1.0, 2.0], [{"input": "x", "levels": 2}], bad)
    for base in VECTORS["share_bases"]:
        assert np.array_equal(ref.bar_height([1.0, 2.0, 3.0, 4.0], [{"input": "x", "levels": 2}, {"input": "split", "levels": 2}], height=f"share:{base}"),
                              stats.count_share([1.0, 2.0, 3.0, 4.0], [{"input": "x", "levels": 2}, {"input": "split", "levels": 2}], base), equal_nan=True)


# --- the markers and the imports -------------------------------------------------------------------------------------------------------------

EXPECTED_RULES = {"order.levels": "level_order", "count.top_level": "count_top_level", "bar.height": "bar_height", "count.range": "count_range",
                  "sets.regions": "set_regions", "density.kde": "density_bandwidth", "pie.slices": "pie_slices", "count.table": "count_table"}


def test_every_rule_of_this_module_is_marked_at_version_1_on_its_function():
    ours = {k: v for k, v in REFERENCES.items() if v[1].__module__ == ref.__name__}
    assert {k: v[1].__name__ for k, v in ours.items()} == EXPECTED_RULES
    assert {v[0] for v in ours.values()} == {1}


def test_the_module_imports_numpy_and_the_standard_library_only():
    tree = ast.parse(COUNTS_PY.read_text())
    allowed = {"numpy", "math", "itertools", "functools", "unicodedata"}
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules += [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                assert node.level == 1 and node.module is None and [a.name for a in node.names] == ["rule"], ast.dump(node)
            else:
                modules.append(node.module.split(".")[0])
    assert set(modules) <= allowed, modules
    assert "numpy" in modules


# --- one mutation of each function, which must make its equality test fail ------------------------------------------------------------------------

def mutant(old, new):
    """``counts.py`` with ``old`` (found once) replaced by ``new``, run as a module of its own."""
    source = COUNTS_PY.read_text()
    assert source.count(old) == 1, f"{old!r} is in counts.py {source.count(old)} times"
    assert source.count("from . import rule") == 1
    source = source.replace(old, new).replace("from . import rule", "rule = lambda *a: (lambda f: f)")
    namespace = {"__name__": "mutant_counts"}
    exec(compile(source, "mutant_counts.py", "exec"), namespace)
    return SimpleNamespace(**namespace)


#: function -> (checker, the text it replaces, the replacement). Each text is unique in counts.py (mutant asserts it).
MUTATIONS = {
    "level_order": (check_level_order, "order.sort(key=lambda l: (-tallest[l], place[l]))", "order.sort(key=lambda l: (-tallest[l], -place[l]))"),
    "count_top_level": (check_count_top_level, "if n > best[row]:", "if n > 0 and n >= best[row]:"),
    "bar_height": (check_bar_height, '(value or {}).get("of") or "all"', '(value or {}).get("of") or "x"'),
    "count_range": (check_count_range, "lo = min(data_range[0], maximum)", "lo = data_range[0]"),
    "set_regions": (check_set_regions, "r[\"count\"] >= min_size", "r[\"count\"] > min_size"),
    "bandwidth_of": (check_bandwidth_of, "FLOOR_STEPS = 1.5", "FLOOR_STEPS = 1.0"),
    "density_smooth": (check_density_smooth, "CUT_SIGMAS = 5", "CUT_SIGMAS = 4"),
    "pie_slices": (check_pie_slices, "sizes[i] / whole < min_share", "sizes[i] / whole <= min_share"),
    "count_table": (check_count_table, "(keep is None or id_ in keep)", "True"),
}


#: name -> (checker, text, replacement, the text the failure must name: the vector the mutant is held to). The reviewer's four survivors are c1 to c4.
NAMED_MUTATIONS = {
    "c1: a reversed name order is the ascending list turned round (ties reversed too)": (
        check_level_order, "live.sort(key=cmp_to_key(lambda a, b: sign * _compare(name_rank[a], name_rank[b]) or a - b))",
        "live.sort(key=cmp_to_key(lambda a, b: _compare(name_rank[a], name_rank[b]) or a - b))\n    if reverse:\n        live.reverse()", "set order 'by name reversed: digit runs"),
    "c2: a factor level is held when all its cells are 0": (
        check_count_top_level, "        if n > 0:\n            held[factor] = 1\n", "        held[factor] = 1\n", "top level of 'top level: a factor level whose cells are all 0"),
    "c3: set_regions applies the top N before the minimum size": (
        check_set_regions, '    bars = [r for r in bars if r["count"] >= min_size]\n    bars.sort(key=cmp_to_key(_compare_regions(sort, -1 if sort_reverse else 1)))\n    shown_regions = [r["i"] for r in bars[:top]]',
        '    bars.sort(key=cmp_to_key(_compare_regions(sort, -1 if sort_reverse else 1)))\n    shown_regions = [r["i"] for r in bars[:top] if r["count"] >= min_size]',
        "sets 'a degree sort with the top 2 and a minimum size of 4"),
    "c4: the page's bandwidth is computed without adjust": (
        check_density_page, "page = bandwidth_of(sigma, n, dims, adjust, step)", "page = bandwidth_of(sigma, n, dims, 1.0, step)", "density axis 'adjust 0.5, 1D'"),
    "m5: mean_expressing with no cell above the threshold is NaN": (
        check_bar_height, "m[SUM_ABOVE] / m[N_ABOVE] if m[N_ABOVE] > 0 else 0.0", "m[SUM_ABOVE] / m[N_ABOVE] if m[N_ABOVE] > 0 else NAN",
        "height 'measure:mean_expressing' of 'a measure with some rows with no value above the threshold"),
    "m6: a z-score with a pooled SD of 0 is NaN": (
        check_bar_height, "(mean - pool_mean) / pool_sd if pool_sd > 0 else 0.0", "(mean - pool_mean) / pool_sd if pool_sd > 0 else NAN", "height 'measure:zscore' of 'a measure of equal values"),
    "m7: the tallest of a level counts finite heights only": (
        check_level_order, "if values[r] > tallest[level]:", "if math.isfinite(values[r]) and values[r] > tallest[level]:", "axis order 'negative heights, an infinite one each way'"),
    "m8: the midpoint 0 of a z-score colour is written in every mode": (
        check_count_range, "0 if diverging and mode in _FALLBACK_MODES else None", "0 if diverging else None", "range 'a z-score colour in density"),
    "m9: 3D bars take no fallback": (
        check_count_range, '_FALLBACK_MODES = ("hist2d", "heatmap", "3d")', '_FALLBACK_MODES = ("hist2d", "heatmap")', "range 'a z-score colour in 3d"),
    "m10: a set order by name ignores the rank's ties (the array order breaks them)": (
        check_level_order, "_compare(name_rank[a], name_rank[b])", "_compare(a, b)", "set order 'by name"),
    "m11: the pair of names is read the old way (the rank reversed)": (
        check_level_order, "_compare(name_rank[a], name_rank[b])", "_compare(-name_rank[a], -name_rank[b])", "set order 'by name"),
}


@pytest.mark.parametrize("name", list(NAMED_MUTATIONS))
def test_a_named_mutation_fails_the_vector_it_is_held_to(name):
    check, old, new, case = NAMED_MUTATIONS[name]
    assert check(ref) is None
    found = check(mutant(old, new))
    assert found is not None and case in found, f"{name}: held to '{case}', got {found}"


@pytest.mark.parametrize("function", list(MUTATIONS))
def test_a_mutation_of_the_function_makes_its_equality_test_fail(function):
    check, old, new = MUTATIONS[function]
    assert check(ref) is None                                           # the function as it is passes
    assert check(mutant(old, new)) is not None, f"{function}: the vectors did not notice `{new}`"


def test_a_mutation_of_density_bandwidth_makes_the_servers_comparison_fail(server):
    cases = density_cases(server)
    assert check_density_bandwidth(ref, cases) is None
    broken = mutant("math.sqrt(ss / (n - 1))", "math.sqrt(ss / n)")
    assert check_density_bandwidth(broken, cases) is not None, "density_bandwidth: ddof 0 went unnoticed"


def test_a_mutation_that_changes_nothing_changes_no_result(server):
    """The negative control of the mutation tests: the harness itself leaves every result as the module has it."""
    unchanged = mutant("FLOOR_STEPS = 1.5", "FLOOR_STEPS = 1.5")
    for check, _, _ in MUTATIONS.values():
        assert check(unchanged) is None
    for check, _, _, _ in NAMED_MUTATIONS.values():
        assert check(unchanged) is None
    assert check_density_bandwidth(unchanged, density_cases(server)) is None


def test_every_function_of_the_module_has_a_mutation():
    tree = ast.parse(COUNTS_PY.read_text())
    public = {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")}
    assert public == set(MUTATIONS) | {"density_bandwidth"}, sorted(public ^ (set(MUTATIONS) | {"density_bandwidth"}))
    assert set(EXPECTED_RULES.values()) <= public
