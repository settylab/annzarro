"""Which column a table criterion means: decided once, in the builder, and read by the numbers (table, mask, count grid, grouping) and by the
exported script. Both are held to the reference at column types written by hand (``TYPES``), in the document's column order. A criterion is bound to
columns, skipped as the page skips it, or undecided: then neither side gives a number."""
import re

import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec import adapters, elements as el
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.reference import rows as ref_rows, scores as ref_scores
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run as run_script

N = st.N_OBS
I = np.arange(N)
DAYS = (pd.Timestamp("2024-01-01") + pd.to_timedelta(I % 90, unit="D")).strftime("%Y-%m-%d").to_numpy()


def _extra():
    dmix = np.array([None if k % 7 == 0 else ("" if k % 11 == 0 else DAYS[k] + (" 08:15" if k % 3 == 0 else "")) for k in I], dtype=object)
    dmix[-1] = None                                                   # last cell empty: still a date column
    dimp = DAYS.astype(object).copy(); dimp[5] = "2023-02-29"         # one impossible day among real ones
    dhour = DAYS.astype(object).copy(); dhour[7] = "2024-01-05T24:00"
    dslash = DAYS.astype(object).copy(); dslash[9] = "2024/01/05"
    labe = np.array([None if k % 13 == 0 else str(k % 20) for k in I], dtype=object)
    htmlnone = np.array(["alpha" if k % 2 else "beta" for k in I], dtype=object); htmlnone[-1] = None
    htmlmid = np.array(["alpha" if k % 2 else "beta" for k in I], dtype=object); htmlmid[100] = None
    tag = np.array(["<span>x</span>" if k % 3 == 0 else ("x" if k % 3 == 1 else "yx") for k in I], dtype=object)
    return {"dmix": dmix, "dimp": dimp, "dhour": dhour, "dslash": dslash, "labe": labe, "htmlnone": htmlnone, "htmlmid": htmlmid, "tag": tag,
            "nbsp": np.where(I % 2 == 0, "12\u00a0", "3").astype(object), "pct": np.where(I % 2 == 0, "50%", "3").astype(object),
            "bin": np.where(I % 2 == 0, "0b11", "3").astype(object), "dash": np.where(I % 2 == 0, "-", "3").astype(object),
            "expo": np.where(I % 2 == 0, "1e3", "3").astype(object)}


def _day(cell):
    return cell[:10] if isinstance(cell, str) and len(cell) >= 10 else None


DATE_TESTS = {
    "=": (["2024-02-12"], lambda k, v: k == v[0]), "!=": (["2024-02-12"], lambda k, v: k != v[0]),
    "<": (["2024-02-10"], lambda k, v: k < v[0]), ">": (["2024-02-10"], lambda k, v: k > v[0]),
    "between": (["2024-02-10", "2024-01-15"], lambda k, v: min(v) <= k <= max(v)),        # reversed bounds: the page orders them
    "!between": (["2024-01-15", "2024-02-10"], lambda k, v: not (v[0] <= k <= v[1])),
}

EXTRA = {**_extra(),
         "X_umap:0": np.array([DAYS[(k * 7) % N] for k in I], dtype=object),            # titled as the obsm column, a date column
         "obs_labe_main": np.array([str((k * 3) % 20) for k in I], dtype=object),          # titled as the KEY of ``labe``
         "counts: gene_01": np.array([DAYS[(k * 5) % N] for k in I], dtype=object)}        # titled as the layer column
TYPES = {"dmix": "date", "labe": "num", "htmlnone": "html", "tag": "html", "expo": "num", "population": "string", "X_umap:0": "date",
         "obs_labe_main": "num", "counts: gene_01": "date", "htmlmid": "string", "measure": "num", "signed": "num"}


@pytest.fixture(scope="module")
def data():
    base = st.make_data(st.SEED)
    return st.PlotData(base.obs.assign(**{k: pd.Categorical(v) for k, v in EXTRA.items()}), base.x, base.counts, base.obsm)


@pytest.fixture(scope="module")
def store_path(tmp_path_factory, data):
    return st._write_store(str(tmp_path_factory.mktemp("probe_f1") / "plot.zarr"), "csc", data)


def t(data, condition, value, **more):
    return {"condition": condition, "data": data, "type": "string", "value": value, **more}


def obs(*keys):
    return [{"type": "obs", "key": k} for k in keys]


UMAP0, UMAP1 = {"type": "obsm", "key": "X_umap", "column": "0"}, {"type": "obsm", "key": "X_umap", "column": "1"}
LAYER = {"type": "layer", "key": "counts", "column": "gene_01"}


