"""The script generator (export.py) under adversarial inputs: injection, pruning, the product word, indenting, determinism, size, refusals.

Taken over from the review's probes of the same family; the tests that were marked as known failures now hold and are plain tests.
"""
import ast
import builtins
import copy
import hashlib
import io
import json
import re
import subprocess
import symtable
import sys
import tokenize

import pytest

from annzarro.agent.plotspec import adapters, export
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import MODULES, make_spec, needs_run, reorder, run

MARK = "QZMARK"
HOSTILE = ["'", '"', "\\", '"""', "'''", "\n", "\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x1f", "\x85", "\u2028", "\u2029", "\x00",
           "\x07", "\x7f", "\u202e", "\u2066", "\u2067", "\u2068", "\u2069", "\U0001F600", "#", "\\N{BULLET}", "AnnZarro", "\ud800", "$x$",
           "{x}", "%s", "\t", "); import os #", "\\"]                          # ends in a backslash
PAY = MARK + "".join(HOSTILE)
DS = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}
LITERAL_LINES = ("SPEC = json.loads(", "VIRTUAL = json.loads(", "STARTS = json.loads(", "LARGE = json.loads(", "NUMBERS = json.loads(", "CLASSES = json.loads(")
CASE_NAMES = [c["name"] for c in case_module.CASES]
PREAMBLE_NAMES = {"json", "sys", "argparse", "np", "anndata", "_pyplot", "rule", "DATASET"}


def hostile_document(document):
    """The panel set with the hostile text appended to every panel id (and each reference to it), obs key, column, label, title and gene."""
    configs = document["view"]["layout"]["panelConfigs"]
    renamed = {pid: pid + PAY.replace("-", "_") for pid in configs}

    def walk(value, key=None):
        if isinstance(value, dict):
            return {walk(k): walk(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v, key) for v in value]
        if isinstance(value, str):
            if value in renamed:
                return renamed[value]
            if key in ("key", "column", "data", "title", "label", "name") and value not in ("X", "X_umap", "0", "1"):
                return value + PAY
            if key in ("genes", "down") or value.startswith("gene_"):
                return value + PAY
        return value
    return walk(document)


def module_line_ranges(text):
    tree = ast.parse(text)
    return [(n.lineno, n.end_lineno) for n in tree.body if isinstance(n, ast.FunctionDef) and re.fullmatch(r"_module_\d+", n.name)]


def leaks(text, spec):
    """Tokens that carry the marker outside the data literals and the exact ascii() of a node id; lines outside the copied modules that
    are not printable ASCII; and whether SPEC reads back as the specification."""
    ids = {ascii(n) for n in list(spec["nodes"]) + list(spec["order"])}
    found = []
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if MARK not in tok.string:
            continue
        if tok.type == tokenize.STRING and (tok.line.startswith(LITERAL_LINES) or tok.string in ids):
            continue
        found.append((tokenize.tok_name[tok.type], tok.string[:60]))
    inside = {n for a, b in module_line_ranges(text) for n in range(a, b + 1)}
    for number, line in enumerate(text.split("\n"), 1):
        if number not in inside and any(not (" " <= ch <= "~") for ch in line):
            found.append(("line", number))
    spec_line = [line for line in text.split("\n") if line.startswith("SPEC = json.loads(")]
    assert len(spec_line) == 1
    assert json.loads(ast.literal_eval(spec_line[0][len("SPEC = json.loads("):-1])) == json.loads(json.dumps(spec)), "SPEC reads back"
    return found


# --- 1. injection ----------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", CASE_NAMES)
def test_hostile_names_built_from_a_panel_set_stay_inside_the_literals(name):
    document = next(c for c in case_module.CASES if c["name"] == name)["document"]
    spec = build(hostile_document(document), dataset=dict(DS, name="plot_fixture" + PAY))
    assert any(MARK in node_id for node_id in spec["nodes"]), "the hostile text reached the node ids"
    text = adapters.full_script(spec, limit=10 ** 8)
    compile(text, name, "exec")
    assert leaks(text, spec) == []


@needs_run
def test_a_hostile_script_runs_and_its_stderr_lines_are_single_ascii_lines(tmp_path):
    store = st.make_store(str(tmp_path / "plot.zarr"))
    document = next(c for c in case_module.CASES if c["name"] == "embedding_masked")["document"]
    spec = build(hostile_document(document), dataset=DS)
    done, numbers, cwd = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    assert sorted(p.name for p in cwd.iterdir()) == []
    assert set(numbers) == set(spec["order"]) | {i for i, n in spec["nodes"].items() if n.get("status", "ok") != "ok"}
    for line in done.stderr.splitlines():
        if line.startswith("not computed: "):
            assert all(" " <= ch <= "~" for ch in line), line
            assert json.loads(line[len("not computed: "):line.rindex(" (")]) in spec["nodes"]


