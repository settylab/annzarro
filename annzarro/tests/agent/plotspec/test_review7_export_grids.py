"""Review round 7, family grids (R6-G2 as fixed at 3f04fae2d: ``_value_kind``, ``_TOP_LEVEL_MODES``, the unknown mode drawn as a bar; G1a whole
float limits; G5 an int too large for a double).

Method as round 6 (test_review6_export_grids.py, whose store and script fixtures this file reuses): build the panel set, export it, run the
script, compare with the product's cell_grid on the inputs the PAGE sends. What the page sends is modelled here from count-plot-model.js at
3f04fae2d: normalizeCountPlot (:213-235, an unknown mode is ``bar``), normalizeValue (:173-191: a value that is no object or of an unknown kind
is dropped; a bare ``{kind: 'count'}`` is dropped; a ``top_level`` whose factor the page cannot read is dropped), splitUsed (:390-393), and planGrid
(:525-526: the factor only in TOP_LEVEL_MODES). A ``test_finding_*`` test holds the page's or the product's behaviour; a failure is a finding.
"""
import json

import numpy as np
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.adapters import bins as B
from annzarro.agent.plotspec.adapters import groups as G
from annzarro.agent.plotspec.build import build
from annzarro.core import binning as core_binning
from annzarro.core import cost_limits
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_review6_export_grids import (  # noqa: F401  (fixtures)
    BX, BY, CAT8, DS, WIRE, binned, count, counts_of, grid, path, same, script)

S = C.source
O = C.obs

# --- the page's model, from count-plot-model.js --------------------------------------------------------------------------------------------

READS = {"bar": ("x", "split"), "pie": ("x",), "histogram": ("x", "split"), "density": ("x", "split"), "hist2d": ("x", "y", "split"),
         "density2d": ("x", "y", "split"), "heatmap": ("x", "y")}
TOP_LEVEL_MODES = ("hist2d", "heatmap")
VALUE_KINDS = ("count", "share", "measure", "top_level")


def page_value(raw, mode):
    """normalizeValue: the value the page keeps, or None."""
    if not isinstance(raw, dict) or raw.get("kind") not in VALUE_KINDS:
        return None
    if raw["kind"] == "count" and len(raw) == 1 and mode != "upset":
        return None
    if raw["kind"] == "top_level" and not (isinstance(raw.get("factor"), dict) and isinstance(raw["factor"].get("source"), dict)):
        return None
    return raw


def page_sends(mode, cfg):
    """The partitionings planGrid sends, in order."""
    mode = mode if mode in READS or mode in ("venn", "upset") else "bar"
    value = page_value(cfg.get("value"), mode)
    split_used = "split" in READS[mode] and (mode != "hist2d" or value is None or value["kind"] == "count")
    sent = [cfg[k] for k in ("x", "y", "split") if k in READS[mode] and cfg.get(k) and (k != "split" or split_used)]
    if value is not None and value["kind"] == "top_level" and mode in TOP_LEVEL_MODES:
        sent.append(value["factor"])
    return mode, sent


MEASURE = {"source": O("x"), "stat": "mean"}
TOP = {"kind": "top_level", "factor": S("t8")}
VALUES = {
    "none": None,
    "count_bare": {"kind": "count"},
    "count_of_row": {"kind": "count", "of": "row"},
    **{f"share_of_{of}": {"kind": "share", "of": of} for of in ("all", "x", "split", "row", "column", "total")},
    "share": {"kind": "share"},
    "share_of_a_bad_base": {"kind": "share", "of": "nope"},
    "measure": {"kind": "measure"},
    "top_level": TOP,
    "an_unknown_kind": {"kind": "bogus"},
    "a_value_that_is_text": "share",
    "top_level_with_a_factor_that_is_a_number": {"kind": "top_level", "factor": 5},
    "top_level_with_no_factor": {"kind": "top_level"},
}
AXES = {
    "bar": {"x": S("t12"), "y": BY, "split": CAT8}, "pie": {"x": S("t12"), "y": BY, "split": CAT8},
    "heatmap": {"x": S("t12"), "y": BY, "split": CAT8},
    "histogram": {"x": BX, "y": BY, "split": CAT8}, "density": {"x": BX, "y": BY, "split": CAT8},
    "hist2d": {"x": BX, "y": BY, "split": CAT8}, "density2d": {"x": BX, "y": BY, "split": CAT8},
}


def check_against_page(script, path, mode, axes, value, stored_mode=None):
    cfg = {**axes, **({"value": value} if value is not None else {})}
    drawn, sent = page_sends(stored_mode if stored_mode is not None else mode, cfg)
    product = grid(path, WIRE[drawn], sent)
    assert product is not None, "the product refuses the page's request"
    numbers, done = script(count(mode if stored_mode is None else stored_mode, value=value,
                                 measure=MEASURE if isinstance(value, dict) and value.get("kind") == "measure" else None, **axes))
    mine = counts_of(numbers)
    assert mine is not None, "not computed where the page computes: " + (done.stdout + done.stderr)[-400:]
    assert mine["shape"] == [len(a["levels"]) for a in product.axes], (mine["shape"], [len(a["levels"]) for a in product.axes])
    assert mine["counts"] == np.asarray(product.counts).ravel().tolist()


