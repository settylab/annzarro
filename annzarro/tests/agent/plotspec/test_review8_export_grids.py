"""Review round 8, family grids (G7/G3 stored modes, G8 values the page drops, as fixed at 48f3ddc35: groups.py ``grid_counts`` :298-309 and
``_value_kind`` :242-249).

The page side is the page's own code, run under node: ``normalizeCountPlot`` and ``planGrid`` of static/js/utils/count-plot-model.js (the mode
it draws, the inputs it sends, in order). The export side is the builder, ``adapters.full_script`` and the script run on a store written in the
test (the store and script fixtures of test_review6_export_grids.py). The product side is core cell_grid on the inputs the page sends. A
``test_finding_*`` test holds the page's or the product's behaviour; a failure is a finding.
"""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent.plotspec.adapters import groups as G
from annzarro.tests.agent.plotspec import cases as C
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_review6_export_grids import (  # noqa: F401  (fixtures)
    BX, BY, CAT8, WIRE, counts_of, grid, path, same, script)

S = C.source
O = C.obs
MODEL_JS = Path(__file__).resolve().parents[4] / "static" / "js" / "utils" / "count-plot-model.js"

NODE_SCRIPT = """
import { normalizeCountPlot, planGrid } from %s;
const raws = JSON.parse(await new Promise(r => { let s = ''; process.stdin.on('data', d => s += d).on('end', () => r(s)); }));
const ctx = { isNumeric: (s) => s && (s.key === 'x' || s.key === 'y'), levelCount: (p) => ({ t12: 12, t9: 9, t8: 8, int8: 8 })[p.source.key] ?? null };
console.log(JSON.stringify(raws.map(raw => {
  const { config } = normalizeCountPlot(raw);
  const plan = planGrid(config, ctx);
  return { mode: config.mode, value: config.value === undefined ? null : config.value, state: plan.state,
           inputs: plan.inputs ? plan.inputs.map(i => i.input) : null };
})));
"""


def page(raws):
    """What the page makes of each stored config: its mode, value, plan state and the inputs it sends, in order."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed: the page's count-plot-model.js cannot run")
    done = subprocess.run(["node", "--input-type=module", "-e", NODE_SCRIPT % json.dumps(MODEL_JS.as_uri())], input=json.dumps(raws),
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def partitionings(raw, inputs):
    return [raw["value"]["factor"] if i == "factor" else raw[i] for i in inputs]


ABSENT = object()


def panel(mode, **rest):
    cfg = {"id": "cell-count-a", "version": 1, **rest}
    if mode is not ABSENT:
        cfg["mode"] = mode
    return cfg


def check(script, path, cfg):
    """The script's counts of ``cfg`` are the product's grid of the inputs the page sends; the page's plan must be ready."""
    raw = {k: v for k, v in cfg.items() if k != "id"}
    answer = page([raw])[0]
    assert answer["state"] == "ready", answer
    product = grid(path, WIRE[answer["mode"]], partitionings(raw, answer["inputs"]))
    assert product is not None, "the product refuses the page's request"
    numbers, done = script({"cell-count-a": cfg})
    same(counts_of(numbers), product, done)
    return answer


# --- G7 / G3: stored modes ------------------------------------------------------------------------------------------------------------------

ODD_MODES = {"null": None, "empty_list": [], "a_list": ["bar"], "five": 5, "true": True, "an_object": {}, "empty_text": "", "BAR": "BAR",
             "Bar_space": "Bar ", "bar_space": " bar", "grid_2d": "2d", "grid_categorical": "categorical", "grid_1d": "1d", "grid_sets": "sets",
             "unknown_text": "stacked", "absent": ABSENT}
AXES_ODD = {"x": S("t9"), "y": S("t12"), "split": CAT8}
AXES = {
    "bar": {"x": S("t12"), "y": BY, "split": CAT8}, "pie": {"x": S("t12"), "y": BY, "split": CAT8},
    "heatmap": {"x": S("t12"), "y": S("t9"), "split": CAT8},
    "histogram": {"x": BX, "y": BY, "split": CAT8}, "density": {"x": BX, "y": BY, "split": CAT8},
    "hist2d": {"x": BX, "y": BY, "split": CAT8}, "density2d": {"x": BX, "y": BY, "split": CAT8},
}


def test_the_page_draws_every_odd_stored_mode_as_a_bar():
    """Control on the page model: normalizeCountPlot keeps only an exact COUNT_MODES name; no trimming, no case folding."""
    raws = [{k: v for k, v in panel(m, **AXES_ODD).items() if k != "id"} for m in ODD_MODES.values()]
    assert [a["mode"] for a in page(raws)] == ["bar"] * len(raws)
    assert [a["inputs"] for a in page(raws)] == [["x", "split"]] * len(raws)


def _export_mode(step, aspects):
    """The grid mode and the inputs grid_counts hands the reference, with a recording stand-in for cell_grid."""
    seen = {}

    def record(codes, levels, **kwargs):
        seen.update(n=len(codes), kwargs=kwargs)
        return {"counts": [], "shape": []}
    two = {"codes": np.array([0, 1, 0]), "levels": ["a", "b"]}
    G.grid_counts(record, None, step, [two] * len(aspects), {"aspects": aspects, "node": {}, "spec": {}})
    return seen


