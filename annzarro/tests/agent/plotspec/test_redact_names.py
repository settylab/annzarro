"""Without Values the answer repeats no cell name (read from the dataset, only to redact) and, when the names cannot be read, no free text."""
import json
import logging
import time

import pytest

from annzarro.agent.check import DatasetFacts, check_panel_set
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.agent.plotspec.redact import CELL_LABEL, free_text, redact, redactor
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

REAL = "cell_0042"


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("redactnames") / "plot.zarr")


@pytest.fixture
def spy(monkeypatch):
    calls = []
    real = DatasetFacts.names

    def names(self, entity):
        calls.append(entity)
        return real(self, entity)
    monkeypatch.setattr(DatasetFacts, "names", names)
    return calls


def _doc(**more):
    return cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), **more}})


def test_with_values_no_name_is_read_for_redaction_and_nothing_is_redacted(store, spy):
    doc = _doc(title=REAL)
    checked = check_panel_set(store, doc, values=True)
    plot_spec(store, doc, values=True)
    assert checked.redaction is None and spy == []


def test_without_values_the_cell_names_are_read_once_through_the_dataset_facts(store, spy):
    ref = store_module.store_set(store, _doc(title=REAL))               # a stored set: only that is redacted, by name (ruling J4b-r2)
    check_panel_set(store, ref, values=False)
    assert spy == ["cells"]


def test_without_values_a_name_read_from_the_dataset_stands_in_no_answer_and_adds_no_finding(store):
    doc = _doc()
    doc["view"]["subset"] = {"where": [{"col": "_index", "op": "in", "values": [REAL, f"x{REAL}y"]}]}
    ref = store_module.store_set(store, doc)
    answer = json.dumps(plot_spec(store, ref, values=False))
    assert REAL not in answer and CELL_LABEL in answer
    codes = {f["code"] for f in check_panel_set(store, ref, values=False).as_dict()["findings"]}
    assert not codes & {"free_text_withheld", "names_not_checked"}


def test_a_name_of_four_characters_is_redacted_inside_a_key_and_a_value_and_a_shorter_one_as_a_whole_string_only():
    out = redact({"k-abcd-k": "v abcd v", "xyz": 1, "k xyz k": "xyz"}, ["abcd", "xyz"])
    assert out == {f"k-{CELL_LABEL}-k": f"v {CELL_LABEL} v", CELL_LABEL: 1, "k xyz k": CELL_LABEL}


def test_a_mapping_gives_each_name_its_own_label():
    assert redact(["aa", "bb x"], {"aa": "<free text 1>", "bb x": "<free text 2>"}) == ["<free text 1>", "<free text 2>"]


def test_redaction_is_idempotent_and_never_alters_a_label():
    tree = {"<free text 1>": "free text", "k": [REAL, "a <cell name> b", "free text 1"]}
    for names in ([REAL, "free text", "text"], {REAL: CELL_LABEL, "free": "<free text 1>"}):
        once = redact(tree, names)
        assert redact(once, names) == once
    assert redact({"<cell name>": 1}, ["cell name", "<cell name>"]) == {"<cell name>": 1}


def test_a_name_with_a_space_run_is_found_in_the_cleaned_form_the_answer_writes():
    assert redact(["a big name"], ["a  big   name"]) == [CELL_LABEL]


def test_without_values_and_unreadable_names_free_text_is_withheld_with_one_note(store, monkeypatch):
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: None)
    doc = _doc(title="My Secret Title", unknownKey="hello world", color={"type": "obs", "key": "population"})
    doc["view"]["layout"]["panelConfigs"]["cell-plot-zq"] = {"id": "cell-plot-zq", **cm.umap()}
    doc["view"]["layout"]["hierarchy"].append({"type": "tile", "id": "cell-plot-zq"})
    ref = store_module.store_set(store, doc)
    for answer in (plot_spec(store, ref, values=False), check_panel_set(store, ref, values=False).as_dict()):
        text = json.dumps(answer)
        assert "cell-plot" in text
        for secret in ("My Secret Title", "unknownKey", "hello world", "zq"):
            assert secret not in text, secret
        assert "population" in text or "findings" in answer and "spec" not in answer
        notes = [f for f in answer["findings"] if f["code"] == "free_text_withheld"]
        assert len(notes) == 1 and "free text" in notes[0]["message"] and notes[0]["level"] == "note"


