"""What a plot shows, as a specification an agent can rebuild: ``annzarro panel-sets spec`` and the ``plot_spec`` tool are this function.

:func:`plot_spec` reads a panel set and the metadata of its dataset, runs tiers 0 to 2 of the check first (their findings come back in
``findings``: a specification of a broken set must say where it is broken), builds the specification
(:func:`annzarro.agent.plotspec.build.build`: rules and steps, no data read), optionally narrows it to one panel and what it is computed
from, and fits the answer to :data:`MAX_ANSWER_BYTES`.

**The numbers** (what the data decides: a range, a count) come from one call into ``annzarro.agent.plotspec.evaluate``, made only when
the caller asked for them *and* may learn values (``values``: ``agent.values`` and the grant's Values scope). Without either, the answer
holds the rules alone and no column is read. Where the evaluator is not part of this build, ``numbers.status`` is ``unavailable`` and the
answer is the specification without numbers; nothing else changes when it arrives (:func:`_evaluator`).

The order is: build, narrow to ``panel``, evaluate the **raw** specification (the evaluator looks configurations up by the document's own
ids and reads columns by their own names), then clean the result, numbers included. The evaluator is given no ``panel``: the narrowed
specification is already the panel and what it is computed from, and a second narrowing would lose the subset's edges.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import os
from typing import Any, Dict, Optional

from annzarro.agent import check as check_module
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


def _clean(value: Any, ids: Optional[Dict[str, str]] = None, limit: int = TEXT_CHARS) -> Any:
    """Every string of ``value``, dict keys included, as one cleaned line (``describe.label``): a name from the dataset or the document is
    a value, never markup. ``ids`` maps an element id to its cleaned form, so an id reads the same wherever it stands."""
    ids = ids or {}
    if isinstance(value, str):
        return ids[value] if value in ids else label(value, limit)
    if isinstance(value, (list, tuple)):
        return [_clean(v, ids, limit) for v in value]
    if isinstance(value, dict):
        return {_clean(k, ids, limit) if isinstance(k, str) else k: _clean(v, ids, limit) for k, v in value.items()}
    return value


def _clean_ids(nodes: Dict[str, Any]) -> Dict[str, str]:
    """The cleaned form of each element id; two ids that clean to the same text stay two (``~2``, ``~3``...)."""
    out: Dict[str, str] = {}
    taken: set = set()
    for nid in nodes:
        base = label(nid, TEXT_CHARS - 4)
        clean, n = base, 1
        while clean in taken:
            n += 1
            clean = f"{base}~{n}"
        taken.add(clean)
        out[nid] = clean
    return out


def _evaluator():
    """The numbers lane's module, or None where this build has none. The one seam: ``evaluate(spec, document, open_reader, ...)`` returns a
    copy of ``spec`` with ``numbers`` on its nodes and the header ``numbers`` (``{"status": ..., "seconds": ...}``) on the answer."""
    if importlib.util.find_spec(_EVALUATOR) is None:
        return None
    return importlib.import_module(_EVALUATOR)


def _numbers(spec: Dict[str, Any], document: Any, dataset: str, wanted: bool, allowed: bool, holder: str, room: int) -> Dict[str, Any]:
    """``spec`` with its ``numbers`` header, and its numbers where the evaluator gave any. The gate comes before anything is read: no
    ``numbers`` asked, no Values, no evaluator, and the evaluator checks Values again before it opens a reader.

    ``room`` is what the evaluator may spend of :data:`MAX_ANSWER_BYTES`: the rest of the answer (the check's findings, ``set``) is not
    in what it measures. It measures with :func:`_size`, the measure of this module (``test_the_two_sides_measure_one_size``)."""
    if not wanted:
        return {**spec, "numbers": {"status": "off"}}
    if not allowed:
        return {**spec, "numbers": {"status": "not_allowed"}}
    evaluator = _evaluator()
    if evaluator is None:
        return {**spec, "numbers": {"status": "unavailable"}}
    from annzarro.core import get_reader
    return evaluator.evaluate(spec, document, lambda: (get_reader(dataset), dataset), values_setting=allowed, grant_tick=allowed, numbers=True,
                              panel=None, holder=holder, budget_s=NUMBERS_BUDGET_S, max_bytes=room, site=dict(check_module.site_defaults()))


def _narrow(spec: Dict[str, Any], panel: str) -> None:
    """Keep ``panel``'s elements and every element they are computed from (the ancestors in the element graph), in place."""
    nodes = spec["nodes"]
    parents: Dict[str, set] = {}
    for a, b, _ in spec["graph"]:
        parents.setdefault(b, set()).add(a)
    stack = [n for n, v in nodes.items() if v.get("panel") == panel or label(v.get("panel"), TEXT_CHARS) == panel]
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


def _size(answer: Dict[str, Any]) -> int:
    """The one measure of an answer's size (compact JSON), the evaluator's too: what it fits into ``max_bytes`` is what this module bounds."""
    return len(json.dumps(answer, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _fit(answer: Dict[str, Any]) -> None:
    """Over :data:`MAX_ANSWER_BYTES`: the elements and the rules go and one line per panel stays (with the graph and the order). Still over,
    the graph, the order, the lines of the panels and the lesser findings go in turn, and ``left_out`` names what went: the answer always
    fits. Numbers that left with the elements are no longer given: the status is ``partial`` with ``why`` ``size``. Ask per ``panel``."""
    if _size(answer) <= MAX_ANSWER_BYTES:
        return
    answer["panels"] = _summary(answer)
    answer["nodes"], answer["rules"], answer["truncated"] = {}, {}, True
    answer["findings"].append({"level": "note", "code": "answer_truncated", "panel": None, "path": "",
                               "message": "The answer is too large for one call: the elements are left out. Ask again with `panel` for one panel and what it is computed from."})
    left: list = []
    for key in ("graph", "order", "panels"):
        if _size(answer) > MAX_ANSWER_BYTES:
            answer[key] = [] if key != "panels" else {}
            left.append(key)
    while _size(answer) > MAX_ANSWER_BYTES and len(answer["findings"]) > 1:
        answer["findings"].pop(-2)                      # sorted worst first, the cut's own note last: the lesser ones go
        if "findings" not in left:
            left.append("findings")
    if left:
        answer["left_out"] = left
    status = (answer.get("numbers") or {}).get("status")
    if status in ("ok", "partial"):
        answer["numbers"] = {**answer["numbers"], "status": "partial", "why": "size"}


def plot_spec(dataset: str, panel_set: Any = None, *, panel: Optional[str] = None, numbers: bool = True, values: bool = True,
              name: Optional[str] = None, holder: str = "shell") -> Dict[str, Any]:
    """The specification of a panel set (design-0100-plot-spec.md, format version 1).

    Args:
        dataset: The dataset (a zarr store or an .h5ad file).
        panel_set: As ``check_panel_set``'s: the document (a dict), a name stored in the dataset, or None for the default set.
        panel: One panel's id: the answer is that panel's elements and what they are computed from.
        numbers: False gives the rules alone and reads nothing of the data.
        values: Whether the caller may learn data values (``agent.values`` and the grant's Values scope). Without it no number is given
            and a focused cell is not looked up. A shell user, who owns the data, passes True (the default).
        name: How the answer calls the dataset (default the file name).
        holder: Who may run one numbers computation at a time: the grant's id for a tool call, ``"shell"`` for the command line. A second
            call of the same holder while one runs is answered ``busy``.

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
        spec = build(document, dataset=info, values=values)
    except Exception:                                   # a set the check calls broken must still get its findings back
        logger.exception("the plot specification of a panel set could not be built")
        spec = {"spec": "annzarro.plot-spec", "version": "1.0", "dataset": info, "nodes": {}, "graph": [], "order": [], "cycles": [], "rules": {},
                "findings": [{"level": "error", "code": "not_specified", "panel": None, "path": "",
                              "message": "The set could not be specified; the findings of the check say what is wrong with it."}],
                "truncated": False}
    if panel is not None and spec["nodes"]:             # a set that could not be built has no panels to narrow to: its errors come back
        _narrow(spec, panel)
    order = {"error": 0, "warning": 1, "note": 2}
    given_findings = sorted(given["findings"], key=lambda f: order.get(f.get("level"), 3))
    room = max(MAX_ANSWER_BYTES - _size({"set": given["set"], "findings": given_findings}), 0)
    spec = _numbers(spec, document, dataset, numbers, values, holder, room)        # on the raw ids and names, then cleaned
    builder = [_clean(f, limit=check_module.MAX_CHARS) for f in spec["findings"]]
    spec["findings"] = []
    ids = _clean_ids(spec["nodes"])
    answer = {k: (v if k == "rules" else _clean(v, ids)) for k, v in spec.items()}
    answer["set"] = given["set"]
    answer["findings"] = sorted(given["findings"] + builder, key=lambda f: order.get(f.get("level"), 3))
    _fit(answer)
    return answer