@needs_run
@pytest.mark.parametrize("value", sorted(VALUES))
@pytest.mark.parametrize("mode", sorted(AXES))
def test_finding_every_mode_and_value_counts_the_inputs_the_page_sends(mode, value, script, path):
    """Stored x, y and split (8 levels) in every mode, under every value kind."""
    check_against_page(script, path, mode, AXES[mode], VALUES[value])


# --- stored modes the page does not know ----------------------------------------------------------------------------------------------------

ODD_MODES = {"null": None, "2d": "2d", "categorical": "categorical", "1d": "1d", "sets": "sets", "Bar": "Bar", "empty": "", "a_number": 1,
             "a_list": ["bar"]}


@needs_run
@pytest.mark.parametrize("which", sorted(ODD_MODES))
def test_finding_a_stored_mode_the_page_does_not_know_is_counted_as_a_bar(which, script, path):
    """normalizeCountPlot: a mode outside COUNT_MODES (null included: ``raw.mode !== undefined``) is reported and drawn as a bar: x and split."""
    axes = {"x": S("t9"), "y": S("t12"), "split": CAT8}
    product = grid(path, "categorical", [axes["x"], axes["split"]])
    cfg = {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": ODD_MODES[which], **axes}}
    numbers, done = script(cfg)
    mine = counts_of(numbers)
    assert mine is not None, "not computed where the page draws a bar: " + (done.stdout + done.stderr)[-400:]
    same(mine, product, done)


@needs_run
def test_a_count_plot_with_no_mode_is_a_bar(script, path):
    axes = {"x": S("t9"), "y": S("t12"), "split": CAT8}
    numbers, done = script({"cell-count-a": {"id": "cell-count-a", "version": 1, **axes}})
    same(counts_of(numbers), grid(path, "categorical", [axes["x"], axes["split"]]), done)


# --- the value of another panel -------------------------------------------------------------------------------------------------------------

@needs_run
def test_two_hist2d_panels_each_read_their_own_value(script, path):
    """Panel a shows counts (its split is sent), panel b a share (its split is not)."""
    axes = {"x": BX, "y": BY, "split": CAT8}
    cfgs = {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "hist2d", **axes},
            "cell-count-b": {"id": "cell-count-b", "version": 1, "mode": "hist2d", "value": {"kind": "share"}, **axes}}
    numbers, done = script(cfgs)
    same(numbers.get("cell-count-a#counts"), grid(path, "2d", [BX, BY, CAT8]), done)
    same(numbers.get("cell-count-b#counts"), grid(path, "2d", [BX, BY]), done)


def test_a_node_with_no_panel_reads_no_other_panels_value():
    nodes = {"p#color": {"panel": "p", "steps": [{"rule": "count.range@1", "kind": "share"}]}, "q": {"steps": []}}
    assert G._value_kind({"node": {}, "spec": {"nodes": nodes}}) is None
    assert G._value_kind({"node": {"panel": "p"}, "spec": {"nodes": nodes}}) == "share"


# --- venn / upset ---------------------------------------------------------------------------------------------------------------------------

@needs_run
@pytest.mark.parametrize("mode", ["venn", "upset"])
def test_finding_a_sets_mode_with_a_stored_number_axis_names_no_axis_stop(mode, script, path):
    """A venn/upset reads sets; a stored x it keeps for other modes (an unbinned number) must not stop the counts under an axis's name."""
    cfg = {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": mode, "x": S("x"), "split": S("t12"),
                            "sets": [{"source": O("t8"), "member": {"levels": ["c:k1"]}}, {"source": O("t9"), "member": {"levels": ["c:n1"]}}]}}
    numbers, done = script(cfg)
    said = done.stdout + done.stderr
    assert counts_of(numbers) is None
    assert "NoDefaultBinning" not in said and "TooManyLevels" not in said, said[-600:]


# --- G1a: whole-float limits ----------------------------------------------------------------------------------------------------------------

R7_G4 = pytest.mark.xfail(strict=True, reason="R7-G4, latent: no caller passes site=; the script holds a site limit to > 0, the product check to its bounds. "
                                              "Open in the lane report.")
#: the limit values the product check refuses for being out of its bounds (the script takes any whole number above 0): only these are R7-G4
OUT_OF_BOUNDS = {("grid_2d_split", 1e3), ("grid_2d_split", float(2 ** 53)), ("grid_2d_split", 1000), ("grid_2d_split", 10 ** 9),
                 ("grid_categorical_levels", float(2 ** 53)), ("grid_categorical_levels", 10 ** 9),
                 ("groups", float(2 ** 53)), ("groups", 10 ** 9), ("groups", 1)}
SITE_LIMITS = [pytest.param(name, given, marks=[R7_G4] if (name, given) in OUT_OF_BOUNDS and given is not True else [])   # True == 1 in a set
               for name in ("grid_2d_split", "grid_categorical_levels", "groups")
               for given in (8.0, 2.0, 3.0, 1e3, float(2 ** 53), 7.5, True, -1.0, 1000, 10 ** 9, 1, 0.5)]


