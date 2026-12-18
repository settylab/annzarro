"""Review round 7 of the export (family colour): C1 (``_Tagged.shown``, the colour's kind over every shown cell), C2/C4 (an all-missing colour
is categories), and the round-7 change that sends EVERY numeric colour (dtype f, i, u) through ``_page_kind``.

``test_finding_*`` asserts what the page draws (or an honest stop); a failure is a finding. ``test_minor_*`` asserts the page's behaviour where
the script stops over-cautiously. ``test_check_*`` should pass.

The page side, read at 3f04fae2d:
* obs/var (plot-make.js:591): ``determineDataType(values)`` is ``inferValueType`` (array-stats.js:94) over data.data[key], the column over every
  shown cell (``rowsArr = null``). A numeric obs column comes binary (data-manager.js ``_fetchVector``): a Float32Array, NaN kept as NaN.
* obsm/varm (plot-make.js:621): ``dataType = 'numerical'``, never inferValueType.
* layer (and X as the layer "X"), cell plot (plot-make.js:768): ``dataType = 'numerical'``, never inferValueType.
The page's kind of an obs column is always taken from the REAL array-stats.js under node (``page()`` of the round-6 probe).
"""
import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec.adapters import page as P
from annzarro.agent.plotspec.reference.bins import subset_rows
from annzarro.agent.plotspec.reference.page import drawn_points
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run
from annzarro.tests.agent.plotspec.test_review6_export_colour import KEEP, N, TABLE, numbers_of, obs, page, plot

SUBSET = {"n": 1000, "seed": 5}
IN = np.zeros(N, dtype=bool)
IN[subset_rows(N, SUBSET["n"], SUBSET["seed"], None)] = True
EVEN = np.arange(N) % 2 == 0                        # N = 9,000: the page's stride is 2, so it samples only the even cells


def _half(rng):
    """NaN on every even cell (all the page samples), normal values on the odd ones (about a third outside [-1, 1])."""
    v = rng.normal(0.0, 1.0, N)
    v[EVEN] = np.nan
    return v


def columns_of(data):
    rng = np.random.default_rng(7)
    half = _half(rng)
    return {
        "part": pd.Categorical(np.where(KEEP, "keep", "rest")),
        # over the 1,000 subset cells 90% numbers (the page: numerical); the subset's table rows hold none; outside the subset only text,
        # so over the whole column 10% numbers (categorical)
        "mixs": np.array(["n/a%d" % j if KEEP[j] else "%d.5" % j if IN[j] else "x%d" % j for j in range(N)], dtype=object),
        # the reverse: over the subset 10% numbers (the page: categories), its table rows all numbers, outside numbers (whole: 90%)
        "mixq": np.array(["%d.5" % j if KEEP[j] or not IN[j] else "n/a%d" % j for j in range(N)], dtype=object),
        "int01": (np.arange(N) % 2).astype(np.int64),
        "int3": (np.arange(N) % 3).astype(np.int64),
        "u8": (np.arange(N) % 7).astype(np.uint8),
        "fhalf": half,
        "fall": np.where(EVEN, rng.normal(0.0, 1.0, N), half),
        "fnan": np.full(N, np.nan),
        "inan": pd.array([pd.NA] * N, dtype="Int64"),
        "bnull": pd.array(np.where(np.arange(N) % 3 == 0, None, np.arange(N) % 2 == 0), dtype="boolean"),
    }


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def cols(data):
    return columns_of(data)


