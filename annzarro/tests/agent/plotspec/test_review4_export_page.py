"""Review round 4 of the export (family page): an inner grouping's off level, the Color row's hiddenLevels, named stops.

``test_finding_*`` asserts what the page draws (or an honest stop); a failure is a finding. ``test_check_*`` should pass.
Expectations come from the page JS (grouping-order.js offByOf/ownOffOf, group-sources.js readingOf, utils/hidden-levels.js,
legend-entries.js applyLevels, plot-make-helper.js withLegendProxies, array-stats.js inferValueType, level-id.js groupLevelId).
"""
import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec import adapters, export
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run

DATASET = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
B, C, D = "cell-grouping-b", "cell-grouping-c", "cell-grouping-d"
EX_A = {"mode": "except", "keys": [["c:group_a"]]}


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review4_page_store") / "plot.zarr"))


@pytest.fixture(scope="module")
def flag_store(tmp_path_factory):
    """A small store with a boolean column and a categorical of integer categories (the page draws both as categories)."""
    import anndata
    import scipy.sparse as sp
    data = st.make_data(st.SEED)
    p = data.obs["population"].astype(str).to_numpy()
    obs = pd.DataFrame({"flag": p == "group_a", "intcat": pd.Categorical(np.where(p == "group_a", 0, np.where(p == "group_b", 1, 2)))},
                       index=[f"cell_{i:04d}" for i in range(st.N_OBS)])
    a = anndata.AnnData(X=sp.csr_matrix((st.N_OBS, 3), dtype=np.float32), obs=obs, obsm={"X_umap": data.obsm["X_umap"]})
    path = str(tmp_path_factory.mktemp("review4_flag_store") / "flag.zarr")
    a.write_zarr(path)
    return path


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


def obs(key):
    return {"type": "obs", "key": key}


def cg(key):
    return {"type": "cell-group", "key": key}


def grp(gid, parts, **extra):
    return {"id": gid, "version": 1, "partitionings": [{"source": s} for s in parts], **extra}


def plot(color, **extra):
    return {"id": "cell-plot-a", **cm.umap(color=color), **extra}


