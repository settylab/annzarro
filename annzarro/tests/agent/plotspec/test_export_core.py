"""The export's own bookkeeping, joined to the builder: the subset the script makes (a stored part, rows that are not computed), the score's rows,
the large-plot line, the nodes that are code with no value, and the nodes the header must not count as code.

Each test runs the fixture store of ``store.py`` through the builder, the references and the adapters and holds the script's number against the
product's (``annzarro.core.subset``, ``annzarro.core.gene_score``) or against what the page shows.
"""
import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec import adapters, export
from annzarro.agent.plotspec.build import build
from annzarro.core import subset as product_subset
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run

DATASET = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("export_core_store") / "plot.zarr"))


def plot(color, **extra):
    return {"id": "cell-plot-a", **cm.umap(color=color), **extra}


def signature_panels(**more):
    return {"gene-signature-s": cm.signature("gene-signature-s", cm.UP[:3]), "cell-plot-a": plot({"type": "gene-signature", "key": "gene-signature-s"}), **more}


def numbers_of(document, tmp_path, store, dataset=DATASET, strict=False, **options):
    spec = build(document, dataset=dataset)
    args = ("--numbers", "x", "--strict") if strict else ("--numbers", "x")
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 7, **options), tmp_path, *args, store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    return spec, numbers, done


def product_rows(spec):
    return product_subset.select_indices(st.N_OBS, product_subset.parse_spec({k: v for k, v in spec.items() if k in ("n", "seed", "part")}), lambda name: [])[0]


# --- 2. a stored part --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("given, kept", [({"n": 3000, "seed": 7, "part": 2}, 2), ({"n": 3000, "seed": 7, "part": 0}, None), ({"n": 3000, "seed": 7}, None)])
def test_the_builder_carries_a_stored_part_of_the_subset_and_writes_none_for_part_zero(given, kept):
    spec = build(cm.panel_set("p", {"cell-plot-a": plot({"type": "obs", "key": "signed"})}, subset=given), dataset=DATASET)
    assert spec["view"]["subset"].get("part") == kept
    assert ("part" in spec["view"]["subset"]) == (kept is not None)


@pytest.mark.parametrize("part", [False, "", [], {}, 0.0, -0.0, "0"], ids=["false", "empty text", "empty list", "empty object", "0.0", "-0.0", "text 0"])
def test_the_builder_writes_a_stored_part_that_is_no_number_so_the_adapter_can_stop_it(part):
    """A part that is no whole number from 0 is dropped by the page (the default subset); the step must carry it, or the adapter computes. A list or an
    object is carried as a marker, never copied. A numeric zero stays out."""
    spec = build(cm.panel_set("p", {"cell-plot-a": plot({"type": "obs", "key": "signed"})}, subset={"n": 3000, "seed": 7, "part": part}), dataset=DATASET)
    numeric_zero = isinstance(part, float) and part == 0
    assert ("part" in spec["view"]["subset"]) == (not numeric_zero)
    if not numeric_zero:
        marker = f"<{type(part).__name__} of {len(part)}>" if isinstance(part, (list, dict)) else part
        assert spec["view"]["subset"]["part"] == marker


@needs_run
def test_a_stored_subset_part_is_the_part_the_script_reads(tmp_path, store_path):
    document = cm.panel_set("part", {"cell-plot-a": plot({"type": "obs", "key": "signed"})}, subset={"n": 3000, "seed": 7, "part": 1})
    _, numbers, _ = numbers_of(document, tmp_path, store_path, strict=True)
    part1 = product_subset.select_indices(st.N_OBS, product_subset.parse_spec({"n": 3000, "seed": 7, "part": 1}), lambda name: [])[0]
    part0 = product_subset.select_indices(st.N_OBS, product_subset.parse_spec({"n": 3000, "seed": 7}), lambda name: [])[0]
    assert part0.tolist() != part1.tolist()
    assert numbers["view#subset"] == part1.tolist()
    assert len(numbers["cell-plot-a#x"]) == 3000


