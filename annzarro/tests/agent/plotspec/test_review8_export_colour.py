"""Review round 8 of the export (family colour): only an obs or var colour is classified by the page's ``inferValueType`` (export.py
``_start`` tags ``shown`` for those slots only, the subset for obs only); every other numeric colour is numbers (page.py ``_numeric``).

New inputs beyond round 7: a store of 12,003 cells (the page's stride is 3, so it samples the cells ``i % 3 == 0``) and 30 genes, NaN on
every third cell, integer obsm and layers with three values, an all-NaN obsm column and gene, a cell subset whose cells are all NaN, var
colours on a Gene Plot with and without a cell subset, a signature-score colour.

``test_finding_*`` asserts what the page draws (or an honest stop); a failure is a finding. ``test_check_*`` should pass.

The page side, read at 48f3ddc35:
* obs/var (plot-make.js:591): ``determineDataType(values)`` = ``inferValueType`` (array-stats.js:94) over the column over every shown entity
  (``rowsArr = null``, plot-make.js:431; the cell subset is the server's; ``loadVar`` reads the whole var, data-manager.js:1502).
* obsm (plot-make.js:623) and layer/X on a Cell Plot (:771) or a Gene Plot (:712): ``dataType = 'numerical'``, never inferValueType.
* a score is a provider source (plot-make.js:776, score-source.js:349): numerical. The export never reads it as a colour: the builder writes
  the colour's source as ``{"slot": "gene-signature"}``, which export.py:853 makes pseudocode ("its source cannot be read here").
The page's kind of an obs or var column is always taken from the REAL array-stats.js under node (``page()`` of the round-6 probe).
"""
import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.adapters import page as P
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.reference.bins import subset_rows
from annzarro.agent.plotspec.reference.page import drawn_points
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.test_export import needs_run, run
from annzarro.tests.agent.plotspec.test_review6_export_colour import page

N, NV = 12003, 30                                   # N // 4000 = 3: the page samples every third cell, starting at 0
DATASET = {"name": "r8_colour", "n_obs": N, "n_var": NV}
THIRD = np.arange(N) % 3 == 0
SUBSET = {"n": 1500, "seed": 9}
IN = np.zeros(N, dtype=bool)
IN[subset_rows(N, SUBSET["n"], SUBSET["seed"], None)] = True
KEEP = np.arange(N) % 10 == 0                       # 1,201 cells: the rows of the table filter
TABLE = {"id": "cell-table-a", "columns": [{"type": "obs", "key": "part"}], "searchBuilderEnabled": True,
         "searchBuilderConfig": cm.rows_where("part", "keep")}
OUT = {"hideOutliers": True, "colorMin": -1, "colorMax": 1}
MID = {"hideOutliers": True, "colorMin": 0.5, "colorMax": 1.5}


def _values():
    rng = np.random.default_rng(11)
    v = rng.normal(0.0, 1.0, N)
    third = v.copy()
    third[THIRD] = np.nan                           # every cell the page samples is NaN
    insub = v.copy()
    insub[IN] = np.nan                              # every cell of the subset is NaN, none outside it
    small = (np.arange(N) % 3).astype(np.int32)     # three values
    x = rng.normal(0.0, 1.0, (N, NV)).astype(np.float32)
    x[THIRD, 0] = np.nan
    x[:, 1] = np.nan
    return {"third": third, "insub": insub, "small": small, "x": x, "umap": rng.normal(0.0, 1.0, (N, 2)),
            "vx": rng.normal(0.0, 1.0, NV), "vy": rng.normal(0.0, 1.0, NV)}


VALUES = _values()


