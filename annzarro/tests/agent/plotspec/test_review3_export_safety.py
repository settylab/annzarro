"""Review probes (round 3, safety family) of the export: the builder's stored score pair, the docstring and pruning shapes near the round-3
fixes, hostile text through the new keys, and the tenth stopped node of the cases. Each test asserts the right behaviour: a failure is a
finding. Local only."""
import copy
import hashlib
import json
import os
import re
import subprocess
import sys

import numpy as np
import pytest

from annzarro.agent.plotspec import adapters, export
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run
from annzarro.tests.agent.plotspec.test_export_script_safety import MARK, PAY, leaks

DS = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
RULE = lambda *a: (lambda f: f)  # noqa: E731


def doc(name):
    return copy.deepcopy(next(c for c in case_module.CASES if c["name"] == name)["document"])


def cfgs(document):
    return document["view"]["layout"]["panelConfigs"]


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("rv3_safety_store") / "plot.zarr"))


def one_signature(**stored):
    """A panel set of one signature with ``stored`` as its own options (no ``input``/``method`` unless given)."""
    config = {"id": "gene-signature-a", "title": "a", "genes": list(case_module.UP), "down": [], "version": 1, **stored}
    return case_module.panel_set("rv3", {"gene-signature-a": config})


def score_of(stored, tmp_path, store_path):
    spec = build(one_signature(**stored), dataset=DS)
    folder = tmp_path / ("run_%d" % len(list(tmp_path.iterdir())))
    folder.mkdir()
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), folder, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-1500:]
    return numbers["gene-signature-a#score"], done.stderr


# --- A: the builder's stored pair against legacyPair (options-model.js:319-327) -----------------------------------------------------------


@needs_run
def test_an_older_links_layers_give_the_layer_the_page_scores(tmp_path, store_path):
    """legacyPair: no ``input`` (or an empty one) is the first text of ``layers``."""
    by_layers, _ = score_of({"layers": ["", "counts"], "method": "mean"}, tmp_path, store_path)
    by_input, _ = score_of({"input": "counts", "method": "mean"}, tmp_path, store_path)
    on_x, _ = score_of({"input": "X", "method": "mean"}, tmp_path, store_path)
    assert by_input is not None and by_layers == by_input and by_layers != on_x


@needs_run
@pytest.mark.parametrize("stored", [5, True, ["counts"]], ids=["number", "bool", "list"])
def test_a_layer_that_is_not_text_is_X_as_the_page_reads_it(stored, tmp_path, store_path):
    """legacyPair: an ``input`` that is not text is no layer; with no ``layers`` the page scores X (defaultLayer)."""
    got, err = score_of({"input": stored, "method": "mean"}, tmp_path, store_path)
    on_x, _ = score_of({"input": "X", "method": "mean"}, tmp_path, store_path)
    assert got == on_x, err[-600:]


def test_an_older_gene_tables_layer_is_the_one_the_page_reads():
    """The gene table holds its options under ``scoreOptions`` (gene-table.js:482 ``writableOptions(config.scoreOptions)``)."""
    table = {"id": "gene-table-a", "columns": [], "filteredGenes": ["G1"], "scoreOptions": {"input": "", "layers": ["counts"], "method": "mean"}}
    spec = build(case_module.panel_set("rv3", {"gene-table-a": table}), dataset=DS)
    assert spec["nodes"]["gene-table-a#score"]["steps"][0]["input"] == "counts"


@needs_run
def test_an_offered_list_that_names_the_method_computes_and_one_that_does_not_stops(tmp_path, store_path):
    plain, _ = score_of({"input": "X", "method": "mean"}, tmp_path, store_path)
    agreeing, _ = score_of({"input": "X", "method": "mean", "offered": ["sum", "mean"]}, tmp_path, store_path)   # menu order: mean first
    other, err = score_of({"input": "X", "method": "mean", "offered": ["sum"]}, tmp_path, store_path)
    assert plain is not None and agreeing == plain
    assert other is None and '"gene-signature-a#score" (OfferedNamesAnotherMethod)' in err


# --- B: hostile text through settings.offered and the stored layers; determinism -----------------------------------------------------------


