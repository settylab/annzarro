"""``table.filter@3`` through the NUMBERS: a table column has the type the page's DataTables gives it, from the one emulation
(``evaluators/_table_columns.py``), not a type of the evaluator's own. Date, html, az-text and numeric-label columns give the numbers of the page; a column
whose type is not known is refused (``table_column_type``), never a number. A grouping and a count plot built from the table read the same rows.

The date expectations are independent day counts (not the reference); the others state the type the page gives the column and hold the reference's
rows at that type against the numbers, with the string type shown to give other rows (so the test would fail on the old typing).
"""
import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec.evaluators import _table_columns, cellplot
from annzarro.agent.plotspec.reference import rows as ref_rows
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

CUT = "2024-02-10"
N = st.N_OBS


def _dates():
    days = pd.Timestamp("2024-01-01") + pd.to_timedelta(np.arange(N) % 90, unit="D")
    return np.array([d.strftime("%Y-%m-%d") + (f"T{i % 24:02d}:30:00" if i % 3 == 0 else "") for i, d in enumerate(days)], dtype=object)


def _extra():
    i = np.arange(N)
    tagged = np.where(i % 4 == 0, "<b>b</b>", np.where(i % 4 == 1, "plain", np.where(i % 4 == 2, "<i>bb</i>", "cc"))).astype(object)
    blanks = np.where(i % 5 == 0, "", np.where(i % 2 == 0, "left", "right")).astype(object)
    endblank = np.where(i % 2 == 0, "left", "right").astype(object)
    endblank[-1] = ""
    dmix = np.array([None if k % 7 == 0 else ("" if k % 11 == 0 else str(_dates()[k])[:10] + (" 08:15" if k % 3 == 0 else "")) for k in i], dtype=object)
    return {"sampled": _dates(), "dmix": dmix, "tagged": tagged, "blanks": blanks, "endblank": endblank,
            "label": (i % 10).astype(str).astype(object),
            "hexy": np.where(i % 2 == 0, "0x1F", "12").astype(object),
            "formatted": np.where(i % 2 == 0, "1,000", "12").astype(object),
            "impossible": np.where(i % 2 == 0, "2024-02-30", "2024-01-05").astype(object)}


@pytest.fixture(scope="module")
def extra():
    return _extra()


@pytest.fixture(scope="module")
def data(extra):
    base = st.make_data(st.SEED)
    return st.PlotData(base.obs.assign(**{k: pd.Categorical(v) for k, v in extra.items()}), base.x, base.counts, base.obsm)


@pytest.fixture(scope="module")
def store_path(tmp_path_factory, data):
    return st._write_store(str(tmp_path_factory.mktemp("table_types") / "plot.zarr"), "csc", data)


def crit(key, condition, value, kind="string"):
    return {"condition": condition, "data": key, "origData": f"obs_{key}_main", "type": kind, "value": value}


def doc(criteria, columns=("sampled", "population"), plot=True, grouping=False):
    table = {"id": "cell-table-a", "columns": [{"type": "obs", "key": k} for k in columns], "searchBuilderEnabled": True,
             "searchBuilderConfig": {"logic": "AND", "criteria": criteria}}
    t = {"source": {"type": "table", "key": "cell-table-a"}}
    configs = {"cell-table-a": table}
    if plot:
        configs["cell-plot-b"] = {"id": "cell-plot-b", **cs.umap(color={"type": "obs", "key": "measure"}), "tableFilter": "cell-table-a", "removeNonTableEntries": True}
        configs["cell-count-d"] = {"id": "cell-count-d", "version": 1, "mode": "heatmap", "x": t, "y": cs.source("population")}
    if grouping:
        configs["cell-grouping-b"] = {"id": "cell-grouping-b", "version": 1, "partitionings": [{"source": {"type": "table", "key": "cell-table-a"}}, {"source": cs.obs("population")}]}
        configs["cell-plot-g"] = {"id": "cell-plot-g", **cs.umap(color={"type": "cell-group", "key": "cell-grouping-b"})}
    return cs.panel_set("table-types", configs)


def passing(answer):
    return nh.number(answer, "cell-table-a#filter", "table.filter", "passing")


def drawn(answer):
    return nh.number(answer, "cell-plot-b#mask", "points.drop", "drawn")


def grid(answer):
    return nh.number(answer, "cell-count-d#counts", "grid.counts", "counts")


def run(document, path):
    return nh.run(document, path, strict=False)


# ------------------------------------------------------------------------------------------------ dates: independent day counts

@pytest.mark.parametrize("condition,value,keep", [
    ("<", [CUT], lambda d: d < CUT), (">", [CUT], lambda d: d > CUT), ("=", ["2024-02-12"], lambda d: d == "2024-02-12"),
    ("between", ["2024-01-15", CUT], lambda d: "2024-01-15" <= d <= CUT)], ids=["before", "after", "equals", "between"])
