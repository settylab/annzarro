"""Evaluators of the family scores: ``signature.genes`` and ``score.<method>`` of a Gene Signature (see the package docstring).

Server math: the product's own ``parse_recipe``, ``plan`` and ``compute`` run in process on the recipe the page would send for the signature's
stored configuration (``static/js/utils/gene-signature.js`` ``serverRecipe``, ``signature-options.js`` ``normalizeOptions``), over the cells
shown (``ctx.rows``), as ``annzarro/server/routes/gene_score.py`` runs them. The reference function (``reference/scores.py``) is the second
party, held equal to the product by the tests of this family; this module does not call it.
"""
import math

from annzarro.agent import facts
from annzarro.core import gene_score

#: The page's defaults and limits (signature-options.js); ``PARAM_RANGES`` are inclusive.
DEFAULT_CLIP, DEFAULT_BINS, DEFAULT_CONTROLS = 10, 25, 50
BINS_RANGE, CONTROLS_RANGE = (2, 200), (1, 1000)
METHODS = ("zscore_mean", "mean", "sum", "control_adjusted", "fraction_of_genes", "fraction_of_total")
_RUNS = "scores.runs"


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _names(value):
    """``cleanNames``: text only, no empty name, no duplicate, sorted by code point."""
    return sorted({n for n in value if isinstance(n, str) and n} if isinstance(value, list) else ())


def _whole(value, fallback, bounds):
    return value if isinstance(value, int) and not isinstance(value, bool) and bounds[0] <= value <= bounds[1] else fallback


def _config_of(ctx, node):
    """The stored configuration of the signature a node belongs to."""
    return ctx.config(node["panel"])


def _shown(ctx):
    """The cells shown, as the route takes them from the subset: sorted dataset rows, None for every cell."""
    return ctx.rows


def _page_recipe(config, method, step=None):
    """The ``recipe`` of the request the page sends for the signature ``config`` scored by ``method`` (``serverRecipe``: the eleven keys).

    A parameter the step resolved (``input``, ``clip``, ``down_weight``, ``bins``, ``controls``, ``seed``, ``detect_above``) is the step's; one it
    did not is the signature's own, cleaned as ``normalizeOptions`` does. Where a name is on both sides it counts as up (``normalizeRecipe``).
    """
    step = step or {}
    up = _names(config.get("genes"))
    down = [n for n in _names(config.get("down")) if n not in set(up)]

    def pick(key, clean):
        return clean(step[key]) if key in step else clean(config.get(key)) if key in config else clean(None, absent=True)

    def clip(value, absent=False):
        if absent:
            return DEFAULT_CLIP
        return None if value is None else value if _is_number(value) and value > 0 else DEFAULT_CLIP

    def seed(value, absent=False):
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None

    def threshold(value, absent=False):
        return value if _is_number(value) and value >= 0 else 0

    def text(value, absent=False):
        return value if isinstance(value, str) and value else "X"

    return {
        "genes": up, "down": down, "input": pick("input", text), "method": method, "clip": pick("clip", clip), "seed": pick("seed", seed),
        "bins": _whole(step.get("bins", config.get("bins")), DEFAULT_BINS, BINS_RANGE),
        "controls": _whole(step.get("controls", config.get("controls")), DEFAULT_CONTROLS, CONTROLS_RANGE),
        "detect_above": pick("detect_above", threshold), "version": gene_score.ALGORITHM_VERSION,
        "down_weight": step.get("down_weight", config.get("down_weight")) if step.get("down_weight", config.get("down_weight")) in gene_score.DOWN_WEIGHTS
        else gene_score.DEFAULT_DOWN_WEIGHT,
    }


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
        raise Refused("score_too_expensive" if plan.tier == "refused" else "score_needs_confirmation",
                      f"This score would take about {gene_score.duration(plan.seconds)}; the limit is {gene_score.duration(limit)}.", limit)
    return plan


def _run(ctx, node, method, step):
    """``(plan, result)`` of the product for the signature of ``node`` scored by ``method``; one run for each distinct request and cells shown."""
    body = _page_recipe(_config_of(ctx, node), method, step)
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