# --- 8, 11. rows that are not computed are a stop, and a score is over its subset ---------------------------------------------------------


@needs_run
def test_a_subset_the_script_cannot_make_stops_every_node_that_works_on_its_rows_and_says_so(tmp_path, store_path):
    subset = {"n": 2000, "seed": 3, "where": [{"col": "signed", "op": ">", "value": 0}]}
    document = cm.panel_set("where", signature_panels(), subset=subset)
    spec, numbers, done = numbers_of(document, tmp_path, store_path)
    assert numbers["view#subset"] is None
    assert numbers["gene-signature-s#score"] is None and numbers["cell-plot-a#x"] is None and numbers["cell-plot-a#color"] is None
    assert numbers["gene-signature-s#genes"] is not None, "the gene list works on no cell"
    stopped = [line for line in done.stderr.splitlines() if line.startswith("not computed: ")]
    assert 'not computed: "gene-signature-s#score" (rows not computed)' in stopped
    assert 'not computed: "view#subset" (no value)' in stopped
    assert all(" " <= ch <= "~" for line in stopped for ch in line)


@needs_run
def test_a_score_is_over_the_subset_rows_and_not_over_every_cell(tmp_path, store_path):
    document = cm.panel_set("subset", signature_panels(), subset={"n": 2500, "seed": 11})
    spec, numbers, _ = numbers_of(document, tmp_path, store_path, strict=True)
    rows = product_rows({"n": 2500, "seed": 11})
    assert numbers["view#subset"] == rows.tolist()
    score = np.asarray(numbers["gene-signature-s#score"], dtype=np.float64)
    assert score.shape == (2500,), "a score over every cell would have %d values" % st.N_OBS
    assert np.isfinite(score).sum() > 2000


def test_the_score_node_reads_the_subset_as_its_row_input():
    spec = build(cm.panel_set("subset", signature_panels(), subset={"n": 2500, "seed": 11}), dataset=DATASET)
    assert spec["nodes"]["gene-signature-s#score"]["inputs"] == ["gene-signature-s#genes", "view#subset"]
    assert ["view#subset", "gene-signature-s#score", "rows"] in spec["graph"]


# --- 9. the large-plot line ---------------------------------------------------------------------------------------------------------------


@needs_run
def test_above_the_large_plot_line_the_nodes_of_a_cell_plot_are_a_stop_and_below_it_they_are_not(tmp_path, store_path):
    document = cm.panel_set("big", {"cell-plot-a": plot({"type": "obs", "key": "signed"})}, subset=None)
    document["view"]["subset"] = None
    spec = build(document, dataset=DATASET)
    from annzarro.agent.plotspec.adapters import _large_plot_panels
    assert _large_plot_panels(spec) == {"cell-plot-a"}
    for points, stopped in ((st.N_OBS, False), (st.N_OBS - 1, True)):                  # the line is "more than" points (check.py: effective > line)
        text = export.script(spec, adapters.reference_modules(), adapters=adapters.adapter_modules(), limit=10 ** 8, large=(points, {"cell-plot-a"}))
        (tmp_path / str(points)).mkdir()
        done, numbers, _ = run(text, tmp_path / str(points), "--numbers", "x", store=store_path)
        assert done.returncode == 0, done.stderr[-1500:]
        assert (numbers["cell-plot-a#colorScale"] is None) == stopped and (numbers["cell-plot-a#mask"] is None) == stopped
        assert numbers["cell-plot-a#x"] is not None
        assert ('not computed: "cell-plot-a#rows" (above the large-plot line)' in done.stderr) == stopped          # the first node of the plot on its rows
        assert ('not computed: "cell-plot-a#colorScale" (above the large-plot line)' in done.stderr) == stopped          # each node of the plot is over the line


