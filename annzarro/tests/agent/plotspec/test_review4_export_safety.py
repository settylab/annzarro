"""Review probes (round 4, safety family) of the export: hostile text through the Color row's hidden levels and the site's limits, byte
determinism with the new LIMITS line, the reference-refusal class names, and the shapes next to the round-4 pruning and docstring fixes.
Each test asserts the right behaviour: a failure is a finding. ``test_check_*`` should pass. Local only."""
import ast
import json
import os
import re
import subprocess
import sys

import pytest

from annzarro.agent.plotspec import adapters, export
from annzarro.agent.plotspec.adapters import bins as bins_adapter
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.test_export import needs_run, run
from annzarro.tests.agent.plotspec.test_export_script_safety import MARK, PAY, leaks
from annzarro.tests.agent.plotspec.test_review3_export_safety import DS, one_signature, original_and_script, score_of, store_path  # noqa: F401


def not_ascii(text):
    return [(n, hex(ord(ch))) for n, line in enumerate(text.split("\n"), 1) for ch in line if not (" " <= ch <= "~")]


def hidden_doc(levels, color=None):
    color = color or {"type": "obs", "key": "population"}
    return cm.panel_set("rv4", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color={**color, "hiddenLevels": levels})}})


HOSTILE_HIDDEN = [PAY, "group_a", 5, None, {"k": PAY}, "\u2028x\x00"]


# --- A: hostile text through settings.hiddenLevels and site["limits"] ----------------------------------------------------------------------


def test_check_hostile_hidden_levels_stay_inside_the_spec_literal():
    spec = build(hidden_doc(HOSTILE_HIDDEN), dataset=DS)
    assert spec["nodes"]["cell-plot-a#mask"]["settings"]["hiddenLevels"] == [PAY, "group_a", "\u2028x\x00"]
    text = adapters.full_script(spec, limit=10 ** 8)
    compile(text, "hidden", "exec")
    assert leaks(text, spec) == []
    assert not_ascii(text) == []


@needs_run
def test_check_a_hostile_hidden_levels_script_runs_and_every_stderr_and_numbers_text_is_ascii(tmp_path, store_path):
    spec = build(hidden_doc(HOSTILE_HIDDEN), dataset=DS)
    done, numbers, cwd = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-2000:]
    assert sorted(p.name for p in cwd.iterdir()) == []
    for line in done.stderr.splitlines():
        assert all(" " <= ch <= "~" for ch in line), line
        if line.startswith("not computed: "):
            assert re.fullmatch(r"[A-Za-z][A-Za-z -]*", line[line.rindex(" (") + 2:-1]), line
    assert numbers["cell-plot-a#mask"] is None and '"cell-plot-a#mask" (HiddenLevels)' in done.stderr
    raw = (tmp_path / "o" / "numbers.json").read_bytes()
    assert all(32 <= b < 127 or b == 10 for b in raw)


def test_check_hostile_site_limits_reach_only_the_limits_line_and_only_known_whole_numbers():
    spec = build(next(c for c in cm.CASES if c["name"] == "grid_64")["document"], dataset=DS)
    site = {"large_plot_points": PAY, "limits": {PAY: 3, "groups": PAY, "grid_1d_bins": True, "grid_1d_split": 0, "grid_2d_bins": -4,
                                                 "grid_2d_split": 2.0, "grid_categorical_levels": 7, "__class__": 1, "grid_cells": 5}}
    text = adapters.full_script(spec, limit=10 ** 8, site=site)
    assert [line for line in text.split("\n") if line.startswith("LIMITS = ")] == ['LIMITS = json.loads("{\\"grid_2d_split\\":2,\\"grid_categorical_levels\\":7}")']
    assert MARK not in text
    compile(text, "site", "exec")
    assert not_ascii(text) == []
    assert adapters.full_script(spec, limit=10 ** 8, site={"limits": PAY}) == adapters.full_script(spec, limit=10 ** 8)


def test_check_a_limits_literal_given_straight_to_script_is_a_plain_string_literal():
    """``script(limits=...)`` writes ``LIMITS = json.loads(_literal(limits))``: whatever the dict holds, the line is one string constant."""
    line = "LIMITS = json.loads(%s)" % export._literal({PAY: PAY, "groups": 2 ** 80})
    call = ast.parse(line).body[0].value
    assert isinstance(call, ast.Call) and len(call.args) == 1 and isinstance(call.args[0], ast.Constant)
    assert json.loads(call.args[0].value) == {PAY: PAY, "groups": 2 ** 80}
    assert not_ascii(line) == []


# --- B: determinism -------------------------------------------------------------------------------------------------------------------------

SITE_A = {"large_plot_points": 4000, "limits": {"groups": 50, "grid_1d_bins": 30, "grid_categorical_levels": 20, "grid_2d_split": 4}}
SITE_B = {"limits": dict(reversed(list(SITE_A["limits"].items()))), "large_plot_points": 4000}