def test_hostile_rule_math_rule_ids_numbers_and_classes_cannot_inject_or_make_the_header_lie():
    spec, ids, t = make_spec(PAY)
    spec["rules"]["toy.density@1"]["math"] = PAY + "\n# code nodes: 99\nimport os"
    spec["nodes"][ids["dens"]]["steps"] += [{"rule": PAY}, {"rule": "toy.x@1\n# code nodes: 99"}]
    spec["nodes"][PAY] = {"panel": "p", "aspect": "x", "status": "blocked", "inputs": [], "steps": []}
    text = export.script(spec, MODULES, numbers={PAY: [PAY, 1.0], ids["x"]: [PAY]}, classes={PAY: "exact"})
    compile(text, "x", "exec")
    found = [f for f in leaks(text, spec) if f[0] != "COMMENT"]
    assert found == []
    comments = [tok for tok in tokenize.generate_tokens(io.StringIO(text).readline) if tok.type == tokenize.COMMENT and MARK in tok.string]
    assert len(comments) == 1 and comments[0].string.startswith("# toy.density@1: "), "the math is one comment, after its rule id"
    assert [line for line in text.split("\n") if line.startswith("# code nodes")] == ["# code nodes: 5"]
    assert text.count("# unknown rule") == 2


@pytest.mark.parametrize("where", ["colorMin", "logFloor"])
def test_a_non_finite_number_in_a_configuration_is_refused_with_its_key(where):
    """The builder carries NaN/inf into the specification; the export refuses it by name (``ExportRefused``), a ValueError that holds the key."""
    document = copy.deepcopy(next(c for c in case_module.CASES if c["name"] == "embedding_gene")["document"])
    config = document["view"]["layout"]["panelConfigs"]["cell-plot-a"]
    (config if where == "colorMin" else config["color"])[where] = float("nan")
    spec = build(document, dataset=DS)
    with pytest.raises(export.ExportRefused, match="not finite") as refused:
        adapters.full_script(spec, limit=10 ** 8)
    assert isinstance(refused.value, ValueError)
    leaf = {"colorMin": "/steps/0/min", "logFloor": "/steps/0/floor"}[where]          # where the builder wrote the number in the specification
    assert refused.value.key.startswith("/nodes/cell-plot-a#") and refused.value.key.endswith(leaf)
    assert all(" " <= ch <= "~" for ch in str(refused.value))


# --- 2. pruning ------------------------------------------------------------------------------------------------------------------------


def global_loads(function_text):
    """Every name that some scope of the one top-level function loads from the script's globals."""
    found = set()

    def walk(table):
        found.update(s.get_name() for s in table.get_symbols() if s.is_global() and s.is_referenced())
        for child in table.get_children():
            walk(child)
    for child in symtable.symtable(function_text, "m", "exec").get_children():
        walk(child)
    return found - set(dir(builtins)) - PREAMBLE_NAMES


def test_the_free_name_audit_sees_a_dropped_helper():
    """Negative control of the audit below."""
    body = "def _helper(x):\n    return x\n\n\ndef used(value, step, inputs):\n    return _helper(value)\n"
    assert global_loads(export._wrapped(1, body, ["used"])) == set()
    assert global_loads(export._wrapped(1, body.split("\n\n\n", 1)[1], ["used"])) == {"_helper"}


def test_every_reference_function_alone_keeps_every_name_it_loads():
    by_rule, source_of = export._checked_modules(adapters.reference_modules())
    by_adapter, adapter_source = export._checked_adapters(adapters.adapter_modules())
    assert set(by_rule) == set(by_adapter)
    missing = {}
    for name in sorted(source_of):
        own = sorted({by_adapter[r][0] for r, n in by_rule.items() if n == name})
        named = {c.value for a in own for c in ast.walk(ast.parse(adapter_source[a])) if isinstance(c, ast.Constant) and isinstance(c.value, str)}
        for roots in ({name}, {name} | named):
            body = export._pruned(source_of[name], roots)
            lost = global_loads(export._wrapped(1, body, export._top_level_functions(body)))
            if lost:
                missing[(name, len(roots))] = lost
        kept = set(export._top_level_functions(export._pruned(source_of[name], {name} | named)))
        for a in own:
            for node in ast.walk(ast.parse(adapter_source[a])):
                if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Subscript) and isinstance(node.value.slice, ast.Constant) \
                        and node.value.slice.value == "refs":
                    assert isinstance(node.slice, ast.Constant) and node.slice.value in kept, (a, name)
    assert missing == {}
    for name, text in adapter_source.items():
        body = export._pruned(text, {"ADAPTERS", "NEEDS"})
        assert global_loads(export._wrapped(1, body, ["ADAPTERS"])) == set(), name


