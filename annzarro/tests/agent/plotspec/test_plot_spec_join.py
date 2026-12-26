"""The join of the tool (``answer.plot_spec``) and the numbers (``evaluate.evaluate``): what is handed over, in which order and measured how.

Each test names the one mutation of ``answer.py`` it must catch. They run the real evaluator unless they read what is handed to it.
"""
import copy
import json
import logging
import types

import pytest

from annzarro.agent import check as check_module
from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec import evaluate as evaluate_module
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, NUMBERS_BUDGET_S, plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

CASES = {c["name"]: c for c in case_module.CASES}


@pytest.fixture(autouse=True)
def _quiet_readers():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("plot_spec_join") / "plot.zarr")


@pytest.fixture
def seam(monkeypatch):
    """A stand-in for the evaluator that keeps what it is given and answers the specification with an ``ok`` header."""
    calls = []

    def evaluate(spec, document, open_reader, **kwargs):
        calls.append(types.SimpleNamespace(spec=copy.deepcopy(spec), document=document, open_reader=open_reader, kwargs=kwargs))
        return {**spec, "numbers": {"status": "ok", "seconds": 0.0}}
    monkeypatch.setattr(answer_module, "_evaluator", lambda: types.SimpleNamespace(evaluate=evaluate))
    return calls


def build_ids(document):
    from annzarro.agent.plotspec.build import build
    return build(document)["nodes"]


def numbers_of(answer):
    return {n: node.get("numbers") for n, node in answer["nodes"].items()}


# ------------------------------------------------------------------------------------------------ J1: raw first, cleaned after

def odd_panel_set(panel_id, column="measure"):
    return case_module.case("odd", {panel_id: {"id": panel_id, **case_module.umap(color={"type": "obs", "key": column})}}, [])["document"]


ODD_COLUMNS = ["meas\x07ure", "mea\nsure\u202e"]       # a file name cannot hold more than 255 characters: the cut at 400 is held in test_plot_spec.py


@pytest.fixture(scope="module", params=ODD_COLUMNS, ids=["bell", "newline_and_override"])
def odd_store(request, tmp_path_factory):
    """The store with its numeric column ``measure`` (0 to 100) under a name that cleaning changes."""
    data = copy.copy(store_module.make_data(store_module.SEED))
    data.obs = data.obs.rename(columns={"measure": request.param})
    path = str(tmp_path_factory.mktemp("odd_columns") / "odd.zarr")
    store_module._write_store(path, "csc", data)
    return path, request.param


def test_a_column_whose_name_needs_cleaning_is_still_read_and_its_numbers_are_the_columns(odd_store):
    """Mutation: the evaluator run on the cleaned answer (the cleaned name is read: no such column, or another, and the colour domain is not 0 to 100)."""
    path, name = odd_store
    answer = plot_spec(path, odd_panel_set("cell-plot-a", name))
    assert answer["numbers"]["status"] in ("ok", "partial")
    domain = answer["nodes"]["cell-plot-a#colorScale"]["numbers"]["color.domain@2"]
    assert (domain["lo"]["value"], domain["hi"]["value"]) == (0.0, 100.0), domain
    assert all(answer_module.label(n, 400) == n for n in answer["nodes"]) and name not in json.dumps(answer, ensure_ascii=False)


def test_the_evaluator_is_given_the_raw_specification_and_the_answer_is_cleaned_after(store, seam, monkeypatch):
    """Mutation: `_clean` before the call (the ids the evaluator sees are the cleaned ones), or the result not cleaned (numbers' text left raw)."""
    plot_spec(store, odd_panel_set("cell-plot-a\x07b"))
    assert any("\x07" in n for n in seam[0].spec["nodes"]), list(seam[0].spec["nodes"])
    assert "cell-plot-a\x07b" in seam[0].document["view"]["layout"]["panelConfigs"]

    def dirty(spec, document, open_reader, **kwargs):
        return {**spec, "numbers": {"status": "ok", "note": "a\x1bb"}}
    monkeypatch.setattr(answer_module, "_evaluator", lambda: types.SimpleNamespace(evaluate=dirty))
    answer = plot_spec(store, odd_panel_set("cell-plot-a"))
    assert "\x1b" not in json.dumps(answer, ensure_ascii=False) and "\x1b" not in json.dumps(answer)
    assert answer["numbers"]["note"] == answer_module.label("a\x1bb", 400)


