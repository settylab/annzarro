"""The export of a plot specification: one Python script from a specification (design-0100-plot-spec.md section 6).

The specifications here are written by hand and the reference modules are two toys: the export takes its modules as
an argument and imports none. The convention a toy follows: a reference function is called as
``function(value, step, inputs)`` with the node's running value, the step's dict and the list of its inputs' values.
"""
import ast
import copy
import importlib.util
import json
import re
import subprocess
import sys

import pytest

from annzarro.agent.plotspec import export

HOSTILE = '"); import os; os.system("x")  #'
CANARY = '"); open("canary.txt", "w").write("x")  #'
PAYLOADS = [HOSTILE, CANARY]

_MISSING = [name for name in ("anndata", "matplotlib") if importlib.util.find_spec(name) is None]
needs_run = pytest.mark.skipif(
    bool(_MISSING),
    reason="NOT RUN: the script imports anndata and matplotlib and the venv lacks " + ", ".join(_MISSING)
           + "; the subprocess tests need a venv that has both")

MODULE_A = '''"""Toy module A."""
import numpy as np
from . import rule

# TOY-MODULE-A-MARKER


def _helper(values):
    return np.asarray(values, dtype=float)


@rule("toy.scale", 1)
def scale(value, step, inputs):
    return (_helper(value) * step["factor"]).tolist()


@rule("toy.offset", 1)
def offset(value, step, inputs):
    return (_helper(value) + step["by"]).tolist()
'''

MODULE_B = '''"""Toy module B."""
import numpy as np
from . import rule

# TOY-MODULE-B-MARKER


@rule("toy.levels", 1)
def levels(value, step, inputs):
    return sorted(set(str(v) for v in value))


@rule("toy.ratio", 1)
def ratio(value, step, inputs):
    with np.errstate(all="ignore"):
        return np.asarray([0.0, 1.0, -1.0]) / 0.0
'''

MODULES = {
    "scale": (MODULE_A, ["toy.scale@1"]),
    "offset": (MODULE_A, ["toy.offset@1"]),
    "levels": (MODULE_B, ["toy.levels@1"]),
    "ratio": (MODULE_B, ["toy.ratio@1"]),
}
SHA = "ab" * 32
EDGE_ID = 'edge "q" \'s\' é IDTOKEN'


def tokens(payload):
    return {"column": payload + " COLTOKEN\n\"\"\"", "gene": payload + " GENETOKEN\n\"\"\"",
            "level": payload + " LEVELTOKEN\n'''", "title": payload + " TITLETOKEN\n\"\"\"", "other": payload + " OTHERTOKEN"}


def make_spec(payload=HOSTILE, prefix="p", sha=SHA, version="1.0", annzarro="0.10.0"):
    t = tokens(payload)
    ids = {k: f"{prefix}#{k}" for k in ("x", "y", "color", "draw", "dens", "size", "z")}
    node = lambda aspect, inputs, steps, source=None, look=None: {  # noqa: E731
        "panel": "p", "aspect": aspect, "status": "ok", "inputs": inputs, "source": source, "steps": steps,
        "look": look or {}, "not_captured": []}
    nodes = {
        ids["x"]: node("x", [], [{"rule": "toy.scale@1", "factor": 2.0}],
                       {"slot": "obs", "key": None, "column": t["column"], "axis": "obs"}),
        ids["y"]: node("y", [], [{"rule": "toy.scale@1", "factor": 3.0}, {"rule": "toy.offset@1", "by": 0.5}],
                       {"slot": "X", "key": "X", "column": t["gene"], "axis": "obs"}),
        ids["color"]: node("color", [], [{"rule": "toy.levels@1"}],
                           {"slot": "obs", "key": None, "column": "level", "axis": "obs"}),
        ids["draw"]: node("draw", [ids["x"], ids["y"], ids["color"]], [], None, {"title": t["title"]}),
        ids["dens"]: node("size", [], [{"rule": "toy.density@1"}], {"slot": "obs", "key": None, "column": "level", "axis": "obs"}),
        ids["size"]: node("size", [ids["dens"]], [{"rule": "toy.scale@1", "factor": 2.0}]),
        ids["z"]: node("z", [], [{"rule": "toy.ratio@1"}]),
    }
    return {
        "spec": "annzarro.plot-spec", "version": version, "annzarro": annzarro, "document_sha256": sha,
        "dataset": {"name": t["other"], "n_obs": 6, "n_var": 3}, "view": {"focus": {"gene": t["gene"]}},
        "nodes": nodes, "graph": [],
        "order": [ids[k] for k in ("x", "y", "color", "dens", "size", "z", "draw")],
        "cycles": [],
        "rules": {"toy.density@1": {"math": "d = smooth(grid)", "code": "none"}},
        "findings": [], "truncated": False,
    }, ids, t


