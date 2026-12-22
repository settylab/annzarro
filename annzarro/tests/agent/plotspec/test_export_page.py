"""Export of the page family (page.py, rows.py, the row alignment of export.py): each case runs the exported script on the synthetic fixture
store and compares its numbers with numpy and the reference.
"""
import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.reference import page as P
from annzarro.agent.plotspec.reference import rows as R
from annzarro.core import subset as product_subset
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run

DATASET = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review_page_store") / "plot.zarr"))


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


def numbers_of(document, tmp_path, store, dataset=DATASET, strict=True):
    spec = build(document, dataset=dataset)
    args = ("--numbers", "x", "--strict") if strict else ("--numbers", "x")
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 7), tmp_path, *args, store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    return spec, numbers, done


def plot(color, **extra):
    return {"id": "cell-plot-a", **cm.umap(color=color), **extra}


# --- checks -------------------------------------------------------------------------------------------------------------------------------


NESTED = {"logic": "AND", "criteria": [
    {"condition": "!=", "data": "population", "origData": "obs_population_main", "type": "string", "value": ["group_c"]},
    {"logic": "OR", "criteria": [
        {"condition": ">", "data": "signed", "origData": "obs_signed_main", "type": "num", "value": ["1"]},
        {"condition": "between", "data": "measure", "origData": "obs_measure_main", "type": "num", "value": ["20", "30"]}]}]}
FOUR_COLUMNS = [{"type": "obs", "key": k} for k in ("population", "signed", "measure", "with_na")]


@needs_run
def test_check_a_nested_filter_over_a_subset_is_the_subset_rows_that_pass_by_numpy_and_by_the_reference_over_every_column(tmp_path, store_path, data):
    document = cm.panel_set("nested", {"cell-table-a": {"id": "cell-table-a", "columns": FOUR_COLUMNS, "searchBuilderEnabled": True,
                                                         "searchBuilderConfig": NESTED}}, subset={"n": 2500, "seed": 11})
    spec, numbers, _ = numbers_of(document, tmp_path, store_path)
    rows, _ = product_subset.select_indices(st.N_OBS, product_subset.parse_spec({"n": 2500, "seed": 11}), lambda name: [])
    assert numbers["view#subset"] == rows.tolist()
    pop = data.obs["population"].astype(str).to_numpy()
    signed, measure = data.obs["signed"].to_numpy(), data.obs["measure"].to_numpy()
    want = rows[(pop[rows] != "group_c") & ((signed[rows] > 1) | ((measure[rows] >= 20) & (measure[rows] <= 30)))]
    assert 100 < want.size < rows.size
    assert numbers["cell-table-a#filter"] == want.tolist()
    columns = []                        # the table's four columns, the unnamed with_na included, as the page holds them
    for column in FOUR_COLUMNS:
        series = data.obs[column["key"]]
        categorical = isinstance(series.dtype, pd.CategoricalDtype)
        values = series.astype(object).to_numpy()[rows] if categorical else series.to_numpy()[rows]
        columns.append({"key": "obs_%s_main" % column["key"], "title": column["key"], "type": "string" if categorical else "num",
                        "values": [None if v != v else (v if categorical else float(v)) for v in values]})
    assert numbers["cell-table-a#filter"] == rows[R.table_rows(rows.size, columns, NESTED)].tolist()


LABELLED = {"logic": "AND", "criteria": [{"logic": "OR", "criteria": [
    {"condition": "<", "data": "Signed score", "origData": "obs_signed_main", "type": "num", "value": ["-1.5"]},
    {"condition": "=", "data": "population", "origData": "obs_population_main", "type": "string", "value": ["group_c"]}]}]}


