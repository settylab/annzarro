"""Review round 4 of M3b lane 10 (numbers): B-R1 on degenerate edges, -inf, log, manual and categories, against the engine's own axis counters;
M-a under Log; NOTE 2's narrowed refusal with stored limits; m-b on one-element arrays of booleans.

Grid expectations come from the product's engine (cell_grid's reply for the axis: ``n_outside`` [below, above], ``n_no_level``), captured
while the evaluator computes the same panel. Colour expectations come from array-stats.js lockedColorRange run under node.
"""
import dataclasses
import json
import math

import numpy as np
import pytest

from annzarro.agent.plotspec.evaluators import _grids_context as gc
from annzarro.agent.plotspec.evaluators import cellplot
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_review3_cellplot import _node, _static, _range, _range_doc, _col


def _extra_columns(n, rng):
    degen = np.full(n, 5.0)
    degen[:30] = np.nan
    degen[30:34] = np.inf
    degen[34:36] = -np.inf
    negs = rng.normal(0.0, 10.0, n)
    negs[:20] = np.nan
    negs[20:23] = np.inf
    negs[23:25] = -np.inf
    return rng.permutation(degen), rng.permutation(negs)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = st.build_data(st.SEED)
    obs = base.obs.copy()
    obs["degen"], obs["negs"] = _extra_columns(len(obs), np.random.default_rng(7))
    data = dataclasses.replace(base, obs=obs) if dataclasses.is_dataclass(base) else st.PlotData(obs, base.x, base.counts, base.obsm)
    path = st._write_store(tmp_path_factory.mktemp("review4") / "store.zarr", "csc", data)
    return data, path


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review4_plain") / "store.zarr")


def _with_engine(monkeypatch):
    grids = []
    real = gc._compute

    def wrapped(ctx, panel):
        g = real(ctx, panel)
        grids.append(g)
        return g
    monkeypatch.setattr(gc, "_compute", wrapped)
    return grids


def _axis_info(a):
    return a if isinstance(a, dict) else dataclasses.asdict(a)


CASES = [
    ("degen", {"method": "equal_width", "bins": 4, "outside": "exclude"}),
    ("degen", {"method": "equal_count", "outside": "exclude"}),
    ("degen", {"method": "log", "bins": 4, "outside": "exclude"}),
    ("degen", {"method": "equal_width", "bins": 4, "outside": "clamp"}),
    ("negs", {"method": "equal_width", "bins": 4, "outside": "exclude"}),
    ("negs", {"method": "equal_count", "outside": "exclude"}),
    ("negs", {"method": "log", "bins": 4, "outside": "exclude"}),
    ("negs", {"method": "log", "bins": 4, "outside": "clamp"}),
    ("negs", {"method": "manual", "thresholds": [-5, 0, 5], "outside": "exclude"}),
    ("negs", {"method": "manual", "thresholds": [-5, 0, 5]}),
    ("negs", {"method": "equal_width", "bins": 4, "range": [-5, 5], "outside": "exclude"}),
    ("degen", {"method": "categories"}),
]