def reorder(value):
    """The same document with every object's keys in reverse order (lists keep theirs)."""
    if isinstance(value, dict):
        return {k: reorder(value[k]) for k in reversed(list(value))}
    if isinstance(value, list):
        return [reorder(v) for v in value]
    return value


def outside(text):
    """The script without the lines that carry the SPEC and NUMBERS literals and the header's version line."""
    keep = [line for line in text.split("\n") if not line.startswith(("SPEC = ", "NUMBERS = ", "# annzarro "))]
    return "\n".join(keep)


def write_store(path, t):
    import anndata
    import numpy as np
    import pandas as pd
    obs = pd.DataFrame({t["column"]: np.arange(6.0), "level": pd.Categorical([t["level"], "b"] * 3)},
                       index=[f"c{i}" for i in range(6)])
    var = pd.DataFrame(index=[t["gene"], "g2", "g3"])
    x = np.arange(18, dtype="float32").reshape(6, 3) / 4
    anndata.AnnData(X=x, obs=obs, var=var).write_h5ad(path)
    return x


def run(script_text, tmp_path, *args, store=None):
    """Run the script in a subprocess whose working directory is empty; return (completed, numbers or None, cwd)."""
    (tmp_path / "s").mkdir(exist_ok=True)
    (tmp_path / "cwd").mkdir(exist_ok=True)
    (tmp_path / "o").mkdir(exist_ok=True)
    program = tmp_path / "s" / "export.py"
    program.write_text(script_text, encoding="utf-8")
    numbers = tmp_path / "o" / "numbers.json"
    argv = [sys.executable, "-I", str(program)] + (["--dataset", str(store)] if store else []) + list(args)
    if "--numbers" in args:
        argv[argv.index("--numbers") + 1] = str(numbers)
    env = {"MPLBACKEND": "Agg", "MPLCONFIGDIR": str(tmp_path / "mpl"), "HOME": str(tmp_path / "home"),
           "PATH": "/usr/bin:/bin"}
    done = subprocess.run(argv, cwd=tmp_path / "cwd", env=env, capture_output=True, text=True, timeout=120)
    return done, (json.loads(numbers.read_text(encoding="utf-8")) if numbers.exists() else None), tmp_path / "cwd"


def block_value(text, node_id):
    """What the script assigns to out[<node id>]: the right-hand side of the one line that does."""
    found = [line for line in text.split("\n") if line.startswith("out[" + json.dumps(node_id) + "] = ")]
    assert len(found) == 1, found
    return found[0].split(" = ", 1)[1]


# --- the script is a script -----------------------------------------------------------------------------------


def test_the_script_compiles_and_has_the_fixed_parts_in_order():
    spec, ids, t = make_spec()
    text = export.script(spec, MODULES)
    compile(text, "<export>", "exec")
    lines = text.split("\n")
    assert lines[0].startswith("#"), "the script starts with its header comment"
    positions = [text.index(marker) for marker in
                 ("import json", "import sys", "import argparse", "import numpy", "import anndata", "import matplotlib",
                  "def rule(", "DATASET = None", "SPEC = json.loads(", "# TOY-MODULE-A-MARKER", "out = {}",
                  "json.dump(")]
    assert positions == sorted(positions), "the parts come in the order of the design"
    assert "NUMBERS" not in text and "--check" not in text, "no numbers given: no NUMBERS and no --check"


