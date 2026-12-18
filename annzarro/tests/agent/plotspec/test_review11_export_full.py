"""Round 11 (export-full): rule ``table.filter`` is at version 2, and the export follows its meaning.

A date condition compares days (a time part is dropped), and a saved filter the page cannot build (a criterion whose value is there and is no list)
clears the whole filter, so every row passes. The numbers are checked against an independent count of the dates, not against the reference.
"""
import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_review3_export_page import grouping, numbers_of, plot

CUT = "2024-02-10"


def _dates():
    days = pd.Timestamp("2024-01-01") + pd.to_timedelta(np.arange(st.N_OBS) % 90, unit="D")      # 2024-01-01 .. 2024-03-30 (chosen), real days
    stamp = [d.strftime("%Y-%m-%d") + (f"T{i % 24:02d}:30:00" if i % 3 == 0 else "") for i, d in enumerate(days)]
    return np.array(stamp, dtype=object)


@pytest.fixture(scope="module")
def dates():
    return _dates()


@pytest.fixture(scope="module")
def store_path(tmp_path_factory, dates):
    base = st.make_data(st.SEED)
    data = st.PlotData(base.obs.assign(sampled=pd.Categorical(dates)), base.x, base.counts, base.obsm)
    return st._write_store(str(tmp_path_factory.mktemp("review11_store") / "plot.zarr"), "csc", data)


def table(criteria):
    return {"id": "cell-table-a", "columns": [{"type": "obs", "key": "sampled"}, {"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
            "searchBuilderConfig": {"logic": "AND", "criteria": criteria}}


def day_criterion(condition, value):
    return {"condition": condition, "data": "sampled", "origData": "obs_sampled_main", "type": "date", "value": value}


def drawn(criteria, tmp_path, store_path, **extra):
    document = cm.panel_set("r11", {"cell-table-a": table(criteria),
                                    "cell-plot-a": plot({"type": "obs", "key": "measure"}, tableFilter="cell-table-a", removeNonTableEntries=True, **extra)})
    _, numbers, done = numbers_of(document, tmp_path, store_path)
    return numbers, done


@needs_run
@pytest.mark.parametrize("condition,value,keep", [
    ("<", [CUT], lambda d: d < CUT), (">", [CUT], lambda d: d > CUT), ("=", ["2024-02-12"], lambda d: d == "2024-02-12"),
    ("between", ["2024-01-15", CUT], lambda d: "2024-01-15" <= d <= CUT)], ids=["before", "after", "equals", "between"])
def test_a_date_condition_keeps_the_rows_of_the_days_it_names_on_a_cell_plot(tmp_path, store_path, dates, condition, value, keep):
    numbers, _ = drawn([day_criterion(condition, value)], tmp_path, store_path)
    want = [i for i, d in enumerate(dates) if keep(d[:10])]                  # the day is the leading ten characters: the time part is dropped
    assert 0 < len(want) < st.N_OBS
    assert numbers["cell-table-a#filter"] == want
    assert numbers["cell-plot-a#mask"]["drawn"] == len(want)


@needs_run
@pytest.mark.parametrize("bad", [None, "x"], ids=["null", "text"])
def test_a_filter_the_page_cannot_build_draws_every_row_on_a_cell_plot(tmp_path, store_path, bad):
    only = {"condition": "=", "data": "population", "origData": "obs_population_main", "type": "string", "value": ["group_c"]}
    criteria = [only, day_criterion("between", bad)]                                     # the first alone would keep the rows of one group
    numbers, _ = drawn(criteria, tmp_path, store_path)
    assert numbers["cell-table-a#filter"] == list(range(st.N_OBS))
    assert numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS


@needs_run
def test_a_filter_beside_a_column_that_is_no_input_of_the_table_node_is_a_named_stop(tmp_path, store_path):
    """The second criterion names a column the first does not need; whether the page has it is not known, so there is no number for the rows."""
    other = {"condition": "=", "data": "population", "origData": "obs_population_main", "type": "string", "value": None}
    numbers, done = drawn([day_criterion("<", [CUT]), {**other, "origData": "obs_levels70_main", "data": "levels70"}], tmp_path, store_path)
    assert numbers["cell-table-a#filter"] is None, numbers["cell-table-a#filter"]