def doc(criteria, columns, logic="AND", others=True, more=None):
    f = {"source": {"type": "table", "key": "cell-table-a"}}
    configs = {"cell-table-a": {"id": "cell-table-a", "columns": columns, "searchBuilderEnabled": True, "searchBuilderConfig": {"logic": logic, "criteria": criteria}}}
    if others:
        configs.update({
            "cell-plot-b": {"id": "cell-plot-b", **cs.umap(color=cs.obs("measure")), "tableFilter": "cell-table-a", "removeNonTableEntries": True},
            "cell-count-d": {"id": "cell-count-d", "version": 1, "mode": "heatmap", "x": f, "y": cs.source("population")},
            "cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": [f, {"source": cs.obs("population")}]},
            "cell-plot-h": {"id": "cell-plot-h", **cs.umap(color={"type": "cell-group", "key": "cell-grouping-g"})}})
    configs.update(more or {})
    return cs.panel_set("probe-f1", configs)


def page_columns(columns, data):
    """The table's columns in the document's order, titles and keys as table-data.js gives them, types by hand."""
    out = []
    for c in columns:
        if c["type"] == "obs":
            v = data.obs[c["key"]]
            cells = [None if x != x or x is None else x for x in v.astype(object)]
            out.append({"key": f"obs_{c['key']}_main".replace(" ", "_"), "title": c["key"], "type": TYPES[c["key"]], "values": cells})
        elif c["type"] == "obsm":
            out.append({"key": f"obsm_{c['key']}_{c['column']}", "title": f"{c['key']}:{c['column']}", "type": "num",
                        "values": [float(x) for x in data.obsm[c["key"]][:, int(c["column"])]]})
        else:
            col = _dense(data.counts)[:, st.GENES.index(c["column"])]
            out.append({"key": f"layer_{c['key']}_{c['column']}", "title": f"{c['key']}: {c['column']}", "type": "num", "values": [float(x) for x in col]})
    return out


def _dense(m):
    return np.asarray(m.todense()) if hasattr(m, "todense") else np.asarray(m)


def page_rows(criteria, columns, data, logic="AND"):
    return ref_rows.table_rows(N, page_columns(columns, data), {"logic": logic, "criteria": criteria})


def passing(answer):
    return nh.number(answer, "cell-table-a#filter", "table.filter", "passing")


def script_rows(document, tmp_path, store):
    """``(returncode, rows or None)`` of the exported script's table filter; None is a stop or pseudocode."""
    spec = build(document, dataset=nh.DATASET)
    done, numbers, _ = run_script(adapters.full_script(spec, limit=10 ** 7), tmp_path, "--numbers", "x", store=store)
    return done, (numbers or {}).get("cell-table-a#filter")


def check(criteria, columns, data, store, tmp_path, logic="AND", script=True, everywhere=True, trivial=False):
    want = page_rows(criteria, columns, data, logic)
    assert trivial or 0 < want.size < N, want.size
    document = doc(criteria, columns, logic, others=everywhere)
    answer = nh.run(document, store, strict=False)
    got = {"numbers": passing(answer).get("value", passing(answer).get("why"))}
    if script:
        done, rows = script_rows(doc(criteria, columns, logic, others=False), tmp_path, store)
        got["script"] = "stop" if rows is None else len(rows)
        got["script_same_rows"] = rows is None or rows == want.tolist()
    expected = {"numbers": int(want.size), **({"script": int(want.size), "script_same_rows": True} if script else {})}
    assert got == expected
    if everywhere:
        assert nh.number(answer, "cell-plot-b#mask", "points.drop", "drawn") == nh.held("int", int(want.size))
        inside = np.zeros(N, bool); inside[want] = True
        pop = data.obs["population"].astype(str).to_numpy()
        sizes = [int(np.count_nonzero(m & (pop == p))) for m in (inside, ~inside) for p in sorted(set(pop))]
        assert sorted(nh.number(answer, "cell-grouping-g#groups", "groups.build", "sizes")["value"]) == sorted(x for x in sizes if x)
        grid = np.asarray(nh.number(answer, "cell-count-d#counts", "grid.counts", "counts")["value"])
        if 0 < want.size < N:
            assert sorted(grid.ravel().tolist()) == sorted(sizes)


# ---------------------------------------------------------------------------------------- every kind, at the five places

