"""The export of a plot specification: one Python script from a specification (design-0100-plot-spec.md section 6).

The specifications here are written by hand and the reference modules are two toys: the export takes its modules as
an argument and imports none. The convention a toy follows: a reference function is called as
``function(value, step, inputs)`` with the node's running value, the step's dict and the list of its inputs' values.
"""
import ast
import copy
import functools
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from annzarro.agent.plotspec import export

HOSTILE = '"); import os; os.system("x")  #'
CANARY = '"); open("canary.txt", "w").write("x")  #'
PAYLOADS = [HOSTILE, CANARY]

REPO = Path(__file__).resolve().parents[4]


def require_anndata():
    """The subprocess tests need anndata (the test extra pins it): a skip with its reason, a failure under CI."""
    if importlib.util.find_spec("anndata") is None:
        if os.environ.get("CI"):
            pytest.fail("anndata is missing and CI is set: the subprocess tests of the export did not run")
        pytest.skip("NOT RUN: the exported script reads a store with anndata, and this venv lacks it")


def needs_run(test):
    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        require_anndata()
        return test(*args, **kwargs)
    return wrapper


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
EDGE_ID = 'edge "q" \'s\' é \U0001F600 IDTOKEN'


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
    keep = [line for line in text.split("\n") if not line.startswith(("SPEC = ", "NUMBERS = ", "CLASSES = ", "# annzarro "))]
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
    blocker = tmp_path / "s" / "block_matplotlib.py"
    blocker.write_text("import runpy, sys\nsys.modules['matplotlib'] = None\nsys.argv = sys.argv[1:]\n"
                       "runpy.run_path(sys.argv[0], run_name='__main__')\n", encoding="utf-8")
    argv = [sys.executable, "-I", str(blocker), str(program)] + (["--dataset", str(store)] if store else []) + list(args)
    if "--numbers" in args:
        argv[argv.index("--numbers") + 1] = str(numbers)
    env = {"MPLBACKEND": "Agg", "MPLCONFIGDIR": str(tmp_path / "mpl"), "HOME": str(tmp_path / "home"),
           "PATH": "/usr/bin:/bin"}
    done = subprocess.run(argv, cwd=tmp_path / "cwd", env=env, capture_output=True, text=True, timeout=120)
    return done, (json.loads(numbers.read_text(encoding="utf-8")) if numbers.exists() else None), tmp_path / "cwd"


