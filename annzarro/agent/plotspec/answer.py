"""What a plot shows, as a specification an agent can rebuild: ``annzarro panel-sets spec`` and the ``plot_spec`` tool are this function.

:func:`plot_spec` reads a panel set and the metadata of its dataset, runs tiers 0 to 2 of the check first (their findings come back in
``findings``: a specification of a broken set must say where it is broken), builds the specification
(:func:`annzarro.agent.plotspec.build.build`: rules and steps, no data read), optionally narrows it to one panel and what it is computed
from, and fits the answer to :data:`MAX_ANSWER_BYTES`.

**The numbers** (what the data decides: a range, a count) come from one call into ``annzarro.agent.plotspec.evaluate``, made only when
the caller asked for them *and* may learn values (``values``: ``agent.values`` and the grant's Values scope). Without either, the answer
holds the rules alone and no column is read. Where the evaluator is not part of this build, ``numbers.status`` is ``unavailable`` and the
answer is the specification without numbers; nothing else changes when it arrives (:func:`_evaluator`).
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import os
from typing import Any, Dict, Optional

from annzarro.agent.check import check_panel_set, panel_type_of
from annzarro.agent.describe import label
from annzarro.headless.errors import InputError

logger = logging.getLogger(__name__)

__all__ = ["plot_spec", "NoSuchPanel", "MAX_ANSWER_BYTES", "NUMBERS_BUDGET_S", "NUMBERS_STATUSES", "TEXT_CHARS"]

MAX_ANSWER_BYTES = 256 * 1024     # chosen (design 2): over it, the graph, the order and one line per panel are returned and `truncated` is true
NUMBERS_BUDGET_S = 10.0           # chosen (design 11.3, Q39): the seconds the numbers of one call may take, as ``describe``'s ``STATS_BUDGET_S``
TEXT_CHARS = 400                  # chosen: the longest text of a node (a column or gene name, a level) after it is cleaned
#: what ``numbers.status`` says: ``ok`` and ``partial`` come from the evaluator; the others are decided here
NUMBERS_STATUSES = ("ok", "partial", "not_allowed", "off", "busy", "unavailable")
_EVALUATOR = "annzarro.agent.plotspec.evaluate"


class NoSuchPanel(InputError):
    """``panel`` names no panel of the set."""


def _clean(value: Any) -> Any:
    """Every string of ``value`` as one cleaned line (``describe.label``): a name from the dataset or the document is a value, never markup."""
    if isinstance(value, str):
        return label(value, TEXT_CHARS)
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    return value


def _evaluator():
    """The numbers lane's module, or None where this build has none. The one seam: ``evaluate(spec, *, dataset, budget_s, panel)`` adds
    ``numbers`` to the nodes of ``spec`` in place and returns the answer's ``numbers`` header (``{"status": ..., "seconds": ...}``)."""
    if importlib.util.find_spec(_EVALUATOR) is None:
        return None
    return importlib.import_module(_EVALUATOR)


def _numbers(spec: Dict[str, Any], dataset: str, wanted: bool, allowed: bool, panel: Optional[str]) -> Dict[str, Any]:
    """The ``numbers`` header of the answer. The gate comes before anything is read: no ``numbers`` asked, no Values, no evaluator."""
    if not wanted:
        return {"status": "off"}
    if not allowed:
        return {"status": "not_allowed"}
    evaluator = _evaluator()
    if evaluator is None:
        return {"status": "unavailable"}
    return evaluator.evaluate(spec, dataset=dataset, budget_s=NUMBERS_BUDGET_S, panel=panel)


def _narrow(spec: Dict[str, Any], panel: str) -> None:
    """Keep ``panel``'s elements and every element they are computed from (the ancestors in the element graph), in place."""
    nodes = spec["nodes"]
    parents: Dict[str, set] = {}
    for a, b, _ in spec["graph"]:
        parents.setdefault(b, set()).add(a)
    stack = [n for n, v in nodes.items() if v.get("panel") == panel]
    if not stack:
        raise NoSuchPanel("The set has no panel of that name.")
    keep: set = set()
    while stack:
        n = stack.pop()
        if n not in keep:
            keep.add(n)
            stack.extend(parents.get(n, ()))
    spec["nodes"] = {n: v for n, v in nodes.items() if n in keep}
    spec["graph"] = [e for e in spec["graph"] if e[0] in keep and e[1] in keep]
    spec["order"] = [n for n in spec["order"] if n in keep or n.startswith("view#")]
    spec["cycles"] = [c for c in spec["cycles"] if keep & set(c)]
    used = {step.get("rule") for v in spec["nodes"].values() for step in v.get("steps", ())}
    spec["rules"] = {r: v for r, v in spec["rules"].items() if r in used}
    here = {v.get("panel") for v in spec["nodes"].values()}
    spec["findings"] = [f for f in spec["findings"] if f.get("panel") in here or f.get("panel") is None]