def cell_colour(colour):
    """The colour values of a cell colour of the store, float64, by source."""
    t, k, c = colour["type"], colour["key"], colour["column"]
    if t == "obsm":
        return {"X_3": np.stack([VALUES["third"], np.full(N, np.nan), VALUES["small"]], axis=1),
                "X_i": np.stack([VALUES["small"], VALUES["small"]], axis=1)}[k][:, int(c)].astype(np.float64)
    if k == "Li":
        return VALUES["small"].astype(np.float64)
    return VALUES["x"][:, int(c[1:])].astype(np.float64)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    import anndata
    obs = pd.DataFrame({"third": VALUES["third"], "insub": VALUES["insub"], "few": VALUES["small"].astype(np.int64),
                        "ithird": pd.array(np.where(THIRD, None, np.arange(N) % 5), dtype="Int64"),
                        "part": pd.Categorical(np.where(KEEP, "keep", "rest"))}, index=[f"c{i}" for i in range(N)])
    var = pd.DataFrame({"vx": VALUES["vx"], "vy": VALUES["vy"], "vnan": np.full(NV, np.nan), "vint": np.arange(NV) % 4},
                       index=[f"g{i}" for i in range(NV)])
    adata = anndata.AnnData(X=VALUES["x"], obs=obs, var=var,
                            obsm={"X_umap": VALUES["umap"], "X_3": np.stack([VALUES["third"], np.full(N, np.nan), VALUES["small"]], axis=1),
                                  "X_i": np.stack([VALUES["small"], VALUES["small"]], axis=1)},
                            layers={"L": VALUES["x"].copy(), "Li": np.tile(VALUES["small"][:, None], (1, NV))})
    path = str(tmp_path_factory.mktemp("review8_colour") / "r8.zarr")
    adata.write_zarr(path)
    back = anndata.read_zarr(path)
    assert back.layers["Li"].dtype.kind == "i" and back.obsm["X_i"].dtype.kind == "i"
    assert str(back.obs["ithird"].dtype) == "Int64" and back.obs["ithird"].isna().sum() == THIRD.sum()
    return path


def numbers_of(configs, tmp_path, store, subset=None):
    spec = build(cm.panel_set("r8", configs, subset=subset), dataset=DATASET)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 7), tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    return numbers, done


def plot(colour, **extra):
    return {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color=colour), **extra}}


def numerical(x, y, colour, rows=None, **extra):
    """The page's count for a colour it draws as numbers (the reference's drawn_points), over ``rows`` when given."""
    if rows is not None:
        x, y, colour = x[rows], y[rows], colour[rows]
    return drawn_points(x, y, None, colour, "numerical", extra.get("hideNaN", False), extra.get("hideOutliers", False),
                        extra.get("colorMin"), extra.get("colorMax"))["drawn"]


def cell_numerical(colour, **extra):
    return numerical(VALUES["umap"][:, 0], VALUES["umap"][:, 1], colour, **extra)


def _sent(a):
    return [None if v != v else float(v) for v in np.asarray(a, dtype=np.float64).tolist()]


# --- obsm, layer and X: numbers whatever the NaN pattern (C8 with new inputs) ----------------------------------------------------------------

CELL = [{"type": "obsm", "key": "X_3", "column": "0"},           # NaN on every cell the page's stride would sample
        {"type": "obsm", "key": "X_3", "column": "1"},           # all NaN
        {"type": "obsm", "key": "X_i", "column": "0"},           # int32, three values
        {"type": "layer", "key": "L", "column": "g0"},
        {"type": "layer", "key": "X", "column": "g0"},
        {"type": "layer", "key": "X", "column": "g1"},           # all NaN
        {"type": "layer", "key": "Li", "column": "g0"}]          # int, three values
CELL_IDS = ["obsm_third", "obsm_nan", "obsm_int", "layer_third", "X_third", "X_nan", "layer_int"]


@needs_run
@pytest.mark.parametrize("extra", [OUT, MID, {"hideNaN": True}], ids=["out", "mid", "nan"])
@pytest.mark.parametrize("colour", CELL, ids=CELL_IDS)
def test_finding_an_obsm_layer_or_x_colour_is_numbers_whatever_its_values(tmp_path, store, colour, extra):
    """plot-make.js:623/:771 draw these as numbers; the script's count must be the reference's numerical count, with a colour scale."""
    numbers, done = numbers_of(plot(colour, **extra), tmp_path, store)
    mask = numbers["cell-plot-a#mask"]
    assert mask is not None and mask["drawn"] == cell_numerical(cell_colour(colour), **extra), (mask and mask["drawn"], done.stderr[-400:])
    assert numbers["cell-plot-a#colorScale"] is not None, done.stderr[-400:]


@needs_run
@pytest.mark.parametrize("hidden", [["NA"], ["0"]])
@pytest.mark.parametrize("colour", [CELL[1], CELL[2], CELL[5], CELL[6]], ids=["obsm_nan", "obsm_int", "X_nan", "layer_int"])
def test_finding_hidden_levels_do_nothing_on_an_obsm_or_gene_colour(tmp_path, store, colour, hidden):
    """A numerical colour has no legend levels: the page draws every point. The script must not stop HiddenLevels."""
    numbers, done = numbers_of(plot(dict(colour, hiddenLevels=hidden)), tmp_path, store)
    assert "HiddenLevels" not in done.stderr, done.stderr[-400:]
    assert numbers["cell-plot-a#mask"]["drawn"] == N