def block_value(text, node_id):
    """What the script assigns to out[<node id>]: the right-hand side of the one line that does."""
    found = [line for line in text.split("\n") if line.startswith("out[" + ascii(node_id) + "] = ")]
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
                 ("import json", "import sys", "import argparse", "import numpy", "import anndata", "def _pyplot(",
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


def test_a_node_id_appears_in_code_only_as_one_exact_ascii_literal():
    spec, ids, t = make_spec(prefix=EDGE_ID)
    text = export.script(spec, MODULES)
    compile(text, "<export>", "exec")
    rest = outside(text)
    for node_id in ids.values():
        assert ascii(node_id) in rest, "the id is used"
        rest = rest.replace(ascii(node_id), "")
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


# --- review round 1: own names for each module, the numbers path without matplotlib, the checker --------------

MODULE_C = '''import numpy as np
from . import rule

METHODS = ("c",)


def _shared():
    return "C"


def _encode(value):
    return "hijacked"


@rule("toy.use_c", 1)
def use_c(value, step, inputs):
    return [_shared(), METHODS[0], _encode(0)]
'''

MODULE_D = '''import numpy as np
from . import rule

METHODS = ("d",)
out = "not the script's out"
SPEC = "not the script's SPEC"


def _shared():
    return "D"


def _run(node_id):
    return "hijacked"


@rule("toy.use_d", 1)
def use_d(value, step, inputs):
    return [_shared(), METHODS[0], out, SPEC]
'''

MODULE_E = '''import numpy as np
from . import rule

MARK = """multi line string:
second line"""


@rule("toy.text", 1)
def text(value, step, inputs):
    return MARK
'''

MODULE_SUMMARY = '''import numpy as np
from . import rule


@rule("toy.summary", 1)
def summary(value, step, inputs):
    return {"n": 6, "min": 1.0, "max": 3.0}
'''


def tiny_spec(*steps):
    """One node for each (id, rule) with no source and no input: the functions ignore their value."""
    nodes = {name: {"panel": "p", "aspect": "x", "status": "ok", "inputs": [], "source": None,
                    "steps": [{"rule": rule_id}], "look": {}, "not_captured": []} for name, rule_id in steps}
    return {"spec": "annzarro.plot-spec", "version": "1.0", "annzarro": "0.10.0", "document_sha256": SHA,
            "dataset": {"name": "d", "n_obs": 1, "n_var": 1}, "view": {}, "nodes": nodes, "graph": [],
            "order": [name for name, _ in steps], "cycles": [], "rules": {}, "findings": [], "truncated": False}


def test_two_modules_with_the_same_top_level_names_keep_their_own(tmp_path):
    require_anndata()
    modules = {"use_c": (MODULE_C, ["toy.use_c@1"]), "use_d": (MODULE_D, ["toy.use_d@1"])}
    spec = tiny_spec(("c", "toy.use_c@1"), ("d", "toy.use_d@1"))
    text = export.script(spec, modules)
    done, numbers, _ = run(text, tmp_path, "--numbers", "x")
    assert done.returncode == 0, done.stderr
    assert numbers["c"] == ["C", "c", "hijacked"], "its own _shared, METHODS and _encode"
    assert numbers["d"] == ["D", "d", "not the script's out", "not the script's SPEC"]


@needs_run
def test_a_string_over_several_lines_of_a_module_is_carried_unchanged_and_a_module_that_uses_global_is_refused(tmp_path):
    modules = {"text": (MODULE_E, ["toy.text@1"])}
    text = export.script(tiny_spec(("e", "toy.text@1")), modules)
    assert 'multi line string:\nsecond line"""' in text, "the lines of the string are not indented"
    done, numbers, _ = run(text, tmp_path, "--numbers", "x")
    assert done.returncode == 0, done.stderr
    assert numbers["e"] == "multi line string:\nsecond line"
    modules = {"f": ("from . import rule\nX = 1\n\n\n@rule('toy.f', 1)\ndef f(value, step, inputs):\n"
                     "    global X\n    X = 2\n", ["toy.f@1"])}
    with pytest.raises(ValueError):
        export.script(tiny_spec(("f", "toy.f@1")), modules)


def sibling_source(branch, name):
    """A reference module of a sibling lane: from the tree if it is merged, else read from the branch."""
    path = "annzarro/agent/plotspec/reference/%s.py" % name
    if (REPO / path).exists():
        return (REPO / path).read_text(encoding="utf-8")
    for ref in (branch, "origin/" + branch):
        done = subprocess.run(["git", "show", ref + ":" + path], cwd=REPO, capture_output=True, text=True)
        if done.returncode == 0:
            return done.stdout
    pytest.skip("NOT RUN: reference/%s.py is neither in this tree nor on the branch %s of this clone" % (name, branch))


def functions_of(source):
    """{function name: (source, rule ids)} for the top-level functions marked with @rule(id, version)."""
    found = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef):
            ids = ["%s@%s" % (d.args[0].value, d.args[1].value) for d in node.decorator_list
                   if isinstance(d, ast.Call) and getattr(d.func, "id", None) == "rule"]
            if ids:
                found[node.name] = (source, ids)
    return found


def test_the_bins_and_scores_modules_of_the_reference_package_work_in_one_script():
    require_anndata()
    bins = functions_of(sibling_source("local/v0100-m3b-ref-bins", "bins"))
    scores = functions_of(sibling_source("local/v0100-m3b-ref-scores", "scores"))
    bin_rule, score_rule = bins["bin_edges"][1][0], scores["gene_score"][1][0]
    spec = tiny_spec(("b", bin_rule), ("s", score_rule))
    recipe = {"method": "equal_width", "bins": 2}

    def edges(modules):
        ns = {"__name__": "exported"}
        exec(compile(export.script(spec, modules).split("\n_parser = ")[0], "<export>", "exec"), ns)
        return ns["FUNCTIONS"], ns["FUNCTIONS"][bin_rule]([1.0, 2.0, 3.0], recipe)

    functions, together = edges({**bins, **scores})
    assert score_rule in functions
    alone = edges(dict(bins))[1]
    assert repr(together) == repr(alone), "bin_edges gives what it gives from its own module"


def test_the_numbers_path_runs_without_matplotlib_and_a_figure_needs_it_only_without_numbers():
    text = export.script(make_spec()[0], MODULES)
    top_level = [line for line in text.split("\n") if line.startswith(("import matplotlib", "from matplotlib"))]
    assert top_level == [], "matplotlib is imported inside the function that draws"
    assert "def _pyplot(" in text and "if _FIGURES:" in text


_DRAW = """import runpy, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
def show():  # the script ends with show(); on Agg that draws nothing a test can see, so save what it would show
    axes = [ax for number in plt.get_fignums() for ax in plt.figure(number).axes]
    plt.savefig(OUT)
    print("figures=%d points=%d" % (len(plt.get_fignums()), sum(len(c.get_offsets()) for ax in axes for c in ax.collections)))
OUT, SCRIPT = sys.argv[1:3]
plt.show = show
sys.argv = [SCRIPT] + sys.argv[3:]
runpy.run_path(SCRIPT, run_name="__main__")
"""