def test_the_header_gives_versions_hash_and_the_class_of_each_node_in_fixed_words():
    spec, ids, t = make_spec()
    text = export.script(spec, MODULES)
    header = text.split("\nimport ", 1)[0]
    assert all(line.startswith("#") for line in header.split("\n") if line)
    assert SHA in header and "0.10.0" in header and "1.0" in header
    assert "# code nodes: 5" in header and "# pseudocode nodes: 2" in header
    per_node = [line for line in header.split("\n") if re.fullmatch(r"# node \d+: (code|pseudocode)", line)]
    assert [line.split(": ")[1] for line in per_node] == ["code", "code", "code", "pseudocode", "pseudocode", "code", "code"]
    for key in ("column", "gene", "level", "title", "other"):
        assert t[key] not in header


def test_the_header_prints_only_what_looks_like_a_version_or_a_hash():
    payload = HOSTILE + " VERTOKEN\n"
    spec, ids, t = make_spec(sha=payload, version=payload, annzarro=payload)
    text = export.script(spec, MODULES)
    compile(text, "<export>", "exec")
    assert "VERTOKEN" not in outside(text)
    assert "import os" not in outside(text)


# --- nothing of a dataset or a document is written into code or a comment -------------------------------------


@pytest.mark.parametrize("payload", PAYLOADS, ids=["system-call", "file-write"])
def test_names_of_the_dataset_and_the_document_appear_nowhere_outside_the_spec_literal(payload):
    spec, ids, t = make_spec(payload)
    text = export.script(spec, MODULES, numbers={ids["color"]: [t["level"]], ids["x"]: [0.0]})
    compile(text, "<export>", "exec")
    spec_lines = [line for line in text.split("\n") if line.startswith("SPEC = json.loads(")]
    assert len(spec_lines) == 1 and spec_lines[0].count("\n") == 0
    assert json.loads(json.loads(spec_lines[0][len("SPEC = json.loads("):-1])) == spec
    rest = outside(text)
    for token in ("COLTOKEN", "GENETOKEN", "LEVELTOKEN", "TITLETOKEN", "OTHERTOKEN", "import os", "os.system",
                  "canary"):
        assert token not in rest, token
    for key, value in t.items():
        for form in (value, repr(value), json.dumps(value)):
            assert form not in rest, (key, form)


def test_a_node_id_appears_in_code_only_as_its_json_literal():
    spec, ids, t = make_spec(prefix=EDGE_ID)
    text = export.script(spec, MODULES)
    compile(text, "<export>", "exec")
    rest = outside(text)
    for node_id in ids.values():
        assert json.dumps(node_id) in rest, "the id is used"
        rest = rest.replace(json.dumps(node_id), "")
    assert "IDTOKEN" not in rest
    assert "é" not in rest and "edge" not in rest


@needs_run
@pytest.mark.parametrize("payload", PAYLOADS, ids=["system-call", "file-write"])
def test_running_the_script_writes_no_file_and_carries_the_hostile_names_as_data(tmp_path, payload):
    spec, ids, t = make_spec(payload)
    write_store(tmp_path / "store.h5ad", t)
    done, numbers, cwd = run(export.script(spec, MODULES), tmp_path, "--numbers", "x", store=tmp_path / "store.h5ad")
    assert done.returncode == 0, done.stderr
    assert sorted(p.name for p in cwd.iterdir()) == [], "the run created a file in its working directory"
    assert numbers[ids["color"]] == sorted([t["level"], "b"])


# --- the script runs ------------------------------------------------------------------------------------------


