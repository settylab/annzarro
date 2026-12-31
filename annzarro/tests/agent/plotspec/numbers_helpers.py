"""What the tests of the evaluator share: run a case on the fixture store, read a number out of the answer, compare it as the answer holds it.

``run(document, path)`` builds the specification and evaluates it with both gates on; ``number(answer, element, rule, output)`` is the
``{"value", "by", "type"}`` (or ``{"value": None, "why"}``) the answer holds; ``held(kind, expected)`` is what the answer must hold for a value
the product computed independently, through the same ``bounds.present`` (so a per-cell array is compared by its hash, a long list by its cut).
"""
import numpy as np

from annzarro.agent.plotspec import bounds
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.evaluate import evaluate
from annzarro.core import get_reader

DATASET = {"name": "plotspec", "n_obs": 9000, "n_var": 40}


def run(document, path, **kw):
    """The specification of ``document`` with its numbers on the store at ``path`` (``strict`` unless given: a failing evaluator fails the test)."""
    spec = build(document, dataset=DATASET)
    kw.setdefault("values_setting", True)
    kw.setdefault("grant_tick", True)
    kw.setdefault("strict", True)
    return evaluate(spec, document, lambda: (get_reader(str(path)), str(path)), **kw)


def as_page(values):
    """A numeric column as float64 the way the page holds it (float32, and a number that is not finite is missing: wire.js ``toPlainArray``)."""
    held_ = np.asarray(values, dtype=np.float32).astype(np.float64)
    return np.where(np.isfinite(held_), held_, np.nan)


def holder(answer, element):
    return answer["view"]["subset"] if element == "view#subset" else answer["nodes"][element]


def number(answer, element, rule, output):
    """The number ``output`` of ``rule`` (``"bin.equal_width"``, versioned or not) at ``element`` of the answer."""
    made = holder(answer, element).get("numbers") or {}
    key = next((k for k in made if k.partition("@")[0] == rule.partition("@")[0]), None)
    assert key is not None, f"{element} holds no numbers of {rule}: {sorted(made)}"
    return made[key][output]


def held(kind, expected, approx=False):
    """The answer's form of ``expected`` for an output of ``kind``, with ``by: server``."""
    return {**bounds.present(kind, expected, approx=approx), "by": "server"}