def numbers_of(configs, tmp_path, store, large=None):
    spec = build(cm.panel_set("r4", configs), dataset=DATASET)
    if large is None:
        text = adapters.full_script(spec, limit=10 ** 7)
    else:
        rules = {s["rule"] for n in spec["nodes"].values() for s in n.get("steps") or [] if isinstance(s.get("rule"), str)}
        text = export.script(spec, adapters.reference_modules(), adapters=adapters.adapter_modules(), limit=10 ** 8,
                             unfed={r for r in rules if r.startswith(adapters.UNFED)}, large=large)
    tmp_path.mkdir(parents=True, exist_ok=True)
    done, numbers, _ = run(text, tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    return spec, numbers, done


def pop(data):
    return data.obs["population"].astype(str).to_numpy()


# --- findings -----------------------------------------------------------------------------------------------------------------------------


@needs_run
@pytest.mark.parametrize("key,hidden", [("flag", "true"), ("intcat", "0")])
def test_finding_hidden_levels_of_a_boolean_or_integer_category_colour_are_drawn(tmp_path, flag_store, data, key, hidden):
    """The page draws a boolean column as categories (array-stats.js inferValueType: booleans are categorical; plot-make.js convertBooleans
    labels them "true"/"false") and a categorical column by its categories (plot-make.js `data.categories[key]`), so a stored hiddenLevels
    hides the level's trace (legend-entries.js applyLevels). page.py `_mask` classifies the colour by its numpy dtype (`_numeric`: kind
    "b" and an integer-category array are numbers), so `kind == "categorical"` is false and the HiddenLevels stop is skipped."""
    _, numbers, done = numbers_of({"cell-plot-a": plot({**obs(key), "hiddenLevels": [hidden]})}, tmp_path, flag_store)
    mask = numbers["cell-plot-a#mask"]
    page_drawn = int((pop(data) != "group_a").sum())
    assert mask is None or mask["drawn"] == page_drawn, (mask["drawn"], page_drawn, done.stderr[-400:])


@needs_run
def test_finding_the_outer_groupings_own_visible_in_the_page_id_form_is_ignored(tmp_path, store_path, data):
    """A grouping built on another has level ids ``g:<json key>`` (core/cell_groups.py:1126, level-id.js groupLevelId), and the page stores
    its ``visible`` keys in that form. The script keys the outer groups by the inner group NAMES (export.py _carry: levels = groups), so
    reference groups.py _is_shown never matches and every group stays on."""
    configs = {B: grp(B, [obs("population")]), C: grp(C, [cg(B)], visible={"mode": "except", "keys": [['g:["c:group_a"]']]}),
               "cell-plot-a": plot(cg(C))}
    _, numbers, _ = numbers_of(configs, tmp_path, store_path)
    mask = numbers["cell-plot-a#mask"]
    page_drawn = int((pop(data) != "group_a").sum())
    assert mask is None or mask["drawn"] == page_drawn, (mask["drawn"], page_drawn)


# --- checks -------------------------------------------------------------------------------------------------------------------------------


@needs_run
def test_check_an_inner_off_level_in_every_form(tmp_path, store_path, data):
    p = pop(data)
    rare = data.obs["rare"].astype(str).to_numpy()
    wna = data.obs["with_na"].astype(object).to_numpy()
    not_a = int((p != "group_a").sum())
    cases = [
        ("first", {B: grp(B, [obs("population")], visible=EX_A), C: grp(C, [cg(B), obs("rare")]), "cell-plot-a": plot(cg(C))}, not_a),
        ("second", {B: grp(B, [obs("population")], visible=EX_A), C: grp(C, [obs("rare"), cg(B)]), "cell-plot-a": plot(cg(C))}, not_a),
        ("only", {B: grp(B, [obs("population")], visible={"mode": "only", "keys": [["c:group_b"]]}), C: grp(C, [cg(B)]),
                  "cell-plot-a": plot(cg(C))}, int((p == "group_b").sum())),
        ("three", {B: grp(B, [obs("population")], visible=EX_A), C: grp(C, [cg(B)]), D: grp(D, [cg(C)]), "cell-plot-a": plot(cg(D))}, not_a),
        ("na", {B: grp(B, [obs("with_na")], visible={"mode": "except", "keys": [["@na"]]}), C: grp(C, [cg(B)]), "cell-plot-a": plot(cg(C))},
         int(sum(isinstance(v, str) for v in wna))),
        ("inner2", {B: grp(B, [obs("population"), obs("rare")], visible={"mode": "except", "keys": [["c:group_a", "c:group_a"]]}),
                    C: grp(C, [cg(B)]), "cell-plot-a": plot(cg(C))}, int(st.N_OBS - ((p == "group_a") & (rare == "group_a")).sum())),
        ("small", {B: grp(B, [obs("rare")], visible=EX_A), C: grp(C, [cg(B)], small={"threshold": 10, "mode": "collect"}),
                   "cell-plot-a": plot(cg(C))}, int((rare != "group_a").sum())),
    ]
    for tag, configs, want in cases:
        _, numbers, _ = numbers_of(configs, tmp_path / tag, store_path)
        assert numbers["cell-plot-a#mask"]["drawn"] == want, (tag, numbers["cell-plot-a#mask"]["drawn"], want)
        outer = numbers[(D if tag == "three" else C) + "#groups"]
        assert outer["cells_grouped"] == st.N_OBS, (tag, outer["cells_grouped"])


@needs_run
def test_check_a_count_plot_over_the_outer_grouping_leaves_the_off_groups_out(tmp_path, store_path, data):
    configs = {B: grp(B, [obs("population")], visible=EX_A), C: grp(C, [cg(B)]),
               "cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": {"source": cg(C)}}}
    _, numbers, _ = numbers_of(configs, tmp_path, store_path)
    p = pop(data)
    assert numbers["cell-count-a#counts"]["counts"] == [int((p == "group_b").sum()), int((p == "group_c").sum())]


