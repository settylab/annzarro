"""Review probes (round 2, safety family) of the export: non-finite numbers, hostile text through the new keys, determinism, pruning and
docstring variants near the round-2 fixes, the unset rows, and the honesty of the header. Local only."""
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
from annzarro.tests.agent.plotspec.test_export_script_safety import MARK, PAY, hostile_document, leaks

DS = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
RULE = lambda *a: (lambda f: f)  # noqa: E731


def doc(name):
    return copy.deepcopy(next(c for c in case_module.CASES if c["name"] == name)["document"])


def cfgs(document):
    return document["view"]["layout"]["panelConfigs"]


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("rv2_safety_store") / "plot.zarr"))


# --- finding 17: every place a number enters --------------------------------------------------------------------------------------------

ENTRIES = {
    "colorMin": ("embedding_gene", lambda d, v: cfgs(d)["cell-plot-a"].__setitem__("colorMin", v), "/nodes/cell-plot-a#colorScale/steps/0/min"),
    "colorMax": ("embedding_gene", lambda d, v: cfgs(d)["cell-plot-a"].__setitem__("colorMax", v), "/nodes/cell-plot-a#colorScale/steps/0/max"),
    "logFloor": ("embedding_gene", lambda d, v: cfgs(d)["cell-plot-a"]["color"].__setitem__("logFloor", v), "/nodes/cell-plot-a#color/steps/0/floor"),
    "range": ("histogram_numeric", lambda d, v: cfgs(d)["cell-count-d"]["x"]["binning"].__setitem__("range", [30, v]),
              "/nodes/cell-count-d#factor:x/steps/0/range/1"),
    "bins": ("histogram_numeric", lambda d, v: cfgs(d)["cell-count-a"]["x"]["binning"].__setitem__("bins", v), "/nodes/cell-count-a#factor:x/steps/0/bins"),
    "subset.n": ("embedding_gene", lambda d, v: d["view"]["subset"].__setitem__("n", v), "/view/subset/n"),
    "subset.seed": ("embedding_gene", lambda d, v: d["view"]["subset"].__setitem__("seed", v), "/view/subset/seed"),
    "subset.part": ("embedding_gene", lambda d, v: d["view"]["subset"].__setitem__("part", v), "/view/subset/part"),
    "clip": ("signature_score", lambda d, v: cfgs(d)["gene-signature-a"].__setitem__("clip", v), "/nodes/gene-signature-a#score/steps/0/clip"),
    "score.seed": ("signature_score", lambda d, v: cfgs(d)["gene-signature-d"].__setitem__("seed", v), "/nodes/gene-signature-d#score/steps/0/seed"),
    "score.bins": ("signature_score", lambda d, v: cfgs(d)["gene-signature-d"].__setitem__("bins", v), "/nodes/gene-signature-d#score/steps/0/bins"),
    "small": ("grouping_mixed", lambda d, v: cfgs(d)["cell-grouping-a"]["small"].__setitem__("threshold", v),
              "/nodes/cell-grouping-a#groups/steps/0/small/threshold"),
    "above": ("bar_split", lambda d, v: cfgs(d)["cell-count-d"]["measure"].__setitem__("above", v), "/nodes/cell-count-d#values/steps/0/threshold"),
    "settings": ("dots_signature", lambda d, v: cfgs(d)["cell-gene-a"]["color"].__setitem__("stat", v), "/nodes/cell-gene-a#matrix/settings/color.stat"),
    "choice": ("dots_signature", lambda d, v: cfgs(d)["cell-gene-a"]["cellAxis"].__setitem__("levels", [v]), "/nodes/cell-gene-a#axis/choice/levels/0"),
}


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")], ids=["nan", "inf", "-inf"])
@pytest.mark.parametrize("entry", sorted(e for e in ENTRIES if not e.startswith("subset.")))
def test_a_non_finite_number_at_every_entry_is_refused_with_its_key(entry, value):
    name, edit, key = ENTRIES[entry]
    document = doc(name)
    edit(document, value)
    spec = build(document, dataset=DS)
    with pytest.raises(export.ExportRefused) as refused:
        adapters.full_script(spec, limit=10 ** 8)
    assert refused.value.key == key


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")], ids=["nan", "inf", "-inf"])
@pytest.mark.parametrize("entry", sorted(e for e in ENTRIES if e.startswith("subset.")))
def test_a_non_finite_number_of_the_subset_never_enters_the_specification_and_stops_the_script(entry, value, tmp_path, store_path):
    """The builder writes a marker in its place, so there is nothing to refuse; the script runs and computes no row of the subset."""
    from annzarro.tests.agent.plotspec.test_review7_export_subset import outcome
    key = entry.split(".")[1]
    document = doc("embedding_gene")
    ENTRIES[entry][1](document, value)
    assert build(document, dataset=DS)["view"]["subset"][key] == "<not a finite number>"
    given = {"n": 100, "seed": 0, key: value}
    assert outcome(given, tmp_path, store_path, np.arange(100)) == ("stop PartRefused" if key == "part" else "stop SubsetValueDropped")