def test_a_date_condition_counts_days_in_the_table_the_plot_and_the_count_plot(store_path, data, extra, condition, value, keep):
    day = [d[:10] for d in extra["sampled"]]
    inside = np.array([keep(d) for d in day])
    want = int(inside.sum())
    assert 0 < want < N
    answer = run(doc([crit("sampled", condition, value, "date")]), store_path)
    assert passing(answer) == nh.held("int", want)
    assert drawn(answer) == nh.held("int", want)
    population = data.obs["population"].astype(str).to_numpy()
    levels = sorted(set(population))
    rows_in = [int(np.count_nonzero(inside & (population == p))) for p in levels]
    rows_out = [int(np.count_nonzero(~inside & (population == p))) for p in levels]
    counts = np.asarray(grid(answer)["value"])
    assert sorted(map(tuple, counts.tolist())) == sorted([tuple(rows_in), tuple(rows_out)]), counts


def _title_only(key, condition, value, kind="date"):
    return {"condition": condition, "data": key, "type": kind, "value": value}      # no origData: the column is found by its title


@pytest.mark.parametrize("column", ["sampled", "dmix"])
@pytest.mark.parametrize("condition,value,keep", [("<", [CUT], lambda d: d < CUT), ("=", ["2024-02-12"], lambda d: d == "2024-02-12")], ids=["before", "equals"])
def test_a_criterion_that_names_its_column_by_title_only_gets_the_type_of_that_column(store_path, extra, column, condition, value, keep):
    """The page takes the type column as the first column whose title is the criterion's ``data`` or whose key is its ``origData``: a date column
    named by title alone is compared by day, as one named by key is. The counts are independent day counts."""
    days = [c[:10] if isinstance(c, str) and len(c) >= 10 else None for c in extra[column]]
    want = sum(1 for d in days if d is not None and keep(d))
    assert 0 < want < N
    answer = run(doc([_title_only(column, condition, value)], columns=(column, "population")), store_path)
    assert passing(answer) == nh.held("int", want)
    by_key = run(doc([crit(column, condition, value, "date")], columns=(column, "population")), store_path)
    assert passing(by_key) == passing(answer)                                          # naming it both ways gives the same rows


def test_a_title_only_criterion_on_an_obsm_column_is_found_by_its_page_title(store_path, data):
    cut = float(np.median(data.obsm["X_umap"][:, 0]))
    want = int(np.count_nonzero(data.obsm["X_umap"][:, 0] > cut))
    assert 0 < want < N
    document = doc([{"condition": ">", "data": "X_umap:0", "type": "num", "value": [str(cut)]}], plot=False)
    document["view"]["layout"]["panelConfigs"]["cell-table-a"]["columns"] = [{"type": "obsm", "key": "X_umap", "column": "0"}]
    assert passing(run(document, store_path)) == nh.held("int", want)


@pytest.mark.parametrize("bad", [None, "x"], ids=["null", "text"])
def test_an_unbuildable_date_criterion_clears_the_whole_filter(store_path, bad):
    only = crit("population", "=", ["group_c"])
    answer = run(doc([only, crit("sampled", "between", bad, "date")]), store_path)
    assert passing(answer) == nh.held("int", N)
    assert drawn(answer) == nh.held("int", N)


def test_a_grouping_from_a_table_on_dates_reads_the_days(store_path, data, extra):
    inside = np.array([d[:10] < CUT for d in extra["sampled"]])
    answer = run(doc([crit("sampled", "<", [CUT], "date")], grouping=True), store_path)
    sizes = nh.number(answer, "cell-grouping-b#groups", "groups.build", "sizes")["value"]
    population = data.obs["population"].astype(str).to_numpy()
    want = sorted(int(np.count_nonzero(m)) for m in [inside & (population == p) for p in sorted(set(population))] + [~inside & (population == p) for p in sorted(set(population))] if m.any())
    assert sorted(sizes) == want, sizes


# ------------------------------------------------------------------------------------------------ the type each column gets

def _types(monkeypatch, store_path, criteria, columns):
    """The type of each column the filter read, by the column's label, and the answer; those types are the ones the reference was given."""
    read, given = {}, []
    real, column = ref_rows.table_rows, cellplot._table_column

    def spy(n, cols, config):
        given.append([c["type"] for c in cols])
        return real(n, cols, config)

    def reading(ctx, node_id):
        cells, kind = column(ctx, node_id)
        read[node_id.partition("#column:")[2]] = kind
        return cells, kind

    monkeypatch.setattr(ref_rows, "table_rows", spy)
    monkeypatch.setattr(cellplot, "_table_column", reading)
    answer = run(doc(criteria, columns=columns, plot=False), store_path)
    assert given == [list(read.values())], (given, read)
    return read, answer


@pytest.mark.parametrize("column,condition,value,kind,expected", [
    ("sampled", "<", [CUT], "date", "date"),
    ("tagged", "starts", ["b"], "html", "html"),                        # a cell holds a tag
    ("endblank", "=", ["left"], "string", "html"),                      # the last cell is empty
    ("label", ">", ["5"], "num", "num"),
    ("blanks", "=", ["left"], "string", "string"),
    ("population", "=", ["group_a"], "string", "string"),
], ids=["date", "html-tag", "html-last-empty", "numeric-labels", "string", "category"])
def test_a_named_column_has_the_type_the_page_gives_it(monkeypatch, store_path, column, condition, value, kind, expected):
    seen, answer = _types(monkeypatch, store_path, [crit(column, condition, value, kind)], (column, "population") if column != "population" else ("population",))
    assert seen == {column: expected}, seen
    assert passing(answer).get("by") == "server", passing(answer)


