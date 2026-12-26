"""``annzarro export`` when a plot's computation asks first (above ``limits.ask_first_s``): the command does not start it, with or
without ``--yes``. That plot fails at once with the page's words, no file is written, and nothing tells the user that --yes helps. The
same when the question stands upstream, at the score a table's filter reads, with a grouping of the table between it and the plot, and when
the plot can be drawn without the answer (a Cell Plot without the colour of its grouping). A question that only the hover asks holds no
figure back: the file is written.

Real command, real server, real browser; skipped without a browser unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import subprocess
import sys
import time

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro.tests.integration import present_state as ps  # noqa: E402

TIMEOUT = 120


def export(tmp_path, document, panel, *extra):
    """The command's end where every computation asks first: what `subprocess.run` gives, and the folder of the files."""
    store = ps.write_store(tmp_path / "cells.zarr")
    (tmp_path / "set.json").write_text(json.dumps(document))
    (tmp_path / "site.yaml").write_text("limits:\n  ask_first_s: 0\n")
    out = tmp_path / "out"
    out.mkdir()
    done = subprocess.run([sys.executable, "-m", "annzarro.cli", "export", str(store), "--panel-set", str(tmp_path / "set.json"),
                           "--panels", panel, "--format", "svg", "--out", str(out) + os.sep, "--timeout", str(TIMEOUT), "--no-sandbox",
                           "--config", str(tmp_path / "site.yaml"), *extra],
                          cwd=tmp_path, env=dict(os.environ, ANNZARRO_HOME=str(tmp_path / "home")),
                          capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT * 3)
    return done, out


@pytest.mark.parametrize("extra", [(), ("--yes",)], ids=["plain", "yes"])
@pytest.mark.parametrize("case", ["count-bar", "chain-score-table-grouping-count", "cell-grouping"], ids=["own", "upstream", "drawn"])
def test_an_export_whose_computation_asks_first_ends_at_once_and_writes_nothing(tmp_path, case, extra):
    document, panel, _ = ps.CASES[case]
    began = time.time()
    done, out = export(tmp_path, document, panel, *extra)
    took = time.time() - began
    said = done.stdout + done.stderr
    assert done.returncode != 0 and not os.listdir(out), (done.returncode, os.listdir(out), said[-800:])
    assert took < TIMEOUT, f"it waited for its timeout ({took:.0f} s) instead of ending on the question: {said[-800:]}"
    assert "will take" in said and "--yes" not in said, said[-800:]
    assert case != "chain-score-table-grouping-count" or "'Set 1'" in said, f"the question names the score that asks first: {said[-800:]}"


def test_a_source_that_only_the_hover_reads_holds_no_figure_back(tmp_path):
    plot = ps.cell_plot(color=ps.column("obs", "population"), hoverInfo=[ps.column("cell-group", ps.G, label="Grouping 1")])
    done, out = export(tmp_path, ps.panel_set(ps.TABLE, ps.GROUPING_TWO, plot), ps.CELLS)
    said = done.stdout + done.stderr
    assert done.returncode == 0 and len(os.listdir(out)) == 1, (done.returncode, os.listdir(out), said[-800:])