@needs_run
@pytest.mark.parametrize("colour,drawn", [(CELL[1], 0), (CELL[2], N), (CELL[5], 0)], ids=["obsm_nan", "obsm_int", "X_nan"])
def test_finding_log_and_hide_nan_on_an_obsm_or_gene_colour(tmp_path, store, colour, drawn):
    """Log on a numerical colour (array-stats.js logColorValues): an all-NaN colour has no floor and stays all NaN, so Hide NaN drops every
    point; the integers 0, 1, 2 have the floor 1 and no NaN, so every point is drawn."""
    numbers, done = numbers_of(plot(dict(colour, log=True), hideNaN=True), tmp_path, store)
    assert numbers["cell-plot-a#mask"]["drawn"] == drawn, done.stderr[-400:]


# --- obs: C2/C4 stay fixed, over the subset's cells and before the table cut ------------------------------------------------------------

@needs_run
@pytest.mark.parametrize("key,kind", [("third", "categorical"), ("ithird", "categorical"), ("few", "numerical")])
def test_check_obs_colours_are_read_by_the_pages_rule(tmp_path, store, key, kind):
    """``third`` (float) and ``ithird`` (nullable Int64; pandas 3 reads it as float64 with NaN) are NaN on every sampled cell: categorical
    on the page, so Hide outliers hides nothing. ``few`` (0, 1, 2) is numerical."""
    column = {"third": VALUES["third"], "ithird": np.where(THIRD, np.nan, np.arange(N) % 5), "few": VALUES["small"]}[key]
    assert page(tmp_path / "node", columns=[_sent(column)])["kinds"] == [kind]
    numbers, done = numbers_of(plot({"type": "obs", "key": key}, **MID), tmp_path, store)
    want = N if kind == "categorical" else cell_numerical(np.asarray(column, dtype=np.float64), **MID)
    assert numbers["cell-plot-a#mask"]["drawn"] == want, done.stderr[-400:]
    assert (numbers["cell-plot-a#colorScale"] is None) == (kind == "categorical")


@needs_run
@pytest.mark.parametrize("key,subset", [("insub", True), ("insub", False), ("third", True), ("third", False)])
def test_finding_an_obs_colour_with_a_subset_and_a_table_filter_is_classified_over_the_subset(tmp_path, store, key, subset):
    """``insub`` is NaN on every subset cell only: over the subset categorical, over the whole column numerical. ``third`` is the reverse:
    over the whole column (stride 3) categorical, over the 1,500 subset cells (stride 1) numerical. The page classifies over the subset's
    cells (before the table cut) and draws the table rows of the subset."""
    rows = IN if subset else np.ones(N, dtype=bool)
    column = VALUES[key]
    kind = page(tmp_path / "node", columns=[_sent(column[rows])])["kinds"][0]
    assert kind == {("insub", True): "categorical", ("insub", False): "numerical", ("third", True): "numerical",
                    ("third", False): "categorical"}[(key, subset)]
    configs = {"cell-table-a": TABLE, **plot({"type": "obs", "key": key}, tableFilter="cell-table-a", removeNonTableEntries=True, **OUT)}
    numbers, done = numbers_of(configs, tmp_path, store, subset=SUBSET if subset else None)
    shown = rows & KEEP
    want = int(shown.sum()) if kind == "categorical" else numerical(VALUES["umap"][:, 0], VALUES["umap"][:, 1], column, rows=shown, **OUT)
    assert numbers["cell-plot-a#mask"]["drawn"] == want, (numbers["cell-plot-a#mask"]["drawn"], want, done.stderr[-400:])
    assert (numbers["cell-plot-a#colorScale"] is None) == (kind == "categorical"), done.stderr[-400:]


# --- var on a Gene Plot: the whole column, never the cell subset ---------------------------------------------------------------------------

def gene_plot(colour, **extra):
    return {"gene-plot-a": {"id": "gene-plot-a", "x": {"type": "var", "key": "vx"}, "y": {"type": "var", "key": "vy"}, "color": colour, **extra}}


