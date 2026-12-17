"""Review round 5 of the export (family page): B1 (the page's own classification of a colour) and B3 (``g:`` ids of outer groupings) with new
inputs, not the adopted round-4 probes.

``test_finding_*`` asserts what the page draws (or an honest stop); a failure is a finding. ``test_minor_*`` asserts a number where the script
stops (over-cautious). ``test_check_*`` should pass. Expectations come from the page JS (plot-make.js applyLogColor :2030, the obs branch
:560-597 and the colour masks :2155-2207; array-stats.js inferValueType :94; level-id.js groupLevelId/canonKey; grouping-factors.js:26).
"""
import json

import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run

DATASET = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
B, C, D = "cell-grouping-b", "cell-grouping-c", "cell-grouping-d"
#: category text with separators, quotes, a backslash, a slash, non-ASCII (composed and combining), an astral emoji, U+2028 and DEL
TEXTS = ["a | b", 'q"uote', "back\\slash", "sl/ash", "é", "é", "\U0001F600", " ", "x\x7fy", "comma,1"]


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


def pop(data):
    return data.obs["population"].astype(str).to_numpy()


@pytest.fixture(scope="module")
def store(tmp_path_factory, data):
    """A store whose obs holds colours the page draws as categories (bool, nullable bool, integer and float categories), a text column of
    numbers with a few that are not (unique values, so anndata keeps it as text), category text with awkward characters, and one with a tab."""
    import anndata
    import scipy.sparse as sp
    p = pop(data)
    a_b = np.where(p == "group_a", 0, np.where(p == "group_b", 1, 2))
    numstr = np.array(["%d.5" % i if i % 10 else "n/a%d" % i for i in range(st.N_OBS)], dtype=object)
    obs = pd.DataFrame({
        "population": pd.Categorical(p), "rare": data.obs["rare"].values, "with_na": data.obs["with_na"].values,
        "flag": p == "group_a",
        "nbool": pd.array(np.where(p == "group_a", True, np.where(p == "group_b", False, None)), dtype="boolean"),
        "intcat": pd.Categorical(a_b), "fcat": pd.Categorical(np.array([0.5, 1.5, 2.5])[a_b]),
        "numstr": numstr,
        "u": pd.Categorical(np.array(TEXTS, dtype=object)[np.arange(st.N_OBS) % len(TEXTS)]),
        "tabbed": pd.Categorical(np.where(p == "group_a", "tab\tx", p)),
    }, index=[f"cell_{i:04d}" for i in range(st.N_OBS)])
    adata = anndata.AnnData(X=sp.csr_matrix((st.N_OBS, 3), dtype=np.float32), obs=obs, obsm={"X_umap": data.obsm["X_umap"]})
    path = str(tmp_path_factory.mktemp("review5_page_store") / "r5.zarr")
    adata.write_zarr(path)
    back = anndata.read_zarr(path)
    assert back.obs["numstr"].dtype.kind in "OT" or str(back.obs["numstr"].dtype) == "str"          # kept as text, not categories
    return path


def obs(key, **extra):
    return {"type": "obs", "key": key, **extra}


def cg(key, **extra):
    return {"type": "cell-group", "key": key, **extra}


def grp(gid, parts, **extra):
    return {"id": gid, "version": 1, "partitionings": [{"source": s} for s in parts], **extra}


def plot(color, **extra):
    return {"id": "cell-plot-a", **cm.umap(color=color), **extra}


def gid(key):
    """level-id.js groupLevelId: ``g:`` + JSON.stringify(key) (checked against node for every TEXTS entry: identical to this)."""
    return "g:" + json.dumps(key, separators=(",", ":"), ensure_ascii=False)