def test_the_script_names_the_site_line_and_the_panels_of_the_large_plot_mode():
    spec = build(cm.panel_set("big", {"cell-plot-a": plot({"type": "obs", "key": "signed"}), "cell-table-a": {"id": "cell-table-a", "columns": [
        {"type": "obs", "key": "population"}]}}), dataset=DATASET)
    text = adapters.full_script(spec)
    line = [x for x in text.split("\n") if x.startswith("LARGE = json.loads(")]
    assert len(line) == 1 and '\\"points\\":1000000' in line[0] and '\\"panels\\":[\\"cell-plot-a\\"]' in line[0]


@needs_run
def test_above_the_large_plot_line_a_store_of_a_million_and_one_cells_gives_no_colour_range(tmp_path):
    import anndata
    n = 1_000_001
    rng = np.random.default_rng(11)
    colour = rng.random(n) * 0.9
    colour[12345] = 1.0
    umap = rng.normal(size=(n, 2)).astype("float32")
    umap[12345, 0] = np.nan
    path = tmp_path / "large.h5ad"
    anndata.AnnData(X=np.zeros((n, 1), dtype="float32"), obs=pd.DataFrame({"v": colour}, index=pd.RangeIndex(n).astype(str)),
                    obsm={"X_umap": umap}).write_h5ad(path)
    document = cm.panel_set("large", {"cell-plot-a": plot({"type": "obs", "key": "v"})})
    document["view"]["subset"] = None
    _, numbers, done = numbers_of(document, tmp_path, path, dataset={"name": "d", "n_obs": n, "n_var": 1})
    assert numbers["cell-plot-a#colorScale"] is None, "the page ranges over every cell there; the script does not model it"
    assert 'not computed: "cell-plot-a#rows" (above the large-plot line)' in done.stderr


# --- 10. what the header counts as code ---------------------------------------------------------------------------------------------------


def spec_of(name):
    case = next(c for c in cm.CASES if c["name"] == name)
    return build(case["document"], dataset=DATASET)


def classes_of(spec):
    text = adapters.full_script(spec, limit=10 ** 8)
    kinds = {}
    reasons = {}
    lines = text.split("\n")
    for n, line in enumerate(lines):
        if line.startswith("out['") or line.startswith('out["'):
            node = line[4:].rsplit("] = ", 1)[0]
            kinds[eval(node)] = "code" if "_run(" in line else "pseudocode"
            if kinds[eval(node)] == "pseudocode":
                reasons[eval(node)] = next(x for x in reversed(lines[:n]) if x.startswith("# pseudocode: "))
    return text, kinds, reasons


def test_a_node_whose_statistics_no_node_supplies_is_pseudocode_and_not_counted_as_code():
    spec = spec_of("dots_signature")
    text, kinds, reasons = classes_of(spec)
    for node_id in ("cell-gene-a#matrix", "cell-gene-a#set", "cell-gene-b#matrix", "cell-gene-b#set"):
        assert kinds[node_id] == "pseudocode", node_id
    assert reasons["cell-gene-a#matrix"] == "# pseudocode: an input it needs is supplied by no node here"
    assert reasons["cell-gene-a#set"] == "# pseudocode: it reads a pseudocode node"
    code = sum(1 for k in kinds.values() if k == "code")
    assert "# code nodes: %d" % code in text and "# pseudocode nodes: %d" % (len(kinds) - code) in text


def test_the_statistics_of_a_cell_count_and_the_colour_bar_of_a_cell_gene_panel_are_pseudocode_in_a_built_specification():
    spec = spec_of("bar_split")
    _, kinds, reasons = classes_of(spec)
    measured = [n for n, node in spec["nodes"].items() if any(s["rule"].startswith(("count.stat@", "count.zscore@", "count.fraction_of_total@")) for s in node.get("steps") or []) ]
    assert measured and all(kinds[n] == "pseudocode" for n in measured)


