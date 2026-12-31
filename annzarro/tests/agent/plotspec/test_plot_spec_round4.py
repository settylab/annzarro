"""Round 4 of lane 11 (the answer of ``plot_spec``): the bound that always holds, the site's lines, a panel that keeps what its numbers need, the
names of cells without Values, and what cleaning does to dataset text. The review's own cases are in ``test_review_probe_tool23_*``."""
import json
import logging

import pytest

from annzarro.agent.check import check_panel_set
from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module


@pytest.fixture(autouse=True)
def _quiet_readers():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("round4") / "plot.zarr")


def numbers_of(answer):
    return {n: node.get("numbers") for n, node in answer["nodes"].items()}


# ------------------------------------------------------------------------------------------------ B1: the bound

def test_the_bound_holds_for_a_subset_condition_list_and_names_what_it_left_out(store):
    """Mutation: the last step of `_fit` removed, or `left_out` not naming the list (the answer fits and no one learns what is missing)."""
    where = [{"col": "population", "op": "in", "values": ["v" * 390 + str(i)]} for i in range(1000)]
    doc = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset={"n": 100, "seed": 1, "where": where})
    answer = plot_spec(store, doc, numbers=False)
    assert answer_module._size(answer) <= answer_module.MAX_ANSWER_BYTES
    assert "view.subset.where" in answer["left_out"] and answer["view"]["subset"]["where"] == [] and answer["view"]["subset"]["where_total"] == 1000


def test_the_bound_holds_for_a_ring_of_groupings_and_names_the_cycles(store):
    """Mutation: as above for `cycles` (`cycles_total` is how many there were)."""
    n = 800
    ids = [f"cell-grouping-{i:04d}" + "g" * 370 for i in range(n)]
    configs = {ids[i]: {"id": ids[i], "version": 1, "partitionings": [{"source": {"type": "cell-group", "key": ids[(i + 1) % n]}}]} for i in range(n)}
    answer = plot_spec(store, case_module.panel_set("c", configs), numbers=False)
    assert answer_module._size(answer) <= answer_module.MAX_ANSWER_BYTES
    assert "cycles" in answer["left_out"] and answer["cycles"] == [] and answer["cycles_total"] == 1


def test_an_answer_over_the_bound_that_nothing_can_cut_is_the_fixed_minimal_answer(store, monkeypatch):
    """Replaces `..._fails_loudly` (the assert it expected is gone: the final boundary returns the fixed minimal answer and never raises).
    Mutation: the minimal fallback removed (the cut answer is returned over the limit) or an assert put back."""
    monkeypatch.setattr(answer_module, "MAX_ANSWER_BYTES", 10)
    answer = plot_spec(store, case_module.CASES[0]["document"], numbers=False)
    assert answer["status"] == "truncated" and answer["truncated"] is True and answer["nodes"] == {}
    assert [f["code"] for f in answer["findings"]] == ["answer_truncated"] and answer["errors_total"] == 0


# ------------------------------------------------------------------------------------------------ B2: the site's lines

def test_site_lines_read_the_flask_keys_and_keep_the_built_in_line_for_what_is_not_a_number():
    """Mutation: a key renamed (`ui_subset_size`), the size allowed to be 0, or a text taken as a number."""
    from annzarro.agent.plotspec.answer import site_lines
    built_in = site_lines()
    got = site_lines({"ui_subset_threshold": 100, "ui_subset_size": 0, "ui_subset_seed": "7", "ui_large_plot_points": "50"})
    assert got["subset_threshold"] == 100 and got["subset_size"] == 1 and got["subset_seed"] == 7 and got["large_plot_points"] == 50
    odd = site_lines({"ui_subset_threshold": "many", "ui_subset_seed": True, "ui_large_plot_points": None})
    assert odd == built_in


