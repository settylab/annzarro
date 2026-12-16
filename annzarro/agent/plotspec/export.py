"""The export of a plot specification: one Python script, generated from the specification and from nothing else.

``script(spec, modules, numbers=None)`` takes a specification (format version 1, design-0100-plot-spec.md section 3)
and the reference modules the caller offers, and returns the text of a script. This module imports no reference module:
``modules`` maps the name of a reference function to ``(module source text, rule ids)``, and a rule id is the id a
step names (``"color.log10@1"``). A reference function is called as ``function(value, step, inputs)``: the node's
running value (what its source reads, then what the previous step returned), the step's dict from the specification,
and the list of its inputs' values.

A node is code when every rule of its steps has a function, its source can be read and nothing it reads is
pseudocode; otherwise it is pseudocode: its steps become comments (each rule's id and the registry's ``math``) and its
value is None. A script never carries a string of a dataset or of a document in code or in a comment: names travel in
the ``SPEC`` literal, which ``json.dumps`` writes, and the code reads them by key. What goes into a comment from the
specification is a version, a hash and the registry's words, cleaned to one printable ASCII line.
"""
import ast
import json
import keyword
import re

# Chosen by the design (design-0100-plot-spec.md section 2, the tool's size limits): over this many bytes of text the
# export is cut, and the tool reports ``truncated``.
MAX_SCRIPT_BYTES = 128 * 1024

_VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+-]{0,31}")
_HASH = re.compile(r"[0-9a-f]{1,128}")
_RELATIVE_RULE_IMPORT = re.compile(r"^from \. import rule[ \t]*$", re.MULTILINE)
# What the script's reader can read from a store (the other slots make a node pseudocode).
_SLOTS = ("obs", "var", "X", "layer", "obsm")


class ExportTooLarge(ValueError):
    """The script would be longer than ``MAX_SCRIPT_BYTES``; the tool lane reports this as ``truncated``."""


_PREAMBLE = '''import json
import sys
import argparse
import numpy as np
import anndata
import matplotlib
import matplotlib.pyplot as plt


def rule(rule_id, version):
    """Marks a reference function with its rule; the marker does nothing in this script."""
    def mark(function):
        return function
    return mark


DATASET = None'''

_HELPERS = '''

_STORE = []


def _adata():
    if not _STORE:
        if DATASET is None:
            sys.exit("Set DATASET to the path of the dataset, or pass --dataset PATH.")
        opener = anndata.read_zarr if str(DATASET).endswith(".zarr") else anndata.read_h5ad
        _STORE.append(opener(DATASET))
    return _STORE[0]


def _read_source(source):
    adata = _adata()
    slot, column = source["slot"], source.get("column")
    if slot == "obs":
        return np.asarray(adata.obs[column])
    if slot == "var":
        return np.asarray(adata.var[column])
    if slot == "obsm":
        matrix = np.asarray(adata.obsm[source["key"]])
        return matrix if column is None else matrix[:, int(column)]
    key = source.get("key")
    matrix = adata.X if slot == "X" or key in (None, "X") else adata.layers[key]
    if source.get("axis") == "var":
        part = matrix[adata.obs_names.get_loc(column), :]
    else:
        part = matrix[:, adata.var_names.get_loc(column)]
    if hasattr(part, "toarray"):
        part = part.toarray()
    return np.asarray(part).reshape(-1)


def _start(node):
    source = node.get("source")
    if not source:
        return None
    if "node" in source:
        return out[source["node"]]
    return _read_source(source)


def _run(node_id):
    node = SPEC["nodes"][node_id]
    value = _start(node)
    inputs = [out[name] for name in node.get("inputs") or []]
    for step in node.get("steps") or []:
        value = FUNCTIONS[step["rule"]](value, step, inputs)
    return value


def _figure(node_id):
    node = SPEC["nodes"][node_id]
    by_aspect = {SPEC["nodes"][name].get("aspect"): out[name] for name in node.get("inputs") or []}
    figure, axes = plt.subplots()
    x, y, color = by_aspect.get("x"), by_aspect.get("y"), by_aspect.get("color")
    if x is not None and y is not None:
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        color = None if color is None else np.asarray(color)
        if color is not None and (color.dtype.kind not in "fiu" or color.shape != x.shape):
            color = None
        axes.scatter(x, y, c=color, s=8)
    axes.set_title(str((node.get("look") or {}).get("title", "")))


def _encode(value):
    """JSON-ready numbers: arrays as lists; NaN and the infinities as null with a "nonfinite" flag."""
    if isinstance(value, np.ndarray):
        return [_encode(item) for item in value.tolist()]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and value != value:
        return {"value": None, "nonfinite": "nan"}
    if isinstance(value, float) and value in (float("inf"), float("-inf")):
        return {"value": None, "nonfinite": "inf" if value > 0 else "-inf"}
    if isinstance(value, dict):
        return {str(key): _encode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(item) for item in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise TypeError("A value of type " + type(value).__name__ + " has no JSON form.")


def _equal(a, b):
    """Integers, text and structure exactly; floats within a relative 1e-9 (chosen, as the design's 11.5)."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[key], b[key]) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(p, q) for p, q in zip(a, b))
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if isinstance(a, int) and isinstance(b, int):
            return a == b
        return abs(a - b) <= 1e-9 * max(abs(a), abs(b))
    return a == b'''