@needs_run
def test_numbers_hold_what_the_toy_functions_compute(tmp_path):
    spec, ids, t = make_spec()
    x = write_store(tmp_path / "store.h5ad", t)
    done, numbers, _ = run(export.script(spec, MODULES), tmp_path, "--numbers", "x", store=tmp_path / "store.h5ad")
    assert done.returncode == 0, done.stderr
    assert set(numbers) == set(ids.values())
    assert numbers[ids["x"]] == [0.0, 2.0, 4.0, 6.0, 8.0, 10.0]
    assert numbers[ids["y"]] == [float(v) * 3 + 0.5 for v in x[:, 0]], "scale, then offset, in the order of the steps"
    assert numbers[ids["color"]] == sorted([t["level"], "b"])
    assert numbers[ids["draw"]] is None
    assert numbers[ids["dens"]] is None and numbers[ids["size"]] is None


@needs_run
def test_nan_and_the_infinities_are_null_with_a_nonfinite_flag(tmp_path):
    spec, ids, t = make_spec()
    write_store(tmp_path / "store.h5ad", t)
    done, numbers, _ = run(export.script(spec, MODULES), tmp_path, "--numbers", "x", store=tmp_path / "store.h5ad")
    assert done.returncode == 0, done.stderr
    assert numbers[ids["z"]] == [{"value": None, "nonfinite": "nan"}, {"value": None, "nonfinite": "inf"},
                                 {"value": None, "nonfinite": "-inf"}]


@needs_run
def test_check_exits_zero_on_equal_numbers_and_non_zero_on_one_changed_number(tmp_path):
    spec, ids, t = make_spec()
    write_store(tmp_path / "store.h5ad", t)
    store = tmp_path / "store.h5ad"
    _, numbers, _ = run(export.script(spec, MODULES), tmp_path, "--numbers", "x", store=store)
    same = run(export.script(spec, MODULES, numbers=numbers), tmp_path, "--check", store=store)[0]
    assert same.returncode == 0, same.stderr
    changed = copy.deepcopy(numbers)
    changed[ids["x"]][3] += 1.0
    different = run(export.script(spec, MODULES, numbers=changed), tmp_path, "--check", store=store)[0]
    assert different.returncode != 0
    other = copy.deepcopy(numbers)
    other[ids["color"]][0] = "changed"
    assert run(export.script(spec, MODULES, numbers=other), tmp_path, "--check", store=store)[0].returncode != 0


# --- code and pseudocode --------------------------------------------------------------------------------------


def test_a_pseudocode_node_gives_none_its_descendant_too_and_a_sibling_stays_code():
    spec, ids, t = make_spec()
    text = export.script(spec, MODULES)
    assert block_value(text, ids["dens"]) == "None", "no function for toy.density@1"
    assert block_value(text, ids["size"]) == "None", "it reads a pseudocode node"
    for sibling in ("x", "y", "color", "z", "draw"):
        assert block_value(text, ids[sibling]) != "None", sibling


def test_a_node_whose_source_is_a_pseudocode_node_is_pseudocode_too():
    spec, ids, t = make_spec()
    spec["nodes"][ids["size"]]["inputs"] = []
    spec["nodes"][ids["size"]]["source"] = {"node": ids["dens"]}
    text = export.script(spec, MODULES)
    assert block_value(text, ids["size"]) == "None"


def test_pseudocode_steps_are_comments_with_the_rule_id_and_the_registry_math_only():
    spec, ids, t = make_spec()
    spec["rules"]["toy.density@1"]["math"] = "d = smooth(grid)\nimport os  # MATHTOKEN\r\x0b x"
    text = export.script(spec, MODULES)
    compile(text, "<export>", "exec")
    carrying = [line for line in outside(text).split("\n") if "toy.density@1" in line or "MATHTOKEN" in line]
    assert carrying and all(line.startswith("#") for line in carrying), carrying
    assert any("d = smooth(grid)" in line for line in carrying)
    assert not any(line.startswith("import os") for line in text.split("\n"))
    # no look, no source, no node id and no title in the comments
    comments = [line for line in text.split("\n") if line.startswith("#")]
    assert not any(t[key] in line for line in comments for key in ("column", "gene", "title"))