@needs_run
def test_check_a_column_whose_title_is_not_its_key_inside_a_nested_group_is_found(tmp_path, store_path, data):
    columns = [{"type": "obs", "key": "signed", "label": "Signed score"}, {"type": "obs", "key": "population"}]
    document = cm.panel_set("labelled", {"cell-table-a": {"id": "cell-table-a", "columns": columns, "searchBuilderEnabled": True,
                                                           "searchBuilderConfig": LABELLED}})
    spec, numbers, _ = numbers_of(document, tmp_path, store_path)
    signed, pop = data.obs["signed"].to_numpy(), data.obs["population"].astype(str).to_numpy()
    want = np.flatnonzero((signed < -1.5) | (pop == "group_c"))
    assert numbers["cell-table-a#filter"] == want.tolist()


def _days():
    days = pd.Timestamp("2024-01-01") + pd.to_timedelta(np.arange(st.N_OBS) % 90, unit="D")
    return np.array([d.strftime("%Y-%m-%d") + (f"T{i % 24:02d}:30:00" if i % 3 == 0 else "") for i, d in enumerate(days)], dtype=object)


@pytest.fixture(scope="module")
def dated_store(tmp_path_factory):
    base = st.make_data(st.SEED)
    data = st.PlotData(base.obs.assign(sampled=pd.Categorical(_days())), base.x, base.counts, base.obsm)
    return st._write_store(str(tmp_path_factory.mktemp("title_store") / "plot.zarr"), "csc", data)


@needs_run
@pytest.mark.parametrize("condition,value,keep", [("<", ["2024-02-10"], lambda d: d < "2024-02-10"), ("=", ["2024-02-12"], lambda d: d == "2024-02-12")], ids=["before", "equals"])
def test_check_a_criterion_that_names_its_column_by_title_only_counts_days_in_the_script_as_the_page_does(tmp_path, dated_store, condition, value, keep):
    """No ``origData``: the page finds the type column by the criterion's title and compares days. The script's rows equal an independent day count."""
    config = {"logic": "AND", "criteria": [{"condition": condition, "data": "sampled", "type": "date", "value": value}]}
    document = cm.panel_set("title-only", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "sampled"}, {"type": "obs", "key": "population"}],
                                                            "searchBuilderEnabled": True, "searchBuilderConfig": config}})
    spec, numbers, _ = numbers_of(document, tmp_path, dated_store)
    want = [i for i, d in enumerate(_days()) if keep(d[:10])]
    assert 0 < len(want) < st.N_OBS
    assert numbers["cell-table-a#filter"] == want


@needs_run
def test_check_a_title_only_criterion_on_an_obsm_column_is_found_by_the_title_the_page_gives_it(tmp_path, store_path, data):
    """The page titles an obsm column ``<key>:<column>``, which is not the label the specification gives it."""
    cut = float(np.median(data.obsm["X_umap"][:, 0]))
    config = {"logic": "AND", "criteria": [{"condition": ">", "data": "X_umap:0", "type": "num", "value": [str(cut)]}]}
    document = cm.panel_set("title-obsm", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obsm", "key": "X_umap", "column": "0"}],
                                                            "searchBuilderEnabled": True, "searchBuilderConfig": config}})
    spec, numbers, _ = numbers_of(document, tmp_path, store_path)
    want = np.flatnonzero(data.obsm["X_umap"][:, 0] > cut)
    assert 0 < want.size < st.N_OBS
    assert numbers["cell-table-a#filter"] == want.tolist()


@needs_run
def test_check_a_log_colour_with_hide_nan_and_hide_outliers_counts_as_numpy_does(tmp_path, store_path, data):
    """log10 of ``measure`` (least positive 20 is the floor), Max 1.5 in drawn units: NaN and the infinities hidden, above 1.5 hidden."""
    document = cm.panel_set("logmask", {"cell-plot-a": plot({"type": "obs", "key": "measure", "log": True}, hideNaN=True, hideOutliers=True,
                                                            colorMax=1.5)})
    spec, numbers, _ = numbers_of(document, tmp_path, store_path)
    v = data.obs["measure"].replace(np.inf, np.nan).to_numpy()          # the page holds an infinity as missing
    logs = np.where(np.isnan(v), np.nan, np.log10(np.where(v > 20.0, v, 20.0)))
    nonfinite = {"nan": np.nan, "inf": np.inf, "-inf": -np.inf}
    got = np.array([nonfinite[c["nonfinite"]] if isinstance(c, dict) else c for c in numbers["cell-plot-a#color"]], dtype=float)
    assert np.array_equal(np.isnan(got), np.isnan(v)) and np.allclose(got[~np.isnan(v)], logs[~np.isnan(v)])
    mask = numbers["cell-plot-a#mask"]
    nan, high = int(np.isnan(v).sum()), int(np.count_nonzero(logs > 1.5))
    assert (mask["color_nan"], mask["color_outliers"], mask["no_color"], mask["outliers"]) == (nan, high, nan, high)
    assert mask["drawn"] == st.N_OBS - nan - high and high > 3