_ARGUMENTS = '''

_parser = argparse.ArgumentParser(description="Recomputes what a plot shows, from the dataset.")
_parser.add_argument("--dataset", help="path of the dataset (sets DATASET)")
_parser.add_argument("--numbers", metavar="FILE", help="write every node's value to FILE as JSON")'''

_CHECK_ARGUMENT = '''
_parser.add_argument("--check", action="store_true", help="compare the values with the numbers of the header and exit 1 on a difference")'''

_PARSE = '''
_args = _parser.parse_args()
if _args.dataset is not None:
    DATASET = _args.dataset
if _args.numbers is not None or {check}:
    matplotlib.use("Agg")
out = {{}}
'''

_NUMBERS_OUT = '''
if _args.numbers is not None:
    with open(_args.numbers, "w", encoding="utf-8") as _handle:
        json.dump({name: _encode(value) for name, value in out.items()}, _handle, sort_keys=True, allow_nan=False)
        _handle.write("\\n")'''

_CHECK_OUT = '''
if _args.check:
    _mine = {name: _encode(value) for name, value in out.items()}
    _differ = [name for name in sorted(NUMBERS) if name not in out
               or (out[name] is not None and not _equal(_mine[name], NUMBERS[name]))]
    for _name in _differ:
        print("differs: " + json.dumps(_name), file=sys.stderr)
    sys.exit(1 if _differ else 0)'''

_SHOW = '''
if _args.numbers is None{no_check}:
    plt.show()'''


def _literal(value):
    """A Python string literal of the JSON text of ``value``: ASCII, one line, no raw quote or newline in it."""
    return json.dumps(json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")),
                      ensure_ascii=True)


def _comment(text):
    """One printable ASCII line of any text: whitespace and line breaks of every kind become one space."""
    text = " ".join(str(text).split()).encode("ascii", "backslashreplace").decode("ascii")
    return "".join(ch for ch in text if " " <= ch <= "~")


def _checked_modules(modules):
    """(rule id -> function name, function name -> module source with its marker import taken off)."""
    by_rule, source_of = {}, {}
    for name, (text, rule_ids) in sorted(modules.items()):
        if not (isinstance(name, str) and name.isidentifier() and not keyword.iskeyword(name)):
            raise ValueError("A reference function name must be an identifier.")
        body = _RELATIVE_RULE_IMPORT.sub("", text)
        tree = ast.parse(body)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level:
                raise ValueError("A reference module may import no other module of the package.")
        if not any(isinstance(n, ast.FunctionDef) and n.name == name for n in tree.body):
            raise ValueError("The reference module has no function of the name it is given under.")
        source_of[name] = body.rstrip("\n") + "\n"
        for rule_id in rule_ids:
            if by_rule.setdefault(rule_id, name) != name:
                raise ValueError("Two reference functions serve one rule.")
    return by_rule, source_of


