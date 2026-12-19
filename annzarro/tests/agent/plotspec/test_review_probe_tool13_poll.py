"""Review probe, tool round 13, question 4: what ``renders.at_read`` costs a poll. ``told.shown_of``'s work (``check.stored_redaction``) three times in one
process, on the largest kept set (2,900,000 cells) and on stores whose names read ends in the fallback (None is not kept, so each poll reads again)."""
import json
import os
import subprocess
import sys

import pytest

from annzarro.tests.agent.plotspec import test_review_probe_tool12_mem as mem12

CASES = {"kept_2p9m": ("b62", 2_900_000, "plain", 100_000, "default", 2, None),
         "fallback_gzip_one_chunk_2m": ("pre80_20", 2_000_000, "plain", 2_000_000, "gzip", 2, "gzip2"),
         "fallback_h5ad_fixed_S65536": mem12.DEFECTS["h5ad_fixed_S65536_first_slice"]}


def timed(folder):
    import time
    from annzarro.agent import check, names_cache
    big = os.path.join(folder, "big")
    path = next(os.path.join(big, n) for n in ("plot.zarr", "plot.h5ad") if os.path.exists(os.path.join(big, n)))
    doc = {"name": "p", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-a"}], "panelConfigs": {"cell-plot-a": {"title": "Around a cell"}}}}}
    out = []
    for _ in range(4):
        t = time.perf_counter()
        check.stored_redaction(path, doc)
        out.append(round(time.perf_counter() - t, 3))
    return {"polls_s": out, "kept_sets": len(names_cache._entries)}


@pytest.mark.parametrize("case", list(CASES))
def test_probe13_a_poll_is_cheap_after_the_first(case, tmp_path_factory):
    folder = tmp_path_factory.mktemp("poll13")
    mem12._build_store12(folder, *CASES[case])
    code = ("import json,sys; from annzarro.tests.agent.plotspec import test_review_probe_tool13_poll as m; print('RESULT ' + json.dumps(m.timed(sys.argv[1])))")
    p = subprocess.run([sys.executable, "-c", code, str(folder)], capture_output=True, text=True, timeout=1500, env=dict(os.environ))
    line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line, p.stderr[-3000:]
    got = json.loads(line[7:])
    print(f"\nPOLL13 {case} {got}")
    assert max(got["polls_s"][1:]) < 0.5, f"POLL13 {case} {got}: a wait polls every 0.5 s"