def test_a_module_nothing_needs_is_not_copied():
    spec, ids, t = make_spec()
    spec["nodes"][ids["color"]]["steps"] = [{"rule": "toy.scale@1", "factor": 1.0}]
    del spec["nodes"][ids["z"]]
    spec["order"].remove(ids["z"])
    text = export.script(spec, MODULES)
    assert "TOY-MODULE-B-MARKER" not in text and "TOY-MODULE-A-MARKER" in text


def test_a_module_is_copied_whole_and_once_though_two_functions_of_it_are_used():
    spec, ids, t = make_spec()
    text = export.script(spec, MODULES)
    assert text.count("TOY-MODULE-A-MARKER") == 1 and text.count("TOY-MODULE-B-MARKER") == 1
    assert text.count("def scale(") == 1 and text.count("def offset(") == 1 and text.count("def _helper(") == 1
    assert "from . import rule" not in text and text.count("def rule(") == 1
    assert text.count('@rule("toy.scale", 1)') == 1


def test_an_order_that_names_no_node_or_reads_a_later_node_is_refused():
    spec, ids, t = make_spec()
    broken = copy.deepcopy(spec)
    broken["order"].append("nothing#here")
    with pytest.raises(ValueError):
        export.script(broken, MODULES)
    broken = copy.deepcopy(spec)
    broken["order"].remove(ids["x"])
    broken["order"].append(ids["x"])
    broken["nodes"][ids["y"]]["inputs"] = [ids["x"]]
    with pytest.raises(ValueError):
        export.script(broken, MODULES)


# --- the same bytes, the six modules, the size ----------------------------------------------------------------


def test_the_same_specification_gives_the_same_bytes_twice_and_under_a_reordering_of_its_keys():
    spec, ids, t = make_spec()
    numbers = {ids["x"]: [0.0, 1.5], ids["color"]: ["a"]}
    first = export.script(spec, MODULES, numbers=numbers)
    assert export.script(copy.deepcopy(spec), dict(MODULES), numbers=dict(numbers)) == first
    assert export.script(reorder(spec), dict(reversed(list(MODULES.items()))), numbers=reorder(numbers)) == first
    swapped = copy.deepcopy(spec)
    swapped["order"][0], swapped["order"][1] = swapped["order"][1], swapped["order"][0]
    assert export.script(swapped, MODULES, numbers=numbers) != first, "the order of `order` is not normalised away"


def test_the_script_names_no_module_but_the_six_and_never_the_word_annzarro_outside_the_spec():
    spec, ids, t = make_spec()
    text = export.script(spec, MODULES, numbers={ids["x"]: [1.0]})
    roots = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            roots |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            roots.add((node.module or "<relative>").split(".")[0])
    assert roots == {"json", "sys", "argparse", "numpy", "anndata", "matplotlib"}
    assert "annzarro" not in outside(text).lower()
    assert [line for line in text.split("\n") if line.startswith("# annzarro ")], "the header's version line"


def test_export_py_imports_no_reference_module():
    path = importlib.util.find_spec("annzarro.agent.plotspec.export").origin
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported.append(("." * node.level) + (node.module or ""))
    assert not [name for name in imported if "reference" in name or "annzarro" in name], imported


def test_a_script_over_the_limit_raises_the_named_error_and_one_at_the_limit_does_not(monkeypatch):
    assert export.MAX_SCRIPT_BYTES == 128 * 1024
    spec, ids, t = make_spec()
    size = len(export.script(spec, MODULES).encode("utf-8"))
    monkeypatch.setattr(export, "MAX_SCRIPT_BYTES", size)
    assert len(export.script(spec, MODULES).encode("utf-8")) == size
    monkeypatch.setattr(export, "MAX_SCRIPT_BYTES", size - 1)
    with pytest.raises(export.ExportTooLarge):
        export.script(spec, MODULES)
    monkeypatch.undo()
    big, _, _ = make_spec()
    big["nodes"][ids["draw"]]["look"]["title"] = "x" * (130 * 1024)
    with pytest.raises(export.ExportTooLarge):
        export.script(big, MODULES)
    assert issubclass(export.ExportTooLarge, ValueError)
