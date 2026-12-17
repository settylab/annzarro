"""``panel-sets check --render`` on a real server and browser (Python and CLI): tiers 0 to 2 first, then the render; the records and
derived findings join the result; a tile that did not end ready, and a question nobody answered, are exit status 1.

The fixture set is the one of test_render_check.py, cut down: a plot that is ready, a plot whose filter leaves 10 of 200 cells (ready, with
the finding ``mostly_hidden``) and a Cell-Gene Plot over a layer the dataset lacks (ends in ``error``). Needs a browser; skipped without
one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import shutil

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro.agent.check import check_panel_set  # noqa: E402
from annzarro.tests.integration.test_render_check import CAT, SIGNATURE, UMAP, cell_gene, plot, table  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")


def one_set(*ids, drop_layer=True):
    cfg = {
        "cell-plot-ready": plot("cell-plot-ready", color=CAT),
        "cell-plot-few": plot("cell-plot-few", color=CAT, tableFilter="cell-table-few", removeNonTableEntries=True),
        "cell-table-few": table("cell-table-few", "cell_019"),
        "cell-gene-nolayer": cell_gene("cell-gene-nolayer", "nolayer"),
        "gene-signature-S1": SIGNATURE,
    }
    open_ids = [k for k in cfg if k in ids]
    cfg = {k: v for k, v in cfg.items() if k in ids}      # a config the set does not open is checked too (tier 2): leave out what a test does not ask for
    return {"name": "check render", "view": {"v": 1, "constants": {"focusedGene": "GENE004"}, "layout": {
        "v": 1, "controlState": {}, "panelConfigs": cfg,
        "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 // len(open_ids)}] * len(open_ids),
                       "children": [{"type": "tile", "id": i} for i in open_ids]}]}}}


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    path = tmp_path_factory.mktemp("check-render") / "bm.zarr"
    shutil.copytree(FIXTURE, path)
    return str(path)


@pytest.fixture(scope="module")
def ready_run(store, tmp_path_factory):
    out = tmp_path_factory.mktemp("ok")
    return check_panel_set(store, one_set("cell-plot-ready", "cell-plot-few", "cell-table-few"), render=str(out), window="1400x900", timeout=180), out


def blind_to_layers(monkeypatch):
    """Tier 2 now refuses a Cell-Gene Plot over a layer the dataset lacks (review M4), so a set that ends a tile in `error` on the page is
    reached by a check that cannot list the layers (as for a store whose layer list is cut): the render then finds out."""
    from annzarro.agent.check import DatasetFacts
    original = DatasetFacts.slot_complete
    monkeypatch.setattr(DatasetFacts, "slot_complete", lambda self, name: False if name == "layers" else original(self, name))


@pytest.fixture(scope="module")
def failed_run(store, tmp_path_factory):
    out = tmp_path_factory.mktemp("failed")
    with pytest.MonkeyPatch.context() as monkeypatch:
        blind_to_layers(monkeypatch)
        return check_panel_set(store, one_set("cell-plot-ready", "cell-gene-nolayer", "gene-signature-S1"), render=str(out), timeout=180), out


def test_a_set_whose_tiles_all_end_ready_is_exit_0_and_the_findings_are_warnings(ready_run):
    result, out = ready_run
    assert result.tiers == [0, 1, 2, 3] and {p["panel"]: p["state"] for p in result.panels} == {
        "cell-plot-ready": "ready", "cell-plot-few": "ready", "cell-table-few": "ready"}
    assert not result.count("error") and result.exit_code() == 0
    assert [(f["panel"], f["level"]) for f in result.findings if f["code"] == "mostly_hidden"] == [("cell-plot-few", "warning")]
    assert result.exit_code(strict=True) == 1
    assert result.render["window"] == [1400, 900] and (out / "layout.png").is_file()
    assert sorted(p.name for p in out.iterdir()) == sorted(["layout.png"] + [f"{p['panel']}.png" for p in result.panels])
    data = result.as_dict()
    assert data["ok"] is True and data["panels"] == result.panels and data["render"]["layout"] == str(out / "layout.png")
    json.dumps(data)


def test_a_tile_that_ends_in_error_is_exit_1_with_the_record_and_its_image(failed_run):
    result, out = failed_run
    assert not any(f["level"] == "error" and f["code"] != "panel_not_ready" for f in result.findings), "tiers 0 to 2 are clean"
    states = {p["panel"]: p["state"] for p in result.panels}
    assert states["cell-gene-nolayer"] == "error" and states["cell-plot-ready"] == "ready"
    errors = [f for f in result.findings if f["level"] == "error"]
    assert [(f["code"], f["panel"], f["value"]) for f in errors] == [("panel_not_ready", "cell-gene-nolayer", "error")]
    assert errors[0]["path"].endswith("/cell-gene-nolayer")
    assert "nolayer" in next(p for p in result.panels if p["panel"] == "cell-gene-nolayer")["message"]     # the app's words, in the record
    assert "nolayer" not in errors[0]["message"]
    assert result.exit_code() == 1 and (out / "cell-gene-nolayer.png").is_file()


def test_a_question_is_reported_and_yes_does_not_answer_a_computation_that_waits_for_a_go_ahead(store, tmp_path):
    config = tmp_path / "site.yaml"
    config.write_text("limits:\n  live_update_s: 0\n  ask_first_s: 0\n")
    document = one_set("cell-plot-ready", "cell-gene-nolayer", "gene-signature-S1")
    document["view"]["layout"]["panelConfigs"]["cell-gene-nolayer"] = cell_gene("cell-gene-nolayer", "X")
    asked = check_panel_set(store, document, render=str(tmp_path / "a"), timeout=180, config=str(config))
    states = {p["panel"]: p["state"] for p in asked.panels}
    assert states["cell-gene-nolayer"] == "question" and asked.exit_code() == 1
    assert {"asks_first"} <= {f["code"] for f in asked.findings if f["panel"] == "cell-gene-nolayer"}
    answered = check_panel_set(store, document, render=str(tmp_path / "b"), timeout=180, config=str(config), yes=True)
    # --yes presses "Load all N cells?" and nothing else: a computation that waits for a go-ahead is still a question
    assert {p["panel"]: p["state"] for p in answered.panels}["cell-gene-nolayer"] == "question" and answered.exit_code() == 1


def test_the_cli_runs_the_render_and_json_carries_findings_and_records(store, tmp_path, capsys, monkeypatch):
    from annzarro.cli import main
    blind_to_layers(monkeypatch)
    document, out = tmp_path / "set.json", tmp_path / "out"
    document.write_text(json.dumps(one_set("cell-plot-ready", "cell-gene-nolayer", "gene-signature-S1")))
    rc = main(["panel-sets", "check", store, str(document), "--render", str(out), "--window", "1300x800", "--timeout", "180", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 1 and data["ok"] is False and data["tiers"] == [0, 1, 2, 3] and data["render"]["window"] == [1300, 800]
    assert {p["panel"]: p["state"] for p in data["panels"]} == {"cell-plot-ready": "ready", "cell-gene-nolayer": "error", "gene-signature-S1": "ready"}
    assert [f["code"] for f in data["findings"] if f["level"] == "error"] == ["panel_not_ready"]
    assert (out / "layout.png").is_file()
    document.write_text(json.dumps(one_set("cell-plot-ready", "cell-plot-few", "cell-table-few")))
    assert main(["panel-sets", "check", store, str(document), "--render", str(out), "--timeout", "180"]) == 0
    assert "mostly_hidden" in capsys.readouterr().out


def _with_subset(subset):
    document = one_set("cell-plot-ready")
    document["view"]["subset"] = subset
    return document


def test_a_subset_the_page_did_not_apply_is_a_record_and_a_finding(store, tmp_path):
    """The set's subset names a column the dataset lacks: the page opens on the default, `subset` says so, `subset_not_applied` warns."""
    missing = {"n": 50, "balance": "ghost", "where": [{"col": "ghost", "op": "in", "values": ["a"]}]}
    result = check_panel_set(store, _with_subset(missing), render=str(tmp_path / "m"), timeout=180)
    assert result.render["subset"]["requested"] == missing
    assert result.render["subset"]["applied"] is None and result.render["subset"]["n"] == result.render["subset"]["n_total"] > 0
    hit = [f for f in result.findings if f["code"] == "subset_not_applied"]
    assert [(f["level"], f["path"]) for f in hit] == [("warning", "/view/subset")]
    assert {f["code"] for f in result.findings} >= {"subset_not_in_dataset", "subset_sets_filter"}
    assert not result.count("error") and {p["state"] for p in result.panels} == {"ready"}
    assert result.as_dict()["render"]["subset"] == result.render["subset"]


