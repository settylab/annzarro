"""Review probes, tool round 13: the proposal route with a focused cell, and the gene names of the numbers read. Synthetic data only. Local only."""
import json

import pytest

from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import test_review_probe_tool13_mem as mem
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import REAL, store  # noqa: F401  (fixture)
from annzarro.tests.agent.plotspec.test_review_probe_tool11_texts import PLOT
from annzarro.tests.agent.plotspec.test_review_probe_tool12_texts import _get_proposal, _proposal
from annzarro.tests.agent.plotspec.test_review_probe_tool13_mem import small  # noqa: F401  (fixture)

TEXT = f"The focused cell {REAL} is not among the cells shown."


@pytest.mark.parametrize("asked_with_values", [False, True])
def test_probe13_get_proposal_with_a_page_text_naming_the_focused_cell(store, monkeypatch, asked_with_values):
    from annzarro.server.agent import datasets
    doc = cm.panel_set("p", {PLOT: {"id": PLOT, **cm.umap(), "title": "UMAP"}})
    doc["view"]["constants"] = {"focusedCell": REAL}
    ctx, row = _proposal(store, monkeypatch, doc, asked_with_values,
                         {"subset": None, "panels": {PLOT: {"state": "ready", "notices": [{"kind": "focus", "level": "notice", "text": TEXT, "origin": "tag"}]}}})
    monkeypatch.setattr(datasets, "values_allowed", lambda *a, **k: False)
    said = _get_proposal(ctx, row, monkeypatch)
    assert REAL not in json.dumps(said), said["result"]["panels"]


def genes(path, small_path):
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (14 << 30, 14 << 30))
    from annzarro.agent import names_cache
    from annzarro.core import names_gateway
    assert names_cache.names(small_path, "genes")
    with open("/proc/self/clear_refs", "w") as fh:
        fh.write("5")
    base = mem._status("VmRSS")
    try:
        names = names_cache.names(path, "genes")                                  # the call of evaluators/cellgene.py
        said = f"read {len(names)}"
    except names_gateway.NotRead:
        said = "not read"
    except Exception as exc:                                                      # noqa: BLE001
        said = f"raised {type(exc).__name__}"
    return {"peak_added_mb": round(mem._status("VmHWM") - base), "outcome": said}


def test_probe13_the_gene_names_of_the_numbers_are_bounded(small, tmp_path):
    """The ``h5_codes_chunk`` store with its axes swapped: the gene index is the one with the long codes chunk."""
    import h5py
    path = mem._child(f"m.build('h5_codes_chunk', {str(tmp_path)!r})")
    with h5py.File(path, "a") as f:
        f.move("obs", "tmp"), f.move("var", "obs"), f.move("tmp", "var")
    import os, subprocess, sys
    code = f"import json; from annzarro.tests.agent.plotspec import test_review_probe_tool13_more as m; print('RESULT ' + json.dumps(m.genes({path!r}, {small[1]!r})))"
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=600, env=dict(os.environ))
    line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line, p.stderr[-3000:]
    got = json.loads(line[7:])
    assert got["peak_added_mb"] < mem.BOUND, f"GENES13 {got}"