def test_check_the_bytes_do_not_depend_on_the_order_of_the_site_limits_or_on_a_second_call():
    for case in cm.CASES:
        spec = build(case["document"], dataset=DS)
        first = adapters.full_script(spec, limit=10 ** 8, site=SITE_A)
        assert first == adapters.full_script(build(case["document"], dataset=DS), limit=10 ** 8, site=SITE_B) == adapters.full_script(
            spec, limit=10 ** 8, site=SITE_A), case["name"]
        assert 'LIMITS = json.loads("{\\"grid_1d_bins\\":30,\\"grid_2d_split\\":4,\\"grid_categorical_levels\\":20,\\"groups\\":50}")' in first


DIGESTS = r'''
import hashlib, json, sys
from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec.test_export import reorder
from annzarro.tests.agent.plotspec.test_review4_export_safety import DS, HOSTILE_HIDDEN, SITE_A, SITE_B, hidden_doc
from annzarro.tests.agent.plotspec import cases as C
docs = dict({"hidden": hidden_doc(HOSTILE_HIDDEN)}, **{c["name"]: c["document"] for c in C.CASES})
out = {}
for name, document in sorted(docs.items()):
    site = SITE_A
    if sys.argv[1] == "reversed":
        document, site = reorder(document), SITE_B
    out[name] = hashlib.sha256(adapters.full_script(build(document, dataset=DS), limit=10 ** 8, site=site).encode("utf-8")).hexdigest()
print(json.dumps(out, sort_keys=True))
'''


def test_check_the_bytes_with_hidden_levels_and_site_limits_are_the_same_under_hash_seeds_and_reversed_keys():
    seen = []
    for seed, order in (("0", "as_built"), ("1", "as_built"), ("random", "as_built"), ("12345", "reversed"), ("7", "reversed")):
        done = subprocess.run([sys.executable, "-c", DIGESTS, order], env=dict(os.environ, PYTHONHASHSEED=seed), capture_output=True, text=True,
                              timeout=900)
        assert done.returncode == 0, done.stderr[-2000:]
        seen.append(json.loads(done.stdout))
    assert len(seen[0]) == 14 and all(s == seen[0] for s in seen), seen


# --- C: the class name of a reference refusal (bins._named) ---------------------------------------------------------------------------------


def test_check_a_reference_refusal_is_named_by_its_reason_and_other_errors_stay_as_they_are():
    assert type(bins_adapter._named(ValueError("zero_bin_negative: no"))).__name__ == "ZeroBinNegative"
    assert type(bins_adapter._named(ValueError("bad_method: unknown binning method '%s'" % PAY))).__name__ == "BadMethod"
    for message in ["could not convert string to float: 'a'", "part 3 does not exist: 4 rows", "Bad: x", "", ":x", "a b: c", "__: x", "x-y: z",
                    "%s: x" % PAY]:
        error = ValueError(message)
        assert bins_adapter._named(error) is error, message


def test_check_every_refusal_of_the_bins_reference_starts_with_a_constant_reason():
    """The class name is the text before the first colon. In reference/bins.py that text is a constant in every raise, or holds a space
    (never a class name): no text of the specification or the data can choose the name."""
    path = os.path.join(os.path.dirname(export.__file__), "reference", "bins.py")
    tree = ast.parse(open(path, encoding="utf-8").read())
    seen = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and getattr(node.exc.func, "id", None) == "ValueError":
            seen += 1
            arg = node.exc.args[0]
            while isinstance(arg, ast.BinOp):
                arg = arg.left
            if isinstance(arg, ast.JoinedStr):
                head = ""
                for part in arg.values:
                    if not isinstance(part, ast.Constant):
                        break
                    head += part.value
            else:
                assert isinstance(arg, ast.Constant), ast.dump(arg)
                head = arg.value
            assert ":" in head or " " in head, head
    assert seen >= 15, seen


@pytest.mark.xfail(strict=True, reason="latent, not fixed this round (review round 4, minor 8): str.isalpha takes any Unicode letter in the bins reason, no reference raise is built so")
def test_finding_a_reason_outside_ascii_letters_does_not_name_a_class():
    """Latent: ``str.isalpha`` and ``str.islower`` take any Unicode letter, so a message ``"\u00e9t\u00e9: x"`` becomes a class whose name the
    script prints on stderr. No reference raise is built so today (the check above)."""
    assert type(bins_adapter._named(ValueError("\u00e9t\u00e9: x"))).__name__.isascii()


# --- D: pruning and docstring readers next to the round-4 fixes -----------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="latent, not fixed this round (review round 4, minor 8): pruning loses a definition-time effect of three near shapes")
@pytest.mark.parametrize("body", [
    "REG = []\n\n\ndef reg(f):\n    REG.append(f)\n    return f\n\n\nclass _R:\n    @reg\n    def m(self):\n        return 1\n\n\n"
    "def used(value, step, inputs):\n    return value * (2 if REG else 1)\n",
    "REG = []\n\n\nclass Meta(type):\n    def __init__(cls, name, bases, ns):\n        REG.append(name)\n        super().__init__(name, bases, ns)\n\n\n"
    "class Base(metaclass=Meta):\n    pass\n\n\nclass Two(Base):\n    k = 2\n\n\ndef used(value, step, inputs):\n    return value * len(REG)\n",
    "REG = []\n\n\nclass Base:\n    __init_subclass__ = classmethod(lambda cls, **kw: REG.append(cls))\n\n\nclass Two(Base):\n    k = 2\n\n\n"
    "def used(value, step, inputs):\n    return value * (2 if REG else 1)\n",
], ids=["method-decorator", "metaclass-inherited", "hook-assigned"])
def test_finding_pruning_keeps_a_definition_whose_making_changes_another_name_near_the_fix(body):
    original, script = original_and_script(body)
    assert script == original