@pytest.mark.parametrize("name", CASE_NAMES)
def test_every_copied_module_of_every_case_keeps_every_name_it_loads(name):
    spec = build(next(c for c in case_module.CASES if c["name"] == name)["document"], dataset=DS)
    text = adapters.full_script(spec, limit=10 ** 8)
    lines = text.split("\n")
    for start, end in module_line_ranges(text):
        assert global_loads("\n".join(lines[start - 1:end])) == set(), (name, start)


SIDE_EFFECT = 'CONFIG = {"scale": 1}\n_ = CONFIG.update(scale=2)\n\n\ndef used(value, step, inputs):\n    return value * CONFIG["scale"]\n'
REGISTRY = ('REG = {}\n\n\ndef register(f):\n    REG[f.__name__] = f\n    return f\n\n\n@register\ndef helper():\n    return 7\n\n\n'
            'def used(value, step, inputs):\n    return REG["helper"]()\n')


def run_module(body, *args):
    ns = {}
    exec(compile(export._wrapped(1, body, export._top_level_functions(body)), "<module>", "exec"), ns)
    return ns["_MODULE_1"]["used"](*args)


def test_the_comment_loop_cannot_eat_a_string_line_in_the_real_modules():
    texts = [t for t, _ in adapters.reference_modules().values()] + list(adapters.adapter_modules().values())
    for text in texts:
        inside = set()
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.STRING:
                inside.update(range(tok.start[0], tok.end[0] + 1))
        lines = text.split("\n")
        assert not [n for n in inside if lines[n - 1].lstrip().startswith("#")]


def test_pruning_keeps_an_assignment_whose_value_has_a_side_effect():
    ns = {}
    exec(SIDE_EFFECT, ns)
    assert ns["used"](10, None, None) == 20
    assert run_module(export._pruned(SIDE_EFFECT, {"used"}), 10, None, None) == 20


def test_pruning_keeps_a_function_that_a_decorator_registers():
    assert run_module(export._pruned(REGISTRY, {"used"}), None, None, None) == 7


def test_the_comment_loop_keeps_the_last_line_of_a_kept_string():
    body = 'TEMPLATE = """x\n# y"""\ndef dropped():\n    return 1\n\n\ndef used(value, step, inputs):\n    return TEMPLATE\n'
    assert run_module(export._pruned(body, {"used"}), None, None, None) == "x\n# y"


# --- 3. the product word and the marker import -----------------------------------------------------------------------------------------


def test_the_product_word_in_bytes_an_f_string_or_a_non_docstring_string_is_refused():
    for text in ('X = b"annzarro"\n', 'X = f"annzarro{1}"\n', 'if True:\n    "annzarro"\n', 'X = "AnnZarro"\n'):
        with pytest.raises(ValueError, match="names the product in code"):
            export._without_product_word(text)


def test_no_real_module_reads_a_docstring_and_each_changes_only_in_docstrings_and_comments():
    texts = {t for t, _ in adapters.reference_modules().values()} | set(adapters.adapter_modules().values())
    for text in texts:
        assert "__doc__" not in text
        clean = export._without_product_word(text)
        assert export._blanked_dump(ast.parse(clean).body) == export._blanked_dump(ast.parse(text).body)
        taken = export._without_marker_import(text)
        assert text.count("from . import rule") == sum(
            isinstance(n, ast.ImportFrom) and n.level == 1 and [a.name for a in n.names] == ["rule"] for n in ast.walk(ast.parse(text)))
        assert taken.count("from . import rule") == 0 and len(taken.split("\n")) == len(text.split("\n"))


def test_a_docstring_read_at_runtime_is_not_altered_silently():
    body = 'def used(value, step, inputs):\n    """annzarro"""\n    return used.__doc__\n'
    try:
        clean = export._without_product_word(body)
    except ValueError:
        return
    assert run_module(clean, None, None, None) == "annzarro"


def test_the_marker_import_is_taken_out_only_where_it_is_code():
    text = 'from . import rule\nDOC = """\nfrom . import rule\n"""\n\n\n@rule("toy.u", 1)\ndef u(value, step, inputs):\n    return DOC\n'
    body = export._checked_modules({"u": (text, ["toy.u@1"])})[1]["u"]
    assert 'DOC = """\nfrom . import rule\n"""' in body


# --- 4. indenting ----------------------------------------------------------------------------------------------------------------------