def test_free_text_allows_vocabulary_structure_names_and_generated_ids_only(store):
    facts = DatasetFacts.read(str(store))
    doc = _doc(title="Mine", color={"type": "obs", "key": "population"})
    held = free_text(doc, facts)
    assert "Mine" in held and held["Mine"].startswith("<free text ")
    for allowed in ("population", "cell-plot-1", "x", "obs", "#fff", "5"):
        assert allowed not in held, allowed
    assert "cell-plot-zq" in free_text(_doc() | {"x2": "cell-plot-zq"}, facts)


def test_a_long_free_text_is_withheld_whole_before_it_is_cut():
    """Round 9 (replaces test_a_cut_copy_of_a_long_free_text_is_withheld_too, which tested the guessed cut forms of the output pass): the input side
    writes the free text as its label before the value is cleaned and cut, so no cut copy of it exists."""
    from annzarro.agent.describe import label
    long = "A very long title that the answer would cut somewhere " * 3
    held = free_text({"title": long}, None)
    shown = redactor(held).deep
    assert shown(long) == "<free text 1>" and label(shown(long), 40) == "<free text 1>" and "very long title" not in str(shown([long, {"k": long}]))


def test_a_set_of_3000_names_redacts_a_50_kb_answer_quickly():
    names = [f"AAACCTG{i:06d}-1" for i in range(3000)]
    answer = {"nodes": {f"n{i}": {"label": f"cell {names[i % 3000]} in group {i}", "other": "plain text " * 5} for i in range(450)}}
    assert len(json.dumps(answer)) > 50_000
    start = time.monotonic()
    out = redact(answer, names)
    assert time.monotonic() - start < 5
    assert not any(n in json.dumps(out) for n in names)


def test_the_fallback_keeps_the_gene_names_the_store_lists_as_structure_and_withholds_the_rest(store, monkeypatch):
    """Q15: gene names stay structure. With the cell names unreadable, a gene the store lists is not free text; an unlisted word is."""
    real = DatasetFacts.names
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: None if entity == "cells" else real(self, entity))
    def texts(word):
        doc = cm.panel_set("p", {"gene-plot-a": {"id": "gene-plot-a", "title": [word], "x": {"type": "varm", "key": "PCs", "column": "0"},
                                                 "y": {"type": "varm", "key": "PCs", "column": "1"}}})      # a wrong-typed title is echoed as its value
        ref = store_module.store_set(store, doc)
        return json.dumps(plot_spec(store, ref, values=False, numbers=False)) + json.dumps(check_panel_set(store, ref, values=False).as_dict())
    assert "gene_05" in texts("gene_05")
    assert "unlisted_gene_ZQ" not in texts("unlisted_gene_ZQ")


def test_free_texts_joined_and_cut_at_the_value_limit_leave_no_prefix_in_the_fallback(store, monkeypatch):
    """Six 27-character free texts in one condition are joined and cut at 100 characters: the cut text stands as a prefix of the fifth (review minor)."""
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: None)
    texts = [f"PATIENTX3_secretno_{i:03d}_zzzz" for i in range(6)]
    assert {len(t) for t in texts} == {27}
    doc = _doc()
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": texts}]}
    ref = store_module.store_set(store, doc)
    for text in (json.dumps(plot_spec(store, ref, values=False, numbers=False)), json.dumps(check_panel_set(store, ref, values=False).as_dict())):
        assert "PATIENTX3" not in text and "secretno" not in text