NUMS = [("=", ["7"]), ("!=", ["7"]), ("<", ["10"]), ("<=", ["10"]), (">", ["9"]), (">=", ["10"]), ("between", ["2", "12"]), ("!between", ["2", "12"]), ("null", []), ("!null", [])]
HTML = [("=", ["x"]), ("!=", ["x"]), ("starts", ["x"]), ("!starts", ["x"]), ("ends", ["yx"]), ("!ends", ["yx"]), ("contains", ["y"]), ("!contains", ["y"])]
BLANK = [("=", ["alpha"]), ("!=", ["alpha"]), ("null", []), ("!null", []), ("=", [""])]
DATES = [(c, v) for c, (v, _) in DATE_TESTS.items()] + [("null", []), ("!null", [])]
KINDS = [(k, c, v) for k, cases in (("labe", NUMS), ("tag", HTML), ("htmlnone", BLANK), ("dmix", DATES)) for c, v in cases]


@needs_run
@pytest.mark.parametrize("column,condition,value", KINDS, ids=[f"{k}-{c}-{n}" for n, (k, c, v) in enumerate(KINDS)])
def test_every_condition_by_title(column, condition, value, data, store_path, tmp_path):
    check([t(column, condition, value)], obs("population", column), data, store_path, tmp_path)


def test_dates_by_title_against_days(data, store_path):
    for condition, (value, keep) in DATE_TESTS.items():
        want = sum(1 for c in EXTRA["dmix"] if _day(c) is not None and keep(_day(c), value))
        assert passing(nh.run(doc([t("dmix", condition, value)], obs("dmix"), others=False), store_path, strict=False)) == nh.held("int", want)


@needs_run
def test_nested_groups_by_title(data, store_path, tmp_path):
    inner = {"logic": "OR", "criteria": [t("dmix", "<", ["2024-01-20"]), {"logic": "AND", "criteria": [t("labe", ">", ["9"]), t("tag", "=", ["x"])]}]}
    check([t("population", "!=", ["group_c"]), inner], obs("dmix", "population", "tag", "labe"), data, store_path, tmp_path)


@needs_run
@pytest.mark.parametrize("column,condition,value", [("dimp", "<", ["2024-02-10"]), ("dhour", "<", ["2024-02-10"]), ("dslash", "<", ["2024-02-10"]),
                                                    ("nbsp", "=", ["12"]), ("pct", "<", ["10"]), ("bin", "=", ["3"]), ("dash", "<", ["10"])])
def test_unknown_types_stop_by_title(column, condition, value, store_path, tmp_path):
    document = doc([t(column, condition, value)], obs(column, "population"))
    answer = nh.run(document, store_path, strict=False)
    for element, rule, output in (("cell-table-a#filter", "table.filter", "passing"), ("cell-plot-b#mask", "points.drop", "drawn"),
                                  ("cell-count-d#counts", "grid.counts", "counts"), ("cell-grouping-g#groups", "groups.build", "sizes")):
        assert nh.number(answer, element, rule, output).get("value") is None, element
    done, rows = script_rows(document, tmp_path, store_path)
    assert rows is None


# ---------------------------------------------------------------------------------------- which column: titles and keys that meet

DAY = ["2024-02-10"]
MEET = {
    # two columns of one title: the type of the first, the cells of the last
    "same-title-date-first": ([t("X_umap:0", ">", ["0"])], obs("X_umap:0") + [UMAP0]),
    "same-title-num-first": ([t("X_umap:0", ">", ["0"])], [UMAP0] + obs("X_umap:0")),
    "same-title-date-cond": ([t("X_umap:0", "<", DAY)], [UMAP0] + obs("X_umap:0")),
    "same-title-keyed-last": ([t("X_umap:0", "<", DAY, origData="obs_X_umap:0_main")], [UMAP0] + obs("X_umap:0")),
    "same-title-keyed-last-num": ([t("X_umap:0", ">", ["0"], origData="obsm_X_umap_0")], obs("X_umap:0") + [UMAP0]),
    "same-title-keyed-first": ([t("X_umap:0", ">", ["0"], origData="obsm_X_umap_0")], [UMAP0] + obs("X_umap:0")),
    "same-title-keyed-first-date": ([t("X_umap:0", "<", DAY, origData="obs_X_umap:0_main")], obs("X_umap:0") + [UMAP0]),
    "same-title-layer": ([t("counts: gene_01", ">", ["0"])], obs("counts: gene_01") + [LAYER]),
    "same-title-layer-rev": ([t("counts: gene_01", ">", ["0"])], [LAYER] + obs("counts: gene_01")),
    # a title that is another column's key
    "title-is-key": ([t("obs_labe_main", "<", ["5"])], obs("labe", "obs_labe_main")),
    "title-is-key-and-key": ([t("labe", "<", ["5"], origData="obs_labe_main"), t("obs_labe_main", ">", ["9"])], obs("labe", "obs_labe_main")),
    "title-is-key-and-key-rev": ([t("labe", "<", ["5"], origData="obs_labe_main"), t("obs_labe_main", ">", ["9"])], obs("obs_labe_main", "labe")),
    # origData and data name different columns
    "differ-type-first-A": ([t("labe", "<", ["10"], origData="obs_dmix_main")], obs("dmix", "labe")),
    "differ-type-first-B": ([t("labe", "<", ["10"], origData="obs_dmix_main")], obs("labe", "dmix")),
    "differ-str": ([t("labe", "=", ["7"], origData="obs_population_main")], obs("population", "labe")),
    "differ-str-rev": ([t("labe", "=", ["7"], origData="obs_population_main")], obs("labe", "population")),
    "differ-umap": ([t("labe", "<", ["5"], origData="obsm_X_umap_0")], obs("labe") + [UMAP0]),
    # a stale title beside a title-only criterion on the same column
    "stale-and-title": ([t("Old name", "<", ["12"], origData="obs_labe_main"), t("labe", ">", ["4"])], obs("labe", "population")),
    # one obs key and two dimensions of one obsm key: the labels are the column keys
    "two-dims": ([t("X_umap:1", ">", ["0"])], [UMAP0, UMAP1] + obs("population")),
    "layer": ([t("counts: gene_01", ">", ["0"])], [LAYER] + obs("population")),
    # two criteria whose order is not the columns' order
    "criteria-reversed": ([t("population", "=", ["group_a"]), t("labe", "<", ["10"])], obs("labe", "population")),
}


