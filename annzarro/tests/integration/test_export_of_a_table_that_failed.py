"""``annzarro export`` of a Cell-Gene Plot whose genes come from a table that could not be read: no image of it, the plot and the reason are named, the
other plots of the set are written, and the command ends with 1.

Real command, real server, real browser; skipped without a browser unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro.tests.integration import present_state as ps  # noqa: E402

FAILS = [{"path": "/data/var$", "status": 500}]


@pytest.mark.parametrize("rows", ["genes", "set"])
def test_it_is_named_and_the_others_are_written(tmp_path, rows):
    ps.write_store(tmp_path / "cells.zarr")
    dots = ps.cell_gene("heatmap", cellAxis=ps.column("obs", "population"), sections=[{"source": ps.V, "rows": rows}])
    good = ps.cell_plot(color=ps.column("obs", "population"))
    run = ps.Export(tmp_path, tmp_path / "cells.zarr", "fails", ps.panel_set(ps.GENE_TABLE, dots, good), f"{ps.DOTS},{ps.CELLS}", FAILS)
    assert any(r.get("held") for r in run.requests()), "the case: the table's column was refused"
    assert run.rc == 1, run.said[-1500:]
    assert len(run.files) == 1 and ps.CELLS in run.files[0], (run.files, run.said[-1500:])
    named = [line for line in run.said.splitlines() if ps.DOTS in line and "Genes 1" in line]
    assert named and "score" not in named[0], f"the plot and its table's own reason: {run.said[-1500:]}"
