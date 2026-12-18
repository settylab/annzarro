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
The method is the rule's own name; an older link's ``offered`` list (kept in the node's ``settings``) that gives the page another method is a stop
(``OfferedNamesAnotherMethod``), and a node with no ``score.*`` step (a method the page reads from an older form, an unknown one, none) says in the
script that its method names no scoring rule. The step's ``input`` (the layer) is not read: the caller chose the matrix (the builder gave the step the layer the page reads). The result
is what ``gene_score`` returns: a float32 array with one score for each cell shown, or None.

THE RECIPE is read as the page reads a stored signature (``normalizeOptions`` of signature-options.js), not as stored: a ``clip`` that is
``None`` stays None (the page's "not clipped", passed to the function as None) and any other ``clip`` that is not a finite number above 0 is
10; a ``detect_above`` that is not a finite number from 0 up is 0; a ``seed`` that is not a whole number from 0 up is the default seed (not
passed); ``bins`` outside [2, 200] is 25 and ``controls`` outside [1, 1000] is 50 (a whole number is required); a ``down_weight`` that is not
``gene`` or ``side`` is ``gene``. A param the step does not hold is not passed (the function's default). A seed above 2**53 in size is a stop for the control-adjusted method, the only one that reads it
(``SeedBeyondDouble``): the page sends the double it parsed, not the stored number. For every method, a seed that is 2**63 or more as that double
is a stop too (``SeedRefusedByServer``): the server refuses it, so the page shows no score.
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


def _as_double(value):
    """What the page holds of a stored number: the double ``JSON.parse`` makes of it, None for a number no double holds (it parses as Infinity)."""
    try:
        return float(value)
    except OverflowError:
        return None


def _clean(value, fallback, low, high=float("inf"), whole=False, above=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or _as_double(value) is None or abs(value) == float("inf"):
        return fallback
    if (whole and value != int(value)) or value > high or value < low or (above and value == low):
        return fallback
    return int(value) if whole else float(value)


class SeedBeyondDouble(Exception):
    pass


class SeedRefusedByServer(Exception):
    pass


_CLEAN = {
    "clip": lambda v: None if v is None else _clean(v, 10.0, 0, above=True),
    "detect_above": lambda v: _clean(v, 0.0, 0),
    "seed": lambda v: _clean(v, 0, 0, whole=True),
    "bins": lambda v: _clean(v, 25, 2, 200, True),
    "controls": lambda v: _clean(v, 50, 1, 1000, True),
    "down_weight": lambda v: v if v in ("gene", "side") else "gene",
}


class OfferedNamesAnotherMethod(Exception):
    pass


_MENU = ("zscore_mean", "mean", "sum", "control_adjusted", "fraction_of_genes", "fraction_of_total")


def _stop_on_offered(method, offered):
    """An older link's ``offered`` list gives the method the page scores (the first of its known ids in menu order, ``legacyPair``): another one is a stop."""
    if isinstance(offered, list) and ([m for m in _MENU if m in offered] or [method])[0] != method:
        raise OfferedNamesAnotherMethod("an older link's offered list names another method")


def _server_refuses(seed):
    """The page sends the seed of every method as the double it parsed (a whole number from 0 up), and ``parse_recipe`` refuses one of 2**63 or more."""
    if isinstance(seed, bool) or not isinstance(seed, (int, float)):
        return False
    try:
        sent = float(seed)
    except OverflowError:
        return False                    # the page parses it as infinity, which is no whole number: the default seed
    return 2 ** 63 <= sent < float("inf")


def _input_of(ctx, inputs, names):
    found = [i for i, aspect in enumerate(ctx["aspects"]) if str(aspect).split(":")[0] in names]
    return found[-1] if found else None


def _genes(function, value, step, inputs, ctx):
    if value is None:
        return None
    names = [str(n) for n in list(value)]
    return function(names, list(step.get("genes") or []), list(step.get("down") or []))


def _signature_step(ctx, index):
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
    _stop_on_offered(method, ((ctx.get("node") or {}).get("settings") or {}).get("offered"))
    seed = step.get("seed")
    if method == "control_adjusted" and isinstance(seed, (int, float)) and not isinstance(seed, bool) and _as_double(seed) is not None and 2 ** 53 < seed < float("inf"):
        raise SeedBeyondDouble("the page sends a seed as a double")
    kept = ((ctx.get("node") or {}).get("not_applied") or {}).get("seed")      # a method that reads no seed: the builder keeps the stored one here
    if _server_refuses(step["seed"] if "seed" in step else kept.get("value") if isinstance(kept, dict) else None):
        raise SeedRefusedByServer("the page sends this seed and the server refuses a seed of 2**63 or more")
    options = {k: _CLEAN[k](step[k]) for k in _PARAMS if k in step}
    rows_at = _input_of(ctx, inputs, _ROWS)
    rows = None if rows_at is None else inputs[rows_at]
    if rows_at is not None and rows is None:
        return None
    if rows_at is None and ctx.get("rows") is not None:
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
