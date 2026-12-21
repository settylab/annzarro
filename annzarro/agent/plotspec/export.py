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

The join with the references (M3B-PLAN lane 12). A reference function has its own signature, so a rule is called through an
adapter: ``script(..., adapters=...)`` takes adapter modules (``{name: source text}``). An adapter module is plain Python (numpy and
the standard library, no import of the package) that holds ``NEEDS``, a literal dict from a rule id to the tuple of input aspects the rule
needs, and ``ADAPTERS``, a dict from the same rule ids to ``adapter(function, value, step, inputs, ctx)``. ``function`` is the rule's
reference function; ``ctx`` holds ``node`` (the node's dict), ``aspects`` and ``flows`` (the aspect and the flow of each input), ``row_input``
(the index of the input that gives the node's rows, or None), ``rows`` (the rows the node works on, found through its inputs when
none of them is a row input: an int64 array or None), ``refs`` (every top-level function of the reference module, by name),
``read_source`` (a function: a node's source, as the dict of the specification, read over every cell of the dataset) and ``spec``. An adapter maps what the node holds to the arguments of the function and the result back; it adds no arithmetic of its own, and it
returns None where the inputs do not fit (the node's value is then not computed here). A ``NEEDS`` entry that starts with ``@`` is no input
but what a node with no source starts from: ``"@var_names"`` (the dataset's variable names) or ``"@matrix"`` (its expression matrix, dense, of
the layer the step's ``input`` names; ``X`` by default); it applies to the first step of the node.

Node status. Only ``ok`` nodes are in ``order``; a node that is ``unresolved``, ``blocked`` or ``cyclic`` is written after them as a stated
stop (a comment in fixed words and ``out[...] = None``), never as code. The view's own nodes (``view#subset``, ``view#focus.gene``,
``view#focus.cell``) are in ``order`` but not in ``nodes``: they are made from ``spec["view"]`` and carried in the ``VIRTUAL`` literal.
"""
import ast
import functools
import io
import json
import keyword
import re
import tokenize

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
# What the script's reader can read from a store (the other slots make a node pseudocode).
_SLOTS = ("obs", "var", "X", "layer", "obsm", "rows", "view")
# The words of a stop, one for each status that is not ok (fixed words: a document never reaches a comment).
_STOPS = {"unresolved": "a source of it is missing", "blocked": "it is computed from a node that is not computed",
          "cyclic": "it lies on a loop of references"}
# The nodes of the view itself.
_VIEW_NODES = {"view#subset": "subset", "view#focus.gene": "focus.gene", "view#focus.cell": "focus.cell"}
_STARTS = ("@var_names", "@matrix")
_PRODUCT_WORD = re.compile(r"annzarro", re.IGNORECASE)


class ExportTooLarge(ValueError):
    """The script would be longer than ``MAX_SCRIPT_BYTES``; the tool lane reports this as ``truncated``."""


class ExportRefused(ValueError):
    """The specification holds something the script cannot carry; ``key`` is where (``nodes/p#x/steps/0/bins/2``), or None."""

    def __init__(self, message, key=None):
        super().__init__(message if key is None else "%s (at %s)" % (message, key))
        self.key = key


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


class _Tagged(np.ndarray):
    """A column with what the page knows of it besides its values: ``categories`` (an obs category's levels) and ``shown`` (the column over
    every cell the view shows, before any table cut: the page classifies a colour as numbers or categories over that array)."""
    categories = None
    shown = None

    def __array_finalize__(self, obj):
        self.categories = getattr(obj, "categories", None)
        self.shown = getattr(obj, "shown", None)


def _read_source(source):
    slot, column = source["slot"], source.get("column")
    if slot == "view":
        return SPEC["view"][source["key"]][column]
    adata = _adata()
    if slot == "rows":
        return np.arange(adata.n_obs)
    if slot == "var_names":
        return np.asarray(adata.var_names)
    if slot == "matrix":
        matrix = adata.X if column in (None, "X") else adata.layers[column]
        return np.asarray(matrix.toarray() if hasattr(matrix, "toarray") else matrix)
    if slot in ("obs", "var"):
        name = source.get("key") if column is None else column         # the builder names an obs column by ``key``, the toy specifications by ``column``
        column = (adata.obs if slot == "obs" else adata.var)[name]
        cats = getattr(getattr(column, "cat", None), "categories", None)
        if cats is None:
            values = np.asarray(column)
            if values.dtype.kind == "O" and column.isna().any():
                values = values.copy()
                values[column.isna().to_numpy()] = None             # a nullable column's missing value is no JSON value
            return values
        tagged = np.asarray(column).view(_Tagged)
        tagged.categories = cats.tolist()
        return tagged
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


# The aspects whose value is a list of row indices: a source node reads only those rows (the last of its inputs that is one).
_ROW_ASPECTS = ("subset", "rows", "filter")
_NODES = dict(SPEC["nodes"], **VIRTUAL)
_CTX = {}
_FAILED = {}
_UNSET = object()          # the rows of a node that are not computed: not "every cell" (that is None), and the node is a stop
# the nodes of a Cell Plot that the page draws in large-plot mode above LARGE["points"] shown cells: it takes no table filter and ranges over every cell
_LARGE_ASPECTS = ("rows", "color", "mask", "colorScale", "draw")


def _aspect_base(name):
    return str(_NODES[name].get("aspect", "")).split(":")[0]


def _keeps_every_point(name):
    """True for a plot's ``rows`` node of a table filter that does not remove the other points (removeNonTableEntries off).

    Its rows colour the table's points; the page still draws every other point, grey, so it gives no rows to the nodes that read it."""
    node = _NODES[name]
    if _aspect_base(name) != "rows":
        return False
    return any(str(step.get("rule", "")).split("@")[0] == "table.filter" and step.get("conditions") is None and step.get("remove") is False
               for step in node.get("steps") or [])


def _row_inputs(node):
    """The indexes, among the node's inputs, of those that give its rows: the ones whose aspect holds row indices."""
    return [i for i, name in enumerate(node.get("inputs") or [])
            if _aspect_base(name) in _ROW_ASPECTS and not _keeps_every_point(name)]


def _row_input(node):
    """The index of the input that gives the node's rows: the last of its row inputs."""
    found = _row_inputs(node)
    return found[-1] if found else None


def _rows_in(node_id):
    """The rows a node works on: what its row input holds, else what the first of its inputs works on, else the view's subset.

    None when no row applies (every cell); ``_UNSET`` when they are not computed (a row input, or the subset, that has no value;
    with several row inputs, any one of them without a value)."""
    node = _NODES[node_id]
    names = node.get("inputs") or []
    at = _row_input(node)
    if at is not None:
        if any(out[names[i]] is None for i in _row_inputs(node)):
            return _UNSET
        return out[names[at]]
    for name in names:
        if _keeps_every_point(name):
            continue
        rows = _rows_in(name)
        if rows is not None:
            return rows
    if node_id == "view#subset" or "view#subset" not in out:
        return None
    return _UNSET if out["view#subset"] is None else out["view#subset"]        # everything a view shows is within its subset


def _cut(value, theirs, mine):
    """``value`` (a per-cell array, or a grouping or factor with ``codes``, over the dataset rows ``theirs``) on the rows ``mine``.

    Unchanged when it is no per-cell value or the rows are the same; a row of ``mine`` that ``theirs`` lacks is an error."""
    codes = value["codes"] if isinstance(value, dict) and "codes" in value else value
    if theirs is None or mine is None or theirs is _UNSET or mine is _UNSET or not isinstance(codes, np.ndarray) or codes.ndim < 1 or codes.shape[0] != len(theirs):
        return value
    theirs, mine = np.asarray(theirs, dtype=np.int64), np.asarray(mine, dtype=np.int64)
    if theirs.shape == mine.shape and np.array_equal(theirs, mine):
        return value
    order = np.argsort(theirs, kind="stable")
    ranked = theirs[order]
    at = np.clip(np.searchsorted(ranked, mine), 0, max(ranked.size - 1, 0))
    if not ranked.size or not np.array_equal(ranked[at], mine):
        raise ValueError("a row of the node is not among the rows of its input")
    cut = codes[order[at]]
    return dict(value, codes=cut) if codes is not value else cut


def _aligned(node_id, inputs):
    """The inputs of a node with every per-cell one on the node's own rows (a plot's x and y are over the subset, its colour over the table's rows)."""
    names = _NODES[node_id].get("inputs") or []
    mine = _rows_in(node_id)
    return [value if _aspect_base(name) in _ROW_ASPECTS else _cut(value, _rows_in(name), mine) for name, value in zip(names, inputs)]


class GroupKeyNotCarried(Exception):
    """A group key whose page id (``g:`` and the key's JSON) this script cannot write as the page does."""


def _group_level_id(key):
    """The id of a group as a level of a grouping built on it: ``g:`` and ``JSON.stringify(key)`` (level-id.js groupLevelId; the product's
    ``group_key_json``). ``json.dumps`` writes the same text for a list of strings with no lone surrogate (control characters are escaped alike, checked
    with node), which is all this writes; any other key is the stop ``GroupKeyNotCarried``, and no id is guessed."""
    if not isinstance(key, (list, tuple)) or not all(
            isinstance(k, str) and not any(0xD800 <= ord(c) <= 0xDFFF for c in k) for k in key):
        raise GroupKeyNotCarried("a group key with a lone surrogate or a non-text entry has no id here")
    return "g:" + json.dumps(list(key), separators=(",", ":"), ensure_ascii=False)


def _carry(node_id, inputs):
    """The value of a node that has no source and no step: its first input that is no row input (inputs are already on its rows).

    A grouping (``groups`` and ``codes``) is carried as a factor (``codes`` and ``levels``)."""
    node = _NODES[node_id]
    if _aspect_base(node_id) == "draw":
        return None                                  # a draw node is made by its steps; with none there is nothing to show
    row_input = _row_input(node)
    for i, name in enumerate(node.get("inputs") or []):
        if i == row_input or _aspect_base(name) in _ROW_ASPECTS or inputs[i] is None:
            continue
        value = inputs[i]
        if isinstance(value, dict) and "codes" in value and "groups" in value:
            value = {"codes": value["codes"], "levels": [_group_level_id(k) for k in value["keys"]], "shown": value.get("shown")}
        return value
    return None


def _flow_of(node_id, name):
    for start, end, flow in SPEC.get("graph") or []:
        if start == name and end == node_id:
            return flow
    return None


def _start(node, inputs, row_input):
    source = node.get("source")
    if not source:
        steps = node.get("steps") or []
        token = STARTS.get(steps[0]["rule"]) if steps else None
        if token == "@var_names":
            return _read_source({"slot": "var_names"})
        if token == "@matrix":
            return _read_source({"slot": "matrix", "column": steps[0].get("input")})
        return None
    if "node" in source:
        return out[source["node"]]
    value = _read_source(source)
    if (str(node.get("aspect")).split(":")[0] in ("x", "y", "z", "color", "column") and isinstance(value, np.ndarray) and value.dtype.kind == "f"
            and getattr(value, "categories", None) is None):
        value = np.where(np.isfinite(value), value, np.nan)            # the page holds a number that is not finite as missing (wire.js toPlainArray)
    per_cell = source["slot"] in ("obs", "obsm") or (source["slot"] in ("X", "layer") and source.get("axis") != "var")
    if source["slot"] in ("obs", "var") and isinstance(value, np.ndarray) and value.ndim == 1 and getattr(value, "categories", None) is None:
        subset = out.get("view#subset") if source["slot"] == "obs" else None
        value = value.view(_Tagged)                  # only an obs or var colour is read by the page's inferValueType, over every shown cell
        value.shown = np.asarray(value if subset is None else value[np.asarray(subset, dtype=np.int64)])   # (a table cut below removes cells)
    if row_input is None and per_cell and any(_keeps_every_point(name) for name in node.get("inputs") or []):
        rows = _CTX["rows"]                          # the table keeps every point: the colour is over the view's rows, not the table's
        value = value if rows is None else value[np.asarray(rows, dtype=np.int64)]
    elif row_input is not None and per_cell:
        rows = inputs[row_input]
        value = None if rows is None else value[np.asarray(rows, dtype=np.int64)]
    return value


def _bind(adapter, refs, name):
    """FUNCTIONS' entry of a rule with an adapter: ``function(value, step, inputs)`` as the export calls it."""
    function = refs[name]

    def call(value, step, inputs):
        return adapter(function, value, step, inputs, dict(_CTX, refs=refs))
    return call


def _needs_no_rows(node):
    """A node of a gene list or of the view's focus works on no cell: unset rows do not stop it."""
    source = node.get("source") or {}
    if source:
        return source.get("slot") in ("view", "var", "var_names")
    steps = node.get("steps") or []
    return bool(steps) and STARTS.get(steps[0]["rule"]) == "@var_names"


def _run(node_id):
    """The value of a node, None when it is not computed; a node of code with no value says why (``_FAILED``)."""
    value = _compute(node_id)
    node = _NODES[node_id]
    if value is None and node_id not in _FAILED and not (_aspect_base(node_id) == "draw" and not node.get("steps")):
        if (node.get("source") or {}).get("slot") == "view":
            _FAILED[node_id] = "no focus is set"
        else:
            blocked = [n for n in node.get("inputs") or [] if n in _FAILED]
            _FAILED[node_id] = (_CTX.get("quiet") or [("after " + _FAILED[blocked[0]]).replace("after after ", "after ").replace("after no value", "no value") if blocked else "no value"])[0]            # an adapter that gives None by design says why
    return value


def _large_below(node_id, seen=()):
    """The reason (above the large-plot line) when a node this one reads stopped for it, else None: its rows are not computed because of that."""
    for name in _NODES[node_id].get("inputs") or []:
        if _FAILED.get(name) == "above the large-plot line":
            return _FAILED[name]
        if name not in seen and name in _NODES:
            found = _large_below(name, seen + (node_id,))
            if found:
                return found
    return None


def _compute(node_id):
    node = _NODES[node_id]
    names = node.get("inputs") or []
    row_input = _row_input(node)
    rows = _rows_in(node_id)
    if rows is _UNSET:
        if not _needs_no_rows(node):
            _FAILED[node_id] = _large_below(node_id) or "rows not computed"
            return None
        rows = None
    if node.get("panel") in LARGE["panels"] and _aspect_base(node_id) in _LARGE_ASPECTS and LARGE["points"] is not None:
        cells = out["view#subset"] if "view#subset" in out else None          # the page counts the view's cells, not the table's rows
        if "view#subset" in out and cells is None:
            _FAILED[node_id] = "rows not computed"
            return None
        if (len(cells) if cells is not None else _adata().n_obs) > LARGE["points"]:
            _FAILED[node_id] = "above the large-plot line"
            return None
    _CTX.clear()
    _CTX.update(node=node, node_id=node_id, spec=SPEC, row_input=row_input, rows=rows, read_source=_read_source, quiet=[], limits=LIMITS,
                aspects=[str(_NODES[name].get("aspect", "")) for name in names],
                flows=[_flow_of(node_id, name) for name in names])
    try:
        inputs = _aligned(node_id, [out[name] for name in names])
        value = _start(node, inputs, row_input)
        if not node.get("source") and not node.get("steps"):
            if _aspect_base(node_id) == "score":
                _FAILED[node_id] = "its method names no scoring rule"
                return None
            value = _carry(node_id, inputs)
        if (node.get("source") or STARTS.get((node.get("steps") or [{}])[0].get("rule"))) and value is None:
            return None
        for step in node.get("steps") or []:
            value = FUNCTIONS[step["rule"]](value, step, inputs)
            if value is None:
                return None
        return value
    except Exception as error:
        if _args.strict:
            raise
        _FAILED[node_id] = type(error).__name__
        return None


def _figure(node_id):
    node = _NODES[node_id]
    by_aspect = {_NODES[name].get("aspect"): out[name] for name in node.get("inputs") or []}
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
_parser.add_argument("--numbers", metavar="FILE", help="write every node's value to FILE as JSON")
_parser.add_argument("--strict", action="store_true", help="stop at the first node that fails instead of leaving its value out")'''

_CHECK_ARGUMENT = '''
_parser.add_argument("--check", action="store_true", help="compare the values with the numbers of the header and exit 1 on a difference")'''

_PARSE = '''
_args = _parser.parse_args()
if _args.dataset is not None:
    DATASET = _args.dataset
_FIGURES = _args.numbers is None and not {check}
out = {{}}
'''

_FAILURES_OUT = '''
for _name in sorted(_FAILED):
    print("not computed: " + json.dumps(_name) + " (" + _FAILED[_name] + ")", file=sys.stderr)'''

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


def _non_finite(value, path=""):
    """The path of the first NaN or infinity in ``value`` (keys joined by ``/``), or None."""
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return path or "/"
    if isinstance(value, dict):
        for key in sorted(value, key=str):
            found = _non_finite(value[key], path + "/" + str(key).replace("~", "~0").replace("/", "~1"))
            if found:
                return found
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            found = _non_finite(item, "%s/%d" % (path, i))
            if found:
                return found
    return None


def _literal(value):
    """A Python string literal of the JSON text of ``value``: ASCII, one line, no raw quote or newline in it.

    A NaN or an infinity has no JSON form: ``ExportRefused`` names its key."""
    try:
        text = json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    except ValueError:
        where = _non_finite(value)
        raise ExportRefused("A number in the specification is not finite", _comment(where) if where else None) from None
    return json.dumps(text, ensure_ascii=True)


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


def _indented(body):
    """``body`` indented by four spaces, except the lines that begin inside a string over several lines (they hold the string's own text)."""
    inside, f_open = set(), []
    for token in tokenize.generate_tokens(io.StringIO(body).readline):
        if token.type == tokenize.STRING:
            inside.update(range(token.start[0] + 1, token.end[0] + 1))
        elif token.type == getattr(tokenize, "FSTRING_START", -1):
            f_open.append(token.start[0])
        elif token.type == getattr(tokenize, "FSTRING_END", -1):
            inside.update(range(f_open.pop() + 1, token.end[0] + 1))
    lines = body.split("\n")          # not splitlines(): a form feed or U+2028 in a docstring is a line break to it and none to the tokenizer
    return "\n".join(line if number in inside or not line.strip() else "    " + line for number, line in enumerate(lines, 1))


def _is_marker(decorator):
    """The decorator ``@rule(...)``: the marker of a reference function, which does nothing in the script."""
    return isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Name) and decorator.func.id == "rule"


def _effects_when_defined(node, hooked):
    """True when making this definition may change another name: a call (or walrus) in a default argument, or in a class's bases, or any statement
    in a class body that is not a docstring, ``pass``, a method or a plain assignment; a class made with a metaclass or from a class that
    defines ``__init_subclass__``. ``hooked`` receives the names of the classes that define the hook, or derive from one that does."""
    def calls(tree):
        return any(isinstance(n, (ast.Call, ast.NamedExpr, ast.Await, ast.Yield, ast.YieldFrom)) for n in ast.walk(tree))

    def function(f):
        defaults = list(f.args.defaults) + [d for d in f.args.kw_defaults if d is not None]
        annotations = [a.annotation for a in f.args.posonlyargs + f.args.args + f.args.kwonlyargs + [f.args.vararg, f.args.kwarg] if a is not None and a.annotation]
        return any(calls(d) for d in defaults + annotations + ([f.returns] if f.returns else []))

    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return function(node)
    if any(calls(b) for b in node.bases) or node.keywords:
        return True
    effects = any(isinstance(b, ast.Name) and b.id in hooked for b in node.bases)
    for statement in node.body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            effects = effects or function(statement)
            if statement.name == "__init_subclass__":
                hooked.add(node.name)
        elif isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant) and isinstance(statement.value.value, str) or isinstance(statement, ast.Pass):
            continue
        elif isinstance(statement, (ast.Assign, ast.AnnAssign)) and not calls(statement) and not any(
                isinstance(t, (ast.Subscript, ast.Attribute)) for t in ast.walk(statement) if isinstance(getattr(t, "ctx", None), ast.Store)):
            continue
        else:
            effects = True
    if any(isinstance(b, ast.Name) and b.id in hooked for b in node.bases):
        hooked.add(node.name)
    return effects


def _pruned(body, roots):
    """``body`` without the top-level functions, classes and assignments that nothing reachable from ``roots`` uses.

    Imports and any other statement stay; the module's docstring goes (the functions keep theirs). A module is copied with what its used functions reach, not whole: the whole of the
    reference package is over the script's size limit (M3B-PLAN section 5 said whole modules so that a function may call its own helpers;
    it still may). Dropped code leaves the comment lines directly above it with it."""
    tree = ast.parse(body)
    stmts = tree.body
    defined, uses, keep, hooked = {}, [], set(), set()
    for i, node in enumerate(stmts):
        names = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
            if _effects_when_defined(node, hooked):
                keep.add(i)                                  # making it may change another name (a default's call, a class body, a hook)
            if any(not _is_marker(d) for d in node.decorator_list):
                keep.add(i)                                  # a decorator may register the function where nothing names it
        elif isinstance(node, ast.Assign):
            names = [n.id for target in node.targets for n in ast.walk(target) if isinstance(n, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        else:
            keep.add(i)
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None and any(isinstance(n, (ast.Call, ast.NamedExpr)) for n in ast.walk(node.value)):
            keep.add(i)                                      # a call (or a walrus) may change what another name holds
        if isinstance(node, ast.Assign) and any(isinstance(t, (ast.Subscript, ast.Attribute)) for target in node.targets for t in ast.walk(target)):
            keep.add(i)                                      # an item or attribute assignment may change what an alias of another name holds
        if isinstance(node, ast.AnnAssign) and not isinstance(node.target, ast.Name):
            keep.add(i)
        for name in names:
            defined.setdefault(name, []).append(i)
        uses.append({n.id for n in ast.walk(node) if isinstance(n, ast.Name)})
    first_is_doc = bool(stmts) and isinstance(stmts[0], ast.Expr) and isinstance(stmts[0].value, ast.Constant) and isinstance(stmts[0].value.value, str)
    keep.discard(0) if first_is_doc else None                       # the module's own docstring: prose for the repository, and size for a script
    for name in roots:
        keep.update(defined.get(name, ()))
    todo = list(keep)
    while todo:
        for name in uses[todo.pop()]:
            for j in defined.get(name, ()):
                if j not in keep:
                    keep.add(j)
                    todo.append(j)
    lines = body.split("\n")
    comment_lines = {t.start[0] for t in tokenize.generate_tokens(io.StringIO(body).readline)
                     if t.type == tokenize.COMMENT and t.line[:t.start[1]].strip() == ""}          # a line that holds only a comment, never a line of a string
    drop = set()
    for i, node in enumerate(stmts):
        if i in keep:
            continue
        first = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        while first > 1 and (first - 1) in comment_lines:
            first -= 1
        drop.update(range(first, node.end_lineno + 1))
    kept = [line for number, line in enumerate(lines, 1) if number not in drop]
    text = re.sub(r"\n{4,}", "\n\n\n", "\n".join(kept))
    return text.rstrip("\n") + "\n"


def _wrapped(index, body, names):
    """The module's text as the body of a function that returns the names asked for, so that it has its own names.

    Refused when the indent would change what the module says or when the module binds a script-level name with ``global``."""
    inner = _indented(body)
    text = "def _module_%d():\n%s\n    return {%s}\n\n\n_MODULE_%d = _module_%d()" % (
        index, inner.rstrip("\n"), ", ".join("%s: %s" % (json.dumps(n), n) for n in names), index, index)
    original = ast.parse(body)
    if any(isinstance(node, ast.Global) for node in ast.walk(original)):
        raise ValueError("A reference module may not use global.")
    wrapped = ast.parse(text).body[0]
    if _blanked_dump(wrapped.body[:-1]) != _blanked_dump(original.body):
        raise ValueError("A reference module changes when it is indented.")
    return text


_DOC_READERS = {"getdoc", "getcomments", "getsource", "getsourcelines", "getmodule", "__dict__", "import_module", "__getattribute__", "__code__", "co_consts", "attrgetter"}


def _reads_docs_by_library(node):
    """True for a node through which a module may read a docstring without the name ``__doc__``: the inspect, pydoc or importlib modules, their readers (and a code object's constants), or getattr with a computed name."""
    if isinstance(node, ast.Import):
        return any(a.name.split(".")[0] in ("inspect", "pydoc", "importlib") for a in node.names)
    if isinstance(node, ast.ImportFrom):
        return (node.module or "").split(".")[0] in ("inspect", "pydoc", "importlib")
    if isinstance(node, ast.Attribute) and node.attr in _DOC_READERS or isinstance(node, ast.Name) and node.id in _DOC_READERS:
        return True
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("getattr", "vars", "__import__") and not (
        node.func.id == "getattr" and len(node.args) > 1 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str))


@functools.lru_cache(maxsize=128)
def _without_product_word(text):
    """The text with the product's name taken out of docstrings and comments; refused when code would change."""
    clean = _PRODUCT_WORD.sub("<product>", text)
    if clean != text:
        try:
            changed = _blanked_dump(ast.parse(clean).body) != _blanked_dump(ast.parse(text).body)
        except SyntaxError:
            changed = True
        if changed:
            raise ValueError("A reference module names the product in code.")
        if any((isinstance(n, ast.Name) and n.id == "__doc__") or (isinstance(n, ast.Attribute) and n.attr == "__doc__") or
               (isinstance(n, ast.Constant) and n.value == "__doc__") or _reads_docs_by_library(n) for n in ast.walk(ast.parse(text))):
            raise ValueError("A reference module reads a docstring and names the product in it.")
    return clean


def _without_marker_import(text):
    """``text`` without the lines of ``from . import rule`` (found by the syntax tree, so a string that holds the words is left as it is)."""
    drop, lines = set(), text.split("\n")
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module is None and [(a.name, a.asname) for a in node.names] == [("rule", None)] \
                and node.lineno == node.end_lineno and lines[node.lineno - 1].split("#")[0].split() == ["from", ".", "import", "rule"]:
            drop.add(node.lineno)
    if not drop:
        return text
    return "\n".join("" if number in drop else line for number, line in enumerate(lines, 1))


def _checked_modules(modules):
    """(rule id -> function name, function name -> module source with its marker import taken off)."""
    by_rule, source_of = {}, {}
    for name, (text, rule_ids) in sorted(modules.items()):
        if not (isinstance(name, str) and name.isidentifier() and not keyword.iskeyword(name)):
            raise ValueError("A reference function name must be an identifier.")
        body = _without_product_word(_without_marker_import(text))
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


def _ascii_expression(node):
    """``ast.unparse(node)`` with each non-ASCII character written as an escape (``unparse`` writes a string with ``repr``, which keeps a printable
    one as it is), so a cut script stays ASCII. The text must parse back to the same tree, else it is refused (a non-ASCII name cannot be escaped)."""
    text = ast.unparse(node)
    if text.isascii():
        return text
    text = re.sub(r"[^\x00-\x7f]", lambda m: "\\u%04x" % ord(m.group()) if ord(m.group()) < 0x10000 else "\\U%08x" % ord(m.group()), text)
    try:
        same = ast.dump(ast.parse(text, mode="eval").body) == ast.dump(node)
    except SyntaxError:
        same = False
    if not same:
        raise ValueError("An adapter table value cannot be written as ASCII text.")
    return text


def _cut_to_rules(body, rules):
    """``body`` with the entries of ``NEEDS`` and ``ADAPTERS`` of the rules not in ``rules`` left out (the adapters only they use go with ``_pruned``)."""
    lines = body.split("\n")
    for node in sorted((n for n in ast.parse(body).body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
                        and n.targets[0].id in ("NEEDS", "ADAPTERS")), key=lambda n: -n.lineno):
        entries = ["    %s: %s," % (ast.get_source_segment(body, k), _ascii_expression(v))
                   for k, v in zip(node.value.keys, node.value.values) if k.value in rules]
        lines[node.lineno - 1:node.end_lineno] = ["%s = {" % node.targets[0].id] + entries + ["}"]
    return "\n".join(lines)


_CUT_ADAPTERS = True      # a test turns it off to compare a cut script with the whole one


def _top_level_functions(body):
    return sorted({n.name for n in ast.parse(body).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))})


def _checked_adapters(adapters):
    """(rule id -> (adapter module name, needs), adapter module name -> source) from the adapter modules the caller gives."""
    by_rule, source_of = {}, {}
    for name, text in sorted((adapters or {}).items()):
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.ImportFrom, ast.Import)):
                names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
                if (isinstance(node, ast.ImportFrom) and node.level) or any(n.split(".")[0] in ("annzarro", "anndata", "matplotlib") for n in names):
                    raise ValueError("An adapter module imports numpy and the standard library only.")
        body = _without_product_word(text)
        tree = ast.parse(body)
        wanted = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                wanted[node.targets[0].id] = node.value
        if "NEEDS" not in wanted or "ADAPTERS" not in wanted:
            raise ValueError("An adapter module holds NEEDS and ADAPTERS.")
        needs = ast.literal_eval(wanted["NEEDS"])
        keys = [k.value if isinstance(k, ast.Constant) else None for k in wanted["ADAPTERS"].keys] if isinstance(wanted["ADAPTERS"], ast.Dict) else None
        if not isinstance(needs, dict) or keys is None or sorted(keys, key=str) != sorted(needs, key=str):
            raise ValueError("The rules of NEEDS and of ADAPTERS must be the same.")
        if any(n.startswith("@") and n not in _STARTS for aspects in needs.values() for n in aspects):
            raise ValueError("An adapter starts from one of: " + ", ".join(_STARTS) + ".")
        source_of[name] = body.rstrip("\n") + "\n"
        for rule_id, aspects in needs.items():
            if by_rule.setdefault(rule_id, (name, tuple(aspects)))[0] != name:
                raise ValueError("Two adapters serve one rule.")
    return by_rule, source_of


def _virtual(spec, node_id):
    """A node of the view itself, made from ``spec["view"]``; None for an id that is not one."""
    view = spec.get("view") or {}
    kind = _VIEW_NODES.get(node_id)
    if kind == "subset" and isinstance(view.get("subset"), dict) and isinstance(view["subset"].get("rule"), str):
        step = dict(view["subset"])
        return {"aspect": "subset", "status": "ok", "inputs": [], "source": {"slot": "rows"}, "steps": [step]}
    if kind in ("focus.gene", "focus.cell") and isinstance(view.get("focus"), dict):
        return {"aspect": kind, "status": "ok", "inputs": [], "source": {"slot": "view", "key": "focus", "column": kind.split(".")[1]}, "steps": []}
    return None


_ROW_ASPECTS = ("subset", "rows", "filter")


def _aspect_of(nodes, virtual, name):
    return str((nodes.get(name) or virtual.get(name) or {}).get("aspect", "")).split(":")[0]


def _unreadable_value_factor(node, why):
    """Whether ``node`` is the ``factor:value`` input of a top_level value whose factor the page drops (the builder's ``keeps`` is not True, the rule of the grid adapter's
    ``_value_factor_dropped``): the page drops the value, so the counts do not read this node and it does not make them pseudocode."""
    return bool(node) and str(node.get("aspect", "")) == "factor:value" and node.get("keeps") is not True and why in (
        "it has nothing to compute", "its source cannot be read here")


def _named_stop(node, nodes, kind, node_id=""):
    """The reason a pseudocode node of a top_level value is named on stderr (the script would otherwise end with no word on it), else None: the counts that read a kept factor
    the script cannot read (type ``none``), and the levels and colour range of the value, which are pseudocode here."""
    steps = [str(step.get("rule", "")) for step in node.get("steps") or []]
    if any(r.startswith("count.top_level") for r in steps) or any(
            r.startswith("count.range") and step.get("kind") == "top_level" for r, step in zip(steps, node.get("steps") or [])):
        dropped = (nodes.get(node_id.split("#")[0] + "#factor:value") or {}).get("keeps", True) is not True
        if dropped:                                  # the page drops this value (its factor cannot be read) and colours the plain counts
            return "the page draws no top_level value here, and the colour range of its plain counts is not computed here"
        return "a top_level value's levels and colour range are not computed here"
    for name in node.get("inputs") or []:
        read = nodes.get(name) or {}
        if kind.get(name) != "code" and any(name in (d.get("type"), d.get("cells")) for step in node.get("steps") or [] for d in step.get("criteria") or []):
            return "a condition is not computed because its column is not computed here"
        if str(read.get("aspect", "")) == "factor:value" and read.get("keeps") is True and kind.get(name) != "code":
            return "the value's factor source cannot be read here"
    return None


def _classify(spec, by_rule, needs=None, unfed=()):
    """The unique ids of ``order``, whether each is code (with the reason when it is not), the stops, and the virtual nodes.

    ``needs`` maps a rule id to the input aspects its adapter needs; a node whose inputs lack one is pseudocode. ``unfed`` are the rule ids
    whose input no node of a built specification supplies (their adapter gives no value there): a node with one is pseudocode too."""
    needs = needs or {}
    nodes, kind, reason, ids, virtual = spec["nodes"], {}, {}, [], {}
    for node_id in spec["order"]:
        if not isinstance(node_id, str):
            raise ValueError("A node id must be a string.")
        if node_id in kind:
            continue
        node = nodes.get(node_id)
        if node is None:
            node = virtual[node_id] = _virtual(spec, node_id)
            if node is None:
                raise ValueError("The order names a node the specification does not have.")
        source = node.get("source") or {}
        reads = list(node.get("inputs") or [])
        if "node" in source:
            reads.append(source["node"])
        for name in reads:
            if name not in kind:
                raise ValueError("A node reads one that does not come before it in the order.")
        aspects = {str((nodes.get(name) or virtual.get(name) or {}).get("aspect", "")).split(":")[0] for name in node.get("inputs") or []}
        why = None
        if node.get("status", "ok") != "ok":
            why = "its status is not ok"
        elif any(kind[name] != "code" and not _unreadable_value_factor(nodes.get(name), reason.get(name)) for name in reads):
            why = "it reads a pseudocode node"
        elif any(step.get("rule") not in by_rule for step in node.get("steps") or []):
            why = "a rule of it has no reference function"
        elif any(not {n for n in needs.get(step.get("rule"), ()) if not n.startswith("@")} <= aspects for step in node.get("steps") or []):
            why = "its inputs lack what a rule needs"
        elif any(step.get("rule") in unfed for step in node.get("steps") or []):
            why = "an input it needs is supplied by no node here"
        elif node.get("sources"):
            why = "it reads several sources"
        elif not source and not node.get("steps") and not any(_aspect_of(nodes, virtual, n) not in _ROW_ASPECTS for n in node.get("inputs") or []) and \
                str(node.get("aspect", "")).split(":")[0] != "draw":
            why = "it has nothing to compute"
        elif source and "node" not in source and source.get("slot") not in _SLOTS:
            why = "its source cannot be read here"
        kind[node_id] = "code" if why is None else "pseudocode"
        reason[node_id] = why
        ids.append(node_id)
    stops = sorted(i for i, n in nodes.items() if i not in kind and n.get("status", "ok") != "ok")
    return ids, kind, reason, stops, virtual


def classes_for(spec):
    """How ``--check`` compares each node's floats, from the registry's words on what the node's last rule gives (``spec["rules"]``).

    ``approx`` on an output (the tolerance class of M3B-PLAN section 5) gives ``tolerance``; a float32 output ``float32``; an output of
    integers only ``exact``; any other node is left out and so compares as ``float``."""
    classes = {}
    for node_id, node in spec["nodes"].items():
        steps = node.get("steps") or []
        outputs = ((spec.get("rules") or {}).get(steps[-1].get("rule")) or {}).get("outputs") or {} if steps else {}
        kinds = [str(o.get("kind", "")) for o in outputs.values() if isinstance(o, dict)]
        if any(o.get("approx") for o in outputs.values() if isinstance(o, dict)):
            classes[node_id] = "tolerance"
        elif any("float32" in k for k in kinds):
            classes[node_id] = "float32"
        elif kinds and all(k.split(":")[-1].startswith(("int", "uint")) for k in kinds):
            classes[node_id] = "exact"
    return classes


def script(spec, modules, numbers=None, classes=None, adapters=None, limit=None, unfed=(), large=None, limits=None):
    """The text of the script for ``spec``.

    ``numbers`` (node id -> value as ``--numbers`` writes it) adds NUMBERS and ``--check``; ``classes`` (node id ->
    one of ``exact``, ``float32``, ``float``, ``tolerance``) says how ``--check`` compares a node's floats, and a
    node it does not name is ``float``. ``adapters`` (``{name: source text}``, see the module's docstring) joins the rules
    to reference functions that have signatures of their own; without it a function is called as ``function(value, step, inputs)``.
    ``limit`` is the size (in bytes) over which ``ExportTooLarge`` is raised; ``None`` is the tool's own, ``MAX_SCRIPT_BYTES``.
    ``unfed`` is a set of rule ids that make a node pseudocode (see ``_classify``). ``large`` is ``(points, panel ids)``: a node of one of
    those panels that works on more than ``points`` cells is a stop in the script (the page draws it in large-plot mode, which is not modelled).
    """
    classes = {} if classes is None else classes
    if not all(value in _CLASSES for value in classes.values()):
        raise ValueError("A comparison class is one of: " + ", ".join(_CLASSES) + ".")
    by_rule, source_of = _checked_modules(modules)
    by_adapter, adapter_source = _checked_adapters(adapters)
    if adapters is not None:
        by_rule = {rule_id: name for rule_id, name in by_rule.items() if rule_id in by_adapter}
    ids, kind, reason, stops, virtual = _classify(spec, by_rule, {r: n for r, (_, n) in by_adapter.items()}, set(unfed))
    nodes = dict(spec["nodes"], **virtual)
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
    if stops:
        lines.append("# stopped nodes: %d" % len(stops))
    lines += ["# node %d: %s" % (n, kind[i]) for n, i in enumerate(ids, 1)]
    lines += ["# node %d: stop" % n for n in range(len(ids) + 1, len(ids) + len(stops) + 1)]
    lines += ["# Set DATASET below or pass --dataset PATH; --numbers FILE writes every value as JSON.", ""]
    lines.append(_PREAMBLE)
    lines.append("SPEC = json.loads(%s)" % _literal(spec))
    lines.append("VIRTUAL = json.loads(%s)" % _literal(virtual))
    starts = {r: [n for n in a if n.startswith("@")][0] for r, (_, a) in by_adapter.items() if any(n.startswith("@") for n in a)}
    lines.append("STARTS = json.loads(%s)" % _literal(starts))
    lines.append("LIMITS = json.loads(%s)" % _literal(limits or {}))
    lines.append("LARGE = json.loads(%s)" % _literal({"points": None if large is None else large[0], "panels": [] if large is None else sorted(large[1])}))
    if numbers is not None:
        lines.append("NUMBERS = json.loads(%s)" % _literal(numbers))
        lines.append("CLASSES = json.loads(%s)" % _literal(classes))
    lines.append(_HELPERS)
    used = {step["rule"] for i in code for step in nodes[i].get("steps") or []}
    needed, adapter_names = {}, {}
    for name in sorted(source_of):
        if any(by_rule[r] == name for r in used):
            needed.setdefault(source_of[name], []).append(name)
    for name in sorted({by_adapter[r][0] for r in used if r in by_adapter}):
        adapter_names[name] = adapter_source[name]
    module_of, adapter_module_of = {}, {}
    index = 0
    cut = {name: _pruned(_cut_to_rules(body, used) if _CUT_ADAPTERS else body, {"ADAPTERS", "NEEDS"}) for name, body in adapter_names.items()}
    named = {c.value for body in cut.values() for c in ast.walk(ast.parse(body)) if isinstance(c, ast.Constant) and isinstance(c.value, str)}
    for body, names in needed.items():
        index += 1
        body = _pruned(body, set(names) | named)
        lines += ["", "", _wrapped(index, body, _top_level_functions(body))]
        module_of.update({name: index for name in names})
    for name, body in cut.items():
        index += 1
        lines += ["", "", _wrapped(index, body, ["ADAPTERS"])]
        adapter_module_of[name] = index
    lines += ["", "", "FUNCTIONS = {"]
    for r in sorted(used):
        if r in by_adapter:
            lines.append("    %s: _bind(_MODULE_%d[\"ADAPTERS\"][%s], _MODULE_%d, %s)," % (
                json.dumps(r), adapter_module_of[by_adapter[r][0]], json.dumps(r), module_of[by_rule[r]], json.dumps(by_rule[r])))
        else:
            lines.append("    %s: _MODULE_%d[%s]," % (json.dumps(r), module_of[by_rule[r]], json.dumps(by_rule[r])))
    lines.append("}")
    lines.append(_ARGUMENTS + (_CHECK_ARGUMENT if numbers is not None else ""))
    lines.append(_PARSE.format(check="_args.check" if numbers is not None else "False"))
    named_stops = {}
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
        named = _named_stop(nodes[node_id], nodes, kind, node_id)
        if named:
            named_stops[node_id] = named
    for n, node_id in enumerate(stops, len(ids) + 1):
        status = spec["nodes"][node_id].get("status")
        lines.append("# node %d: stop" % n)
        lines.append("# stop: " + _STOPS.get(status, "its status is not ok") + "; it is not computed")
        lines.append("out[%s] = None" % ascii(node_id))
    lines.append(_FAILURES_OUT)
    if named_stops:                                      # a pseudocode node the script names on stderr (built as a literal, as every name is)
        lines.append("for _name, _why in %s:" % ascii(sorted(named_stops.items())))
        lines.append('    print("not computed: " + json.dumps(_name) + " (" + _why + ")", file=sys.stderr)')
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
    limit = MAX_SCRIPT_BYTES if limit is None else limit
    if size > limit:
        raise ExportTooLarge("The script is %d bytes and the limit is %d." % (size, limit))
    return text