@needs_run
def test_check_a_category_named_nan_or_empty_is_hidden_by_hide_nan_as_the_page_hides_it(tmp_path):
    import anndata
    n = 600
    rng = np.random.default_rng(5)
    labels = np.array(["a", "nan", "", "NaN", "b", None], dtype=object)[rng.integers(0, 6, n)]
    obs = pd.DataFrame({"lab": pd.Categorical(labels, categories=["a", "nan", "", "NaN", "b"])}, index=[f"c{i}" for i in range(n)])
    umap = rng.normal(size=(n, 2)).astype("float32")
    umap[:7, 0] = np.nan
    path = tmp_path / "nan.h5ad"
    anndata.AnnData(X=np.zeros((n, 2), dtype="float32"), obs=obs, obsm={"X_umap": umap}).write_h5ad(path)
    document = cm.panel_set("nan", {"cell-plot-a": plot({"type": "obs", "key": "lab"}, hideNaN=True)})
    document["view"]["subset"] = None
    _, numbers, _ = numbers_of(document, tmp_path, path, dataset={"name": "d", "n_obs": n, "n_var": 2})
    missing = np.array([v is None or v.lower() in ("", "nan") for v in labels])         # plot-make-helper.js isMissingCategory
    coords = ~np.isnan(umap[:, 0])
    mask = numbers["cell-plot-a#mask"]
    assert (mask["drawn"], mask["no_xyz"], mask["no_color"], mask["color_nan"]) == (
        int((coords & ~missing).sum()), int((~coords).sum()), int((coords & missing).sum()), int(missing.sum()))


# --- table that keeps the other points; typed bounds ------------------------------------------------


@needs_run
def test_a_table_that_keeps_the_other_points_draws_them_and_ranges_the_colour_over_them(tmp_path, store_path, data):
    """plot-make.js:2281 pushes the table mask only under remove; :3234 gives filteredData (table and grey points) to the colour range."""
    document = cm.panel_set("grey", {
        "cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                         "searchBuilderConfig": cm.rows_where("population", "group_b")},
        "cell-plot-a": plot({"type": "obs", "key": "signed"}, tableFilter="cell-table-a", hideNaN=True)})
    _, numbers, _ = numbers_of(document, tmp_path, store_path)
    signed = data.obs["signed"].to_numpy()
    page_lo, page_hi = P.color_domain(signed)                 # every point is drawn (signed has no NaN): table points coloured, the rest grey
    assert numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS
    assert numbers["cell-plot-a#colorScale"] == [page_lo, page_hi]


@needs_run
def test_typed_bounds_of_an_unlocked_range_are_kept_when_the_document_opens(tmp_path, store_path, data):
    """cell-plot.js:48 ``_isFirstLoad = true`` for the first draw; panel-ui-update.js:997 keeps colorMin/colorMax on a first load."""
    document = cm.panel_set("typed", {"cell-plot-a": plot({"type": "obs", "key": "signed"}, colorMin=-1, colorMax=1)})
    _, numbers, _ = numbers_of(document, tmp_path, store_path)
    assert list(P.color_domain(data.obs["signed"].to_numpy(), -1, 1, first_load=True)) == [-1.0, 1.0]
    assert numbers["cell-plot-a#colorScale"] == [-1.0, 1.0]


