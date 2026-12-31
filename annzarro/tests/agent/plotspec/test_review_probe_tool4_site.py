"""Review probes, tool round 4: the site's lines (B2, J6). Each test asserts the correct behaviour and fails on a defect."""
import json
import logging

import pytest

from annzarro.agent.plotspec.answer import plot_spec, site_lines
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("probe4") / "plot.zarr")


def _doc_without_subset():
    doc = case_module.CASES[[c["name"] for c in case_module.CASES].index("embedding_gene")]["document"]
    doc = json.loads(json.dumps(doc))
    doc["view"].pop("subset", None)
    return doc


def test_probe_the_findings_name_the_default_subset_the_answer_opens_on(store):
    """Defect: answer.py calls ``check_panel_set`` without the site; check.py's subset notes read the packaged ``site_defaults()``. On a site
    with threshold 100 / size 50 the answer's ``view.subset`` is a 50-cell default, yet no ``default_subset`` finding says so."""
    answer = plot_spec(store, _doc_without_subset(), numbers=False, site={"subset_threshold": 100, "subset_size": 50, "subset_seed": 7})
    assert (answer["view"]["subset"]["n"], answer["view"]["subset"]["default"]) == (50, True), "precondition"
    codes = [f.get("code") for f in answer["findings"]]
    assert "default_subset" in codes, codes


def test_probe_the_findings_warn_of_large_plot_mode_at_the_sites_line(store):
    """Defect: as above for ``large_plot_mode``. With the site's line at 100 points the page draws the 9,000-cell Cell Plot in large-plot mode
    (no table filter, no extra hover columns) and the evaluator refuses its numbers for that reason, but the findings warn of nothing."""
    answer = plot_spec(store, _doc_without_subset(), site={"large_plot_points": 100})
    color = answer["nodes"]["cell-plot-a#color"]["numbers"]
    assert list(color.values())[0]["floor"].get("reason") == "large_plot_mode", "precondition: the evaluator applies the site's line"
    codes = [f.get("code") for f in answer["findings"]]
    assert "large_plot_mode" in codes, codes


def test_probe_a_default_subset_larger_than_the_dataset_is_the_dataset(store):
    """Defect: build.py:166 writes ``n = site["subset_size"]`` where core.subset.auto_spec writes ``min(size, n_obs)``. Threshold 100, size
    20,000 on the 9,000-cell store: the page opens every one of 9,000 cells; ``view.subset.n`` says 20,000."""
    answer = plot_spec(store, _doc_without_subset(), site={"subset_threshold": 100, "subset_size": 20_000, "subset_seed": 0})
    subset = answer["view"]["subset"]
    assert subset["n"] in (None, store_module.N_OBS), subset
    taken = subset["numbers"]["subset.rank@1"]["taken"]["value"]
    assert taken == store_module.N_OBS


def test_probe_site_lines_take_a_float_size_and_seed_as_the_server_does():
    """core.subset.defaults takes ``int(value)``; site_lines keeps a float (50.5 cells, seed 7.5). The schema says integer, so a validated
    server never starts with one; the command reads with ``exit_on_invalid=False`` and so can."""
    got = site_lines({"ui_subset_size": 50.5, "ui_subset_seed": 7.5})
    assert (got["subset_size"], got["subset_seed"]) == (50, 7), got


def test_probe_spec_takes_config_after_the_subcommand(store, tmp_path, capsys):
    """SPEC_HELP says the lines are those of ``--config``; ``panel-sets spec`` has no ``--config`` of its own (no ``parents=[overrides]``,
    unlike ``migrate``), so ``annzarro panel-sets spec DATASET SET --config site.yaml`` is a usage error; only the global form works."""
    from annzarro.cli import main
    config = tmp_path / "site.yaml"
    config.write_text("ui:\n  defaults:\n    subset_threshold: 100\n    subset_size: 50\n    subset_seed: 7\n")
    document = tmp_path / "set.json"
    document.write_text(json.dumps(_doc_without_subset()))
    try:
        rc = main(["panel-sets", "spec", store, str(document), "--no-numbers", "--config", str(config)])
    except SystemExit as e:
        rc = e.code
    out = capsys.readouterr().out
    assert rc == 0, rc
    assert (json.loads(out)["view"]["subset"]["n"]) == 50