@needs_run
@pytest.mark.parametrize("name", list(MEET))
def test_which_column(name, data, store_path, tmp_path):
    criteria, columns = MEET[name]
    check(criteria, columns, data, store_path, tmp_path, everywhere=False, trivial=True)


# ---------------------------------------------------------------------------------------- columns whose title neither side knows: a number is wrong

def outcome(document, store, tmp_path):
    answer = nh.run(document, store, strict=False)
    done, rows = script_rows(document, tmp_path, store)
    return {"numbers": passing(answer).get("value"), "script": None if rows is None else len(rows)}


GROUPING = {"cell-grouping-b": {"id": "cell-grouping-b", "version": 1, "title": "My groups", "partitionings": [{"source": cs.obs("population")}]}}
GCOL = {"type": "cell-group", "key": "cell-grouping-b", "label": "My groups"}
SIG = {"gene-signature-s": cs.signature("gene-signature-s", st.GENES[:3])}
SCOL = {"type": "gene-score", "key": "gene-signature-s", "column": "zscore_mean", "label": "My score"}
DERIVED = {"type": "derived", "key": "signed - 1 x measure", "column": "", "expr": {"y": cs.obs("signed"), "x": cs.obs("measure"), "m": 1}}
UNDECIDED = {
    "group-title": ([t("My groups", "=", ["group_a"])], [GCOL] + obs("population"), GROUPING),
    "score-title": ([t("My score", ">", ["0"])], [SCOL] + obs("population"), SIG),
    "derived-title": ([t(DERIVED["key"], ">", ["0"])], [DERIVED] + obs("population"), {}),
    "derived-key": ([t(DERIVED["key"], ">", ["0"], origData="derived_signed_-_1_x_measure_main")], [DERIVED] + obs("population"), {}),
    "cell-id-title": ([t("Cell ID", "contains", ["7"])], obs("population"), {}),
    "cell-id-key": ([t("Cell ID", "contains", ["7"], origData="_index")], obs("population"), {}),
    "cell-id-key-alone": ([t("Barcode", "contains", ["7"], origData="_index")], obs("population"), {}),
    "gene-id-title": ([t("Gene ID", "contains", ["7"])], obs("population"), {}),
    "key-of-no-column": ([t("Old name", "=", ["group_a"], origData="obs_gone_main")], obs("population"), {}),
    "unmatched-title-beside-a-group-column": ([t("nothing", "=", ["group_a"])], [GCOL] + obs("population"), GROUPING),
    "layer-title-not-shown": ([t("counts: gene_01 (not shown)", ">", ["0"])], [LAYER] + obs("population"), {}),
    "one-of-two": ([t("population", "=", ["group_a"]), t("My groups", "=", ["group_a"])], [GCOL] + obs("population"), GROUPING),
    "nested": ([{"logic": "OR", "criteria": [t("population", "=", ["group_a"]), t("Cell ID", "contains", ["7"])]}], obs("population"), {}),
    "title-of-a-group-and-of-a-column": ([t("population", "=", ["group_a"])], [{**GCOL, "label": "population"}] + obs("population"),
                                         {"cell-grouping-b": {**GROUPING["cell-grouping-b"], "title": "population"}}),
}


