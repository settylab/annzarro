"""The function of each rule the evaluator runs (``annzarro/agent/plotspec/evaluate.py``).

A module of this package holds one family of rules and offers ``EVALUATORS = {rule id (no version): fn}``, ``fn(ctx, node_id, node, step) ->
{output name: value}``: ``ctx`` is the evaluator's ``Context`` (reader, shown rows, what earlier nodes returned), ``node`` the specification's
element, ``step`` its step of the rule (parameters resolved). A function returns only outputs its rule declares in ``rules.js``, with the value
the output's kind says (``bounds.present`` makes it fit the answer); it never rounds, lists a per-cell array or opens a column itself: it asks
``ctx.read_source``. It raises ``evaluate.Refused`` where the product would refuse. A module imports no other module of this package.
"""
import importlib

FAMILIES = ("subset", "cellplot", "grids", "groups", "scores", "cellgene")

EVALUATORS = {}
for _family in FAMILIES:
    _found = importlib.import_module(f"{__name__}.{_family}").EVALUATORS
    _twice = EVALUATORS.keys() & _found.keys()
    if _twice:
        raise ImportError(f"Two evaluators for {sorted(_twice)}.")
    EVALUATORS.update(_found)
