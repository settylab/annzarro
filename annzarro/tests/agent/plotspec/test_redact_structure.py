"""Redaction never rewrites the answer's own structure (ruling J4b-r2 (c)): a cell named like a word of the answer is shown as that word, and
the answer keeps its keys, its levels, its error count and the reading the proposal gate makes of it. Synthetic data only."""
import json
import logging

import pytest

from annzarro.agent import check as check_module
from annzarro.agent import facts
from annzarro.agent.check import check_panel_set
from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec import redact as redact_module
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.agent.plotspec.redact import document_strings, is_protected
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec.test_spec_reads_every_key import MIN_DOCUMENTS, corpus

WORDS = ["findings", "error", "ok", "level", "code", "status", "numbers", "nodes", "message", "value", "warning", "counts", "truncated"]    # chosen


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("redactstructure") / "plot.zarr")


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


def _named(monkeypatch, *words):
    original = check_module.DatasetFacts.names
    monkeypatch.setattr(check_module.DatasetFacts, "names",
                        lambda self, axis: (set(original(self, axis) or ()) | set(words)) if axis == "cells" else original(self, axis))


def _bad_set(title):
    """A set with an error (a colour column the dataset lacks) whose panel title is ``title``."""
    return cm.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", "title": title, **cm.umap(color={"type": "obs", "key": "no_such_column"})}})


def _keys(tree):
    out, stack = set(), [tree]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            out.update(k for k in item if isinstance(k, str))
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return out


@pytest.mark.parametrize("word", WORDS)
def test_a_cell_named_like_a_word_of_the_answer_keeps_the_answers_structure(store, monkeypatch, word):
    """Names mode, a stored set that holds the word as its title: the keys, ``ok``, ``counts``, the error count and the proposal gate's reading stay."""
    _named(monkeypatch, word)
    document = _bad_set(word)
    reference = check_panel_set(store, document, values=True).as_dict()
    ref = store_module.store_set(store, document)
    checked = check_panel_set(store, ref, values=False).as_dict()
    assert set(checked) == set(reference)
    assert checked["ok"] is False and checked["counts"] == reference["counts"] and checked["counts"]["error"] >= 1
    assert sum(1 for f in checked["findings"] if f["level"] == "error") == reference["counts"]["error"]
    assert {f["code"] for f in checked["findings"]} == {f["code"] for f in reference["findings"]}
    answer = plot_spec(store, ref, numbers=False, values=False)
    full = plot_spec(store, document, numbers=False, values=True)
    assert set(answer) == set(full) and answer_module._error_count(answer) == answer_module._error_count(full) >= 1
    assert set(answer["nodes"]) == set(full["nodes"]) and set(answer["rules"]) == set(full["rules"])


@pytest.mark.parametrize("word", WORDS)
def test_free_text_mode_keeps_the_answers_structure_for_a_title_that_is_one_of_its_words(store, monkeypatch, word):
    monkeypatch.setattr(check_module.DatasetFacts, "names", lambda self, axis: None)
    document = _bad_set(word)
    ref = store_module.store_set(store, document)
    answer = plot_spec(store, ref, numbers=False, values=False)
    full = plot_spec(store, document, numbers=False, values=True)
    assert set(answer) == set(full) and answer_module._error_count(answer) >= 1
    assert {f["level"] for f in answer["findings"]} <= {"error", "warning", "note"}


def test_the_proposal_gate_reads_the_errors_of_a_redacted_answer(store, monkeypatch):
    """proposal_tools reads ``as_dict()["findings"]`` and each ``level``: a cell named ``error`` must not hide an error from it."""
    _named(monkeypatch, "error")
    ref = store_module.store_set(store, _bad_set("error"))
    findings = check_panel_set(store, ref, values=False).as_dict()["findings"]
    assert [f for f in findings if f["level"] == "error"]


def test_is_protected_covers_the_vocabulary_the_levels_the_codes_and_a_rule_id():
    for word in ("findings", "level", "error", "warning", "note", "ok", "subset_not_in_dataset", "findings_truncated", f"table.filter@{facts.rule('table.filter')['version']}", "cell-plot", "umap"):
        assert is_protected(word) or word == "umap", word
    assert not is_protected("cell_0042") and not is_protected("SAMPLE03_PATIENT12")


def _documents():
    return [(c["name"], c["document"]) for c in cm.CASES] + corpus()


#: the fields whose VALUE is a word the code writes (``aspect`` carries ``:<label>`` after it; a ``why`` of several words is a sentence of the code, not a status; the keys of a node's ``source`` are checked as keys, its set text ``source`` is the user's): a value that is not protected is a word the code forgot
VALUE_FIELDS = ("level", "code", "status", "why", "aspect", "slot", "axis", "kind")


def _derived(text, held):
    """Whether ``text`` is the document's own string, or an id built from one (a panel or element id: ``<panel id>#<aspect>``). A key that merely CONTAINS
    a short string every document holds (``tile_count`` holds ``tile``) is not derived: it is a new word of the answer."""
    return text in held or ("#" in text and any(h in text for h in held))


def test_the_protected_words_cover_every_word_the_answers_write(store):
    """The guard that keeps ``ANSWER_WORDS`` from rotting: answers without Values (the only ones that are redacted) are built over the plot-spec
    cases and the docs' corpus; every dict key and every ``level``, ``code``, ``status`` and ``why`` value that is not a string of the document
    (an id derived from it holds one) must be a protected word."""
    documents = _documents()
    assert len(documents) >= MIN_DOCUMENTS
    unknown = {}
    for name, document in documents:
        held = [s for s in document_strings(document) if len(s) >= 3]
        for answer in (plot_spec(store, document, numbers=False, values=False), plot_spec(store, document, numbers=True, values=False),
                       check_panel_set(store, document, values=False).as_dict()):
            stack = [(answer, False)]
            while stack:
                item, shape = stack.pop()
                if isinstance(item, dict):
                    for k, v in item.items():
                        if isinstance(k, str) and not is_protected(k) and not _derived(k, held):
                            unknown.setdefault(k, name)
                        if k in VALUE_FIELDS and isinstance(v, str) and not (k == "why" and " " in v) and not is_protected(v.split(":")[0]) and not _derived(v, held):
                            unknown.setdefault(v, name)
                        stack.append((v, False))
                elif isinstance(item, list):
                    stack.extend((v, False) for v in item)
    if unknown:
        pytest.fail("words of the answers that are not protected: " + " ".join(sorted(unknown)))


def test_every_code_the_code_writes_is_protected():
    """Finds the codes by their source (``finding("level", "code"`` and ``"code": "..."``), so a code no document of the corpus reaches is covered too."""
    import re
    from pathlib import Path
    root = Path(check_module.__file__).parent
    codes = set()
    for path in list(root.rglob("*.py")) + list((root.parent / "server" / "agent").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        codes.update(re.findall(r"finding\(\s*\"(?:error|warning|note)\",\s*f?\"([a-z][a-z_]*)\"", text))
        codes.update(re.findall(r"\"code\":\s*\"([a-z][a-z_]*)\"", text))
    assert len(codes) > 40, "the scan found too few codes: the pattern no longer matches how the code writes one"
    assert sorted(c for c in codes if not is_protected(c)) == []
