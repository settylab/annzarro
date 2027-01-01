"""``annzarro export`` of a plot colored in "Shades of <first factor>" whose one more request (utils/whole-groups.js) is out: the file has the
shades of the whole grouping, or there is no file and the command says what it waited for. The shaded plot stands below another one, off screen.

The grouping hides its groups under 550 cells: of 548 and 552 cells of ``group_a`` the second alone is shown, and its shade is the second one, not
``group_a``'s own color, which it has while the page knows the groups shown only.

Real command, real server, real browser; skipped without a browser unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import re

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro.tests.integration import present_state as ps  # noqa: E402

GROUPING = {"id": ps.G, "title": "Grouping 1", "version": 1, "partitionings": [ps.source("population"), ps.source("batch")],
            "small": {"threshold": 550, "mode": "hide"}, "colors": {"by": "shades"}}
ABOVE = {**ps.cell_plot(color=ps.column("obs", "batch")), "id": "cell-plot-above", "title": "Above"}
PLOTS = {"cell": (ps.cell_plot(color=ps.column("cell-group", ps.G)), ps.CELLS), "count": (ps.count("bar", x=ps.source("batch"), split=ps.BY_GROUPING), ps.COUNT)}
WHOLE = {"path": "/data/cell_groups$", "not_body": '"estimate_only": ?true|"hide"'}       # the same recipe, its small groups kept


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return ps.write_store(tmp_path_factory.mktemp("shades") / "cells.zarr")


def _export(tmp_path, store, name, kind, rules, **more):
    plot, panel = PLOTS[kind]
    return ps.Export(tmp_path, store, name, ps.panel_set(ABOVE, GROUPING, plot), panel, rules, **more)


def _colors(run):
    return {c.replace(" ", "") for c in re.findall(r"rgb\([\d, ]+\)", run.svg)}


@pytest.mark.parametrize("kind", PLOTS)
def test_the_file_has_the_final_shades_however_late_they_come(tmp_path, store, kind):
    late = _export(tmp_path, store, "late", kind, [{**WHOLE, "delay": 5}])
    ps.was_held(late.requests(), [{**WHOLE, "delay": 5}])
    shown = _export(tmp_path, store, "refused", kind, [{**WHOLE, "status": 403}])         # by the groups shown: what a file made too early would have
    at_once = _export(tmp_path, store, "at-once", kind, [])
    assert _colors(late) == _colors(at_once)
    assert _colors(shown) != _colors(at_once), "the row tells the two apart"


@pytest.mark.parametrize("kind", PLOTS)
def test_without_the_answer_there_is_no_file_and_it_says_why(tmp_path, store, kind):
    run = _export(tmp_path, store, "never", kind, [{**WHOLE, "hang": True}], timeout=20)
    assert run.rc != 0 and not run.files, (run.rc, run.files)
    assert "the shades of a grouping" in run.said, run.said[-800:]