@pytest.fixture(scope="module")
def store(tmp_path_factory, data, cols):
    import anndata
    obs_df = pd.DataFrame(cols, index=[f"cell_{i:04d}" for i in range(N)])
    x = np.zeros((N, 3), dtype=np.float32)
    x[:, 0] = cols["fhalf"]                       # gene g0 of X: NaN on the even cells
    x[:, 2] = np.nan                              # gene g2 of X: NaN everywhere
    half2 = np.stack([cols["fhalf"], np.full(N, np.nan)], axis=1)
    adata = anndata.AnnData(X=x, obs=obs_df, var=pd.DataFrame(index=["g0", "g1", "g2"]),
                            obsm={"X_umap": data.obsm["X_umap"], "X_half": half2}, layers={"half": x.copy()})
    path = str(tmp_path_factory.mktemp("review7_colour") / "r7.zarr")
    adata.write_zarr(path)
    back = anndata.read_zarr(path)
    assert back.obs["mixs"].dtype.kind in "OT" or str(back.obs["mixs"].dtype) == "str"
    assert np.isnan(back.obsm["X_half"][:, 0][EVEN]).all() and not np.isnan(back.obsm["X_half"][:, 0][~EVEN]).any()
    return path


def xy(data):
    u = np.asarray(data.obsm["X_umap"], dtype=np.float64)
    return u[:, 0], u[:, 1]


def page_numerical(data, colour, **extra):
    """The page's count for a colour it draws as numbers (obsm, layer, X: plot-make.js sets 'numerical'), from the reference's drawn_points."""
    x, y = xy(data)
    return drawn_points(x, y, None, colour, "numerical", extra.get("hideNaN", False), extra.get("hideOutliers", False),
                        extra.get("colorMin"), extra.get("colorMax"))["drawn"]


OUT = {"hideOutliers": True, "colorMin": -1, "colorMax": 1}


# --- every numeric colour now goes through _page_kind; obsm/layer/X never do on the page ----------------------------------------------------


@needs_run
def test_check_the_expectation_on_a_numeric_obs_column_with_no_nan(tmp_path, store, data, cols):
    """Control for the method: an obs float column with no NaN; the page reads numbers (node) and the script's count is the reference's."""
    assert page(tmp_path / "node", columns=[list(cols["fall"])])["kinds"] == ["numerical"]
    numbers, done, _ = numbers_of({"cell-plot-a": plot(obs("fall"), **OUT)}, tmp_path, store)
    assert numbers["cell-plot-a#mask"]["drawn"] == page_numerical(data, cols["fall"], **OUT) < N, done.stderr[-400:]


@needs_run
def test_check_an_obs_float_whose_sample_is_all_nan_is_categories_on_both_sides(tmp_path, store, cols):
    """obs: the page's inferValueType samples the even cells only (stride 2), all NaN: categorical; Hide outliers then hides nothing."""
    assert page(tmp_path / "node", columns=[list(cols["fhalf"])])["kinds"] == ["categorical"]
    numbers, done, _ = numbers_of({"cell-plot-a": plot(obs("fhalf"), **OUT)}, tmp_path, store)
    assert numbers["cell-plot-a#mask"]["drawn"] == N, done.stderr[-400:]


@needs_run
@pytest.mark.parametrize("colour", [{"type": "obsm", "key": "X_half", "column": "0"},
                                    {"type": "layer", "key": "half", "column": "g0"},
                                    {"type": "layer", "key": "X", "column": "g0"}], ids=["obsm", "layer", "X"])
def test_finding_an_obsm_or_gene_colour_whose_sample_is_all_nan_is_numbers_on_the_page(tmp_path, store, data, cols, colour):
    """plot-make.js:621 (obsm) and :768 (layer, X) set ``dataType = 'numerical'`` without inferValueType, so the page hides the odd cells'
    values outside [-1, 1]. page.py:122 now sends this f-dtype colour through ``_page_kind``, which samples the even cells only (all NaN,
    present 0): categorical, and the script hides no outlier."""
    numbers, done, _ = numbers_of({"cell-plot-a": plot(colour, **OUT)}, tmp_path, store)
    mask = numbers["cell-plot-a#mask"]
    want = page_numerical(data, cols["fhalf"], **OUT)
    assert want < N
    assert mask is None or mask["drawn"] == want, (mask and mask["drawn"], want, done.stderr[-400:])


@needs_run
@pytest.mark.parametrize("colour", [{"type": "obsm", "key": "X_half", "column": "1"}, {"type": "layer", "key": "X", "column": "g2"}],
                         ids=["obsm", "X"])