def test_a_column_over_the_distinct_value_line_is_az_text(monkeypatch, store_path, data):
    monkeypatch.setattr(_table_columns, "VALUE_LIST_MAX", 2)             # the fixture has 9,000 cells: the line is lowered to reach it
    seen, _ = _types(monkeypatch, store_path, [crit("population", "=", ["group_a"])], ("population",))
    assert seen == {"population": "az-text"}, seen


def test_a_missing_value_is_no_value_of_the_list(monkeypatch):
    monkeypatch.setattr(_table_columns, "VALUE_LIST_MAX", 2)
    assert _table_columns.column_type("obs", ["a", None, "b"], "string") == "string"
    assert _table_columns.column_type("obs", ["a", None, "b", "c"], "string") == "az-text"
    assert _table_columns.column_type("obs", [1.0, None, 2.0], "num") == "az-num", "a column of numbers counts it"


def test_a_column_a_condition_does_not_name_is_not_typed(monkeypatch, store_path):
    seen, answer = _types(monkeypatch, store_path, [crit("population", "=", ["group_a"])], ("hexy", "population"))
    assert seen == {"population": "string"}, seen                      # not named: not read, so no page type needed and no refusal
    assert passing(answer).get("by") == "server", passing(answer)


# ------------------------------------------------------------------------------------------------ numbers at that type

def test_numeric_labels_compare_as_numbers(store_path, extra):
    label = np.array([int(v) for v in extra["label"]])
    for condition, value, keep in (("<", ["2"], label < 2), (">", ["5"], label > 5), ("<", ["10"], label < 10), ("between", ["2", "4"], (label >= 2) & (label <= 4))):
        answer = run(doc([crit("label", condition, value, "num")], columns=("label", "population")), store_path)
        assert passing(answer) == nh.held("int", int(keep.sum())), (condition, value)
        assert drawn(answer) == nh.held("int", int(keep.sum())), (condition, value)


def test_an_html_column_strips_its_tags(store_path, extra):
    cells = np.array([c.replace("<b>", "").replace("</b>", "").replace("<i>", "").replace("</i>", "") for c in extra["tagged"]])
    want = int(np.count_nonzero(np.char.startswith(cells.astype(str), "b")))
    string_rows = int(np.count_nonzero(np.char.startswith(extra["tagged"].astype(str), "b")))
    assert want != string_rows
    answer = run(doc([crit("tagged", "starts", ["b"], "html")], columns=("tagged", "population")), store_path)
    assert passing(answer) == nh.held("int", want)
    assert drawn(answer) == nh.held("int", want)


def test_an_az_text_column_has_no_value_list_so_an_empty_equals_is_not_filled(monkeypatch, store_path, extra):
    empties = int(np.count_nonzero(extra["blanks"] == ""))
    assert 0 < empties < N
    document = doc([crit("blanks", "=", [""])], columns=("blanks", "population"))
    assert passing(run(document, store_path)) == nh.held("int", empties)          # a list column: the empty option is chosen
    monkeypatch.setattr(_table_columns, "VALUE_LIST_MAX", 2)
    assert passing(run(document, store_path)) == nh.held("int", empties)          # saved from a list: it asks "is empty" of a typed column too
    typed = doc([{**crit("blanks", "=", [""]), "type": "az-text"}], columns=("blanks", "population"))
    assert passing(run(typed, store_path)) == nh.held("int", N)                   # saved from a typed box: an empty value filters nothing


# ------------------------------------------------------------------------------------------------ a type that is not known is refused

@pytest.mark.parametrize("column,condition,value,kind", [
    ("hexy", "=", ["12"], "string"), ("formatted", "=", ["12"], "string"), ("impossible", "<", [CUT], "date")], ids=["hex", "formatted", "impossible-day"])
def test_a_column_of_an_unknown_type_is_refused_everywhere_it_is_read(store_path, column, condition, value, kind):
    assert _table_columns.column_type("obs", [str(v) for v in _extra()[column]], "string") is None
    answer = run(doc([crit(column, condition, value, kind)], columns=(column, "population"), grouping=True), store_path)
    for element, rule, output in (("cell-table-a#filter", "table.filter", "passing"), ("cell-plot-b#mask", "points.drop", "drawn"), ("cell-count-d#counts", "grid.counts", "counts")):
        made = nh.number(answer, element, rule, output)
        assert made.get("value") is None and made.get("why") == "refused", (element, made)
    said = nh.number(answer, "cell-table-a#filter", "table.filter", "passing")
    assert said.get("reason") == "table_column_type"
    assert "number of rows under the table" in said["hint"] and "ask the user" in said["hint"], "the agent is told what it can do"
    groups = nh.number(answer, "cell-grouping-b#groups", "groups.build", "sizes")
    assert groups.get("value") is None and groups.get("why") == "refused", groups