def numbers_of(configs, tmp_path, store, subset=None):
    spec = build(cm.panel_set("r5", configs, subset=subset), dataset=DATASET)
    text = adapters.full_script(spec, limit=10 ** 7)
    tmp_path.mkdir(parents=True, exist_ok=True)
    done, numbers, _ = run(text, tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    return numbers, done


# --- B1: findings ---------------------------------------------------------------------------------------------------------------------------

LOGGED = [("flag", "true"), ("nbool", "true"), ("intcat", "0"), ("fcat", "0.5")]


@needs_run
@pytest.mark.parametrize("key,hidden", LOGGED)
def test_finding_a_log_flag_on_a_colour_the_page_draws_as_categories_loses_the_hidden_levels_stop(tmp_path, store, data, key, hidden):
    """The page applies Log only to a numerical colour (plot-make.js applyLogColor:2030 `data.colorType !== 'numerical'` returns), so a
    boolean or categorical colour with ``log: true`` is still categories and its hiddenLevels hide group_a's level. The script's
    ``color.log10`` adapter (page.py _log10) logs it into a plain float array: the ``categories`` tag and the bool dtype are gone, ``_numeric``
    says numbers, and ``_mask`` skips the HiddenLevels stop."""
    numbers, done = numbers_of({"cell-plot-a": plot(obs(key, log=True, hiddenLevels=[hidden]))}, tmp_path, store)
    mask = numbers["cell-plot-a#mask"]
    page_drawn = int((pop(data) != "group_a").sum())
    assert mask is None or mask["drawn"] == page_drawn, (mask["drawn"], page_drawn, done.stderr[-400:])


@needs_run
@pytest.mark.parametrize("key", [k for k, _ in LOGGED])
def test_finding_a_log_flag_on_a_colour_the_page_draws_as_categories_prints_a_colour_scale(tmp_path, store, key):
    """Same root: the page draws a legend with no range; the script prints a log colour range and the logged colours.

    Round 6: the colours must be those of the same colour with no Log (a float-category column is floats either way, so "not floats" was no test)."""
    numbers, _ = numbers_of({"cell-plot-a": plot(obs(key, log=True))}, tmp_path / "log", store)
    plain, _ = numbers_of({"cell-plot-a": plot(obs(key))}, tmp_path / "plain", store)
    assert numbers["cell-plot-a#colorScale"] is None, numbers["cell-plot-a#colorScale"]
    assert numbers["cell-plot-a#color"] == plain["cell-plot-a#color"]


@needs_run
def test_finding_a_text_column_of_numbers_is_drawn_as_numbers_by_the_page(tmp_path, store, data):
    """A plain text obs column (no categories in the reply) whose values parse as numbers is numerical on the page (inferValueType: 80% of
    the sample parseFloat), so Hide NaN drops the 900 values that do not parse (plot-make.js:2163 `isNaN(v)` coerces "n/a9"). The script's
    ``_numeric`` calls any column holding a str categorical, and a present text is no missing category: it draws them."""
    numbers, done = numbers_of({"cell-plot-a": plot(obs("numstr"), hideNaN=True)}, tmp_path, store)
    mask = numbers["cell-plot-a#mask"]
    assert mask is None or mask["drawn"] == st.N_OBS - st.N_OBS // 10, (mask["drawn"], done.stderr[-400:])


# --- B1: checks -----------------------------------------------------------------------------------------------------------------------------


@needs_run
@pytest.mark.parametrize("key,hidden", [("flag", "true"), ("nbool", "true"), ("intcat", "0"), ("fcat", "0.5"), ("population", "group_a")])
def test_check_hidden_levels_on_a_categorical_colour_stop_and_no_scale_without_them(tmp_path, store, key, hidden):
    numbers, done = numbers_of({"cell-plot-a": plot(obs(key, hiddenLevels=[hidden]))}, tmp_path / "h", store)
    assert numbers["cell-plot-a#mask"] is None and '"cell-plot-a#mask" (HiddenLevels)' in done.stderr, done.stderr[-400:]
    numbers, _ = numbers_of({"cell-plot-a": plot(obs(key))}, tmp_path / "p", store)
    assert numbers["cell-plot-a#colorScale"] is None and numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS


@needs_run
@pytest.mark.parametrize("key", ["intcat", "flag"])
def test_check_the_categories_tag_survives_a_subset_and_a_table_cut(tmp_path, store, key):
    """_Tagged.__array_finalize__ keeps ``categories`` through fancy indexing (_start's value[rows], _cut's codes[order[at]])."""
    table = {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
             "searchBuilderConfig": cm.rows_where("population", "group_b")}
    hidden = "0" if key == "intcat" else "true"
    for tag, configs, subset in (
            ("subset", {"cell-plot-a": plot(obs(key, hiddenLevels=[hidden]))}, {"n": st.SUBSET_N, "seed": st.SUBSET_SEED}),
            ("table", {"cell-table-a": table, "cell-plot-a": plot(obs(key, hiddenLevels=[hidden]), tableFilter="cell-table-a",
                                                                  removeNonTableEntries=True)}, None)):
        numbers, done = numbers_of(configs, tmp_path / tag, store, subset=subset)
        assert numbers["cell-plot-a#mask"] is None and "HiddenLevels" in done.stderr, (tag, done.stderr[-400:])


# --- B3: checks -----------------------------------------------------------------------------------------------------------------------------


@needs_run
def test_check_outer_ids_at_three_levels_and_for_reserved_and_two_factor_keys(tmp_path, store, data):
    p = pop(data)
    wna = data.obs["with_na"].astype(object).to_numpy()
    rare = data.obs["rare"].astype(str).to_numpy()
    l2 = gid(["c:group_a"])
    l3 = gid([l2])                                   # g:["g:[\"c:group_a\"]"]: JSON.stringify escapes the inner quotes as json.dumps does
    not_a = int((p != "group_a").sum())
    cases = [
        ("three", {B: grp(B, [obs("population")]), C: grp(C, [cg(B)]), D: grp(D, [cg(C)], visible={"mode": "except", "keys": [[l3]]}),
                   "cell-plot-a": plot(cg(D))}, not_a),
        ("three-l2-form", {B: grp(B, [obs("population")]), C: grp(C, [cg(B)]), D: grp(D, [cg(C)], visible={"mode": "except", "keys": [[l2]]}),
                           "cell-plot-a": plot(cg(D))}, st.N_OBS),          # the page's D has no group keyed by a level-2 id: nothing off
        ("na", {B: grp(B, [obs("with_na")]), C: grp(C, [cg(B)], visible={"mode": "except", "keys": [[gid(["@na"])]]}), "cell-plot-a": plot(cg(C))},
         int(sum(isinstance(v, str) for v in wna))),
        ("small", {B: grp(B, [obs("rare")], small={"threshold": 10, "mode": "collect"}),
                   C: grp(C, [cg(B)], visible={"mode": "except", "keys": [[gid(["@small"])]]}), "cell-plot-a": plot(cg(C))},
         int(np.isin(rare, ["group_a", "group_b", "group_c"]).sum())),
        ("two-factor", {B: grp(B, [obs("population")]), C: grp(C, [cg(B), obs("rare")]),
                        D: grp(D, [cg(C)], visible={"mode": "except", "keys": [[gid([l2, "c:group_a"])]]}), "cell-plot-a": plot(cg(D))},
         int(st.N_OBS - ((p == "group_a") & (rare == "group_a")).sum())),
        ("name-form", {B: grp(B, [obs("population")]), C: grp(C, [cg(B)], visible={"mode": "except", "keys": [["c:group_a"]]}),
                       "cell-plot-a": plot(cg(C))}, st.N_OBS),           # the page's ids never equal a name: every group stays on
    ]
    for tag, configs, want in cases:
        numbers, done = numbers_of(configs, tmp_path / tag, store)
        assert numbers["cell-plot-a#mask"]["drawn"] == want, (tag, numbers["cell-plot-a#mask"]["drawn"], want, done.stderr[-300:])


@needs_run
@pytest.mark.parametrize("i", range(len(TEXTS)))
def test_check_outer_visible_ids_of_awkward_text(tmp_path, store, i):
    u = np.array(TEXTS, dtype=object)[np.arange(st.N_OBS) % len(TEXTS)]
    configs = {B: grp(B, [obs("u")]), C: grp(C, [cg(B)], visible={"mode": "except", "keys": [[gid(["c:" + TEXTS[i]])]]}), "cell-plot-a": plot(cg(C))}
    numbers, done = numbers_of(configs, tmp_path, store)
    assert numbers["cell-plot-a#mask"]["drawn"] == int((u != TEXTS[i]).sum()), (repr(TEXTS[i]), done.stderr[-300:])


@needs_run
def test_check_a_control_character_in_a_key_is_carried_where_an_outer_id_is_read(tmp_path, store, data):
    """Round 6 (N3): the id of a key with a tab is the page's (JSON.stringify and json.dumps escape it alike), so the outer id is read."""
    p = pop(data)
    configs = {B: grp(B, [obs("tabbed")]), C: grp(C, [cg(B)], visible={"mode": "except", "keys": [[gid(["c:tab\tx"])]]}), "cell-plot-a": plot(cg(C))}
    numbers, done = numbers_of(configs, tmp_path, store)
    assert numbers["cell-plot-a#mask"]["drawn"] == int((p != "group_a").sum()), done.stderr[-400:]


# --- B3: minor (over-cautious) --------------------------------------------------------------------------------------------------------------


@needs_run
@pytest.mark.parametrize("form", ["colour", "count", "outer"])
def test_minor_a_control_character_in_a_category_stops_every_carried_grouping(tmp_path, store, data, form):
    """JSON.stringify and json.dumps write a control character identically (\\t, \\n, \\b, \\f, \\r, \\u00XX lowercase; checked with node),
    and a plain colour or count over a grouping reads no id at all; yet _group_level_id raises for the whole node. Round 4 computed these."""
    p = pop(data)
    tabbed = {B: grp(B, [obs("tabbed")])}
    if form == "colour":
        numbers, done = numbers_of({**tabbed, "cell-plot-a": plot(cg(B))}, tmp_path, store)
        assert numbers["cell-plot-a#mask"] is not None and numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS, done.stderr[-300:]
    elif form == "count":
        numbers, done = numbers_of({**tabbed, "cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": {"source": cg(B)}}},
                                   tmp_path, store)
        assert numbers["cell-count-a#counts"] is not None, done.stderr[-300:]
    else:
        configs = {**tabbed, C: grp(C, [cg(B)], visible={"mode": "except", "keys": [[gid(["c:group_b"])]]}), "cell-plot-a": plot(cg(C))}
        numbers, done = numbers_of(configs, tmp_path, store)
        assert numbers["cell-plot-a#mask"] is not None and numbers["cell-plot-a#mask"]["drawn"] == int((p != "group_b").sum()), done.stderr[-300:]
