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
    options = {k: step[k] for k in _PARAMS if step.get(k) is not None}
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