@pytest.mark.parametrize("name,given", SITE_LIMITS)
def test_finding_the_script_applies_a_site_limit_exactly_when_the_product_check_accepts_it(name, given):
    """cost_limits.check accepts a whole number within the limit's bounds (minimum..maximum); otherwise the site is invalid."""
    accepted = cost_limits.check({name: given}) == []
    ctx = {"limits": {name: given}}
    mode = "2d" if name == "grid_2d_split" else "categorical"
    default = cost_limits.COST_LIMITS[name].default
    got = G._limit(ctx, name, default)
    if accepted:
        assert got == int(given)
    else:
        assert got == default, (given, got)


@pytest.mark.parametrize("given,expect", [(8.0, 8), (500.0, 500), (7.5, 1000), (True, 1000), (-1.0, 1000), pytest.param(1.0, 1000, marks=R7_G4)])
def test_a_whole_float_groups_limit_holds_the_bin_nodes_too(given, expect):
    """bins._max_bins of a node with a grouping consumer: min(1000, groups); groups 1 is below the product's minimum 2 (check refuses)."""
    spec = {"nodes": {"b": {"inputs": []}, "g": {"inputs": ["b"], "steps": [{"rule": "groups.build@1"}]}}}
    assert B._max_bins({"spec": spec, "node_id": "b", "limits": {"groups": given}}) == expect


@pytest.mark.parametrize("given,kept", [(8.0, 8), (2.0, 2), (7.5, None), (True, None), (-1.0, None)])
def test_full_script_keeps_a_whole_float_limit(given, kept, monkeypatch):
    from annzarro.agent.plotspec import export
    seen = {}
    real = export.script
    monkeypatch.setattr(export, "script", lambda *a, **k: seen.update(k) or real(*a, **k))
    spec = build(C.panel_set("rv7", count("hist2d", x=BX, y=BY), None), dataset=DS)
    adapters.full_script(spec, limit=10 ** 8, site={"limits": {"grid_2d_split": given}})
    assert seen["limits"].get("grid_2d_split") == kept and type(seen["limits"].get("grid_2d_split")) is (int if kept else type(None))


@needs_run
@pytest.mark.parametrize("split,computes", [(8.0, False), (9.0, True), (2.0, False)])
def test_a_whole_float_2d_split_holds_the_top_level_factor_as_the_product(split, computes, script, path):
    factor = S("int9", method="categories")
    product = grid(path, "2d", [BX, BY, factor], grid_2d_split=int(split))
    assert (product is not None) == computes
    numbers, done = script(count("hist2d", value={"kind": "top_level", "factor": factor}, x=BX, y=BY), site={"limits": {"grid_2d_split": split}})
    if computes:
        same(counts_of(numbers), product, done)
    else:
        assert counts_of(numbers) is None, counts_of(numbers)["shape"]


# --- G5: an int too large for a double ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [10 ** 400, -10 ** 400, 1e308 * 10, float("nan")])
def test_the_product_and_the_reference_refuse_a_threshold_too_large_as_bad_number(bad):
    from annzarro.agent.plotspec.reference import bins as RB
    with pytest.raises(core_binning.BinningError) as caught:
        core_binning._finite_number(bad, "thresholds")
    assert caught.value.reason == "bad_number"
    with pytest.raises(ValueError, match="bad_number"):
        RB._finite_number(bad, "thresholds")


@needs_run
@pytest.mark.parametrize("bad", [10 ** 400, -10 ** 400], ids=["plus", "minus"])
def test_finding_a_threshold_too_large_for_a_double_is_the_stop_bad_number(bad, script, path):
    axes = {"x": BX, "split": binned("y", method="manual", thresholds=[0.5, bad, 1.5])}
    try:
        product = grid(path, "1d", [axes["x"], axes["split"]])
    except core_binning.BinningError as error:
        assert error.reason == "bad_number"
        product = None
    assert product is None
    numbers, done = script(count("histogram", **axes))
    said = done.stdout + done.stderr
    assert counts_of(numbers) is None
    assert "BadNumber" in said and "OverflowError" not in said, said[-600:]


def test_a_json_text_of_10_to_400_reads_as_an_int():
    """What a document can carry: Python's json keeps 10**400 as an int; the page's JSON.parse reads it as Infinity."""
    assert json.loads(json.dumps({"t": [10 ** 400]}))["t"][0] == 10 ** 400


@needs_run
def test_a_null_value_on_a_hist2d_keeps_the_split(script, path):
    """normalizeValue(null): bad_value, dropped; the split is sent."""
    axes = {"x": BX, "y": BY, "split": CAT8}
    numbers, done = script({"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "hist2d", "value": None, **axes}})
    same(counts_of(numbers), grid(path, "2d", [BX, BY, CAT8]), done)


@needs_run
def test_a_null_split_on_a_bar_is_no_axis(script, path):
    """normalizeInput(null): bad_input, dropped."""
    numbers, done = script({"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": S("t9"), "split": None}})
    same(counts_of(numbers), grid(path, "categorical", [S("t9")]), done)