def _summary(spec: Dict[str, Any]) -> Dict[str, Any]:
    """One line for each panel: its type, how many elements it has and the worst status among them."""
    worst = ("cyclic", "unresolved", "blocked", "ok")
    out: Dict[str, Any] = {}
    for node in spec["nodes"].values():
        line = out.setdefault(node["panel"], {"type": panel_type_of(node["panel"]), "elements": 0, "status": "ok"})
        line["elements"] += 1
        if node["status"] in worst and worst.index(node["status"]) < worst.index(line["status"] if line["status"] in worst else "ok"):
            line["status"] = node["status"]
    return out


def _fit(answer: Dict[str, Any]) -> None:
    """Over :data:`MAX_ANSWER_BYTES`: the elements and the rules go, one line per panel stays (and the graph and the order); ask per ``panel``."""
    if len(json.dumps(answer, ensure_ascii=False).encode("utf-8")) <= MAX_ANSWER_BYTES:
        return
    answer["panels"] = _summary(answer)
    answer["nodes"], answer["rules"], answer["truncated"] = {}, {}, True
    answer["findings"].append({"level": "note", "code": "answer_truncated", "panel": None, "path": "",
                               "message": "The answer is too large for one call: the elements are left out. Ask again with `panel` for one panel and what it is computed from."})


def plot_spec(dataset: str, panel_set: Any = None, *, panel: Optional[str] = None, numbers: bool = True, values: bool = True,
              name: Optional[str] = None) -> Dict[str, Any]:
    """The specification of a panel set (design-0100-plot-spec.md, format version 1).

    Args:
        dataset: The dataset (a zarr store or an .h5ad file).
        panel_set: As ``check_panel_set``'s: the document (a dict), a name stored in the dataset, or None for the default set.
        panel: One panel's id: the answer is that panel's elements and what they are computed from.
        numbers: False gives the rules alone and reads nothing of the data.
        values: Whether the caller may learn data values (``agent.values`` and the grant's Values scope). Without it no number is given
            and a focused cell is not looked up. A shell user, who owns the data, passes True (the default).
        name: How the answer calls the dataset (default the file name).

    Returns:
        A dict: the specification (``spec``, ``version``, ``nodes``, ``graph``, ``order``, ``rules``...), ``set`` (which set), ``numbers``
        (``{"status"}``, one of :data:`NUMBERS_STATUSES`), ``findings`` (the check's, errors first, then the builder's) and ``truncated``.

    Raises:
        InputError: The set or the dataset cannot be read. :class:`NoSuchPanel` (an InputError): ``panel`` is not in the set.
    """
    from annzarro.agent.plotspec.build import build
    checked = check_panel_set(dataset, panel_set, values=values)
    given = checked.as_dict()
    document = checked.document if isinstance(checked.document, dict) else {}
    info = {"name": label(name or os.path.basename(os.path.normpath(dataset)) or "dataset", 100), "n_obs": checked.dataset.get("cells"),
            "n_var": checked.dataset.get("genes")}
    try:
        spec = build(document, dataset=info)
    except Exception:                                   # a set the check calls broken must still get its findings back
        logger.exception("the plot specification of a panel set could not be built")
        spec = {"spec": "annzarro.plot-spec", "version": "1.0", "dataset": info, "nodes": {}, "graph": [], "order": [], "cycles": [], "rules": {},
                "findings": [{"level": "error", "code": "not_specified", "panel": None, "path": "",
                              "message": "The set could not be specified; the findings of the check say what is wrong with it."}],
                "truncated": False}
    if panel is not None:
        _narrow(spec, panel)
    order = {"error": 0, "warning": 1, "note": 2}
    answer = {**spec, "set": given["set"], "findings": sorted(given["findings"] + spec["findings"], key=lambda f: order.get(f.get("level"), 3))}
    answer["nodes"] = _clean(answer["nodes"])
    if "view" in answer:
        answer["view"] = _clean(answer["view"])
    answer["numbers"] = _numbers(answer, dataset, numbers, values, panel)
    _fit(answer)
    return answer