def hostile_offered_documents():
    score = doc("signature_score")
    cfgs(score)["gene-signature-a"]["offered"] = [PAY, "sum", {"k": PAY}]
    cfgs(score)["gene-signature-b"].update(input="", layers=[PAY])
    cfgs(score)["gene-signature-c"]["offered"] = [PAY]
    return {"score": score}


def test_hostile_offered_and_layers_stay_inside_the_literals():
    spec = build(hostile_offered_documents()["score"], dataset=DS)
    assert MARK in json.dumps(spec["nodes"]["gene-signature-a#score"]["settings"]["offered"])
    assert MARK in spec["nodes"]["gene-signature-b#score"]["steps"][0]["input"]
    text = adapters.full_script(spec, limit=10 ** 8)
    compile(text, "score", "exec")
    assert leaks(text, spec) == []
    assert [(n, hex(ord(ch))) for n, line in enumerate(text.split("\n"), 1) for ch in line if not (" " <= ch <= "~")] == []


@needs_run
def test_a_hostile_offered_script_runs_and_every_stderr_and_numbers_text_is_ascii(tmp_path, store_path):
    spec = build(hostile_offered_documents()["score"], dataset=DS)
    done, numbers, cwd = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-2000:]
    assert sorted(p.name for p in cwd.iterdir()) == []
    for line in done.stderr.splitlines():
        assert all(" " <= ch <= "~" for ch in line), line
        if line.startswith("not computed: "):
            assert re.fullmatch(r"[A-Za-z][A-Za-z -]*", line[line.rindex(" (") + 2:-1]), line
    assert '"gene-signature-a#score" (OfferedNamesAnotherMethod)' in done.stderr
    assert numbers["gene-signature-c#score"] is not None                  # no known id in the list: the stored method, as legacyPair
    raw = (tmp_path / "o" / "numbers.json").read_bytes()
    assert all(32 <= b < 127 or b == 10 for b in raw)


DIGESTS = r'''
import hashlib, json, sys
from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec.test_export import reorder
from annzarro.tests.agent.plotspec.test_review3_export_safety import DS, hostile_offered_documents
from annzarro.tests.agent.plotspec import cases as C
out = {}
docs = dict(hostile_offered_documents(), **{c["name"]: c["document"] for c in C.CASES})
for name, document in sorted(docs.items()):
    if sys.argv[1] == "reversed":
        document = reorder(document)
    out[name] = hashlib.sha256(adapters.full_script(build(document, dataset=DS), limit=10 ** 8).encode("utf-8")).hexdigest()
print(json.dumps(out, sort_keys=True))
'''


def test_the_bytes_are_the_same_under_three_hash_seeds_and_reversed_document_keys():
    seen = []
    for seed, order in (("0", "as_built"), ("1", "as_built"), ("random", "as_built"), ("12345", "reversed"), ("7", "reversed")):
        done = subprocess.run([sys.executable, "-c", DIGESTS, order], env=dict(os.environ, PYTHONHASHSEED=seed), capture_output=True, text=True,
                              timeout=900)
        assert done.returncode == 0, done.stderr[-2000:]
        seen.append(json.loads(done.stdout))
    assert len(seen[0]) == 14 and all(s == seen[0] for s in seen), seen


def test_every_case_script_but_the_one_over_the_limit_is_within_the_size_budget():
    sizes = {c["name"]: len(adapters.full_script(build(c["document"], dataset=DS), limit=10 ** 8).encode("utf-8")) for c in case_module.CASES}
    assert {n for n, s in sizes.items() if s > export.MAX_SCRIPT_BYTES} == {"bar_split"}, sizes


# --- B: the docstring readers and the pruning, next to the round-3 fixes -------------------------------------------------------------------


@pytest.mark.parametrize("body", [
    'import importlib\n\n\ndef used(value, step, inputs):\n    """annzarro"""\n    return getattr(importlib.import_module("inspect"), "getdoc")(used)\n',
    'def used(value, step, inputs):\n    """annzarro"""\n    return used.__getattribute__("__d" + "oc__")\n',
    'def used(value, step, inputs):\n    """annzarro"""\n    return used.__code__.co_consts[0]\n',
    'import operator\n\n\ndef used(value, step, inputs):\n    """annzarro"""\n    return operator.attrgetter("__d" + "oc__")(used)\n',
], ids=["importlib", "getattribute", "co_consts", "attrgetter"])
def test_a_docstring_read_another_way_is_not_altered_silently(body):
    with pytest.raises(ValueError):
        export._without_product_word(body)