@needs_run
@pytest.mark.parametrize("name", list(UNDECIDED))
def test_a_criterion_whose_column_is_not_known_is_a_stop_not_every_row(name, store_path, tmp_path):
    criteria, columns, more = UNDECIDED[name]
    assert outcome(doc(criteria, columns, others=False, more=more), store_path, tmp_path) == {"numbers": None, "script": None}


@needs_run
@pytest.mark.parametrize("name", ["cell-id-title", "group-title", "derived-key"])
def test_the_script_names_the_stop(name, store_path, tmp_path):
    criteria, columns, more = UNDECIDED[name]
    done, rows = script_rows(doc(criteria, columns, others=False, more=more), tmp_path, store_path)
    assert rows is None and done.returncode == 0
    assert re.search(r'^not computed: "cell-table-a#filter" \(a condition is not computed because [a-z ]+\)$', done.stderr, re.M), done.stderr[-800:]


def test_every_reason_is_words_alone():
    """A reason of the script's is letters, spaces and hyphens, so that no text of a document can be taken for one."""
    import ast
    import inspect
    calls = [n for n in ast.walk(ast.parse(inspect.getsource(el))) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "undecided"]
    whys = [n.args[0].value for n in calls]
    assert len(whys) >= 8 and all(re.fullmatch(r"[A-Za-z][A-Za-z -]*", w) for w in whys), whys


@pytest.mark.parametrize("name", list(UNDECIDED))
def test_everything_that_reads_the_table_is_refused_with_it(name, store_path):
    criteria, columns, more = UNDECIDED[name]
    answer = nh.run(doc(criteria, columns, more=more), store_path, strict=False)
    assert passing(answer).get("why") == "refused" and passing(answer).get("reason") == "table_criterion", passing(answer)
    for element, rule, output in (("cell-plot-b#mask", "points.drop", "drawn"), ("cell-count-d#counts", "grid.counts", "counts"), ("cell-grouping-g#groups", "groups.build", "sizes")):
        assert nh.number(answer, element, rule, output).get("value") is None, element


@needs_run
@pytest.mark.parametrize("criteria,want", [([t("nothing", "=", ["x"])], N), ([t("nothing", "=", ["x"]), t("population", "=", ["group_a"])], None)], ids=["alone", "beside-another"])
def test_a_title_no_column_has_is_skipped_where_every_title_is_known(criteria, want, data, store_path, tmp_path):
    want = int((data.obs["population"].astype(str) == "group_a").sum()) if want is None else want
    assert outcome(doc(criteria, obs("labe", "population"), others=False), store_path, tmp_path) == {"numbers": want, "script": want}


@pytest.mark.parametrize("criteria", [[], [t("nothing", "=", ["x"])]], ids=["no-condition", "a-title-no-column-has"])
def test_a_gene_table_is_never_given_the_number_of_cells(criteria, store_path):
    """Its rows are genes, which the evaluator does not read: refused, not the cells of the dataset."""
    config = {"id": "gene-table-a", "columns": [], "searchBuilderEnabled": True, "searchBuilderConfig": {"logic": "AND", "criteria": criteria}}
    answer = nh.run(cs.panel_set("genes", {"gene-table-a": config}), store_path, strict=False)
    got = nh.number(answer, "gene-table-a#filter", "table.filter", "passing")
    assert got.get("value") is None and got.get("reason") == "gene_axis", got


# ---------------------------------------------------------------------------------------- a grouping or a score as a column, in the form the page writes

GROUP_KEY, SCORE_KEY = "cell-group_cell-grouping-b_main", "gene-score_gene-signature-s_zscore_mean"


def everywhere(criteria, columns, more, inside, data, store):
    """The table, the plot, the count grid and the grouping built from the table hold the rows ``inside``."""
    want = int(inside.sum())
    assert 0 < want < N
    answer = nh.run(doc(criteria, columns, more=more), store, strict=False)
    pop = data.obs["population"].astype(str).to_numpy()
    sizes = [int(np.count_nonzero(m & (pop == p))) for m in (inside, ~inside) for p in sorted(set(pop))]
    assert passing(answer) == nh.held("int", want)
    assert nh.number(answer, "cell-plot-b#mask", "points.drop", "drawn") == nh.held("int", want)
    assert sorted(np.asarray(nh.number(answer, "cell-count-d#counts", "grid.counts", "counts")["value"]).ravel().tolist()) == sorted(sizes)
    assert sorted(nh.number(answer, "cell-grouping-g#groups", "groups.build", "sizes")["value"]) == sorted(x for x in sizes if x)