@needs_run
def test_a_code_node_with_no_value_is_named_on_stderr_unless_the_run_is_strict(tmp_path, store_path):
    spec, numbers, done = numbers_of(next(c for c in cm.CASES if c["name"] == "dots_signature")["document"], tmp_path, store_path)
    text = adapters.full_script(spec, limit=10 ** 8)
    code = [n for n in numbers if "out[%s] = _run(" % ascii(n) in text]
    empty = [n for n in code if numbers[n] is None and not (spec["nodes"].get(n, {}).get("aspect") == "draw" and not spec["nodes"][n].get("steps"))]
    assert empty, "the case has code nodes with no value"
    said = {line.split('"')[1] for line in done.stderr.splitlines() if line.startswith("not computed: ")}
    assert set(empty) <= said


# --- 17. a number the script cannot carry -------------------------------------------------------------------------------------------------


def test_a_non_finite_number_names_its_key_in_the_refusal():
    spec = spec_of("embedding_gene")
    spec["nodes"]["cell-plot-a#colorScale"]["steps"][0]["lo"] = float("inf")
    with pytest.raises(export.ExportRefused) as refused:
        adapters.full_script(spec, limit=10 ** 8)
    assert refused.value.key == "/nodes/cell-plot-a#colorScale/steps/0/lo"
    assert "/nodes/cell-plot-a#colorScale/steps/0/lo" in str(refused.value)


# --- old forms of a stored configuration the page normalises first: the node says it is not computed and names the stop (lane 12, B1, B7, B8) ----------


def dots_document(**grouping):
    import copy
    document = copy.deepcopy(next(c for c in cm.CASES if c["name"] == "dots_signature")["document"])
    document["view"]["layout"]["panelConfigs"]["cell-grouping-g"].update(grouping)
    return document


def stops_of(done):
    return {line.split('"')[1]: line.rsplit("(", 1)[1].rstrip(")") for line in done.stderr.splitlines() if line.startswith("not computed: ")}


@needs_run
@pytest.mark.parametrize("grouping, stop", [({"groupOverrides": [{"name": "group_a", "off": True, "key": ["c:group_a"]}]}, "OffByOverride"),
                                            ({"visible": {"mode": "only"}}, "NoGroupShown")])
def test_a_grouping_of_an_older_link_that_turns_groups_off_says_so_in_the_export(grouping, stop, tmp_path, store_path):
    _, numbers, done = numbers_of(dots_document(**grouping), tmp_path, store_path)
    assert stops_of(done)["cell-grouping-g#groups"] == stop
    assert numbers["cell-grouping-g#groups"] is None


@needs_run
def test_a_grouping_with_a_label_override_and_no_switch_is_no_stop(tmp_path, store_path):
    _, _, done = numbers_of(dots_document(groupOverrides=[{"name": "group_a", "label": "A"}]), tmp_path, store_path)
    assert stops_of(done).get("cell-grouping-g#groups") not in ("OffByOverride", "NoGroupShown")


@needs_run
def test_a_seed_above_the_doubles_whole_numbers_stops_the_score_and_a_smaller_one_is_scored(tmp_path, store_path):
    def panels(seed):
        return {"gene-signature-a": cm.signature("gene-signature-a", cm.UP, method="control_adjusted", seed=seed, bins=4, controls=2)}
    (tmp_path / "big").mkdir()
    (tmp_path / "small").mkdir()
    _, numbers, done = numbers_of(cm.panel_set("seed", panels(2 ** 60 + 1)), tmp_path / "big", store_path)
    assert stops_of(done)["gene-signature-a#score"] == "SeedBeyondDouble" and numbers["gene-signature-a#score"] is None
    _, numbers, done = numbers_of(cm.panel_set("seed", panels(11)), tmp_path / "small", store_path)
    assert "gene-signature-a#score" not in stops_of(done) and numbers["gene-signature-a#score"] is not None
