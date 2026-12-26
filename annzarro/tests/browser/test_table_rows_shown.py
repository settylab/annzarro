"""The rows a table's filter passes, read off the page as a user sees them (the table's own count, and the cells a plot of the table draws), against
the rows the plot specification computes for the same document (agent/plotspec/reference/rows.py). Nothing of the filter's own code or library is
asked, so the test holds whatever the filter is built with.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import numpy as np
import pandas as pd
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.agent.plotspec.reference import rows as ref_rows  # noqa: E402
from annzarro.tests.agent.plotspec import cases as cs  # noqa: E402
from annzarro.tests.agent.plotspec import numbers_helpers as nh  # noqa: E402
from annzarro.tests.agent.plotspec import store as st  # noqa: E402
from annzarro.tests.agent.plotspec.test_numbers_table_types import _extra  # noqa: E402
from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import C, P, TA, _open, page  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402

COUNT = """(id) => { const said = document.querySelector(`.tile[data-tile-id="${id}"] .dataTables_info`)?.textContent.match(/of ([\\d,]+) entries/);
    return said ? Number(said[1].replace(/,/g, '')) : null; }"""
DRAWN = """(tile) => { const gd = document.querySelector(tile + ' .js-plotly-plot');
    return ((gd && gd.data) || []).filter((d) => d.meta !== 'az-legend' && d.customdata && d.visible !== false).flatMap((d) => Array.from(d.customdata)); }"""


def _obs():
    base = st.make_data(st.SEED)
    i = np.arange(st.N_OBS)
    gaps = np.where(i % 7 == 0, np.nan, (i % 10) - 4.0)
    texts = {"percent": ["12%", "-3%", "5.5%", "100%", None], "thousands": ["1,200", "950", "12,000", "-1,500"], "exponents": ["1e-5", "2E3", "-4.5e2", "0.5"],
             "dashes": ["1", "2", "NA", "nan", "-"], "words": ["1", "2", "NA", "nan"], "gap_text": [None, "a<b", "Mid Old", "mid"], "gap_day": [None, "2024-01-05", "2024-02-02", "2024-06-01", "2024-11-20"]}
    return base, {**{k: pd.Categorical(v) for k, v in _extra().items()}, **{k: pd.Categorical([v[j % len(v)] for j in i]) for k, v in texts.items()},
                  "ends": np.array([np.inf, -np.inf, np.nan, 1.0, -2.0, 7.0])[i % 6], "tiny": np.array([1e-12, -3.5e-7, 2.5e10, 0.0, 1.5])[i % 5], "gaps": gaps, "flag": i % 3 == 0}


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    base, more = _obs()
    data = st.PlotData(base.obs.assign(**more), base.x, base.counts, base.obsm)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_focus, "_make_store", lambda path: st._write_store(str(path), "csc", data))
        proc, root, store = _serve(tmp_path_factory)
    yield root, store, list(data.obs_names)
    proc.terminate()
    proc.wait(10)


def crit(key, condition, *value, kind="string"):
    return {"condition": condition, "data": key, "origData": f"obs_{key}_main", "type": kind, "value": list(value)}


def both(logic, *criteria):
    return {"logic": logic, "criteria": list(criteria)}


CASES = {
    "text-equals": both("AND", crit("population", "=", "group_a")),
    "text-not": both("AND", crit("population", "!=", "group_a")),
    "text-contains": both("AND", crit("blanks", "contains", "ef")),
    "empty-entry": both("AND", crit("blanks", "=", "")),
    "text-not-empty": both("AND", crit("blanks", "!null")),
    "number-less": both("AND", crit("gaps", "<", "1", kind="num")),
    "number-zero": both("AND", crit("gaps", "=", "0", kind="num")),
    "number-between": both("AND", crit("gaps", "between", "-2", "2", kind="num")),
    "number-empty": both("AND", crit("gaps", "null", kind="num")),
    "text-of-numbers": both("AND", crit("label", ">", "4", kind="num")),
    "yes-no": both("AND", crit("flag", "=", "Yes")),
    "date-after": both("AND", crit("sampled", ">", "2024-02-10", kind="date")),
    "nested-or": both("AND", crit("flag", "=", "Yes"), both("OR", crit("population", "=", "group_b"), crit("gaps", ">", "3", kind="num"))),
    # an infinite value is no value on the page
    "infinite-greater": both("AND", crit("ends", ">", "5", kind="num")),
    "infinite-less": both("AND", crit("ends", "<", "0", kind="num")),
    "infinite-between": both("AND", crit("ends", "between", "-5", "5", kind="num")),
    "infinite-empty": both("AND", crit("ends", "null", kind="num")),
    "infinite-not-empty": both("AND", crit("ends", "!null", kind="num")),
    "infinite-not": both("AND", crit("ends", "!=", "1", kind="num")),
    "number-not": both("AND", crit("gaps", "!=", "0", kind="num")),
    "number-between-turned": both("AND", crit("gaps", "between", "2", "-2", kind="num")),
    "number-not-between": both("AND", crit("gaps", "!between", "-2", "2", kind="num")),
    "number-tiny": both("AND", crit("tiny", ">", "1e-13", kind="num")),
    "percent-greater": both("AND", crit("percent", ">", "10", kind="num")),
    "percent-greater-with-sign": both("AND", crit("percent", ">", "10%", kind="num")),
    "percent-less": both("AND", crit("percent", "<", "0", kind="num")),
    "percent-empty": both("AND", crit("percent", "null", kind="num")),
    "percent-not": both("AND", crit("percent", "!=", "12%", kind="num")),
    "thousands-greater": both("AND", crit("thousands", ">", "1000", kind="num")),
    "thousands-less": both("AND", crit("thousands", "<", "0", kind="num")),
    "exponents-less": both("AND", crit("exponents", "<", "1e-4", kind="num")),
    "dashes-for-missing": both("AND", crit("dashes", "=", "NA")),
    "words-for-missing": both("AND", crit("words", "=", "NA")),
    "words-for-missing-not": both("AND", crit("words", "!=", "2")),
    "missing-text-not": both("AND", crit("gap_text", "!=", "mid")),
    "missing-text-does-not-contain": both("AND", crit("gap_text", "!contains", "mid")),
    "missing-text-empty": both("AND", crit("gap_text", "null")),
    "date-before": both("AND", crit("gap_day", "<", "2024-06-01", kind="date")),
    "date-not": both("AND", crit("gap_day", "!=", "2024-02-02", kind="date")),
    "date-between": both("AND", crit("gap_day", "between", "2024-02-01", "2024-07-01", kind="date")),
    "date-empty": both("AND", crit("gap_day", "null", kind="date")),
    "not-filled": both("AND", crit("population", "=", "group_b"), crit("gaps", ">", "", kind="num")),
}


#: the page reads these columns as formatted numbers, or as numbers with "-" for a missing one: the specification computes no rows for them and says why
NOT_COMPUTED = tuple(n for n in CASES if n.startswith(("percent-", "thousands-"))) + ("dashes-for-missing",)


def _configs(config):
    keys = []
    stack = list(config["criteria"])
    while stack:
        node = stack.pop()
        stack.extend(node.get("criteria", ()))
        if "data" in node and node["data"] not in keys:
            keys.append(node["data"])
    return {TA: {"id": TA, "columns": [cs.obs(k) for k in sorted(keys)], "searchBuilderEnabled": True, "searchBuilderConfig": config},
            P: {"id": P, **cs.umap(), "tableFilter": TA, "removeNonTableEntries": True}}


@pytest.mark.parametrize("name", NOT_COMPUTED)
def test_a_filter_on_formatted_numbers_has_no_count_and_a_reason(served, name):
    answer = nh.run(cs.panel_set("rows", _configs(CASES[name])), served[1])
    said = nh.number(answer, f"{TA}#filter", "table.filter", "passing")
    assert said.get("value") is None and "table_column_type" in json.dumps(said), said


@pytest.mark.parametrize("name", [n for n in CASES if n not in NOT_COMPUTED])
def test_the_rows_the_page_shows_are_the_rows_the_specification_computes(page, served, name, monkeypatch):
    root, store, names = served
    configs = _configs(CASES[name])
    rows, real = [], ref_rows.table_rows
    monkeypatch.setattr(ref_rows, "table_rows", lambda *given: rows.append(real(*given)) or rows[-1])
    answer = nh.run(cs.panel_set("rows", configs), store)
    want = [names[i] for i in rows[-1]]
    assert nh.number(answer, f"{TA}#filter", "table.filter", "passing")["value"] == len(want)
    assert 0 < len(want) < len(names), "the filter leaves some rows and takes some"
    _open(page, (root, store), configs, open_ids=(TA, P))
    until(page, f"([id, n]) => ({COUNT})(id) === n", [TA, len(want)])
    until(page, f"([tile, n]) => ({DRAWN})(tile).length === n", [C, len(want)])
    assert sorted(page.evaluate(DRAWN, C)) == sorted(want)