def test_a_subset_the_page_applied_has_a_record_and_no_finding(store, tmp_path):
    result = check_panel_set(store, _with_subset({"n": 50}), render=str(tmp_path / "a"), timeout=180)
    assert result.render["subset"]["applied"]["n"] == 50 and result.render["subset"]["n"] == 50
    assert result.render["subset"]["n_total"] > 50
    assert "subset_not_applied" not in {f["code"] for f in result.findings}
    silent = check_panel_set(store, one_set("cell-plot-ready"), render=str(tmp_path / "s"), timeout=180)
    assert silent.render["subset"]["requested"] == "default" and "subset_not_applied" not in {f["code"] for f in silent.findings}


def test_a_layer_the_dataset_lacks_stops_before_the_browser_when_the_check_can_see_the_layers(store, tmp_path):
    """Review M4: with the layer list in hand, `nolayer` is the tier 2 error `field_missing`, so no render starts."""
    result = check_panel_set(store, one_set("cell-plot-ready", "cell-gene-nolayer", "gene-signature-S1"), render=str(tmp_path / "x"), timeout=180)
    # one error for each of the two statistics (Color and Size) that read the layer
    assert [f["code"] for f in result.findings if f["level"] == "error"] == ["field_missing"] * 2 and result.tiers == [0, 1, 2] and not result.panels