@needs_run
def test_a_figure_is_drawn_when_no_numbers_are_asked_for(tmp_path):
    if importlib.util.find_spec("matplotlib") is None:
        if os.environ.get("CI"):
            pytest.fail("matplotlib is missing and CI is set: the figure of the exported script was not drawn")
        pytest.skip("NOT RUN: matplotlib is a test-extra pin (constraints/test-toolchain.txt); the integrator installs it into the gate venv")
    spec, ids, t = make_spec()
    write_store(tmp_path / "store.h5ad", t)
    (tmp_path / "s").mkdir(exist_ok=True)
    script = tmp_path / "s" / "figure.py"
    script.write_text(export.script(spec, MODULES), encoding="utf-8")
    (tmp_path / "draw.py").write_text(_DRAW, encoding="utf-8")
    png = tmp_path / "figure.png"
    done = subprocess.run([sys.executable, "-I", str(tmp_path / "draw.py"), str(png), str(script), "--dataset",
                           str(tmp_path / "store.h5ad")], cwd=tmp_path, capture_output=True, text=True, timeout=120,
                          env={"MPLBACKEND": "Agg", "MPLCONFIGDIR": str(tmp_path / "mpl"), "PATH": "/usr/bin:/bin"})
    assert done.returncode == 0, done.stderr
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "no figure was written"
    figures, points = (int(part.split("=")[1]) for part in done.stdout.split())
    assert figures == 1 and points > 0, done.stdout


@needs_run
def test_check_fails_when_it_compared_nothing(tmp_path):
    spec = tiny_spec(("n", "toy.unknown@1"))
    done = run(export.script(spec, {}, numbers={"n": [123.0]}), tmp_path, "--check")[0]
    assert done.returncode == 3, (done.returncode, done.stderr)
    assert "compared 0" in done.stderr
    empty = run(export.script(spec, {}, numbers={}), tmp_path, "--check")[0]
    assert empty.returncode == 3


@needs_run
def test_check_compares_a_float_by_its_class(tmp_path):
    spec, ids, t = make_spec()
    write_store(tmp_path / "store.h5ad", t)
    store = tmp_path / "store.h5ad"
    _, numbers, _ = run(export.script(spec, MODULES), tmp_path, "--numbers", "x", store=store)
    x = ids["x"]

    def exit_code(change, kind):
        moved = copy.deepcopy(numbers)
        moved[x][2] = moved[x][2] * (1 + change)
        classes = {} if kind is None else {x: kind}
        return run(export.script(spec, MODULES, numbers=moved, classes=classes), tmp_path, "--check",
                   store=store)[0].returncode

    assert exit_code(1e-8, None) == 1, "the default class is 1e-9 relative"
    assert exit_code(1e-8, "float32") == 0, "rounded to float32 they are one number"
    assert exit_code(1e-8, "exact") == 1
    assert exit_code(1e-8, "tolerance") == 0
    assert exit_code(1e-3, "tolerance") == 1
    assert exit_code(1e-3, "float32") == 1
    with pytest.raises(ValueError):
        export.script(spec, MODULES, numbers=numbers, classes={x: "loose"})


@needs_run
def test_a_tolerance_summary_of_a_per_cell_array_compares_min_and_max_loosely_and_n_exactly(tmp_path):
    modules = {"summary": (MODULE_SUMMARY, ["toy.summary@1"])}
    spec = tiny_spec(("s", "toy.summary@1"))

    def exit_code(value, kind):
        text = export.script(spec, modules, numbers={"s": value}, classes={"s": kind})
        return run(text, tmp_path, "--check")[0].returncode

    assert exit_code({"n": 6, "min": 1.0 + 1e-8, "max": 3.0}, "tolerance") == 0
    assert exit_code({"n": 6, "min": 1.0 + 1e-8, "max": 3.0}, "float") == 1
    assert exit_code({"n": 7, "min": 1.0, "max": 3.0}, "tolerance") == 1
    assert exit_code({"n": 6, "min": 1.0, "max": 3.0}, "tolerance") == 0


def test_a_rule_id_that_is_not_shaped_like_one_never_reaches_a_comment():
    spec, ids, t = make_spec()
    spec["nodes"][ids["dens"]]["steps"] = [{"rule": "RULETOKEN\nimport os"}, {"rule": "toy.density@1"}]
    text = export.script(spec, MODULES)
    compile(text, "<export>", "exec")
    assert "RULETOKEN" not in outside(text)
    assert "# unknown rule" in text.split("\n") and "# toy.density@1: d = smooth(grid)" in text.split("\n")


def test_a_node_id_that_is_not_a_string_is_refused():
    spec, ids, t = make_spec()
    spec["order"].append(5)
    with pytest.raises(ValueError):
        export.script(spec, MODULES)


@needs_run
def test_a_node_id_outside_the_basic_plane_is_the_key_the_script_uses(tmp_path):
    spec, ids, t = make_spec(prefix=EDGE_ID)
    write_store(tmp_path / "store.h5ad", t)
    done, numbers, _ = run(export.script(spec, MODULES), tmp_path, "--numbers", "x", store=tmp_path / "store.h5ad")
    assert done.returncode == 0, done.stderr
    assert set(numbers) == set(ids.values())