@pytest.mark.parametrize("body", [
    "CONFIG = {'scale': 1}\n\n\nclass _R:\n    CONFIG['scale'] = 2\n\n\ndef used(value, step, inputs):\n    return value * CONFIG['scale']\n",
    "CONFIG = {'scale': 1}\n\n\ndef _unused(x=CONFIG.update(scale=2)):\n    return x\n\n\ndef used(value, step, inputs):\n    return value * CONFIG['scale']\n",
    "def _two():\n    return 2\n\n\ndef _unused(x=_two()):\n    return x\n\n\ndef used(value, step, inputs):\n    return value * 2\n",
    "class _K(dict, **{}):\n    pass\n\n\ndef used(value, step, inputs):\n    return value * 2\n",
    "REG = []\n\n\nclass Base:\n    def __init_subclass__(cls):\n        REG.append(cls)\n\n\nclass Mid(Base):\n    pass\n\n\nclass Two(Mid):\n    k = 2\n\n\n"
    "def used(value, step, inputs):\n    return value * len(REG)\n",
], ids=["class-body", "default-call", "kept-default-reaches-its-helper", "class-keywords", "hook-two-levels"])
def test_check_pruning_keeps_the_round_three_shapes_and_what_a_kept_definition_reads(body):
    original, script = original_and_script(body)
    assert script == original


@pytest.mark.xfail(strict=True, reason="latent, not fixed this round (review round 4, minor 8): the docstring rule accepts a getattr read of the docstring in three near shapes")
@pytest.mark.parametrize("body", [
    'import functools\n\n\ndef used(value, step, inputs):\n    """annzarro"""\n    return functools.reduce(getattr, ["__d" + "oc__"], used)\n',
    'import builtins\n\n\ndef used(value, step, inputs):\n    """annzarro"""\n    return builtins.getattr(used, "__d" + "oc__")\n',
    'def used(value, step, inputs):\n    """annzarro"""\n    g = getattr\n    return g(used, "__d" + "oc__")\n',
], ids=["reduce-getattr", "builtins-getattr", "alias-getattr"])
def test_finding_a_docstring_read_another_way_near_the_fix_is_not_altered_silently(body):
    with pytest.raises(ValueError):
        export._without_product_word(body)


def test_check_every_real_module_passes_the_wider_docstring_rule():
    for name, (text, _) in adapters.reference_modules().items():
        export._without_product_word(export._without_marker_import(text))
    for name, text in adapters.adapter_modules().items():
        export._without_product_word(text)


# --- E: the builder's stored pair with a stray scoreOptions -----------------------------------------------------------------------------------


def test_finding_a_signatures_stray_score_options_leave_its_layer_as_the_page_reads_it():
    """gene-signature.js never reads ``config.scoreOptions`` (only gene-table.js does): a signature's own ``input`` is the layer."""
    spec = build(one_signature(input="X", method="mean", scoreOptions={"layers": ["counts"]}), dataset=DS)
    assert spec["nodes"]["gene-signature-a#score"]["steps"][0]["input"] == "X"


def test_finding_a_signatures_stray_score_options_offered_list_is_not_read():
    spec = build(one_signature(input="X", method="mean", scoreOptions={"offered": ["sum"]}), dataset=DS)
    assert "offered" not in (spec["nodes"]["gene-signature-a#score"].get("settings") or {})


@needs_run
def test_finding_a_signature_with_stray_score_options_prints_the_score_the_page_shows(tmp_path, store_path):
    got, err = score_of({"input": "X", "method": "mean", "scoreOptions": {"layers": ["counts"]}}, tmp_path, store_path)
    on_x, _ = score_of({"input": "X", "method": "mean"}, tmp_path, store_path)
    on_counts, _ = score_of({"input": "counts", "method": "mean"}, tmp_path, store_path)
    assert on_x != on_counts
    assert got is None or got == on_x, ("script printed the counts score" if got == on_counts else "other", err[-400:])


def test_check_a_gene_tables_score_options_and_a_non_text_input():
    table = {"id": "gene-table-a", "columns": [], "filteredGenes": ["G1"], "scoreOptions": {"input": 5, "layers": [3, "counts"], "method": "mean"}}
    spec = build(cm.panel_set("rv4", {"gene-table-a": table}), dataset=DS)
    assert spec["nodes"]["gene-table-a#score"]["steps"][0]["input"] == "counts"
    for stored in (5, True, ["counts"], None):
        spec = build(one_signature(input=stored, method="mean"), dataset=DS)
        assert spec["nodes"]["gene-signature-a#score"]["steps"][0]["input"] == "X", stored