R8_G2 = pytest.mark.xfail(strict=True, reason="R8-G2, unreachable: the builder always writes the mode key (0 of 64 corpus steps lack it), and the adapter unit tests "
                                              "(test_adapters_groups.py) pin an absent key as reading every input. Open in the lane report.")


@pytest.mark.parametrize("which", [pytest.param(k, marks=[R8_G2]) if k == "absent" else k for k in sorted(ODD_MODES)])
def test_finding_grid_counts_reads_an_odd_stored_mode_as_the_pages_bar(which):
    """grid_counts on a step whose mode is ``which`` (ABSENT: no key): a categorical grid of x and split, as the page's default bar."""
    step = {"rule": "grid.counts@1"} if ODD_MODES[which] is ABSENT else {"rule": "grid.counts@1", "mode": ODD_MODES[which]}
    seen = _export_mode(step, ["factor:x", "factor:y", "factor:split"])
    assert seen["n"] == 2 and seen["kwargs"].get("mode", "categorical") == "categorical", seen


@needs_run
@pytest.mark.parametrize("which", sorted(k for k in ODD_MODES if k != "absent"))
def test_finding_a_stored_odd_mode_counts_what_the_page_sends(which, script, path):
    check(script, path, panel(ODD_MODES[which], **AXES_ODD))


@needs_run
def test_a_count_plot_with_no_mode_counts_what_the_page_sends(script, path):
    assert check(script, path, panel(ABSENT, **AXES_ODD))["inputs"] == ["x", "split"]


@needs_run
@pytest.mark.parametrize("mode", sorted(AXES))
def test_every_page_mode_counts_what_the_page_sends(mode, script, path):
    check(script, path, panel(mode, **AXES[mode]))


# --- G8: values -----------------------------------------------------------------------------------------------------------------------------

MEASURE = {"source": O("x"), "stat": "mean"}
VALUES = {
    "top_level_valid": {"kind": "top_level", "factor": S("t8")},
    "top_level_factor_empty_object": {"kind": "top_level", "factor": {}},
    "top_level_factor_bad_source_type": {"kind": "top_level", "factor": {"source": {"type": "nope"}}},
    "top_level_factor_source_null": {"kind": "top_level", "factor": {"source": None}},
    "top_level_factor_text": {"kind": "top_level", "factor": "t8"},
    "top_level_factor_null": {"kind": "top_level", "factor": None},
    "top_level_factor_list": {"kind": "top_level", "factor": [S("t8")]},
    "share_bad_of": {"kind": "share", "of": 5},
    "share_of_null": {"kind": "share", "of": None},
    "measure_with_no_measure": {"kind": "measure"},
    "count_with_extra": {"kind": "count", "of": "row"},
    "kind_Share": {"kind": "Share"},
    "kind_null": {"kind": None},
    "no_kind": {"of": "all"},
    "a_list": [{"kind": "share"}],
}


@needs_run
@pytest.mark.parametrize("value", sorted(VALUES))
@pytest.mark.parametrize("mode", ["hist2d", "heatmap"])
def test_finding_a_value_counts_what_the_page_sends(mode, value, script, path):
    extra = {"measure": MEASURE} if value != "measure_with_no_measure" and isinstance(VALUES[value], dict) and VALUES[value].get("kind") == "measure" else {}
    check(script, path, panel(mode, value=VALUES[value], **AXES[mode], **extra))


@needs_run
def test_finding_two_panels_one_with_a_dropped_top_level_value(script, path):
    """Panel a: top_level whose factor the page cannot read (dropped: split sent). Panel b: a valid top_level (split not sent, factor sent)."""
    a = panel("hist2d", value={"kind": "top_level", "factor": {}}, **AXES["hist2d"])
    b = {**panel("hist2d", value={"kind": "top_level", "factor": S("t8")}, **AXES["hist2d"]), "id": "cell-count-b"}
    numbers, done = script({"cell-count-a": a, "cell-count-b": b})
    same(numbers.get("cell-count-b#counts"), grid(path, "2d", [BX, BY, S("t8")]), done)
    same(numbers.get("cell-count-a#counts"), grid(path, "2d", [BX, BY, CAT8]), done)


def test_value_kind_reads_top_level_only_with_its_own_factor_input():
    nodes = {"p#color": {"panel": "p", "steps": [{"rule": "count.range@1", "kind": "top_level"}]}}
    ctx = {"node": {"panel": "p"}, "spec": {"nodes": nodes}}
    assert G._value_kind({**ctx, "aspects": ["factor:x", "factor:y", "factor:split"]}) is None
    assert G._value_kind({**ctx, "aspects": ["factor:x", "factor:y", "factor:value"]}) == "top_level"
    assert G._value_kind({**ctx, "node": {}, "aspects": ["factor:value"]}) is None
    for kind in ("count", "bogus", None, "Share"):
        nodes["p#color"]["steps"][0]["kind"] = kind
        assert G._value_kind({**ctx, "aspects": ["factor:value"]}) is None, kind