@pytest.mark.parametrize("condition,value,keep", [("=", ["group_a"], lambda p: p == "group_a"), ("!=", ["group_a"], lambda p: p != "group_a"),
                                                  ("contains", ["_B"], lambda p: p == "group_b")])
def test_a_condition_on_a_grouping_column_filters_by_the_names_of_its_groups(condition, value, keep, data, store_path):
    inside = np.array([keep(p) for p in data.obs["population"].astype(str)])
    everywhere([t("My groups", condition, value, origData=GROUP_KEY)], [GCOL] + obs("population"), GROUPING, inside, data, store_path)


def test_a_cell_in_no_group_reads_as_the_page_writes_it(data, store_path):
    """The levels a factor leaves out are in no group: the page's cell says ``Not in any group`` (tests/browser/test_group_table_column.py)."""
    part = {"source": cs.obs("population"), "levels": ["c:group_a", "c:group_b"], "rest": "exclude"}
    more = {"cell-grouping-b": {**GROUPING["cell-grouping-b"], "partitionings": [part]}}
    inside = ~data.obs["population"].astype(str).isin(["group_a", "group_b"]).to_numpy()
    everywhere([t("My groups", "=", ["Not in any group"], origData=GROUP_KEY)], [GCOL] + obs("population"), more, inside, data, store_path)


NAMED_BY_THE_PAGE = {
    "two-factors": {"partitionings": [{"source": cs.obs("population")}, {"source": cs.obs("tag")}]},
    "a-renamed-level": {"partitionings": [{"source": cs.obs("population"), "labels": {"c:group_a": "Alpha"}}]},
    "a-renamed-group": {"groupOverrides": [{"name": "group_a", "label": "Alpha"}]},
    "a-group-turned-off": {"visible": {"mode": "except", "keys": [["c:group_a"]]}},
    "bins": {"partitionings": [{"source": cs.obs("signed"), "binning": {"method": "equal_width", "bins": 3}}]},
}


@pytest.mark.parametrize("name", list(NAMED_BY_THE_PAGE))
def test_a_grouping_whose_group_names_are_the_pages_is_refused(name, store_path):
    more = {"cell-grouping-b": {**GROUPING["cell-grouping-b"], **NAMED_BY_THE_PAGE[name]}}
    answer = nh.run(doc([t("My groups", "=", ["group_b"], origData=GROUP_KEY)], [GCOL] + obs("population"), more=more), store_path, strict=False)
    for element, rule, output in (("cell-table-a#filter", "table.filter", "passing"), ("cell-plot-b#mask", "points.drop", "drawn"),
                                  ("cell-count-d#counts", "grid.counts", "counts"), ("cell-grouping-g#groups", "groups.build", "sizes")):
        assert nh.number(answer, element, rule, output).get("value") is None, element


def _mean(data):
    return np.asarray(_dense(data.x), dtype=np.float64)[:, :3].mean(axis=1)


@pytest.mark.parametrize("panel_method", ["zscore_mean", "mean"])
def test_a_condition_on_a_score_column_filters_by_the_method_the_column_names(panel_method, data, store_path):
    """The column's own method is scored, whatever the signature shows; the mean of three genes is an independent number."""
    score = _mean(data)
    cut = float(np.round(np.median(score), 3)) + 0.00051
    assert np.abs(score - cut).min() > 1e-6                              # no cell sits where a float32 could cross the cut
    more = {"gene-signature-s": cs.signature("gene-signature-s", st.GENES[:3], method=panel_method)}
    column = {**SCOL, "column": "mean"}
    everywhere([t("My score", ">", [repr(cut)], origData="gene-score_gene-signature-s_mean")], [column] + obs("population"), more, score > cut, data, store_path)


def test_a_condition_on_the_default_score_column_agrees_with_the_signatures_own_score(data, store_path):
    score = ref_scores.gene_score(data.x, [0, 1, 2], [], "zscore_mean", clip=10.0)
    inside = np.asarray(score) > 0.25
    assert np.abs(np.asarray(score) - 0.25).min() > 1e-6
    everywhere([t("My score", ">", ["0.25"], origData=SCORE_KEY)], [SCOL] + obs("population"), SIG, inside, data, store_path)


@needs_run
@pytest.mark.parametrize("name", ["group", "score"])
def test_the_script_stops_on_a_grouping_or_score_column(name, store_path, tmp_path):
    """A named stop: the script holds the groups' ids and the signature's own method, not the names and the method of the column."""
    criteria, columns, more = {"group": ([t("My groups", "=", ["group_a"], origData=GROUP_KEY)], [GCOL] + obs("population"), GROUPING),
                               "score": ([t("My score", ">", ["0"], origData=SCORE_KEY)], [SCOL] + obs("population"), SIG)}[name]
    done, rows = script_rows(doc(criteria, columns, others=False, more=more), tmp_path, store_path)
    assert rows is None and 'not computed: "cell-table-a#filter" (' in done.stderr, done.stderr[-800:]