@pytest.mark.parametrize("col,binning", CASES, ids=[f"{c}-{json.dumps(b, sort_keys=True)}" for c, b in CASES])
def test_bin_counters_match_the_engines_axis(built, monkeypatch, col, binning):
    data, path = built
    v = data.obs[col].to_numpy(dtype=np.float64)
    grids = _with_engine(monkeypatch)
    doc = cs.panel_set("review4", {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": {"source": cs.obs(col), "binning": binning}}})
    a = nh.run(doc, path, strict=False)
    rule = f"bin.{binning['method']}"
    made = (nh.holder(a, "cell-count-a#factor:x").get("numbers") or {})
    key = next((k for k in made if k.partition("@")[0] == rule), None)
    assert key is not None, sorted(made)
    got = {k: made[key][k].get("value") for k in made[key]}
    by = {k: made[key][k].get("by") for k in made[key]}
    nan, pinf, ninf = int(np.isnan(v).sum()), int(np.isposinf(v).sum()), int(np.isneginf(v).sum())
    nonpos = int((np.isfinite(v) & (v <= 0)).sum())
    if not grids:
        diag = dict(got=got, by=by, nan=nan, pinf=pinf, ninf=ninf, nonpos=nonpos)
        assert by.get("n_no_value") != "server" or got["n_no_value"] == nan + pinf + ninf, json.dumps(diag, default=str)
        pytest.skip(f"no grid: {diag}")
    ax = _axis_info(grids[-1].axes[0])
    counts = np.asarray(grids[-1].counts).ravel().tolist()
    diag = dict(got=got, by=by, engine={k: ax.get(k) for k in ("n_outside", "n_no_level", "n_left_out", "n_no_value", "n_not_positive", "n_clamped",
                                                              "degenerate", "n_bins")}, info_keys=sorted(ax),
                levels=(ax.get("levels") or [])[-2:], counts=counts, nan=nan, pinf=pinf, ninf=ninf, nonpos=nonpos)
    n = len(v)
    if binning.get("outside") == "exclude" and by.get("n_above") == "server":
        assert got["n_above"] == ax["n_outside"][1] and got["n_below"] == ax["n_outside"][0], json.dumps(diag, default=str)
    assert ax["levels"][-1] == "@na", json.dumps(diag, default=str)      # `rest` keeps an @na bar under either `outside`
    if by.get("n_no_value") == "server":
        assert got["n_no_value"] == counts[-1], json.dumps(diag, default=str)     # the @na bar the page draws
    if by.get("n_above") == "server":
        exclude = binning.get("outside") == "exclude"
        assert [got["n_below"], got["n_above"]] == (ax["n_outside"] if exclude else [got["n_below"], got["n_above"]]), json.dumps(diag, default=str)
        assert not exclude or sum(counts) + sum(ax["n_outside"]) == n, json.dumps(diag, default=str)


# ------------------------------------------------------------------------------------------------ M-a under Log, NOTE 2 with stored limits

def _locked_js(limits, log, centred, floor, top):
    script = (f"import {{ lockedColorRange }} from {json.dumps(_static('utils/array-stats.js'))};\n"
              f"const r = lockedColorRange({json.dumps(limits)}, {{ log: {json.dumps(log)}, centred: {json.dumps(centred)}, floor: {floor!r}, top: {top!r} }});\n"
              "console.log(JSON.stringify([r.min, r.max]));\n")
    return _node(script)


def _vals(answer):
    lo, hi = _range(answer)
    return lo, hi


@pytest.mark.parametrize("centred", [False, True])
def test_log_locked_limits_in_data_units(path, data_plain, centred):
    c = _col(data_plain, "measure")
    pos = c[np.isfinite(c) & (c > 0)]
    floor = math.log10(float(pos.min()))
    top = math.log10(float(pos.max()))
    page = _locked_js([25.0, 60.0], True, centred, floor, top)
    answer = nh.run(_range_doc("measure", table=False, lockColorRange=True, centeringActive=centred, colorMin=25.0, colorMax=60.0,
                               colorRangeUnits="data", colorLockedLimits=[25.0, 60.0], color={"type": "obs", "key": "measure", "log": True}), path,
                    strict=False)
    lo, hi = _vals(answer)
    print("LOG", centred, page, lo, hi)
    assert lo.get("by") == "server" and hi.get("by") == "server", (lo, hi)
    assert abs(lo["value"] - page[0]) < 1e-5 and abs(hi["value"] - page[1]) < 1e-5, (page, lo, hi)


@pytest.fixture(scope="module")
def data_plain():
    return st.make_data(st.SEED)


@pytest.mark.parametrize("centred,limits,cmin,cmax", [
    (True, [-2.0, 0.5], None, None),
    (True, [-2.0, 0.5], -1.0, 1.0),
    (False, [-0.5, 2.0], -0.5, 2.0),
    (False, [-0.5, 2.0], -1.0, 1.0),
    (True, None, -0.5, 2.0),
])
def test_note2_narrowed_refusal_equals_the_page(path, data_plain, centred, limits, cmin, cmax):
    """Hide outliers, a table without remove, locked: two typed bounds give a range that does not read the data."""
    c = _col(data_plain, "signed")
    eff = limits if limits is not None else [cmin, cmax]
    page = _locked_js(eff, False, centred, float(np.nanmin(c)), float(np.nanmax(c)))
    extra = {"colorLockedLimits": limits} if limits is not None else {}
    bounds = {k: v for k, v in (("colorMin", cmin), ("colorMax", cmax)) if v is not None}
    answer = nh.run(_range_doc("signed", hideOutliers=True, lockColorRange=True, centeringActive=centred, **bounds, **extra), path, strict=False)
    lo, hi = _vals(answer)
    print("NOTE2", centred, limits, cmin, cmax, page, lo, hi)
    assert lo.get("by") == "server" and hi.get("by") == "server", (lo, hi)
    assert abs(lo["value"] - page[0]) < 1e-6 and abs(hi["value"] - page[1]) < 1e-6, (page, lo, hi)


def test_locked_limits_with_a_null_bound_centred(path, data_plain):
    c = _col(data_plain, "signed")
    f = c[np.isfinite(c)]
    page = _locked_js([None, 0.5], False, True, float(f.min()), float(f.max()))
    answer = nh.run(_range_doc("signed", table=False, lockColorRange=True, centeringActive=True, colorMin=-1.0, colorMax=1.0,
                               colorLockedLimits=[None, 0.5]), path, strict=False)
    lo, hi = _vals(answer)
    print("NULLBOUND", page, lo, hi)
    assert abs(lo["value"] - page[0]) < 1e-5 and abs(hi["value"] - page[1]) < 1e-5, (page, lo, hi)


# ------------------------------------------------------------------------------------------------ m-b

@pytest.mark.parametrize("value", [[True], [False], [[True]], [[False]], [[None]]], ids=["[true]", "[false]", "[[true]]", "[[false]]", "[[null]]"])
def test_mb_one_element_array_of_a_boolean(value):
    """Number([true]) is Number("true"), NaN; `[true] >= 0` is false, so the page keeps 1,000,000."""
    script = (f"import {{ largeThreshold }} from {json.dumps(_static('panels/plot-utilities/large-plot-controls.js'))};\n"
              f"const v = {json.dumps(value)}; const D = {{ LARGE_PLOT_POINTS: 1000000 }};\n"
              "if (v !== null && v >= 0) D.LARGE_PLOT_POINTS = Number(v);\n"
              "console.log(JSON.stringify(largeThreshold(D)));\n")
    page = _node(script)

    class Ctx:
        site = {"large_plot_points": value}
    assert cellplot._large_points(Ctx()) == page