def original_and_script(body):
    space = {"rule": RULE}
    exec(compile(body, "m", "exec"), space)
    pruned = export._pruned(body, {"used"})
    wrapped = export._wrapped(1, pruned, export._top_level_functions(pruned))
    script = {"rule": RULE}
    exec(compile(wrapped, "w", "exec"), script)
    return space["used"](10, None, []), script["_MODULE_1"]["used"](10, None, [])


@pytest.mark.parametrize("body", [
    "CONFIG = {'scale': 1}\n\n\nclass _R:\n    CONFIG['scale'] = 2\n\n\ndef used(value, step, inputs):\n    return value * CONFIG['scale']\n",
    "CONFIG = {'scale': 1}\n\n\ndef _unused(x=CONFIG.update(scale=2)):\n    return x\n\n\ndef used(value, step, inputs):\n    return value * CONFIG['scale']\n",
    "REG = []\n\n\nclass Base:\n    def __init_subclass__(cls):\n        REG.append(cls)\n\n\nclass Two(Base):\n    k = 2\n\n\n"
    "def used(value, step, inputs):\n    return value * (REG[0].k if REG else 1)\n",
], ids=["class-body", "default-argument", "subclass-hook"])
def test_pruning_keeps_a_definition_whose_making_changes_another_name(body):
    original, script = original_and_script(body)
    assert script == original


@pytest.mark.parametrize("body, want", [
    ("CONFIG = {'scale': 1}\nCONFIG['scale'] += 1\n\n\ndef used(value, step, inputs):\n    return value * CONFIG['scale']\n", 20),
    ("CONFIG = {'scale': [1]}\nV = CONFIG['scale']\nV += [2]\n\n\ndef used(value, step, inputs):\n    return value * len(CONFIG['scale'])\n", 20),
    ("CONFIG = {'scale': 2, 'x': 1}\ndel CONFIG['x']\n\n\ndef used(value, step, inputs):\n    return value * len(CONFIG)\n", 10),
    ("CONFIG = {'scale': 1}\nA, B = CONFIG, 0\nA['scale'] = 2\n\n\ndef used(value, step, inputs):\n    return value * CONFIG['scale']\n", 20),
    ("CONFIG = {'scale': 1}\n[*V] = [CONFIG]\nV[0]['scale'] = 2\n\n\ndef used(value, step, inputs):\n    return value * CONFIG['scale']\n", 20),
    ("CONFIG = {'scale': 1}\nV = [CONFIG]\nfor c in V:\n    c['scale'] = 2\n\n\ndef used(value, step, inputs):\n    return value * CONFIG['scale']\n", 20),
], ids=["augassign-subscript", "augassign-alias", "del", "tuple-target", "starred-target", "for"])
def test_pruning_keeps_the_statement_shapes_next_to_the_fix(body, want):
    assert original_and_script(body) == (want, want)


# --- D: the tenth stopped node of the cases -------------------------------------------------------------------------------------------------


@needs_run
def test_the_count_over_300_levels_is_refused_by_the_product_on_the_same_rows(tmp_path, store_path):
    from annzarro.tests.agent.plotspec.test_reference_groups import run_grid
    spec = build(doc("bar_split"), dataset=DS)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-1500:]
    assert numbers["cell-count-e#counts"] is None and '"cell-count-e#counts" (TooManyLevels)' in done.stderr
    rows = numbers.get("view#subset")
    product = run_grid(str(store_path), "categorical", [case_module.source("levels300")], None if rows is None else np.asarray(rows))
    assert product.refused is not None and product.refused["reason"] == "too_many_levels", product.refused
    hits = [line for line in done.stderr.splitlines() if line.startswith("not computed: ") and "TooManyLevels" in line]
    assert len(hits) == 1, hits
