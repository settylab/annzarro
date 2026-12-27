"""Which points a Cell Plot draws of a categorical colour: the legend entries hidden by a click (``color.hiddenLevels``), and a text column
the page takes for numbers.

The page hides the traces of the hidden entries (legend-entries.js ``applyLevels``): an entry's id is its group's key, else its escaped name.
Points that have another trace (greyed by a table) stay, and no other count changes. Expected numbers are counted in numpy.
"""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluators.cellplot import _no_value_line
from annzarro.agent.plotspec.reference import rows
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests import zarr_compat
from annzarro.tests.agent.plotspec import store as st

ARRAY_STATS = Path(__file__).resolve().parents[4] / "static" / "js" / "utils" / "array-stats.js"
POPULATION = {"type": "obs", "key": "population"}


@pytest.fixture(scope="module")
def data():
    i = np.arange(st.N_OBS)
    base = st.make_data(st.SEED)
    return st.PlotData(base.obs.assign(twelve=(i % 12).astype(str).astype(object), digit_levels=pd.Categorical((i % 10).astype(str)), flag=i % 3 == 0,
                                         levels64=pd.Categorical([None if k % 10 == 0 else f"n{k % 64:02d}" for k in i]), marked=pd.Categorical(np.where(i % 3 == 0, "a<b", "NA")),
                                         named_na=pd.Categorical([[None, "NA", "x", "y"][k % 4] for k in i])),
                       base.x, base.counts, base.obsm)


@pytest.fixture(scope="module")
def path(tmp_path_factory, data):
    return st._write_store(str(tmp_path_factory.mktemp("colour_levels") / "plot.zarr"), "csc", data)


def plot(color, hidden=None, others=None, **settings):
    if hidden is not None:
        color = {**color, "hiddenLevels": hidden}
    return cs.panel_set("levels", {"cell-plot-a": {"id": "cell-plot-a", **cs.umap(color=color), **settings}, **(others or {})})


def counts(document, path):
    answer = nh.run(document, path)
    return {k: nh.number(answer, "cell-plot-a#mask", "points.drop", k) for k in ("drawn", "no_xyz", "no_color", "outliers", "color_nan")}


def drawn(document, path):
    return counts(document, path)["drawn"]


def grouping(*columns, **extra):
    return {"cell-grouping-a": {"id": "cell-grouping-a", "version": 1, "partitionings": [{"source": cs.obs(c)} for c in columns], **extra}}


BY_GROUP = {"type": "cell-group", "key": "cell-grouping-a"}


def stored_levels(path, data, **columns):
    """The store with the levels of these categorical columns written as numbers or booleans (``_write_store`` writes them as text)."""
    path = st._write_store(str(path), "csc", data)
    for key, levels in columns.items():
        group = zarr_compat.open_group(path, mode="r+")["obs"][key]
        del group["categories"]
        zarr_compat.write_array(group, "categories", levels, chunks=levels.shape).attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    zarr_compat.consolidate(path)
    return path


def test_the_mask_keeps_the_hidden_levels_as_its_setting():
    hidden = build(plot(POPULATION, ["group_a", 3]))["nodes"]["cell-plot-a#mask"]
    assert hidden["settings"]["hiddenLevels"] == ["group_a"]
    assert "hiddenLevels" not in build(plot(POPULATION, []))["nodes"]["cell-plot-a#mask"].get("settings", {})


@pytest.mark.parametrize("hidden,left_out", [(["group_a"], 4000), (["group_a", "group_c"], 6000), (["gone"], 0)], ids=["one", "two", "no-such-level"])
def test_a_hidden_level_of_a_column_is_not_drawn(path, hidden, left_out):
    assert drawn(plot(POPULATION, hidden), path) == nh.held("int", st.N_OBS - left_out)


def test_the_cells_with_no_value_are_an_entry_of_their_own(path):
    assert drawn(plot({"type": "obs", "key": "with_na"}, ["NA"]), path) == nh.held("int", st.N_OBS - 900)