# ------------------------------------------------------------------------------------------------ J2 and J4: the call, both gates

def test_the_full_call_is_made_once_with_every_argument(store, seam, monkeypatch):
    """Mutation: an argument of the call left out or wrong: holder, budget, size, site, the flags, `panel`, the document, the reader."""
    site = {"subset_threshold": 10, "subset_size": 5, "subset_seed": 4, "large_plot_points": 77}
    monkeypatch.setattr(check_module, "site_defaults", lambda: site)
    document = CASES["linked_panels"]["document"]
    plot_spec(store, document, numbers=True, values=True, holder="grant-7")
    assert len(seam) == 1
    call = seam[0]
    kw = call.kwargs
    assert call.spec["nodes"] and set(call.spec["nodes"]) <= set(build_ids(document))
    assert (kw["values_setting"], kw["grant_tick"], kw["numbers"], kw["panel"], kw["holder"], kw["budget_s"]) == (True, True, True, None, "grant-7", NUMBERS_BUDGET_S)
    assert kw["site"] == site
    assert 0 < kw["max_bytes"] <= MAX_ANSWER_BYTES
    assert call.document["view"]["layout"]["panelConfigs"].keys() == document["view"]["layout"]["panelConfigs"].keys()
    reader, path = call.open_reader()
    assert path == store and hasattr(reader, "get_cell_gene_names")


def test_the_holder_of_the_command_line_is_shell(store, seam):
    """Mutation: no holder passed (every caller shares ``""``), or the tool's default not `shell`."""
    plot_spec(store, CASES["linked_panels"]["document"])
    assert seam[0].kwargs["holder"] == "shell"


def test_no_reader_is_opened_without_values_and_the_evaluator_is_asked_with_both_gates_shut(store, seam, monkeypatch):
    """Mutation: the answer's gate removed (the evaluator is then given the tick and may read), `values` passed as the tick alone, or the
    evaluator asked with `numbers` false where the grant has none (the answer then says `off`, not why). Without Values the evaluator is called
    once, with both flags false, so that every declared output says `not_allowed` (round 4, Minor 3); it returns before any reader."""
    import annzarro.core as core
    opened = []
    monkeypatch.setattr(core, "get_reader", lambda path: opened.append(path))
    from annzarro.agent.check import DatasetFacts     # the one read without Values is the cell names, for redaction (redact.py): kept apart, no other reader
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: set())
    plot_spec(store, CASES["linked_panels"]["document"], values=False)
    assert len(seam) == 1 and (seam[0].kwargs["values_setting"], seam[0].kwargs["grant_tick"], seam[0].kwargs["numbers"]) == (False, False, True)
    plot_spec(store, CASES["linked_panels"]["document"], numbers=False)
    assert len(seam) == 1 and opened == []


def test_the_evaluators_own_gate_stands_when_the_answers_is_passed(store, monkeypatch):
    """Mutation: the evaluator called with `values_setting` or `grant_tick` True where the grant has no Values (the second gate is lane 10's)."""
    real, seen = evaluate_module.evaluate, []

    def watching(spec, document, open_reader, **kwargs):
        seen.append((kwargs["values_setting"], kwargs["grant_tick"]))
        return real(spec, document, open_reader, **kwargs)
    monkeypatch.setattr(evaluate_module, "evaluate", watching)
    answer = plot_spec(store, CASES["linked_panels"]["document"], values=True)
    assert seen == [(True, True)] and answer["numbers"]["status"] in ("ok", "partial")
    assert plot_spec(store, CASES["linked_panels"]["document"], values=False)["numbers"]["status"] == "not_allowed" and seen[1:] == [(False, False)]


# ------------------------------------------------------------------------------------------------ J3: a panel is narrowed once

def test_a_panel_asked_for_has_the_numbers_it_has_in_the_whole(store, seam):
    """Mutation: `panel` passed to the evaluator after the narrowing (the subset's edges are gone, so the draw is of every cell)."""
    plot_spec(store, CASES["embedding_gene"]["document"], panel="cell-plot-a")
    assert seam[0].kwargs["panel"] is None