def test_a_refusal_message_with_a_hostile_key_is_one_printable_ascii_line():
    spec = build(doc("embedding_gene"), dataset=DS)
    spec["nodes"]["cell-plot-a#color"]["steps"][0][PAY] = float("nan")
    with pytest.raises(export.ExportRefused) as refused:
        adapters.full_script(spec, limit=10 ** 8)
    assert all(" " <= ch <= "~" for ch in str(refused.value)) and MARK in refused.value.key


# --- NOTE / injection: hostile text through choice, settings, level ids and the stop lines ------------------------------------------------


def hostile_choice_documents():
    dots = doc("dots_signature")
    cfgs(dots)["cell-gene-a"]["cellAxis"].update(ticked=[PAY, "c:" + PAY], unticked=["c:group_c" + PAY], fixed=PAY, levels=[PAY])
    cfgs(dots)["cell-gene-b"]["color"]["stat"] = PAY
    linked = doc("linked_panels")
    cfgs(linked)["cell-plot-c"]["color"].update(ticked=["c:" + PAY], levels=[PAY])
    cfgs(linked)["cell-count-d"]["x"]["source"].update(unticked=["c:" + PAY])
    return {"dots": hostile_document(dots), "linked": hostile_document(linked)}


@pytest.mark.parametrize("name", ["dots", "linked"])
def test_hostile_choice_and_settings_stay_inside_the_literals(name):
    spec = build(hostile_choice_documents()[name], dataset=DS)
    assert any(MARK in json.dumps(n.get("choice")) for n in spec["nodes"].values()), "the hostile text reached a choice"
    if name == "dots":
        assert any(MARK in json.dumps(n.get("settings")) for n in spec["nodes"].values()), "the hostile text reached the settings"
    text = adapters.full_script(spec, limit=10 ** 8)
    compile(text, name, "exec")
    assert leaks(text, spec) == []
    assert [(n, hex(ord(ch))) for n, line in enumerate(text.split("\n"), 1) for ch in line if not (" " <= ch <= "~")] == []


@needs_run
@pytest.mark.parametrize("name", ["dots", "linked"])
def test_a_hostile_choice_script_runs_and_every_stderr_and_numbers_text_is_ascii(name, tmp_path, store_path):
    spec = build(hostile_choice_documents()[name], dataset=DS)
    done, numbers, cwd = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-2000:]
    assert sorted(p.name for p in cwd.iterdir()) == []
    for line in done.stderr.splitlines():
        assert all(" " <= ch <= "~" for ch in line), line
        if line.startswith("not computed: "):
            assert json.loads(line[len("not computed: "):line.rindex(" (")]) in spec["nodes"]
            assert re.fullmatch(r"[A-Za-z][A-Za-z -]*", line[line.rindex(" (") + 2:-1]), line
    raw = (tmp_path / "o" / "numbers.json").read_bytes()
    assert all(32 <= b < 127 or b == 10 for b in raw)
    assert set(numbers) == set(spec["order"]) | {i for i, n in spec["nodes"].items() if n.get("status", "ok") != "ok"}


DIGESTS = r'''
import hashlib, json, sys
from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec.test_export import reorder
from annzarro.tests.agent.plotspec.test_review2_export_safety import DS, hostile_choice_documents
out = {}
for name, document in sorted(hostile_choice_documents().items()):
    if sys.argv[1] == "reversed":
        document = reorder(document)
    spec = build(document, dataset=DS)
    out[name] = hashlib.sha256(adapters.full_script(spec, limit=10 ** 8).encode("utf-8")).hexdigest()
print(json.dumps(out, sort_keys=True))
'''


def test_the_bytes_with_choice_and_settings_are_the_same_under_three_hash_seeds_and_reversed_document_keys():
    seen = []
    for seed, order in (("0", "as_built"), ("1", "as_built"), ("random", "as_built"), ("12345", "reversed"), ("7", "reversed")):
        done = subprocess.run([sys.executable, "-c", DIGESTS, order], env=dict(os.environ, PYTHONHASHSEED=seed), capture_output=True, text=True,
                              timeout=600)
        assert done.returncode == 0, done.stderr[-2000:]
        seen.append(json.loads(done.stdout))
    assert len(seen[0]) == 2 and all(s == seen[0] for s in seen), seen


# --- 14 and 16: variants next to the fixes ------------------------------------------------------------------------------------------------