def test_a_module_whose_code_changes_when_indented_is_still_refused():
    """The assertion the lane's replaced test no longer makes: a form feed at the start of a line inside a function changes its indent."""
    with pytest.raises(ValueError, match="changes when it is indented"):
        export._wrapped(1, "def used(value, step, inputs):\n    y = 1\n\x0c    return y\n", ["used"])


@pytest.mark.parametrize("body, args, expected", [
    ("def used(x, s, i):\n\tif x:\n\t\treturn 1\n\treturn 2\n", (0, 0, 0), 2),
    ("def used(x, s, i):\n    return 1 + \\\n2\n", (0, 0, 0), 3),
    ("def used(x, s, i):\n    return 'a\\\nb'\n", (0, 0, 0), "ab"),
    ("def used(x, s, i):\n    return f'''a\n{x\n}\nb {f\"\"\"in\nner\"\"\"}'''\n", (1, 0, 0), "a\n1\nb in\nner"),
    ("def used(x, s, i):\n    return b'''a\n  b'''\n", (0, 0, 0), b"a\n  b"),
    ('X = """a\n    b\n"""\n\n\ndef used(x, s, i):\n    """doc\n    more"""\n    return X\n', (0, 0, 0), "a\n    b\n"),
])
def test_indenting_keeps_what_tabs_continuations_and_strings_over_lines_say(body, args, expected):
    ns = {}
    exec(body, ns)
    assert ns["used"](*args) == expected
    assert run_module(body, *args) == expected


# --- 5. determinism --------------------------------------------------------------------------------------------------------------------

DIGESTS = '''
import hashlib, json, sys
from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases, store as st
from annzarro.tests.agent.plotspec.test_export import reorder
out = {}
for case in cases.CASES:
    spec = build(case["document"], dataset={"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR})
    if sys.argv[1] == "reversed":
        spec = reorder(spec)
    out[case["name"]] = hashlib.sha256(adapters.full_script(spec, limit=10 ** 8).encode("utf-8")).hexdigest()
print(json.dumps(out, sort_keys=True))
'''


def test_every_case_gives_the_same_bytes_under_three_hash_seeds_and_reversed_keys():
    import os
    seen = []
    for seed, order in (("0", "as_built"), ("1", "as_built"), ("random", "as_built"), ("12345", "reversed")):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        done = subprocess.run([sys.executable, "-c", DIGESTS, order], env=env, capture_output=True, text=True, timeout=600)
        assert done.returncode == 0, done.stderr[-2000:]
        seen.append(json.loads(done.stdout))
    assert len(seen[0]) == len(CASE_NAMES)
    assert all(s == seen[0] for s in seen), [sorted(k for k in s if s[k] != seen[0][k]) for s in seen]


# --- 6. size ---------------------------------------------------------------------------------------------------------------------------


def test_the_limit_is_read_when_the_script_is_made_and_counts_utf8_bytes(monkeypatch):
    spec = build(next(c for c in case_module.CASES if c["name"] == "bar_split")["document"], dataset=DS)
    size = len(adapters.full_script(spec).encode("utf-8"))
    monkeypatch.setattr(export, "MAX_SCRIPT_BYTES", size - 1)
    with pytest.raises(export.ExportTooLarge):
        adapters.full_script(spec)
    monkeypatch.setattr(export, "MAX_SCRIPT_BYTES", size)
    adapters.full_script(spec)
    monkeypatch.undo()
    spec, ids, t = make_spec("p")
    modules = {name: (text.replace("\n\n\ndef ", "\n\n\n# caf\u00e9\ndef ", 1) if "toy" in text else text, rules) for name, (text, rules) in MODULES.items()}
    text = export.script(spec, modules, limit=10 ** 8)
    size = len(text.encode("utf-8"))
    assert size > len(text), "a copied reference module holds a non-ASCII character"
    assert export.script(spec, modules, limit=size) == text
    for limit in (size - 1, len(text)):
        with pytest.raises(export.ExportTooLarge):
            export.script(spec, modules, limit=limit)


@pytest.mark.parametrize("name", CASE_NAMES)
def test_the_script_of_every_case_is_ascii_through_the_copied_reference_code(name):
    """reference/rows.py wrote the characters of JavaScript's white space raw (U+2028 among them); they are ``\\u`` escapes now."""
    spec = build(next(c for c in case_module.CASES if c["name"] == name)["document"], dataset=DS)
    text = adapters.full_script(spec, limit=10 ** 8)
    assert [(n, hex(ord(ch))) for n, line in enumerate(text.split("\n"), 1) for ch in line if not (" " <= ch <= "~")] == []