def _classify(spec, by_rule):
    """The unique ids of ``order``, and for each whether it is code (with the reason when it is not)."""
    nodes, kind, reason, ids = spec["nodes"], {}, {}, []
    for node_id in spec["order"]:
        if node_id in kind:
            continue
        if node_id not in nodes:
            raise ValueError("The order names a node the specification does not have.")
        node = nodes[node_id]
        source = node.get("source") or {}
        reads = list(node.get("inputs") or [])
        if "node" in source:
            reads.append(source["node"])
        for name in reads:
            if name not in kind:
                raise ValueError("A node reads one that does not come before it in the order.")
        why = None
        if any(kind[name] == "pseudocode" for name in reads):
            why = "it reads a pseudocode node"
        elif any(step.get("rule") not in by_rule for step in node.get("steps") or []):
            why = "a rule of it has no reference function"
        elif source and "node" not in source and source.get("slot") not in _SLOTS:
            why = "its source cannot be read here"
        kind[node_id] = "code" if why is None else "pseudocode"
        reason[node_id] = why
        ids.append(node_id)
    return ids, kind, reason


def script(spec, modules, numbers=None):
    """The text of the script for ``spec``; ``numbers`` (node id -> encoded value) adds NUMBERS and ``--check``."""
    by_rule, source_of = _checked_modules(modules)
    ids, kind, reason = _classify(spec, by_rule)
    nodes = spec["nodes"]
    version = spec.get("annzarro") if _VERSION.fullmatch(str(spec.get("annzarro"))) else "unknown"
    format_version = spec.get("version") if _VERSION.fullmatch(str(spec.get("version"))) else "unknown"
    sha = spec.get("document_sha256") if _HASH.fullmatch(str(spec.get("document_sha256"))) else "unknown"
    code = [i for i in ids if kind[i] == "code"]
    lines = [
        "# A plot, recomputed from its specification. Python 3 with numpy, anndata and matplotlib.",
        "# annzarro %s, plot specification format %s" % (version, format_version),
        "# document hash: " + sha,
        "# code nodes: %d" % len(code),
        "# pseudocode nodes: %d" % (len(ids) - len(code)),
    ]
    lines += ["# node %d: %s" % (n, kind[i]) for n, i in enumerate(ids, 1)]
    lines += ["# Set DATASET below or pass --dataset PATH; --numbers FILE writes every value as JSON.", ""]
    lines.append(_PREAMBLE)
    lines.append("SPEC = json.loads(%s)" % _literal(spec))
    if numbers is not None:
        lines.append("NUMBERS = json.loads(%s)" % _literal(numbers))
    lines.append(_HELPERS)
    used = {step["rule"] for i in code for step in nodes[i].get("steps") or []}
    emitted, seen = [], set()
    for name in sorted(source_of):
        if source_of[name] not in seen and any(by_rule[r] == name for r in used):
            seen.add(source_of[name])
            emitted.append(source_of[name])
    for text in emitted:
        lines += ["", "", text.rstrip("\n")]
    lines += ["", "", "FUNCTIONS = {"]
    lines += ["    %s: %s," % (json.dumps(r), by_rule[r]) for r in sorted(used)]
    lines.append("}")
    lines.append(_ARGUMENTS + (_CHECK_ARGUMENT if numbers is not None else ""))
    lines.append(_PARSE.format(check="_args.check" if numbers is not None else "False"))
    for n, node_id in enumerate(ids, 1):
        literal = json.dumps(node_id)
        lines.append("# node %d: %s" % (n, kind[node_id]))
        if kind[node_id] == "code":
            lines.append("out[%s] = _run(%s)" % (literal, literal))
            continue
        lines.append("# pseudocode: " + reason[node_id])
        for step in nodes[node_id].get("steps") or []:
            math = (spec.get("rules") or {}).get(step.get("rule"), {}).get("math")
            lines.append("# " + _comment(step.get("rule")) + (": " + _comment(math) if math else ""))
        lines.append("out[%s] = None" % literal)
    lines += ["", "# one figure for each plot"]
    lines += ["_figure(%s)" % json.dumps(i) for i in ids if nodes[i].get("aspect") == "draw"]
    lines.append(_NUMBERS_OUT)
    if numbers is not None:
        lines.append(_CHECK_OUT)
    lines.append(_SHOW.format(no_check="" if numbers is None else " and not _args.check"))
    text = "\n".join(lines).rstrip("\n") + "\n"
    size = len(text.encode("utf-8"))
    if size > MAX_SCRIPT_BYTES:
        raise ExportTooLarge("The script is %d bytes and the limit is %d." % (size, MAX_SCRIPT_BYTES))
    return text