@needs_run
def test_check_hidden_levels_stop_where_the_page_hides_and_compute_where_it_does_not(tmp_path, store_path):
    stops = [({**obs("population"), "hiddenLevels": ["group_a"]}, {}), ({**obs("population"), "hiddenLevels": [1, "group_a"]}, {}),
             ({**obs("population"), "hiddenLevels": ["no such level"]}, {}), ({**cg(B), "hiddenLevels": ['g:["c:group_a"]']}, {B: grp(B, [obs("population")])})]
    for i, (color, extra) in enumerate(stops):
        _, numbers, done = numbers_of({"cell-plot-a": plot(color), **extra}, tmp_path / ("s%d" % i), store_path)
        assert numbers["cell-plot-a#mask"] is None and numbers["cell-plot-a#draw"] is None, i
        assert '"cell-plot-a#mask" (HiddenLevels)' in done.stderr and '"cell-plot-a#colorScale" (after HiddenLevels)' in done.stderr, done.stderr
    # a numeric colour has one trace with no legend entry (plot-make-helper.js POINTS): nothing is hidden; a non-text id is dropped (hiddenOf)
    for i, color in enumerate(({**obs("measure"), "hiddenLevels": ["group_a"]}, {**obs("population"), "hiddenLevels": [1, 2]})):
        _, numbers, done = numbers_of({"cell-plot-a": plot(color)}, tmp_path / ("c%d" % i), store_path)
        assert numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS and "HiddenLevels" not in done.stderr, i