@needs_run
@pytest.mark.parametrize("subset", [False, True])
@pytest.mark.parametrize("key,kind", [("vnan", "categorical"), ("vint", "numerical"), ("vx", "numerical")])
def test_finding_a_var_colour_is_read_by_the_pages_rule_over_the_whole_var(tmp_path, store, key, kind, subset):
    """plot-make.js:591 reads a var colour by inferValueType over every gene (a cell subset does not cut var). ``vnan`` (all NaN) is
    categorical: Hide outliers hides nothing; the others are numbers."""
    column = {"vnan": np.full(NV, np.nan), "vint": (np.arange(NV) % 4).astype(np.float64), "vx": VALUES["vx"]}[key]
    assert page(tmp_path / "node", columns=[_sent(column)])["kinds"] == [kind]
    numbers, done = numbers_of(gene_plot({"type": "var", "key": key}, **OUT), tmp_path, store, subset=SUBSET if subset else None)
    mask = numbers["gene-plot-a#mask"]
    want = NV if kind == "categorical" else numerical(VALUES["vx"], VALUES["vy"], column, **OUT)
    assert mask is not None and mask["drawn"] == want, (mask, want, done.stderr[-400:])


@needs_run
def test_check_hidden_levels_on_an_all_nan_var_colour_stop_by_name(tmp_path, store):
    """All NaN on var: the page reads categories with the level NA; hiding it is the named stop, no number."""
    numbers, done = numbers_of(gene_plot({"type": "var", "key": "vnan", "hiddenLevels": ["NA"]}), tmp_path, store)
    assert numbers["gene-plot-a#mask"] is None and "(HiddenLevels)" in done.stderr, done.stderr[-400:]


# --- a score colour: the page's numbers; the export prints none ------------------------------------------------------------------------

@needs_run
def test_check_a_signature_score_colour_prints_no_mask(tmp_path, store):
    """A score never reaches ``_numeric``: the colour's source is pseudocode, and so is everything drawn from it."""
    configs = {"gene-signature-s": cm.signature("gene-signature-s", ["g2", "g3", "g4"]),
               **plot({"type": "gene-signature", "key": "gene-signature-s"}, **OUT)}
    spec = build(cm.panel_set("r8", configs), dataset=DATASET)
    assert spec["nodes"]["cell-plot-a#color"]["source"]["slot"] == "gene-signature"
    numbers, done = numbers_of(configs, tmp_path, store)
    assert numbers.get("cell-plot-a#mask") is None and numbers.get("cell-plot-a#colorScale") is None
    text = adapters.full_script(spec, limit=10 ** 7)
    assert "its source cannot be read here" in text                                        # the script says why (the colour is pseudocode)


# --- _numeric directly -----------------------------------------------------------------------------------------------------------------------

class _ObsColumn(np.ndarray):
    shown = None


def _tag(a, shown):
    tagged = np.asarray(a).view(_ObsColumn)
    tagged.shown = shown
    return tagged


@pytest.mark.parametrize("dtype", [np.float64, np.float32, np.int64, np.int8, np.uint16])
def test_check_an_untagged_numeric_colour_is_numbers_and_a_tagged_one_follows_its_shown_cells(dtype):
    nan = np.full(N, np.nan) if np.dtype(dtype).kind == "f" else np.zeros(N, dtype=dtype)
    assert P._numeric(np.asarray(nan, dtype=dtype)) is True
    assert P._numeric(np.zeros(N, dtype=dtype)) is True
    if np.dtype(dtype).kind == "f":
        assert P._numeric(_tag(nan.astype(dtype), nan.astype(dtype))) is False
        assert P._numeric(_tag(np.zeros(N, dtype=dtype), nan.astype(dtype))) is False       # the shown cells decide, not the cut values


def test_check_shown_survives_the_paths_the_export_takes():
    """The paths an obs colour takes from ``_start`` to ``_numeric``: a fancy-index cut (``_start``, ``_cut``), a boolean cut, astype,
    a slice, a ufunc. np.asarray drops it; no adapter calls it on a colour before ``_numeric``."""
    import ast
    from annzarro.tests.agent.plotspec.test_review5_export_safety import configs, script_of
    keep = [n for n in ast.parse(script_of(configs())).body if getattr(n, "name", None) == "_Tagged"]
    ns = {"np": np}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "r8", "exec"), ns)
    v = np.full(10, np.nan).view(ns["_Tagged"])
    v.shown = np.full(10, np.nan)
    for derived in (v[np.array([1, 2], dtype=np.int64)], v[v != v], v.astype(np.float32), v[2:], np.log10(v), v + 0):
        assert derived.shown is v.shown and P._numeric(derived) is False