@needs_run
def test_a_column_named_in_full_is_filtered_beside_a_grouping_column(data, store_path, tmp_path):
    """A grouping column's title is the page's, but it is one of few: a condition on another column of the table is not held up by it."""
    criteria, columns = [t("population", "=", ["group_a"], origData="obs_population_main")], [GCOL] + obs("population")
    want = int((data.obs["population"].astype(str) == "group_a").sum())
    assert outcome(doc(criteria, columns, others=False, more=GROUPING), store_path, tmp_path) == {"numbers": want, "script": want}


# ---------------------------------------------------------------------------------------- a key and no title, and a group with no logic

@needs_run
@pytest.mark.parametrize("name", ["key-only", "key-only-beside", "null-title", "group-without-logic"])
def test_a_criterion_with_no_title_is_read_as_the_page_reads_it(name, data, store_path, tmp_path):
    """The page's answers are the vectors ``a key and no title ...``: no ``data`` selects no column, a ``data`` of null leaves the key to select."""
    a = (data.obs["population"].astype(str) == "group_a").to_numpy()
    key_only = {"condition": "=", "origData": "obs_population_main", "type": "string", "value": ["group_a"]}
    other = t("population", "=", ["group_b"], origData="obs_population_main")
    criteria, want = {"key-only": ([key_only], N), "key-only-beside": ([key_only, other], int((data.obs["population"].astype(str) == "group_b").sum())),
                      "null-title": ([{**key_only, "data": None}], int(a.sum())),
                      "group-without-logic": ([{"criteria": [{**key_only, "data": "population"}]}], int(a.sum()))}[name]
    assert outcome(doc(criteria, obs("population"), others=False), store_path, tmp_path) == {"numbers": want, "script": want}


OBSP = {"type": "obsp", "key": "conn", "column": "cell_0005"}


@needs_run
@pytest.mark.parametrize("name,title", [("plain", "{n}"), ("suffix", "{n} (not shown)"), ("suffix-keyed", "{n} (not shown)")])
def test_obsp_titles(name, title, data, tmp_path, tmp_path_factory):
    """A cell-by-cell matrix column, the document's subset leaving its cell out for ``suffix`` (the page then adds the words)."""
    import scipy.sparse as sp
    from annzarro.tests import zarr_compat
    path = st._write_store(str(tmp_path / "obsp.zarr"), "csc", data)
    root = zarr_compat.open_group(path, mode="r+")
    group = root["obsp"] if "obsp" in root else st._enc(root.create_group("obsp"), "dict", "0.1.0")
    m = sp.random(N, N, density=0.002, format="csr", random_state=3, dtype=np.float32)
    st._write_matrix(group, "conn", m, "csr", chunks=st.CHUNK)
    zarr_compat.consolidate(path)
    cell = str(data.obs_names[5])
    column = {**OBSP, "column": cell}
    document = doc([t("conn: " + title.format(n=cell), ">", ["0.5"])], [column] + obs("population"), others=False)
    if name == "suffix-keyed":
        document["view"]["layout"]["panelConfigs"]["cell-table-a"]["searchBuilderConfig"]["criteria"][0]["origData"] = f"obsp_conn_{cell}"
    if name.startswith("suffix"):
        from annzarro.core import subset as product_subset
        document["view"]["subset"] = {"n": 2500, "seed": 11}
        rows, _ = product_subset.select_indices(N, product_subset.parse_spec({"n": 2500, "seed": 11}), lambda _: [])
        assert 5 not in set(rows.tolist()), "the cell must be outside the subset"
    got = outcome(document, path, tmp_path)
    inside = np.asarray(m[5].todense()).ravel() > 0.5
    want = int(inside[rows].sum() if name.startswith("suffix") else inside.sum())
    if name in ("plain", "suffix-keyed"):
        assert got["numbers"] in (None, want) and got["script"] in (None, want), (got, want)
    else:
        assert got == {"numbers": None, "script": None}, (got, want)
    if name == "suffix-keyed":                                         # the key finds the column whatever the title says; the script reads no obsp
        assert got["numbers"] == want, got
        (decision,) = build(document, dataset=nh.DATASET)["nodes"]["cell-table-a#filter"]["steps"][0]["criteria"]
        assert decision["is"] == "bound" and decision["type"] == decision["cells"], decision