@needs_run
def test_check_an_axis_by_a_grouping_and_the_large_plot_line_are_named(tmp_path, store_path):
    configs = {B: grp(B, [obs("population")], visible=EX_A),
               "cell-plot-a": {"id": "cell-plot-a", "x": cg(B), "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "color": obs("measure")}}
    _, numbers, done = numbers_of(configs, tmp_path / "axis", store_path)
    assert numbers["cell-plot-a#mask"] is None and '"cell-plot-a#mask" (AxisByGrouping)' in done.stderr, done.stderr
    _, numbers, done = numbers_of({"cell-plot-a": plot(obs("measure"))}, tmp_path / "large", store_path, large=(5000, {"cell-plot-a"}))
    for aspect in ("mask", "color", "colorScale"):
        assert numbers["cell-plot-a#" + aspect] is None
        assert '"cell-plot-a#%s" (above the large-plot line)' % aspect in done.stderr, (aspect, done.stderr)


# --- round 5: the page's own classification of a colour, and the outer grouping's ids ---------------------------------------------------------


@needs_run
@pytest.mark.parametrize("key", ["flag", "intcat"])
def test_a_boolean_or_integer_category_colour_has_no_colour_scale(tmp_path, flag_store, key):
    """The page draws these as a legend with no range (array-stats.js inferValueType; plot-make.js data.categories), so no [0, 1] scale is printed."""
    _, numbers, _ = numbers_of({"cell-plot-a": plot(obs(key))}, tmp_path, flag_store)
    assert numbers["cell-plot-a#colorScale"] is None, numbers["cell-plot-a#colorScale"]
    assert numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS


@needs_run
def test_hidden_levels_on_an_integer_number_colour_without_categories_are_a_stop_or_the_page_numbers(tmp_path, store_path):
    """A numeric column that is no category draws one trace with no legend entry: nothing is hidden, the mask is computed."""
    _, numbers, done = numbers_of({"cell-plot-a": plot({**obs("measure"), "hiddenLevels": ["0"]})}, tmp_path, store_path)
    assert numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS and "HiddenLevels" not in done.stderr


@needs_run
def test_an_outer_groupings_visible_in_the_page_id_form_turns_the_group_off_in_a_count_plot(tmp_path, store_path, data):
    """The bar over the outer grouping leaves out the group its ``visible`` names by the page's id ``g:<json key>``."""
    configs = {B: grp(B, [obs("population")]), C: grp(C, [cg(B)], visible={"mode": "except", "keys": [['g:["c:group_a"]']]}),
               "cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "bar", "x": {"source": cg(C)}}}
    _, numbers, _ = numbers_of(configs, tmp_path, store_path)
    p = pop(data)
    assert numbers["cell-count-a#counts"]["counts"] == [int((p == "group_b").sum()), int((p == "group_c").sum())]


@needs_run
def test_an_outer_groupings_visible_only_in_the_page_id_form(tmp_path, store_path, data):
    configs = {B: grp(B, [obs("population")]), C: grp(C, [cg(B)], visible={"mode": "only", "keys": [['g:["c:group_b"]']]}),
               "cell-plot-a": plot(cg(C))}
    _, numbers, _ = numbers_of(configs, tmp_path, store_path)
    assert numbers["cell-plot-a#mask"]["drawn"] == int((pop(data) == "group_b").sum())


@needs_run
def test_an_outer_groupings_group_overrides_keyed_by_a_page_id_stop_by_name(tmp_path, store_path):
    """An override that switches an outer group off, keyed by its ``g:`` id, is the named stop OffByOverride, never a number that keeps the group."""
    override = [{"name": "A", "key": ['g:["c:group_a"]'], "off": True}]
    configs = {B: grp(B, [obs("population")]), C: grp(C, [cg(B)], groupOverrides=override), "cell-plot-a": plot(cg(C))}
    _, numbers, done = numbers_of(configs, tmp_path, store_path)
    assert numbers[C + "#groups"] is None and "OffByOverride" in done.stderr, done.stderr[-600:]
    assert numbers["cell-plot-a#mask"] is None or numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS - 4000


@needs_run
def test_a_statistics_panel_over_an_outer_grouping_with_a_page_id_visible_stops_by_name(tmp_path, store_path):
    """The stats read the outer grouping's ``visible`` whatever its key form: a group turned off by ``g:<json key>`` is the stop GroupsTurnedOff."""
    dots = {"id": "cell-gene-a", "version": 1, "mode": "dots", "scale": "z_groups", "color": {"stat": "mean", "layer": "X"},
            "size": {"stat": "fraction_of_cells", "layer": "counts"}, "cellAxis": cg(C),
            "sections": [{"source": "gene-signature-up", "rows": "genes"}]}
    configs = {"gene-signature-up": cm.signature("gene-signature-up", cm.UP), B: grp(B, [obs("population")]),
               C: grp(C, [cg(B)], visible={"mode": "except", "keys": [['g:["c:group_a"]']]}), "cell-gene-a": dots}
    _, numbers, done = numbers_of(configs, tmp_path, store_path)
    assert "GroupsTurnedOff" in done.stderr, ({k: str(v)[:80] for k, v in numbers.items() if "cell-gene-a" in k or k.startswith(C)}, done.stderr[-800:])


@needs_run
def test_an_outer_grouping_without_visible_names_its_groups_by_the_page_ids(tmp_path, store_path):
    """The stats' groups of an outer grouping are the inner groups: three of them, whatever the names."""
    dots = {"id": "cell-gene-a", "version": 1, "mode": "dots", "scale": "z_groups", "color": {"stat": "mean", "layer": "X"},
            "size": {"stat": "fraction_of_cells", "layer": "counts"}, "cellAxis": cg(C),
            "sections": [{"source": "gene-signature-up", "rows": "genes"}]}
    configs = {"gene-signature-up": cm.signature("gene-signature-up", cm.UP), B: grp(B, [obs("population")]), C: grp(C, [cg(B)]), "cell-gene-a": dots}
    _, numbers, done = numbers_of(configs, tmp_path, store_path)
    assert numbers[C + "#groups"]["sizes"] == [4000, 3000, 2000], numbers[C + "#groups"]
    assert numbers[C + "#groups"]["groups"] == ['g:["c:group_a"]', 'g:["c:group_b"]', 'g:["c:group_c"]']