def test_minor_an_all_nan_obsm_or_gene_colour_with_hidden_levels_is_drawn_by_the_page(tmp_path, store, colour):
    """All NaN in obsm or X: the page draws numbers (a numerical colour has no legend levels, so hiddenLevels does nothing; 9,000 drawn).
    The script calls it categories (present 0) and stops HiddenLevels: an honest but needless stop."""
    numbers, done, _ = numbers_of({"cell-plot-a": plot(dict(colour, hiddenLevels=["NA"]))}, tmp_path, store)
    mask = numbers["cell-plot-a#mask"]
    assert mask is not None and mask["drawn"] == N, done.stderr[-400:]


@needs_run
@pytest.mark.parametrize("key", ["int01", "int3", "u8"])
def test_check_integer_obs_colours_are_numbers_on_both_sides(tmp_path, store, data, cols, key):
    assert page(tmp_path / "node", columns=[[int(v) for v in cols[key]]])["kinds"] == ["numerical"]
    numbers, done, _ = numbers_of({"cell-plot-a": plot(obs(key), hideOutliers=True, colorMin=0.5, colorMax=1.5)}, tmp_path, store)
    assert numbers["cell-plot-a#colorScale"] is not None
    assert numbers["cell-plot-a#mask"]["drawn"] == page_numerical(data, np.asarray(cols[key], dtype=float), hideOutliers=True,
                                                                   colorMin=0.5, colorMax=1.5), done.stderr[-400:]


class _ObsColumn(np.ndarray):
    """What the export's ``_Tagged`` gives an obs colour: the array with ``shown``, the cells the page classifies (only obs and var are)."""
    shown = None


def _obs_column(a):
    tagged = a.view(_ObsColumn)
    tagged.shown = a
    return tagged


def test_check_numeric_kinds_of_the_new_columns_are_the_pages(tmp_path, cols):
    """``_numeric`` on the arrays the script reads (a nullable column's NA as None) against node's inferValueType of what the server sends."""
    names = ["int01", "int3", "u8", "fhalf", "fall", "fnan", "inan"]
    arrays = []
    for k in names:
        a = np.asarray(cols[k])
        if a.dtype.kind == "O":
            a = a.copy()
            a[pd.isna(cols[k])] = None
        arrays.append(a)
    sent = [[None if v is None or v is pd.NA or (isinstance(v, (float, np.floating)) and v != v) else (int(v) if isinstance(v, (np.integer, int)) else float(v))
             for v in a.tolist()] for a in arrays]
    want = page(tmp_path, columns=sent)["kinds"]
    got = ["numerical" if P._numeric(_obs_column(a)) else "categorical" for a in arrays]
    assert got == want, list(zip(names, got, want))


# --- C1 with a view subset: ``shown`` is the colour over the subset's cells -----------------------------------------------------------------


@needs_run
def test_finding_a_subset_and_a_table_filter_classify_the_colour_over_the_subset(tmp_path, store, cols):
    """``mixs`` is 90% numbers over the 1,000 subset cells (page: numerical, node), 10% over the whole column (categorical). Its table rows
    (part == keep, within the subset) hold none, so the page's Hide NaN drops all of them: 0 drawn."""
    shown = list(cols["mixs"][IN])
    assert page(tmp_path / "node", columns=[shown, list(cols["mixs"])])["kinds"] == ["numerical", "categorical"]
    from annzarro.agent.plotspec.build import build
    from annzarro.agent.plotspec import adapters
    from annzarro.tests.agent.plotspec import cases as cm
    from annzarro.tests.agent.plotspec.test_export import run
    from annzarro.tests.agent.plotspec.test_review6_export_colour import DATASET
    spec = build(cm.panel_set("r7", {"cell-table-a": TABLE, "cell-plot-a": plot(obs("mixs"), tableFilter="cell-table-a",
                                                                                 removeNonTableEntries=True, hideNaN=True)}, subset=SUBSET),
                 dataset=DATASET)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 7), tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    assert np.array_equal(np.flatnonzero(IN), numbers["view#subset"])
    mask = numbers["cell-plot-a#mask"]
    assert mask is None or mask["drawn"] == 0, (mask, done.stderr[-400:])