def test_a_panel_over_a_subset_is_computed_on_the_subset(store):
    """Mutation: as above, with the real evaluator: a draw order of 9,000 cells where the subset has 3,000."""
    document = CASES["embedding_gene"]["document"]
    whole, part = plot_spec(store, document), plot_spec(store, document, panel="cell-plot-a")
    assert whole["numbers"]["status"] == "ok" and part["numbers"]["status"] == "ok"
    assert part["nodes"]["cell-plot-a#draw"]["numbers"]["draw.order@1"]["order"]["value"]["n"] == 3000
    assert part["nodes"]["cell-plot-a#mask"]["numbers"]["points.drop@2"]["drawn"]["value"] == 3000
    assert {n: numbers_of(whole)[n] for n in part["nodes"]} == numbers_of(part)
    assert part["numbers"]["subset_key"] == whole["numbers"]["subset_key"]


# ------------------------------------------------------------------------------------------------ J5: one size

SAMPLES = [{}, {"a": "é"}, {"a": [1, 2.5, None, True], "b": {"c": "x" * 10}}, {"k": "日本語 "}]


@pytest.mark.parametrize("sample", SAMPLES)
def test_the_two_sides_measure_one_size(sample):
    """Mutation: either side's separators or escaping changed: lane 10's fit and this module's would disagree by a few bytes of each element."""
    assert answer_module._size(sample) == evaluate_module._size(sample)
    assert answer_module._size(sample) == len(json.dumps(sample, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def test_an_answer_that_fits_by_the_shared_measure_is_not_cut(store, monkeypatch):
    """Mutation: this module measured with the default separators (larger): an answer lane 10 fits gets cut to the graph."""
    document = CASES["linked_panels"]["document"]
    whole = plot_spec(store, document)
    assert whole["numbers"]["status"] == "ok" and whole["truncated"] is False
    size = answer_module._size(whole)
    assert len(json.dumps(whole, ensure_ascii=False).encode("utf-8")) > size + 64, "the default separators would not fit"
    monkeypatch.setattr(answer_module, "MAX_ANSWER_BYTES", size + 64)       # chosen: the keys `set` and `findings` the evaluator does not measure
    again = plot_spec(store, document)
    assert again["truncated"] is False and again["nodes"] == whole["nodes"] and again["numbers"]["status"] == "ok"


def test_the_evaluator_is_given_what_the_rest_of_the_answer_leaves(store, seam):
    """Mutation: `max_bytes` the whole limit though the check's findings and `set` are in the answer too."""
    plot_spec(store, CASES["linked_panels"]["document"])
    assert seam[0].kwargs["max_bytes"] < MAX_ANSWER_BYTES


def test_a_cut_answer_says_its_numbers_are_partial_for_size(store, monkeypatch):
    """Mutation: `numbers.status` left `ok` after the cut, with the real evaluator's header."""
    document = CASES["linked_panels"]["document"]
    whole = plot_spec(store, document)
    monkeypatch.setattr(answer_module, "MAX_ANSWER_BYTES", answer_module._size(whole) // 3)
    cut = plot_spec(store, document)
    assert cut["truncated"] is True and cut["nodes"] == {}
    assert cut["numbers"]["status"] == "partial" and cut["numbers"]["why"] == "size"
    assert answer_module._size(cut) <= answer_module.MAX_ANSWER_BYTES


# ------------------------------------------------------------------------------------------------ J6: the site's lines

def test_the_site_lines_are_handed_to_the_evaluator(store, seam, monkeypatch):
    """Mutation: no `site` passed (the built-in lines decide the subset whatever the server says)."""
    site = {"subset_threshold": 100, "subset_size": 50, "subset_seed": 9, "large_plot_points": 1000}
    monkeypatch.setattr(check_module, "site_defaults", lambda: site)
    plot_spec(store, CASES["histogram_numeric"]["document"])
    assert seam[0].kwargs["site"] == site


def test_the_seed_of_the_site_decides_the_default_subset(store, monkeypatch):
    """Mutation: as above, seen in the numbers: two seeds give two subsets, and neither is the built-in one."""
    document = CASES["histogram_numeric"]["document"]
    keys = {}
    for seed in (3, 4):
        monkeypatch.setattr(check_module, "site_defaults", lambda seed=seed: {"subset_threshold": 100, "subset_size": 50, "subset_seed": seed,
                                                                             "large_plot_points": 1_000_000})
        answer = plot_spec(store, document)
        keys[seed] = answer["numbers"]["subset_key"]
    monkeypatch.undo()
    built_in = plot_spec(store, document)["numbers"]["subset_key"]
    assert len({keys[3], keys[4], built_in}) == 3, (keys, built_in)