def test_an_entry_is_known_by_its_name_as_the_page_writes_it(path, data):
    a = int((data.obs["marked"] == "a<b").sum())
    assert drawn(plot({"type": "obs", "key": "marked"}, ["a&lt;b"]), path) == nh.held("int", st.N_OBS - a)
    assert drawn(plot({"type": "obs", "key": "marked"}, ["a<b"]), path) == nh.held("int", st.N_OBS)


def test_levels_that_are_no_text_are_known_by_the_page_s_text(tmp_path, data):
    """String(v) of the page: true for True, 1 for 1.0."""
    path = stored_levels(tmp_path / "plot.zarr", data, digit_levels=np.arange(10) / 2, marked=np.array([False, True]))
    told = {key: drawn(plot({"type": "obs", "key": key}, [name]), path)["value"] for key, name in (("flag", "true"), ("marked", "true"), ("digit_levels", "1"))}
    assert told == {"flag": 6000, "marked": 6000, "digit_levels": 8100}


def test_a_hidden_group_of_a_grouping_is_known_by_its_key(path, data):
    pop, na = data.obs["population"].astype(str), data.obs["with_na"].astype(object)
    both = int(((pop == "group_b") & (na == "group_a")).sum())
    assert both > 0
    others = grouping("population", "with_na")
    assert drawn(plot(BY_GROUP, ['["c:group_b","c:group_a"]'], others), path) == nh.held("int", st.N_OBS - both)
    assert drawn(plot(BY_GROUP, ["group_b"], others), path) == nh.held("int", st.N_OBS)


def test_a_group_turned_off_and_hidden_is_left_out_once(path):
    others = grouping("population", visible={"mode": "except", "keys": [["c:group_a"]]})
    assert drawn(plot(BY_GROUP, ['["c:group_a"]', '["c:group_b"]'], others), path) == nh.held("int", 2000)


def test_a_point_greyed_by_a_table_is_no_point_of_the_entry(path, data):
    pop, rare = data.obs["population"].astype(str), data.obs["with_na"].astype(object)
    table = {"cell-table-a": {"id": "cell-table-a", "columns": [POPULATION], "searchBuilderEnabled": True, "searchBuilderConfig": cs.rows_where("population", "group_b")}}
    gone = int(((pop == "group_b") & (rare == "group_a")).sum())
    grey = plot({"type": "obs", "key": "with_na"}, ["group_a"], table, tableFilter="cell-table-a", removeNonTableEntries=False)
    assert drawn(grey, path) == nh.held("int", st.N_OBS - gone)


def test_hide_nan_counts_the_same_cells_with_and_without_a_hidden_entry(path):
    color = {"type": "obs", "key": "with_na"}
    plain, hidden = counts(plot(color, hideNaN=True), path), counts(plot(color, ["group_a", "NA"], hideNaN=True), path)
    assert plain["no_color"] == nh.held("int", 900) and {**plain, "drawn": hidden["drawn"]} == hidden
    assert hidden["drawn"] == nh.held("int", st.N_OBS - 900 - 3600)


def test_hidden_levels_of_a_numerical_colour_do_nothing(path):
    assert drawn(plot({"type": "obs", "key": "signed"}, ["0", "NA", "group_a"]), path) == nh.held("int", st.N_OBS)


def test_more_than_64_levels_share_entries_and_are_refused_only_with_a_hidden_one(path):
    color = {"type": "obs", "key": "levels70"}
    assert drawn(plot(color), path) == nh.held("int", st.N_OBS)
    assert drawn(plot(color, ["level_01"]), path) == {"value": None, "why": "refused", "reason": "hidden_levels_many"}


def test_64_levels_and_cells_with_no_value_have_an_entry_each(path, data):
    level = data.obs["levels64"]
    assert level.nunique() == 64 and level.isna().any()
    assert drawn(plot({"type": "obs", "key": "levels64"}, ["n01"]), path) == nh.held("int", int((level != "n01").sum()))