def original_and_script(body):
    space = {"rule": RULE}
    exec(compile(body, "m", "exec"), space)
    pruned = export._pruned(body, {"used"})
    wrapped = export._wrapped(1, pruned, export._top_level_functions(pruned))
    script = {"rule": RULE}
    exec(compile(wrapped, "w", "exec"), script)
    return space["used"](10, None, []), script["_MODULE_1"]["used"](10, None, [])


@pytest.mark.parametrize("body", [
    "SCALE = 1\n_ = (SCALE := 2)\n\n\ndef used(value, step, inputs):\n    return value * SCALE\n",
    "CONFIG = {'scale': 1}\nVIEW = CONFIG\nVIEW['scale'] = 2\n\n\ndef used(value, step, inputs):\n    return value * CONFIG['scale']\n",
    "class K:\n    scale = 1\n\n\nALIAS = K\nALIAS.scale = 2\n\n\ndef used(value, step, inputs):\n    return value * K.scale\n",
], ids=["walrus", "alias-subscript", "alias-attribute"])
def test_pruning_keeps_a_rebinding_without_a_call(body):
    original, script = original_and_script(body)
    assert script == original


def test_pruning_keeps_the_shapes_round_two_fixed():
    assert original_and_script("CONFIG = {'scale': 1}\n_ = CONFIG.update(scale=2)\n\n\ndef used(value, step, inputs):\n    return value * CONFIG['scale']\n") == (20, 20)
    assert original_and_script("REG = {}\n\n\ndef register(f):\n    REG[f.__name__] = f\n    return f\n\n\n@register\ndef helper(v):\n    return v * 5\n\n\n"
                               "def used(value, step, inputs):\n    return REG['helper'](value)\n") == (50, 50)
    assert original_and_script("REG = {}\n\n\ndef helper(v):\n    return v * 3\n\n\nREG['h'] = helper\n\n\ndef used(value, step, inputs):\n    return REG['h'](value)\n") == (30, 30)


@pytest.mark.parametrize("body", [
    'import inspect\n\n\ndef used(value, step, inputs):\n    """annzarro"""\n    return inspect.getdoc(used)\n',
    'import pydoc\n\n\ndef used(value, step, inputs):\n    """annzarro"""\n    return pydoc.getdoc(used)\n',
], ids=["inspect.getdoc", "pydoc.getdoc"])
def test_a_docstring_read_through_a_library_is_not_altered_silently(body):
    with pytest.raises(ValueError):
        export._without_product_word(body)


def test_the_docstring_reader_that_round_two_refuses():
    with pytest.raises(ValueError, match="reads a docstring"):
        export._without_product_word('def used(value, step, inputs):\n    """annzarro"""\n    return getattr(used, "__doc__")\n')


@pytest.mark.parametrize("body, kept", [
    ('TEXT = """\nfrom . import rule\n"""\nfrom . import rule\n\n\ndef used(v, s, i):\n    return TEXT\n', True),
    ("from . import rule  # the marker\n\n\ndef used(v, s, i):\n    return 1\n", False),
    ("def used(v, s, i):\n    from . import rule\n    return 1\n", False),
])
def test_the_marker_import_goes_by_its_place_in_the_tree(body, kept):
    _, source = export._checked_modules({"used": (body, ["toy.x@1"])})
    assert ('"""\nfrom . import rule\n"""' in source["used"]) == kept
    assert "import rule" not in source["used"].replace('"""\nfrom . import rule\n"""', "")


@pytest.mark.parametrize("body", ["from . import rule as rule\n\n\ndef used(v, s, i):\n    return 1\n", "from . import rule; X = 1\n\n\ndef used(v, s, i):\n    return X\n"])
def test_a_marker_import_in_another_form_is_refused(body):
    with pytest.raises(ValueError, match="import no other module"):
        export._checked_modules({"used": (body, ["toy.x@1"])})


# --- 8, 10, 11: unset rows and the header -------------------------------------------------------------------------------------------------


@needs_run
def test_every_case_unset_never_leaks_and_every_code_node_with_no_value_says_so(tmp_path, store_path):
    counts = {}
    for case in case_module.CASES:
        spec = build(case["document"], dataset=DS)
        text = adapters.full_script(spec, limit=10 ** 8)
        header = int(re.search(r"^# code nodes: (\d+)$", text, re.M).group(1))
        code = [eval(x) for x in re.findall(r"^out\[(.*)\] = _run\(", text, re.M)]
        assert header == len(code)
        (tmp_path / case["name"]).mkdir()
        done, numbers, _ = run(text, tmp_path / case["name"], "--numbers", "x", store=store_path)
        assert done.returncode == 0, (case["name"], done.stderr[-1500:])
        assert "object at 0x" not in json.dumps(numbers)
        said = {json.loads(line[len("not computed: "):line.rindex(" (")]) for line in done.stderr.splitlines() if line.startswith("not computed: ")}
        none = [i for i in code if numbers[i] is None]
        silent = [i for i in none if i not in said]
        assert all(i.endswith("#draw") and not spec["nodes"][i].get("steps") for i in silent), (case["name"], silent)
        counts[case["name"]] = (len(code), len(none), len(silent))
    assert sum(c[0] for c in counts.values()) == 159 and sum(c[1] for c in counts.values()) == 10 and sum(c[2] for c in counts.values()) == 3, counts


