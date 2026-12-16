"""The export of a plot specification: one Python script, generated from the specification and from nothing else.

``script(spec, modules, numbers=None)`` takes a specification (format version 1, design-0100-plot-spec.md section 3)
and the reference modules the caller offers, and returns the text of a script. This module imports no reference module:
``modules`` maps the name of a reference function to ``(module source text, rule ids)``, and a rule id is the id a
step names (``"color.log10@1"``). A reference function is called as ``function(value, step, inputs)``: the node's
running value (what its source reads, then what the previous step returned), the step's dict from the specification,
and the list of its inputs' values.

A node is code when every rule of its steps has a function, its source can be read and nothing it reads is
pseudocode; otherwise it is pseudocode: its steps become comments (each rule's id and the registry's ``math``) and its
value is None. Each reference module is copied whole into a function of its own in the script, so two modules may
define the same top-level name. A script never carries a string of a dataset or of a document in code or in a comment: names travel in
the ``SPEC`` literal, which ``json.dumps`` writes, and the code reads them by key. What goes into a comment from the
specification is a version, a hash and the registry's words, cleaned to one printable ASCII line.
"""
import ast
import json
import keyword
import re
import textwrap

# Chosen by the design (design-0100-plot-spec.md section 2, the tool's size limits): over this many bytes of text the
# export is cut, and the tool reports ``truncated``.
MAX_SCRIPT_BYTES = 128 * 1024

_VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+-]{0,31}")
_HASH = re.compile(r"[0-9a-f]{1,128}")
# The shape of a rule id (``color.log10@1``); anything else is not copied into a comment.
_RULE_ID = re.compile(r"[A-Za-z0-9_.:-]+@[0-9]+")
# How --check compares a floating-point number (design-0100-plot-spec.md 11.5, M3B-PLAN 5): exactly, after rounding to
# float32, within a relative 1e-9 (the default, chosen by the design), or within 1e-6 (the tolerance class).
_CLASSES = ("exact", "float32", "float", "tolerance")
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


def _pyplot():
    """matplotlib is imported only where a figure is drawn, so the numbers path runs without it."""
    import matplotlib.pyplot as plt
    return plt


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
    figure, axes = _pyplot().subplots()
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


