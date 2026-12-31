"""The points a Cell Plot draws, read off the page's own traces, against the number the plot's specification gives for the same document
(agent/plotspec/evaluators/cellplot.py): legend entries hidden by a click, by column and by grouping, and a text column of numbers.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import numpy as np
import pandas as pd
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.agent.plotspec import cases as cs  # noqa: E402
from annzarro.tests.agent.plotspec import numbers_helpers as nh  # noqa: E402
from annzarro.tests.agent.plotspec import store as st  # noqa: E402
from annzarro.tests.agent.plotspec.test_colour_levels import stored_levels  # noqa: E402
from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import C, GA, P, TA, _grouping, _open, _plot, by, page  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402

# every trace of points: a level's, the grey ones, or the one trace of a colour scale; a legend entry has no point (x is [null])
TRACES = """(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
    return ((gd && gd.data) || []).filter((d) => d.meta !== 'az-legend' && d.customdata && d.customdata.length && d.visible !== 'legendonly' && d.visible !== false)
        .map((d) => ({ meta: d.meta || null, n: d.x.length, cmin: d.marker && d.marker.cmin, cmax: d.marker && d.marker.cmax, first: Array.from((d.marker && d.marker.color) || []).slice(0, 5) })); }"""


def _make_store(path):
    base = st.make_data(st.SEED)
    i = np.arange(st.N_OBS)
    more = base.obs.assign(twelve=(i % 12).astype(str).astype(object), decimals=pd.Categorical((i % 3).astype(str)),
                           mixed=np.array([["1,401", "3 cells", ""][k // 9 % 3] if k % 9 == 0 else str(k % 12) for k in i], dtype=object))
    return stored_levels(path, st.PlotData(more, base.x, base.counts, base.obsm), decimals=np.array([0.0, 1.0, 2.5]))


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original, _focus._make_store = _focus._make_store, _make_store
    try:
        proc, root, store = _serve(tmp_path_factory)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def obs(key, **extra):
    return {"type": "obs", "key": key, "column": "", **extra}


def drawn(page, served, configs, traces):
    """The page's points and the specification's numbers, of the same panels."""
    _open(page, served, configs, open_ids=tuple(configs))
    until(page, f"(t) => ({TRACES})(t).length === {traces}", C)
    answer = nh.run(cs.panel_set("drawn", configs), served[1])
    return page.evaluate(TRACES, C), nh.number(answer, f"{P}#mask", "points.drop", "drawn"), answer


@pytest.mark.parametrize("color,extra,traces,want", [
    (obs("population", hiddenLevels=["group_a"]), {}, 2, 5000),
    (obs("with_na", hiddenLevels=["NA", "group_b"]), {}, 2, 5400),
    ({**by(GA), "hiddenLevels": ['["c:group_c"]']}, {GA: _grouping(partitionings=({"source": cs.obs("population")},))}, 2, 7000),
    (obs("decimals", hiddenLevels=["1"]), {}, 2, 6000),
], ids=["column", "no-value", "grouping", "decimal-levels"])
def test_the_hidden_entries_are_left_out_of_the_number_as_of_the_page(page, served, color, extra, traces, want):
    got, told, _ = drawn(page, served, {P: _plot(color=color), **extra}, traces)
    assert sum(t["n"] for t in got) == want
    assert told == nh.held("int", want)


def test_a_grey_cell_of_a_hidden_level_stays(page, served):
    table = {"id": TA, "columns": [obs("population")], "searchBuilderEnabled": True, "searchBuilderConfig": cs.rows_where("population", "group_b")}
    configs = {P: _plot(color=obs("with_na", hiddenLevels=["group_a"]), tableFilter=TA, removeNonTableEntries=False), TA: table}
    got, told, _ = drawn(page, served, configs, 4)                               # grey, group_b, group_c and the cells with no value
    assert 5000 < sum(t["n"] for t in got) < st.N_OBS
    assert told == nh.held("int", sum(t["n"] for t in got))


def test_a_text_column_of_numbers_is_a_scale(page, served):
    """0 to 11 as text is drawn as the numbers are: the points 0 to 4, a range of its own, the smallest first, and a colour under Log."""
    color = obs("twelve")
    got, told, _ = drawn(page, served, {P: _plot(color=color, hideOutliers=True, colorMin=0, colorMax=4)}, 1)
    assert [t["n"] for t in got] == [3750] and got[0]["meta"] is None and told == nh.held("int", 3750)
    got, _, answer = drawn(page, served, {P: _plot(color=color)}, 1)
    assert [got[0]["cmin"], got[0]["cmax"]] == [0, 11]
    assert [nh.number(answer, f"{P}#colorScale", "color.domain", k)["value"] for k in ("lo", "hi")] == [0, 11]
    until(page, f"(t) => ({TRACES})(t)[0].first.every((v) => v === 0)", C)
    assert nh.number(answer, f"{P}#draw", "draw.order", "order") == nh.held("cells:int64", np.argsort(np.arange(st.N_OBS) % 12, kind="stable"))
    _, told, _ = drawn(page, served, {P: _plot(color={**color, "log": True}, hideOutliers=False)}, 1)
    assert told == nh.held("int", st.N_OBS)
    assert page.evaluate("(t) => document.querySelector(t + ' .js-plotly-plot').data[0].marker.color.filter((v) => Number.isFinite(v)).length", C) == st.N_OBS


def test_a_text_that_is_not_all_a_number_has_no_value_and_no_place(page, served):
    """One thousand of 9,000 texts are "1,401", "3 cells" or empty: only the first is a number, for the colour and for an axis."""
    got, told, answer = drawn(page, served, {P: _plot(color=obs("mixed"), hideNaN=True)}, 1)
    no = sum(1 for k in range(0, st.N_OBS, 9) if k // 9 % 3)
    assert [t["n"] for t in got] == [st.N_OBS - no] and told == nh.held("int", st.N_OBS - no)
    assert [got[0]["cmin"], got[0]["cmax"]] == [nh.number(answer, f"{P}#colorScale", "color.domain", k)["value"] for k in ("lo", "hi")] == [0, 1401]
    got, told, _ = drawn(page, served, {P: {**_plot(color=obs("measure")), "x": obs("mixed")}}, 1)
    assert [t["n"] for t in got] == [st.N_OBS - no] and told == nh.held("int", st.N_OBS - no)
