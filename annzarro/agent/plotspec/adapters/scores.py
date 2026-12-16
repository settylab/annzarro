"""Adapters of a Gene Signature's rules: ``signature.genes`` and the six ``score.<method>`` rules.

What a node holds, by rule.

``signature.genes@1`` (the node of aspect ``genes``). The value is the dataset's variable names, a 1-D array of text in
variable order: the script starts this node from the dataset's variables (``@var_names`` in ``NEEDS``), as it has no source in the
specification. The
step's ``genes`` (the up names) and ``down`` (the down names) are the lists of the signature. The result is what
``resolve_genes`` returns, unchanged: ``(found, missing, duplicated)``, ``found`` a dict from a name to its column.

``score.<method>@1`` (the node of aspect ``score``, its input the ``genes`` node). ``gene_score`` needs the expression
matrix, and no node of the specification supplies it: the script starts the node from the dataset's matrix (``@matrix`` in
``NEEDS``, the layer the step's ``input`` names), so the value is the matrix as a 2-D array, cells by genes in variable order, over ALL cells of the dataset (the mean and SD of a gene are taken over the
whole dataset), otherwise the result is None. The score is None as well when the ``genes`` input is absent or None. The
up and down names are the ``genes`` and ``down`` of the ``signature.genes`` step of that input node (read in
``ctx["spec"]``), turned into columns by the ``found`` dict of the input (a name that was not found is left out). The
cells shown are the rows of an input of aspect ``subset``, ``rows`` or ``filter`` when the node has one, else all cells.
The method is the rule's own name. The step's ``input`` (the layer) is not read: the caller chose the matrix. The result
is what ``gene_score`` returns: a float32 array with one score for each cell shown, or None.

THE RECIPE is read as the page reads a stored signature (``normalizeOptions`` of signature-options.js), not as stored: a ``clip`` that is
``None`` stays None (the page's "not clipped", passed to the function as None) and any other ``clip`` that is not a finite number above 0 is
10; a ``detect_above`` that is not a finite number from 0 up is 0; a ``seed`` that is not a whole number from 0 up is the default seed (not
passed); ``bins`` outside [2, 200] is 25 and ``controls`` outside [1, 1000] is 50 (a whole number is required); a ``down_weight`` that is not
``gene`` or ``side`` is ``gene``. A param the step does not hold is not passed (the function's default).
"""

NEEDS = {
    "signature.genes@1": ("@var_names",),
    "score.zscore_mean@1": ("genes", "@matrix"),
    "score.mean@1": ("genes", "@matrix"),
    "score.sum@1": ("genes", "@matrix"),
    "score.control_adjusted@1": ("genes", "@matrix"),
    "score.fraction_of_genes@1": ("genes", "@matrix"),
    "score.fraction_of_total@1": ("genes", "@matrix"),
}

_ROWS = ("subset", "rows", "filter")
_PARAMS = ("clip", "down_weight", "bins", "controls", "seed", "detect_above")
_DOWN_WEIGHTS = ("gene", "side")


def _number(value):
    """``value`` as a float when it is a finite number (not a bool), else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if value == value and abs(value) != float("inf") else None


def _whole(value, fallback, low, high):
    """The page's ``cleanWhole``: a whole number in [low, high] (3.0 is one), else ``fallback``."""
    number = _number(value)
    return int(number) if number is not None and number == int(number) and low <= number <= high else fallback


def _clip(value):
    number = _number(value)
    return None if value is None else (number if number is not None and number > 0 else 10.0)


def _detect_above(value):
    number = _number(value)
    return number if number is not None and number >= 0 else 0.0


#: the page's cleaning of each param of a stored recipe (the module docstring)
_CLEAN = {
    "clip": _clip,
    "detect_above": _detect_above,
    "seed": lambda v: _whole(v, 0, 0, float("inf")),
    "bins": lambda v: _whole(v, 25, 2, 200),
    "controls": lambda v: _whole(v, 50, 1, 1000),
    "down_weight": lambda v: v if v in _DOWN_WEIGHTS else "gene",
}


def _page_options(step):
    """The params of ``step`` the way the page cleans a stored recipe (the module docstring), only for the ones the step holds."""
    return {k: _CLEAN[k](step[k]) for k in _PARAMS if k in step}


def _input_of(ctx, inputs, names):
    """The index of the last input whose aspect (before ':') is in ``names``, or None."""
    found = [i for i, aspect in enumerate(ctx["aspects"]) if str(aspect).split(":")[0] in names]
    return found[-1] if found else None


def _genes(function, value, step, inputs, ctx):
    if value is None:
        return None
    names = [str(n) for n in list(value)]
    return function(names, list(step.get("genes") or []), list(step.get("down") or []))


def _signature_step(ctx, index):
    """The ``signature.genes`` step of the node that is input ``index``, or None."""
    node = ctx["spec"].get("nodes", {}).get(ctx["node"]["inputs"][index])
    for step in (node or {}).get("steps") or []:
        if str(step.get("rule", "")).startswith("signature.genes@"):
            return step
    return None


def _score(function, value, step, inputs, ctx):
    index = _input_of(ctx, inputs, ("genes",))
    if value is None or index is None or inputs[index] is None:
        return None
    if getattr(value, "ndim", None) != 2:
        return None
    signature = _signature_step(ctx, index)
    if signature is None:
        return None
    found = inputs[index][0]
    up = [found[n] for n in signature.get("genes") or [] if n in found]
    down = [found[n] for n in signature.get("down") or [] if n in found]
    method = str(step["rule"]).split("@")[0].split(".", 1)[1]
    options = _page_options(step)
    rows_at = _input_of(ctx, inputs, _ROWS)
    rows = None if rows_at is None else inputs[rows_at]
    if rows_at is not None and rows is None:
        return None
    if rows_at is None and ctx.get("rows") is not None:       # the rows its inputs work on
        rows = ctx["rows"]
    return function(value, up, down, method, rows=rows, **options)


ADAPTERS = {
    "signature.genes@1": _genes,
    "score.zscore_mean@1": _score,
    "score.mean@1": _score,
    "score.sum@1": _score,
    "score.control_adjusted@1": _score,
    "score.fraction_of_genes@1": _score,
    "score.fraction_of_total@1": _score,
}