@needs_run
def test_finding_a_subset_and_a_table_filter_reverse_draws_the_table_rows(tmp_path, store, cols):
    """``mixq``: 10% numbers over the subset (page: categories), 90% over the whole column, every table row a number. The page draws the
    subset's table rows (no missing category); the script must not stop TextColourReadAsNumbers."""
    assert page(tmp_path / "node", columns=[list(cols["mixq"][IN]), list(cols["mixq"])])["kinds"] == ["categorical", "numerical"]
    from annzarro.agent.plotspec.build import build
    from annzarro.agent.plotspec import adapters
    from annzarro.tests.agent.plotspec import cases as cm
    from annzarro.tests.agent.plotspec.test_export import run
    from annzarro.tests.agent.plotspec.test_review6_export_colour import DATASET
    spec = build(cm.panel_set("r7", {"cell-table-a": TABLE, "cell-plot-a": plot(obs("mixq"), tableFilter="cell-table-a",
                                                                                 removeNonTableEntries=True, hideNaN=True)}, subset=SUBSET),
                 dataset=DATASET)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 7), tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    assert "TextColourReadAsNumbers" not in done.stderr, done.stderr[-400:]
    assert numbers["cell-plot-a#mask"]["drawn"] == int((IN & KEEP).sum())


# --- C2/C4: all-missing variants ---------------------------------------------------------------------------------------------------------


@needs_run
@pytest.mark.parametrize("key", ["fnan", "inan"])
@pytest.mark.parametrize("hidden", [None, ["NA"]])
def test_check_an_all_missing_obs_colour_with_log(tmp_path, store, key, hidden):
    """Log on an all-missing colour: the page reads categories (present 0) and does not log; hidden 'NA' is the HiddenLevels stop, without
    it every point is drawn and no colour scale is printed."""
    colour = obs(key, log=True, **({"hiddenLevels": hidden} if hidden else {}))
    numbers, done, _ = numbers_of({"cell-plot-a": plot(colour)}, tmp_path, store)
    if hidden:
        assert numbers["cell-plot-a#mask"] is None and "(HiddenLevels)" in done.stderr, done.stderr[-400:]
    else:
        assert numbers["cell-plot-a#mask"]["drawn"] == N and numbers["cell-plot-a#colorScale"] is None, done.stderr[-400:]


@needs_run
@pytest.mark.parametrize("extra,drawn", [({}, N), ({"hideNaN": True}, 2 * N // 3)])
def test_check_a_nullable_boolean_colour(tmp_path, store, extra, drawn):
    """A nullable boolean with a third NA: categories on both sides; Hide NaN drops the NA."""
    numbers, done, _ = numbers_of({"cell-plot-a": plot(obs("bnull"), **extra)}, tmp_path, store)
    assert numbers["cell-plot-a#colorScale"] is None and numbers["cell-plot-a#mask"]["drawn"] == drawn, done.stderr[-400:]


# --- (f) a stale ``shown`` on a derived array -------------------------------------------------------------------------------------------


def test_check_shown_survives_cut_and_ufuncs_and_is_dropped_by_asarray():
    import ast
    from annzarro.tests.agent.plotspec.test_review5_export_safety import configs, script_of
    keep = [n for n in ast.parse(script_of(configs())).body if getattr(n, "name", None) == "_Tagged"]
    assert len(keep) == 1
    ns = {"np": np}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "rt", "exec"), ns)
    tagged = ns["_Tagged"]
    v = np.arange(10, dtype=float).view(tagged)
    v.shown = np.array(["a"] * 10, dtype=object)
    assert np.log10(v).shown is v.shown and v[[1, 2]].shown is v.shown and (v + 1).shown is v.shown
    assert getattr(np.asarray(v), "shown", None) is None