@needs_run
def test_a_table_that_keeps_the_other_points_is_a_stop_when_hide_nan_would_drop_a_grey_point(tmp_path, store_path, data):
    """The page hides a missing colour on the table's points only (plot-make.js:2193-2207); the reference has no such rule, so a missing colour
    outside the table makes the mask and the colour range not computed."""
    document = cm.panel_set("grey_nan", {
        "cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                         "searchBuilderConfig": cm.rows_where("population", "group_b")},
        "cell-plot-a": plot({"type": "obs", "key": "measure"}, tableFilter="cell-table-a", hideNaN=True)})
    _, numbers, _ = numbers_of(document, tmp_path, store_path, strict=False)
    outside = data.obs["population"].astype(str).to_numpy() != "group_b"
    assert np.isnan(data.obs["measure"].to_numpy()[outside]).any()
    assert numbers["cell-plot-a#mask"] is None and numbers["cell-plot-a#colorScale"] is None


@needs_run
def test_a_centred_range_that_hides_outliers_beside_a_table_that_keeps_the_other_points_is_a_stop(tmp_path, store_path, data):
    """Lane 12, B2: the page masks outliers on the table's points only and centres on every drawn point; the reference drops every outlier, so a
    colour beyond the bounds outside the table makes the mask and the range not computed (a range from the dropped points would be wrong)."""
    def document(**more):
        return cm.panel_set("grey_centre", {
            "cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                             "searchBuilderConfig": cm.rows_where("population", "group_b")},
            "cell-plot-a": plot({"type": "obs", "key": "signed"}, tableFilter="cell-table-a", centeringActive=True, hideOutliers=True, colorMin=-0.5, colorMax=0.5,
                                **more)})
    signed = data.obs["signed"].to_numpy()
    outside = data.obs["population"].astype(str).to_numpy() != "group_b"
    assert ((signed[outside] > 0.5) | (signed[outside] < -0.5)).any()
    (tmp_path / "grey").mkdir()
    _, numbers, done = numbers_of(document(), tmp_path / "grey", store_path, strict=False)       # a named stop: --strict would raise it
    assert numbers["cell-plot-a#mask"] is None and numbers["cell-plot-a#colorScale"] is None
    assert 'not computed: "cell-plot-a#mask" (GreyPointWouldBeHidden)' in done.stderr
    (tmp_path / "removed").mkdir()
    _, numbers, _ = numbers_of(document(removeNonTableEntries=True), tmp_path / "removed", store_path)
    assert numbers["cell-plot-a#mask"] is not None and numbers["cell-plot-a#colorScale"] is not None


@needs_run
def test_an_infinite_coordinate_places_no_point_and_passes_no_table_filter(tmp_path):
    """The page holds a number that is not finite as missing, in an axis and in a table's column; so do the answer and the script."""
    path = st.make_store(tmp_path / "infinite.zarr")
    axis = zarr.open(path, mode="r+")["obsm/X_umap"]
    values = axis[:]
    values[:30, 0] = np.inf
    axis[:] = values
    above = {"logic": "AND", "criteria": [{"condition": ">", "data": "X_umap:0", "type": "num", "value": ["0"]}]}
    document = cm.panel_set("infinite", {
        "cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obsm", "key": "X_umap", "column": "0"}], "searchBuilderEnabled": True,
                         "searchBuilderConfig": above},
        "cell-plot-a": plot({"type": "obs", "key": "signed"})})
    _, numbers, _ = numbers_of(document, tmp_path, path)
    answer = nh.run(document, path)
    passing = np.flatnonzero((values[:, 0] > 0) & np.isfinite(values[:, 0]))
    assert numbers["cell-table-a#filter"] == passing.tolist()
    assert nh.number(answer, "cell-table-a#filter", "table.filter", "passing") == nh.held("int", passing.size)
    for name, want in (("drawn", st.N_OBS - 30), ("no_xyz", 30)):
        assert numbers["cell-plot-a#mask"][name] == want
        assert nh.number(answer, "cell-plot-a#mask", "points.drop", name) == nh.held("int", want)
