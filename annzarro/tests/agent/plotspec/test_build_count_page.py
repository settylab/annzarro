"""What the page makes of a stored Count Plot (``normalizeCountPlot`` and ``planGrid`` of static/js/utils/count-plot-model.js, run under node): the
mode it draws, the top-level value it keeps, the inputs it sends in order; and the builder's ``keeps`` of a top-level value's factor held to it.

The page keeps such a value exactly when its factor's source is an object with a non-empty text ``type`` and a non-empty text ``key``, whatever the
type, a panel reference too.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as C

S = C.source
DS = {"name": "count_page", "n_obs": 3000, "n_var": 2}
ABSENT = object()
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
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def binned(key, **binning):
    return {**S(key), "binning": binning}


BX, BY = binned("x", method="equal_width", bins=3), binned("y", method="equal_width", bins=2)
CAT8, SPLIT = binned("int8", method="categories"), S("with_na")
GROUPING = {"id": "cell-grouping-g", "version": 1, "partitionings": [{"source": C.obs("t8")}]}
AXES = {"hist2d": (BX, BY), "heatmap": (S("t12"), S("t9"))}
ODD_MODES = {"null": None, "empty_list": [], "a_list": ["bar"], "five": 5, "true": True, "an_object": {}, "empty_text": "", "BAR": "BAR",
             "Bar_space": "Bar ", "bar_space": " bar", "grid_2d": "2d", "grid_categorical": "categorical", "grid_1d": "1d", "grid_sets": "sets",
             "unknown_text": "stacked", "absent": ABSENT}
SOURCES = {
    "store": {"type": "obs", "key": "t8"}, "cell-group": {"type": "cell-group", "key": "cell-grouping-g"}, "table": {"type": "table", "key": "cell-table-a"},
    "gene-score": {"type": "gene-score", "key": "gene-signature-a"}, "none": {"type": "none", "key": "x"},
    "empty-type": {"type": "", "key": "t8"}, "empty-key": {"type": "obs", "key": ""}, "no-key": {"type": "obs"}, "no-type": {"key": "t8"},
    "number-key": {"type": "obs", "key": 5}, "list-type": {"type": ["obs"], "key": "t8"}, "string": "t8", "null": None, "empty": {},
}


def count(mode, source):
    x, y = AXES[mode]
    return {"version": 1, "mode": mode, "x": x, "y": y, "split": SPLIT, "value": {"kind": "top_level", "factor": {"source": source}}}


def test_the_page_draws_every_odd_stored_mode_as_a_bar():
    """normalizeCountPlot keeps only an exact COUNT_MODES name; no trimming, no case folding."""
    axes = {"version": 1, "x": S("t9"), "y": S("t12"), "split": CAT8}
    answers = page([axes if mode is ABSENT else {**axes, "mode": mode} for mode in ODD_MODES.values()])
    assert [(a["mode"], a["inputs"]) for a in answers] == [("bar", ["x", "split"])] * len(ODD_MODES)


@pytest.mark.parametrize("source", ["cell-group", "table", "gene-score"])
@pytest.mark.parametrize("mode", sorted(AXES))
def test_the_page_keeps_a_top_level_value_whose_factor_names_a_panel(mode, source):
    answer = page([count(mode, SOURCES[source])])[0]
    assert answer["state"] == "ready" and answer["inputs"] == ["x", "y", "factor"], answer
    assert answer["value"]["factor"]["source"] == SOURCES[source]


def test_the_page_drops_a_factor_with_an_empty_type():
    answer = page([count("hist2d", SOURCES["empty-type"])])[0]
    assert answer["value"] is None and answer["inputs"] == ["x", "y", "split"], answer


@pytest.mark.parametrize("name", sorted(SOURCES))
def test_the_builder_records_what_the_page_keeps(name):
    raw = count("hist2d", SOURCES[name])
    kept = page([raw])[0]["value"] is not None
    spec = build(C.panel_set("keeps", {"cell-grouping-g": GROUPING, "cell-count-a": {"id": "cell-count-a", **raw}}, None), dataset=DS)
    node = spec["nodes"].get("cell-count-a#factor:value")
    if node is not None:
        assert node.get("keeps") is kept, (name, node)
    else:
        assert not kept, name
