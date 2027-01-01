"""A saved condition that its column does not have in the dataset that is open ("contains" on numbers, "less than" on names): the table shows no
rows and says why, the plot that takes its filter too, and it is kept as it was saved.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import copy
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from annzarro.tests.browser.test_condition_names import DATA, DRAWN, LINE, PL, ROWS, TA, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_refused import HAS, NOTE, SAVED, TILE, _crit, _go, browser  # noqa: F401 (fixtures)
from annzarro.tests.browser.table_filter import open_filter
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.core import grouping_store as gstore

N = gstore.N_OBS
CASES = [("depth", "contains", ["1"], "string", "depth contains 1", "numbers"),
         ("kind", "<", ["10"], "num", "kind < 10", "words"),
         ("kind", "between", ["1", "3"], "num", "kind between 1 and 3", "words"),
         ("day", "starts", ["2024"], "string", "day starts with 2024", "days")]


@pytest.fixture(scope="module")
def other(served):
    """The same cells in a second dataset: what was names is numbers there, and what was numbers is names."""
    data = copy.copy(DATA)
    data.obs = data.obs.copy()
    data.obs["kind"] = data.obs["kind"].cat.codes.to_numpy().astype("float64")
    data.obs["depth"] = np.where(np.arange(N) % 2, "deep", "flat")
    data.obs["depth"] = data.obs["depth"].astype("category")
    path = Path(served[1]).parent / "other_kinds.zarr"
    gstore.make_store(str(path), "csc", "zarr", data=data)
    return str(path)


def _why(words, kind):
    return f'"{words}" cannot be used on a column of {kind}: choose the condition again.'


def _refused(page, words, kind):
    until(page, HAS, [NOTE, _why(words, kind)])
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, f"{words} (cannot be used on a column of {kind}: choose the condition again)"])
    until(page, HAS, [f"{TILE} .filter-notice", _why(words, kind)])
    until(page, DRAWN, 0)


@pytest.mark.parametrize("key, condition, value, type_, words, kind", CASES)
def test_a_condition_its_column_does_not_have_is_refused_and_kept(page, served, key, condition, value, type_, words, kind):
    _go(page, served, key, _crit(key, condition, value, type=type_))
    _refused(page, words, kind)
    kept = page.evaluate(SAVED, TA)["criteria"]
    assert [(c["condition"], c["value"], c["type"]) for c in kept] == [(condition, value, type_)]


@pytest.mark.parametrize("first", ["the one it has", "the one it does not have"])
@pytest.mark.parametrize("logic", ["AND", "OR"])
def test_with_one_condition_in_vain_none_of_the_filter_counts(page, served, logic, first):
    both = [_crit("kind", "=", ["B"]), _crit("kind", "<", ["10"], type="num")]
    _go(page, served, "kind", *(both if first == "the one it has" else both[::-1]), logic=logic)
    until(page, HAS, [NOTE, _why("kind < 10", "words")])
    until(page, HAS, [f"{TILE} .filter-notice", _why("kind < 10", "words")])
    until(page, DRAWN, 0)
    kept = page.evaluate(SAVED, TA)["criteria"]
    assert sorted((c["condition"], c["value"][0]) for c in kept) == [("<", "10"), ("=", "B")]


@pytest.mark.parametrize("key, condition, value, type_, rows", [
    ("kind", "=", ["7"], "num", 0), ("clusters", "<", ["2"], "num", int(DATA.obs["clusters"].isin(["0", "1"]).sum())),
    ("digits", ">=", ["3"], "num", sum(i % 5 >= 3 for i in range(N))),
    ("day", "<", ["2024-01-12"], "date", int(DATA.obs["day"].isin(["2024-01-10", "2024-01-11"]).sum()))])
def test_what_the_column_has_goes_on(page, served, key, condition, value, type_, rows):
    """"is" is had by every column; names that are all numbers are numbers to the table, and days are days."""
    _go(page, served, key, _crit(key, condition, value, type=type_))
    until(page, ROWS, rows)
    assert page.locator(NOTE).count() == 0


def test_in_another_dataset_it_is_refused_and_back_in_the_first_it_filters(page, served, other, tmp_path):
    """The dataset changed under the open table, and a panel set of the first one loaded on the second."""
    due = int(DATA.obs["kind"].str.contains("T").sum())
    _go(page, served, "kind", _crit("kind", "contains", ["T"], type="string"))
    until(page, ROWS, due)
    page.click("#btn-save-session")
    page.fill("#session-name", "first")
    page.click("#btn-confirm-session")
    until(page, "() => document.getElementById('session-modal').offsetParent === null")
    file = tmp_path / "first.json"
    until(page, "async (u) => (await fetch(u)).ok", f"{served[0]}/api/v1/sessions/export?name=first")
    file.write_bytes(urllib.request.urlopen(f"{served[0]}/api/v1/sessions/export?name=first").read())
    page.evaluate("(p) => { window.annzarro.openDataset(p); }", other)
    _refused(page, "kind contains T", "numbers")
    again = page.evaluate("() => window.sessionManager.captureView()")["layout"]["panelConfigs"][TA]["searchBuilderConfig"]["criteria"]
    assert [(c["condition"], c["value"]) for c in again] == [("contains", ["T"])], "saved again, it is what it was"
    page.evaluate("(p) => { window.annzarro.openDataset(p); }", served[1])
    until(page, ROWS, due)

    page.evaluate("(p) => { window.annzarro.openDataset(p); }", other)
    _refused(page, "kind contains T", "numbers")
    page.click("#btn-load-session")
    page.wait_for_selector("#session-modal", state="visible")
    page.click("#toggle-upload-btn")
    page.set_input_files("#session-file-upload", str(file))
    page.click("#upload-card .session-load-current", timeout=30000)
    _refused(page, "kind contains T", "numbers")


def test_of_two_refused_on_one_column_the_one_left_is_the_one_saved(page, served, other):
    """The first of them is taken away; in the dataset they were made for, the other filters."""
    kinds = DATA.obs["kind"].str
    due = int(kinds.startswith("B").sum())
    assert 0 < due != int(kinds.contains("T").sum())
    there = (served[0], other, *served[2:])
    _go(page, there, "kind", _crit("kind", "contains", ["T"], type="string"), _crit("kind", "starts", ["B"], type="string"))
    until(page, HAS, [NOTE, _why("kind contains T", "numbers")])
    page.locator(f"{open_filter(page, TA)} .dtsb-delete").first.click()
    _refused(page, "kind starts with B", "numbers")
    config = page.evaluate("() => window.sessionManager.captureView()")["layout"]["panelConfigs"][TA]["searchBuilderConfig"]
    assert [(c["condition"], c["value"]) for c in config["criteria"]] == [("starts", ["B"])]
    _go(page, served, "kind", config)
    until(page, ROWS, due)