def test_the_one_site_dict_builds_the_specification_and_computes_the_numbers(store):
    """Mutation: `site` handed to the builder only (the numbers are then of the built-in lines) or to the evaluator only (`view.subset.n` says
    null where the numbers are of a subset). The store has 9,000 cells."""
    doc = case_module.CASES[[c["name"] for c in case_module.CASES].index("embedding_gene")]["document"]
    doc = json.loads(json.dumps(doc))
    doc["view"].pop("subset", None)
    answer = plot_spec(store, doc, site={"subset_threshold": 100, "subset_size": 50, "subset_seed": 7})
    subset = answer["view"]["subset"]
    assert (subset["n"], subset["seed"], subset["default"]) == (50, 7, True)
    assert subset["numbers"]["subset.rank@1"]["taken"]["value"] == 50


def test_a_site_that_moves_the_large_plot_line_refuses_the_numbers_of_a_plot_over_it(store):
    """Mutation: `site` not passed to `evaluate` (the evaluator reads `large_plot_points` only from `ctx.site`; the built-in line is a million
    cells, so the numbers are computed on a plot the page draws in large-plot mode). Fails with the site dropped from that one call."""
    doc = case_module.CASES[[c["name"] for c in case_module.CASES].index("embedding_gene")]["document"]
    plain = plot_spec(store, doc)
    moved = plot_spec(store, doc, site={"large_plot_points": 100})
    color = "cell-plot-a#color"
    assert list(plain["nodes"][color]["numbers"].values())[0]["floor"]["value"] is not None
    refused = list(moved["nodes"][color]["numbers"].values())[0]["floor"]
    assert refused["value"] is None and refused["reason"] == "large_plot_mode" and refused["limit"] == 100


def test_the_command_reads_the_site_lines_of_its_configuration(store, tmp_path, capsys):
    """Mutation: `panel-sets spec` handing `plot_spec` no site (the built-in lines whatever `--config` says)."""
    from annzarro.cli import main
    config = tmp_path / "site.yaml"
    config.write_text("ui:\n  defaults:\n    subset_threshold: 100\n    subset_size: 50\n    subset_seed: 7\n")
    document = tmp_path / "set.json"
    document.write_text(json.dumps(case_module.CASES[[c["name"] for c in case_module.CASES].index("embedding_gene")]["document"]))
    # the set names no subset of its own: the site's default is what the page opens with
    loaded = json.loads(document.read_text())
    loaded["view"].pop("subset", None)
    document.write_text(json.dumps(loaded))
    try:
        rc = main(["--config", str(config), "panel-sets", "spec", store, str(document), "--no-numbers"])
    except SystemExit as e:
        rc = e.code
    answer = json.loads(capsys.readouterr().out)
    assert rc == 0 and (answer["view"]["subset"]["n"], answer["view"]["subset"]["seed"]) == (50, 7)


# ------------------------------------------------------------------------------------------------ M1: a panel keeps what its numbers need

def test_a_panel_has_in_a_set_of_many_panels_the_numbers_it_has_in_the_whole(store):
    """Mutation: `_narrow` keeping ancestors in the graph alone (a column a filter finds by its title is dropped, and every row passes). Every case,
    every panel, numbers on."""
    checked = 0
    for case in case_module.CASES:
        whole = plot_spec(store, case["document"])
        panels = sorted({node["panel"] for node in whole["nodes"].values()})
        if len(panels) < 2 or whole["numbers"]["status"] != "ok":
            continue
        for panel in panels:
            part = plot_spec(store, case["document"], panel=panel)
            assert part["numbers"]["status"] == "ok", (case["name"], panel)
            assert numbers_of(part) == {n: v for n, v in numbers_of(whole).items() if n in part["nodes"]}, (case["name"], panel)
            checked += 1
    assert checked >= 6, checked


# ------------------------------------------------------------------------------------------------ M2: no cell name without Values

def cell_table(**more):
    return case_module.panel_set("p", {
        "cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True, **more},
        "cell-plot-c": {"id": "cell-plot-c", **case_module.umap(), "tableFilter": "cell-table-a"}})


