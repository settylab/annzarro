"""Evaluators of the family scores: ``signature.genes`` and ``score.<method>`` of a Gene Signature (see the package docstring).

Server math: the product's own ``parse_recipe``, ``plan`` and ``compute`` run in process on the recipe the page would send for the signature's
stored configuration (``static/js/utils/gene-signature.js`` ``serverRecipe``, ``signature-options.js`` ``normalizeOptions``), over the cells
shown (``ctx.rows``), as ``annzarro/server/routes/gene_score.py`` runs them. The reference function (``reference/scores.py``) is the second
party, held equal to the product by the tests of this family; this module does not call it.
"""
from annzarro.agent import facts
from annzarro.agent.plotspec import page_recipe
from annzarro.core import gene_score

METHODS = page_recipe.METHODS
_RUNS = "scores.runs"
_page_recipe = page_recipe.page_recipe                  # the page's cleaning of a stored configuration (a module of its own: groups.py needs it too)


def _config_of(ctx, node):
    """The stored configuration of the signature a node belongs to."""
    return ctx.config(node["panel"])


def _shown(ctx):
    """The cells shown, as the route takes them from the subset: sorted dataset rows, None for every cell."""
    return ctx.rows


_OUTPUTS = {}


def _declared(rule_id):
    """The names of the outputs the registry declares for a rule (read once)."""
    if not _OUTPUTS:
        _OUTPUTS.update({k: set(v.get("outputs") or {}) for k, v in facts.rules().items()})
    return _OUTPUTS.get(rule_id, set())


def Refused(reason, message=None, limit=None):
    """``evaluate.Refused`` (imported on use: ``evaluate`` imports this package)."""
    from annzarro.agent.plotspec import evaluate
    return evaluate.Refused(reason, message, limit)


def _refused(e):
    return Refused(getattr(e, "reason", "refused"), str(e))


def _planned(ctx, body):
    """``(plan, recipe)`` for the request body, as the route makes them; a refusal of the product is ``Refused``."""
    try:
        recipe = gene_score.parse_recipe(body)
        plan = gene_score.plan(ctx.reader, ctx.path, recipe)
    except gene_score.ScoreError as e:
        raise _refused(e) from e
    if plan.tier != "auto":
        limit = gene_score.confirm_max_s() if plan.tier == "refused" else gene_score.auto_max_s()
        raise Refused("score_too_expensive" if plan.tier == "refused" else "confirmation_required",
                      f"This score would take about {gene_score.duration(plan.seconds)}; the limit is {gene_score.duration(limit)}.", limit)
    return plan


def _run(ctx, node, method, step):
    """``(plan, result)`` of the product for the signature of ``node`` scored by ``method``; one run for each distinct request and cells shown."""
    return _computed(ctx, _page_recipe(_config_of(ctx, node), method, step))


def column_score(ctx, panel, method, layer):
    """The score a table's column shows for the signature ``panel``: by the column's own method (the default where it names none) and layer."""
    config = ctx.config(panel)
    if "genes" not in config:
        raise Refused("table_column", "A score of a panel that is no gene signature is not read as a table column.")
    method = method or page_recipe.DEFAULT_METHOD
    if method not in METHODS:
        raise Refused("table_column", f"A score column by the method {method!r} is not read by the evaluator.")
    _, result = _computed(ctx, _page_recipe(config, method, layer=layer or None))
    if result.values is None:
        raise Refused(result.reason or "no_score", gene_score.NO_SCORE_MESSAGES.get(result.reason))
    return result.values


def _computed(ctx, body):
    """``(plan, result)`` of the product for a request body over the cells shown; one run for each."""
    rows = _shown(ctx)
    key = (_RUNS, repr(sorted(body.items())), None if rows is None else hash(rows.tobytes()))
    if key not in ctx.columns:
        plan = _planned(ctx, body)
        result = None
        for kind, payload in gene_score.compute(plan, rows):
            if kind == "result":
                result = payload
        ctx.columns[key] = (plan, result)
    return ctx.columns[key]


def _found(plan):
    """The names of the signature that the dataset holds (an up and a down name each count once)."""
    return len(plan.columns)


def _input_ok(ctx, node):
    """The signature's genes node was made (its steps ran): a score reads it."""
    for source in node.get("inputs") or []:
        if source.endswith("#genes") and ctx.result(source, "signature.genes") is None:
            raise Refused("input_not_ok", "The genes of the signature were not resolved.")


def genes(ctx, node_id, node, step):
    """``signature.genes``: how many names of the signature the dataset holds, lacks, or holds more than once."""
    plan = _planned(ctx, _page_recipe(_config_of(ctx, node), "zscore_mean"))
    out = {"found": _found(plan), "missing": len(plan.missing), "duplicated": len(plan.duplicated)}
    return {k: v for k, v in out.items() if k in _declared("signature.genes")}


def _scorer(method):
    rule_id = f"score.{method}"

    def score(ctx, node_id, node, step):
        _input_ok(ctx, node)
        plan, result = _run(ctx, node, method, step)
        if result.values is None:
            raise Refused(result.reason or "no_score", gene_score.NO_SCORE_MESSAGES.get(result.reason))
        values = result.values
        out = {"score": values, "genes_found": _found(plan)}
        if method == "control_adjusted":
            out["controls_used"] = result.n_controls_used
        return {k: v for k, v in out.items() if k in _declared(rule_id)}
    return score


EVALUATORS = {"signature.genes": genes, **{f"score.{m}": _scorer(m) for m in METHODS}}