# ------------------------------------------------------------------------------------------------ a text column of numbers

#: every ninth text is another spelling, or no number; the rest are 0 to 11
MIXED = [("1e3", 1000), (" 7 ", 7), ("1,401", 1401), ("3 cells", np.nan), ("n/a", np.nan), ("", np.nan)]


@pytest.fixture(scope="module")
def text_and_number(tmp_path_factory, data):
    """Text columns, each beside the same numbers stored as numbers."""
    i = np.arange(st.N_OBS)
    odd = [MIXED[k // 9 % 6] if k % 9 == 0 else (str(k % 12), k % 12) for k in i]
    obs = data.obs.assign(twelve_n=(i % 12).astype(np.float32), mixed=np.array([t for t, _ in odd], dtype=object), mixed_n=np.array([v for _, v in odd], dtype=np.float32),
                          dates=np.array([f"2021-02-{k % 28 + 1:02d}" for k in i], dtype=object))
    return st._write_store(str(tmp_path_factory.mktemp("text_numbers") / "plot.zarr"), "csc", st.PlotData(obs, data.x, data.counts, data.obsm))


@pytest.mark.parametrize("settings", [{}, {"hideOutliers": True}, {"hideOutliers": True, "colorMin": 0, "colorMax": 4}, {"hideNaN": True}], ids=["plain", "outliers", "range", "nan"])
@pytest.mark.parametrize("log", [False, True], ids=["linear", "log"])
@pytest.mark.parametrize("key", ["twelve", "mixed"])
def test_a_text_column_the_page_reads_as_numbers_is_told_as_the_numbers_are(text_and_number, key, log, settings):
    def told(column):
        answer = nh.run(plot({"type": "obs", "key": column, "log": log}, **settings), text_and_number)
        return [nh.number(answer, f"cell-plot-a#{a}", r, k) for a, r, k in (
            ("colorScale", "color.domain", "lo"), ("colorScale", "color.domain", "hi"), ("draw", "draw.order", "order"),
            *(("mask", "points.drop", k) for k in ("drawn", "no_color", "outliers", "color_nan")))]
    text, number = told(key), told(f"{key}_n")
    assert text == number and all("why" not in n for n in number)


def test_a_text_column_of_numbers_has_a_range_and_a_text_that_is_no_number_no_value(text_and_number):
    answer = nh.run(plot({"type": "obs", "key": "mixed"}, hideNaN=True), text_and_number)
    assert [nh.number(answer, "cell-plot-a#colorScale", "color.domain", k)["value"] for k in ("lo", "hi")] == [0, 1401]
    assert nh.number(answer, "cell-plot-a#mask", "points.drop", "drawn") == nh.held("int", st.N_OBS - 499)


@pytest.mark.parametrize("axis", ["x", "y"])
def test_a_text_column_of_numbers_places_the_points_as_the_numbers_do(text_and_number, axis):
    def told(column):
        return counts(plot(POPULATION, **{axis: {"type": "obs", "key": column}}), text_and_number)
    assert told("mixed") == told("mixed_n") and told("mixed")["no_xyz"] == nh.held("int", 499)
    assert told("twelve") == told("twelve_n") and told("twelve")["no_xyz"] == nh.held("int", 0)


def test_a_column_of_dates_is_no_scale(text_and_number):
    answer = nh.run(plot({"type": "obs", "key": "dates"}, hideNaN=True), text_and_number)
    assert nh.number(answer, "cell-plot-a#colorScale", "color.domain", "lo") == {"value": None, "why": "refused", "reason": "not_numeric_colour"}
    assert nh.number(answer, "cell-plot-a#mask", "points.drop", "drawn") == nh.held("int", st.N_OBS)


def test_a_categorical_column_with_numbers_as_levels_is_not_read_as_texts(tmp_path, data):
    path = stored_levels(tmp_path / "plot.zarr", data, digit_levels=np.arange(10))
    assert drawn(plot({"type": "obs", "key": "digit_levels"}, ["3"]), path) == nh.held("int", 8100)


def test_a_categorical_column_with_numbers_for_names_stays_categorical(path):
    """The server sends its categories, so the page does not look at the texts."""
    assert drawn(plot({"type": "obs", "key": "digit_levels"}, ["3"], hideOutliers=True, colorMin=0, colorMax=4), path) == nh.held("int", 8100)


def test_the_page_reads_a_text_as_a_number_as_the_reference_does(tmp_path):
    numeric = ["12.5", "-3", "0", "1e5", ".5", "5.", "+7", "0x1F", "0b11", "0o17", "Infinity", "-Infinity", "1e999", "-0", " 12", "\t12 ", "\u30003", "\ufeff3", "1,401", "-1,234,567.5",
               " +12,345. ", "\xa01,000\u2028", "1" * 400]
    text = ["", " ", "\u3000", "abc", "NaN", "nan", "inf", "-inf", "infinity", "Infinityx", "1_000", "\u0661\u0662", "\uff11", "1,\u0662\u0663\u0664", "\u200b3", "\x1c3", "\x853", "e5", "1e", "0x", "-0x1F", "0x1G",
            "1,5", "12,34", "1234,567", ",123", "1,234e3", "1,234,56", "1,000,", "0,x10", "$1,000", "2021-02-05", "17_AAAC401-1", "24h", "12abc", ".", "-", "--5", "true", "+.", "- 5", "5\n6"]
    columns = [[t] for t in numeric + text] + [[], [None, None], [None] * 95 + ["1"] * 4 + ["x"], [None] * 95 + ["1"] * 3 + ["x"] * 2]
    for n in (100, 1000, 7999, 8000, 12001):                                    # the 80 % line, and where the stride changes
        for share in (79, 80, 81):
            columns.append([numeric[i % len(numeric)] if i * 100 < n * share else "x" for i in range(n)])
        step = max(1, n // 4000)
        columns += [["1" if (i % step == 0) == on else "x" for i in range(n)] for on in (True, False)]
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not on PATH")
    (tmp_path / "columns.json").write_text(json.dumps(columns), encoding="utf-8")
    script = (f"import fs from 'node:fs'; import {{ inferValueType, numberOf }} from {json.dumps(ARRAY_STATS.as_uri())};\n"
              f"const columns = JSON.parse(fs.readFileSync({json.dumps(str(tmp_path / 'columns.json'))}, 'utf8'));\n"
              f"console.log(JSON.stringify([columns.map((c) => inferValueType(c)), columns.slice(0, {len(numeric + text)}).map((c) => String(numberOf(c[0])))]));")
    out = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr[-2000:]
    want, read = json.loads(out.stdout)
    assert [rows.number_of(t) for t in numeric] == [float(r.replace("Infinity", "inf")) for r in read[:len(numeric)]] and "NaN" not in read[:len(numeric)]
    assert {str(rows.number_of(t)) for t in text} == {"nan"} and set(read[len(numeric):]) == {"NaN"}
    assert {"numerical", "categorical"} == set(want)
    assert [rows.text_reads_as_numbers(c) for c in columns] == [w == "numerical" for w in want]


@pytest.mark.parametrize("hidden,left", [(["NA"], (2, 3)), (["c:NA"], (0, 2, 3)), (["NA (no value)"], (1, 2, 3)), (["c:NA", "NA (no value)"], (2, 3))])
def test_a_group_named_na_and_the_cells_without_a_value_are_hidden_apart(path, hidden, left):
    want = int(np.isin(np.arange(st.N_OBS) % 4, left).sum())
    assert drawn(plot({"type": "obs", "key": "named_na"}, hidden), path)["value"] == want


def test_the_ids_of_the_two_are_no_name_of_the_column():
    assert _no_value_line(["A", "c:NA"]) == ("NA", None)
    assert _no_value_line(["NA"]) == ("NA (no value)", "c:NA")
    assert _no_value_line(["NA", "NA (no value)", "c:NA"]) == ("NA (no value 2)", "c:c:NA")