# ---------------------------------------------------------------------------------------- the record the builder writes

def record(criteria, columns, more=None):
    spec = build(doc(criteria, columns, others=False, more=more), dataset=nh.DATASET)
    return spec, spec["nodes"]["cell-table-a#filter"]["steps"][0].get("criteria")


def test_the_step_carries_one_decision_for_each_criterion():
    _, got = record([t("labe", "<", ["5"], origData="obs_dmix_main"), {"logic": "OR", "criteria": [t("nothing", "=", ["1"]), t("Cell ID", "=", ["1"])]}], obs("dmix", "labe"))
    assert got is not None, "the step carries no record"
    assert [(d["path"], d["is"]) for d in got] == [([0], "bound"), ([1, 0], "skipped"), ([1, 1], "undecided")]
    assert (got[0]["type"], got[0]["cells"]) == ("cell-table-a#column:dmix", "cell-table-a#column:labe")


def test_an_undecided_criterion_still_reads_the_column_its_key_names():
    """Two statistics of one grouping have titles the page makes, so the criterion is a stop; the graph still says what the filter depends on."""
    stats = [{"type": "group-stat", "key": "cell-grouping-b", "column": c} for c in ("mean", "fraction")]
    key = el.column_key(stats[0])
    configs = {"gene-table-a": {"id": "gene-table-a", "columns": stats, "searchBuilderEnabled": True, "searchBuilderConfig": {
        "logic": "AND", "criteria": [t("group_a: mean \u00b7 X", ">", ["1"], origData=key)]}}, **GROUPING}
    spec = build(cs.panel_set("stats", configs), dataset=nh.DATASET)
    node = spec["nodes"]["gene-table-a#filter"]
    (got,) = node["steps"][0]["criteria"]
    assert got["is"] == "undecided" and "type" not in got
    assert got.get("key") in spec["nodes"] and node["inputs"] == [got["key"]]


@needs_run
def test_a_skipped_criterion_still_reads_the_column_its_key_names_and_stops_nothing(store_path, tmp_path):
    """A key and no title: the page leaves the condition out, yet finds a loop of panels by the key. The column is an input; its own stop is none."""
    criteria = [{"condition": "=", "origData": GROUP_KEY, "type": "string", "value": ["group_a"]}]
    spec, (got,) = record(criteria, [GCOL] + obs("population"), GROUPING)
    assert got["is"] == "skipped" and got.get("key") in spec["nodes"]["cell-table-a#filter"]["inputs"]
    assert outcome(doc(criteria, [GCOL] + obs("population"), others=False, more=GROUPING), store_path, tmp_path) == {"numbers": N, "script": N}


def test_a_filter_with_no_criterion_has_no_record():
    assert record([], obs("population"))[1] is None


def test_the_columns_of_a_filter_are_its_inputs_in_the_tables_order():
    spec, _ = record([t("population", "=", ["group_a"]), t("labe", "<", ["10"], origData="obs_dmix_main")], obs("dmix", "labe", "population"))
    assert [n for n in spec["nodes"]["cell-table-a#filter"]["inputs"] if "#column:" in n] == [f"cell-table-a#column:{k}" for k in ("dmix", "labe", "population")]


def test_the_graph_of_a_title_only_criterion():
    spec, _ = record([t("labe", "<", ["5"]), t("labe", ">", ["2"], origData="obs_labe_main"), t("nothing", "=", ["1"])], obs("labe", "population"))
    assert spec["nodes"]["cell-table-a#filter"]["inputs"].count("cell-table-a#column:labe") == 1
    assert "cell-table-a#column:population" not in spec["nodes"]["cell-table-a#filter"]["inputs"]
    assert not spec["cycles"] and len({tuple(e[:2]) for e in spec["graph"]}) == len(spec["graph"])


@needs_run
def test_a_boolean_column_named_by_key_is_translated_and_by_title_is_not(data, tmp_path):
    """The page turns a saved ``true`` into ``Yes`` by the criterion's key alone (``searchBuilderPreDefined``)."""
    flag = I % 3 == 0
    path = st._write_store(str(tmp_path / "flag.zarr"), "csc", st.PlotData(data.obs.assign(flag=flag), data.x, data.counts, data.obsm))
    for n, (criterion, want) in enumerate([(t("flag", "=", ["true"], origData="obs_flag_main"), int(flag.sum())), (t("flag", "=", ["true"]), 0), (t("flag", "=", ["Yes"]), int(flag.sum()))]):
        (tmp_path / str(n)).mkdir()
        assert outcome(doc([criterion], obs("flag", "population"), others=False), path, tmp_path / str(n)) == {"numbers": want, "script": want}, criterion