@needs_run
def test_a_subset_with_a_where_stops_the_score_and_its_colour_and_not_the_gene_list(tmp_path, store_path):
    document = doc("signature_score")
    document["view"]["subset"] = {"n": 2000, "seed": 3, "where": [{"col": "signed", "op": ">", "value": 0}]}
    spec = build(document, dataset=DS)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-1500:]
    for letter in "abcd":
        assert numbers[f"gene-signature-{letter}#score"] is None
        assert f'not computed: "gene-signature-{letter}#score" (rows not computed)' in done.stderr
        assert numbers[f"gene-signature-{letter}#genes"] is not None


@needs_run
def test_a_colour_over_a_table_that_keeps_every_point_stops_when_the_subset_is_not_computed(tmp_path, store_path):
    """The colour's only input is the table's rows (removeNonTableEntries off), so its rows are the subset's through the fallback of _rows_in."""
    table = {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
             "searchBuilderConfig": case_module.rows_where("population", "group_b")}
    document = case_module.panel_set("t", {"cell-table-a": table, "cell-plot-c": {"id": "cell-plot-c", **case_module.umap(color={"type": "obs", "key": "signed"}),
                                                                                    "tableFilter": "cell-table-a"}},
                                     subset={"n": 2000, "seed": 3, "where": [{"col": "signed", "op": ">", "value": 0}]})
    spec = build(document, dataset=DS)
    assert spec["nodes"]["cell-plot-c#color"]["inputs"] == ["cell-plot-c#rows"]
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-1500:]
    assert numbers["cell-plot-c#color"] is None, "a colour over every cell where the page shows the subset"
    assert 'not computed: "cell-plot-c#color" (rows not computed)' in done.stderr


# --- round 3: the NOTEs ------------------------------------------------------------------------------------------------------------------


def test_a_refused_key_that_holds_a_slash_is_one_unambiguous_path():
    spec = build(doc("embedding_gene"), dataset=DS)
    spec["nodes"]["cell-plot-a#color"]["steps"][0]["a/b"] = float("nan")
    spec["nodes"]["cell-plot-a#color"]["steps"][0]["a"] = {"b": 1.0}
    with pytest.raises(export.ExportRefused) as refused:
        adapters.full_script(spec, limit=10 ** 8)
    assert refused.value.key == "/nodes/cell-plot-a#color/steps/0/a~1b"


@pytest.mark.parametrize("key", ["layer_X_CD3E", "obsp_connectivities_3", "varp_corr_2"])
def test_a_layer_or_pairwise_column_is_a_dataset_column_for_the_table_filter(key):
    from annzarro.agent.plotspec.adapters import rows
    assert rows._typed(key, ["a", "b"], "string") == "string"


def rows_in_of(nodes, out):
    """``_rows_in`` of the generated script, run on ``nodes`` and the values ``out``: the template's own text between its markers."""
    import inspect
    text = inspect.getsource(export)
    code = text[text.index("_ROW_ASPECTS = "):text.index("def _cut(")]
    code = code.replace("_NODES = dict(SPEC[\"nodes\"], **VIRTUAL)", "_NODES = NODES")
    space = {"NODES": nodes, "SPEC": {"nodes": nodes}, "VIRTUAL": {}, "out": out, "np": __import__("numpy")}
    exec(compile(code, "template", "exec"), space)
    return space["_rows_in"], space["_UNSET"]


def test_with_two_row_inputs_an_earlier_one_with_no_value_stops_the_node():
    nodes = {"a#rows": {"aspect": "rows", "inputs": []}, "b#rows": {"aspect": "rows", "inputs": []}, "c#x": {"aspect": "x", "inputs": ["a#rows", "b#rows"]}}
    rows_in, unset = rows_in_of(nodes, {"a#rows": None, "b#rows": [1, 2, 3]})
    assert rows_in("c#x") is unset
    rows_in, unset = rows_in_of(nodes, {"a#rows": [0, 1], "b#rows": [1, 2, 3]})
    assert rows_in("c#x") == [1, 2, 3]