def _equal(a, b, kind):
    """Integers, text and structure exactly; a float by its class: exact, float32, float (1e-9) or tolerance (1e-6)."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[key], b[key], kind) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(p, q, kind) for p, q in zip(a, b))
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if isinstance(a, int) and isinstance(b, int):
            return a == b
        if kind == "exact":
            return a == b
        if kind == "float32":
            return np.float32(a) == np.float32(b)
        return abs(a - b) <= (1e-6 if kind == "tolerance" else 1e-9) * max(abs(a), abs(b))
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
_FIGURES = _args.numbers is None and not {check}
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
    _compared, _skipped, _differ = 0, 0, []
    for _name in sorted(NUMBERS):
        if _name not in out:
            _differ.append(_name)
        elif out[_name] is None:
            _skipped += 1
        else:
            _compared += 1
            if not _equal(_mine[_name], NUMBERS[_name], CLASSES.get(_name, "float")):
                _differ.append(_name)
    for _name in _differ:
        print("differs: " + json.dumps(_name), file=sys.stderr)
    print("compared %d, not computed here %d, differing %d" % (_compared, _skipped, len(_differ)), file=sys.stderr)
    if _differ:
        sys.exit(1)
    if _compared == 0:
        print("Nothing was compared.", file=sys.stderr)
        sys.exit(3)
    sys.exit(0)'''

_SHOW = '''
if _FIGURES:
    _pyplot().show()'''


def _literal(value):
    """A Python string literal of the JSON text of ``value``: ASCII, one line, no raw quote or newline in it."""
    return json.dumps(json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")),
                      ensure_ascii=True)


def _comment(text):
    """One printable ASCII line of any text: whitespace and line breaks of every kind become one space."""
    text = " ".join(str(text).split()).encode("ascii", "backslashreplace").decode("ascii")
    return "".join(ch for ch in text if " " <= ch <= "~")


def _blanked_dump(body):
    """The tree of statements as text, with every docstring emptied (indenting changes a docstring's lines)."""
    tree = ast.Module(body=body, type_ignores=[])
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                first.value.value = ""
    return ast.dump(tree)


def _wrapped(index, body, names):
    """The module's text as the body of a function that returns the functions asked for, so that it has its own names.

    Refused when the indent would change what the module says (a string literal over several lines) or when the
    module binds a script-level name with ``global``."""
    inner = textwrap.indent(body, "    ")
    text = "def _module_%d():\n%s\n    return {%s}\n\n\n_MODULE_%d = _module_%d()" % (
        index, inner.rstrip("\n"), ", ".join("%s: %s" % (json.dumps(n), n) for n in names), index, index)
    original = ast.parse(body)
    if any(isinstance(node, ast.Global) for node in ast.walk(original)):
        raise ValueError("A reference module may not use global.")
    wrapped = ast.parse(text).body[0]
    if _blanked_dump(wrapped.body[:-1]) != _blanked_dump(original.body):
        raise ValueError("A reference module changes when it is indented: no string over several lines.")
    return text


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
        if not isinstance(node_id, str):
            raise ValueError("A node id must be a string.")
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


def classes_for(spec):
    """Stub: no class for any node."""
    return {}


def script(spec, modules, numbers=None, classes=None, adapters=None, limit=MAX_SCRIPT_BYTES):
    """The text of the script for ``spec``.

    ``numbers`` (node id -> value as ``--numbers`` writes it) adds NUMBERS and ``--check``; ``classes`` (node id ->
    one of ``exact``, ``float32``, ``float``, ``tolerance``) says how ``--check`` compares a node's floats, and a
    node it does not name is ``float``.
    """
    classes = {} if classes is None else classes
    if not all(value in _CLASSES for value in classes.values()):
        raise ValueError("A comparison class is one of: " + ", ".join(_CLASSES) + ".")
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
        lines.append("CLASSES = json.loads(%s)" % _literal(classes))
    lines.append(_HELPERS)
    used = {step["rule"] for i in code for step in nodes[i].get("steps") or []}
    needed = {}
    for name in sorted(source_of):
        if any(by_rule[r] == name for r in used):
            needed.setdefault(source_of[name], []).append(name)
    module_of = {}
    for index, (body, names) in enumerate(needed.items(), 1):
        lines += ["", "", _wrapped(index, body, names)]
        module_of.update({name: index for name in names})
    lines += ["", "", "FUNCTIONS = {"]
    lines += ["    %s: _MODULE_%d[%s]," % (json.dumps(r), module_of[by_rule[r]], json.dumps(by_rule[r]))
              for r in sorted(used)]
    lines.append("}")
    lines.append(_ARGUMENTS + (_CHECK_ARGUMENT if numbers is not None else ""))
    lines.append(_PARSE.format(check="_args.check" if numbers is not None else "False"))
    for n, node_id in enumerate(ids, 1):
        literal = ascii(node_id)
        lines.append("# node %d: %s" % (n, kind[node_id]))
        if kind[node_id] == "code":
            lines.append("out[%s] = _run(%s)" % (literal, literal))
            continue
        lines.append("# pseudocode: " + reason[node_id])
        for step in nodes[node_id].get("steps") or []:
            math = (spec.get("rules") or {}).get(step.get("rule"), {}).get("math")
            shown = step.get("rule") if _RULE_ID.fullmatch(str(step.get("rule"))) else "unknown rule"
            lines.append("# " + _comment(shown) + (": " + _comment(math) if math else ""))
        lines.append("out[%s] = None" % literal)
    lines += ["", "# one figure for each plot"]
    draws = ["    _figure(%s)" % ascii(i) for i in ids if nodes[i].get("aspect") == "draw"]
    lines += ["if _FIGURES:"] + draws if draws else []
    lines.append(_NUMBERS_OUT)
    if numbers is not None:
        lines.append(_CHECK_OUT)
    if draws:
        lines.append(_SHOW)
    text = "\n".join(lines).rstrip("\n") + "\n"
    size = len(text.encode("utf-8"))
    if size > MAX_SCRIPT_BYTES:
        raise ExportTooLarge("The script is %d bytes and the limit is %d." % (size, MAX_SCRIPT_BYTES))
    return text