CRITERIA = {
    "origData": {"condition": "=", "data": "Cell ID", "origData": "_index", "type": "string", "value": ["cell_0042"]},
    "by_title": {"condition": "=", "data": "Cell ID", "type": "string", "value": ["cell_0042"]},
    "stale": {"condition": "=", "data": "Cell ID", "origData": "obs_gone_main", "type": "string", "value": ["cell_0042"]},
}


@pytest.mark.parametrize("which", sorted(CRITERIA))
def test_a_condition_that_may_name_a_cell_loses_its_values_without_values(store, which):
    """Mutation: a criterion copied whole (its column found by title or stale origData), or only `_index` recognised."""
    config = {"searchBuilderConfig": {"logic": "AND", "criteria": [CRITERIA[which]]}}
    nested = {"searchBuilderConfig": {"logic": "AND", "criteria": [{"logic": "OR", "criteria": [CRITERIA[which]]}]}}
    for extra in (config, nested):
        doc = cell_table(**extra)
        assert "cell_0042" not in json.dumps(plot_spec(store, store_module.store_set(store, doc), values=False)), which
        assert "cell_0042" in json.dumps(plot_spec(store, doc, numbers=False, values=True)), "with Values the condition is as written"


def test_a_condition_on_a_listed_column_keeps_its_values_without_values(store):
    """Mutation: every criterion stripped (a condition on a named column of the table is not a cell name)."""
    criterion = {"condition": "=", "data": "population", "origData": "obs_population_main", "type": "string", "value": ["group_b"]}
    answer = plot_spec(store, cell_table(searchBuilderConfig={"logic": "AND", "criteria": [criterion]}), values=False)
    assert "group_b" in json.dumps(answer["nodes"]["cell-table-a#filter"]["steps"])


def test_a_search_text_is_withheld_without_values(store):
    """Mutation: `searchText` copied (it may be a cell name typed in the box)."""
    doc = cell_table(searchText="cell_0042")
    ref = store_module.store_set(store, doc)
    assert "cell_0042" not in json.dumps(plot_spec(store, ref, values=False))
    assert "cell_0042" in json.dumps(plot_spec(store, doc, numbers=False, values=True))
    assert "cell_0042" not in json.dumps(check_panel_set(store, ref, values=False).as_dict())


# ------------------------------------------------------------------------------------------------ Minor 2: cleaning does not merge

def test_two_panels_whose_ids_read_alike_are_two_panels_in_the_answer_and_can_be_asked_by_it(store):
    """Mutation: the cleaned panel field not told apart like the element ids (two panels become one and `panel=` selects both)."""
    doc = case_module.panel_set("p", {pid: {"id": pid, **case_module.umap()} for pid in ("cell-plot-a\x07b", "cell-plot-a b")})
    whole = plot_spec(store, doc, numbers=False)
    shown = sorted({node["panel"] for node in whole["nodes"].values()})
    assert len(shown) == 2, shown
    only = plot_spec(store, doc, numbers=False, panel=shown[1])
    assert len(only["nodes"]) * 2 == len(whole["nodes"]), "one panel's elements, not both (the answer then writes that panel's id without the number)"


def test_levels_in_steps_keep_a_space_and_an_invisible_character_as_escapes(store):
    """Mutation: the levels of `steps` cleaned like a title (two levels collapse into one, a separator loses its spaces)."""
    ticked = ["T  cell", "T cell", "a‮b", " x "]
    doc = case_module.panel_set("g", {
        "cell-grouping-b": {"id": "cell-grouping-b", "version": 1, "partitionings": [{"source": case_module.obs("population"), "ticked": ticked, "fixed": True}]},
        "cell-plot-c": {"id": "cell-plot-c", **case_module.umap(color={"type": "cell-group", "key": "cell-grouping-b"})}})
    step = plot_spec(store, doc, numbers=False)["nodes"]["cell-grouping-b#factor:0"]["steps"][0]
    assert step["ticked"] == ["T  cell", "T cell", "a\\u202eb", " x "]
